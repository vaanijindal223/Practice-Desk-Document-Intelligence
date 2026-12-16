"""Authorized chat, search, history and citation routes."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import auth, database
from ..models import ChatRequest, ChatResponse
from ..services import chat as chat_service

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/workspaces/{workspace_id}/chat", response_model=ChatResponse)
def ask(workspace_id: int, payload: ChatRequest, user: dict = Depends(auth.current_user)):
    workspace = auth.require_workspace_access(workspace_id, user, {"read"})
    if payload.document_id:
        conn = database.connect()
        try:
            row = conn.execute(
                "SELECT workspace_id FROM documents WHERE id=?", (payload.document_id,)
            ).fetchone()
        finally:
            conn.close()
        if row is None or row["workspace_id"] != workspace_id:
            raise HTTPException(status_code=403, detail="Document is not in the active workspace")
    response = chat_service.answer_question(
        payload.question, workspace, user["id"], payload.document_id
    )
    chat_service.save_chat_message(user["id"], workspace_id, response, payload.document_id)
    return response


@router.get("/workspaces/{workspace_id}/chat/history")
def history(workspace_id: int, limit: int = Query(20, le=100), user: dict = Depends(auth.current_user)):
    auth.require_workspace_access(workspace_id, user, {"read"})
    conn = database.connect()
    try:
        rows = conn.execute(
            """SELECT id,question,answer,evidence_json,cache_status,elapsed_ms,created_at
               FROM chat_messages WHERE workspace_id=? AND user_id=?
               ORDER BY created_at DESC, id DESC LIMIT ?""",
            (workspace_id, user["id"], limit),
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "id": r["id"],
            "question": r["question"],
            "answer": r["answer"],
            "evidence": json.loads(r["evidence_json"]),
            "cache_status": r["cache_status"],
            "elapsed_ms": r["elapsed_ms"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]


@router.get("/workspaces/{workspace_id}/search")
def search(workspace_id: int, q: str, user: dict = Depends(auth.current_user)):
    auth.require_workspace_access(workspace_id, user, {"read"})
    from ..services import retrieval

    return retrieval.retrieve(q, workspace_id)["items"]


@router.get("/documents/{document_id}/citation")
def citation(document_id: str, page: int = 1, user: dict = Depends(auth.current_user)):
    """Validate access to an evidence reference and return preview metadata."""
    conn = database.connect()
    try:
        row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=404, detail="Document not found")
    auth.require_workspace_access(row["workspace_id"], user, {"read"})
    return {
        "document_id": document_id,
        "filename": row["filename"],
        "page": page,
        "preview_url": f"/api/documents/{document_id}/preview?page={page}",
    }
