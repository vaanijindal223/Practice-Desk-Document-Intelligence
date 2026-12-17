# Evaluation Report — Practice Desk

## 1. How to repeat the evaluation

```powershell
# Preconditions from the repository root:
# - Python 3.11+ virtual environment with backend/requirements.txt installed
# - Tesseract OCR binary available (TESSERACT_CMD if not auto-detected)
# - Supplied fixture ZIP extracted to fixtures_extracted/UBI_SDE_Dense_Demo_Fixtures
.\.venv\Scripts\python.exe -m pytest --collect-only -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe scripts\run_evaluation.py
```

The suite uses FastAPI `TestClient` against the real application, a fresh temporary
SQLite database per test, real upload/enqueue/worker/extraction/indexing/chat paths and
the supplied multi-page fixtures. Two synthetic PDFs are generated inside tests and are
gitignored. The six warnings are third-party deprecation notices (`anyio` alias, SWIG
types from PyMuPDF) and do not affect results.

### Automated test results (exact observed output)

| Run | Result |
|---|---|
| Final-code run 1 | **22 passed, 6 warnings in 89.34s** |
| Final-code run 2 | **22 passed, 6 warnings in 95.56s** |
| Final-code run 3 | **22 passed, 6 warnings in 94.78s** |
| Final submission verification run | **22 passed, 6 warnings in 87.53s** (exit code 0) |
| Collection | **22 tests collected in 0.53s** (3 in `tests/test_ocr_recovery.py`, 19 in `tests/test_workflow.py`) |

Verified application commit for all runs: `d97f54a4803300ee1d33e0a6e84d95d44a8a4c46`.

## 2. Repeatable checks

Each check below was executed successfully as part of the pytest suite unless explicitly
marked otherwise. "Actual observed" reports the asserted outcome.

### EV-01 — Cross-firm and cross-workspace tenant isolation

- **Preconditions:** Two registered users in two distinct firms; each creates a workspace named after a different client.
- **Steps:** Register both users; create workspaces; call `/api/workspaces/{other}/documents` with each token; try to create a workspace in the other firm.
- **Expected:** Every cross-firm/cross-workspace read and write is rejected.
- **Actual observed:** **Passed.** Other firm's document list returned 403 for both users; creating a workspace in another firm returned 403; distinct firm IDs confirmed. (`test_register_login_and_workspace_isolation`)
- **Additional live observation:** Login succeeded for five demo users with expected firm roles/workspaces; `admin@juniper.demo` sees Juniper Transit and Meridian Venue Works while `admin@cedar.demo` sees only Cedar Fulfilment (separate firm).

### EV-02 — Unassigned same-firm member and client role restrictions

- **Preconditions:** A firm owner, an accountant added to the firm without a workspace assignment, and a client assigned to a workspace.
- **Steps:** Request workspace documents as the unassigned accountant; request file download, retry, chat history as the client.
- **Expected:** Unassigned accountant denied; client can read assigned workspace but cannot retry jobs.
- **Actual observed:** **Passed.** Unassigned accountant received 403 and the workspace was absent from `/api/workspaces`; client's file and history returned 200 while retry returned 403. (`test_same_firm_unassigned_user_denied`, `test_client_and_unassigned_access_denied`)

### EV-03 — Batch upload, selectable-text extraction and evidence

- **Preconditions:** Registered owner with one workspace; supplied `03_safety_footwear_invoice.pdf`.
- **Steps:** Upload via multipart batch endpoint, poll status, read `/extraction`, inspect fields and rows.
- **Expected:** Stable document ID, `ready` status, vendor extracted, more than 10 line items with 1-based pages and anchors.
- **Actual observed:** **Passed.** Vendor `Dockstep Industrial Footwear`, 10+ line items, every item with `page_number >= 1` and an anchor. (`test_selectable_text_invoice_extraction`)

### EV-04 — Scanned/handwritten invoice and flag generation

- **Preconditions:** `02_timber_handwritten_scan.pdf` uploaded to a fresh workspace.
- **Steps:** Upload, wait for `ready`, inspect page text and flags/warnings.
- **Expected:** Text contains "timber"; OCR or ambiguity produces a review flag.
- **Actual observed:** **Passed.** Text contained timber and at least one flag or warning was returned. (`test_scanned_invoice_and_handwritten_flag`)

### EV-05 — Duplicate bytes and same-filename different content

- **Preconditions:** One ready document uploaded from `04_OCR_And_Recovery/01_text_invoice.pdf`.
- **Steps:** Upload identical bytes again; upload a different file renamed to the same filename.
- **Expected:** Identical bytes return the original ID with `duplicate=true`; different bytes produce a new ID.
- **Actual observed:** **Passed.** Duplicate returned the same ID with no new searchable record; renamed different content produced a distinct ID. (`test_duplicate_and_same_filename_different_content`)

### EV-06 — Damaged PDF failure isolation and retry

- **Preconditions:** One good document already ready in the workspace.
- **Steps:** Upload `corrupted_invoice_expected_failure.pdf`, wait for terminal status, re-check the good document, retry the good document via `/retry`.
- **Expected:** Damaged file fails without blocking other jobs; retry is safe and leaves one set of derived output.
- **Actual observed:** **Passed.** Damaged file reached `failed`; the good document stayed `ready`; retry endpoint re-queued without duplicating pages/chunks. (`test_damaged_pdf_failure_isolation_and_retry`)

### EV-07 — Simulated transient failure and bounded retry

- **Preconditions:** Demo mode enabled; owner/admin token.
- **Steps:** Upload with `simulate_transient_failure=true`, poll until terminal, inspect extraction.
- **Expected:** First attempt fails, second succeeds, document becomes `ready` with one set of output.
- **Actual observed:** **Passed.** Document reached `ready` and extraction contained exactly one page. (`test_transient_failure_and_safe_retry`)

### EV-08 — Restart recovery with lease protection

- **Preconditions:** A ready document; worker stopped; test can update job rows directly.
- **Steps:** Force job to `processing` without a lease; call `recover_interrupted_jobs()`; repeat with a future lease; restart worker and wait for completion.
- **Expected:** Missing/expired leases requeue, active lease is untouched, restart finishes exactly once with pages and chunks.
- **Actual observed:** **Passed.** Recovered count ≥1 for missing lease; 0 for future lease; document returned to `ready`, state `ready`, with pages and chunks present. (`test_restart_recovery_of_interrupted_job`)

### EV-09 — Dense register and long agreement clause retrieval with no-answer

- **Preconditions:** 173-row GST register, 24-page vendor agreement and cold-chain notice all ready in a Cedar workspace.
- **Steps:** Ask "What is the claim deadline for a delayed temperature-controlled shipment?" and an unsupported steel question.
- **Expected:** Mid-agreement clause found with page 13 evidence; conflict flagged; unsupported question returns exact no-answer string.
- **Actual observed:** **Passed.** Answer contained `14`, evidence included `page_number == 13`, `conflicting == true`; steel question returned `Not found in the indexed documents.` (`test_dense_register_and_long_agreement_retrieval`)

### EV-10 — Supplier/manufacturer distinction and GSTIN attribution

- **Preconditions:** Meridian steel invoice, credit note, manufacturer registration scan and sectionwise register ready; insertion order varied.
- **Steps:** Ask supplier, manufacturer, "same company?", manufacturer GSTIN (two phrasings), supplier GSTIN and an unrelated warranty question.
- **Expected:** Supplier `Rivetlane Metals Distribution`, manufacturer `Arcbeam Rolling Works`, "No" to same-company, manufacturer GSTIN attributed to the registration document, supplier GSTIN attributed to the distributor invoice, unsupported warranty unanswered.
- **Actual observed:** **Passed locally.** All expected strings asserted in both insertion orders; supplier GSTIN `05DEMOX0071R1ZX` cited to `01_steel_distributor_invoice.pdf p.1`; manufacturer GSTIN `OSDEMOX0105A1ZX` and `03_manufacturer_registration_scan.pdf` cited in the local suite; warranty question returned the exact no-answer string. (`test_natural_language_supplier_question`, `test_meridian_answers_stable_across_insertion_order`)
- **Live caveat:** On the deployed Railway environment, OCR does not reliably read the manufacturer GSTIN value; the live answer reports the recognised label as uncertain and cites `03_manufacturer_registration_scan.pdf p.1` for manual verification. This is a documented limitation, not a passed live check.

### EV-11 — OCR uncertainty instead of invented identifiers

- **Preconditions:** Synthetic PDF with `GSTIN sample:` followed by a different labelled field `Training registry number: EX-12345`.
- **Steps:** Upload, inspect fields/flags, ask for the GSTIN of the named entity.
- **Expected:** No GSTIN field created; `extraction_uncertain` flag on page 1; answer says value could not be reliably extracted and cites the page; `EX-12345` not misattributed.
- **Actual observed:** **Passed.** All four assertions held, including `... p.1` citation and exclusion of `EX-12345`. (`test_unreadable_identifier_label_reports_uncertainty`)
- **Unit-level OCR recovery:** Three unit tests verified that secondary OCR inserts only missing values, skips tokens already present, and requires consensus from two variants. (`tests/test_ocr_recovery.py`, 3 passed in the full suite)

### EV-12 — Unsupported questions and conflict visibility

- **Preconditions:** Cedar documents ready (see EV-09); Meridian documents ready (see EV-10).
- **Steps:** Ask about steel in Cedar, warranty in Meridian, and the Cedar delayed-shipment deadline.
- **Expected:** Exact no-answer string where unsupported; conflicting deadlines shown with citations.
- **Actual observed:** **Passed.** Both unsupported questions returned `Not found in the indexed documents.`; the deadline answer flagged `conflicting=true` and showed page 13 evidence. (`test_dense_register_and_long_agreement_retrieval`, `test_natural_language_supplier_question`)

### EV-13 — Repeat-query reuse and index invalidation

- **Preconditions:** One ready text invoice in a workspace.
- **Steps:** Ask "Who supplied the dock labels?" twice; upload and wait for a second document; ask the same question again.
- **Expected:** First `fresh`, second `cache_hit`, third `fresh` after `index_version` changes.
- **Actual observed:** **Passed.** Exact `fresh → cache_hit → fresh` sequence asserted. (`test_cache_hit_and_invalidation`)

### EV-14 — Citation, export and preview authorization

- **Preconditions:** Owner with a ready document; attacker from another firm.
- **Steps:** Request `/file`, `/preview?page=1`, `/export.json`, `/citation?page=1` with the attacker token.
- **Expected:** All four requests return 403.
- **Actual observed:** **Passed.** All four returned 403. (`test_citation_export_and_preview_authorization`)

### EV-15 — Unfamiliar invoice layout

- **Preconditions:** A synthetically generated invoice not present in the supplied ZIP.
- **Steps:** Generate PDF with `Vendor: Blue Peak Stationery` and `Invoice No: BP-777`, upload, wait, inspect fields.
- **Expected:** Generic parser extracts vendor and invoice number.
- **Actual observed:** **Passed.** Both values extracted; document reached `ready`. (`test_unfamiliar_invoice_layout`)

### EV-16 — First-workspace and member-listing regressions

- **Preconditions:** New firm with zero workspaces; an added accountant.
- **Steps:** Create the first workspace; list workspace users with a workspace ID different from the firm ID.
- **Expected:** Workspace creation succeeds; member is listed with `role_in_workspace=accountant`.
- **Actual observed:** **Passed.** Both regression tests succeeded. (`test_first_workspace_creation_for_new_firm`, `test_workspace_members_listing`)

## 3. Deployment and access verification (live)

| Check | Preconditions | Steps | Expected | Actual observed |
|---|---|---|---|---|
| Backend health | Deployed Railway service | `GET /health` | 200 with status ok, OCR true, demo mode true | **Passed:** `{"status":"ok","database":"/data/practice_desk.db","ocr_available":true,"demo_mode":true}` |
| Public repository | GitHub | API `GET /repos/vaanijindal223/Practice-Desk-Document-Intelligence` | 200, `private=false`, `main` branch | **Passed:** `private=False`, `full_name=vaanijindal223/Practice-Desk-Document-Intelligence`, `default_branch=main` |
| Frontend reachable | Streamlit Cloud | Open public URL | App UI renders | **Passed:** Browser rendered "Practice Desk", "Document intelligence for accounting practices" and the login/register form; bare HTTP client received 303 to Streamlit auth, and a cookie-jar client reached final status 200 |
| Demo API logins | Shared private demo password | Login five demo emails, call `/me` and `/workspaces` | Correct roles and workspaces | **Passed:** Juniper admin/accountant/client, Meridian accountant, Cedar admin all logged in; roles and workspace lists matched expectations |
| Authenticated browser walkthrough | Same credentials | Click through full UI in an automated browser | End-to-end UI interaction | **Passed:** Browser signed in as `admin@juniper.demo` and showed Juniper Practice / owner / Juniper Transit (index v3); Dashboard showed 3 documents (3 ready); Documents opened the extraction viewer with preview/transcription/fields/line-items/flags tabs; Chat answered "Who supplied our steel stock?" with `Supplier (seller/distributor): Northforge Steelworks - 01_steel_tax_invoice.pdf p.1` (`fresh`, 5 evidence passages); Workspace Management listed `Juniper Transit (#1)`. Upload/retry were not clicked in the browser; both are covered by the automated API suite. |

## 4. Known limitations affecting evaluation

1. **Railway manufacturer GSTIN (EV-10):** local OCR reads the value; deployed OCR cannot
   reliably do so. The application flags `extraction_uncertain` and cites the original
   registration document/page for manual verification. Do not treat the live GSTIN value
   as verified.
2. **Juniper timber-total question:** returns noisy extractive text with citations rather
   than a clean structured total. Retrieval/ranking were deliberately not changed.
3. **Authenticated browser automation:** login and read-only authenticated click-through
   are now verified (dashboard, documents/extraction, chat evidence, workspace management).
   Upload/retry clicks were not automated in the browser; they are covered by the API suite.
4. **Assignment-scale stack:** SQLite and one worker suit the prototype; production
   scaling design is in [HLD.md](HLD.md).

## 5. Requirement coverage summary

The requirement-by-requirement audit with classifications and evidence is in
[IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md). Folder copies:
[evaluation/Evaluation_Report.md](evaluation/Evaluation_Report.md).
