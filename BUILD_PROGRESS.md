# Build Progress

Last updated: documentation phase complete; deployment pending.

## Status

| Phase | Status |
|---|---|
| 1 – Inspect assignment, fixtures, environment | DONE |
| 2 – Project structure, requirements checklist, database | DONE |
| 3 – Auth and workspace management | DONE |
| 4 – Upload, OCR, extraction, invoice parsing | DONE |
| 5 – Background processing, dedupe, retry, recovery | DONE |
| 6 – Search, chat, citations, caching | DONE |
| 7 – Streamlit frontend | DONE |
| 8 – Fixtures + automated tests | DONE (14 passed, 6 warnings, 28.24s) |
| 9 – Fixes + evaluation evidence | DONE (screenshots partial) |
| 10 – HLD, LLD, README, implementation notes, guides | DONE |
| 11 – Publish GitHub repository | DONE: https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence |
| 12 – Deploy backend on Railway | DONE: https://practice-desk-document-intelligence-production.up.railway.app (volume /data) |
| 13 – Deploy frontend on Streamlit Cloud | DONE: https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app |
| 14 – Verify live application | IN PROGRESS: frontend↔backend login verified; upload/chat/isolation checks pending |
| 15 – Demo/interview guides + submission checklist | DONE (URLs filled; live verification pending) |

## Working locally

- Backend: `uvicorn backend.main:app --host 0.0.0.0 --port 8000` (health OK, OCR available)
- Frontend: `streamlit run frontend/app.py --server.port 8501`
- Database seeded; Juniper Transit has 8 documents (7 ready, 1 failed damaged PDF),
  index version 7.
- Tests: `.\.venv\Scripts\python.exe -m pytest -q` → 14 passed.

## Unresolved issues / notes

1. Docker not installed locally → Compose files provided but not executed.
2. Handwriting OCR is conservative (flags for review); optional Gemini vision.
3. Automated screenshots: login, dashboard and Documents captured; remaining states
   returned stale frames from a background tab → manual capture steps documented.
4. No Git commits or public repository yet at the time of writing (Git initialized
   at the end of the documentation phase).
5. No Railway or Streamlit deployment URLs yet; do not claim them.
6. Demo password stays private in `.demo_credentials.local` (git-ignored).

## Next move

1. User approves public repository publication → create GitHub repo, push, tag v1.0.0.
2. User logs in to Railway → deploy backend with `/data` volume, verify `/health`.
3. User logs in to Streamlit Community Cloud → deploy `frontend/app.py` with
   `BACKEND_URL` secret.
4. Verify the live app and update `SUBMISSION_CHECKLIST.md` with real URLs and SHA.

Railway redeploy trigger: root Dockerfile build checked at 2026-12-17 00:28.
