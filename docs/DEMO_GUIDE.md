# Demo Guide (8–10 minutes)

Demo accounts and the password are provided privately in `.demo_credentials.local`
(never in the repository). Account emails used below are examples from the seed
script; check that file for the actual temporary credentials.

**Use the right account for each firm:** Juniper Transit and Meridian Venue Works are
seen by `admin@juniper.demo`; **Cedar Fulfilment must be accessed with the separate
Cedar firm account (`admin@cedar.demo`)** - the Juniper administrator cannot see
Cedar's workspace.

## Preparation

1. Backend running: `uvicorn backend.main:app --port 8000`
2. Frontend running: `streamlit run frontend/app.py --server.port 8501`
3. Fixtures extracted and imported (`scripts/import_fixtures.py`), with a few
   documents kept aside for live upload:
   - `01_Juniper_Transit/03_safety_footwear_invoice.pdf` (text invoice)
   - `01_Juniper_Transit/02_timber_handwritten_scan.pdf` (scanned/handwritten)
   - `04_OCR_And_Recovery/corrupted_invoice_expected_failure.pdf` (damaged PDF)

## The demo

### 1. Login and context (30 s)
1. Open http://127.0.0.1:8501 and log in as `admin@juniper.demo`.
2. Point out the sidebar: active firm **Juniper Practice**, active workspace
   **Juniper Transit**, index version.
3. Explain: firms → client workspaces → roles; the JWT is per browser session.

### 2. Dashboard (20 s)
Show total / ready / queued-processing / failed counts and recent uploads.

### 3. Upload a text invoice (60 s)
1. Go to **Upload Documents**, choose Juniper Transit.
2. Upload `03_safety_footwear_invoice.pdf`.
3. Note the immediate acknowledgement with document ID and status `queued`.
4. Go to **Documents**: status moves queued → processing → ready (extraction →
   indexing stages).

### 4. Inspect extraction (90 s)
1. Select the document, click **Inspect extraction**.
2. Show the page selector, **Original preview**, **Transcription**, **Invoice fields**,
   **Line items** (more than 10 rows, each with page and anchor),
   **Warnings / flags**, and **Export JSON**.
3. Point out the vendor value: `Dockstep Industrial Footwear`.
4. Highlight: missing values are null, and the displayed total is never rewritten.

### 5. Upload a scanned/handwritten invoice (60 s)
Upload `02_timber_handwritten_scan.pdf`. When ready, inspect it: OCR text includes
"timber", and the handwritten region is flagged for review instead of being invented.

### 6. Long agreement question with citations (90 s)
In the Cedar Fulfilment workspace (log in as the Cedar admin) ask:

> What is the claim deadline for a delayed temperature-controlled shipment?

Expected: the answer states the 14-day deadline, cites the 24-page vendor agreement
**page 13**, and warns of a conflict because the cold-chain service notice states a
different deadline. Open the citation/preview to show the exact page.

### 7. Honest no-answer (20 s)
In the same workspace ask:

> Who supplied our steel stock?

Expected: exactly **"Not found in the indexed documents."**

### 8. Duplicate upload (30 s)
Upload `04_OCR_And_Recovery/01_text_invoice.pdf`, then upload it again. The second
response returns the same document ID with `duplicate: true` and no new search record.

### 9. Damaged PDF and isolation (45 s)
Upload `corrupted_invoice_expected_failure.pdf`: it ends `failed` with an error and a
stage, while previously indexed documents remain searchable.

### 10. Retry after a controlled transient failure (45 s)
As an admin in demo mode, upload a valid file with the transient-failure option
enabled. Show the retry, then that the document ends `ready` with no duplicated index
entries (one page, one record).

### 11. Cache hit and invalidation (45 s)
1. Ask the same question twice: the second shows **cache hit** with a small elapsed
   time.
2. Upload and index a new document, ask again: the answer is recomputed as **fresh**
   because the workspace index version changed.

### 12. Isolation (45 s)
Open a second browser session as a Meridian or Cedar user:
1. Try to open a Juniper document URL/citation → **403**.
2. Same firm but unassigned accountant → the workspace is not listed and direct access
   is 403.

### 13. Wrap-up (20 s)
Mention: 14 automated checks passed in 28.24 s, HLD/LLD documents, and the Railway +
Streamlit deployment plan.

## Shorter fallback (3 minutes)

Login → Documents (status) → Inspect extraction (rows + warnings) → Cedar agreement
question with page-13 citation → no-answer question → cross-firm 403.

## Screenshot status

Automated captures succeeded for login, dashboard and the Documents page
(`evaluation/screenshots/`). The in-app browser later returned stale frames from the
background tab, so the remaining states should be captured manually with the steps
above (Windows Snipping Tool or `Win+PrtSc`).
