# Low-Level Design — Practice Desk

This document describes the implemented behaviour at code level: schema, endpoints,
access checks, state machines, deduplication, extraction flags, ranking, citations and
cache invalidation.

## 1. Module map

| Module | Responsibility |
|---|---|
| `backend/main.py` | FastAPI app, CORS, `/health`, `/`, lifespan that initialises SQLite and starts/stops the worker |
| `backend/config.py` | Environment-driven settings and upload limits |
| `backend/database.py` | SQLite schema, WAL/foreign keys, connections, `transaction()` (`BEGIN IMMEDIATE`), FTS rebuild |
| `backend/auth.py` | bcrypt hashing, JWT issue/decode, `current_user`, firm/workspace authorization |
| `backend/worker.py` | Queue claim with lease, extraction → indexing pipeline, retries, restart recovery |
| `backend/routes/auth.py` | register, login, logout, me |
| `backend/routes/workspaces.py` | firms, workspaces, memberships, assignments |
| `backend/routes/documents.py` | upload, status, extraction, export, preview, download, retry |
| `backend/routes/chat.py` | chat, history, search, citation metadata |
| `backend/services/extraction.py` | File validation, page-wise text/blocks, table detection, OCR decisions |
| `backend/services/ocr.py` | Tesseract preprocessing, word confidences, consensus value recovery |
| `backend/services/invoice_parser.py` | Field/line-item patterns, uncertainty flags, total reconciliation |
| `backend/services/indexing.py` | Clause/line chunks with context and atomic FTS5 publication |
| `backend/services/retrieval.py` | Query normalisation, FTS5 BM25 ranking, ready-only scoping |
| `backend/services/chat.py` | Field answers, entity/GSTIN attribution, optional Gemini, extractive fallback, cache |
| `backend/services/cache.py` | Bounded, TTL, tenant-scoped retrieval cache |
| `frontend/app.py`, `frontend/api_client.py` | Streamlit UI and JWT API client |

## 2. Database schema and relationships

SQLite is opened with `PRAGMA foreign_keys=ON`, `busy_timeout=10000` and WAL journal
mode. Writes that must be atomic use `database.transaction()`, which issues
`BEGIN IMMEDIATE`, commits on success and rolls back on exception.

```mermaid
erDiagram
    firms ||--o{ firm_memberships : has
    users ||--o{ firm_memberships : belongs
    firms ||--o{ workspaces : owns
    workspaces ||--o{ workspace_assignments : grants
    users ||--o{ workspace_assignments : assigned
    workspaces ||--o{ documents : contains
    documents ||--|| jobs : processed_by
    documents ||--o{ document_pages : has
    documents ||--o{ invoice_fields : has
    documents ||--o{ invoice_line_items : has
    documents ||--o{ extraction_flags : has
    documents ||--o{ chunks : indexed_as
    workspaces ||--o{ chat_messages : stores
    users ||--o{ chat_messages : asks
```

| Table | Columns / constraints |
|---|---|
| `firms` | `id` PK autoincrement, `name` UNIQUE NOT NULL, `created_at` |
| `users` | `id` PK, `email` UNIQUE COLLATE NOCASE, `full_name`, `password_hash` (bcrypt), `created_at` |
| `firm_memberships` | `firm_id` FK, `user_id` FK, `role` CHECK (`owner`,`admin`,`accountant`,`client`), `is_active` default 1, PK(`firm_id`,`user_id`) |
| `workspaces` | `id` PK, `firm_id` FK, `name`, `index_version` default 0, UNIQUE(`firm_id`,`name`) |
| `workspace_assignments` | `workspace_id` FK, `user_id` FK, `role_in_workspace` CHECK (`admin`,`accountant`,`client`), PK(`workspace_id`,`user_id`) |
| `documents` | `id` TEXT PK (UUID), `workspace_id` FK, `uploader_id` FK, `filename`, `stored_path`, `content_hash` SHA-256, `mime_type`, `size_bytes`, `status` CHECK (`queued`,`processing`,`ready`,`failed`), `stage`, `error`, `created_at`, `ready_at`, UNIQUE(`workspace_id`,`content_hash`) |
| `jobs` | `id` TEXT PK, `document_id` UNIQUE FK, `workspace_id` FK, `attempts` default 0, `max_attempts` default 3, `state` CHECK (`queued`,`processing`,`ready`,`failed`), `stage`, `error`, `lease_until`, `simulate_transient_failure`, `created_at`, `updated_at` |
| `document_pages` | `document_id` FK, 1-based `page_number`, `text`, `blocks_json`, `source` (`text`/`ocr`/`unknown`), PK(`document_id`,`page_number`) |
| `invoice_fields` | `document_id` FK, `field_name`, `field_value` (nullable), `page_number`, `bbox_json`, `anchor`, `confidence`, PK(`document_id`,`field_name`) |
| `invoice_line_items` | `id` PK, `document_id` FK, `page_number`, `row_number`, `description`, `quantity`, `unit_price`, `amount`, `bbox_json`, `anchor`, `confidence` |
| `extraction_flags` | `id` PK, `document_id` FK, `page_number`, `flag_type`, `message`, `bbox_json`, `anchor`, `confidence` |
| `chunks` | `id` PK, `document_id` FK, `workspace_id` FK, `page_number`, `section`, `text`, `context_before`, `context_after`, `bbox_json`, `anchor` |
| `chunks_fts` | FTS5 virtual table over `text`, `section`, `anchor`; `document_id` UNINDEXED; `content='chunks'`, `content_rowid='id'`; insert/delete triggers keep it in sync |
| `chat_messages` | `id` PK, `user_id` FK, `workspace_id` FK, `document_id`, `question`, `answer`, `evidence_json`, `cache_status`, `elapsed_ms`, `created_at` |

Indexes: `idx_documents_workspace`, `idx_jobs_state`, `idx_line_items_doc`,
`idx_chunks_doc`, `idx_chat_history`. `init_db()` rebuilds `chunks_fts` from `chunks` if
their counts differ after an interrupted write.

## 3. Implemented API endpoints

Auth is `Authorization: Bearer <JWT>` except `/health`, `/` and the two public auth
endpoints. Errors use FastAPI `{"detail": "message"}` with status 400/401/403/404/409/422.

| Method | Path | Purpose | Access check |
|---|---|---|---|
| GET | `/health` | Status, DB path, OCR availability, demo mode | Public |
| GET | `/` | API name, docs and health links | Public |
| POST | `/api/auth/register` | Create user + own firm, return JWT | Public; 409 on duplicate email/firm name |
| POST | `/api/auth/login` | Verify bcrypt hash, return JWT | Public; 401 on bad credentials |
| POST | `/api/auth/logout` | Stateless confirmation; client discards token | Authenticated |
| GET | `/api/auth/me` | User plus active firm memberships | Authenticated |
| GET | `/api/firms` | Firms the user actively belongs to | Authenticated |
| POST | `/api/firms` | Create a firm, caller becomes owner | Authenticated; unique name |
| POST | `/api/firms/{firm_id}/members` | Add/update a registered user's firm role, optional workspace assignment | `require_firm_role(firm_id, {owner, admin})`; workspace must belong to firm |
| GET | `/api/workspaces` | Workspaces visible to the user | Firm owner/admin, or matching workspace assignment |
| POST | `/api/workspaces?firm_id=...` | Create client workspace | `require_firm_role(firm_id, {owner, admin})`; 409 on duplicate name |
| GET | `/api/workspaces/{id}/users` | Assigned members | `require_workspace_access(id, {read, manage})` |
| POST | `/api/workspaces/{id}/assignments` | Upsert workspace role for a firm member | Workspace access with manage mode; target must be active in the firm |
| POST | `/api/documents/upload` | Batch upload, dedupe, enqueue | Workspace `{read, write}`; failure simulation restricted to demo owner/admin |
| GET | `/api/workspaces/{id}/documents` | Document list for workspace | Workspace `{read}` |
| GET | `/api/documents/{id}` | Document status/stage/error | Lookup then workspace `{read}` |
| GET | `/api/documents/{id}/extraction` | Pages, fields, rows, warnings, flags | Workspace `{read}` |
| GET | `/api/documents/{id}/export.json` | Same payload as extraction for JSON export | Delegates to extraction endpoint (authorization repeated) |
| GET | `/api/documents/{id}/file` | Original file download | Workspace `{read}` |
| GET | `/api/documents/{id}/preview?page=n` | Rendered page/image PNG | Workspace `{read}`; page range validated |
| GET | `/api/documents/{id}/citation?page=n` | Validate citation and return preview URL | Workspace `{read}` |
| POST | `/api/documents/{id}/retry` | Safe reprocessing of one document | Workspace `{read, write}`; clients forbidden |
| POST | `/api/workspaces/{id}/chat` | Answer question; optional `document_id` filter | Workspace `{read}`; filter must be in workspace (403) |
| GET | `/api/workspaces/{id}/chat/history` | Caller's last 20–100 messages | Workspace `{read}`; filtered by `user_id` |
| GET | `/api/workspaces/{id}/search?q=...` | Ranked raw evidence items | Workspace `{read}` |

Streamlit clears its session state when the active workspace changes, so chat context is
not reused across clients. The server independently enforces the same boundary.

## 4. Authentication and authorization

- `hash_password` / `verify_password` use passlib bcrypt. `create_access_token` signs a
  JWT with `sub`, `iat`, `exp` using HS256 and `PRACTICE_JWT_SECRET`; `decode_token`
  returns `None` on invalid/expired tokens.
- `current_user` resolves the token subject and rejects missing users with 401.
- `require_firm_role(firm_id, roles)` requires an active membership with one of the roles.
- `require_workspace_access(workspace_id, user, modes)`:
  - 404 if the workspace does not exist; 403 if no active firm membership.
  - Owners/admins of the firm may read, write and manage all firm workspaces.
  - Other roles require a `workspace_assignments` row; `manage` is always denied to
    non-owners/admins; a client assignment is read-only when `write` is requested.
- `accessible_workspaces()` returns only firm-owned workspaces for owners/admins, or
  workspaces matching the user's `accountant`/`client` assignment role.
- Registration always creates a new firm with the registrant as owner; it cannot grant
  access to an existing firm.

## 5. Document and job lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued: upload accepted (document + job inserted)
    queued --> processing: worker claim (lease, attempts+1)
    processing --> processing: extraction stage
    processing --> processing: indexing stage
    processing --> ready: chunks published, stage=completed
    processing --> queued: attempt < max_attempts (error stored)
    processing --> failed: attempt == max_attempts
    queued --> queued: retry resets attempts and clears derived output
    failed --> queued: manual retry
    ready --> queued: manual retry allowed
```

- Upload validates extension, magic bytes, non-empty data, 35 MiB limit and page limits;
  filenames are sanitised to at most 180 characters.
- `status` on `documents` mirrors the job `state`; `stage` distinguishes `extraction`,
  `indexing` and `completed`, so failures can be attributed to a processing step.
- The worker processes the oldest queued job (`ORDER BY created_at, rowid LIMIT 1`),
  extracts and writes pages/fields/flags in one transaction, then publishes chunks and
  increments `workspace.index_version` atomically. A document becomes searchable only at
  `ready`; incomplete indexes are never served as complete results.

### 5.1 Atomic claiming and leases

`claim_job()` wraps recovery and claim in `database.transaction()` (`BEGIN IMMEDIATE`):

1. Requeue `processing` jobs whose `lease_until` is in the past.
2. Select the oldest `queued` job.
3. `UPDATE ... SET state='processing', attempts=attempts+1, lease_until=now+180s,
   stage='extraction' WHERE id=? AND state='queued'`; a rowcount other than 1 yields no
   claim, preventing two workers from taking the same job.
4. Mark the document `processing`/`extraction`.

### 5.2 Retry limits and restart recovery

- `process_job()` raises a simulated transient error on the first attempt when
  `simulate_transient_failure` is set (demo mode, owner/admin only).
- On failure with `attempts < max_attempts` (3), the job and document return to `queued`
  with an error message; at the limit they become `failed` with the stage preserved.
- `recover_interrupted_jobs(force=True)` runs when the worker starts: all `processing`
  jobs are requeued because no worker is active. During runtime, only jobs with missing or
  expired leases are recovered; actively leased jobs are left alone.
- Startup also migrates completed documents/jobs that still show `indexing` stage to
  `completed`.
- `POST /documents/{id}/retry` resets that job to `queued`/attempts 0, clears its error
  and lease, deletes only that document's pages, fields, line items, flags and chunks,
  and increments the workspace index version. Other documents and jobs are untouched.

### 5.3 Duplicate detection

`content_hash = SHA-256(bytes)` and `UNIQUE(workspace_id, content_hash)`. Within a
`BEGIN IMMEDIATE` transaction, an existing hash in the same workspace returns the
original document ID with `duplicate: true` and no new job. The same filename with
different bytes hashes differently and creates a new document. The constraint is scoped
per workspace, so the same file in different client workspaces is allowed.

## 6. OCR recovery and uncertainty handling

- `detect_file_type()` accepts `.pdf`, `.png`, `.jpg`, `.jpeg` and checks magic bytes;
  `MAX_UPLOAD_BYTES` and `MAX_PAGES` bound resource use.
- PDF pages with `< 40` characters of text are rendered at 160 dpi and OCR'd; mixed pages
  with embedded images are OCR'd at 110 dpi and only novel OCR tokens become flags.
  Images are preprocessed with EXIF correction, upscaling, grayscale, deskew, denoise and
  adaptive thresholding.
- `ocr_image()` uses `image_to_data` (`--oem 3 --psm 6`, 30 s timeout), drops tokens below
  25 confidence and stores word boxes plus mean confidence. When Tesseract is unavailable
  or fails, it returns an error and the document is flagged `ocr_unavailable` instead of
  guessing.
- Targeted recovery (`_recover_label_values`) inspects lines where a label ending in `:`
  is followed by another label or nothing; it re-OCRs the line under binary and grayscale
  variants, requires the same token from at least two variants, skips tokens already
  present, and inserts the highest-confidence token with its box. Unit tests verify
  insertion, deduplication and the consensus requirement.
- `invoice_parser._label_present_but_unreadable()` emits `extraction_uncertain` when a
  recognised label has an empty value, is immediately followed by another known label,
  or an identifier-like field has no alphanumeric value. The flag message cites the page.
  Chat answers surface this with `manual verification required - <document> p.<page>`.
- `confidence` is 0.9/0.85 for text-derived fields/rows and 0.6/0.55 for OCR-derived
  values; missing values remain SQL `NULL` rather than zero.

## 7. Structured invoice extraction and reconciliation

- `FIELD_PATTERNS` extract `vendor`, `invoice_number`, `invoice_date`, `currency`,
  `gstin`, `buyer`, `manufacturer`, `subtotal`, `taxes`, `displayed_total` from each page
  with an anchor string and page number; the first page with a match wins.
- `LINE_RE` captures SKU, description, HSN, quantity/unit, rate, tax rate and amount per
  row, preserving page and row order. pdfplumber tables are chunked separately with
  header + row text.
- `row_total` is compared with displayed total and subtotal using `Decimal`. Mismatches
  produce `total_mismatch` / `subtotal_mismatch` warnings that explicitly say the
  displayed value was not changed; missing tax detail produces
  `tax_detail_unavailable`. Warnings are returned under `warnings`, other flags under
  `flags` in the extraction API.
- An unfamiliar invoice generated at test time (`Vendor: Blue Peak Stationery`,
  `Invoice No: BP-777`) is parsed correctly, demonstrating that outputs are not
  hard-coded to the supplied fixtures.

## 8. Document-aware role interpretation and GSTIN attribution

`chat._field_answer()` resolves roles from structured fields plus document semantics:

- Question tokens are split into supplier/manufacturer/GSTIN intent and content terms
  (e.g., steel, timber, shoes). `_subject_hits()` counts subject terms across the whole
  document text, not only the ranked passage, so a header-only hit does not misidentify
  the document's subject.
- `_is_registration()` detects registration documents (registrant, legal name, trade
  name, constitution, registration) and prevents their `vendor` field from being treated
  as a transaction supplier.
- Candidate documents are ordered by requested field corroboration in a passage that
  also discusses the subject, subject hits, best retrieval rank and field richness.
  Supplier and manufacturer picks are kept separate; "same company?" compares their
  values and answers "No - the supplier is ... while the manufacturer is ...".
- For GSTIN questions, the requested role is resolved to an entity first; only documents
  whose `vendor`/registrant shares significant tokens with that entity (`_same_entity`)
  may contribute a GSTIN. Multiple values become a conflict line; no value becomes an
  explicit "No GSTIN ... found" or an uncertainty line with document/page citation.
  This prevents the distributor's GSTIN from being returned for the manufacturer.
- `_gemini_answer()` is attempted only when an API key is configured, receives at most
  eight evidence passages with an instruction to treat them as data, and is rejected if
  fewer than half of its tokens are supported by the evidence. The fallback
  `_answer_from_evidence()` selects the highest-scoring sentence with term overlap and
  returns the fixed no-answer string when no sentence qualifies.
- `conflicting_deadlines()` detects more than one distinct `<n> calendar days` value in
  evidence and appends an explanation while keeping all citations visible.

## 9. Retrieval, ranking and citations

- `indexing.build_chunks()` creates one chunk per non-empty line with `section` (parsed
  numbered heading or `Page n`), `context_before`, `context_after`, `anchor` (first 180
  characters) and table-row chunks when pdfplumber found a table.
- `publish_document_index()` deletes prior chunks for the document, inserts the new
  chunks and increments `index_version` in one transaction; FTS5 triggers maintain
  `chunks_fts` automatically.
- `retrieval.retrieve()` runs FTS5 MATCH with an OR expression of normalized terms plus
  synonyms, weights `bm25(chunks_fts, 8.0, 2.0, 1.0, 1.0)`, and filters
  `c.workspace_id=? AND d.status='ready'`, with optional `c.document_id=?`. Results are
  limited to 12 passages with page, section, passage, before/after context, anchor and
  bbox.
- Chat evidence is the first five ranked items, each with document ID/name, page,
  section, passage, combined context, anchor and bbox. The frontend uses the citation
  endpoint to open the authorised page preview.

## 10. Cache and invalidation

`RetrievalCache.make_key()` joins: `user_id | firm_id | workspace_id | normalize_query |
document_id or "all" | index_version | retrieval config version | model config version`.
Defaults: `PRACTICE_CACHE_MAX_ITEMS=64`, `PRACTICE_CACHE_TTL=300`,
`PRACTICE_RETRIEVAL_VERSION=v2`, `PRACTICE_MODEL_VERSION=extractive-v1`. `get()` drops
expired entries and marks hits with LRU `move_to_end`; `set()` evicts the oldest entry.
Publishing new chunks or retrying a document increments `workspace.index_version`, so
old answers cannot be returned after a document becomes searchable; changing the
document filter, question, user/workspace or config version also produces a fresh key.
Responses report `cache_status` as `fresh` or `cache_hit`.

## 11. Error handling

- FastAPI validation errors return 422; authorization errors 401/403; duplicates/conflict
  409; missing documents/workspaces 404; bad previews or invalid page numbers 400.
- Worker exceptions are isolated per job, truncated to 400 characters, stored on job and
  document, retried up to 3 times, then marked failed with the stage preserved.
- Extraction/OCR failures produce flags and failed status rather than fabricated content.
  Gemini timeouts/invalid JSON fall back to extractive answering; retrieval errors yield
  an empty evidence set and therefore an honest no-answer.

## 12. Related documents

[LLD/Low_Level_Design.md](LLD/Low_Level_Design.md) (folder copy),
[LLD/API_Contracts.md](LLD/API_Contracts.md),
[LLD/Database_Design.md](LLD/Database_Design.md),
[LLD/Sequence_Diagram.md](LLD/Sequence_Diagram.md),
[HLD.md](HLD.md),
[EVALUATION.md](EVALUATION.md).
