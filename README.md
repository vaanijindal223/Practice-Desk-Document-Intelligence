# Practice Desk: Document Intelligence for Accountants

A multi-tenant document-intelligence web application for accounting firms. Upload
invoices, registers, agreements and scans; Practice Desk extracts structured data with
page-level evidence, indexes everything for search, and answers questions with
citations back to the exact page and passage.

> **Live demo:** https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/
> **Backend API:** https://practice-desk-document-intelligence-production.up.railway.app
> **Repository:** https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence

## Problem statement

Accounting firms receive documents in every format imaginable: selectable-text PDFs,
scanned invoices, handwritten annotations, dense GST registers, 24-page agreements and
the occasional damaged file. Reviewers must manually reconcile totals, hunt for
clauses, and remember which page a number came from. Practice Desk automates the
reading, keeps the evidence, and never silently changes what a document says.

## Project overview

- **Backend:** FastAPI + SQLite (WAL) + FTS5, a persistent job queue and a bounded
  background worker that extracts, OCRs, parses and indexes documents.
- **Frontend:** Streamlit, talking only to the REST API.
- **Multi-tenant:** firms → client workspaces → memberships and assignments, with
  authorization enforced on every backend operation.
- **Explainable:** every field, row, warning and answer carries document ID, 1-based
  page number, anchor/bbox and confidence where available.

## Features

- Registration, login, JWT sessions, bcrypt password hashing.
- Firms, client workspaces, roles (owner/admin/accountant/client), workspace assignments.
- Strict firm and workspace isolation on upload, list, status, download, extraction,
  export, search, chat history, citations, previews and retry.
- Multi-file upload (PDF, PNG, JPEG), signature/size/page validation, SHA-256
  deduplication with a database uniqueness constraint.
- Persistent SQLite job queue: leases, max 3 attempts, restart recovery, per-document
  failure isolation, idempotent retries, demo-only transient failure injection.
- Per-page extraction: PyMuPDF text/blocks/bboxes, Tesseract OCR only for scanned or
  image regions, pdfplumber tables.
- Invoice fields, line items, totals reconciliation warnings, handwriting review
  flags, JSON export.
- FTS5 + BM25 retrieval, extractive answer fallback or optional Gemini answers,
  citations with authorized previews, conflicting-evidence detection, exact
  "Not found in the indexed documents." response.
- Bounded TTL cache keyed by firm, workspace, question, filter, index version and
  config versions, with invalidation on index change.
- Streamlit UI: dashboard, upload, documents + extraction viewer, chat, workspace
  management, demo guide.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | Streamlit |
| Backend | FastAPI, Uvicorn |
| Database | SQLite (WAL), FTS5/BM25 |
| PDF/OCR | PyMuPDF, pdfplumber, Tesseract, OpenCV, Pillow |
| Auth | JWT (HS256), bcrypt |
| Queue | SQLite-backed persistent queue + worker thread |
| Cache | In-process bounded TTL cache |
| Tests | Pytest |
| Containers | Docker, docker-compose |
| Hosting (planned) | Railway (backend), Streamlit Community Cloud (frontend) |

## Architecture

```mermaid
flowchart TB
    U[User Browser] -->|HTTPS| S[Streamlit Frontend]
    S -->|REST + JWT| F[FastAPI Backend]
    F --> A[Auth & Authorization]
    F --> J[(SQLite Job Queue)]
    W[Background Worker] -->|claim jobs| J
    W --> E[Extraction / OCR / Invoice parser]
    W --> I[Indexing - FTS5]
    F --> D[(SQLite - WAL)]
    E --> D
    I --> D
    D --> V[(Persistent Volume /data)]
```

More diagrams: [`HLD/Architecture_Diagram.md`](HLD/Architecture_Diagram.md) and
[`LLD/Sequence_Diagram.md`](LLD/Sequence_Diagram.md).

## Screenshots

Genuine captures from the running app (more to be added manually per
[`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md)):

| Screenshot | File |
|---|---|
| Login page | [`evaluation/screenshots/01_login_page.png`](evaluation/screenshots/01_login_page.png) |
| Dashboard | [`evaluation/screenshots/02_dashboard.png`](evaluation/screenshots/02_dashboard.png) |
| Documents with processing status | [`evaluation/screenshots/03_documents_status.png`](evaluation/screenshots/03_documents_status.png) |

## Repository structure

```text
PracticeDesk/
├── backend/            FastAPI app, auth, database, worker, routes, services
├── frontend/           Streamlit app + API client
├── tests/              Pytest evaluation checks
├── scripts/            seed_demo.py, import_fixtures.py, run_evaluation.py
├── HLD/                High-level design + architecture diagrams
├── LLD/                Low-level design, API contracts, DB design, sequences
├── evaluation/         Evaluation report, implementation notes, screenshots
├── docs/               Demo, interview and deployment guides
├── .streamlit/         Streamlit config + secrets example
├── docker-compose.yml  Local frontend + backend
├── .env.example        All environment variables with placeholders
└── README.md, BUILD_PROGRESS.md, REQUIREMENTS_CHECKLIST.md, SUBMISSION_CHECKLIST.md
```

## Prerequisites

- Python 3.11+
- Tesseract OCR (on Windows: `winget install --id UB-Mannheim.TesseractOCR -e`)
- Git
- Docker (optional, for the Compose setup)

## Windows setup (PowerShell)

```powershell
cd PracticeDesk
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pip install -r frontend\requirements.txt

Copy-Item .env.example .env
# edit .env: set PRACTICE_JWT_SECRET etc.

$env:PRACTICE_DEMO_PASSWORD = "choose-a-demo-password"
.\.venv\Scripts\python.exe scripts\seed_demo.py
.\.venv\Scripts\python.exe scripts\import_fixtures.py   # optional, needs extracted fixtures
```

Start the backend:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Start the frontend (second terminal):

```powershell
.\.venv\Scripts\python.exe -m streamlit run frontend\app.py --server.port 8501
```

Open http://127.0.0.1:8501.

## Docker setup

```bash
docker compose up --build
```

This builds the backend (with Tesseract installed) and the frontend. It was provided
but not executed in the development environment because Docker CLI was unavailable.

## Environment variables

See [`.env.example`](.env.example). Key variables:

| Variable | Default | Purpose |
|---|---|---|
| `PRACTICE_DATA_DIR` | `./data` | Data root |
| `PRACTICE_DB_PATH` | `./data/practice_desk.db` | SQLite database |
| `PRACTICE_UPLOAD_DIR` | `./data/uploads` | Original documents |
| `PRACTICE_JWT_SECRET` | dev default | **Must be set in production** |
| `PRACTICE_TOKEN_TTL` | `86400` | Token lifetime (s) |
| `PRACTICE_MAX_UPLOAD_BYTES` | 35 MB | Upload limit |
| `PRACTICE_MAX_PAGES` | `250` | Page limit |
| `PRACTICE_OCR_CONCURRENCY` | `1` | OCR parallelism |
| `PRACTICE_JOB_LEASE_SECONDS` | `180` | Worker lease |
| `PRACTICE_MAX_JOB_ATTEMPTS` | `3` | Retries |
| `PRACTICE_CACHE_MAX_ITEMS` / `_TTL` | `64` / `300` | Query cache |
| `PRACTICE_RETRIEVAL_VERSION` | `v1` | Cache key config |
| `PRACTICE_MODEL_VERSION` | `extractive-v1` | Cache key config |
| `PRACTICE_DEMO_MODE` | `true` | Enables demo-only controls |
| `GEMINI_API_KEY` | empty | Optional answer generation |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Optional model |

Demo credentials are **not** committed. They live in `.demo_credentials.local`
(git-ignored), generated by `scripts/seed_demo.py` from `PRACTICE_DEMO_PASSWORD`.

## Demo data

The seed script is idempotent and creates two independent firms:

- **Firm A (Juniper Practice):** Juniper Transit and Meridian Venue Works
  workspaces; admin, two accountants (one per workspace), a client user.
- **Firm B (Cedar Fulfilment):** separate admin/accountant.

Fixture documents are imported with `scripts/import_fixtures.py` (the supplied ZIP is
not committed). Keep some documents un-uploaded for live demos.

## API documentation

- Interactive docs while running: `http://127.0.0.1:8000/docs`
- Contract reference: [`LLD/API_Contracts.md`](LLD/API_Contracts.md)

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Actual result: **16 passed, 6 warnings in 27.26s** (14 workflow checks plus 2 regression
tests for first-workspace creation and workspace member listing). Details in
[`evaluation/Evaluation_Report.md`](evaluation/Evaluation_Report.md).

## Deployment

Live: backend on Railway (`https://practice-desk-document-intelligence-production.up.railway.app`,
Docker build from the root `Dockerfile`, volume at `/data`) and frontend on Streamlit
Community Cloud (`https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app`,
`BACKEND_URL` in app secrets). Exact steps and the verification checklist are in
[`docs/DEPLOYMENT_GUIDE.md`](docs/DEPLOYMENT_GUIDE.md) and
[`SUBMISSION_CHECKLIST.md`](SUBMISSION_CHECKLIST.md). The worker runs inside the same
service as the API.

## Design documentation

- High-level design: [`HLD/High_Level_Design.md`](HLD/High_Level_Design.md)
- Architecture diagram: [`HLD/Architecture_Diagram.md`](HLD/Architecture_Diagram.md)
- Low-level design: [`LLD/Low_Level_Design.md`](LLD/Low_Level_Design.md)
- API contracts: [`LLD/API_Contracts.md`](LLD/API_Contracts.md)
- Database design: [`LLD/Database_Design.md`](LLD/Database_Design.md)
- Sequence diagrams: [`LLD/Sequence_Diagram.md`](LLD/Sequence_Diagram.md)
- Evaluation report: [`evaluation/Evaluation_Report.md`](evaluation/Evaluation_Report.md)
- Implementation notes: [`evaluation/Implementation_Notes.md`](evaluation/Implementation_Notes.md)

## Known limitations

- Single backend replica because of SQLite; production scale-out requires PostgreSQL.
- Docker images are provided; the Railway deployment builds from the root `Dockerfile`.
- Handwriting recognition is conservative: uncertain handwritten regions are flagged
  for review instead of being invented. Optional Gemini vision is available when a key
  is configured.
- Deployed on a Railway trial (single replica, 1 GB RAM); the demo frontend is on
  Streamlit Community Cloud.
- Automated screenshots captured only part of the UI (browser returned stale frames);
  manual steps are documented.

## Tools, AI assistants and external APIs used

- **AI coding assistant:** OpenCode agent (SubQ Savant model) used throughout the build.
- **OCR:** Tesseract OCR (local, free).
- **Optional external API:** Google Gemini (only when `GEMINI_API_KEY` is provided).
- **Libraries:** FastAPI, Streamlit, PyMuPDF, pdfplumber, OpenCV, Pillow, passlib/bcrypt,
  PyJWT, Pytest.
