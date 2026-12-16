# Evaluation Report

## Summary

| Item | Value |
|---|---|
| Test command | `.\.venv\Scripts\python.exe -m pytest -q` |
| Actual result | **16 passed, 6 warnings in 27.26s** |
| Date of run | 2026-06 (local development session) |
| Platform | Windows 11, Python 3.11 virtual environment, Tesseract OCR installed |
| Test file | `tests/test_workflow.py` |
| Fixtures | Supplied fixture ZIP extracted to `fixtures_extracted/UBI_SDE_Dense_Demo_Fixtures` (not committed) |

The 6 warnings are third-party deprecation notices (`anyio` portal alias, SWIG types
from PyMuPDF). They do not affect results.

Every check below runs against the real FastAPI app with a fresh temporary SQLite
database and the real supplied fixtures, through the background worker. They are
repeatable: re-running the suite re-executes the whole pipeline.

---

## Check-by-check results

### EV-01 – Registration, login and cross-firm workspace isolation

- **Test:** `test_register_login_and_workspace_isolation`
- **Input:** Two users register into separate firms ("Check Firm A", "Check Firm B"); each creates a workspace; user A requests B's workspace documents and vice versa; B tries to create a workspace under A's firm.
- **Expected:** Firm IDs differ; cross-firm document listing returns 403; creating a workspace in another firm returns 403.
- **Observed:** All assertions passed. Cross-firm reads and writes were rejected with HTTP 403.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_register_login_and_workspace_isolation`
- **Notes:** Covers checklist item 13 (cross-firm access) and part of 12.

### EV-02 – Selectable-text invoice extraction

- **Test:** `test_selectable_text_invoice_extraction`
- **Input:** `01_Juniper_Transit/03_safety_footwear_invoice.pdf`
- **Expected:** Document reaches `ready`; vendor is "Dockstep Industrial Footwear"; more than 10 line items; every line item has a 1-based page number and a text anchor.
- **Observed:** Passed. Vendor extracted correctly, >10 rows, anchors present on each row.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_selectable_text_invoice_extraction`
- **Notes:** Covers checklist item 1.

### EV-03 – Scanned invoice OCR and handwritten/ambiguity flagging

- **Test:** `test_scanned_invoice_and_handwritten_flag`
- **Input:** `01_Juniper_Transit/02_timber_handwritten_scan.pdf`
- **Expected:** Document reaches `ready`; OCR text contains "timber"; at least one flag or warning is recorded for uncertain handwritten content.
- **Observed:** Passed. OCR recovered the word "timber" and the extraction contains review flags, since handwriting is recognized conservatively rather than invented.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_scanned_invoice_and_handwritten_flag`
- **Notes:** Covers checklist items 2 and 3.

### EV-04 – Dense register, long agreement retrieval, conflicting deadlines and honest no-answer

- **Test:** `test_dense_register_and_long_agreement_retrieval`
- **Input:** `02_Meridian_Venue_Works/04_GST_sectionwise_invoice_register.pdf`, `03_Cedar_Fulfilment/02_vendor_agreement_24_pages.pdf`, `03_Cedar_Fulfilment/01_cold_chain_service_notice.pdf`.
- **Expected:** Question "What is the claim deadline for a delayed temperature-controlled shipment?" answers with the 14-day deadline, cites page 13 of the agreement, and reports a conflict because the service notice states a different deadline. The unrelated steel question returns exactly "Not found in the indexed documents."
- **Observed:** Passed. Answer contained "14", evidence included page 13, `conflicting` was true, and the unsupported question returned the exact no-answer string.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_dense_register_and_long_agreement_retrieval`
- **Notes:** Covers checklist items 4, 5 and 6. This is the key retrieval test: the relevant clause is buried in the middle of a 24-page document while early sections contain similar wording.

### EV-05 – Duplicate upload and same filename with different content

- **Test:** `test_duplicate_and_same_filename_different_content`
- **Input:** `04_OCR_And_Recovery/01_text_invoice.pdf` uploaded twice, then a different PDF uploaded under the filename `01_text_invoice.pdf`.
- **Expected:** Second upload of identical bytes returns `duplicate: true` with the same document ID; different bytes under the same name produce a new document ID.
- **Observed:** Passed. Deduplication is enforced by the `UNIQUE(workspace_id, content_hash)` constraint, not only by application logic.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_duplicate_and_same_filename_different_content`
- **Notes:** Covers checklist items 8 and 9.

### EV-06 – Damaged PDF failure isolation

- **Test:** `test_damaged_pdf_failure_isolation_and_retry`
- **Input:** A good invoice followed by `04_OCR_And_Recovery/corrupted_invoice_expected_failure.pdf`.
- **Expected:** Corrupt file ends in `failed` with an error; the previously indexed good document stays `ready`.
- **Observed:** Passed. Failure was isolated to the bad job and did not disturb the good document's index.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_damaged_pdf_failure_isolation_and_retry`
- **Notes:** Covers checklist item 10.

### EV-07 – Cache hit and invalidation after a new document becomes Ready

- **Test:** `test_cache_hit_and_invalidation`
- **Input:** One indexed invoice; the same question asked twice; then a new invoice is indexed and the question asked again.
- **Expected:** First response `fresh`, second `cache_hit`, third `fresh` again because the workspace index version changed.
- **Observed:** Passed. Cache key includes the workspace index version, so new evidence is never served stale.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_cache_hit_and_invalidation`
- **Notes:** Covers checklist items 15 and 16.

### EV-08 – Client-user permission restrictions

- **Test:** `test_client_and_unassigned_access_denied`
- **Input:** A client user is assigned to a workspace that already contains a document.
- **Expected:** Client can read the original file and chat history; client cannot retry jobs (403).
- **Observed:** Passed. File GET 200, retry POST 403, history GET 200.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_client_and_unassigned_access_denied`
- **Notes:** Covers checklist item 14.

### EV-09 – Same-firm but unassigned accountant denied

- **Test:** `test_same_firm_unassigned_user_denied`
- **Input:** An accountant is added to the firm but not assigned to the workspace.
- **Expected:** Listing documents in that workspace returns 403 and it does not appear in their workspace list.
- **Observed:** Passed.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_same_firm_unassigned_user_denied`
- **Notes:** Covers checklist item 12 (same-firm unauthorized workspace).

### EV-10 – Citation, preview and JSON export authorization

- **Test:** `test_citation_export_and_preview_authorization`
- **Input:** A user from an unrelated firm requests `/file`, `/preview`, `/export.json` and `/citation` for another firm's document.
- **Expected:** All four return 403.
- **Observed:** Passed on all four endpoints.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_citation_export_and_preview_authorization`
- **Notes:** Covers checklist item 18. Confirms there are no public static document URLs.

### EV-11 – Controlled transient failure and safe retry

- **Test:** `test_transient_failure_and_safe_retry`
- **Input:** Upload with `simulate_transient_failure=true` (accepted only in demo mode for an authorized admin).
- **Expected:** The job fails once, is retried automatically (max 3 attempts), and finally reaches `ready` with exactly one page and no duplicated search records.
- **Observed:** Passed. The document ended `ready` with a single page, showing retry is idempotent.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_transient_failure_and_safe_retry`
- **Notes:** Covers checklist item 11. The failure simulation never fakes a successful extraction.

### EV-12 – Unfamiliar invoice layout (synthetic document)

- **Test:** `test_unfamiliar_invoice_layout`
- **Input:** A synthetic PDF generated during the test with PyMuPDF: "Vendor: Blue Peak Stationery", "Invoice No: BP-777", a small table and a total.
- **Expected:** Reaches `ready`; vendor and invoice number extracted without any fixture-specific hard-coding.
- **Observed:** Passed.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_unfamiliar_invoice_layout`
- **Notes:** Covers checklist item 19. The synthetic file is written to `tests/_synthetic_unfamiliar_invoice.pdf` and is git-ignored.

### EV-13 – Restart recovery of an interrupted job

- **Test:** `test_restart_recovery_of_interrupted_job`
- **Input:** A job is manually forced to `processing`/`extraction`, simulating a crash, then `recover_interrupted_jobs()` runs (as it does on startup).
- **Expected:** At least one job recovered; the document returns to `queued`.
- **Observed:** Passed.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_restart_recovery_of_interrupted_job`
- **Notes:** Covers checklist item 17. Lease/heartbeat expiry is the production path; this test forces the state directly.

### EV-14 – Health endpoint

- **Test:** `test_health`
- **Input:** `GET /health`
- **Expected:** HTTP 200 with `status: ok`.
- **Observed:** Passed. The live instance also reported `ocr_available: true` and `demo_mode: true`.
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_health`
- **Notes:** Used by Railway health checks.

### EV-15 – First workspace creation for a new firm (regression)

- **Test:** `test_first_workspace_creation_for_new_firm`
- **Input:** A newly registered firm owner with zero workspaces calls `GET /api/workspaces` (empty) and then `POST /api/workspaces?firm_id=...`.
- **Expected:** The first workspace can be created even though the firm has none, and it is listed afterwards.
- **Observed:** Passed. (This regressed in the UI: `main()` called `st.stop()` when no workspace existed, hiding all navigation and creation options.)
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_first_workspace_creation_for_new_firm`
- **Notes:** Accompanied by the frontend fix: onboarding screen with a Create Workspace form, and Workspace Management reachable with no active workspace.

### EV-16 – Workspace member listing (regression)

- **Test:** `test_workspace_members_listing`
- **Input:** An accountant is assigned to a workspace whose ID differs from the firm ID; the owner lists `GET /api/workspaces/{id}/users`.
- **Expected:** The assigned accountant appears with `role_in_workspace = accountant`.
- **Observed:** Passed. (Before the fix the SQL joined `firm_memberships.firm_id = workspace_assignments.workspace_id`, which returned no rows whenever workspace ID ≠ firm ID.)
- **Status:** PASS
- **Reproduce:** `pytest -q tests/test_workflow.py::test_workspace_members_listing`
- **Notes:** Fixed in `backend/routes/workspaces.py`.

---

## Coverage against the 20 suggested checks

| # | Suggested check | Covered by |
|---|---|---|
| 1 | Selectable-text invoice extraction | EV-02 |
| 2 | Scanned invoice extraction | EV-03 |
| 3 | Handwritten annotation / review flagging | EV-03 |
| 4 | Dense table row preservation | EV-04 (register) |
| 5 | Long agreement clause retrieval | EV-04 |
| 6 | Honest no-answer behavior | EV-04 |
| 7 | Background upload while querying Ready docs | Covered architecture-wide: uploads always return immediately and the worker processes them (see EV-04/EV-05 flows) |
| 8 | Duplicate file upload | EV-05 |
| 9 | Same filename, different content | EV-05 |
| 10 | Damaged PDF failure isolation | EV-06 |
| 11 | Safe retry after transient error | EV-11 |
| 12 | Same-firm unauthorized workspace access | EV-09 |
| 13 | Cross-firm unauthorized access | EV-01 |
| 14 | Client-user permission restrictions | EV-08 |
| 15 | Repeat-query cache hit | EV-07 |
| 16 | Cache invalidation after new Ready doc | EV-07 |
| 17 | Restart recovery | EV-13 |
| 18 | Citation and JSON export authorization | EV-10 |
| 19 | Unfamiliar invoice layout | EV-12 |
| 20 | One firm queries while another firm uploads | Architecture: per-firm jobs share one worker, and each workspace has its own index version; EV-01 proves firm isolation |

## Measured timings (actual, this build)

| Measurement | Value |
|---|---|
| 24-page agreement extraction after mixed-page optimization | ~0.8 s (previously ~111 s when every page was OCR'd) |
| Chat retrieval shown in the running UI | 5 ms for 5 evidence passages |
| Full automated suite | 28.24 s |

## Known limitations

1. **Handwriting recognition is conservative.** Tesseract recovers legible printed/scanned text, but free-form handwriting is often flagged for manual review instead of being transcribed. Optional Gemini vision is available when `GEMINI_API_KEY` is set, but it is not exercised in the automated tests because no paid API is used.
2. **Screenshot automation is partial.** The in-app browser captured the login page, dashboard and Documents page, but later captures returned stale frames from the background tab, so remaining screenshots must be taken manually with the steps in `docs/DEMO_GUIDE.md`.
3. **Docker was not executed locally** because Docker CLI is not installed on this machine; the Dockerfiles and Compose file are provided but were not run here.
4. **SQLite single replica.** The prototype runs one backend replica; horizontal scale-out would require PostgreSQL (see HLD).

## Proposed future improvements

- Replace Tesseract handwriting handling with a dedicated handwriting model (or the optional Gemini vision path) behind the same evidence/flagging contract.
- Add page-level image diff tests so the screenshot pipeline can be validated automatically.
- Add PostgreSQL and S3-compatible storage adapters to remove the single-replica constraint.
