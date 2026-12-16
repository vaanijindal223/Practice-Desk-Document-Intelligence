# Requirements Checklist

| Requirement | Implementation file(s) | Verification |
|---|---|---|
| Read 4-page assignment PDF | `assignment_text.txt` (working note) | Manual read complete |
| Extract supplied ZIP and inspect fixtures | `fixtures_extracted/` | README and file listing inspected |
| User registration/login/logout, JWT, secure hashing | `backend/auth.py`, `backend/routes/auth.py` | Pytest + live API |
| Firms, workspaces, roles, assignments, strict isolation | `backend/models.py`, `backend/routes/workspaces.py`, `backend/database.py` | Pytest authorization checks |
| Upload PDF/PNG/JPEG, multiple files, size/type/signature validation | `backend/routes/documents.py`, `backend/services/extraction.py` | Pytest + live upload |
| SHA-256 dedupe within workspace, unique constraint | `backend/routes/documents.py`, `backend/database.py` | Pytest duplicate upload |
| Persistent job queue, worker, retries, lease/restart recovery | `backend/worker.py`, `backend/database.py` | Pytest restart/retry checks |
| PyMuPDF text/blocks/bboxes, pdfplumber tables | `backend/services/extraction.py` | Pytest selectable-text fixture |
| OCR scanned/mixed pages via Tesseract + preprocessing | `backend/services/ocr.py` | Pytest scanned fixture |
| Invoice fields/rows/totals/warnings with evidence | `backend/services/invoice_parser.py` | Pytest structured output |
| FTS5 indexing + atomic index version | `backend/services/indexing.py`, `backend/database.py` | Pytest cache invalidation |
| BM25 retrieval, query normalization/expansion, context | `backend/services/retrieval.py` | Pytest clause retrieval |
| Evidence-grounded chat + extractive fallback | `backend/services/chat.py` | Pytest no-answer and citations |
| Bounded TTL/LRU cache scoped by tenant/workspace/filter/version | `backend/services/cache.py`, `backend/services/chat.py` | Pytest cache hit/invalidation |
| Authenticated citations and document preview | `backend/routes/documents.py`, `backend/routes/chat.py` | Pytest + live |
| Streamlit UI pages and session-scoped token | `frontend/app.py`, `frontend/api_client.py` | Live browser checks |
| Seed demo firms/workspaces/users | `scripts/seed_demo.py` | Idempotent seed run |
| Automated evaluation checks (≥6) | `tests/`, `scripts/run_evaluation.py` | Pytest execution |
| HLD docs + Mermaid | `HLD/` | Document review |
| LLD docs + Mermaid | `LLD/` | Document review |
| README, demo guide, interview guide, submission checklist | `README.md`, `docs/`, `SUBMISSION_CHECKLIST.md` | Document review |
| GitHub repo, Railway backend, Streamlit Cloud frontend | Deployment guides + manual account steps | Requires user login/approval |
