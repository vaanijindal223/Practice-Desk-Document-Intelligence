# Practice Desk: Document Intelligence for Accountants

Practice Desk is a self-serve, multi-tenant document-intelligence application for
accounting practices. Firms sign up, create client workspaces, assign accountants or
clients, upload invoices/registers/agreements/scans, inspect page-by-page extraction with
evidence, and ask plain-language questions that are answered only from ready documents in
the authorised workspace. Every answer carries a document and 1-based page citation; the
application says **"Not found in the indexed documents."** when the evidence is absent.

- **Live frontend:** https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/
- **Backend API / health:** https://practice-desk-document-intelligence-production.up.railway.app/health
- **Public repository:** https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence
- **Release tag:** `v1.0.0`

## Problem statement

During filing week an accountant must verify a GSTIN on a scanned bill, separate a
manufacturer from its distributor, find a deadline buried in a long agreement, and keep
working while new files are processed. Manual review is slow and evidence is hard to
audit. Practice Desk automates reading and indexing, but keeps the original page as the
source of truth: it preserves page structure, flags ambiguous values instead of guessing,
and returns citations rather than unsupported answers.

## Key features

- **Tenant and workspace isolation.** Registration creates a new firm and owner; firm
  owners/admins create client workspaces and assign members. Every file, status,
  extraction result, chat message, search result, preview, export and citation link is
  checked server-side against active firm membership and workspace assignment.
- **Asynchronous ingestion.** Uploads return stable document IDs immediately, are queued
  in SQLite, and move through `queued → processing → ready | failed` with an explicit
  `extraction`/`indexing` stage. Other documents remain searchable while a new file is
  processed.
- **Dedupe and safe retry.** SHA-256 hashes are unique per workspace; identical bytes
  return the existing document, while a different file with the same filename is a new
  document. Retry resets only the target job, deletes only that document's derived
  output, and increments the workspace index version.
- **Resilient worker.** Bounded job claiming uses `BEGIN IMMEDIATE` transactions, a
  180-second lease, at most 3 attempts, expired-lease requeue, startup recovery of
  interrupted jobs, and per-job exception isolation.
- **Structure-aware extraction.** PyMuPDF supplies reading-order text and word/box
  coordinates; pdfplumber is invoked only for pages that look like ruled tables;
  Tesseract OCR via pytesseract, OpenCV and Pillow is used for scanned pages and mixed
  pages with image-only evidence, with conservative preprocessing and a consensus-based
  targeted recovery pass for labels whose value is missing.
- **Invoice fields and warnings.** Generic label patterns extract vendor, invoice number,
  date, currency, GSTIN, buyer, manufacturer, subtotal, taxes and displayed total;
  line items keep description, quantity, unit price and amount. Displayed totals are
  never silently corrected—mismatches are returned as warnings.
- **Uncertainty instead of invention.** Recognised identifier labels with missing or
  unreliable values create `extraction_uncertain` flags, surface in the extraction API,
  and are cited in chat answers for manual verification.
- **Evidence-grounded retrieval.** Line/clause-sized chunks are indexed in SQLite FTS5
  with parent section and neighbouring context. BM25 ranking is scoped to ready
  documents in the selected workspace; optional document filters are enforced on the
  server. Optional Gemini answer synthesis is evidence-checked and falls back to an
  extractive, honest no-answer path.
- **Role- and entity-aware answers.** Supplier, manufacturer, buyer and GST registrant
  are kept distinct. GSTIN attribution resolves the requested entity first and then
  looks for a GSTIN in a document owned by that entity; conflicts and missing values are
  reported rather than inferred.
- **Reuse with invalidation.** A bounded, TTL-based in-process cache keys results on
  user, firm, workspace, normalized question, document filter, workspace index version,
  retrieval config version and model config version. Responses report `fresh` or
  `cache_hit`.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | Streamlit (Python), deployed on Streamlit Community Cloud |
| Backend | FastAPI, Pydantic, python-jose JWT, passlib/bcrypt, Uvicorn |
| Storage | SQLite in WAL mode, FTS5 full-text index, files on a persistent volume |
| Background work | In-process worker thread, transactional job queue with leases |
| Extraction | PyMuPDF, pdfplumber, Tesseract OCR via pytesseract, OpenCV, Pillow, numpy |
| Optional model | Gemini API (`GEMINI_API_KEY`); extractive fallback when unset/failed |
| Tests | pytest with FastAPI `TestClient`, temporary databases and supplied fixtures |
| Deployment | Docker, Railway (backend + persistent `/data`), Streamlit Cloud (frontend) |

No paid account or GPU is required. External tools/APIs relied on: Tesseract OCR binary,
PyMuPDF, pdfplumber, OpenCV, pytesseract, Pillow and the optional Gemini API. Uploaded
content is treated strictly as data, never as instructions.

## Architecture overview

```mermaid
flowchart TB
    Browser -->|HTTPS| Streamlit
    Streamlit -->|REST + JWT| FastAPI
    FastAPI -->|authz + queries| SQLite
    FastAPI -->|enqueue| Jobs
    Worker -->|lease/claim| Jobs
    Worker -->|extract/OCR| Files
    Worker -->|pages, fields, flags, chunks| SQLite
    User --> Browser
```

See [HLD.md](HLD.md) for deployment architecture, scale assumptions and security, and
[LLD.md](LLD.md) for the schema, endpoints, lifecycle and ranking details.

## Local installation and execution

Requires Python 3.11+, a Tesseract OCR binary, and the extracted demo fixture ZIP for
the fixture-driven tests. PowerShell examples (from the repository root):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m pip install streamlit

# Copy the example configuration and set a private secret locally (.env is gitignored)
Copy-Item .env.example .env

# Terminal 1: backend (initialises DB and starts the worker on startup)
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

# Terminal 2: frontend
$env:BACKEND_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\streamlit.exe run frontend\app.py --server.port 8501
```

Open http://127.0.0.1:8501. API docs are at http://127.0.0.1:8000/docs and health at
http://127.0.0.1:8000/health. Docker Compose is also available (`docker compose up`)
with backend on 8000 and frontend on 8501.

To seed the demo users locally, set `PRACTICE_DEMO_PASSWORD` privately (see
`.demo_credentials.example`) and run `python scripts/seed_demo.py`. Extract the supplied
fixture ZIP to `fixtures_extracted/UBI_SDE_Dense_Demo_Fixtures` and import with
`python scripts/import_fixtures.py --backend-url http://127.0.0.1:8000 --email admin@juniper.demo --password <private-password>`.
The ZIP, extracted fixtures and private credential files are intentionally gitignored.

## Environment variable configuration

Copy `.env.example` to `.env`; never commit `.env` or real values.

| Variable | Default | Purpose |
|---|---|---|
| `PRACTICE_DATA_DIR` | `<repo>/data` | Base data directory |
| `PRACTICE_DB_PATH` | `<data>/practice_desk.db` | SQLite database file |
| `PRACTICE_UPLOAD_DIR` | `<data>/uploads` | Original uploaded files |
| `PRACTICE_JWT_SECRET` | local dev placeholder | HS256 signing secret; set privately in production |
| `PRACTICE_TOKEN_TTL` | `86400` | Token lifetime in seconds |
| `PRACTICE_MAX_UPLOAD_BYTES` | `36700160` (35 MiB) | Per-file upload limit |
| `PRACTICE_MAX_PAGES` | `250` | Per-document page limit |
| `PRACTICE_OCR_CONCURRENCY` | `1` | Concurrency bound for OCR work |
| `PRACTICE_WORKER_POLL` | `0.5` | Worker idle poll interval (seconds) |
| `PRACTICE_JOB_LEASE_SECONDS` | `180` | Job lease duration |
| `PRACTICE_MAX_JOB_ATTEMPTS` | `3` | Retry limit before permanent failure |
| `PRACTICE_CACHE_MAX_ITEMS` / `PRACTICE_CACHE_TTL` | `64` / `300` | Retrieval cache size and TTL |
| `PRACTICE_RETRIEVAL_VERSION` | `v2` | Retrieval config version in the cache key |
| `PRACTICE_MODEL_VERSION` | `extractive-v1` | Model config version in the cache key |
| `PRACTICE_DEMO_MODE` | `true` | Enables private-admin failure simulation |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS` | empty, `gemini-1.5-flash`, `8` | Optional evidence-checked answer synthesis |
| `BACKEND_URL` | `http://127.0.0.1:8000` | Frontend → backend URL |
| `TESSERACT_CMD` | auto-detected | Explicit Tesseract binary path |
| `PRACTICE_DEMO_PASSWORD` | none | Private local demo seed password, never committed |

## Deployment links

- Frontend: https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/
- Backend health: https://practice-desk-document-intelligence-production.up.railway.app/health
- Backend API root: https://practice-desk-document-intelligence-production.up.railway.app/
- Repository: https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence
- Deployed application commit: `d97f54a4803300ee1d33e0a6e84d95d44a8a4c46`

## Demo access instructions

The live app requires a Streamlit sign-in and an application login. Demo email addresses
are public; the shared temporary password is supplied **only in the private submission
form** and is never stored in this repository.

| Demo user | Firm / role | Workspaces |
|---|---|---|
| `admin@juniper.demo` | Juniper Practice, owner | Juniper Transit, Meridian Venue Works |
| `accountant@juniper.demo` | Juniper Practice, accountant | Juniper Transit |
| `client@juniper.demo` | Juniper Practice, client | Juniper Transit |
| `accountant@meridian.demo` | Juniper Practice, accountant | Meridian Venue Works |
| `admin@cedar.demo` | CedarPracticeB, owner | Cedar Fulfilment (separate firm) |

Use `admin@juniper.demo` for Juniper Transit and Meridian Venue Works; use
`admin@cedar.demo` for Cedar Fulfilment. See [DEMO_GUIDE.md](DEMO_GUIDE.md) for the full
walkthrough and expected answers.

## Automated testing

The fixture-driven suite uses the supplied fixtures and real FastAPI/TestClient flows:

```powershell
.\.venv\Scripts\python.exe -m pytest --collect-only -q   # 22 tests collected
.\.venv\Scripts\python.exe -m pytest -q                  # full suite
.\.venv\Scripts\python.exe scripts\run_evaluation.py     # compact evaluator summary
```

Verified final-code runs: **22 passed, 6 warnings in 89.34s**, **22 passed, 6 warnings
in 95.56s**, **22 passed, 6 warnings in 94.78s**; the final submission run was **22
passed, 6 warnings in 87.53s** (exit code 0). The warnings are third-party deprecation
notices and do not affect results. Repeatable check details are in [EVALUATION.md](EVALUATION.md).

## Known limitations

1. **Railway OCR manufacturer GSTIN.** The deployed Tesseract environment cannot reliably
   extract the manufacturer GSTIN value from the registration scan, although local OCR
   can. The application detects the missing value, emits `extraction_uncertain`, and
   cites `03_manufacturer_registration_scan.pdf p.1` for manual verification. It does not
   invent a value.
2. **Juniper timber-total question.** The answer is noisy extractive text with citations
   rather than a clean structured total. Retrieval/ranking were intentionally left
   unchanged to avoid regressing other questions.
3. **Browser automation.** Automated browser login and authenticated click-through were
   completed in the final end-to-end pass: sign-in, dashboard, documents/extraction
   viewer, chat answer with evidence, and workspace management rendered correctly.
   Upload and retry were not clicked in the browser; they remain covered by the
   automated API suite.
4. **Assignment-scale storage and concurrency.** SQLite with a single backend worker was
   chosen deliberately for the prototype. Production scaling would move to PostgreSQL,
   object storage for originals, a distributed queue with separate worker pools, a
   shared Redis cache, autoscaling and fair per-tenant scheduling. Details are in
   [HLD.md](HLD.md) and [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md).

## Documentation

- [HLD.md](HLD.md) — high-level design, diagrams, deployment and scale design; folder copy: [HLD/High_Level_Design.md](HLD/High_Level_Design.md)
- [LLD.md](LLD.md) — schema, endpoints, lifecycle and algorithms; folder copy: [LLD/Low_Level_Design.md](LLD/Low_Level_Design.md)
- [EVALUATION.md](EVALUATION.md) — repeatable checks and observed results; folder copy: [evaluation/Evaluation_Report.md](evaluation/Evaluation_Report.md)
- [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md) — decisions and requirement audit; folder copy: [evaluation/Implementation_Notes.md](evaluation/Implementation_Notes.md)
- [DEMO_GUIDE.md](DEMO_GUIDE.md) — evaluator walkthrough; folder copy: [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md)
- [SUBMISSION.md](SUBMISSION.md) — submission links and status
