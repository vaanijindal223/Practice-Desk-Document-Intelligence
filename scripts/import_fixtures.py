"""Upload extracted demo fixtures into their matching seeded workspaces.

The supplied ZIP is intentionally not committed. First extract it, then run:
  python scripts/import_fixtures.py --backend-url http://127.0.0.1:8000
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import requests

MAPPING = {
    "01_Juniper_Transit": "Juniper Transit",
    "02_Meridian_Venue_Works": "Meridian Venue Works",
    "03_Cedar_Fulfilment": "Cedar Fulfilment",
    "04_OCR_And_Recovery": "Juniper Transit",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--backend-url", default="http://127.0.0.1:8000")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument(
        "--fixtures-dir",
        default=str(Path(__file__).resolve().parent.parent / "fixtures_extracted" / "UBI_SDE_Dense_Demo_Fixtures"),
    )
    args = parser.parse_args()
    base = args.backend_url.rstrip("/")
    session = requests.Session()
    login = session.post(
        f"{base}/api/auth/login", json={"email": args.email, "password": args.password}, timeout=30
    )
    login.raise_for_status()
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    workspaces = session.get(f"{base}/api/workspaces", headers=headers, timeout=30).json()
    by_name = {w["name"]: w["id"] for w in workspaces}
    root = Path(args.fixtures_dir)
    for folder_name, workspace_name in MAPPING.items():
        folder = root / folder_name
        if not folder.exists():
            print(f"Skipping missing folder: {folder}")
            continue
        workspace_id = by_name.get(workspace_name)
        if workspace_id is None:
            print(f"Skipping {folder_name}: workspace {workspace_name} is not accessible")
            continue
        for path in sorted(folder.iterdir()):
            if path.suffix.lower() not in {".pdf", ".png", ".jpg", ".jpeg"}:
                continue
            with open(path, "rb") as handle:
                response = session.post(
                    f"{base}/api/documents/upload",
                    headers=headers,
                    data={"workspace_id": workspace_id},
                    files=[("files", (path.name, handle.read(), "application/octet-stream"))],
                    timeout=120,
                )
            response.raise_for_status()
            document = response.json()["documents"][0]
            print(f"{workspace_name}: {path.name} -> {document['status']} ({document['id']})")
    print("Uploads accepted. Background processing continues on the backend.")


if __name__ == "__main__":
    main()
