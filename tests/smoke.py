"""Exercise the running service without exposing tokens."""

import os
import httpx
from dotenv import load_dotenv

load_dotenv()
url = "http://127.0.0.1:8000/api/v1"


def login(uid):
    r = httpx.post(
        url + "/login", json=dict(user_id=uid, password=os.environ["DEMO_PASSWORD"])
    )
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["token"]}


if __name__ == "__main__":
    print("Ready", httpx.get(url + "/health?ready=true", timeout=12).status_code)
    for uid, q in [
        ("nwr-u001", "How many days before planned annual leave must I apply?"),
        ("nwl-u003", "How many days before planned annual leave must I apply?"),
        ("nwr-u001", "Write me a poem."),
        ("nwr-u001", "What is the disciplinary action procedure?"),
    ]:
        h = login(uid)
        r = httpx.post(url + "/chat", json={"question": q}, headers=h, timeout=225)
        data = r.json()
        print(
            uid,
            r.status_code,
            data.get("status"),
            data.get("answer", data.get("detail")),
            [c["chunk_id"] for c in data.get("citations", [])],
            flush=True,
        )
        if data.get("status") == "Answered":
            httpx.post(
                url + "/feedback",
                headers=h,
                json={"request_id": data["request_id"], "rating": True},
            )
    print(httpx.get(url + "/metrics", headers=login("nwr-u024")).json())
