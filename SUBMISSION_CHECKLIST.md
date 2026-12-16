# Submission Checklist

Status snapshot: local prototype complete and tested; **public repository and
deployments are pending user approval/authentication**. Nothing below is claimed as
done until it is verified.

## Deliverable 1 – Live demo link

- Public Streamlit URL: **PENDING** (Streamlit Community Cloud login required)
- Local demo: `http://127.0.0.1:8501` (backend `http://127.0.0.1:8000`)

## Deliverable 2 – Public GitHub repository

- Repository: **PENDING** (to be published as `Practice-Desk-Document-Intelligence`
  after user approval)
- Commit SHA: **PENDING** (local commits exist once Git is initialized)
- Release tag: **PENDING** (`v1.0.0` planned after final verification)

## Deliverable 3 – HLD

- [HLD/High_Level_Design.md](HLD/High_Level_Design.md)
- [HLD/Architecture_Diagram.md](HLD/Architecture_Diagram.md)

## Deliverable 4 – LLD

- [LLD/Low_Level_Design.md](LLD/Low_Level_Design.md)
- [LLD/API_Contracts.md](LLD/API_Contracts.md)
- [LLD/Database_Design.md](LLD/Database_Design.md)
- [LLD/Sequence_Diagram.md](LLD/Sequence_Diagram.md)

## Deliverable 5 – Evidence and evaluation

- [evaluation/Evaluation_Report.md](evaluation/Evaluation_Report.md)
- [evaluation/Implementation_Notes.md](evaluation/Implementation_Notes.md)
- [evaluation/screenshots](evaluation/screenshots)

## Test execution summary

| Item | Actual result |
|---|---|
| Command | `.\.venv\Scripts\python.exe -m pytest -q` |
| Result | **14 passed, 6 warnings in 28.24s** |
| Suite | `tests/test_workflow.py` |

## Railway backend URL

- **PENDING** – requires Railway account access and a persistent volume at `/data`.

## Deployment verification status

- Backend deployed: NO (pending)
- Frontend deployed: NO (pending)
- Live end-to-end verification: NOT PERFORMED (no deployment yet)
- Local verification: backend `/health` OK with OCR available; frontend health 200;
  fixtures indexed; screenshots captured for login/dashboard/documents.

## Local execution commands

```powershell
# one-time setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
pip install -r frontend\requirements.txt
Copy-Item .env.example .env

# demo data (password from env, never committed)
$env:PRACTICE_DEMO_PASSWORD = "<private>"
.\.venv\Scripts\python.exe scripts\seed_demo.py

# run
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --port 8000
.\.venv\Scripts\python.exe -m streamlit run frontend\app.py --server.port 8501

# tests
.\.venv\Scripts\python.exe -m pytest -q
```

## Known limitations

- Conservative handwriting recognition (flags for review; optional Gemini for vision).
- Single backend replica (SQLite); production path is PostgreSQL/object storage.
- Docker images provided but not executed locally (no Docker CLI).
- Public deployments and deployed screenshots not available yet.
- Automated UI screenshots only partially captured (stale frames in the background
  browser tab); manual steps documented in `docs/DEMO_GUIDE.md`.

## Private reviewer credentials

Temporary demo credentials are **not** committed. They are in
`.demo_credentials.local` (git-ignored) on the development machine, generated from
`PRACTICE_DEMO_PASSWORD`. Share them privately with reviewers (e.g., through the
company's submission channel), never in this repository.

## Remaining manual actions

1. Review and approve publishing the repository publicly.
2. Log in to GitHub, Railway and Streamlit Community Cloud when prompted.
3. Confirm whether any Railway plan/volume purchase is required.
4. After deployment, update this checklist with the actual URLs, commit SHA and tag.

