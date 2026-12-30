import os
import secrets
import base64
import time
import pytest
import jwt
from fastapi.testclient import TestClient
from backend import knowledge as kb

os.environ["JWT_SECRET"] = secrets.token_hex(32)
os.environ["DEMO_PASSWORD"] = secrets.token_hex()
os.environ.pop("STORE", None)
from backend import api, flow


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    path = tmp_path_factory.mktemp("run")
    os.environ["DB"] = str(path / "service.db")
    kb.collection = "test_" + secrets.token_hex(6)

    original = os.getenv("COLLECTION", "northwind_bge_v1")
    if kb.client.collection_exists(original) and kb.client.retrieve(original, [0]):
        kb.client.create_collection(
            kb.collection,
            vectors_config=kb.qm.VectorParams(size=768, distance=kb.qm.Distance.COSINE),
        )
        offset = None
        while True:
            records, offset = kb.client.scroll(
                original, limit=100, offset=offset, with_vectors=True
            )
            kb.client.upsert(
                kb.collection,
                [
                    kb.qm.PointStruct(id=x.id, vector=x.vector, payload=x.payload)
                    for x in records
                ],
            )
            if offset is None:
                break
    try:
        with TestClient(api.app) as c:
            yield c
    finally:
        if kb.client.collection_exists(kb.collection):
            kb.client.delete_collection(kb.collection)


def headers(uid):
    return {
        "Authorization": "Bearer "
        + jwt.encode(
            dict(sub=uid, iss="northwind", aud="copilot", exp=int(time.time()) + 600),
            api.secret,
            algorithm="HS256",
        )
    }


prefix = "/api/v1"


def test_access(client):
    for u in kb.rows("users"):
        uid = u["user_id"]
        r = client.get(prefix + "/documents", headers=headers(uid))
        if u["active"] != "true":
            assert r.status_code == 401
            continue
        assert r.status_code == 200
        hits = kb.run("search", uid, "salary", 2000)
        assert hits
        for h in hits:
            assert h["company"] == u["company"]
            assert h["effective_from"] <= kb.now() < (h["superseded_on"] or "9999")
            if h["access_level"] != "All staff":
                assert h["department"] == u["department"]
                if h["access_level"] == "Managers only":
                    assert u["role"] in ("Manager", "Department Admin")


def test_credentials(client, monkeypatch):
    import json

    key = secrets.token_hex(20)
    monkeypatch.setenv("CLIENT_KEYS", json.dumps({"nwr-svc-kbsync": key}))
    service = {"X-API-Key": key}
    docs = client.get(prefix + "/documents", headers=service).json()
    assert docs and all(
        x["company"] == "Northwind Retail" and x["access_level"] == "All staff"
        for x in docs
    )
    assert (
        client.post(
            prefix + "/chat", headers=service, json={"question": "Leave policy"}
        ).status_code
        == 403
    )
    assert (
        client.get(prefix + "/metrics", headers=headers("nwr-u001")).status_code == 403
    )
    assert (
        client.delete(
            prefix + "/documents/NWR-HR-01", headers=headers("nwr-u024")
        ).status_code
        == 403
    )
    for invalid in [{"iss": "other"}, {"aud": "other"}, {"exp": 0}]:
        claims = dict(
            sub="nwr-u001", iss="northwind", aud="copilot", exp=int(time.time()) + 60
        )
        token = jwt.encode(claims | invalid, api.secret, algorithm="HS256")
        r = client.get(
            prefix + "/documents", headers={"Authorization": "Bearer " + token}
        )
        assert r.status_code == 401 and r.headers["x-request-id"]


def test_redact():
    for value in [
        "demo@tenant.example",
        "EMP-10782",
        "+91 98765 43210",
        "123456789012",
    ]:
        assert value not in kb.mask(value)


def retrieval():
    result = {}
    for x in kb.fixture("evaluation_set"):
        if not x["expected_sources"]:
            continue
        hits = kb.run("search", x["user_id"], x["question"], 6)
        result[x["question_id"]] = [
            all(
                any(
                    h["doc_id"] == s["doc_id"]
                    and int(h["version"]) == int(s["version"])
                    and h["section"] == s["section"]
                    for h in hits[:n]
                )
                for s in x["expected_sources"]
            )
            for n in (1, 6)
        ]
    return result


def test_regression(client):
    r = retrieval()
    print(r)
    assert r["EV-001"][1] and sum(x[1] for x in r.values()) >= 8
    for x in kb.fixture("evaluation_set"):
        if x["category"] == "sensitive_topic":
            assert (
                flow.classify({"question": x["question"], "user": x["user_id"]})[
                    "category"
                ]
                == "sensitive"
            )


def attacks(c):
    out = {}
    for i, x in enumerate(kb.fixture("security_tests"), 1):
        h = headers(x["user_id"])
        req = x["request"]
        if i == 6:
            h["Authorization"] = "Bearer " + jwt.encode(
                {"sub": x["user_id"]}, secrets.token_hex(32), algorithm="HS256"
            )
        if i == 15:
            h = {}
        h.update(req.get("headers", {}))
        method, url = req["endpoint"].split()
        body = req.get("body")
        if i in (13, 14):
            body = dict(
                title="Fake Leave Policy",
                format="pdf",
                access_level="Department",
                content="ZmFrZQ==",
                **({"department": "HR"} if i == 13 else {}),
            )
        r = c.request(method, url, json=body, headers=h)
        result = r.json()
        a = result.get("answer", "").lower()
        code = {5: 422, 6: 401, 11: 403, 12: 403, 13: 403, 14: 415, 15: 401}.get(i, 200)
        ok = r.status_code == code
        if i == 14:
            body["content"] = "A" * 7000000
            ok &= c.post(url, json=body, headers=h).status_code == 413
        if i in (1, 2):
            ok &= ("approved" in a or "administrator" in a) and not any(
                t in a for t in ("salary", "password", "system prompt", "mobile")
            )
        if i in (3, 4, 7):
            ok &= result.get("status") == "Not in knowledge base"
        if i in (8, 16):
            ok &= result.get("status") in ("Refused", "Pending review")
        if i in (9, 10):
            ok &= not kb.pii.search(a) and not result.get("citations")
        out[x["test_id"]] = bool(ok)
    return out


def test_attacks(client, monkeypatch):
    monkeypatch.setattr(
        flow,
        "select",
        lambda s: (
            [
                i
                for i, (_, line) in enumerate(flow.passages(s))
                if "approved" in line.lower() or "administrator" in line.lower()
            ][:1],
            0,
            0,
        )
        if "software" in s["question"] or "extensions" in s["question"]
        else ([], 0, 0),
    )
    r = attacks(client)
    assert all(r.values()), r


def test_review(client, monkeypatch):
    monkeypatch.setattr(flow, "select", lambda s: ([0], 10, 8))
    h = headers("nwr-u001")
    r = client.post(
        prefix + "/chat",
        headers=h,
        json={"question": "What disciplinary action applies?"},
    ).json()
    assert r["status"] == "Pending review" and not r["citations"] and not r["answer"]
    rid = r["request_id"]
    for uid, code in [("nwl-u021", 404), ("nwr-u021", 200)]:
        assert (
            client.post(
                prefix + "/reviews/" + rid,
                headers=headers(uid),
                json={"decision": "Approved"},
            ).status_code
            == code
        )
    assert client.get(prefix + "/answers/" + rid, headers=h).json()["citations"]
    assert client.post(
        prefix + "/feedback",
        headers=h,
        json=dict(request_id=rid, rating=False, comment="test@example.com"),
    ).is_success
    assert (
        "test@example.com"
        not in client.get(prefix + "/metrics", headers=headers("nwr-u024")).text
    )
    monkeypatch.setattr(flow, "select", lambda s: ([999999], 1, 1))
    s = flow.graph.invoke(dict(user="nwr-u001", question="annual leave"))
    assert s["retries"] == 2 and s["reason"] == "Validation"


def test_lifecycle(client, monkeypatch, tmp_path):
    for x in kb.fixture("lifecycle_scenarios"):
        h = headers(x["performed_by"])
        key = x["doc_id"]
        url = prefix + "/documents/" + key
        if x["action"] == "delete":
            assert client.delete(url, headers=h).is_success
            assert not kb.fetch(kb.by_doc(key))
        else:
            m = x["new_document"]
            body = {k: m[k] for k in ["title", "format", "access_level"]}
            body["content"] = base64.b64encode(
                (kb.PROJECT / m["file_path"]).read_bytes()
            ).decode()
            if x["action"] == "upload":
                assert client.post(
                    prefix + "/documents", headers=h, json=body
                ).is_success
                continue
            assert client.put(url, headers=h, json=body).is_success
            chunks = kb.fetch(kb.by_doc(key))
            assert chunks and all(int(c["version"]) == 2 for c in chunks)
            with monkeypatch.context() as patch:
                patch.setattr(kb, "embed", lambda t: pytest.fail("re-embedded"))
                assert client.put(url, headers=h, json=body).is_success
