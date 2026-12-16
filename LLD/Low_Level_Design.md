# Low-Level Design

This document describes the actual implemented behavior of the Practice Desk prototype
in simple terms that map directly to the code.

## 1. Module responsibilities

| Module | Responsibility |
|---|---|
| `backend/main.py` | Creates the FastAPI app, CORS, `/health`, lifespan that initializes the DB and starts/stops the worker |
| `backend/config.py` | Environment-driven settings (paths, JWT, limits, OCR, cache, demo mode, Gemini) |
| `backend/database.py` | SQLite schema (WAL, foreign keys), connection helper, transaction context manager, FTS5 triggers, index-version and recovery helpers |
| `backend/models.py` | Pydantic request/response models |
| `backend/auth.py` | bcrypt hashing, JWT issue/decode, current-user dependency, firm/workspace authorization helpers |
| `backend/worker.py` | Job queue loop: claim with lease, process extraction then indexing, retries, recovery |
| `backend/routes/auth.py` | register, login, logout, me |
| `backend/routes/workspaces.py` | firms, workspaces, memberships, workspace assignments |
| `backend/routes/documents.py` | upload, list, get, extraction, export JSON, file, preview, retry |
| `backend/routes/chat.py` | chat question, chat history, search, citation |
| `backend/services/extraction.py` | Per-page PDF processing: PyMuPDF text/blocks, scanned-page OCR, pdfplumber tables, page records |
| `backend/services/ocr.py` | Image preprocessing (OpenCV/Pillow) and Tesseract invocation |
| `backend/services/invoice_parser.py` | Field/row parsing, missing values as null, totals reconciliation, warnings |
| `backend/services/indexing.py` | Chunking, FTS5 publication, index version bump |
| `backend/services/retrieval.py` | Query normalization, BM25 search, context expansion, reranking |
| `backend/services/chat.py` | Grounded answer generation, conflict detection, no-answer rule, citations |
| `backend/services/cache.py` | Bounded TTL cache with scoped keys |
| `frontend/app.py` | Streamlit pages: dashboard, upload, documents + extraction viewer, chat, workspace management, demo guide |
| `frontend/api_client.py` | HTTP client for the backend; per-session token |
| `scripts/seed_demo.py` | Idempotent demo firms/users/workspaces |
| `scripts/import_fixtures.py` | Imports supplied fixtures through the API |
| `scripts/run_evaluation.py` | Runs the repeatable evaluation checks |

## 2. Database schema

See `LLD/Database_Design.md` for the full table list and ER diagram.

Core tables: `firms`, `users`, `firm_memberships`, `workspaces`,
`workspace_assignments`, `documents`, `jobs`, `document_pages`, `invoice_fields`,
`invoice_line_items`, `extraction_flags`, `chunks`, `chunks_fts`, `chat_messages`.

## 3. API endpoints (actual)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness/DB/OCR/demo status |
| GET | `/` | Service banner |
| POST | `/api/auth/register` | Create user (optionally a new firm) |
| POST | `/api/auth/login` | Obtain JWT |
| POST | `/api/auth/logout` | Logout acknowledgement |
| GET | `/api/auth/me` | Current user |
| GET | `/api/firms` | Firms the user belongs to |
| POST | `/api/firms` | Create a firm |
| GET | `/api/workspaces` | Workspaces visible to the user |
| POST | `/api/workspaces?firm_id=` | Create a workspace |
| GET | `/api/workspaces/{id}/users` | Users assigned to a workspace |
| POST | `/api/workspaces/{id}/assignments` | Assign a user to a workspace |
| POST | `/api/firms/{id}/members` | Add a firm member (and optionally assign a workspace) |
| POST | `/api/documents/upload` | Multipart upload (one or many files) |
| GET | `/api/workspaces/{id}/documents` | List documents |
| GET | `/api/documents/{id}` | Status/stage/error |
| GET | `/api/documents/{id}/extraction` | Pages, fields, rows, warnings, flags |
| GET | `/api/documents/{id}/export.json` | JSON export (authorized) |
| GET | `/api/documents/{id}/file` | Original bytes (authorized stream) |
| GET | `/api/documents/{id}/preview?page=` | Page image (authorized) |
| POST | `/api/documents/{id}/retry` | Retry an eligible job |
| POST | `/api/workspaces/{id}/chat` | Ask a question |
| GET | `/api/workspaces/{id}/chat/history` | History for this user |
| GET | `/api/workspaces/{id}/search?q=` | Direct search |
| GET | `/api/documents/{id}/citation?page=` | Citation payload |

Request/response examples are in `LLD/API_Contracts.md`.

## 4. Authentication flow

1. `POST /api/auth/register` hashes the password with bcrypt, creates the user, and
   optionally creates a firm with the user as `owner`.
2. `POST /api/auth/login` verifies the hash and returns a signed JWT (HS256,
   `sub` = user ID, expiry from `PRACTICE_TOKEN_TTL`).
3. Every protected endpoint depends on `get_current_user`, which decodes the token and
   loads the user; invalid/expired tokens return 401.
4. The Streamlit client stores the token in `st.session_state` and sends
   `Authorization: Bearer <token>`.
5. `/api/auth/logout` acknowledges logout; the client drops the token.

## 5. Authorization checks

- **Firm membership**: the user must have an active `firm_memberships` row.
- **Workspace access**: owners/admins of the firm can access firm workspaces;
  accountants/clients need a `workspace_assignments` row.
- **Role checks**: management endpoints require owner/admin; retry requires
  accountant/admin; client users can upload/chat/read within their workspace.
- **Object checks**: a document ID from the request is resolved to its workspace and
  firm and re-checked; foreign IDs return 403, never data.
- Applied to upload, listing, status, download, extracted data, JSON export, search,
  chat history, citation links, previews and retry.

## 6. Firm and client membership rules

- A newly registered user only belongs to the firm they created (if any).
- Firm admins/owners manage their own firm's workspaces and members.
- Accountants see only assigned workspaces.
- Client users are assigned to specific workspaces; they can upload, chat and read,
  but cannot retry jobs or manage the firm.
- Workspace switching clears chat context in the UI; the backend scopes chat by
  `(user_id, workspace_id)` anyway.

## 7. Job state transitions

```mermaid
stateDiagram-v2
    [*] --> queued: upload persists job
    queued --> processing: worker claims (lease set)
    processing --> ready: extraction + atomic index publish
    processing --> queued: transient failure, attempts < max
    processing --> failed: attempts = max or fatal error
    processing --> queued: restart recovery (lease expired)
    failed --> queued: authorized manual retry
    ready --> [*]
```

Document status mirrors the job: `queued`, `processing`, `ready`, `failed`. Stage is
`extraction` or `indexing` (or null), and the failure keeps the stage and message.

## 8. Deduplication rules

- SHA-256 of the file bytes is computed before insert.
- `UNIQUE(workspace_id, content_hash)` on `documents` makes duplicates impossible even
  with concurrent uploads.
- A duplicate upload returns the existing document with `duplicate: true`.
- Deduplication is per workspace: identical bytes in another workspace are a separate
  document.
- Different bytes with the same filename are separate documents (the filename is only
  metadata).

## 9. Retry logic

- `jobs.attempts` starts at 0, `max_attempts` default 3.
- A failed attempt increments attempts; if attempts < max the job goes back to
  `queued`, else `failed`.
- Retrying is idempotent: indexing deletes the document's existing chunks before
  inserting, so the FTS index never contains duplicate rows for one document.
- A demo-only `simulate_transient_failure` flag on upload is accepted only in demo
  mode for an authorized admin and causes one controlled failure.

## 10. Restart recovery

- Each claimed job has `lease_until = now + PRACTICE_JOB_LEASE_SECONDS` (180 s).
- On startup (and periodically) `recover_interrupted_jobs()` moves jobs whose lease
  expired from `processing` back to `queued` and resets the document to `queued`,
  keeping attempts so infinite loops are impossible.
- Ready documents remain searchable throughout.

## 11. Structured invoice JSON schema (export)

```json
{
  "document": {
    "id": "uuid", "workspace_id": 1, "filename": "invoice.pdf",
    "content_hash": "sha256", "mime_type": "application/pdf",
    "size_bytes": 12345, "status": "ready", "stage": null,
    "error": null, "created_at": "2026-01-01 10:00:00"
  },
  "pages": [
    {"page_number": 1, "text": "…", "source": "text", "blocks": [{"bbox": [x0,y0,x1,y1], "text": "…"}]}
  ],
  "invoice_fields": [
    {"field_name": "vendor", "field_value": "Dockstep Industrial Footwear",
     "page_number": 1, "bbox_json": "[…]", "anchor": "Dockstep Industrial Footwear",
     "confidence": 0.9}
  ],
  "line_items": [
    {"page_number": 1, "row_number": 1, "description": "Safety boots",
     "quantity": "10", "unit_price": "500.00", "amount": "5000.00",
     "anchor": "Safety boots", "bbox_json": "[…]", "confidence": 0.8}
  ],
  "warnings": [
    {"flag_type": "total_mismatch", "message": "Rows do not reconcile with displayed total",
     "page_number": 1, "anchor": "Total"}
  ],
  "flags": [
    {"flag_type": "handwriting_review", "message": "Handwritten region needs review",
     "page_number": 2, "bbox_json": "[…]", "confidence": 0.3}
  ]
}
```

Rules: absent values are `null`, never `0`; the displayed total is never modified.

## 12. Search chunk schema

`chunks(id, document_id, workspace_id, page_number, section, text, context_before,
context_after, bbox_json, anchor)` mirrored into
`chunks_fts(text, section, anchor, document_id UNINDEXED)` with triggers on insert and
delete. Each chunk maps back to a document and page, which is what makes citations
possible.

## 13. Citation mapping

`EvidenceItem` = document ID + name + 1-based page + section + passage + context +
anchor + bbox. The UI turns it into a citation link
(`/api/documents/{id}/citation?page=N`) and a page preview
(`/api/documents/{id}/preview?page=N`). Both endpoints re-check authorization, so a
citation URL is useless to another firm.

## 14. Cache key and invalidation

Key components: firm ID, workspace ID, normalized question, selected document filter,
workspace `index_version`, retrieval config version, model config version.

- The cache is a bounded TTL map (`PRACTICE_CACHE_MAX_ITEMS` = 64,
  `PRACTICE_CACHE_TTL` = 300 s).
- Authorization is checked before lookup.
- When a document becomes Ready, `index_version` increments in the same transaction
  as the index publication, so old keys are never hit again.
- Responses show `cache_status` (`fresh` / `cache_hit`) and `elapsed_ms`.

## 15. Error handling

| Condition | Response |
|---|---|
| Missing/invalid token | 401 |
| Not a firm member / not assigned / wrong role | 403 |
| Unknown document/workspace | 404 |
| Invalid file type/signature/too large | 400 |
| Duplicate upload | 200 with existing document and `duplicate: true` |
| Job failure | Document `failed` with stage and message; retry available |
| LLM unavailable | Extractive fallback, never an invented citation |

## 16. Upload-to-search sequence

See `LLD/Sequence_Diagram.md`.

## 17. First-time onboarding and workspace management (frontend)

- `main()` no longer calls `st.stop()` when the user has no workspace. Instead it shows
  a no-workspace navigation (`Get Started`, `Workspace Management`, `Demo Guide`).
- `page_onboarding()` shows a Welcome screen. Firm owners/admins get a Create Workspace
  form (firm selector, client name, optional workspace name); other roles see a
  "contact your administrator" message.
- `create_workspace_and_open()` creates the workspace through the API, stores it as the
  active workspace, clears the workspace selector widget state and chat context, and
  reruns so the dashboard opens immediately.
- `page_workspace_management()` accepts an optional active workspace, so it also works
  for a firm with zero workspaces. It lists the firm's workspaces, can open one, lists
  its members (`GET /api/workspaces/{id}/users`) and adds/updates members.
- `workspace_selector()` keeps the active workspace in `st.session_state` and clears
  chat/document selection on switch.
