"""Firm and client workspace management with strict tenant checks."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .. import auth, database, models

router = APIRouter(prefix="/api", tags=["workspaces"])


@router.get("/firms", response_model=list[models.FirmOut])
def list_firms(user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        rows = conn.execute(
            """
            SELECT f.id, f.name FROM firms f
            JOIN firm_memberships fm ON fm.firm_id=f.id
            WHERE fm.user_id=? AND fm.is_active=1 ORDER BY f.id
            """,
            (user["id"],),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.post("/firms", response_model=models.FirmOut)
def create_firm(payload: models.FirmCreate, user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            firm_id = conn.execute("INSERT INTO firms(name) VALUES (?)", (payload.name,)).lastrowid
        except Exception:
            conn.rollback()
            raise HTTPException(status_code=409, detail="Firm name already exists")
        conn.execute(
            "INSERT INTO firm_memberships(firm_id,user_id,role) VALUES (?,?, 'owner')",
            (firm_id, user["id"]),
        )
        conn.commit()
        return {"id": firm_id, "name": payload.name}
    finally:
        conn.close()


@router.get("/workspaces", response_model=list[models.WorkspaceOut])
def list_workspaces(user: dict = Depends(auth.current_user)):
    return auth.accessible_workspaces(user)


@router.post("/workspaces", response_model=models.WorkspaceOut)
def create_workspace(payload: models.WorkspaceCreate, firm_id: int, user: dict = Depends(auth.current_user)):
    auth.require_firm_role(firm_id, {"owner", "admin"}, user)
    with database.transaction() as conn:
        try:
            ws_id = conn.execute(
                "INSERT INTO workspaces(firm_id,name) VALUES (?,?)", (firm_id, payload.name)
            ).lastrowid
        except Exception:
            raise HTTPException(status_code=409, detail="Workspace name already exists in this firm")
    return {"id": ws_id, "firm_id": firm_id, "name": payload.name, "index_version": 0}


@router.get("/workspaces/{workspace_id}/users")
def workspace_users(workspace_id: int, user: dict = Depends(auth.current_user)):
    auth.require_workspace_access(workspace_id, user, {"read", "manage"})
    conn = database.connect()
    try:
        rows = conn.execute(
            """
            SELECT u.id, u.email, u.full_name, fm.role AS firm_role, wa.role_in_workspace
            FROM workspace_assignments wa
            JOIN users u ON u.id=wa.user_id
            JOIN firm_memberships fm ON fm.user_id=u.id AND fm.firm_id=wa.workspace_id
            JOIN workspaces w ON w.id=wa.workspace_id
            WHERE wa.workspace_id=? AND fm.firm_id=w.firm_id
            ORDER BY u.id
            """,
            (workspace_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@router.post("/workspaces/{workspace_id}/assignments")
def assign_user(workspace_id: int, payload: models.AssignmentCreate, user: dict = Depends(auth.current_user)):
    workspace = auth.require_workspace_access(workspace_id, user, {"read", "manage"})
    conn = database.connect()
    try:
        row = conn.execute(
            "SELECT 1 FROM firm_memberships WHERE firm_id=? AND user_id=? AND is_active=1",
            (workspace["firm_id"], payload.user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=400, detail="User is not a member of this firm")
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO workspace_assignments(workspace_id,user_id,role_in_workspace)
               VALUES (?,?,?)
               ON CONFLICT(workspace_id,user_id) DO UPDATE SET role_in_workspace=excluded.role_in_workspace""",
            (workspace_id, payload.user_id, payload.role_in_workspace),
        )
        conn.commit()
        return {"workspace_id": workspace_id, "user_id": payload.user_id, "role": payload.role_in_workspace}
    except HTTPException:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/firms/{firm_id}/members")
def add_firm_member(firm_id: int, payload: models.MembershipCreate, user: dict = Depends(auth.current_user)):
    auth.require_firm_role(firm_id, {"owner", "admin"}, user)
    conn = database.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        target = conn.execute("SELECT id FROM users WHERE email=?", (payload.email,)).fetchone()
        if target is None:
            conn.rollback()
            raise HTTPException(status_code=404, detail="User must register first")
        conn.execute(
            """INSERT INTO firm_memberships(firm_id,user_id,role) VALUES (?,?,?)
               ON CONFLICT(firm_id,user_id) DO UPDATE SET role=excluded.role, is_active=1""",
            (firm_id, target["id"], payload.role),
        )
        if payload.workspace_id is not None:
            ws = conn.execute("SELECT firm_id FROM workspaces WHERE id=?", (payload.workspace_id,)).fetchone()
            if ws is None or ws["firm_id"] != firm_id:
                conn.rollback()
                raise HTTPException(status_code=400, detail="Workspace does not belong to this firm")
            conn.execute(
                """INSERT INTO workspace_assignments(workspace_id,user_id,role_in_workspace)
                   VALUES (?,?,?)
                   ON CONFLICT(workspace_id,user_id) DO UPDATE SET role_in_workspace=excluded.role_in_workspace""",
                (payload.workspace_id, target["id"], payload.role if payload.role in {"accountant", "client"} else "accountant"),
            )
        conn.commit()
        return {"user_id": target["id"], "email": payload.email, "role": payload.role}
    except HTTPException:
        raise
    finally:
        conn.close()
