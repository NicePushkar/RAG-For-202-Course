# Northwind copilot

## Trace one answer

```text
Employee web app / Streamlit
           |  HTTPS in deployment, local HTTP in demo
       FastAPI /api/v1 ---- SQLite (conversations and events)
           |
       LangGraph
       classify -> retrieve -> generate -> validate -> finish
                                 ^            |
                                 +-- retry ---+
          BGE on CPU -> Qdrant             Gemini API
```

The API verifies a signed JWT and resolves its subject against the active synthetic roster. A service key maps to a client with an endpoint allowlist. The client cannot choose a company or role in chat. The shared demo password is appropriate only for a private walkthrough. Use unique passwords through PASSWORDS or an identity provider before wider access.

An admin submits a title, access level, format and base64 body. The server derives company and department. It reads the four file formats, flattens table rows, masks common identifiers and splits numbered sections. Each section becomes a 768-dimensional normalized BGE vector. Qdrant stores metadata alongside each vector. A file digest avoids duplicate work. A separate initialization marker prevents a restart from restoring deleted documents. Updates embed first, remove old points, then insert replacements. These are two operations with a short availability gap. The write lock assumes one API process.

## Where access is enforced

Qdrant receives the question vector and a filter in the same request. The outer conditions require the correct tenant and a half-open effective interval. The alternatives allow all-staff material or the caller’s department with the appropriate level. Department Admin and Manager can include managers-only material. A service client has no department and sees all-staff material only. An Auditor cannot chat. Reviewers can chat because evaluation cases EV-004 and EV-027 use that role. The separate company review queue displays evidence selected for the requester, as required for oversight.

## Why the model selects text

The generator sends only the masked question and permitted evidence to Gemini. It requests up to three passage indexes. The validator checks type, bounds and count. The server renders verbatim quotes and attaches the matching document, section, version and content hash. This makes invented citations impossible on this path. A quote can still be irrelevant or incomplete, especially for a table lacking its header. RAGAS and human review check a different property than format validation.

Invalid outputs get two retries. Sensitive classifications, invalid final drafts and weak positive matches enter review. An empty selection means no answer was found. The initial 0.55 cosine cutoff is a conservative demo setting, not a calibrated probability. Reviewers edit by choosing evidence numbers. Approval rechecks source hashes. The original requester polls for the decision. The reference ID joins feedback and decisions to the stored state, allowing an auditor to reconstruct the path.

## Operational boundaries

This is a single-instance local teaching deployment. Regular expressions cover common sensitive questions and identifier patterns. They cannot guarantee recognition of every paraphrase or identifier. Qdrant must stay on an isolated network. Restrict the database volume and protect backups. For production, add identity federation, per-tenant encryption and retention controls, upload scanning, distributed rate limits and transactional document publication. Use a held-out set to calibrate confidence. Record the actual Gemini pricing for the account before claiming cost measurements.
