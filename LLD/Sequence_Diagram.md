# Sequence Diagrams

## Upload to search (implemented)

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant S as Streamlit
    participant F as FastAPI
    participant DB as SQLite
    participant W as Worker
    participant T as Tesseract / PyMuPDF / pdfplumber

    U->>S: Select files + workspace, click Upload
    S->>F: POST /api/documents/upload (JWT, multipart)
    F->>F: Authenticate, check firm membership + workspace role
    F->>F: Validate extension, signature, size, page limit
    F->>F: SHA-256 of bytes
    F->>DB: SELECT existing by (workspace_id, content_hash)
    alt duplicate
        DB-->>F: Existing document
        F-->>S: 200 {duplicate: true, id: existing}
    else new
        F->>DB: INSERT document(queued) + job(queued)
        F-->>S: 200 {id, status: queued}
    end
    W->>DB: Claim job: state=processing, lease_until=now+180s
    W->>DB: document status=processing stage=extraction
    W->>T: Extract text/tables per page, OCR scanned pages only
    T-->>W: Page text, blocks, bboxes, tables
    W->>W: Parse invoice fields, rows, totals, warnings
    W->>DB: INSERT document_pages, invoice_fields, line_items, flags
    W->>DB: document stage=indexing
    W->>W: Build chunks with section + context
    W->>DB: BEGIN; DELETE old chunks; INSERT chunks; UPDATE document ready; UPDATE index_version+1; COMMIT
    U->>S: Ask a question
    S->>F: POST /api/workspaces/{id}/chat
    F->>DB: Check membership; read index_version
    F->>F: Cache key lookup (firm, ws, question, filter, version, configs)
    alt cache hit
        F-->>S: Answer + evidence + cache_status=cache_hit + elapsed_ms
    else fresh
        F->>DB: FTS5 MATCH ... ORDER BY bm25
        DB-->>F: Ranked chunks + context
        F->>F: Grounded answer (Gemini) or extractive fallback; validate citations
        F->>DB: INSERT chat_messages
        F-->>S: Answer + evidence + cache_status=fresh + elapsed_ms
    end
```

## Authorization on a document object

```mermaid
sequenceDiagram
    autonumber
    participant C as Client (attacker firm)
    participant F as FastAPI
    participant DB as SQLite

    C->>F: GET /api/documents/{id}/preview?page=1 (JWT firm B)
    F->>DB: Load document by id
    DB-->>F: document(workspace W, firm A)
    F->>DB: Check firm_memberships(B.user, firm A)
    DB-->>F: none
    F-->>C: 403 Forbidden
```

## Retry and restart recovery

```mermaid
sequenceDiagram
    autonumber
    participant W as Worker
    participant DB as SQLite

    W->>DB: Claim job (lease = now + 180s)
    W->>W: Extraction fails (transient)
    W->>DB: attempts += 1
    alt attempts < max_attempts
        W->>DB: state=queued (document queued, stage/error recorded)
    else attempts = max_attempts
        W->>DB: state=failed (document failed)
    end
    Note over W,DB: Process restarts while a job is "processing"
    W->>DB: recover_interrupted_jobs(): lease expired -> state=queued, document=queued
    W->>DB: Claim again and finish idempotently
```
