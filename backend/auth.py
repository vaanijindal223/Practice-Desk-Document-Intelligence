"""JWT authentication and password hashing."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from . import config, database

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return pwd_context.verify(password, password_hash)
    except Exception:
        return False


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + timedelta(seconds=config.TOKEN_TTL_SECONDS),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def decode_token(token: str) -> Optional[int]:
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
        return int(payload["sub"])
    except (JWTError, ValueError, KeyError):
        return None


def current_user(token: str = Depends(oauth2_scheme)) -> dict:
    user_id = decode_token(token)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    conn = database.connect()
    try:
        row = conn.execute("SELECT id, email, full_name FROM users WHERE id=?", (user_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return dict(row)


def _membership(conn, user_id: int, firm_id: int) -> Optional[dict]:
    return conn.execute(
        "SELECT role, is_active FROM firm_memberships WHERE user_id=? AND firm_id=?",
        (user_id, firm_id),
    ).fetchone()


def require_firm_role(firm_id: int, roles: set[str], user: dict) -> dict:
    conn = database.connect()
    try:
        membership = _membership(conn, user["id"], firm_id)
    finally:
        conn.close()
    if membership is None or not membership["is_active"] or membership["role"] not in roles:
        raise HTTPException(status_code=403, detail="Not authorized for this firm")
    return user


def require_workspace_access(workspace_id: int, user: dict, modes: set[str] | None = None) -> dict:
    """Return workspace row only when the user is authorized.

    modes: 'read', 'write', 'manage'. Defaults to read+write for members.
    """
    modes = modes or {"read", "write"}
    conn = database.connect()
    try:
        workspace = conn.execute("SELECT * FROM workspaces WHERE id=?", (workspace_id,)).fetchone()
        if workspace is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
        membership = _membership(conn, user["id"], workspace["firm_id"])
        if membership is None or not membership["is_active"]:
            raise HTTPException(status_code=403, detail="Not authorized for this workspace")
        role = membership["role"]
        assignment = conn.execute(
            "SELECT role_in_workspace FROM workspace_assignments WHERE workspace_id=? AND user_id=?",
            (workspace_id, user["id"]),
        ).fetchone()
        if role in {"owner", "admin"}:
            return dict(workspace)
        if assignment is None:
            raise HTTPException(status_code=403, detail="Not assigned to this workspace")
        workspace_role = assignment["role_in_workspace"]
        if "manage" in modes:
            raise HTTPException(status_code=403, detail="Workspace management requires admin")
        if "write" in modes and workspace_role == "client" and role != "client":
            raise HTTPException(status_code=403, detail="Read-only workspace access")
        return dict(workspace)
    finally:
        conn.close()


def accessible_workspaces(user: dict) -> list[dict]:
    conn = database.connect()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT w.id, w.firm_id, w.name, f.name AS firm_name, w.index_version
            FROM workspaces w
            JOIN firms f ON f.id=w.firm_id
            JOIN firm_memberships fm ON fm.firm_id=w.firm_id AND fm.user_id=? AND fm.is_active=1
            LEFT JOIN workspace_assignments wa ON wa.workspace_id=w.id AND wa.user_id=?
            WHERE fm.role IN ('owner','admin')
               OR (fm.role='accountant' AND wa.role_in_workspace='accountant')
               OR (fm.role='client' AND wa.role_in_workspace='client')
            ORDER BY w.id
            """,
            (user["id"], user["id"]),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
