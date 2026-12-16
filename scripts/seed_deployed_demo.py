"""Seed demo firms, workspaces, users and fixture documents on a running backend.

Works against any deployed instance over HTTP (unlike seed_demo.py, which writes
the local SQLite file directly). Idempotent: existing users are logged in instead
of being re-created, and duplicate document bytes are deduplicated by the backend.

Usage:
    python scripts/seed_deployed_demo.py --backend-url https://... --password ...
    (or set PRACTICE_DEMO_PASSWORD)
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures_extracted" / "UBI_SDE_Dense_Demo_Fixtures"

# (workspace, [fixture paths relative to FIXTURES], role that uploads)
WORKSPACE_DOCS = {
    "Juniper Transit": [
        "01_Juniper_Transit/01_steel_tax_invoice.pdf",
        "01_Juniper_Transit/02_timber_handwritten_scan.pdf",
        "01_Juniper_Transit/03_safety_footwear_invoice.pdf",
    ],
    "Cedar Fulfilment": [
        "03_Cedar_Fulfilment/02_vendor_agreement_24_pages.pdf",
        "03_Cedar_Fulfilment/01_cold_chain_service_notice.pdf",
    ],
}


def session_for(base: str, email: str, password: str, firm: str | None, full_name: str) -> requests.Session:
    s = requests.Session()
    payload = {"email": email, "full_name": full_name, "password": password}
    if firm:
        payload["firm_name"] = firm
    r = s.post(f"{base}/api/auth/register", json=payload, timeout=60)
    if r.status_code != 200:
        r = s.post(f"{base}/api/auth/login", json={"email": email, "password": password}, timeout=60)
        r.raise_for_status()
    s.headers.update({"Authorization": f"Bearer {r.json()['access_token']}"})
    return s


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend-url", default=os.getenv("PRACTICE_BACKEND_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--password", default=os.getenv("PRACTICE_DEMO_PASSWORD", ""))
    args = parser.parse_args()
    if not args.password:
        raise SystemExit("Set PRACTICE_DEMO_PASSWORD or pass --password")
    base = args.backend_url.rstrip("/")

    juniper = session_for(base, "admin@juniper.demo", args.password, "Juniper Practice", "Juniper Practice Admin")
    firm_a = juniper.get(f"{base}/api/firms", timeout=30).json()[0]["id"]
    cedar = session_for(base, "admin@cedar.demo", args.password, "Cedar Practice", "Cedar Practice Admin")
    firm_b = cedar.get(f"{base}/api/firms", timeout=30).json()[0]["id"]

    ws = {}
    for firm_id, name in ((firm_a, "Juniper Transit"), (firm_a, "Meridian Venue Works"), (firm_b, "Cedar Fulfilment")):
        existing = [w for w in juniper.get(f"{base}/api/workspaces", timeout=30).json() if w["name"] == name]
        if existing:
            ws[name] = existing[0]["id"]
            continue
        owner = juniper if firm_id == firm_a else cedar
        r = owner.post(f"{base}/api/workspaces", params={"firm_id": firm_id}, json={"name": name}, timeout=30)
        if r.status_code == 403 and firm_id == firm_b:
            r = cedar.post(f"{base}/api/workspaces", params={"firm_id": firm_id}, json={"name": name}, timeout=30)
        r.raise_for_status()
        ws[name] = r.json()["id"]

    # Firm members with workspace scoping (idempotent: 400 already exists is tolerated).
    members = [
        (firm_a, "accountant@juniper.demo", "accountant", ws["Juniper Transit"], "Juniper Accountant"),
        (firm_a, "client@juniper.demo", "client", ws["Juniper Transit"], "Juniper Client"),
        (firm_a, "accountant@meridian.demo", "accountant", ws["Meridian Venue Works"], "Meridian Accountant"),
    ]
    for firm_id, email, role, workspace_id, name in members:
        session_for(base, email, args.password, None, name)
        r = juniper.post(
            f"{base}/api/firms/{firm_id}/members",
            json={"email": email, "role": role, "workspace_id": workspace_id},
            timeout=30,
        )
        if r.status_code >= 400 and r.status_code != 400:
            r.raise_for_status()

    if not FIXTURES.exists():
        print(f"Fixtures not found at {FIXTURES}; users/workspaces seeded, documents skipped.")
        return

    uploader = {"Juniper Transit": juniper, "Cedar Fulfilment": cedar}
    for name, files in WORKSPACE_DOCS.items():
        s = uploader[name]
        for rel in files:
            path = FIXTURES / rel
            if not path.exists():
                print(f"skip missing {rel}")
                continue
            with open(path, "rb") as handle:
                r = s.post(
                    f"{base}/api/documents/upload",
                    data={"workspace_id": ws[name]},
                    files=[("files", (path.name, handle.read(), "application/octet-stream"))],
                    timeout=120,
                )
            r.raise_for_status()
            doc = r.json()["documents"][0]
            print(f"{name}: {path.name} -> {doc['id'][:8]} status={doc['status']} duplicate={doc.get('duplicate')}")

    print("Seed complete.")


if __name__ == "__main__":
    main()
