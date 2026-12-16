"""Authentication and firm onboarding routes."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from .. import auth, database, models

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=models.TokenResponse)
def register(payload: models.RegisterRequest):
    conn = database.connect()
    try:
        if conn.execute("SELECT 1 FROM users WHERE email=?", (payload.email,)).fetchone():
            raise HTTPException(status_code=409, detail="Email already registered")
        conn.execute("BEGIN IMMEDIATE")
        firm_name = payload.firm_name or f"{payload.full_name}'s practice"
        existing = conn.execute("SELECT id FROM firms WHERE name=?", (firm_name,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Firm name already exists; choose another")
        firm_id = conn.execute("INSERT INTO firms(name) VALUES (?)", (firm_name,)).lastrowid
        user_id = conn.execute(
            "INSERT INTO users(email, full_name, password_hash) VALUES (?,?,?)",
            (payload.email, payload.full_name, auth.hash_password(payload.password)),
        ).lastrowid
        conn.execute(
            "INSERT INTO firm_memberships(firm_id,user_id,role) VALUES (?,?, 'owner')",
            (firm_id, user_id),
        )
        conn.commit()
        return models.TokenResponse(access_token=auth.create_access_token(user_id))
    except HTTPException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@router.post("/login", response_model=models.TokenResponse)
def login(payload: models.LoginRequest):
    conn = database.connect()
    try:
        row = conn.execute(
            "SELECT id, password_hash FROM users WHERE email=?", (payload.email,)
        ).fetchone()
        if row is None or not auth.verify_password(payload.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password")
        return models.TokenResponse(access_token=auth.create_access_token(row["id"]))
    finally:
        conn.close()


@router.post("/logout")
def logout(user: dict = Depends(auth.current_user)):
    # JWTs are stateless; the Streamlit client discards the token from its session.
    return {"status": "logged_out"}


@router.get("/me")
def me(user: dict = Depends(auth.current_user)):
    conn = database.connect()
    try:
        memberships = conn.execute(
            """
            SELECT f.id AS firm_id, f.name AS firm_name, fm.role
            FROM firm_memberships fm JOIN firms f ON f.id=fm.firm_id
            WHERE fm.user_id=? AND fm.is_active=1 ORDER BY f.id
            """,
            (user["id"],),
        ).fetchall()
    finally:
        conn.close()
    return {**user, "firms": [dict(r) for r in memberships]}
