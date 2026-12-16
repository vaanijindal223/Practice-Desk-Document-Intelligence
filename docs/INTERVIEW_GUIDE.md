# Interview Guide

Everything here maps to the actual code in this repository.

## 60-second introduction

"Practice Desk is a multi-tenant document-intelligence app for accounting firms. A
firm has client workspaces, and users have roles: owner, admin, accountant or client.
Users upload invoices, registers, agreements and scans. The FastAPI backend validates
and stores the file, deduplicates by SHA-256, and puts a job in a SQLite-backed queue.
A background worker extracts text with PyMuPDF, OCRs only scanned or image pages with
Tesseract, parses invoice fields and rows, reconciles totals, and indexes chunks into
SQLite FTS5. When a document becomes Ready, the workspace index version increments
atomically. Users can ask questions; retrieval uses BM25, answers are grounded in the
retrieved passages only, and every answer cites the source document and page through
authorized endpoints. The Streamlit frontend only talks to the REST API. It runs on
one backend replica because SQLite is embedded; the HLD documents how it would move
to PostgreSQL, object storage and distributed workers."

## Motivation

Accounting review is repetitive but high-stakes: a wrong total or a missed clause
matters. The goal is not a black box that "reads" documents, but a system that keeps
evidence for every number, flags uncertainty honestly, and never changes what a
document says.

## End-to-end workflow

1. User logs in → JWT.
2. Upload → validation → SHA-256 → dedupe → document + job rows → immediate response.
3. Worker claims the job with a lease → extraction → parsing → indexing.
4. Index publication + Ready status + index version bump in one transaction.
5. Chat → authorization → cache key → FTS5/BM25 → grounded answer → citations.

## Technology justification

- **FastAPI**: typed Pydantic contracts, automatic OpenAPI docs, fast to build.
- **SQLite**: zero-ops, transactional, FTS5 gives BM25 for free; perfect for one replica.
- **Streamlit**: fastest way to build an accountant-friendly UI without a JS stack.
- **PyMuPDF/pdfplumber/Tesseract**: free, local, and good at their specific jobs.
- **No vector DB / LangChain**: unnecessary complexity at this scale.

## Key explanations

### Frontend and backend communication
The frontend calls REST endpoints with `Authorization: Bearer`. It stores the token
in `st.session_state` (per user session) and never caches user data globally.

### Database design
Firms → memberships → workspaces → assignments → documents → jobs/pages/fields/
rows/flags/chunks → FTS5 → chat. `UNIQUE(workspace_id, content_hash)` dedupes;
`index_version` invalidates caches; `chunks_fts` is kept in sync by triggers.

### Authentication and authorization
bcrypt hashes, JWT HS256. Every request resolves the object to its firm and checks
membership plus workspace assignment/role. Foreign object IDs return 403, so changing
an ID in the URL does not help an attacker.

### Firm and client isolation
Two layers: firm membership and workspace assignment. Clients can upload/chat/read
in their workspace but cannot retry jobs or manage the firm.

### OCR workflow
Page-by-page. Text pages skip OCR. Scanned pages are rendered, preprocessed
(grayscale, deskew, threshold) and OCR'd. Mixed pages OCR only image regions. This is
why the 24-page agreement dropped from ~111 s to ~0.8 s.

### Invoice parsing and table extraction
pdfplumber tables plus text-block heuristics; header rows are carried across pages;
missing values stay null; rows are compared with the displayed total and a warning is
stored on mismatch without changing the total.

### Background processing
Persistent queue in SQLite. Claiming sets a lease. The worker processes extraction
then indexing. Statuses: queued, processing, ready, failed; stages: extraction,
indexing.

### SHA-256 deduplication
Hash the bytes before insert; the unique constraint handles concurrent duplicates;
same name with different bytes stays a separate document.

### Retry and restart recovery
Max 3 attempts, then failed. Expired leases are requeued on startup; retries are
idempotent because indexing deletes old chunks first.

### FTS5 and BM25
Small chunks with section/context; normalized query; BM25 ranking; light expansion and
context retrieval around the best hits.

### Evidence-backed answers and citations
The model (if configured) sees only retrieved passages and is instructed to answer
only from them. The extractive fallback quotes the best passages. Evidence carries
document name, page, section and anchor; citation and preview endpoints re-check
authorization. Unsupported questions return "Not found in the indexed documents."

### Query caching and invalidation
Key = firm, workspace, question, document filter, index version, retrieval version,
model version. TTL 300 s, max 64 entries. Index version changes → old entries can
never be hit.

### Deployment
Backend: Railway Docker service + volume at `/data`. Frontend: Streamlit Community
Cloud with `BACKEND_URL` in secrets. One backend replica.

### Production scalability
See the HLD: PostgreSQL, object storage, distributed queue, stateless API replicas,
shared cache, fair per-firm scheduling. Capacity math is included for 5,000
accountants, 500 concurrent users, 10k docs/day and 50k queries/day.

## Likely questions and concise answers

1. **Why SQLite?** Zero-ops embedded DB with WAL concurrency and FTS5/BM25; ideal for a single-replica prototype with a clear PostgreSQL migration path.
2. **Why not Redis/Celery?** One worker and one DB are enough at this scale; the SQLite queue is persistent and transactional. Less infrastructure to explain.
3. **How do you stop one firm reading another's documents?** Every document is resolved to its firm and the caller's membership/assignment is checked; foreign IDs get 403.
4. **What if a user guesses a document ID?** IDs are UUIDs, and access still requires membership; guessing gains nothing.
5. **How do you handle duplicate uploads?** SHA-256 plus `UNIQUE(workspace_id, content_hash)`; the existing record is returned.
6. **Same filename, different content?** Different hash → separate document; the name is just metadata.
7. **What happens if the worker crashes mid-job?** The lease expires; startup recovery requeues it; attempts are preserved.
8. **Are retries safe?** Yes: indexing deletes the old chunks for that document before inserting, so no duplicate search rows.
9. **Why is a document not searchable while Processing?** Its chunks and Ready status are committed together; incomplete indexes are never published.
10. **How does cache invalidation work?** The workspace `index_version` is part of the key and increments when the index changes.
11. **What if the LLM is down?** The extractive fallback answers from the same evidence.
12. **How do you prevent prompt injection from documents?** Document text is passed as untrusted data, the model is told to answer only from evidence, and citations are validated against retrieved passages.
13. **How do you know an answer is cited correctly?** Evidence items come from the retrieved chunks themselves, not from model output.
14. **Why flag handwriting instead of guessing?** Inventing numbers on an invoice is worse than asking a human to review.
15. **How does OCR performance scale?** Only scanned/image pages are OCR'd, one page at a time, concurrency bounded.
16. **How are totals checked?** Rows + taxes/adjustments vs. displayed total; mismatch → warning; total never rewritten.
17. **What formats are supported?** PDF, PNG, JPEG; multi-page and multi-file.
18. **How do uploads stay safe?** Extension, signature, size and page limits; sanitized names; stored under the data dir, never served statically.
19. **Why is the frontend separate?** Streamlit Cloud can host it for free while the backend needs persistent storage.
20. **What is the biggest limitation?** Handwriting accuracy and the single-replica SQLite design.
21. What would you change first for 10x traffic? PostgreSQL + object storage, then a distributed queue; the API is already stateless per request.
22. **How is multi-tenancy enforced in the schema?** `firm_memberships` and `workspace_assignments`, with FKs cascading from firms and workspaces.
23. **How do you test isolation?** Pytest registers users in different firms and asserts 403 on cross-firm reads/writes (EV-01, EV-09, EV-10).
24. **How do you test restart recovery?** Force a job to processing, run `recover_interrupted_jobs()`, assert the document is queued (EV-13).
25. **How do you test an unfamiliar layout?** Generate a synthetic PDF with different labels and assert vendor/invoice number extraction (EV-12).
26. **How is the demo seeded?** An idempotent script creates two firms, workspaces, users and roles; the password comes from an env var.
27. **Why JWT instead of server sessions?** Stateless auth fits the REST frontend/backend split; logout is client-side token discard.

## File-by-file walkthrough

| File | What to say |
|---|---|
| `backend/main.py` | App wiring, CORS, `/health`, lifespan starts/stops the worker |
| `backend/config.py` | All knobs from env vars; defaults for local dev |
| `backend/database.py` | The schema, WAL/busy timeout, FTS triggers, transaction helper |
| `backend/auth.py` | Hashing, JWT, current-user dependency, firm/workspace checks |
| `backend/models.py` | Pydantic contracts for requests/responses |
| `backend/worker.py` | Claim with lease → extract → index → retry/recover |
| `backend/routes/*.py` | Thin HTTP layer; authorization in each handler |
| `backend/services/extraction.py` | Per-page text/OCR/table pipeline |
| `backend/services/ocr.py` | Preprocessing + Tesseract |
| `backend/services/invoice_parser.py` | Fields, rows, totals, warnings |
| `backend/services/indexing.py` | Chunking and atomic FTS publication |
| `backend/services/retrieval.py` | Query normalization, BM25, context |
| `backend/services/chat.py` | Grounded answer, conflicts, no-answer |
| `backend/services/cache.py` | Bounded TTL cache |
| `frontend/app.py` | Pages and session state |
| `frontend/api_client.py` | REST calls with the session token |
| `tests/test_workflow.py` | 14 end-to-end checks |

## If asked to make a change

- **New invoice field:** extend `invoice_parser.py` and the schema/`ExtractionOut`.
- **Better retrieval:** tune the query normalization and ranking in `retrieval.py`.
- **Different cache policy:** `cache.py` plus the key builder (version/config values).
- **Add a role rule:** `auth.py` authorization helper and the route that uses it.
- **Faster OCR:** preprocessing in `ocr.py`; page-selection logic in `extraction.py`.
- **New endpoint:** a model in `models.py`, a handler in `routes/`, and an authorization check.
