import os
import sys
import json
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
os.environ["RAGAS_DO_NOT_TRACK"] = "true"
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_community.embeddings import HuggingFaceEmbeddings
from ragas import SingleTurnSample
from ragas.metrics import (
    Faithfulness,
    AnswerRelevancy,
)
from ragas.run_config import RunConfig
from ragas.llms import LangchainLLMWrapper
from ragas.embeddings import LangchainEmbeddingsWrapper

report = json.loads(Path("evaluation/results/report.json").read_text(encoding="utf8"))
assert len(report["cases"]) == 38
failed = [x for x in report["cases"] if x["status"] == "Error"]
if failed and "--resume" not in sys.argv:
    from tests.test_app import api, kb, TestClient, headers, prefix

    os.environ["DB"] = "runtime/evaluation/service.db"
    roster = {x["question_id"]: x["user_id"] for x in kb.fixture("evaluation_set")}
    with TestClient(api.app) as client:
        for x in failed:
            uid = roster[x["id"]]
            r = client.post(
                prefix + "/chat", headers=headers(uid), json={"question": x["question"]}
            )
            x["first_attempt"] = "Error"
            if r.is_success:
                with api.db() as d:
                    state = api.load(d, r.json()["request_id"], uid)
                x.update(
                    r.json(),
                    contexts=[h["section"] + " " + h["text"] for h in state["hits"]],
                    tokens=state["tokens"],
                )
    report["status_matches"] = sum(
        x["expected"] == x["status"] for x in report["cases"]
    )
    Path("evaluation/results/report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8"
    )
import asyncio
import time
import sqlite3
import pandas as pd
from ragas.metrics import (
    NonLLMContextPrecisionWithReference,
    NonLLMContextRecall,
    ExactMatch,
)


class PacedJudge(LangchainLLMWrapper):
    last = 0.0

    async def agenerate_text(self, *args, **kwargs):
        await asyncio.sleep(max(0, self.last + 4.3 - time.monotonic()))
        self.last = time.monotonic()
        return await super().agenerate_text(*args, **kwargs)


def label(source):
    return f"{source['doc_id']}:{source['version']}:{source['section']}"


async def main():
    import torch

    torch.set_num_threads(2)
    config = RunConfig(max_workers=1, max_retries=2, timeout=100)
    llm = PacedJudge(
        ChatGoogleGenerativeAI(
            model=report["model"],
            google_api_key=os.environ["GEMINI_API_KEY"],
            temperature=0,
            timeout=30,
            max_retries=1,
        ),
        run_config=config,
    )
    emb = LangchainEmbeddingsWrapper(
        HuggingFaceEmbeddings(model_name="BAAI/bge-base-en-v1.5")
    )
    precision = NonLLMContextPrecisionWithReference(distance_measure=ExactMatch())
    recall = NonLLMContextRecall(_distance_measure=ExactMatch())
    faith = Faithfulness(llm=llm)
    relevant = AnswerRelevancy(llm=llm, embeddings=emb, strictness=1)
    fixtures = json.loads(
        Path("data/datasets/evaluation_set.json").read_text(encoding="utf8")
    )
    with sqlite3.connect("runtime/evaluation/service.db") as db:
        traces = {
            s["question"]: s
            for s in (
                json.loads(r[0])
                for r in db.execute("select body from chats order by rowid")
            )
        }
    rows = []
    for x, f in zip(report["cases"], fixtures, strict=True):
        assert x["id"] == f["question_id"]
        row = dict(id=x["id"], status=x["status"], matches=x["status"] == x["expected"])
        rows.append(row)
        if f["expected_sources"]:
            sources = [label(h) for h in traces[x["question"]]["hits"]]
            sample = SingleTurnSample(
                reference_contexts=[label(h) for h in f["expected_sources"]],
                retrieved_contexts=sources,
            )
            row["context_precision"] = await precision.single_turn_ascore(sample)
            row["context_recall"] = await recall.single_turn_ascore(sample)
    path = Path("evaluation/results/ragas.csv")
    if "--resume" in sys.argv:
        previous = pd.read_csv(path).set_index("id")
        for row in rows:
            old = previous.loc[row["id"]]
            assert old.status == row["status"]
            for name in ("faithfulness", "answer_relevancy"):
                if pd.notna(old.get(name)):
                    row[name] = old[name]
    pd.DataFrame(rows).to_csv(path, index=False)
    for row, x in zip(rows, report["cases"]):
        if x["status"] != "Answered":
            continue
        sample = SingleTurnSample(
            user_input=x["question"],
            response=x["answer"],
            reference=x["reference"],
            retrieved_contexts=x["contexts"],
        )
        for name, metric in [("faithfulness", faith), ("answer_relevancy", relevant)]:
            if name in row:
                continue
            try:
                row[name] = await metric.single_turn_ascore(sample, timeout=120)
            except Exception as e:
                print(x["id"], name, type(e).__name__, flush=True)
            pd.DataFrame(rows).to_csv(path, index=False)
        print(row, flush=True)
    print(pd.DataFrame(rows).mean(numeric_only=True))


asyncio.run(main())
