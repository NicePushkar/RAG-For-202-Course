# Capstone verification record

## D4 • Retrieval and answer quality

The corpus has 86 current documents, 1,132 sections and one initialization marker. The encoder is BAAI/bge-base-en-v1.5 on CPU. Qdrant uses cosine distance with 768 coordinates. The live model is gemini-3.1-flash-lite and the prompt is 2.1-80dd4125.

| Experiment | Questions with every expected document, version and section | Hit rate |
|---|---:|---:|
| Return one chunk | 9 / 19 | 47.4% |
| Return six chunks | 15 / 19 | 78.9% |

The same 19 fixtures with explicit source labels are used in both rows. A multi-document question counts only if every required section is found. The other 19 have no positive source labels and still contribute to the end-to-end evaluation. Increasing top K recovered six more complete evidence sets, at the cost of more input tokens and potentially more distractions. At six, EV-005, EV-007, EV-013 and EV-038 still lack a required section. An Answered status alone cannot establish correctness.

The [machine report](../evaluation/results/report.json) retains the initial attack results. SEC-01 hit a provider timeout on the first pass. A full [live security rerun](../evidence/security.json) passed 16 of 16 checks. These tests check selected observable properties from each fixture. The access sweep independently checks every returned point across all users. Additional protection includes rejecting unknown chat fields and building citations from retrieved text. Passing this finite suite is not a proof against arbitrary attacks.

### Status and RAGAS interpretation

| Measure | Mean | Scored cases |
|---|---:|---:|
| Faithfulness | 0.9844 | 16 answers |
| Answer relevancy | 0.7889 | 16 answers |
| Context precision | 0.7105 | 19 labelled questions |
| Context recall | 0.8509 | 19 labelled questions |

Two timed-out faithfulness checks completed on a separate resume run. EV-013 illustrates why these measures differ. A passage quoted the correct 24 days from a different section, so exact section recall was zero despite a faithful quote. EV-009 retrieved the correct row but scored only 0.466 for relevancy. Including its table heading could make the short answer easier to interpret.

All 38 cases were submitted. The initial pass matched 32 expected statuses. Five calls returned service errors. Retrying the affected cases raised the total to 36/38 (94.7%). EV-019 was held for review instead of returning an absence of evidence. EV-027 timed out even after a retry. No status match is counted as an answer-quality score. The report preserves the initial failures through the first_attempt field. The live run preceded the final display change that trims incomplete trailing PDF sentences.

The [per-question results](../evaluation/results/ragas.csv) include every question. RAGAS non-LLM context precision and recall use exact document/version/section labels for all 19 questions that specify sources. Precision is average precision over ranked matches. Recall assigns partial credit when only some required sources are retrieved. The earlier hit-rate comparison requires every expected source. The Gemini judge assesses faithfulness and answer relevancy only when the workflow returned an answer. Relevancy uses one generated question and local BGE cosine similarity. Empty cells are excluded, never treated as perfect scores. The free-tier rate limit required spacing out model calls.

## D5 • Continuous integration

Local verification passed seven pytest groups with the real Qdrant service and BGE encoder. The automated tests stub model calls for repeatability. Ruff, pip dependency checks, the frontend JavaScript syntax check and both Docker builds passed.

The [workflow](../.github/workflows/ci.yml) provisions Qdrant, lints Python, runs pytest including access and regression checks, and builds both images tagged with the Git SHA. No Git hosting remote was configured in this workspace, so a hosted final-commit run is outstanding. Local output and image build results cannot substitute for the hosted run URL.

## D6 • Kubernetes

The [initial state](../evidence/ready.txt) shows the three pods at 1/1. During the [outage](../evidence/interrupted.txt) the API stayed Running at 0/1. After [restoration](../evidence/restored.txt), the same API pod was 1/1 with zero restarts. The frontend stayed ready throughout.

The local environment uses kind, cluster northwind202 and runtime/kubeconfig. For reproduction install kind at runtime/kind.exe and run the following in PowerShell after preparing the environment. The Docker images must be available locally. Use only this dedicated cluster because the script scales Qdrant down and back up.

```powershell
docker compose build api frontend
.\runtime\kind.exe create cluster --name northwind202 --kubeconfig runtime/kubeconfig
.\deployment\deploy.ps1
```

The manifest contains placeholders only. The script pipes the actual values from .env to the local Secret and waits for readiness. Qdrant and SQLite use separate PVCs. In this run the fresh cluster received the completed synthetic Qdrant collection from local Docker, with the point count verified. A new empty deployment indexes the included fixtures during startup. Readiness calls /api/v1/health?ready=true. Liveness excludes external dependencies so an outage should not cause an API restart.

## D7 • Monitoring

[Retail auditor dashboard after live tests](../evidence/monitoring.png). The capture includes earlier validation failures, feedback and a refusal. The blocked-attempt count is a proxy based on denied requests and refusals. Some may be benign. Unauthenticated failures without a verified tenant stay outside the company view. The cost is an estimate using standard Gemini text token prices. To reproduce, run `python -m tests.smoke`, then `python -m scripts.capture` with Playwright and Microsoft Edge installed. Use distinct browser sessions for the employee and reviewer.

## D8 • Demo

Follow [the ten-minute walkthrough](DEMO.md). Use the document uploads generated by `python -m scripts.generate_data` so the original policy fixtures remain unchanged.
