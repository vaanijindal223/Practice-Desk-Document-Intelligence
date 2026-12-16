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

    from backend.database import init_db
    from backend.main import app
    from backend.worker import worker

    init_db()
    worker.start()
    with TestClient(app) as test_client:
        yield test_client
