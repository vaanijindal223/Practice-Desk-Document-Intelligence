"""Bounded SQLite job-queue worker with leases, retries and restart recovery."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime, timedelta, timezone

from . import config, database
from .services import extraction, indexing, invoice_parser

logger = logging.getLogger("practice_desk.worker")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def enqueue_job(document_id: str, workspace_id: int, simulate_transient_failure: bool = False) -> str:
    import uuid

    job_id = str(uuid.uuid4())
    with database.transaction() as conn:
        conn.execute(
            """INSERT INTO jobs(id,document_id,workspace_id,simulate_transient_failure)
               VALUES (?,?,?,?)""",
            (job_id, document_id, workspace_id, int(simulate_transient_failure)),
        )
    return job_id


def recover_interrupted_jobs(*, force: bool = False) -> int:
    """Return interrupted processing jobs to the queue.

    force=True is used only at worker startup when no worker thread is running.
    Otherwise only jobs with an expired/missing lease are recovered.
    """
    recovered = 0
    now = _now()
    with database.transaction() as conn:
        if force:
            rows = conn.execute("SELECT id FROM jobs WHERE state='processing'").fetchall()
        else:
            rows = conn.execute(
                """SELECT id FROM jobs
                   WHERE state='processing' AND (lease_until IS NULL OR lease_until < ?)""",
                (now,),
            ).fetchall()
        for row in rows:
            conn.execute(
                """UPDATE jobs SET state='queued', stage=NULL, lease_until=NULL, updated_at=?
                   WHERE id=? AND state='processing'""",
                (now, row["id"]),
            )
            conn.execute(
                """UPDATE documents SET status='queued', stage=NULL
                   WHERE id=(SELECT document_id FROM jobs WHERE id=?) AND status='processing'""",
                (row["id"],),
            )
            recovered += 1
        # One-time-safe migration: completed documents must not keep the indexing stage.
        conn.execute("UPDATE documents SET stage='completed' WHERE status='ready' AND stage='indexing'")
        conn.execute("UPDATE jobs SET stage='completed' WHERE state='ready' AND stage='indexing'")
    return recovered


def claim_job(worker_id: str) -> dict | None:
    now = _now()
    lease_until = (datetime.now(timezone.utc) + timedelta(seconds=config.JOB_LEASE_SECONDS)).isoformat()
    with database.transaction() as conn:
        # Recover expired leases from crashed workers before claiming.
        conn.execute(
            """UPDATE jobs SET state='queued', lease_until=NULL, updated_at=?
               WHERE state='processing' AND lease_until IS NOT NULL AND lease_until < ?""",
            (now, now),
        )
        row = conn.execute(
            "SELECT * FROM jobs WHERE state='queued' ORDER BY created_at, rowid LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        claimed = conn.execute(
            """UPDATE jobs SET state='processing', attempts=attempts+1, lease_until=?,
               stage='extraction', updated_at=? WHERE id=? AND state='queued'""",
            (lease_until, now, row["id"]),
        )
        if claimed.rowcount != 1:
            return None
        conn.execute(
            "UPDATE documents SET status='processing', stage='extraction', error=NULL WHERE id=?",
            (row["document_id"],),
        )
        job = dict(row)
        job["attempts"] = int(row["attempts"]) + 1
        job["state"] = "processing"
        job["stage"] = "extraction"
        job["lease_until"] = lease_until
        return job


def _set_document(document_id: str, status: str, stage: str | None, error: str | None = None) -> None:
    with database.transaction() as conn:
        if status == "ready":
            conn.execute(
                "UPDATE documents SET status=?, stage=?, error=NULL, ready_at=? WHERE id=?",
                (status, stage, _now(), document_id),
            )
        else:
            conn.execute(
                "UPDATE documents SET status=?, stage=?, error=? WHERE id=?",
                (status, stage, error, document_id),
            )


def _set_job(job_id: str, state: str, stage: str | None, error: str | None = None, retry: bool = False) -> None:
    with database.transaction() as conn:
        conn.execute(
            """UPDATE jobs SET state=?, stage=?, error=?, lease_until=NULL, updated_at=?
               WHERE id=?""",
            (state, stage, error, _now(), job_id),
        )


def process_job(job: dict) -> None:
    document_id = job["document_id"]
    try:
        _set_document(document_id, "processing", "extraction")
        if job["simulate_transient_failure"] and job["attempts"] == 1:
            raise RuntimeError("Demo transient extraction failure (attempt 1 of 3)")
        conn = database.connect()
        try:
            document = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        finally:
            conn.close()
        if document is None:
            raise RuntimeError("Document record is missing")
        from pathlib import Path

        extension = Path(document["filename"]).suffix.lower()
        extracted = extraction.extract_document(Path(document["stored_path"]), extension)
        invoice = invoice_parser.parse_invoice(document_id, extracted["pages"], extracted["flags"])

        with database.transaction() as conn:
            conn.execute("DELETE FROM document_pages WHERE document_id=?", (document_id,))
            conn.execute("DELETE FROM invoice_fields WHERE document_id=?", (document_id,))
            conn.execute("DELETE FROM invoice_line_items WHERE document_id=?", (document_id,))
            conn.execute("DELETE FROM extraction_flags WHERE document_id=?", (document_id,))
            for page in extracted["pages"]:
                conn.execute(
                    """INSERT INTO document_pages(document_id,page_number,text,blocks_json,source)
                       VALUES (?,?,?,?,?)""",
                    (
                        document_id,
                        page["page_number"],
                        page["text"],
                        json.dumps(page.get("blocks", [])),
                        page.get("source", "text"),
                    ),
                )
            for field in invoice["fields"]:
                conn.execute(
                    """INSERT INTO invoice_fields(document_id,field_name,field_value,page_number,bbox_json,anchor,confidence)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        document_id,
                        field["field_name"],
                        field["field_value"],
                        field["page_number"],
                        json.dumps(field.get("bbox")),
                        field.get("anchor"),
                        field.get("confidence"),
                    ),
                )
            for item in invoice["line_items"]:
                conn.execute(
                    """INSERT INTO invoice_line_items(document_id,page_number,row_number,description,
                       quantity,unit_price,amount,bbox_json,anchor,confidence)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (
                        document_id,
                        item["page_number"],
                        item["row_number"],
                        item["description"],
                        item["quantity"],
                        item["unit_price"],
                        item["amount"],
                        json.dumps(item.get("bbox")),
                        item.get("anchor"),
                        item.get("confidence"),
                    ),
                )
            for warning in invoice["warnings"]:
                conn.execute(
                    """INSERT INTO extraction_flags(document_id,page_number,flag_type,message,bbox_json,anchor,confidence)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        document_id,
                        warning.get("page_number") or 1,
                        warning["warning_type"],
                        warning["message"],
                        None,
                        None,
                        None,
                    ),
                )
            for flag in extracted["flags"]:
                conn.execute(
                    """INSERT INTO extraction_flags(document_id,page_number,flag_type,message,bbox_json,anchor,confidence)
                       VALUES (?,?,?,?,?,?,?)""",
                    (
                        document_id,
                        flag["page_number"],
                        flag["flag_type"],
                        flag["message"],
                        json.dumps(flag.get("bbox")),
                        flag.get("anchor"),
                        flag.get("confidence"),
                    ),
                )

        _set_document(document_id, "processing", "indexing")
        _set_job(job["id"], "processing", "indexing")
        chunks = indexing.build_chunks(document_id, job["workspace_id"], extracted["pages"])
        indexing.publish_document_index(document_id, job["workspace_id"], chunks)
        _set_document(document_id, "ready", "completed")
        _set_job(job["id"], "ready", "completed")
        logger.info("Processed document %s (%s chunks)", document_id, len(chunks))
    except Exception as exc:
        message = str(exc)[:400]
        attempts = int(job["attempts"])
        if attempts < int(job["max_attempts"]):
            with database.transaction() as conn:
                conn.execute(
                    """UPDATE jobs SET state='queued', stage='extraction', error=?, lease_until=NULL,
                       updated_at=? WHERE id=?""",
                    (message, _now(), job["id"]),
                )
                conn.execute(
                    "UPDATE documents SET status='queued', stage='extraction', error=? WHERE id=?",
                    (message, document_id),
                )
            logger.warning("Job %s attempt %s failed: %s", job["id"], attempts, message)
        else:
            _set_job(job["id"], "failed", job.get("stage") or "extraction", message)
            _set_document(document_id, "failed", job.get("stage") or "extraction", message)
            logger.error("Job %s failed permanently: %s", job["id"], message)


class Worker:
    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread and self.thread.is_alive() and not self.stop_event.is_set():
            return
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)
        recover_interrupted_jobs(force=True)
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name="practice-desk-worker", daemon=True)
        self.thread.start()
        logger.info("Background worker started")

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)

    def _run(self) -> None:
        worker_id = f"worker-{threading.get_ident()}"
        while not self.stop_event.is_set():
            job = claim_job(worker_id)
            if job is None:
                self.stop_event.wait(config.WORKER_POLL_SECONDS)
                continue
            try:
                process_job(job)
            except Exception as exc:  # error isolation between jobs
                logger.exception("Unhandled worker error for job %s: %s", job["id"], exc)


worker = Worker()


def run_forever() -> None:
    """Standalone container entry point: block until terminated."""
    import signal
    import threading

    worker.start()
    stop = threading.Event()

    def handle_stop(signum, frame):
        stop.set()

    signal.signal(signal.SIGTERM, handle_stop)
    signal.signal(signal.SIGINT, handle_stop)
    stop.wait()
    worker.stop()


if __name__ == "__main__":
    run_forever()
