"""Runtime configuration for Practice Desk."""
from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("PRACTICE_DATA_DIR", ROOT_DIR / "data")).resolve()
DB_PATH = Path(os.getenv("PRACTICE_DB_PATH", DATA_DIR / "practice_desk.db")).resolve()
UPLOAD_DIR = Path(os.getenv("PRACTICE_UPLOAD_DIR", DATA_DIR / "uploads")).resolve()

JWT_SECRET = os.getenv("PRACTICE_JWT_SECRET", "local-dev-secret-change-me")
JWT_ALGORITHM = "HS256"
TOKEN_TTL_SECONDS = int(os.getenv("PRACTICE_TOKEN_TTL", "86400"))

MAX_UPLOAD_BYTES = int(os.getenv("PRACTICE_MAX_UPLOAD_BYTES", str(35 * 1024 * 1024)))
MAX_PAGES = int(os.getenv("PRACTICE_MAX_PAGES", "250"))
OCR_CONCURRENCY = int(os.getenv("PRACTICE_OCR_CONCURRENCY", "1"))
WORKER_POLL_SECONDS = float(os.getenv("PRACTICE_WORKER_POLL", "0.5"))
JOB_LEASE_SECONDS = int(os.getenv("PRACTICE_JOB_LEASE_SECONDS", "180"))
MAX_JOB_ATTEMPTS = int(os.getenv("PRACTICE_MAX_JOB_ATTEMPTS", "3"))

CACHE_MAX_ITEMS = int(os.getenv("PRACTICE_CACHE_MAX_ITEMS", "64"))
CACHE_TTL_SECONDS = int(os.getenv("PRACTICE_CACHE_TTL", "300"))
RETRIEVAL_CONFIG_VERSION = os.getenv("PRACTICE_RETRIEVAL_VERSION", "v1")
MODEL_CONFIG_VERSION = os.getenv("PRACTICE_MODEL_VERSION", "extractive-v1")

DEMO_MODE = os.getenv("PRACTICE_DEMO_MODE", "true").lower() in {"1", "true", "yes"}
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
GEMINI_TIMEOUT_SECONDS = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "8"))

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}

DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def database_url() -> str:
    return str(DB_PATH)
