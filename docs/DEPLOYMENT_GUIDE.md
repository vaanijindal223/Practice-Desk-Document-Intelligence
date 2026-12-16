# Deployment Guide

Status: **not yet deployed**. Deployment requires account access and approval, which
the user must provide. This guide records the exact steps and what is already prepared.

## What is already prepared

- `backend/Dockerfile` – Python image with Tesseract and system libraries, installs
  `backend/requirements.txt`, copies the app, exposes the service.
- `backend/entrypoint.sh` – starts Uvicorn on `0.0.0.0:$PORT` (Railway-provided port).
- `backend/railway.toml` – Railway build/deploy configuration.
- `frontend/Dockerfile` + `frontend/requirements.txt` – lightweight Streamlit image.
- `docker-compose.yml` – local frontend + backend.
- `.env.example` – every environment variable with placeholders.
- `.streamlit/secrets.toml.example` – `BACKEND_URL` example for Streamlit Cloud.

## Backend on Railway

1. Create a Railway account/project and connect the GitHub repository.
2. Set the service root directory to the repository root (the Dockerfile is
   `backend/Dockerfile`; adjust the Railway setting to point at it).
3. Add a **persistent volume** mounted at `/data`.
4. Environment variables:
   - `PRACTICE_DATA_DIR=/data`
   - `PRACTICE_DB_PATH=/data/practice_desk.db`
   - `PRACTICE_UPLOAD_DIR=/data/uploads`
   - `PRACTICE_JWT_SECRET=<long random secret>`
   - `PRACTICE_DEMO_MODE=true`
   - optionally `GEMINI_API_KEY`
   - cache/OCR/upload limits as needed
5. Deploy one replica. Wait for `/health` to return
   `{"status":"ok", "ocr_available":true, ...}`.
6. Note the public HTTPS URL (needed by the frontend).
7. Verify persistence: upload a document, restart the service, confirm the document
   and its index are still there.

Railway currently requires a verified account and may require a paid plan or trial
credit for always-on services and volumes. **Do not purchase anything without the
user's approval.**

## Frontend on Streamlit Community Cloud

1. Push the repository to GitHub (public).
2. On https://share.streamlit.io create an app from the repo:
   - Main file path: `frontend/app.py`
   - Requirements: `frontend/requirements.txt`
3. In app **Secrets**:

   ```toml
   BACKEND_URL = "https://<actual-railway-backend-url>"
   ```

4. Deploy and open the public URL in a separate browser session.

## Post-deployment verification checklist

- [ ] Backend `/health` reachable over HTTPS with OCR available
- [ ] Register/login on the deployed frontend
- [ ] Demo accounts work
- [ ] Firm/workspace isolation (403 on cross-firm document access)
- [ ] Upload text + scanned invoice; extraction and rows visible
- [ ] Long agreement question cites the correct page
- [ ] Unsupported question returns the exact no-answer string
- [ ] Duplicate upload returns the same ID
- [ ] Damaged PDF fails in isolation
- [ ] Retry recovers a transient failure
- [ ] Cache hit on a repeated question; invalidation after a new document
- [ ] Data survives a backend restart (volume)
- [ ] Genuine deployed screenshots captured

## Known blockers

- Railway and Streamlit Cloud accounts require the user to log in.
- Public repository publication requires the user's approval.
- No Docker CLI locally, so the images were not built in this environment.
