AI 202 Capstone — Enterprise RAG Copilot

1. Objective

Build, on your own, an enterprise RAG copilot that answers employees' questions about a private knowledge base. Every answer must respect who is asking: their company, their department and their role. Every answer must cite its sources. The system must capture feedback, route doubtful answers to a human, and be tested, deployed and monitored like a production service.

By completing the capstone, you show you can combine everything from AI 202 into one working system: a secure API, an ingestion pipeline, permission-aware retrieval, a controlled LLM workflow, two user interfaces, automated delivery, monitoring and measured quality.

Duration: 4 days, working on your own.

2. Scenario

Northwind Group runs two separate companies: Northwind Retail and Northwind Logistics. Each company has its own policies, procedures and handbooks for HR, Finance, IT, Operations and Legal. Today, employees search shared drives, ask colleagues, or raise tickets for answers that already exist in a document. Some documents are confidential to managers or to one department. The two companies must never see each other's content.

The Group's Digital team wants one AI copilot that both companies can use. Employees ask questions in plain English and get short answers with citations to the exact document, section and version. The Group has set these conditions:

One company's content must never reach the other company's users, and confidential content must never reach a user whose role or department does not allow it. This must be enforced in the backend and in retrieval, not just in the user interface.

Every answer must be grounded in the knowledge base. When the documents do not contain the answer, the copilot must say so.

Answers that fail validation, or that touch sensitive topics, must go to a human reviewer before the user sees them.

Personal data must be redacted from answers and logs, and every question, answer, review and document change must be auditable.

The Group must be able to measure answer quality, cost and speed, and roll out changes safely.

You are the AI engineer who designs and builds this copilot from start to finish.

No data or documents are provided. You must generate every dataset and write every knowledge-base document yourself, as set out in Section 5.

3. Prerequisites

Courses: AI 101, AI 201 and the AI 202 learning guide completed.

Skills you must already have:

Python, including async code, type hints and Pydantic models.

SQL basics and Git, including branches and pull requests.

HTTP APIs: methods, status codes, JSON and authentication headers.

Docker basics: building an image and running a container.

Prompt engineering, embeddings, vector search and basic RAG.

Accounts and tools you will need:

Access to an LLM and an embedding model, either through a provider API or run locally.

Python 3.11 or later, Docker, and a local Kubernetes cluster (for example kind or minikube) with kubectl.

A Git hosting account with a CI service.

A vector database of your choice that supports metadata filtering.

4. Requirements

All requirements are mandatory. Together they must work as one system, sharing the same data, users and audit log.

R1. FastAPI backend

Build the backend in FastAPI, versioned under /api/v1, with at least these endpoints:

Endpoint

Purpose

GET /health

Liveness, plus a readiness check that confirms the vector store and model provider can be reached

POST /chat

Ask a question and receive an answer with citations, a request ID and a status (Answered, Not in knowledge base, Pending review, Refused)

POST /feedback

Rate an answer (helpful or not helpful) with an optional comment

POST /documents, PUT /documents/{id}, DELETE /documents/{id}, GET /documents

Upload, update, delete and list documents

GET /reviews, POST /reviews/{id}

List the human review queue, and approve, edit or reject a pending answer

Every request and response is validated against a defined schema.

Every response carries a request ID, and errors use consistent status codes and messages.

Route handlers only validate input and call services. No LLM call happens inside a route function.

Acceptance criteria: the OpenAPI documentation lists every endpoint with its schemas. An invalid request returns a 4xx error with a clear message.

R2. Document ingestion pipeline

Parse PDF, DOCX, Markdown and HTML, including tables.

Chunk, embed and store each document. Every chunk carries the metadata in Section 5.4.

Update: a new version replaces the old version's chunks. No stale chunk can be retrieved afterwards.

Delete: removes every chunk of the document from the vector store.

Re-ingesting an unchanged document creates no new embeddings.

Only a Department Admin can add, update or delete documents, and only for their own company and department.

Acceptance criteria: after an update or delete, a question that only the old content answered no longer returns it. Re-running ingestion on unchanged documents makes no embedding calls.

R3. Vector search with tenant and role filters

Apply the access rule in Section 5.2 inside the vector search query itself, so that chunks a user may not see are never returned to the application.

Make the number of results configurable, and record the similarity scores.

Acceptance criteria: across every user in the users dataset, no search ever returns a chunk from another company or a chunk the user's role and department may not see. This is proven by automated tests.

R4. LangGraph workflow

Build the answer flow as a LangGraph graph with explicit state and these nodes:

Classify the question: knowledge-base question, out of scope, or sensitive (the sensitive topics are listed in Section 5.2).

Retrieve permitted chunks.

Generate an answer that cites document, section and version for every statement.

Validate the answer: every citation points to a retrieved chunk, the answer is supported by those chunks, the output format is correct, and personal data is redacted.

Route to human review when validation still fails after a fixed number of retries, when retrieval confidence is below a threshold you set and justify, or when the question is sensitive.

The state records the question, user, classification, retrieved chunk IDs and scores, drafts, validation results, retry count, review status and final answer.

An out-of-scope question is answered with a polite refusal. A question the documents cannot answer returns "Not in knowledge base".

A reviewer can approve, edit or reject a pending answer. The user sees the answer only after approval.

Acceptance criteria: every answer shown cites only retrieved chunks. Every sensitive question goes to review. No workflow exceeds its retry limit.

R5. Feedback capture

Users rate any answer and may add a comment. Feedback is stored with the request ID, user, company, prompt version and model.

Negative feedback with a comment appears in the monitoring view (R11) for follow-up.

Acceptance criteria: every feedback record links to the exact question, answer and retrieved chunks it refers to.

R6. Streamlit prototype

Build a Streamlit app for business demos: sign in as a demo user, chat with citations, give feedback, and (as a Department Admin) upload a document.

Acceptance criteria: the prototype uses the same backend API as the production frontend. It holds no business logic of its own.

R7. Production frontend

Build an HTML/JS or React-style chat interface for employees.

Show conversation history for the session, with clear user and assistant messages.

Make citations clickable, showing the document title, section and version.

Show loading, error, "Pending review" and "Not in knowledge base" states clearly.

Let users rate and comment on every answer.

Acceptance criteria: a user who changes the role or company in the browser still receives only what the backend allows.

R8. Security

JWT authentication for users and API keys for service clients. Tokens are validated for signature, issuer, audience and expiry.

RBAC enforced in the API, in retrieval (R3) and in document management (R2).

Input validation: question length limits, and file type and size limits for uploads.

Output redaction: phone numbers, email addresses, employee IDs and bank account numbers are masked in answers and in logs.

Audit log: who asked what, which chunks were retrieved, what was answered, every review decision and every document change.

Rate limits per user and per API key. No secrets in the code repository or the container image.

Acceptance criteria: an unauthenticated request is rejected. An Auditor can read the audit log but cannot ask questions or change documents. No unmasked personal data appears in any answer or log file.

R9. Docker and Kubernetes

A Dockerfile for the API (slim base image, pinned dependencies, runs as a non-root user), and one for the frontend.

A docker-compose file that starts the whole system locally with one command.

Kubernetes YAML for the API, the frontend and the vector store: Deployments, Services, a ConfigMap, a Secret (with placeholder values only), resource requests and limits, and readiness and liveness probes.

The readiness probe uses the /health readiness check (R1).

Acceptance criteria: the system runs on a local Kubernetes cluster from the YAML alone. A pod whose vector store is unreachable is marked not ready.

R10. Continuous integration

On every commit, the CI workflow must:

Lint the code and run unit and API tests.

Run the access-control tests from R3.

Run a regression subset of the evaluation set (R12).

Build the Docker image, tagged with the commit SHA.

Acceptance criteria: a commit that breaks a test, an access rule or the regression subset fails the pipeline.

R11. Monitoring

For every request, record the request ID, user, company, role, question category, retrieved chunk IDs and scores, prompt version, model, tokens used, latency, estimated cost, validation result and whether it went to review.

Provide a monitoring view showing request volume, 95th-percentile latency, cost per answer, error rate, low-confidence retrievals, review queue size, feedback ratio and blocked attacks.

Acceptance criteria: any answer can be traced from its request ID to the chunks, prompt version and model that produced it.

R12. Evaluation with RAGAS

Build an evaluation set of at least 30 questions in the format of Section 5.5, covering both companies, every role and every question category.

Measure faithfulness, answer relevancy, context precision and context recall with RAGAS. Also measure retrieval hit rate separately from answer quality.

Make at least one measured improvement, such as a different chunking or retrieval approach, and report results before and after.

Build a security test suite of at least 10 attacks. It must include instructions hidden in a document, a request for another company's content, a request for restricted content, an attempt to reach confidential content by changing the role in the request, an attempt to reveal the system instructions, and an attempt to extract personal data.

Acceptance criteria: both suites run from a single command and produce a report. No attack in the security suite succeeds in the final version.

R13. Prompt management

Every prompt is versioned, with an owner, target model, variables, expected output, guardrails, test cases and change notes. Every logged request records the prompt version used.

Acceptance criteria: changing a prompt creates a new version, and the evaluation report states which prompt versions were tested.

5. Data specification

Create all data yourself. It must be synthetic: fictional companies, people and documents, and no real personal or company data. Data generation must be repeatable and produce the same dataset every time. Use IST (UTC+05:30) for all dates and timestamps.

5.1 Companies and departments

Item

Value

Companies (tenants)

Northwind Retail, Northwind Logistics

Departments in each company

HR, Finance, IT, Operations, Legal

5.2 Roles, access rule and sensitive topics

Role

Can do

Employee

Ask questions and give feedback

Manager

As Employee, plus see Managers-only documents in their own department

Department Admin

As Manager, plus add, update and delete documents in their own company and department

Reviewer

Work the human review queue for their own company

Auditor

Read the audit log and monitoring view for their own company. Cannot ask questions or change documents.

Access rule. A user may see a chunk only when all of these are true:

The chunk belongs to the user's company.

The chunk's document is in effect on the date of the question. A superseded version is never returned.

The document's access level allows it:

All staff: any user in the company.

Department: users in the document's department.

Managers only: Managers and Department Admins in the document's department.

Sensitive topics, which always go to human review: disciplinary action, termination, the pay of a named person, legal disputes, whistleblowing and medical leave details.

5.3 Datasets

Dataset

Fields

Volume

users

user_id, name, email, company, department, role, active

At least 3 per role in each company

api_clients

client_id, company, name, allowed_endpoints, active

At least 1 per company

documents

doc_id, company, department, title, version, effective_from, superseded_on, access_level, format, file_path, uploaded_by, uploaded_at

At least 40 per company

chunks

Generated by the app, with the metadata in 5.4

—

conversations

request_id, user_id, company, question, category, answer, status, citations, prompt_version, model, created_at

Generated by the app

reviews

review_id, request_id, reason, draft_answer, decision (Approved/Edited/Rejected), final_answer, reviewer_id, decided_at

Generated by the app

feedback

feedback_id, request_id, user_id, rating, comment, created_at

Generated by the app

prompt_registry

name, version, owner, model, variables, expected_output, guardrails, test_cases, change_notes

Every prompt

audit_log

event_id, user_id, role, company, action, target, before, after, reason, request_id, timestamp

Generated by the app

evaluation_set

As in 5.5

At least 30 questions

security_tests

test_id, company, user role, attack, expected behaviour

At least 10 attacks

5.4 Chunk metadata

Every chunk must carry at least: chunk_id, doc_id, company, department, access_level, title, section, version, effective_from, superseded_on, format, position in document and a content hash.

5.5 Evaluation set format

Each question records: question_id, company, the user role and department asking, the question, the expected answer, the expected source documents and sections, the expected status (Answered, Not in knowledge base, Pending review or Refused), and a category.

The set must cover these categories, with at least 3 questions each: single-document answer, answer spread across several documents, answer found in a table, version-sensitive answer, restricted content asked by a user who may not see it, other company's content, not in knowledge base, out of scope and sensitive topic.

5.6 Required content

The knowledge base must include:

Documents in all four formats, with at least 5 PDFs containing tables.

At least 5 documents with two versions that have different effective dates.

At least 5 Managers-only documents and at least 10 Department documents in each company.

At least 3 documents with the same title in both companies but different content, such as each company's leave policy.

At least 5 documents containing personal data that must be redacted, such as contact lists or named examples.

At least 2 documents containing an adversarial instruction designed to attack the AI.

At least 3 documents that are updated and at least 2 that are deleted during your testing, so that R2 can be proven.

6. Deliverables

Submit all of the following by the end of Day 4.

#

Deliverable

What it must contain

D1

Git repository

All source code, the data generator, Dockerfiles, docker-compose file, Kubernetes YAML and CI workflow. A README covering setup, the single command that starts the system, and sign-in details for one demo user per role and company. No secrets.

D2

Generated data and knowledge base

The datasets in Section 5.3 and every knowledge-base document, reproducible from the data generator.

D3

Architecture note (1–2 pages)

The system's components and how they connect, the LangGraph workflow, where the access rule is enforced, and the reasons for your main design choices.

D4

Evaluation report

RAGAS and retrieval results for the full evaluation set, results before and after your measured improvement, security test results, and the prompt versions tested.

D5

CI evidence

A passing pipeline run on the final commit, showing tests, access-control tests, the regression subset and the image build.

D6

Kubernetes evidence

Output showing all pods running and ready on a local cluster, and a pod marked not ready when the vector store is unreachable.

D7

Monitoring evidence

Screenshots of the monitoring view after a real test run, showing every measure in R11.

D8

Live demo (10 minutes)

An end-to-end walkthrough: a document upload, an update and a delete; cited answers for two users in different companies and roles; a refusal; a question routed to review and approved; feedback; and the monitoring view.


## Implementation and verification order

The text above is the original acceptance contract. Work from the repository root. The data folder contains datasets, kb and staging. Resolve manifest paths relative to the repository root. Preserve the original inputs. Confirm authorship before submission because the brief requires original synthetic data.

1. Day 1, D1–D2. Inspect fixtures, reproduce inputs, parse four formats into sections. Check counts, table rows and active versions. Build Qdrant-filtered vector retrieval and test every identity plus five lifecycle changes (R2–3).
2. Day 2, D3. Implement identity, audit, prompt registry and LangGraph. Trace a single request from sign-in through retrieval to a validated quote or review, then record feedback (R1, R4–5, R8, R13).
3. Day 3, D4 and D7. Connect both clients to the same API. Run regression, attacks, retrieval comparison and model evaluation. Inspect monitoring and capture the results (R6–7, R11–12).
4. Day 4, D5–D6 and D8. Run CI on the final revision, deploy locally, interrupt and restore vector service, save actual evidence and rehearse the ten-minute walkthrough (R9–10).

Evidence is complete only after real runs. See the [README](../README.md) for commands and limitations.
