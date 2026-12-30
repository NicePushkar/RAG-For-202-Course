# Northwind Enterprise RAG Copilot

Start with [the full scope and build sequence](docs/SCOPE.md), then [the architecture note](docs/ARCHITECTURE.md). The shortest explanation is that **Qdrant controls what Gemini can read, Gemini selects evidence and the server attaches citations**.

## Project layout

| Folder | Contents |
|---|---|
| [backend](backend/) | FastAPI, LangGraph, ingestion, Qdrant retrieval and versioned prompts |
| [frontend](frontend/) | Employee web page, Streamlit demo and Nginx configuration |
| [data](data/) | Synthetic datasets, knowledge base and staged document versions |
| [tests](tests/) | Automated tests, API smoke checks and live security checks |
| [evaluation](evaluation/) | Evaluation runner, RAGAS judge and [saved results](evaluation/results/) |
| [scripts](scripts/) | Dataset generator and monitoring screenshot utility |
| [deployment](deployment/) | Dockerfiles, Kubernetes manifest and deployment script |
| [docs](docs/) | Scope, architecture, demo and evaluation notes |
| [evidence](evidence/) | Deployment snapshots, security results and monitoring screenshot |
| [CI](.github/workflows/) | GitHub Actions workflow |
| `runtime/` | Local databases, generated data, logs and cluster files, excluded from Git |

Run commands from the repository root. Use Python module commands such as `python -m evaluation.evaluate` so imports resolve consistently.

## Run on this Windows machine

Docker Desktop must be running. In the project directory run the following PowerShell command.

```powershell
.\start.ps1
```

This starts local Qdrant when needed, Streamlit and the API with its employee UI. Keep the terminal open. First indexing takes several minutes on CPU. The model lives in the local Hugging Face cache. Restart after editing the ignored `.env`. Avoid starting a second API on the same port.

- [Employee, reviewer and auditor UI](http://127.0.0.1:8000)
- [Streamlit chat and document admin](http://127.0.0.1:8501)
- [OpenAPI](http://127.0.0.1:8000/docs) and [readiness](http://127.0.0.1:8000/api/v1/health?ready=true)
- [Local Qdrant dashboard](http://127.0.0.1:6333/dashboard)

For a fresh checkout, run `python -m venv .venv` then `.venv\Scripts\python -m pip install -r requirements.txt`. Copy `.env.example` to `.env` only if absent. Set GEMINI_API_KEY, a random JWT_SECRET of at least 32 characters and DEMO_PASSWORD. Generate a secret with `python -c "import secrets; print(secrets.token_hex(32))"`. No key is needed in the browser. With the environment populated, the all-container alternative is `docker compose up --build`. It has its own Qdrant volume and exposes the frontend at http://localhost:8080. Stop local API and Streamlit first.

| Role | Retail | Logistics |
|---|---|---|
| Employee | nwr-u001 | nwl-u001 |
| Manager | nwr-u003 | nwl-u003 |
| Department Admin | nwr-u004 | nwl-u004 |
| Reviewer | nwr-u021 | nwl-u021 |
| Auditor | nwr-u024 | nwl-u024 |

Use DEMO_PASSWORD from your local file for these fictional accounts. For distinct credentials remove the shared fallback and set PASSWORDS to a JSON object mapping IDs to passwords. CLIENT_KEYS maps active service IDs to random keys used in X-API-Key. INPUT_USD_PER_MILLION and OUTPUT_USD_PER_MILLION default to 0.25 and 1.50 respectively for text, based on [Gemini standard pricing](https://ai.google.dev/gemini-api/docs/pricing). This is an estimate before free quotas or discounts.

## Learn the project in six steps

1. Run `.venv\Scripts\python -m scripts.generate_data`. This checks the supplied fixtures and creates a repeatable data export, checksum manifest and two fresh demo documents under runtime/generated. The original 102 files include 96 indexed manifest entries and six staged files. Ten entries are superseded. Each company has 43 current documents. This is a reconstruction from supplied content. The original authors' generation script was absent. Confirm provenance for the self-authorship requirement.
2. Read `backend/knowledge.py` from parse to scope to run. BGE encodes each section locally. Inspect payloads in Qdrant. The point numbered zero is the initialization marker. Embeddings never go to Gemini. Permitted masked evidence and the question do.
3. Read `backend/flow.py` and `backend/prompts/prompt.json`. Follow the graph edges at the bottom first. Then inspect a single state transition. Version and prompt hash appear on each trace.
4. Read `backend/api.py` starting with identity, chat, review and metrics. Look up one request in the audit API. SQLite stores events and chat snapshots. Votes and review decisions reference the original request ID.
5. Compare `frontend/demo.py` and `frontend/index.html`. Both sign in and call the same versioned API. The browser never supplies trusted role or company fields.
6. Run the verification commands and rehearse [the walkthrough](docs/DEMO.md). For deployment, build the images with Compose, load them into the local cluster and follow [the evidence instructions](docs/EVIDENCE.md).

## Verify

Run from the repository root with the local Qdrant container running.

```powershell
.venv\Scripts\ruff check backend frontend tests scripts evaluation
.venv\Scripts\python -m pytest -v tests
.venv\Scripts\python -m tests.smoke
.venv\Scripts\python -m pip install -r requirements-eval.txt
.venv\Scripts\python -m evaluation.evaluate
```

Pytest uses an isolated Qdrant collection and deterministic model substitutes. Smoke tests use the running API. The evaluation runs all security cases, all 38 questions and RAGAS with Gemini as judge. It sends synthetic examples to Gemini and uses quota. Use `--retrieval` for the offline hit-rate comparison or `--skip-judge` to omit RAGAS. The evaluation overwrites evaluation/results/report.json. The judge writes evaluation/results/ragas.csv. Run on a clean fixture index before altering documents.

For a partially completed judge run, use `.venv\Scripts\python -m evaluation.judge --resume` with the same evaluation/results/report.json, runtime evaluation database and evaluation/results/ragas.csv. This only retries missing answer scores. The judge spaces Gemini calls 4.3 seconds apart. For a fresh live security check use `.venv\Scripts\python -m tests.verify_security` against the local demo API on port 8000. It exercises document permissions, so use only synthetic data. To capture monitoring evidence, install `playwright==1.52.0` in the project environment and run `.venv\Scripts\python -m scripts.capture` with Microsoft Edge installed.

See [evaluation and evidence](docs/EVIDENCE.md) for verified results and remaining gaps.
