"""End-to-end repeatable evaluation checks against the real fixtures."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

FIXTURES = (
    Path(__file__).resolve().parent.parent
    / "fixtures_extracted"
    / "UBI_SDE_Dense_Demo_Fixtures"
)


def register(client, email, firm=None):
    payload = {"email": email, "full_name": "Test User", "password": "StrongPass123!", "firm_name": firm}
    if firm is None:
        payload.pop("firm_name")
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def workspace_id(client, headers, name="Test Workspace"):
    response = client.get("/api/workspaces", headers=headers)
    assert response.status_code == 200
    return response.json()[0]["id"]


def upload(client, headers, ws_id, path, simulate=False):
    with open(path, "rb") as handle:
        response = client.post(
            "/api/documents/upload",
            headers=headers,
            data={"workspace_id": ws_id, "simulate_transient_failure": str(simulate).lower()},
            files=[("files", (path.name, handle.read(), "application/octet-stream"))],
        )
    assert response.status_code == 200, response.text
    return response.json()["documents"][0]


def wait_ready(client, headers, document_id, seconds=45):
    deadline = time.time() + seconds
    while time.time() < deadline:
        response = client.get(f"/api/documents/{document_id}", headers=headers)
        if response.json()["status"] in {"ready", "failed"}:
            return response.json()
        time.sleep(0.1)
    pytest.fail("Document did not finish processing in time")


def test_register_login_and_workspace_isolation(client):
    a = register(client, "check1@example.com", "Check Firm A")
    b = register(client, "check2@example.com", "Check Firm B")
    firm_a = client.get("/api/firms", headers=a).json()[0]["id"]
    firm_b = client.get("/api/firms", headers=b).json()[0]["id"]
    assert firm_a != firm_b
    ws_a = client.post("/api/workspaces", headers=a, params={"firm_id": firm_a}, json={"name": "Juniper Transit"}).json()["id"]
    ws_b = client.post("/api/workspaces", headers=b, params={"firm_id": firm_b}, json={"name": "Meridian Venue Works"}).json()["id"]
    assert client.get(f"/api/workspaces/{ws_a}/documents", headers=b).status_code == 403
    assert client.get(f"/api/workspaces/{ws_b}/documents", headers=a).status_code == 403
    assert client.post("/api/workspaces", headers=b, params={"firm_id": firm_a}, json={"name": "Intruder"}).status_code == 403


def test_selectable_text_invoice_extraction(client):
    headers = register(client, "check3@example.com", "Check Firm C")
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": client.get("/api/firms", headers=headers).json()[0]["id"]}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "01_Juniper_Transit" / "03_safety_footwear_invoice.pdf")
    result = wait_ready(client, headers, doc["id"])
    assert result["status"] == "ready", result
    extraction = client.get(f"/api/documents/{doc['id']}/extraction", headers=headers).json()
    fields = {f["field_name"]: f["field_value"] for f in extraction["invoice_fields"]}
    assert fields["vendor"] == "Dockstep Industrial Footwear"
    assert len(extraction["line_items"]) > 10
    assert all(item["page_number"] >= 1 and item["anchor"] for item in extraction["line_items"])


def test_scanned_invoice_and_handwritten_flag(client):
    headers = register(client, "check4@example.com", "Check Firm D")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "01_Juniper_Transit" / "02_timber_handwritten_scan.pdf")
    result = wait_ready(client, headers, doc["id"], seconds=60)
    assert result["status"] == "ready", result
    extraction = client.get(f"/api/documents/{doc['id']}/extraction", headers=headers).json()
    text = "\n".join(p["text"] for p in extraction["pages"])
    assert "timber" in text.lower()
    assert extraction["flags"] or extraction["warnings"]


def test_dense_register_and_long_agreement_retrieval(client):
    headers = register(client, "check5@example.com", "Check Firm E")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Cedar Fulfilment"}).json()["id"]
    register_doc = upload(client, headers, ws, FIXTURES / "02_Meridian_Venue_Works" / "04_GST_sectionwise_invoice_register.pdf")
    agreement = upload(client, headers, ws, FIXTURES / "03_Cedar_Fulfilment" / "02_vendor_agreement_24_pages.pdf")
    notice = upload(client, headers, ws, FIXTURES / "03_Cedar_Fulfilment" / "01_cold_chain_service_notice.pdf")
    for document in (register_doc, agreement, notice):
        assert wait_ready(client, headers, document["id"])["status"] == "ready"
    question = "What is the claim deadline for a delayed temperature-controlled shipment?"
    answer = client.post(f"/api/workspaces/{ws}/chat", headers=headers, json={"question": question}).json()
    assert "14" in answer["answer"], answer
    assert any(item["page_number"] == 13 for item in answer["evidence"]), answer["evidence"]
    assert answer["conflicting"] is True
    no_answer = client.post(
        f"/api/workspaces/{ws}/chat",
        headers=headers,
        json={"question": "Who supplied our steel stock?"},
    ).json()
    assert no_answer["answer"] == "Not found in the indexed documents."


def test_duplicate_and_same_filename_different_content(client):
    headers = register(client, "check6@example.com", "Check Firm F")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    first = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    assert wait_ready(client, headers, first["id"])["status"] == "ready"
    duplicate = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    assert duplicate["duplicate"] is True and duplicate["id"] == first["id"]
    other = FIXTURES / "01_Juniper_Transit" / "03_safety_footwear_invoice.pdf"
    with open(other, "rb") as handle:
        response = client.post(
            "/api/documents/upload",
            headers=headers,
            data={"workspace_id": ws},
            files=[("files", ("01_text_invoice.pdf", handle.read(), "application/pdf"))],
        )
    assert response.status_code == 200
    second = response.json()["documents"][0]
    assert second["id"] != first["id"]


def test_damaged_pdf_failure_isolation_and_retry(client):
    headers = register(client, "check7@example.com", "Check Firm G")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    good = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    assert wait_ready(client, headers, good["id"])["status"] == "ready"
    bad = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "corrupted_invoice_expected_failure.pdf")
    failed = wait_ready(client, headers, bad["id"], seconds=60)
    assert failed["status"] == "failed"
    assert wait_ready(client, headers, good["id"])["status"] == "ready"


def test_cache_hit_and_invalidation(client):
    headers = register(client, "check8@example.com", "Check Firm H")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    assert wait_ready(client, headers, doc["id"])["status"] == "ready"
    question = "Who supplied the dock labels?"
    first = client.post(f"/api/workspaces/{ws}/chat", headers=headers, json={"question": question}).json()
    second = client.post(f"/api/workspaces/{ws}/chat", headers=headers, json={"question": question}).json()
    assert first["cache_status"] == "fresh" and second["cache_status"] == "cache_hit"
    other = upload(client, headers, ws, FIXTURES / "01_Juniper_Transit" / "03_safety_footwear_invoice.pdf")
    assert wait_ready(client, headers, other["id"])["status"] == "ready"
    third = client.post(f"/api/workspaces/{ws}/chat", headers=headers, json={"question": question}).json()
    assert third["cache_status"] == "fresh"


def test_client_and_unassigned_access_denied(client):
    headers = register(client, "check9@example.com", "Check Firm I")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    client_id = client.post("/api/auth/register", json={
        "email": "client9@example.com", "full_name": "Client Nine", "password": "StrongPass123!"
    }).json()
    client_headers = {"Authorization": f"Bearer {client_id['access_token']}"}
    assert client.post(f"/api/firms/{firm}/members", headers=headers, json={
        "email": "client9@example.com", "role": "client", "workspace_id": ws
    }).status_code == 200
    assert client.get(f"/api/documents/{doc['id']}/file", headers=client_headers).status_code == 200
    assert client.post(f"/api/documents/{doc['id']}/retry", headers=client_headers).status_code == 403
    assert client.get(f"/api/workspaces/{ws}/chat/history", headers=client_headers).status_code == 200


def test_same_firm_unassigned_user_denied(client):
    owner = register(client, "samefirm owner@example.com".replace(" ", ""), "Same Firm")
    firm = client.get("/api/firms", headers=owner).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=owner, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    other = client.post("/api/auth/register", json={
        "email": "unassigned@example.com", "full_name": "Unassigned User", "password": "StrongPass123!"
    }).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    assert client.post(f"/api/firms/{firm}/members", headers=owner, json={
        "email": "unassigned@example.com", "role": "accountant"
    }).status_code == 200
    assert client.get(f"/api/workspaces/{ws}/documents", headers=other_headers).status_code == 403
    assert ws not in [w["id"] for w in client.get("/api/workspaces", headers=other_headers).json()]


def test_citation_export_and_preview_authorization(client):
    owner = register(client, "authz@example.com", "Authz Firm")
    firm = client.get("/api/firms", headers=owner).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=owner, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, owner, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    assert wait_ready(client, owner, doc["id"])["status"] == "ready"
    attacker = register(client, "attacker@example.com", "Attacker Firm")
    for path in (
        f"/api/documents/{doc['id']}/file",
        f"/api/documents/{doc['id']}/preview?page=1",
        f"/api/documents/{doc['id']}/export.json",
        f"/api/documents/{doc['id']}/citation?page=1",
    ):
        assert client.get(path, headers=attacker).status_code == 403


def test_transient_failure_and_safe_retry(client):
    headers = register(client, "transient@example.com", "Transient Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf", simulate=True)
    done = wait_ready(client, headers, doc["id"], seconds=60)
    assert done["status"] == "ready", done
    extraction = client.get(f"/api/documents/{doc['id']}/extraction", headers=headers).json()
    assert len(extraction["pages"]) == 1


def test_unfamiliar_invoice_layout(client):
    import pymupdf

    headers = register(client, "unfamiliar@example.com", "Unfamiliar Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    path = Path("tests/_synthetic_unfamiliar_invoice.pdf")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((50, 60), "INVOICE", fontsize=18)
    page.insert_text((50, 100), "Vendor: Blue Peak Stationery")
    page.insert_text((50, 120), "Invoice No: BP-777")
    page.insert_text((50, 140), "Date: 05 Jan 2026")
    page.insert_text((50, 160), "Currency: INR")
    page.insert_text((50, 200), "Description | Qty | Rate | Amount")
    page.insert_text((50, 220), "Notebooks | 12 | 50.00 | 600.00")
    page.insert_text((50, 260), "Total: INR 600.00")
    pdf.save(path)
    pdf.close()
    doc = upload(client, headers, ws, path)
    assert wait_ready(client, headers, doc["id"])["status"] == "ready"
    extraction = client.get(f"/api/documents/{doc['id']}/extraction", headers=headers).json()
    fields = {f["field_name"]: f["field_value"] for f in extraction["invoice_fields"]}
    assert fields["vendor"] == "Blue Peak Stationery"
    assert fields["invoice_number"] == "BP-777"


def test_restart_recovery_of_interrupted_job(client):
    from backend import database
    from backend.worker import recover_interrupted_jobs, worker

    headers = register(client, "restart@example.com", "Restart Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "04_OCR_And_Recovery" / "01_text_invoice.pdf")
    assert wait_ready(client, headers, doc["id"])["status"] == "ready"

    # Simulate a crash mid-processing: job left in processing with no lease.
    worker.stop()
    conn = database.connect()
    try:
        conn.execute(
            "UPDATE jobs SET state='processing', stage='extraction', lease_until=NULL WHERE document_id=?",
            (doc["id"],),
        )
        conn.execute(
            "UPDATE documents SET status='processing', stage='extraction', error=NULL WHERE id=?",
            (doc["id"],),
        )
        conn.commit()
    finally:
        conn.close()

    recovered = recover_interrupted_jobs()
    assert recovered >= 1
    queued = client.get(f"/api/documents/{doc['id']}", headers=headers).json()
    assert queued["status"] == "queued"

    # An actively leased processing job must NOT be recovered.
    conn = database.connect()
    try:
        conn.execute(
            "UPDATE jobs SET state='processing', stage='extraction', lease_until='2099-01-01T00:00:00+00:00' WHERE document_id=?",
            (doc["id"],),
        )
        conn.execute("UPDATE documents SET status='processing', stage='extraction' WHERE id=?", (doc["id"],))
        conn.commit()
    finally:
        conn.close()
    assert recover_interrupted_jobs() == 0
    still_processing = client.get(f"/api/documents/{doc['id']}", headers=headers).json()
    assert still_processing["status"] == "processing"

    # Return it to an interrupted state and confirm the restarted worker completes it once.
    conn = database.connect()
    try:
        conn.execute(
            "UPDATE jobs SET state='processing', stage='extraction', lease_until=NULL WHERE document_id=?",
            (doc["id"],),
        )
        conn.execute("UPDATE documents SET status='processing', stage='extraction' WHERE id=?", (doc["id"],))
        conn.commit()
    finally:
        conn.close()
    assert recover_interrupted_jobs() >= 1
    worker.start()
    finished = wait_ready(client, headers, doc["id"], seconds=60)
    assert finished["status"] == "ready", finished

    conn = database.connect()
    try:
        row = conn.execute(
            "SELECT state, attempts FROM jobs WHERE document_id=?", (doc["id"],)
        ).fetchone()
        pages = conn.execute(
            "SELECT COUNT(*) AS n FROM document_pages WHERE document_id=?", (doc["id"],)
        ).fetchone()["n"]
        chunks = conn.execute(
            "SELECT COUNT(*) AS n FROM chunks WHERE document_id=?", (doc["id"],)
        ).fetchone()["n"]
    finally:
        conn.close()
    assert row["state"] == "ready"
    assert pages > 0
    assert chunks > 0


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_first_workspace_creation_for_new_firm(client):
    """Regression: a firm owner with zero workspaces can create the first one."""
    headers = register(client, "firstws@example.com", "First Workspace Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    assert client.get("/api/workspaces", headers=headers).json() == []
    created = client.post(
        "/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "First Client"}
    )
    assert created.status_code == 200, created.text
    workspace_id = created.json()["id"]
    listed = client.get("/api/workspaces", headers=headers).json()
    assert [w["id"] for w in listed] == [workspace_id]


def test_workspace_members_listing(client):
    """Regression: assigned members are listed even when workspace_id != firm_id."""
    owner = register(client, "members-owner@example.com", "Members Firm")
    firm = client.get("/api/firms", headers=owner).json()[0]["id"]
    ws = client.post(
        "/api/workspaces", headers=owner, params={"firm_id": firm}, json={"name": "Members WS"}
    ).json()["id"]
    client.post(
        "/api/auth/register",
        json={"email": "members-acc@example.com", "full_name": "Member Accountant", "password": "StrongPass123!"},
    )
    added = client.post(
        f"/api/firms/{firm}/members",
        headers=owner,
        json={"email": "members-acc@example.com", "role": "accountant", "workspace_id": ws},
    )
    assert added.status_code == 200, added.text
    users = client.get(f"/api/workspaces/{ws}/users", headers=owner).json()
    assert [u["email"] for u in users] == ["members-acc@example.com"]
    assert users[0]["role_in_workspace"] == "accountant"


def test_natural_language_supplier_question(client):
    """Regression: 'Who supplied our steel?' must answer from the steel invoice fields."""
    headers = register(client, "supplierq@example.com", "Supplier Question Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post(
        "/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Meridian Venue Works"}
    ).json()["id"]
    doc = upload(client, headers, ws, FIXTURES / "02_Meridian_Venue_Works" / "01_steel_distributor_invoice.pdf")
    result = wait_ready(client, headers, doc["id"])
    assert result["status"] == "ready", result
    credit = upload(client, headers, ws, FIXTURES / "02_Meridian_Venue_Works" / "02_credit_note_with_original_reference.pdf")
    assert wait_ready(client, headers, credit["id"])["status"] == "ready"
    assert result["stage"] == "completed", result
    for extra_name in ("02_credit_note_with_original_reference.pdf", "03_manufacturer_registration_scan.pdf", "04_GST_sectionwise_invoice_register.pdf"):
        extra = upload(client, headers, ws, FIXTURES / "02_Meridian_Venue_Works" / extra_name)
        assert wait_ready(client, headers, extra["id"])["status"] == "ready"
    answer = client.post(
        f"/api/workspaces/{ws}/chat", headers=headers, json={"question": "Who supplied our steel?"}
    ).json()
    assert "Rivetlane Metals Distribution" in answer["answer"], answer
    assert any(
        e["document_name"] == "01_steel_distributor_invoice.pdf" and e["page_number"] == 1
        for e in answer["evidence"]
    ), answer
    manufacturer = client.post(
        f"/api/workspaces/{ws}/chat", headers=headers, json={"question": "Who manufactured the steel?"}
    ).json()
    assert "Arcbeam Rolling Works" in manufacturer["answer"], manufacturer
    comparison = client.post(
        f"/api/workspaces/{ws}/chat",
        headers=headers,
        json={"question": "Are the supplier and manufacturer the same company?"},
    ).json()
    assert comparison["answer"].startswith("No"), comparison
    assert "Rivetlane Metals Distribution" in comparison["answer"], comparison
    assert "Arcbeam Rolling Works" in comparison["answer"], comparison
    for gstin_question in ("What is the manufacturer's GSTIN?", "What is the GSTIN of the manufacturer?"):
        gstin = client.post(
            f"/api/workspaces/{ws}/chat", headers=headers, json={"question": gstin_question}
        ).json()
        assert "OSDEMOX0105A1ZX" in gstin["answer"], (gstin_question, gstin)
        assert "03_manufacturer_registration_scan.pdf" in gstin["answer"], (gstin_question, gstin)
    supplier_gstin = client.post(
        f"/api/workspaces/{ws}/chat", headers=headers, json={"question": "What is the supplier's GSTIN?"}
    ).json()
    assert "05DEMOX0071R1ZX" in supplier_gstin["answer"], supplier_gstin
    assert "OSDEMOX0105A1ZX" not in supplier_gstin["answer"], supplier_gstin
    unrelated = client.post(
        f"/api/workspaces/{ws}/chat",
        headers=headers,
        json={"question": "What is the warranty period for the office chairs?"},
    ).json()
    assert unrelated["answer"] == "Not found in the indexed documents.", unrelated


def test_meridian_answers_stable_across_insertion_order(client):
    """Regression: role/GSTIN answers must not depend on document insertion order."""
    headers = register(client, "supplierorder@example.com", "Supplier Order Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post(
        "/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Meridian Venue Works"}
    ).json()["id"]
    for name in (
        "04_GST_sectionwise_invoice_register.pdf",
        "03_manufacturer_registration_scan.pdf",
        "02_credit_note_with_original_reference.pdf",
        "01_steel_distributor_invoice.pdf",
    ):
        doc = upload(client, headers, ws, FIXTURES / "02_Meridian_Venue_Works" / name)
        assert wait_ready(client, headers, doc["id"])["status"] == "ready"
    expected = {
        "Who supplied our steel?": ["Rivetlane Metals Distribution"],
        "Who manufactured the steel?": ["Arcbeam Rolling Works"],
        "Are the supplier and manufacturer the same company?": [
            "No",
            "Rivetlane Metals Distribution",
            "Arcbeam Rolling Works",
        ],
        "What is the manufacturer's GSTIN?": [
            "OSDEMOX0105A1ZX",
            "03_manufacturer_registration_scan.pdf",
        ],
        "What is the GSTIN of the manufacturer?": [
            "OSDEMOX0105A1ZX",
            "03_manufacturer_registration_scan.pdf",
        ],
    }
    for question, needles in expected.items():
        answer = client.post(
            f"/api/workspaces/{ws}/chat", headers=headers, json={"question": question}
        ).json()
        for needle in needles:
            assert needle in answer["answer"], (question, answer)
    unrelated = client.post(
        f"/api/workspaces/{ws}/chat",
        headers=headers,
        json={"question": "What is the warranty period for the office chairs?"},
    ).json()
    assert unrelated["answer"] == "Not found in the indexed documents.", unrelated



def test_unreadable_identifier_label_reports_uncertainty(client):
    """Recognised identifier labels with missing values must be flagged, not invented."""
    import pymupdf

    headers = register(client, "uncertain@example.com", "Uncertain Firm")
    firm = client.get("/api/firms", headers=headers).json()[0]["id"]
    ws = client.post("/api/workspaces", headers=headers, params={"firm_id": firm}, json={"name": "Juniper Transit"}).json()["id"]
    path = Path("tests/_synthetic_unreadable_identifier.pdf")
    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((50, 60), "REGISTRATION PROFILE")
    page.insert_text((50, 100), "Legal name: Example Steel Works")
    page.insert_text((50, 130), "GSTIN sample:")
    # The following labelled field has its own value; it must not be mistaken for the GSTIN.
    page.insert_text((50, 160), "Training registry number: EX-12345")
    pdf.save(path)
    pdf.close()
    doc = upload(client, headers, ws, path)
    assert wait_ready(client, headers, doc["id"])["status"] == "ready"
    extraction = client.get(f"/api/documents/{doc['id']}/extraction", headers=headers).json()
    fields = {f["field_name"]: f["field_value"] for f in extraction["invoice_fields"]}
    assert "gstin" not in fields
    uncertain = [
        w for w in extraction["flags"]
        if w["type"] == "extraction_uncertain" and "GSTIN" in w["message"]
    ]
    assert uncertain and uncertain[0]["page_number"] == 1
    answer = client.post(
        f"/api/workspaces/{ws}/chat",
        headers=headers,
        json={"question": "What is the GSTIN of Example Steel Works?"},
    ).json()
    assert "could not be reliably extracted" in answer["answer"]
    assert "_synthetic_unreadable_identifier.pdf p.1" in answer["answer"]
    assert "EX-12345" not in answer["answer"]
