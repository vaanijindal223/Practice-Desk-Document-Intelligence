"""Document upload, status, extraction, preview and authorized download."""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from .. import auth, config, database
from ..models import DocumentOut, ExtractionOut
from ..services import extraction
from ..worker import enqueue_job

router = APIRouter(prefix="/api", tags=["documents"])


def _doc_out(row) -> dict:
    return {
        "id": row["id"],
        "workspace_id": row["workspace_id"],
        "filename": row["filename"],
        "content_hash": row["content_hash"],
        "mime_type": row["mime_type"],
        "size_bytes": row["size_bytes"],
        "status": row["status"],
        "stage": row["stage"],
        "error": row["error"],
        "created_at": row["created_at"],
    }


@router.post("/documents/upload")
async def upload_documents(
    files: list[UploadFile] = File(...),
    workspace_id: int = Form(...),
    simulate_transient_failure: bool = Form(False),
    user: dict = Depends(auth.current_user),
):
    workspace = auth.require_workspace_access(workspace_id, user, {"read", "write"})
    if simulate_transient_failure:
        if not config.DEMO_MODE:
            raise HTTPException(status_code=403, detail="Failure simulation is disabled")
        membership = None
        conn = database.connect()
        try:
            membership = conn.execute(
                "SELECT role FROM firm_memberships WHERE firm_id=? AND user_id=?",
                (workspace["firm_id"], user["id"]),
            ).fetchone()
        finally:
            conn.close()
        if membership is None or membership["role"] not in {"owner", "admin"}:
            raise HTTPException(status_code=403, detail="Only demo administrators may simulate failures")
    created = []
    for upload in files:
        data = await upload.read()
        extension, mime_type = extraction.detect_file_type(data, upload.filename or "document")
        filename = extraction.safe_filename(upload.filename or "document")
        content_hash = extraction.content_hash(data)
        conn = database.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute(
                """SELECT * FROM documents WHERE workspace_id=? AND content_hash=?""",
                (workspace_id, content_hash),
            ).fetchone()
            if existing:
                conn.commit()
                created.append({**_doc_out(existing), "duplicate": True})
                continue
            document_id = str(uuid.uuid4())
            relative = Path(str(workspace_id)) / f"{document_id}{extension}"
            stored_path = config.UPLOAD_DIR / relative
            stored_path.parent.mkdir(parents=True, exist_ok=True)
            stored_path.write_bytes(data)
            conn.execute(
                """INSERT INTO documents(id,workspace_id,uploader_id,filename,stored_path,content_hash,
                   mime_type,size_bytes,status,stage)
                   VALUES (?,?,?,?,?,?,?,?,'queued','extraction')""",
                (
                    document_id,
                    workspace_id,
                    user["id"],
                    filename,
                    str(stored_path),
                    content_hash,
                    mime_type,
                    len(data),
                ),
            )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        enqueue_job(document_id, workspace_id, simulate_transient_failure)
        conn = database.connect()
        try:
            row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            created.append({**_doc_out(row), "duplicate": False})
        finally:
            conn.close()
    return {"documents": created}


@router.get("/workspaces/{workspace_id}/documents", response_model=list[DocumentOut])
def list_documents(workspace_id: int, user: dict = Depends(auth.current_user)):
    auth.require_workspace_access(workspace_id, user, {"read"})
    conn = database.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM documents WHERE workspace_id=? ORDER BY created_at DESC, id DESC",
            (workspace_id,),
        ).fetchall()
        return [_doc_out(row) for row in rows]
    finally:
        conn.close()


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    auth.require_workspace_access(row["workspace_id"], user, {"read"})
    return _doc_out(row)


@router.get("/documents/{document_id}/extraction", response_model=ExtractionOut)
def get_extraction(document_id: str, user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        document = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        auth.require_workspace_access(document["workspace_id"], user, {"read"})
        pages = conn.execute(
            "SELECT page_number,text,blocks_json,source FROM document_pages WHERE document_id=? ORDER BY page_number",
            (document_id,),
        ).fetchall()
        fields = conn.execute(
            "SELECT * FROM invoice_fields WHERE document_id=? ORDER BY field_name", (document_id,)
        ).fetchall()
        items = conn.execute(
            "SELECT * FROM invoice_line_items WHERE document_id=? ORDER BY page_number,row_number",
            (document_id,),
        ).fetchall()
        flags = conn.execute(
            "SELECT * FROM extraction_flags WHERE document_id=? ORDER BY page_number,id", (document_id,)
        ).fetchall()
    finally:
        conn.close()
    encode = lambda value: json.loads(value) if value else None
    return {
        "document": _doc_out(document),
        "pages": [
            {"page_number": p["page_number"], "text": p["text"], "blocks": encode(p["blocks_json"]), "source": p["source"]}
            for p in pages
        ],
        "invoice_fields": [
            {
                "field_name": f["field_name"],
                "field_value": f["field_value"],
                "page_number": f["page_number"],
                "bbox": encode(f["bbox_json"]),
                "anchor": f["anchor"],
                "confidence": f["confidence"],
            }
            for f in fields
        ],
        "line_items": [
            {
                "page_number": i["page_number"],
                "row_number": i["row_number"],
                "description": i["description"],
                "quantity": i["quantity"],
                "unit_price": i["unit_price"],
                "amount": i["amount"],
                "bbox": encode(i["bbox_json"]),
                "anchor": i["anchor"],
                "confidence": i["confidence"],
            }
            for i in items
        ],
        "warnings": [
            {
                "page_number": f["page_number"],
                "type": f["flag_type"],
                "message": f["message"],
            }
            for f in flags
            if f["flag_type"] in {"total_mismatch", "subtotal_mismatch", "tax_detail_unavailable"}
        ],
        "flags": [
            {
                "page_number": f["page_number"],
                "type": f["flag_type"],
                "message": f["message"],
                "bbox": encode(f["bbox_json"]),
                "anchor": f["anchor"],
                "confidence": f["confidence"],
            }
            for f in flags
            if f["flag_type"] not in {"total_mismatch", "subtotal_mismatch", "tax_detail_unavailable"}
        ],
    }


@router.get("/documents/{document_id}/export.json")
def export_json(document_id: str, user: dict = Depends(auth.current_user)):
    return get_extraction(document_id, user)


@router.get("/documents/{document_id}/file")
def download_document(document_id: str, user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    auth.require_workspace_access(row["workspace_id"], user, {"read"})
    return FileResponse(row["stored_path"], filename=row["filename"], media_type=row["mime_type"])


@router.get("/documents/{document_id}/preview")
def preview_document(document_id: str, page: int = 1, user: dict = Depends(auth.current_user)):
    """Authorized page image for inline preview and evidence citation."""
    import io

    import pymupdf
    from PIL import Image
    from fastapi.responses import StreamingResponse

    conn = database.connect()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    auth.require_workspace_access(row["workspace_id"], user, {"read"})
    try:
        if row["mime_type"] == "application/pdf":
            doc = pymupdf.open(row["stored_path"])
            if page < 1 or page > len(doc):
                raise HTTPException(status_code=400, detail="Page number out of range")
            pixmap = doc[page - 1].get_pixmap(dpi=130)
            image_bytes = pixmap.tobytes("png")
            doc.close()
        else:
            if page != 1:
                raise HTTPException(status_code=400, detail="Image documents have one page")
            with Image.open(row["stored_path"]) as image:
                buffer = io.BytesIO()
                image.convert("RGB").save(buffer, format="PNG")
                image_bytes = buffer.getvalue()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Preview unavailable: {exc}")
    return StreamingResponse(io.BytesIO(image_bytes), media_type="image/png")


@router.post("/documents/{document_id}/retry")
def retry_document(document_id: str, user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        document = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        auth.require_workspace_access(document["workspace_id"], user, {"read", "write"})
        workspace_row = conn.execute(
            "SELECT firm_id FROM workspaces WHERE id=?", (document["workspace_id"],)
        ).fetchone()
        role_row = conn.execute(
            "SELECT role FROM firm_memberships WHERE firm_id=? AND user_id=?",
            (workspace_row["firm_id"], user["id"]),
        ).fetchone()
        if role_row is None or role_row["role"] == "client":
            raise HTTPException(status_code=403, detail="Client users cannot retry jobs")
        job = conn.execute("SELECT * FROM jobs WHERE document_id=?", (document_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=400, detail="No processing job exists")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """UPDATE jobs SET state='queued', attempts=0, stage='extraction', error=NULL,
               lease_until=NULL, updated_at=datetime('now') WHERE id=?""",
            (job["id"],),
        )
        conn.execute(
            "UPDATE documents SET status='queued', stage='extraction', error=NULL WHERE id=?",
            (document_id,),
        )
        # Remove only this document's previous output; the job remains the single source of truth.
        conn.execute("DELETE FROM chunks WHERE document_id=?", (document_id,))
        conn.execute("DELETE FROM document_pages WHERE document_id=?", (document_id,))
        conn.execute("DELETE FROM invoice_fields WHERE document_id=?", (document_id,))
        conn.execute("DELETE FROM invoice_line_items WHERE document_id=?", (document_id,))
        conn.execute("DELETE FROM extraction_flags WHERE document_id=?", (document_id,))
        conn.execute("UPDATE workspaces SET index_version=index_version+1 WHERE id=?", (document["workspace_id"],))
        conn.commit()
        return {"document_id": document_id, "job_id": job["id"], "status": "queued"}
    except HTTPException:
        conn.rollback()
        raise
    finally:
        conn.close()
