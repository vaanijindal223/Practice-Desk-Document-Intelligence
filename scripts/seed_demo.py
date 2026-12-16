"""Idempotently seed two independent demo firms, workspaces, users and roles.

Run: python scripts/seed_demo.py
Credentials are intentionally defined here for local demonstration only and are
excluded from the public repository via .gitignore (see DEMO_CREDENTIALS.example).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend import auth, config, database

DEMO_USERS = [
    ("admin@juniper.demo", "Juniper Practice Admin", "owner"),
    ("accountant@juniper.demo", "Juniper Accountant", "accountant"),
    ("client@juniper.demo", "Juniper Transit Client", "client"),
    ("outsider@firma.demo", "Same-Firm Outsider", "accountant"),
    ("admin@meridian.demo", "Meridian Practice Admin", "owner"),
    ("accountant@meridian.demo", "Meridian Accountant", "accountant"),
    ("client@meridian.demo", "Meridian Client", "client"),
    ("admin@cedar.demo", "Cedar Practice Admin", "owner"),
]
def seed() -> None:
    import os

    demo_password = os.getenv("PRACTICE_DEMO_PASSWORD", "").strip()
    if len(demo_password) < 8:
        raise SystemExit(
            "Set PRACTICE_DEMO_PASSWORD (at least 8 characters) before seeding. "
            "Keep the real value private; see .demo_credentials.example."
        )
    database.init_db()
    conn = database.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        firm_specs = [
            ("Juniper Practice", ["Juniper Transit", "Meridian Venue Works", "Cedar Fulfilment"]),
            ("CedarPracticeB", ["Cedar Fulfilment"]),
        ]
        firm_ids = {}
        for firm_name, workspaces in firm_specs:
            row = conn.execute("SELECT id FROM firms WHERE name=?", (firm_name,)).fetchone()
            firm_ids[firm_name] = row["id"] if row else conn.execute(
                "INSERT INTO firms(name) VALUES (?)", (firm_name,)
            ).lastrowid
            for workspace_name in workspaces:
                conn.execute(
                    """INSERT INTO workspaces(firm_id,name) VALUES (?,?)
                       ON CONFLICT(firm_id,name) DO NOTHING""",
                    (firm_ids[firm_name], workspace_name),
                )
        for email, full_name, role in DEMO_USERS:
            row = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            user_id = row["id"] if row else conn.execute(
                "INSERT INTO users(email,full_name,password_hash) VALUES (?,?,?)",
                (email, full_name, auth.hash_password(demo_password)),
            ).lastrowid
            if email.endswith("juniper.demo"):
                firm = "Juniper Practice"
            elif email.endswith("meridian.demo"):
                firm = "Juniper Practice"
            elif email.endswith("firma.demo"):
                firm = "Juniper Practice"
            else:
                firm = "CedarPracticeB"
            conn.execute(
                """INSERT INTO firm_memberships(firm_id,user_id,role) VALUES (?,?,?)
                   ON CONFLICT(firm_id,user_id) DO UPDATE SET role=excluded.role, is_active=1""",
                (firm_ids[firm], user_id, role),
            )
        assignments = {
            "accountant@juniper.demo": ("Juniper Transit", "accountant"),
            "client@juniper.demo": ("Juniper Transit", "client"),
            "accountant@meridian.demo": ("Meridian Venue Works", "accountant"),
            "client@meridian.demo": ("Meridian Venue Works", "client"),
            "admin@cedar.demo": ("Cedar Fulfilment", "accountant"),
        }
        for email, (workspace_name, role) in assignments.items():
            user_id = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]
            ws_id = conn.execute(
                "SELECT id FROM workspaces WHERE name=? ORDER BY id LIMIT 1", (workspace_name,)
            ).fetchone()["id"]
            conn.execute(
                """INSERT INTO workspace_assignments(workspace_id,user_id,role_in_workspace)
                   VALUES (?,?,?) ON CONFLICT(workspace_id,user_id) DO UPDATE
                   SET role_in_workspace=excluded.role_in_workspace""",
                (ws_id, user_id, role),
            )
        conn.commit()
        print(f"Seed complete. Database: {config.DB_PATH}")
        print("Demo users seeded. Password is the value of PRACTICE_DEMO_PASSWORD (kept private).")
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    seed()
