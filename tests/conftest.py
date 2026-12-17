"""Test setup: isolated temporary database and uploads directory."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest


@pytest.fixture(scope="session", autouse=True)
def isolated_config():
    temp_dir = Path(tempfile.mkdtemp(prefix="practice-desk-tests-"))
    os.environ["PRACTICE_DATA_DIR"] = str(temp_dir)
    os.environ["PRACTICE_DB_PATH"] = str(temp_dir / "test.db")
    os.environ["PRACTICE_UPLOAD_DIR"] = str(temp_dir / "uploads")
    os.environ["PRACTICE_JWT_SECRET"] = "test-secret"
    os.environ["PRACTICE_WORKER_POLL"] = "0.02"
    yield temp_dir


@pytest.fixture()
def client(isolated_config):
    from fastapi.testclient import TestClient

    from backend import database
    from backend.main import app
    from backend.worker import worker

    worker.stop()
    database.init_db()
    conn = database.connect()
    try:
        # Isolate each test's data while keeping the session-scoped DB file/schema.
        for table in [
            "chat_messages",
            "chunks",
            "extraction_flags",
            "invoice_line_items",
            "invoice_fields",
            "document_pages",
            "jobs",
            "documents",
            "workspace_assignments",
            "workspaces",
            "firm_memberships",
            "users",
            "firms",
        ]:
            conn.execute(f"DELETE FROM {table}")
        conn.execute("DELETE FROM chunks_fts")
        conn.commit()
    finally:
        conn.close()
    upload_dir = Path(os.environ["PRACTICE_UPLOAD_DIR"])
    if upload_dir.exists():
        for child in upload_dir.glob("**/*"):
            if child.is_file():
                try:
                    child.unlink()
                except OSError:
                    pass
    worker.start()
    with TestClient(app) as test_client:
        yield test_client
    worker.stop()
