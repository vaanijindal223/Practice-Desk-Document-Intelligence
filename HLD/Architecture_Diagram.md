# Architecture Diagram

## Implemented prototype

```mermaid
flowchart TB
    subgraph User
        B[Browser]
    end
    subgraph "Streamlit Community Cloud"
        S[Streamlit frontend<br/>frontend/app.py]
    end
    subgraph "Railway service (1 replica)"
        F[FastAPI backend<br/>backend/main.py]
        A[Auth &amp; authorization<br/>backend/auth.py]
        W[Background worker<br/>backend/worker.py]
        X[Extraction / OCR /<br/>invoice parser]
        I[Indexing / retrieval /<br/>chat / cache]
    end
    subgraph "Railway volume /data"
        D[(SQLite WAL database)]
        O[(Original uploads)]
    end

    B -->|HTTPS| S
    S -->|"REST + JWT"| F
    F --> A
    F --> I
    F -->|enqueue job| D
    W -->|claim with lease| D
    W --> X
    X -->|pages, fields, rows, flags| D
    W --> I
    I -->|chunks + FTS5| D
    F -->|read/write| D
    X -->|original bytes| O
```

## Request/response paths

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant S as Streamlit
    participant F as FastAPI
    participant DB as SQLite
    participant W as Worker

    U->>S: Upload invoice
    S->>F: POST /api/documents/upload (JWT)
    F->>F: Validate firm/workspace/role, file signature, size
    F->>DB: Insert document + job (dedupe by SHA-256)
    F-->>S: 200 {document_id, status: queued}
    W->>DB: Claim job (lease)
    W->>W: Extract text / OCR pages / parse invoice
    W->>DB: Store pages, fields, rows, flags
    W->>DB: Publish chunks atomically, mark ready, bump index_version
    U->>S: Ask a question
    S->>F: POST /api/workspaces/{id}/chat
    F->>DB: Check membership, read index_version
    F->>F: Cache lookup -> BM25 retrieval -> grounded answer
    F-->>S: Answer + evidence + cache status + elapsed ms
```

## Isolation boundaries

```mermaid
flowchart LR
    subgraph "Firm A"
        A1[Owner/Admin]
        A2[Accountant - Juniper only]
        A3[Accountant - Meridian only]
        A4[Client]
        WA1[(Juniper Transit)]
        WA2[(Meridian Venue Works)]
    end
    subgraph "Firm B"
        B1[Admin]
        WB1[(Cedar Fulfilment)]
    end
    A1 --> WA1
    A1 --> WA2
    A2 --> WA1
    A3 --> WA2
    A4 --> WA1
    B1 --> WB1
```

Every request resolves the target document/workspace to its firm, then checks
membership and workspace assignment before answering; otherwise HTTP 403.
