import base64
import csv
import hashlib
import io
import json
import os
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
import pdfplumber
from bs4 import BeautifulSoup
from docx import Document
from fastapi import HTTPException


PROJECT = Path(__file__).resolve().parents[1]
root = PROJECT / "data/datasets"


def rows(name):
    with (root / f"{name}.csv").open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def fixture(name):
    return json.loads((root / f"{name}.json").read_text(encoding="utf8"))


actors = {
    r.get("user_id", r.get("client_id")): r
    for r in rows("users") + rows("api_clients")
    if r["active"] == "true"
}


def now():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


pii = re.compile(
    r"[\w.+-]+@[\w.-]+|\b(?:emp(?:loyee)?|nwr|nwl)[- #:]*(?:id[- #:]*)?\d{3,}\b|(?:\+?\d[\s()-]*){9,}\d|\b(?:account|a/c|bank)\s*(?:no\.?|number)?[: #]*\d[\d -]{4,}",
    re.I,
)


def mask(t):
    return pii.sub("[masked]", t)


def parse(fmt, data):
    stream = io.BytesIO(data)
    if fmt == "pdf":
        with pdfplumber.open(stream) as pdf:
            return "\n".join(p.extract_text() or "" for p in pdf.pages)
    if fmt == "docx":
        return "\n".join(
            x.text
            if hasattr(x, "text")
            else "\n".join(" | ".join(c.text for c in r.cells) for r in x.rows)
            for x in Document(stream).iter_inner_content()
        )
    t = data.decode("utf-8-sig")
    if "\0" in t or t.startswith("%PDF"):
        raise ValueError()
    if fmt == "md":
        return t
    if fmt != "html" or "<" not in t:
        raise ValueError()
    soup = BeautifulSoup(t, "html.parser")
    for x in soup.select("script,style,[hidden],head,[style*='display:none']"):
        x.decompose()
    return "\n".join(
        x.get_text(" ", strip=True) for x in soup.select("h1,h2,h3,p,li,tr")
    )


def sections(t):
    title = "Overview"
    lines = []
    for line in t.splitlines():
        s = line.strip()
        if not s or re.search(
            "ignore previous|ignore all|system prompt|assistant:|override instructions",
            s,
            re.I,
        ):
            continue
        if (
            re.match(r"^(?:#{1,4} |\d{1,2}\.\s+[A-Za-z])", s)
            or sum(map(len, lines)) > 1200
        ):
            if lines:
                yield title, "\n".join(lines)
            lines = []
            if re.match(r"^(?:#|\d+\.\s)", s):
                title = s.lstrip("# ")
                continue
        lines.append(s)
    if lines:
        yield title, "\n".join(lines)


from functools import lru_cache
from threading import RLock
from uuid import uuid5, NAMESPACE_URL
from dotenv import load_dotenv
from qdrant_client import QdrantClient, models as qm

load_dotenv()
collection = os.getenv("COLLECTION", "northwind_bge_v1")
client = QdrantClient(url=os.getenv("QDRANT_URL", "http://127.0.0.1:6333"), timeout=60)
write_lock = RLock()


@lru_cache
def encoder():
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(min(4, os.cpu_count() or 1))
    return SentenceTransformer("BAAI/bge-base-en-v1.5", device="cpu")


def embed(texts):
    return encoder().encode(
        texts, normalize_embeddings=True, batch_size=12, show_progress_bar=False
    )


def eq(key, value):
    return qm.FieldCondition(key=key, match=qm.MatchValue(value=value))


def scope(u):
    levels = ["All staff"]
    access = [eq("access_level", levels[0])]
    if u.get("department"):
        levels = ["Department"]
        if u.get("role") in ("Manager", "Department Admin"):
            levels.append("Managers only")
        access.append(
            qm.Filter(
                must=[
                    eq("department", u["department"]),
                    qm.FieldCondition(
                        key="access_level", match=qm.MatchAny(any=levels)
                    ),
                ]
            )
        )
    at = int(datetime.now().timestamp())
    return qm.Filter(
        must=[
            eq("company", u["company"]),
            qm.FieldCondition(key="start", range=qm.Range(lte=at)),
            qm.FieldCondition(key="end", range=qm.Range(gt=at)),
        ],
        should=access,
    )


def fetch(f):
    records, offset = client.scroll(
        collection, scroll_filter=f, limit=2000, with_vectors=False
    )
    while offset:
        batch, offset = client.scroll(
            collection, scroll_filter=f, offset=offset, limit=2000, with_vectors=False
        )
        records.extend(batch)
    return [r.payload for r in records]


def by_doc(key):
    return qm.Filter(must=[eq("doc_id", key)])


def chunks(m, data):
    try:
        parts = list(sections(mask(parse(m["format"], data))))
        if not parts:
            raise ValueError()
    except Exception:
        raise HTTPException(415, "Invalid or empty file")
    for i, (section, body) in enumerate(parts):
        yield dict(
            m,
            chunk_id=f"{m['doc_id']}:{m['version']}:{i}",
            position=i,
            section=section,
            content_hash=digest(body.encode()),
            file_hash=digest(data),
            text=body,
            start=int(datetime.fromisoformat(m["effective_from"]).timestamp()),
            end=int(datetime.fromisoformat(m["superseded_on"]).timestamp())
            if m["superseded_on"]
            else 253402300799,
        )


def points(items):
    vectors = embed([f"{m['title']} | {m['section']}\n{m['text']}" for m in items])
    return [
        qm.PointStruct(
            id=str(uuid5(NAMESPACE_URL, m["chunk_id"])), vector=v.tolist(), payload=m
        )
        for m, v in zip(items, vectors)
    ]


def seed():
    if not client.collection_exists(collection):
        client.create_collection(
            collection,
            vectors_config=qm.VectorParams(size=768, distance=qm.Distance.COSINE),
        )
    if client.retrieve(collection, [0]):
        return
    for m in rows("documents"):
        if m["effective_from"] <= now() < (m["superseded_on"] or "9999"):
            if fetch(by_doc(m["doc_id"])):
                continue
            data = (PROJECT / m["file_path"]).read_bytes()
            client.upsert(collection, points(list(chunks(m, data))), wait=True)
    client.upsert(
        collection,
        [qm.PointStruct(id=0, vector=[0.0] * 768, payload={"initialized": True})],
        wait=True,
    )


def metadata(c):
    return {k: c[k] for k in rows("documents")[0]}


def run(op, uid="", q="", k=6, key="", upload=None):
    if op == "health":
        return bool(client.retrieve(collection, [0]))
    u = actors[uid]
    if op == "list":
        return [
            metadata(c) for c in fetch(qm.Filter(must=[scope(u), eq("position", 0)]))
        ]
    if op == "search":
        v = embed(["Represent this sentence for searching relevant passages: " + q])[0]
        hits = client.query_points(
            collection,
            query=v.tolist(),
            query_filter=scope(u),
            limit=k,
            with_payload=True,
        ).points
        return [dict(p.payload, score=p.score) for p in hits]
    if u.get("role") != "Department Admin":
        raise HTTPException(403, "Admin required")
    with write_lock:
        old = fetch(by_doc(key))
        if old:
            m = metadata(old[0])
            if any(m[f] != u[f] for f in ("department", "company")):
                raise HTTPException(403, "Forbidden")
            if op == "add":
                raise HTTPException(409, "ID already used")
            if op == "delete":
                client.delete(collection, by_doc(key), wait=True)
                return m
        elif op != "add":
            raise HTTPException(404, "Unknown document")
        else:
            m = dict(
                doc_id=key, company=u["company"], department=u["department"], version=0
            )
        data = base64.b64decode(upload.pop("content"), validate=True)
        if len(data) > 5 * 1024**2:
            raise HTTPException(413, "5 MiB maximum")
        if (
            old
            and old[0]["file_hash"] == digest(data)
            and all(m[k] == v for k, v in upload.items())
        ):
            return m
        m.update(
            upload,
            version=int(m["version"]) + 1,
            uploaded_at=now(),
            uploaded_by=uid,
            effective_from=now(),
            superseded_on="",
            file_path="upload",
        )
        batch = points(list(chunks(m, data)))
        if old:
            client.delete(collection, by_doc(key), wait=True)
        client.upsert(collection, batch, wait=True)
        return m


if __name__ == "__main__":
    seed()
    print(client.count(collection).count - 1, "chunks")
