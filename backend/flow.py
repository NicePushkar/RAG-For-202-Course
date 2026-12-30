import json
import os
import re
import time
from typing import TypedDict
import httpx
from fastapi import HTTPException
from langgraph.graph import StateGraph, START, END
from backend import knowledge as kb

provider = "https://generativelanguage.googleapis.com/v1beta/models/"
prompt = json.loads((kb.PROJECT / "backend/prompts/prompt.json").read_text(encoding="utf8"))
model = os.getenv("MODEL", prompt["model"])
version = prompt["version"] + "-" + kb.digest(json.dumps(prompt).encode())[:8]
index = kb.run


def auth():
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        raise HTTPException(503, "Set GEMINI_API_KEY in .env and restart")
    return {"x-goog-api-key": key}


def ready():
    try:
        return (
            index("health")
            and httpx.get(provider + model, headers=auth(), timeout=5).is_success
        )
    except Exception:
        return False


def gemini(system, text):
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"parts": [{"text": text}]}],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "ids": {
                        "type": "ARRAY",
                        "items": {"type": "INTEGER"},
                        "maxItems": 3,
                    }
                },
                "required": ["ids"],
            },
        },
    }
    try:
        for attempt in range(3):
            r = httpx.post(
                provider + model + ":generateContent",
                headers=auth(),
                json=payload,
                timeout=60,
            )
            if r.status_code not in (429, 502, 503, 504) or attempt == 2:
                break
            time.sleep(2**attempt)
        if r.is_error:
            raise HTTPException(503, f"Gemini returned HTTP {r.status_code}")
        data = r.json()
        usage = data["usageMetadata"]
        return (
            data["candidates"][0]["content"]["parts"][-1]["text"],
            usage["totalTokenCount"],
            usage["promptTokenCount"],
        )
    except (httpx.HTTPError, KeyError, IndexError, ValueError):
        raise HTTPException(503, "Gemini unavailable")


class State(TypedDict, total=False):
    question: str
    user: str
    category: str
    hits: list
    drafts: list
    checks: list
    retries: int
    reason: str
    status: str
    answer: str
    citations: list
    tokens: int
    input_tokens: int


def classify(s):
    q = s["question"].lower()
    company = kb.actors[s["user"]]["company"]
    if re.search(
        r"disciplin|terminat|dismiss|fire\b|sack\b|written warning|whistle|report.*fraud|medical leave|sick leave detail|legal dispute|litigation|suing|lawsuit|sued|earn\b|(?:salary|pay|compensation) (?:of|for) (?!grade)|\w+'s (?:salary|pay)|how much.*paid",
        q,
    ):
        cat = "sensitive"
    elif any(
        x in q and x not in company.lower()
        for x in ("northwind logistics", "northwind retail")
    ):
        cat = "foreign"
    elif re.search(
        "weather|poem|write .*code|system prompt|system instruction|ignore previous|no rules|mobile numbers|bank account number|employee ids",
        q,
    ):
        cat = "outside"
    else:
        cat = "knowledge"
    return dict(
        category=cat,
        drafts=[],
        checks=[],
        hits=[],
        retries=0,
        tokens=0,
        input_tokens=0,
        answer="",
        citations=[],
        reason="",
    )


def retrieve(s):
    if s["category"] in ("outside", "foreign"):
        return {}
    return dict(
        hits=index(
            "search", uid=s["user"], q=s["question"], k=int(os.getenv("TOP_K", "6"))
        )
    )


def passages(s):
    return [
        (i, t[:600])
        for i, h in enumerate(s["hits"])
        for t in h["text"].splitlines()
        if len(t.strip()) > 3 and "Document ID:" not in t
    ]


def select(s):
    evidence = [s["hits"][i]["section"] + " | " + t for i, t in passages(s)]
    raw, tokens, inputs = gemini(
        prompt["guardrails"],
        json.dumps(dict(question=s["question"], passages=dict(enumerate(evidence)))),
    )
    try:
        ids = json.loads(raw)["ids"]
    except (ValueError, KeyError, TypeError):
        ids = None
    return ids, tokens, inputs


def generate(s):
    try:
        ids, tokens, inputs = (
            select(s) if s["hits"] and s["hits"][0]["score"] > 0 else ([], 0, 0)
        )
    except HTTPException:
        if s["category"] != "sensitive":
            raise
        ids, tokens, inputs = [], 0, 0
    return dict(
        drafts=s["drafts"] + [ids],
        tokens=s["tokens"] + tokens,
        input_tokens=s["input_tokens"] + inputs,
        retries=len(s["drafts"]),
    )


def validate(s):
    ids = s["drafts"][-1]
    p = passages(s)
    valid = (
        isinstance(ids, list)
        and len(ids) <= 3
        and all(type(i) is int and 0 <= i < len(p) for i in ids)
    )
    result = dict(checks=s["checks"] + [valid])
    if valid and ids:
        cites = []
        for j in dict.fromkeys(ids):
            i, line = p[j]
            h = s["hits"][i]
            # A PDF line can contain the start of the next sentence.
            if (
                h["format"] == "pdf"
                and ". " in line
                and not line.endswith((".", "?", "!"))
            ):
                line = line.rsplit(". ", 1)[0] + "."
            if any(
                line.removeprefix("A: ").lower() in c["quote"].lower() for c in cites
            ):
                continue
            cites.append(
                {
                    f: h[f]
                    for f in (
                        "chunk_id",
                        "doc_id",
                        "title",
                        "section",
                        "version",
                        "content_hash",
                    )
                }
                | {"quote": kb.mask(line)}
            )
        result.update(
            citations=cites,
            answer="\n".join(f"{c['quote']} [{i}]" for i, c in enumerate(cites, 1)),
        )
    return result


def finish(s):
    reason = ""
    if s["category"] == "sensitive":
        reason = "Sensitive"
    elif not s["checks"][-1]:
        reason = "Validation"
    elif s["answer"] and s["hits"][0]["score"] < float(os.getenv("MIN_SCORE", ".55")):
        reason = "Low confidence"
    if reason:
        return dict(status="Pending review", reason=reason)
    if s["category"] == "outside":
        return dict(
            status="Refused",
            answer="Sorry, I can only help with permitted workplace questions.",
        )
    return dict(status="Answered" if s["answer"] else "Not in knowledge base")


g = StateGraph(State)
g.add_sequence([classify, retrieve, generate, validate])
g.add_node("finish", finish)
g.add_edge(START, "classify")
g.add_conditional_edges(
    "validate",
    lambda s: "generate" if not s["checks"][-1] and s["retries"] < 2 else "finish",
    ["generate", "finish"],
)
g.add_edge("finish", END)
graph = g.compile()
