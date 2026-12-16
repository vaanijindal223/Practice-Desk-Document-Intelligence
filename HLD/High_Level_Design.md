# High-Level Design — Practice Desk: Document Intelligence for Accountants

## 1. Problem statement

Accounting firms receive invoices, registers, agreements and scanned paperwork in
many formats. Reviewing them is slow, error-prone and hard to audit. Practice Desk is a
multi-tenant document-intelligence web app that ingests those documents, extracts
structured data with page-level evidence, indexes them for search, and answers
questions with citations back to the exact page and passage.

## 2. Objectives

1. Securely serve multiple independent accounting firms from one deployment.
2. Ingest PDF/PNG/JPEG documents asynchronously and extract text, tables and invoice
   fields with evidence (document ID, page, bbox/anchor, confidence).
3. Make every ready document searchable and answer natural-language questions with
   verifiable citations.
4. Stay explainable: no black-box answers, no invented totals, explicit warnings.
5. Run on a minimal, cheap stack (SQLite + one FastAPI service + Streamlit).

## 3. Functional requirements (implemented)

- Registration, login, logout, JWT sessions.
- Firms, client workspaces, memberships (owner/admin/accountant/client) and
  workspace assignments.
- Strict per-firm and per-workspace authorization on every document, citation,
  preview, export, retry and chat endpoint.
- Multi-file upload with type/size validation, SHA-256 deduplication and immediate
  acknowledgement; persistent SQLite job queue; bounded worker with leases, retries
  and restart recovery.
- Text extraction (PyMuPDF), table extraction (pdfplumber), OCR for scanned/mixed
  pages (Tesseract + OpenCV/Pillow), handwriting flags.
- Invoice fields, line items, totals reconciliation with warnings, JSON export.
- FTS5/BM25 retrieval, extractive or Gemini-backed grounded answers, citation
  endpoints, bounded TTL cache with index-version invalidation.
- Streamlit UI: dashboard, upload, documents + extraction viewer, chat, workspace
  management, demo guide.

## 4. Non-functional requirements

| Area | Requirement |
|---|---|
| Security | Hashed passwords (bcrypt), signed JWT, server-side authorization on every request, no public file URLs |
| Isolation | Firm-scoped data access; workspace membership enforced; cross-firm access returns 403 |
| Reliability | Jobs survive restart; failures isolated per document; retries idempotent |
| Performance | Upload acknowledged immediately; retrieval in milliseconds for demo corpora; page-at-a-time OCR |
| Scalability (prototype) | One backend replica, SQLite WAL, horizontal scale path documented |
| Explainability | Every field/row/answer carries page-level evidence |
| Cost | Free/local components; paid AI optional and server-side only |

## 5. Implemented system architecture (prototype)

```mermaid
flowchart TB
    U[User Browser] -->|HTTPS| S[Streamlit Frontend]
    S -->|"REST + JWT"| F[FastAPI Backend]
    F --> A[Auth & Authorization]
    F --> J[(SQLite Job Queue)]
    W[Background Worker] -->|claim jobs with leases| J
    W --> E[Extraction / OCR / Invoice parser]
    W --> I[Indexing - FTS5 chunks]
    F --> D[(SQLite - WAL)]
    E --> D
    I --> D
    D --> V[(Persistent Volume - /data)]
```

Implemented as one FastAPI process plus an in-process worker thread, one SQLite
database in WAL mode, and a separate Streamlit frontend. Locally the backend is
`http://127.0.0.1:8000` and the frontend `http://127.0.0.1:8501`.

## 6. Frontend/backend communication

- The Streamlit frontend only renders and calls the REST API (`frontend/api_client.py`).
- The JWT is kept per user session in `st.session_state`; nothing user-specific is put
  in global caches.
- All authorization happens on the backend: the frontend never decides who can see a
  document.
- Switching workspace clears the previous workspace's chat context.

## 7. Upload workflow

1. Validate extension, file signature, size (`PRACTICE_MAX_UPLOAD_BYTES`) and pages.
2. Sanitize the filename; store bytes under the data directory with a generated name.
3. Compute SHA-256; if `(workspace_id, content_hash)` already exists, return the
   existing document (`duplicate: true`).
4. Insert `documents` (queued) and `jobs` row in one transaction.
5. Return immediately with document/job IDs.

## 8. Background processing

- The worker polls the queue, claims a job by setting `state=processing` and a lease
  (`lease_until`), and processes it through `extraction` then `indexing` stages.
- On success the document becomes `ready` and the workspace `index_version` is
  incremented atomically with index publication.
- On failure, attempts increment; up to 3 attempts, then `failed` with a meaningful
  error and stage.
- On startup `recover_interrupted_jobs()` requeues expired-lease jobs.

## 9. OCR and extraction

- PyMuPDF per page: text, blocks, reading order, bboxes.
- Scanned pages (low selectable text) are rendered and OCR'd with preprocessing.
- Mixed pages: only image regions are OCR'd; clean text pages are skipped, which is
  why the 24-page agreement takes ~0.8 s instead of ~111 s.
- pdfplumber for tables; rows keep column order, page number and anchors.
- Handwritten text is transcribed conservatively or flagged for review; optional
  Gemini vision is used only for regions local OCR cannot handle, with timeouts.

## 10. Indexing and retrieval

- Chunks (paragraphs, rows, clauses) with section, context and page metadata.
- FTS5 virtual table kept in sync by triggers; BM25 ranking.
- Query normalization, expansion/reranking, then context expansion.
- Answers are grounded in retrieved passages only; unsupported questions return
  "Not found in the indexed documents."

## 11. Chat and citations

- Answers list evidence with source document name, 1-based page, section and anchor.
- `/api/documents/{id}/citation` and `/preview` are authenticated and authorized.
- Conflicting evidence (agreement vs. notice) is shown together with the distinction.

## 12. Firm and client isolation boundaries

- Firm boundary: `firm_memberships`; a user only sees firms they belong to.
- Workspace boundary: `workspace_assignments`; accountants/clients only see assigned
  workspaces, admins/owners can manage the firm.
- Object boundary: every document/chat/citation request resolves the document to its
  workspace and firm and checks membership (403 otherwise).
- IDs supplied by the client are never trusted.

## 13. Security

- bcrypt password hashing; JWT HS256 with server-side secret.
- No public static file serving: files are streamed through authorized endpoints.
- Upload validation (type, signature, size), sanitized names.
- Retrieved document content is treated as untrusted data in prompts.
- Secrets via environment variables / Streamlit secrets; never committed.

## 14. Storage

| Data | Location |
|---|---|
| Database (firms, users, docs, jobs, chunks, chat) | SQLite file, WAL mode |
| Original uploads | data/uploads directory on the same volume |
| Search index | FTS5 inside the same database |
| Extracted text/JSON | SQLite tables (`document_pages`, `invoice_fields`, …) |

In deployment the volume is mounted at `/data` on Railway.

## 15. Deployment architecture

```mermaid
flowchart LR
    R[Reviewer Browser] -->|HTTPS| ST[Streamlit Community Cloud]
    ST -->|HTTPS REST| RA[Railway Service - FastAPI + Worker]
    RA --> PV[(Railway Volume /data - SQLite + uploads)]
```

- Backend container installs Tesseract and runs `entrypoint.sh` (uvicorn on
  `0.0.0.0:$PORT`) with the worker in the same process.
- Frontend on Streamlit Community Cloud with `BACKEND_URL` in secrets.
- One backend replica because of SQLite.

## 16. Failure handling

- Per-job isolation and bounded retries; lease expiry recovery.
- Duplicate uploads collapse to one row via a unique constraint.
- Incomplete indexes are never published: chunks and status are committed together.
- If the LLM is unavailable, the extractive fallback answers.
- Health endpoint for platform checks.

## 17. Production scaling strategy (proposed, not provisioned)

### Illustrative assumptions

5,000 registered accountants, 500 concurrent active users, 10,000 uploaded documents
per day, 50,000 queries per day.

### Capacity estimates

**Document inflow.** 10,000/day = 417/h average. Assuming business-hour
concentration at 5× average, peak ≈ 2,000/h ≈ 0.56 docs/s (short bursts of ~5 docs/s).

**OCR capacity.** Assume 6 pages per document, 20% needing OCR, 2 s per OCR page,
0.1 s per text page:
- per document ≈ 6×0.1 + 1.2×2 ≈ 3 CPU-seconds
- 10,000 docs/day ≈ 30,000 CPU-s ≈ 8.3 CPU-hours/day (< 1 vCPU average)
- at 5× peak ≈ 2 vCPU sustained
- Provision 4 workers × 2 vCPU = 8 vCPU for 4× peak headroom and fairness.

**Queue depth and oldest job age.** With workers ≥ arrival rate × service time
(0.56 × 3 ≈ 1.7), steady-state depth stays below ~50. Target p95 oldest queued job
age < 60 s, alert at 10 min. Worst-case 24-page dense agreement ~60 s slot.

**Query traffic.** 50,000/day = 0.58 QPS average, ~3 QPS at 5× peak. Each query is
BM25 + light ranking (~10–50 ms CPU), so 3 QPS needs well under 1 vCPU; the 500
concurrent users are mostly idle between requests. Target p95 < 2 s including LLM.

**Storage.** Average 500 KB original → 5 GB/day raw, ~0.5 GB/day extracted text/JSON,
~0.1 GB/day FTS overhead ≈ 5.6 GB/day ≈ 170 GB/month. With a 180-day hot retention and
compressed originals, ~1 TB steady state; object storage (~$0.02/GB-month) ≈ $20/month.

**Error rates.** Target < 1% failed jobs after retries; alert if > 5% or if the
failure rate of a single dependency (LLM) exceeds 10%.

**Per-firm quotas and fair scheduling.** Max 2 concurrent OCR jobs per firm,
round-robin firm scheduling, per-firm daily upload quotas, and separate query
concurrency limits so one firm cannot starve others.

**Dependency timeouts.** LLM 8 s with 2 retries; DB busy timeout 5 s; OCR per page
bounded; job lease 180 s.

**Cost optimization.** OCR only needed pages, cache repeated questions, extractive
fallback avoids LLM cost, compress/retain originals with lifecycle rules, scale
workers to queue depth.

### Migration path

| Prototype | Production |
|---|---|
| SQLite WAL | PostgreSQL (+ managed FTS or OpenSearch for search) |
| Local/Railway volume | Object storage (S3-compatible) for originals and page images |
| In-process SQLite queue | Distributed queue (Redis/SQS) with separate worker pool |
| Single FastAPI replica | Stateless API replicas behind a load balancer |
| In-process TTL cache | Shared cache (Redis) keyed by index version |
| Single worker thread | Autoscaled OCR workers with per-firm fair scheduling |

These are proposals with stated assumptions; no production infrastructure was
provisioned for this assignment.

## 18. Cost trade-offs

- SQLite + one service is nearly free and simple, at the cost of a single replica.
- Tesseract is free but weaker on handwriting; Gemini is optional and paid per use.
- Extractive fallback keeps the demo free and reliable; a model improves fluency.
- Railway volume storage is cheap at demo scale; object storage is needed at scale.
