# Submission Checklist

Status snapshot: local prototype complete and tested; **public repository and
deployments are pending user approval/authentication**. Nothing below is claimed as
done until it is verified.

## Deliverable 1 – Live demo link

- Public Streamlit URL: **https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/**
- Verified: the deployed app loads, and registration/login reaches the Railway backend
  (signed-in session observed in the live app).
- Local demo: `http://127.0.0.1:8501` (backend `http://127.0.0.1:8000`)

## Deliverable 2 – Public GitHub repository

- Repository: **https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence**
- Commit SHA: recorded in the final release commit (`git rev-parse v1.0.0`)
- Release tag: **v1.0.0** (re-tagged on the final verified commit)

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
| Result | **16 passed, 6 warnings in 27.26s** |
| Suite | `tests/test_workflow.py` |

## Railway backend URL

- **https://practice-desk-document-intelligence-production.up.railway.app**
- `/health` returns `{"status":"ok","database":"/data/practice_desk.db","ocr_available":true,"demo_mode":true}`
- Persistent volume mounted at `/data`; single replica.

## Deployment verification status

- Backend deployed: YES (Railway, healthy)
- Frontend deployed: YES (Streamlit Community Cloud)
- Live frontend to backend connectivity: VERIFIED (registration/login from the live UI)
- Full live end-to-end verification (upload, OCR, chat, isolation on the deployed
  instance): IN PROGRESS – repeat the local checks in `docs/DEMO_GUIDE.md` against the
  live URL
- Local verification: complete (16 automated checks passed; backend `/health` OK)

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
- Railway trial resources (single replica, 1 GB RAM) - the account has 19 days / $5
  of trial credit left.
- The deployed database starts empty: create a workspace and upload documents before
  a reviewer demo.
- Automated UI screenshots only partially captured (stale frames in the background
  browser tab); manual steps documented in `docs/DEMO_GUIDE.md`.

## Private reviewer credentials

Temporary demo credentials are **not** committed. They are in
`.demo_credentials.local` (git-ignored) on the development machine, generated from
`PRACTICE_DEMO_PASSWORD`. Share them privately with reviewers (e.g., through the
company's submission channel), never in this repository.

## Remaining manual actions

1. In the live app, create a workspace and upload documents (the deployed DB is empty).
2. Re-tag `v1.0.0` on the final commit and record the SHA in this checklist.
3. Decide about the Railway plan before the trial ends (19 days / $5 credit).
4. Submit the deliverables through the company's submission form yourself (not done
   automatically).

