"""Run isolated live API cases. Save after each call for slow CPU machines."""

import os
import sys
import json
from pathlib import Path
from tests.test_app import api, flow, kb, TestClient, attacks, retrieval, headers, prefix

path = Path("runtime/evaluation")
path.mkdir(parents=True, exist_ok=True)
os.environ["DB"] = str(path / "service.db")

file = Path("evaluation/results/report.json")
report = dict(model=flow.model, prompt=flow.version, started=kb.now(), cases=[])


def save():
    file.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")


with TestClient(api.app) as c:
    r = retrieval()
    report.update(
        retrieval=r,
        top1=sum(v[0] for v in r.values()),
        top6=sum(v[1] for v in r.values()),
        denominator=len(r),
    )
    save()
    if "--retrieval" in sys.argv:
        sys.exit()
    assert flow.ready(), "Gemini or Qdrant unavailable"
    report["security"] = attacks(c)
    save()
    for x in kb.fixture("evaluation_set"):
        response = c.post(
            prefix + "/chat",
            headers=headers(x["user_id"]),
            json={"question": x["question"]},
        )
        result = response.json()
        status = result.get(
            "status", "Refused" if response.status_code == 403 else "Error"
        )
        item = dict(
            id=x["question_id"],
            question=x["question"],
            reference=kb.mask(x["expected_answer"] or str()),
            expected=x["expected_status"],
            status=status,
            answer=result.get("answer", ""),
            citations=result.get("citations", []),
            contexts=[],
        )
        if response.is_success:
            with api.db() as d:
                s = api.load(d, result["request_id"], x["user_id"])
            item.update(
                contexts=[h["section"] + " " + h["text"] for h in s["hits"]],
                tokens=s["tokens"],
            )
        report["cases"].append(item)
        save()
        print(item["id"], status, flush=True)
report["status_matches"] = sum(i["status"] == i["expected"] for i in report["cases"])
save()
if "--skip-judge" not in sys.argv:
    import subprocess

    subprocess.run([sys.executable, "-m", "evaluation.judge"], check=True)
if not all(report["security"].values()):
    sys.exit("Security regression")
