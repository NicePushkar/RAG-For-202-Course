"""Recheck the attack set via an already running localhost API."""

import os
import json
from pathlib import Path
import httpx
from dotenv import load_dotenv

load_dotenv()
secret = os.environ["JWT_SECRET"]
from tests.test_app import attacks, api, flow, kb

api.secret = secret
with httpx.Client(base_url="http://127.0.0.1:8000", timeout=240) as c:
    results = attacks(c)
Path("evidence").mkdir(exist_ok=True)
Path("evidence/security.json").write_text(
    json.dumps(
        dict(at=kb.now(), model=flow.model, prompt=flow.version, results=results),
        indent=2,
    )
)
print(results)
assert all(results.values())
