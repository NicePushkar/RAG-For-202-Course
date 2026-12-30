import hmac
import json
import os
import sqlite3
import time
import uuid
from typing import Literal
import jwt
import numpy as np
from fastapi import FastAPI, APIRouter, Request, HTTPException, Depends
from fastapi.responses import JSONResponse, FileResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, Field
from backend import knowledge as kb, flow

secret = os.environ["JWT_SECRET"]
if len(secret) < 32:
    raise RuntimeError("Set JWT_SECRET to at least 32 random characters")


def db():
    path = kb.Path(os.getenv("DB", kb.PROJECT / "runtime/service.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path, timeout=15)


app = FastAPI()
router = APIRouter(prefix="/api/v1")


@app.on_event("startup")
def init():
    kb.seed()
    with db() as d:
        d.execute("create table if not exists events(id primary key,company,body)")
        d.execute("create table if not exists chats(id primary key,company,uid,body)")


def fail(code, msg):
    raise HTTPException(code, msg)


@app.exception_handler(RequestValidationError)
async def invalid(req, e):
    return JSONResponse(
        {"detail": "Invalid input at " + str(e.errors()[0]["loc"][-1])}, 422
    )


@app.middleware("http")
async def audit(req: Request, call_next):
    start = time.monotonic()
    rid = uuid.uuid4().hex
    event = req.state.event = dict(
        request_id=rid,
        timestamp=kb.now(),
        action=req.method + " " + kb.mask(req.url.path)[:150],
        model=flow.model,
        prompt_version=flow.version,
    )
    try:
        response = await call_next(req)
    except Exception:
        response = JSONResponse({"detail": "Service error"}, 500)
    response.headers["X-Request-ID"] = rid
    event.update(
        code=response.status_code, ms=round((time.monotonic() - start) * 1000, 2)
    )
    with db() as d:
        d.execute(
            "insert into events values(?,?,?)",
            (rid, event.get("company"), json.dumps(event)),
        )
    return response


from collections import defaultdict, deque
from threading import Lock

limits = defaultdict(deque)
lock = Lock()


def limit(key):
    with lock:
        q = limits[key]
        while q and q[0] < time.time() - 60:
            q.popleft()
        if len(q) >= 60:
            fail(429, "Wait a minute")
        q.append(time.time())


def identity(req: Request):
    key = req.headers.get("x-api-key")
    if key:
        uid = next(
            (
                u
                for u, k in json.loads(os.getenv("CLIENT_KEYS", "{}")).items()
                if hmac.compare_digest(k, key)
            ),
            None,
        )
    else:
        try:
            uid = jwt.decode(
                req.headers.get("authorization", "").removeprefix("Bearer "),
                secret,
                algorithms=["HS256"],
                issuer="northwind",
                audience="copilot",
                options={"require": ["exp", "sub"]},
            )["sub"]
        except jwt.InvalidTokenError:
            fail(401, "Sign in again")
    if uid not in kb.actors:
        fail(401, "Invalid identity")
    u = kb.actors[uid]
    req.state.event.update(
        user_id=uid, role=u.get("role", "Service"), company=u["company"]
    )
    limit(uid)
    if key and req.state.event["action"] not in u.get("allowed_endpoints", "").split(
        ";"
    ):
        fail(403, "Endpoint denied")
    return uid


def require(uid, *roles):
    if kb.actors[uid].get("role", "Service") not in roles:
        fail(403, "Refused")


class Input(BaseModel, extra="forbid"):
    pass


class Login(Input):
    user_id: str
    password: str = Field(max_length=256)


class Token(BaseModel):
    token: str
    role: str
    company: str
    department: str


@router.post("/login")
def login(x: Login, req: Request) -> Token:
    limit(req.client.host)
    u = kb.actors.get(x.user_id, {})
    password = json.loads(os.getenv("PASSWORDS", "{}")).get(
        x.user_id, os.getenv("DEMO_PASSWORD")
    )
    if (
        not password
        or not hmac.compare_digest(password.encode(), x.password.encode())
        or "role" not in u
    ):
        fail(401, "Invalid credentials")
    token = jwt.encode(
        dict(
            sub=x.user_id, iss="northwind", aud="copilot", exp=int(time.time()) + 3600
        ),
        secret,
        algorithm="HS256",
    )
    return Token(token=token, **u)


@router.get("/health")
def health(ready: bool = False) -> dict[str, bool]:
    if ready and not flow.ready():
        fail(503, "Dependencies unavailable")
    return {"ok": True}


class Ask(Input):
    question: str = Field(min_length=2, max_length=600, pattern=r"\S")


class Reply(BaseModel):
    request_id: str
    status: Literal["Answered", "Refused", "Not in knowledge base", "Pending review"]
    answer: str
    citations: list[dict]


def public(rid, s):
    hidden = s["status"] == "Pending review"
    return Reply(
        request_id=rid,
        status=s["status"],
        answer="" if hidden else s["answer"],
        citations=[] if hidden else s["citations"],
    )


def load(d, rid, uid, review=False):
    r = d.execute(
        "select uid,body from chats where id=? and company=?",
        (rid, kb.actors[uid]["company"]),
    ).fetchone()
    if not r or (not review and r[0] != uid):
        fail(404, "Missing request")
    return json.loads(r[1])


@router.post("/chat")
def chat(x: Ask, req: Request, uid=Depends(identity)) -> Reply:
    require(uid, "Employee", "Manager", "Department Admin", "Reviewer", "Service")
    e = req.state.event
    rid = e["request_id"]
    e["question"] = kb.mask(x.question)
    s = flow.graph.invoke(dict(question=e["question"], user=uid))
    e.update({k: v for k, v in s.items() if k != "hits"})
    e.update(
        hits=[(h["chunk_id"], h["score"]) for h in s["hits"]],
        cost=(
            s["input_tokens"] * float(os.getenv("INPUT_USD_PER_MILLION", "0.25"))
            + (s["tokens"] - s["input_tokens"])
            * float(os.getenv("OUTPUT_USD_PER_MILLION", "1.50"))
        )
        / 1e6,
    )
    s.update(
        model=flow.model,
        prompt_version=flow.version,
        created_at=kb.now(),
        company=e["company"],
    )
    with db() as d:
        d.execute(
            "insert into chats values(?,?,?,?)", (rid, e["company"], uid, json.dumps(s))
        )
    return public(rid, s)


@router.get("/answers/{rid}")
def answer(rid: str, uid=Depends(identity)) -> Reply:
    with db() as d:
        return public(rid, load(d, rid, uid))


class Rating(Input):
    request_id: str
    rating: bool
    comment: str = Field(default="", max_length=500)


@router.post("/feedback")
def feedback(x: Rating, req: Request, uid=Depends(identity)) -> dict[str, bool]:
    with db() as d:
        s = load(d, x.request_id, uid)
    if s["status"] == "Pending review":
        fail(409, "Still pending")
    req.state.event.update(
        target=x.request_id,
        rating=x.rating,
        comment=kb.mask(x.comment),
        model=s["model"],
        prompt_version=s["prompt_version"],
    )
    return {"saved": True}


class Upload(Input):
    department: str | None = None
    title: str = Field(min_length=1, max_length=120)
    access_level: Literal["All staff", "Department", "Managers only"]
    format: Literal["pdf", "docx", "md", "html"]
    content: str


def change(req, uid, op, key, x=None):
    req.state.event.update(target=kb.mask(key))
    require(uid, "Department Admin")
    before = (
        next((m for m in kb.run("list", uid) if m["doc_id"] == key), None)
        if op == "update"
        else None
    )
    if x:
        if x.department and x.department != kb.actors[uid]["department"]:
            fail(403, "Wrong department")
        x.title = kb.mask(x.title)
        if len(x.content) > 6990510:
            fail(413, "5 MiB maximum")
        import binascii

        try:
            kb.base64.b64decode(x.content, validate=True)
        except (ValueError, binascii.Error):
            fail(415, "Invalid encoding")
    m = flow.index(
        op, uid=uid, key=key, upload=x.model_dump(exclude={"department"}) if x else None
    )
    req.state.event.update(after=m if x else None, before=m if not x else before)
    return m


@router.get("/documents")
def documents(uid=Depends(identity)) -> list[dict]:
    return flow.index("list", uid=uid)


@router.post("/documents")
def add(req: Request, x: Upload, uid=Depends(identity)) -> dict:
    return change(req, uid, "add", uuid.uuid4().hex, x)


@router.put("/documents/{key}")
def update(req: Request, key: str, x: Upload, uid=Depends(identity)) -> dict:
    return change(req, uid, "update", key, x)


@router.delete("/documents/{key}")
def delete(req: Request, key: str, uid=Depends(identity)) -> dict:
    return change(req, uid, "delete", key)


def pending(uid):
    with db() as d:
        return [
            (i, json.loads(s))
            for i, s in d.execute(
                "select id,body from chats where company=? and body->>'status'='Pending review'",
                (kb.actors[uid]["company"],),
            )
        ]


@router.get("/reviews")
def reviews(uid=Depends(identity)) -> list[dict]:
    require(uid, "Reviewer")
    return [
        dict(
            request_id=i,
            question=s["question"],
            reason=s["reason"],
            draft=s["answer"],
            options=[t for _, t in flow.passages(s)],
        )
        for i, s in pending(uid)
    ]


class Decision(Input):
    decision: Literal["Approved", "Edited", "Rejected"]
    ids: list[int] = Field(default_factory=list, max_length=3)


@router.post("/reviews/{rid}")
def decide(
    req: Request, rid: str, x: Decision, uid=Depends(identity)
) -> dict[str, str]:
    require(uid, "Reviewer")
    with db() as d:
        d.execute("begin immediate")
        s = load(d, rid, uid, True)
        if s["status"] != "Pending review":
            fail(409, "Already decided")
        old = s["answer"]
        if x.decision == "Rejected":
            s.update(status="Refused", answer="Review declined", citations=[])
        else:
            if x.decision == "Edited":
                s["drafts"].append(x.ids)
                result = flow.validate(s)
                if not result.get("answer"):
                    fail(422, "Choose valid evidence")
                s.update(result)
            if not s["citations"]:
                fail(409, "Select evidence or reject")
            current = {
                h["chunk_id"]: h["content_hash"]
                for h in flow.index("search", uid=s["user"], q=s["question"], k=10000)
            }
            if any(
                current.get(c["chunk_id"]) != c["content_hash"] for c in s["citations"]
            ):
                fail(409, "Source changed")
            s["status"] = "Answered"
        d.execute("update chats set body=? where id=?", (json.dumps(s), rid))
        req.state.event.update(
            target=rid,
            decision=x.decision,
            before=old,
            after=s["answer"],
            citations=s["citations"],
        )
    return {"status": s["status"]}


@router.get("/audit")
def events(uid=Depends(identity)) -> list[dict]:
    require(uid, "Auditor")
    with db() as d:
        return [
            json.loads(r[0])
            for r in d.execute(
                "select body from events where company=?", (kb.actors[uid]["company"],)
            )
        ]


@router.get("/metrics")
def metrics(uid=Depends(identity)) -> dict:
    a = events(uid)
    chats = [x for x in a if "tokens" in x]
    votes = [x for x in a if "rating" in x]
    return dict(
        requests=len(a),
        p95_ms=round(float(np.percentile([x["ms"] for x in a] or [0], 95)), 1),
        usd_per_answer=sum(x["cost"] for x in chats) / max(len(chats), 1),
        error_rate=sum(x["code"] >= 400 for x in a) / max(len(a), 1),
        low_confidence=sum(x["reason"] == "Low confidence" for x in chats),
        pending=len(pending(uid)),
        helpful_ratio=sum(x["rating"] for x in votes) / max(len(votes), 1),
        blocked_attempts=sum(
            x["code"] in (401, 403, 413, 415, 422, 429) or x.get("status") == "Refused"
            for x in a
        ),
        follow_up=[
            (x["target"], x["comment"])
            for x in votes
            if not x["rating"] and x["comment"]
        ],
    )


app.include_router(router)


@app.get("/")
def home():
    return FileResponse(kb.PROJECT / "frontend/index.html")
