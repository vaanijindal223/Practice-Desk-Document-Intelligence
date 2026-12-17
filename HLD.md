# High-Level Design — Practice Desk

## 1. Purpose and scope

Practice Desk serves independent accountants and firms from one deployment. A firm is the
tenant boundary; client workspaces are the second boundary. The system ingests PDF, PNG
and JPEG documents, extracts page-level text/tables/fields with evidence, indexes ready
documents, and answers questions with citations. This document describes the deployed
prototype and the production scaling design requested by the assignment.

## 2. Objectives

1. Keep firm and client data isolated on every request, for files, status, extraction,
   chat, search, exports and citation links.
2. Accept unfamiliar file layouts, not only demo fixtures; reject unsupported,
   oversized or unreadable files clearly.
3. Process uploads asynchronously without blocking search over previously ready files.
4. Provide traceable evidence: document ID, 1-based page, section/anchor, passage and
   surrounding context.
5. Return an honest no-answer when the evidence does not support a claim.
6. Operate within a small, explainable stack; scale the pieces independently in production.

## 3. System architecture (implemented)

```mermaid
flowchart TB
    subgraph Client
        B[Browser]
    end
    subgraph "Streamlit Community Cloud"
        S[Streamlit frontend<br/>frontend/app.py]
    end
    subgraph "Railway service (1 replica)"
        F[FastAPI backend<br/>backend/main.py]
        A[Auth + authorization<br/>backend/auth.py]
        R[Routes<br/>auth / workspaces / documents / chat]
        W[Background worker thread<br/>backend/worker.py]
        X[Extraction<br/>PyMuPDF / pdfplumber / Tesseract]
        I[Indexing / retrieval / chat / cache]
    end
    subgraph "Railway volume /data"
        D[(SQLite WAL database<br/>+ FTS5 index)]
        O[(Original uploaded files)]
    end

    B -->|HTTPS| S
    S -->|"REST + JWT"| F
    F --> A
    F --> R
    R --> I
    R -->|enqueue job| D
    W -->|atomic lease claim| D
    W --> X
    X -->|pages / fields / flags| D
    W --> I
    I -->|chunks + FTS5| D
    R -->|read / write| D
    X -->|original bytes| O
```

## 4. Multi-tenant boundaries

```mermaid
flowchart LR
    U[User] -->|active membership| Firm
    Firm -->|owns| WS1[Client workspace A]
    Firm -->|owns| WS2[Client workspace B]
    Firm2[Other firm] -->|owns| WS3[Client workspace C]
    WS1 --> D1[Documents + jobs + chunks + chat]
    WS2 --> D2[Documents + jobs + chunks + chat]
    WS3 --> D3[Documents + jobs + chunks + chat]
    D1 -.->|denied by server checks| D2
    D1 -.->|denied by server checks| D3
```

- `firm_memberships` controls which firms a user may enter; inactive memberships are
  ignored. `workspace_assignments` controls which client workspaces a non-owner may use.
- Owners/admins see all workspaces in their firm. Accountants and clients see only
  assigned workspaces with a matching role. Clients are read-only for retry and cannot
  manage memberships.
- `require_workspace_access()` runs on document, extraction, export, preview, download,
  citation, chat, history, search, upload and retry paths. A document filter supplied to
  chat must belong to the active workspace.
- The cache key includes user, firm, workspace, normalized question, document filter and
  index version, so reuse cannot cross tenant or workspace boundaries.

## 5. Upload, processing, indexing and chat

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Streamlit
    participant FastAPI
    participant SQLite
    participant Worker
    participant Extract as PyMuPDF/pdfplumber/Tesseract
    User->>Streamlit: Select files + workspace
    Streamlit->>FastAPI: POST /api/documents/upload (JWT, multipart)
    FastAPI->>FastAPI: Authorize firm + workspace; validate type/size/signature
    FastAPI->>SQLite: BEGIN IMMEDIATE; check (workspace_id, SHA-256)
    alt duplicate bytes
        FastAPI-->>Streamlit: existing document id, duplicate=true
    else new document
        FastAPI->>SQLite: INSERT document(queued) + job(queued)
        FastAPI-->>Streamlit: stable document id, status=queued
    end
    Worker->>SQLite: Claim oldest queued job under a lease
    Worker->>Extract: Extract pages, tables, fields, flags; OCR when needed
    Worker->>SQLite: Replace this document's pages/fields/flags in one transaction
    Worker->>SQLite: Publish line-sized chunks; bump workspace index_version
    Worker->>SQLite: document=ready, job=ready
    User->>Streamlit: Ask a question
    Streamlit->>FastAPI: POST /api/workspaces/{id}/chat (JWT)
    FastAPI->>FastAPI: Authorize workspace + optional document filter
    FastAPI->>SQLite: FTS5 BM25 over ready chunks in this workspace only
    FastAPI-->>Streamlit: Answer + passages + context + document/page citations
```

### 5.1 Extraction pipeline

- Each PDF page is processed independently; only one rendered page image is held at a
  time. Page text is read in sorted order with word and block bounding boxes.
- Clean selectable-text pages skip OCR. Pages with fewer than 40 characters of text are
  rendered and OCR'd. Mixed text pages with embedded images are OCR'd once and only novel
  tokens are retained as image/handwritten region flags.
- pdfplumber table extraction runs only when a page looks like a ruled table (header cues
  or pipe-like rows); otherwise reading-order text is chunked by line.
- Tesseract preprocessing uses deskew, denoise and adaptive thresholding. A targeted
  second pass re-OCRs lines whose label has no value and inserts a recovered token only
  when two variants agree and the token is not already present.
- Unrecognisable regions, missing OCR and labels without values produce flags
  (`illegible_region`, `ocr_unavailable`, `handwritten_or_scanned_region`,
  `handwritten_or_image_region`, `extraction_uncertain`) rather than guessed values.

### 5.2 Retrieval and answering pipeline

- Chunks are line/clause-sized with parent section and one line of before/after context;
  a 24-page agreement is not sent wholesale as context.
- Query terms are normalized, de-duplicated and expanded with generic synonyms that keep
  supplier and manufacturer roles distinct. SQLite FTS5 BM25 weights passage text above
  section and anchor terms.
- Structured field answers are preferred for role/GSTIN questions, with document-level
  subject matching and entity-specific GSTIN attribution. An optional Gemini call is
  evidence-checked; otherwise a conservative extractive answer is chosen. If no passage
  meets the term threshold, the answer is `Not found in the indexed documents.`
- Conflicting deadlines (different `<n> calendar days` values in evidence) are surfaced
  with all relevant citations rather than hidden.

## 6. Deployment architecture

```mermaid
flowchart LR
    Dev[GitHub main + v1.0.0] -->|push/tag| Railway[Railway backend]
    Dev -->|deploy hook| Streamlit[Streamlit Community Cloud]
    Reviewer -->|HTTPS| Streamlit
    Streamlit -->|"REST + JWT (BACKEND_URL secret)"| Railway
    Railway -->|persistent volume| Data[(/data SQLite + uploads)]
    Railway -->|healthcheck| Health[/health]
```

- Backend: Railway Docker image from the repository root `Dockerfile`, `railway.toml`
  healthcheck on `/health`, restart on failure, one replica, persistent `/data` volume.
  The worker thread starts in the FastAPI lifespan and recovers interrupted jobs at
  startup.
- Frontend: Streamlit Community Cloud app pointed at the Railway `BACKEND_URL`. Streamlit
  provides its own viewer sign-in; application login is handled by the backend JWT.
- Verified application commit: `d97f54a4803300ee1d33e0a6e84d95d44a8a4c46`.

## 7. Production scale design (not provisioned in the prototype)

### Assumptions

- 2,000 active accountants across 300 firms; ~200 concurrent users at peak.
- 5,000 document uploads/day averaging 8 pages, with bursts of 50 files per workspace.
- 20 queries/second at peak, 99% of queries expected under 1.5 s.
- Documents retained for 7 years for audit; average original file 2 MiB.

### What scales separately

| Concern | Prototype | Production approach |
|---|---|---|
| API | One FastAPI process + worker thread | Autoscaled stateless API replicas behind a load balancer |
| Queue | SQLite `jobs` table | Distributed queue (e.g., Postgres-backed or Redis/RabbitMQ) with visibility timeouts |
| Workers | Single thread, lease-based claiming | Separate OCR and indexing worker pools, autoscaled on queue depth and age |
| Storage | SQLite + local upload directory | PostgreSQL for metadata; object storage for originals; managed FTS/OpenSearch for retrieval |
| Cache | Bounded in-process TTL cache | Shared Redis with the same scoped key and TTL/index-version invalidation |
| Frontend | Streamlit Cloud | Streamlit behind CDN or a React SPA if richer UX is needed |

### Backlog, query and dependency signals

- Alert on queued-job count, oldest queued age, processing jobs with stale leases,
  failed-job rate, extraction duration p95, FTS query p95 and cache hit ratio.
- Bound OCR work with per-firm queues, fair scheduling, concurrency limits
  (`PRACTICE_OCR_CONCURRENCY`), page caps (`PRACTICE_MAX_PAGES`), timeouts and separate
  pools so one busy firm cannot starve others.
- If Tesseract is slow or unavailable, flag pages for review instead of failing the
  entire job; if the optional model API times out, use the extractive fallback. Neither
  dependency blocks already ready documents from being searched.

### Capacity and cost trade-offs

- SQLite is free and simple for one node but has a single writer; PostgreSQL adds
  operational cost and enables horizontal readers. Object storage is cheaper than large
  mounted volumes and enables lifecycle policies. A separate search index costs more
  infrastructure but removes FTS from the database write path. A shared Redis cache adds
  a service but gives consistent hits across API replicas.
- Bounded retries (3), page/file limits and OCR concurrency cap worst-case spend; a
  paid model is optional and evidence-checked.

## 8. Security considerations

- Passwords are bcrypt-hashed; JWTs are HS256-signed and expire. `PRACTICE_JWT_SECRET`
  must be set privately in deployment; the committed example contains only a placeholder.
- All tenant data access is server-side; the frontend is never trusted for authorization.
- Uploaded bytes are treated as data. Extension, size, empty file and magic-byte checks
  run before storage; filenames are sanitised.
- CORS allows open origins with credentials disabled; bearer tokens are supplied by the
  Streamlit client. Production should replace `*` with explicit frontend origins.
- Failure simulation is gated by demo mode and firm owner/admin role.
- No credentials, private env files, API keys or JWT secrets are committed; demo
  credentials are intentionally scoped to fictional `@*.demo` accounts and supplied
  privately. Fixture ZIP/PDFs are not redistributed.

## 9. Design trade-offs

| Choice | Benefit | Cost / mitigation |
|---|---|---|
| Streamlit | Fast, clean full-stack UI for a small prototype | Less control over routing; backend enforces all access rules |
| FastAPI | Typed contracts, automatic docs, easy TestClient evaluation | In-process worker limits throughput; production uses separate workers |
| SQLite + FTS5 | Zero-service setup, durable WAL storage, fast local retrieval | Single-writer scale ceiling; production path documented above |
| Tesseract | Free, local OCR with word confidence | Slower and environment-sensitive; only invoked when needed, flags uncertainty |
| Extractive-first answering | Explainable, no fabricated answers | Noisy phrasing on some questions (e.g., timber total); documented limitation |
| 180 s lease + 3 attempts | Recovers crashes without infinite loops | Very long jobs may be reprocessed; page/file caps bound duration |

## 10. Related documents

[HLD/High_Level_Design.md](HLD/High_Level_Design.md) (folder copy),
[HLD/Architecture_Diagram.md](HLD/Architecture_Diagram.md),
[LLD.md](LLD.md),
[EVALUATION.md](EVALUATION.md),
[IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md),
[DEMO_GUIDE.md](DEMO_GUIDE.md),
[SUBMISSION.md](SUBMISSION.md).
