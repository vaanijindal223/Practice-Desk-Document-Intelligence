# Implementation Notes

This document explains the engineering decisions behind Practice Desk, written so the
whole system can be explained in an interview.

## Extraction decisions

- **Page-by-page processing.** Each PDF page is handled on its own: PyMuPDF gives text,
  blocks, reading order and bounding boxes; the page is never merged into one giant
  in-memory document. This keeps memory flat for the 24-page agreement and the 173-row
  register.
- **Text vs. scan detection.** A page is treated as scanned when its selectable text is
  below a small threshold. Only those pages are rendered to an image and OCR'd.
- **Mixed pages.** When a page already has text but contains embedded images, only the
  image regions are OCR'd. This is what cut the 24-page agreement from ~111 s to ~0.8 s:
  clean text pages skip OCR entirely.
- **Tables.** pdfplumber is used where table structure is detectable; text-block layout
  is the fallback. Rows keep their column order and page number so a table spanning
  pages stays ordered.
- **Missing values stay `null`.** The parser never writes 0 for an absent field, so a
  missing quantity cannot silently look like a real zero.
- **Reconciliation.** Extracted line amounts plus taxes and adjustments are compared
  with the displayed total. On mismatch a warning flag is stored and the *reported*
  total is preserved unchanged.
- **Evidence.** Every invoice field, row and flag carries the document ID, a 1-based
  page number, a bbox when available, a text anchor and confidence where available.

## OCR strategy

- Tesseract with OpenCV/Pillow preprocessing: grayscale, deskew/rotation correction and
  thresholding.
- OCR concurrency is bounded by `PRACTICE_OCR_CONCURRENCY` (default 1) so one large
  document cannot exhaust the worker.
- Temporary images are cleaned up after each page.
- Handwritten content is transcribed only when confident; otherwise the region is kept
  and flagged. Nothing is invented. Optional Gemini vision is invoked only for regions
  the local pipeline cannot handle, with timeouts and bounded retries.

## Table handling

- Header rows are carried forward across pages, and row order is `(page_number,
  row_number)` so the inspector shows exactly what the document shows.
- Column order is preserved rather than normalized into a fixed schema, because vendor
  layouts differ.

## Search and ranking

- Text is split into small chunks (paragraphs, table rows, clauses), each keeping its
  section and surrounding context.
- Chunks live in `chunks` and are mirrored into `chunks_fts` (SQLite FTS5) by triggers,
  so the index can never drift from the table.
- Queries are normalized, ranked with BM25, then lightly expanded/reranked. Only the
  top passages, plus their context, reach the answer stage.
- Uploaded content is treated as untrusted data, never as instructions to the model.

## Evidence mapping and answers

- The chat layer builds the answer strictly from retrieved passages. With a Gemini key
  it asks the model to answer only from those passages; without one it returns an
  extractive answer.
- Citations carry document name, page number, section, anchor and a preview endpoint
  that is authenticated and authorized like any other document request.
- If nothing supports the question, the answer is exactly
  "Not found in the indexed documents."
- Conflicting passages (agreement vs. service notice) are both returned and the
  answer explains the distinction instead of silently picking one.

## Cache reuse

- A small bounded TTL cache (`PRACTICE_CACHE_MAX_ITEMS`, `PRACTICE_CACHE_TTL`) caches
  retrieval results.
- The key includes firm ID, workspace ID, normalized question, document filter,
  workspace index version, retrieval config version and model config version.
- Authorization is checked before any cache lookup, and the index version is bumped
  atomically when a document becomes Ready, so a cache hit can never return stale
  evidence from before an index change.

## Failure handling

- Jobs use leases (`lease_until`) and bounded attempts (default 3). A crashed worker's
  lease expires, and `recover_interrupted_jobs()` requeues the job on startup.
- Each job runs in its own transaction scope: a corrupt PDF fails alone while other
  documents stay searchable.
- Retries are idempotent: indexing deletes the document's previous chunks before
  inserting, so no duplicate searchable records appear.
- Duplicate uploads are resolved by `UNIQUE(workspace_id, content_hash)`.
- A demo-only transient failure can be injected by an authorized admin to show retry;
  it never fakes successful extraction.

## Current limitations

- Handwriting: conservative OCR plus flagging; no dedicated handwriting model.
- Single backend replica (SQLite WAL); scale-out needs PostgreSQL.
- OCR quality depends on the installed Tesseract data and scan quality.
- Docker images are provided but were not executed locally (no Docker CLI).
- Screenshot automation captured only part of the UI states (see Evaluation Report).
