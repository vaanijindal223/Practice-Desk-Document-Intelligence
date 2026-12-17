# Implementation Notes — Practice Desk

## 1. Engineering decisions and reasoning

| Component | Choice | Reason |
|---|---|---|
| Frontend | **Streamlit** | Fastest way to deliver a clean, usable upload/status/inspect/chat UI in Python with no separate JS build. Session state makes active firm/workspace explicit; all authorization remains server-side. |
| API | **FastAPI** | Typed request/response contracts, automatic `/docs`, dependency injection for auth, and `TestClient` for repeatable end-to-end evaluation against the real app. |
| Storage | **SQLite (WAL) + FTS5** | Zero-service setup, durable local persistence, transactions (`BEGIN IMMEDIATE`) for atomic job claiming and index publication, and built-in BM25 retrieval. Suitable for one-node assignment scope; production path is documented below. |
| OCR | **Tesseract via pytesseract + OpenCV/Pillow** | Free, local, inspectable OCR with word confidences; no paid API or GPU. Invoked only for scanned pages or image regions, with a consensus recovery pass for labels lacking values. |
| Job queue | **SQLite `jobs` table + in-process thread** | One durable source of truth; lease-based claiming and bounded retries without external broker. Worker starts in the FastAPI lifespan and recovers interrupted jobs. |
| Answering | **Extractive-first, optional Gemini** | Explainable answers with evidence. The optional model receives at most eight passages, is told to treat them as data, and is rejected when unsupported. Default path is deterministic and honest. |
| Cache | **Bounded in-process TTL cache** | One repeatable piece of work on the search path, scoped by user/firm/workspace/question/filter/index version/config version. Reports `fresh` vs `cache_hit`. |

## 2. Extraction, indexing and failure-handling decisions

- **Page-by-page processing:** each PDF page is read independently with PyMuPDF sorted
  text, blocks and word boxes; only one rendered page image is held at a time. This kept
  the 24-page agreement and 173-row register practical.
- **Different pipelines for different inputs:** clean text pages skip OCR; pages with
  fewer than 40 characters of text are rendered and OCR'd; mixed pages are OCR'd only to
  find novel image/handwritten tokens. pdfplumber runs only on pages that look like ruled
  tables. This reduced the agreement from roughly 111 s to under 1 s in development.
- **Evidence mapping:** fields, rows and flags carry page numbers, anchors and (where
  available) bounding boxes; `/extraction` and `/export.json` expose pages, structured
  values, warnings and flags; `/preview` and `/citation` open authorised page images.
- **Missing values stay missing:** a missing value is `NULL`, never zero. Recognised
  labels without reliable values create `extraction_uncertain` flags; displayed totals
  are never silently corrected and mismatches become warnings.
- **Atomic output:** extraction results and chunk publication replace only the target
  document's rows in a single transaction, and increment `workspace.index_version` so
  retrieval cannot return stale evidence.
- **Failure isolation:** a damaged file fails on its own job with a recorded stage and
  error while other documents continue; failures are retried at most three times; retry
  is idempotent because derived output is deleted before reprocessing.

## 3. Supplier retrieval debugging — exact root cause

**Symptom:** "Who supplied our steel?" in the Meridian workspace initially returned the
wrong entity or a noisy passage, depending on insertion order. Registration and GST
register chunks containing supplier-like labels outranked the actual distributor invoice
in FTS5, and the registration document's `vendor` field (the registrant) was being treated
as a transaction supplier.

**Root cause:** only the chunks returned by FTS5 were used to judge which document a
question was about. Header-only or high-BM25 chunks from the registration/GST register
made those documents appear relevant, and the generic `vendor` label did not distinguish
"registrant" from "seller/distributor". GSTIN was then taken from any retrieved document
rather than from the document belonging to the resolved entity.

**Fix:**

1. **Document-level subject matching:** `_subject_hits()` counts subject terms (steel,
   timber, shoes, etc.) across the full stored page text of each candidate document, not
   only the retrieved passages. A document can be about steel even when the matching
   chunk is a header.
2. **Role interpretation:** `_is_registration()` detects registration documents and
   excludes their `vendor` field from supplier answers; supplier and manufacturer fields
   remain separate picks with distinct citations.
3. **Corroboration ordering:** a field counts only when its value appears in a passage
   that also discusses the question subject; candidates are ordered by corroboration,
   subject hits, best retrieval rank and field richness.
4. **Entity-specific GSTIN attribution:** the requested role is resolved to an entity
   first (`Rivetlane Metals Distribution` for supplier, `Arcbeam Rolling Works` for
   manufacturer); only documents whose `vendor`/registrant shares significant tokens
   with that entity may contribute a GSTIN. Conflicts and missing values are reported,
   never inferred.

Two regression tests pin the behaviour: one checks question phrasings and citations, the
other checks the same answers when documents are inserted in a different order.

## 4. OCR uncertainty handling

The OCR service performs EXIF correction, upscaling, deskew, denoise and adaptive
thresholding, then uses `image_to_data` with confidence values. Tokens below 25 confidence
are dropped. When a line has a label such as `GSTIN sample:` with no value after it, a
targeted pass re-OCRs the line under binary and grayscale variants; a token is inserted
only if at least two variants agree, the token is not already present, and it is not a
duplicate of a later value. Three unit tests cover insertion, skipping and consensus.

At the invoice layer, `_label_present_but_unreadable()` flags recognised labels with
empty values, values that are actually the next label, or identifier fields with no
alphanumeric content. Chat answers convert these flags into
`manual verification required - <document> p.<page>` messages. This is what the deployed
demo shows for the manufacturer GSTIN: no invented value, with the registration document
and page cited for manual review.

## 5. Worker recovery and test isolation

- `claim_job()` requeues expired leases and performs a conditional update under
  `BEGIN IMMEDIATE`; a competing worker cannot claim the same row.
- `recover_interrupted_jobs(force=True)` runs once at startup with no worker active;
  during runtime only missing/expired leases are recovered, so an actively leased job is
  never stolen.
- Each test runs against a fresh temporary database via a `client` fixture, with worker
  start/stop around restart-recovery scenarios. This prevents test cross-contamination
  and makes the suite repeatable.
- Logs record failed attempts and permanent failures; error text is truncated and stored
  on both job and document with the failing stage.

## 6. Requirement-by-requirement audit

Source: `UBI_SDE_Practice_Desk_Assignment.pdf` (4 pages, read and extracted during this
finalization). Classifications: **Implemented and verified**, **Implemented but not fully
verified**, **Partially implemented**, **Known limitation**.

| # | Assignment requirement | Evidence in code / evaluation | Classification |
|---|---|---|---|
| 1 | Self-serve signup; solo accountant creates one-person practice | `POST /api/auth/register` creates user + firm + owner membership; EV-01, EV-16 | Implemented and verified |
| 2 | Firm owner/admin creates client workspaces and assigns people | `/api/firms/{id}/members`, `/api/workspaces`, `/api/workspaces/{id}/assignments`; EV-01, EV-02, EV-16 | Implemented and verified |
| 3 | Emailed invitations | Assignment permits seeded memberships; implementation adds already-registered users by email/API/UI, no email delivery | Partially implemented |
| 4 | Accountants switch among assigned clients; client users limited to own workspace | `accessible_workspaces()`, `require_workspace_access()`; EV-01, EV-02; browser switching not automated | Implemented but not fully verified |
| 5 | Signup must not grant access to someone else's firm | Registration always creates a new firm; EV-01 cross-firm 403s | Implemented and verified |
| 6 | Batches and up to 50 PDFs per client workspace; PNG/JPEG | Batch upload endpoint, `.pdf/.png/.jpg/.jpeg` + magic-byte checks, 35 MiB/250-page limits; no explicit enforced 50-document cap | Partially implemented |
| 7 | Active firm/client clear in UI | Streamlit session-scoped firm/workspace selector and captions; authenticated browser showed Juniper Practice / owner / Juniper Transit (index v3) | Implemented and verified |
| 8 | Server-side boundaries for files, status, extraction, chat, search, exports, citations | Every route calls `require_workspace_access`; EV-01, EV-02, EV-14 | Implemented and verified |
| 9 | Switching clients must not reuse previous chat context | Frontend clears workspace-scoped session state; history filtered by workspace and user; not browser-automated | Implemented but not fully verified |
| 10 | Accept PDF/PNG/JPEG; 24-page agreement; document input limits; reject unsupported/oversized/unreadable clearly | Validation in `detect_file_type()`, `MAX_UPLOAD_BYTES`, `MAX_PAGES`; 24-page agreement test; invalid inputs raise `ValueError` but are not mapped to a 4xx response | Partially implemented |
| 11 | Page-by-page transcription in reading order with column/table relationships | PyMuPDF sorted text/blocks; pdfplumber tables; EV-03, EV-09 | Implemented and verified |
| 12 | Scanned, mixed-format and handwritten content; flag ambiguous regions | OCR paths and flags `illegible_region`, `handwritten_or_scanned_region`, `handwritten_or_image_region`; EV-04, EV-11; exact handwriting reading not guaranteed | Implemented but not fully verified |
| 13 | Invoice vendor, number, date, currency, line items, total; missing vs zero; mismatch warnings | `invoice_parser.py`, `Decimal` reconciliation, EV-03, EV-15 | Implemented and verified |
| 14 | Every field/row/flag points to document ID, 1-based page and bbox/crop/anchor | Page and anchor stored and returned; `bbox_json` often null and no highlighted crop UI | Partially implemented |
| 15 | Inspectable transcription/structured data/warnings plus JSON export or API | `/extraction`, `/export.json`, `/preview`, page preview images; EV-03, EV-14 | Implemented and verified |
| 16 | Explain clean text vs dense table vs difficult images; external step invocation and failures | HLD §5.1, LLD §6, implementation notes §2; OCR flags on failure | Implemented and verified |
| 17 | Acknowledge upload with stable ID without waiting; Queued/Processing/Ready/Failed; distinguish extraction vs indexing | `/upload` returns UUID immediately; `status` + `stage`; EV-03–EV-07 | Implemented and verified |
| 18 | Previously indexed documents stay searchable; new doc searchable when ready; no partial index | Ready-only FTS filter; atomic chunk publish + index_version; EV-06, EV-13 | Implemented and verified |
| 19 | SHA-256 dedupe within workspace; same filename/different bytes; safe retry | `UNIQUE(workspace_id, content_hash)`; `/retry` clears only target output; EV-05, EV-06, EV-08 | Implemented and verified |
| 20 | Broken file/failed step isolation; one safe recovery path; persistence, retry limits, restart | Leases, 3 attempts, `recover_interrupted_jobs`, `/retry`; EV-06–EV-08 | Implemented and verified |
| 21 | HLD assumptions for thousands, separate scaling, backlog/query signals, OCR bounds, dependencies, storage/index/cost | HLD §7 | Implemented and verified (design documented; production not provisioned) |
| 22 | Chat with ranked evidence from Ready docs in selected workspace/firm; answer + passage + context + citation | Retrieval + chat services; EV-09–EV-12 | Implemented and verified |
| 23 | Ask about one document or all ready docs | `document_id` filter in chat request with server-side workspace check | Implemented but not fully verified (no dedicated automated check) |
| 24 | Separate bill-to party, seller, manufacturer, GST registrant; say so when not established | Role/GSTIN logic, `_is_registration`, `_same_entity`; EV-10; live value limited by OCR | Implemented but not fully verified |
| 25 | Clause buried mid-agreement, not generic early deadline; line-level match with context | Clause chunks + BM25; EV-09 (page 13) | Implemented and verified |
| 26 | Honest no-answer; conflicts shown with citations | `NO_ANSWER`, `conflicting_deadlines`; EV-09, EV-10, EV-12 | Implemented and verified |
| 27 | Repeatable work reuse; fresh vs reuse; scoped key, size/TTL, invalidation | `RetrievalCache`, `cache_status`; EV-13 | Implemented and verified |
| 28 | Simple interface: upload, status, inspect, search, view evidence | Authenticated browser verified dashboard/status, extraction viewer, chat evidence and workspace management; upload/retry covered by the automated API suite | Implemented and verified |
| 29 | Demo fixtures used; unfamiliar inputs also accepted | Fixture-driven suite plus synthetic invoice test; EV-15 | Implemented and verified |
| 30 | At least six repeatable checks across extraction/retrieval/recovery with input, expected, observed, failure notes | 16 checks in EVALUATION.md; 22 pytest tests | Implemented and verified |
| 31 | Two independent firms, two workspaces in one firm, separate steel answers, denial to unassigned and other-firm users, one firm querying while another uploads | EV-01, EV-02, EV-10; live logins confirmed role/workspace sets | Implemented and verified |
| 32 | Public repo with source, dependency setup, config example without secrets, README, API/output contract, test instructions, run commands, URL + commit/tag | Repository public; README, `.env.example`, LLD/API_Contracts.md, tests, `v1.0.0` | Implemented and verified |
| 33 | Top-level `HLD/` and `LLD/` folders with diagrams and scale/access details | Both folders present with high/low-level docs, diagrams, API contracts and database design | Implemented and verified |
| 34 | Live demo link without install; private credentials via submission form | Public Streamlit/Railway links; emails public, password private | Implemented and verified |
| 35 | No credentials or confidential data committed; redact samples | Security audit in SUBMISSION.md; fixtures/ZIP/private env gitignored | Implemented and verified |
| 36 | Live OCR reliably reads the manufacturer GSTIN value from the registration scan | Local suite asserts `OSDEMOX0105A1ZX`; Railway OCR cannot reliably extract it; app cites `03_manufacturer_registration_scan.pdf p.1` and flags uncertainty | Known limitation |

### Classification summary

- **Implemented and verified:** 26 requirements (core auth/tenant isolation, extraction,
  background processing, dedupe/retry/recovery, retrieval/citations/no-answer, cache,
  authenticated read-only UI click-through, tests, deployment and design deliverables).
- **Implemented but not fully verified:** 5 requirements (workspace switching/context in
  an automated browser, handwritten content fidelity, one-vs-all-document filter, input
  rejection UX, and live role/GSTIN answers).
- **Partially implemented:** 4 requirements (emailed invitations, explicit 50-document
  cap, 4xx mapping for invalid uploads, highlighted crops/bboxes on every field).
- **Known limitation:** 1 requirement — live Railway OCR manufacturer GSTIN value.

## 7. Scalability considerations

SQLite and one in-process worker are intentional for assignment scope. For thousands of
accountants: stateless autoscaled FastAPI replicas; PostgreSQL for metadata; object
storage for originals; a distributed queue with separate OCR/indexing worker pools;
shared Redis cache with the same scoped key; managed full-text/search service; per-firm
fair scheduling, concurrency limits, page/file caps and timeouts; backlog/query/failure
monitoring; lifecycle policies for old files. See [HLD.md](HLD.md) §7 for assumptions,
signals, capacity plan and cost trade-offs.

## 8. Known limitations and future improvements

1. **Railway OCR manufacturer GSTIN.** Local OCR reads the value and the local suite
   asserts it; the deployed Tesseract environment cannot reliably extract it. The app
   flags `extraction_uncertain` and cites `03_manufacturer_registration_scan.pdf p.1`;
   future work would pin the OCR image configuration or add a separate high-resolution
   pass for registration identifiers.
2. **Juniper timber-total answer.** It produces noisy extractive text with citations
   rather than a clean structured total. Ranking was left unchanged to avoid regressions;
   future work would add a targeted numeric-total field without changing retrieval.
3. **Authenticated browser interactions.** Login and read-only click-through are now
   verified (dashboard, documents/extraction, chat evidence, workspace management).
   Upload/retry clicks were not automated in the browser; those flows are covered by
   the automated API suite.
4. **SQLite + single worker.** Correct for the prototype, not for high concurrency;
   production path documented above.
5. **Minor gaps:** invalid uploads currently raise `ValueError` rather than a mapped 4xx;
   no explicit 50-document workspace cap; no emailed invites; bounding boxes are not
   populated for every extracted field. These are transparently classified above.

## 9. Documentation map

[HLD.md](HLD.md), [LLD.md](LLD.md), [EVALUATION.md](EVALUATION.md),
[DEMO_GUIDE.md](DEMO_GUIDE.md), [SUBMISSION.md](SUBMISSION.md); folder copies
[evaluation/Implementation_Notes.md](evaluation/Implementation_Notes.md) and
[LLD/Low_Level_Design.md](LLD/Low_Level_Design.md).
