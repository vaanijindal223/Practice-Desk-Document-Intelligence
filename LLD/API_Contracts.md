# API Contracts

Base URL (local): `http://127.0.0.1:8000`
Auth: `Authorization: Bearer <JWT>` except `/health`, `/`, `/api/auth/register`,
`/api/auth/login`.

Errors are FastAPI `{"detail": "message"}` with status 400/401/403/404/409/422.

## Health

`GET /health` → 200

```json
{"status": "ok", "database": "C:\\...\\practice_desk.db", "ocr_available": true, "demo_mode": true}
```

## Auth

`POST /api/auth/register`

```json
{"email": "user@example.com", "full_name": "Test User", "password": "StrongPass123!", "firm_name": "Check Firm A"}
```

`firm_name` is optional; when present the user becomes owner of a new firm.
Response 200:

```json
{"access_token": "eyJ...", "token_type": "bearer"}
```

`POST /api/auth/login` `{"email": "...", "password": "..."}` → same token response.

`POST /api/auth/logout` → `{"status": "logged out"}` (client discards the token).

`GET /api/auth/me` → `{"id": 1, "email": "...", "full_name": "..."}`

## Firms and workspaces

`GET /api/firms` → `[{"id": 1, "name": "Juniper Practice"}]`

`POST /api/firms` `{"name": "New Firm"}` → firm created (owner membership).

`GET /api/workspaces` →

```json
[{"id": 1, "firm_id": 1, "name": "Juniper Transit", "firm_name": "Juniper Practice", "index_version": 7}]
```

`POST /api/workspaces?firm_id=1` `{"name": "Juniper Transit"}` → workspace (owner/admin only).

`GET /api/workspaces/{id}/users` → assigned users and roles.

`POST /api/workspaces/{id}/assignments` `{"user_id": 3, "role_in_workspace": "accountant"}`

`POST /api/firms/{id}/members`

```json
{"email": "client@example.com", "role": "client", "workspace_id": 1}
```

## Documents

`POST /api/documents/upload` (multipart/form-data)

- `workspace_id` (form field)
- `files` (one or more, PDF/PNG/JPG/JPEG)
- optional `simulate_transient_failure=true` (demo mode, admin only)

Response 200:

```json
{"documents": [{"id": "d47411d2-...", "workspace_id": 1, "filename": "invoice.pdf",
  "content_hash": "sha256...", "mime_type": "application/pdf", "size_bytes": 12345,
  "status": "queued", "stage": null, "error": null, "created_at": "...", "duplicate": false}]}
```

Duplicate bytes → same record with `"duplicate": true`.

`GET /api/workspaces/{id}/documents` → `[DocumentOut]`

`GET /api/documents/{id}` → `DocumentOut` (status `queued|processing|ready|failed`,
stage `extraction|indexing|null`, error message when failed).

`GET /api/documents/{id}/extraction` →

```json
{"document": {...}, "pages": [...], "invoice_fields": [...], "line_items": [...], "warnings": [...], "flags": [...]}
```

`GET /api/documents/{id}/export.json` → the same JSON as an attachment.

`GET /api/documents/{id}/file` → original bytes (`application/octet-stream`), authorized.

`GET /api/documents/{id}/preview?page=1` → PNG/JPEG page preview, authorized.

`POST /api/documents/{id}/retry` → requeues an eligible failed job (accountant/admin).

## Chat, search and citations

`POST /api/workspaces/{id}/chat`

```json
{"question": "What is the claim deadline for a delayed temperature-controlled shipment?", "document_id": null}
```

Response 200:

```json
{"question": "...", "answer": "14 days ...", "evidence": [{"document_id": "...",
  "document_name": "02_vendor_agreement_24_pages.pdf", "page_number": 13,
  "section": "...", "passage": "...", "context": "...", "anchor": "...", "bbox": null}],
  "cache_status": "fresh", "elapsed_ms": 5, "conflicting": true}
```

When evidence is insufficient the answer is exactly
`"Not found in the indexed documents."` with an empty evidence list.

`GET /api/workspaces/{id}/chat/history` → this user's messages in this workspace:

```json
[{"id": 1, "question": "...", "answer": "...", "evidence": [...], "cache_status": "cache_hit", "elapsed_ms": 4, "created_at": "..."}]
```

`GET /api/workspaces/{id}/search?q=steel` → ranked chunks for this workspace.

`GET /api/documents/{id}/citation?page=1` → citation payload (document, page, section,
anchor, preview/citation references), authorized.
