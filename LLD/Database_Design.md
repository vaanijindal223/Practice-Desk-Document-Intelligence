# Database Design

SQLite in WAL mode with `PRAGMA foreign_keys=ON`. Defined in
`backend/database.py` (`SCHEMA`).

## Entity relationship diagram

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

## Tables

### firms
`id INTEGER PK AUTOINCREMENT`, `name TEXT NOT NULL UNIQUE`, `created_at TEXT`.

### users
`id INTEGER PK`, `email TEXT NOT NULL UNIQUE COLLATE NOCASE`, `full_name TEXT`,
`password_hash TEXT` (bcrypt), `created_at TEXT`.

### firm_memberships
`firm_id`, `user_id`, `role CHECK IN ('owner','admin','accountant','client')`,
`is_active INTEGER DEFAULT 1`, PK `(firm_id, user_id)`, FKs cascade.

### workspaces
`id INTEGER PK`, `firm_id FK`, `name TEXT`, `created_at TEXT`,
`index_version INTEGER NOT NULL DEFAULT 0`, `UNIQUE(firm_id, name)`.

`index_version` is the cache-invalidation and freshness token: it increments whenever
a document becomes searchable or the searchable index changes.

### workspace_assignments
`workspace_id`, `user_id`, `role_in_workspace CHECK IN ('admin','accountant','client')`,
PK `(workspace_id, user_id)`.

### documents
`id TEXT PK` (UUID), `workspace_id FK`, `uploader_id FK users`,
`filename TEXT`, `stored_path TEXT`, `content_hash TEXT`, `mime_type TEXT`,
`size_bytes INTEGER`, `status CHECK IN ('queued','processing','ready','failed')`,
`stage TEXT`, `error TEXT`, `created_at TEXT`, `ready_at TEXT`,
**`UNIQUE(workspace_id, content_hash)`** (deduplication).

### jobs
`id TEXT PK`, `document_id TEXT NOT NULL UNIQUE FK`, `workspace_id FK`,
`attempts INTEGER DEFAULT 0`, `max_attempts INTEGER DEFAULT 3`,
`state CHECK IN ('queued','processing','ready','failed')`, `stage TEXT`, `error TEXT`,
`lease_until TEXT`, `simulate_transient_failure INTEGER DEFAULT 0`,
`created_at TEXT`, `updated_at TEXT`, index `(state, created_at)`.

### document_pages
`document_id FK`, `page_number INTEGER` (1-based), `text TEXT`,
`blocks_json TEXT`, `source TEXT DEFAULT 'text'` (`text`/`ocr`), PK
`(document_id, page_number)`.

### invoice_fields
`document_id FK`, `field_name TEXT`, `field_value TEXT` (nullable), `page_number`,
`bbox_json TEXT`, `anchor TEXT`, `confidence REAL`, PK `(document_id, field_name)`.

### invoice_line_items
`id INTEGER PK`, `document_id FK`, `page_number`, `row_number`, `description`,
`quantity`, `unit_price`, `amount`, `bbox_json`, `anchor`, `confidence`,
index `(document_id, page_number, row_number)`.

### extraction_flags
`id INTEGER PK`, `document_id FK`, `page_number`, `flag_type`, `message`,
`bbox_json`, `anchor`, `confidence`.

### chunks
`id INTEGER PK`, `document_id FK`, `workspace_id FK`, `page_number`, `section`,
`text`, `context_before`, `context_after`, `bbox_json`, `anchor`,
index `(document_id, page_number)`.

### chunks_fts (FTS5 virtual table)
`fts5(text, section, anchor, document_id UNINDEXED, content='chunks', content_rowid='id')`
kept in sync by triggers `chunks_ai` (after insert) and `chunks_ad` (after delete).

### chat_messages
`id INTEGER PK`, `user_id FK`, `workspace_id FK`, `document_id TEXT`,
`question TEXT`, `answer TEXT`, `evidence_json TEXT`, `cache_status TEXT`,
`elapsed_ms INTEGER`, `created_at TEXT`, index `(workspace_id, user_id, created_at DESC)`.

## Design notes

- Chat history is scoped by both workspace and user, so switching workspaces cannot
  reuse another workspace's context.
- Evidence is stored as JSON with the answer for auditability.
- `chunks_fts` uses an external content table, so the index is always exactly the
  `chunks` rows.
- All timestamps are UTC text (`datetime('now')`).
