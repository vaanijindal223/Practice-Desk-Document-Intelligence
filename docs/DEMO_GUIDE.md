# Demo Guide — Practice Desk (8–10 minutes)

**Live app:** https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/
**Backend health:** https://practice-desk-document-intelligence-production.up.railway.app/health
**Repository:** https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence

## 1. Login instructions

1. Open the live app URL. Streamlit Community Cloud may first show its own sign-in;
   continue to the Practice Desk login form.
2. Enter one of the demo emails below and the shared temporary demo password. The
   password is provided **only in the private submission form**, is stored only in the
   gitignored `.demo_credentials.local`, and is never committed to the repository.
3. Select the active firm/client workspace in the sidebar after login. The app clears
   chat context when the workspace changes.

| Account | Firm | Workspace access | Use for |
|---|---|---|---|
| `admin@juniper.demo` | Juniper Practice (owner) | Juniper Transit, Meridian Venue Works | Steel/timber/shoes, supplier/manufacturer/GSTIN, upload/retry demos |
| `accountant@juniper.demo` | Juniper Practice (accountant) | Juniper Transit | Accountant view |
| `client@juniper.demo` | Juniper Practice (client) | Juniper Transit | Read-only client view; retry denied |
| `accountant@meridian.demo` | Juniper Practice (accountant) | Meridian Venue Works | Steel/manufacturer comparison |
| `admin@cedar.demo` | CedarPracticeB (separate firm, owner) | Cedar Fulfilment | Agreement deadline and tenant isolation |

**Important:** Juniper Transit and Meridian Venue Works belong to Juniper Practice;
Cedar Fulfilment belongs to a different firm. Use `admin@cedar.demo` for Cedar. The Juniper
admin cannot see Cedar's workspace.

## 2. Evaluator walkthrough

### Step 1 — Context and tenant isolation (1 minute)

1. Log in as `admin@juniper.demo`; note the active firm and workspace shown in the UI.
2. Show that Juniper Transit and Meridian Venue Works are both available.
3. Log in as `admin@cedar.demo`; show that only Cedar Fulfilment is available.
4. Ask the steel question in Meridian as Juniper admin, then switch to Juniper Transit and
   ask the same question: the answers differ because the indexed documents differ.
5. Backend verification already performed: five demo logins returned the expected roles
   and workspace lists; cross-firm document reads returned 403 in automated tests.

### Step 2 — Juniper Transit: selectable text, scan and evidence (2 minutes)

Ask these in the **Juniper Transit** workspace:

| Question | Expected answer and citation |
|---|---|
| "Who supplied our steel stock?" | **Northforge Steelworks** — `01_steel_tax_invoice.pdf p.1` (`Northforge Steelworks - 01_steel_tax_invoice.pdf p.1`) |
| "Who supplied the timber?" | **Cedarline Timber Company** — scanned `02_timber_handwritten_scan.pdf p.1` (OCR) |
| "Who supplied the safety shoes?" | **Dockstep Industrial Footwear** — `03_safety_footwear_invoice.pdf p.1` |
| "What GSTIN is listed for the timber supplier?" | GSTIN label from the scanned timber document, cited to `02_timber_handwritten_scan.pdf p.1`. OCR can be noisy on this handwritten scan; open the original page preview to verify. |
| "What is the GSTIN of Dockstep Industrial Footwear?" | `05DEMOX0119D1ZX - 03_safety_footwear_invoice.pdf p.1` |

Open a cited page via the citation/preview link to show the original evidence. Then open
the document's **Extraction** view to show page transcription, invoice fields, line items
and any OCR/handwritten-region flags.

> **Known limitation:** the Juniper "total timber" question returns noisy extractive text
> with citations rather than a clean structured total. Cite this honestly rather than
> presenting it as a verified total.

### Step 3 — Meridian Venue Works: supplier vs manufacturer and GSTIN (2 minutes)

Log in as `admin@juniper.demo` (or `accountant@meridian.demo`) and select
**Meridian Venue Works**:

| Question | Expected answer and citation |
|---|---|
| "Who supplied our steel?" | **Rivetlane Metals Distribution** — `01_steel_distributor_invoice.pdf p.1` |
| "Who manufactured the steel?" | **Arcbeam Rolling Works** — registration evidence (`03_manufacturer_registration_scan.pdf`) |
| "Are the supplier and manufacturer the same company?" | **No** — supplier Rivetlane Metals Distribution, manufacturer Arcbeam Rolling Works, each with its own citation |
| "What is the supplier's GSTIN?" | `05DEMOX0071R1ZX - 01_steel_distributor_invoice.pdf p.1`; distributor GSTIN only |
| "What is the manufacturer's GSTIN?" | **Live demo:** the label is recognised but the value could not be reliably extracted; answer cites `03_manufacturer_registration_scan.pdf p.1` for manual verification. **Locally:** OCR reads `OSDEMOX0105A1ZX` and the automated suite asserts it. |
| "What is the warranty period for the office chairs?" | `Not found in the indexed documents.` |

This is the core demonstration that GSTIN attribution follows the entity: the distributor's
GSTIN is never returned as the manufacturer's.

### Step 4 — Cedar Fulfilment: buried clause and conflict (2 minutes)

Log in as `admin@cedar.demo`, select **Cedar Fulfilment**, and ask:

> "What is the claim deadline for a delayed temperature-controlled shipment?"

Expected: **14 calendar days**, cited to `02_vendor_agreement_24_pages.pdf p.13`
(Section 13, Schedule C), which overrides the generic 30-day rule on page 1. The service
notice (`01_cold_chain_service_notice.pdf p.1`) explicitly says it does not state or change
the filing deadline. The answer marks `conflicting=true` and shows multiple citations so
the reviewer can see why the specific rule matters.

Ask also:

> "Who supplied our steel stock?" → `Not found in the indexed documents.` (Cedar has no steel documents.)

### Step 5 — Batch upload and asynchronous processing (2 minutes)

1. As `admin@juniper.demo`, upload two files at once into Juniper Transit, for example
   `03_safety_footwear_invoice.pdf` (text invoice) and
   `02_timber_handwritten_scan.pdf` (scan). The upload returns document IDs immediately.
2. Show the status list: **Queued → Processing → Ready**, with a stage such as
   `extraction` or `indexing`. Ask a question about an already indexed document while the
   new file is processing: existing results remain available.
3. When the new document reaches **Ready**, ask a question that only it can answer and
   show that it is now searchable.
4. Re-upload the identical safety-footwear file: the response reports `duplicate=true`
   and reuses the original ID; there is no second searchable record. Upload a different
   PDF renamed to the same filename: it becomes a new document (SHA-256 is computed from
   bytes, not the filename).

### Step 6 — Failed document recovery (1 minute)

1. Upload `corrupted_invoice_expected_failure.pdf` (from the supplied OCR/recovery
   fixtures) into Juniper Transit.
2. It reaches **Failed** with an error and an `extraction` stage, while previously ready
   documents remain searchable.
3. Click **Retry** on a failed document as an owner/admin: the job resets to queued with
   attempts zero, only that document's derived output is cleared, and it reprocesses.
   Client users are denied retry (403).

### Step 7 — OCR uncertainty (1 minute)

1. Open the extracted view of a scanned document and show the flags, for example
   `handwritten_or_scanned_region` / `illegible_region` and `extraction_uncertain`.
2. Ask the manufacturer GSTIN question in Meridian: on the live deployment the answer
   says the recognised label's value could not be reliably extracted and cites
   `03_manufacturer_registration_scan.pdf p.1`. No value is invented.
3. Explain that local OCR reads the value in the test suite; the deployed OCR environment
   is less reliable on that scan, so the application flags it for manual verification.

## 3. Repeated questions to verify cache behaviour

Ask "Who supplied the dock labels?" twice in a workspace where the dock-label text
invoice is ready. The first response reports `fresh`, the second `cache_hit`. Upload
another document, wait for it to become ready, and ask again: the response is `fresh`
again because the workspace index version changed. The automated test asserts this exact
sequence.

## 4. Demo caveats

- Automated browser login and read-only authenticated clicks were **completed** in the
  final end-to-end pass: dashboard, documents/extraction viewer, chat with evidence and
  workspace management rendered correctly. Upload/retry were not clicked in the browser;
  they remain covered by the automated API suite. The walkthrough above is a manual guide.
- The shared demo password is private. Do not enter real credentials or paste the password
  into screenshots, logs or the repository.
- Fixture PDFs are supplied only in the invitation ZIP and are not redistributed by this
  repository. Synthetic test PDFs are generated locally by the test suite.
- For the full check-by-check evidence, see [EVALUATION.md](EVALUATION.md); for the
  requirement audit, see [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md).
