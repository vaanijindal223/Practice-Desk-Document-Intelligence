# Requirements Checklist

The authoritative 36-row requirement-by-requirement audit, classified as **Implemented
and verified**, **Implemented but not fully verified**, **Partially implemented** or
**Known limitation**, is in [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md) §8.

## Evidence index

| Assignment area | Implementation | Verification |
|---|---|---|
| Signup, firms, workspaces, roles, tenant isolation | `backend/routes/auth.py`, `backend/routes/workspaces.py`, `backend/auth.py` | `test_register_login_and_workspace_isolation`, `test_same_firm_unassigned_user_denied`, `test_client_and_unassigned_access_denied`, live demo logins |
| Upload validation, batches, dedupe | `backend/routes/documents.py`, `backend/services/extraction.py` | `test_selectable_text_invoice_extraction`, `test_duplicate_and_same_filename_different_content`, `test_unfamiliar_invoice_layout` |
| Background jobs, leases, retries, restart recovery | `backend/worker.py`, `backend/database.py` | `test_damaged_pdf_failure_isolation_and_retry`, `test_transient_failure_and_safe_retry`, `test_restart_recovery_of_interrupted_job` |
| Extraction, tables, OCR, uncertainty | `backend/services/extraction.py`, `backend/services/ocr.py`, `backend/services/invoice_parser.py` | `test_scanned_invoice_and_handwritten_flag`, `test_unreadable_identifier_label_reports_uncertainty`, `tests/test_ocr_recovery.py` |
| Retrieval, long agreement, no-answer, conflicts | `backend/services/indexing.py`, `backend/services/retrieval.py`, `backend/services/chat.py` | `test_dense_register_and_long_agreement_retrieval`, `test_natural_language_supplier_question`, `test_meridian_answers_stable_across_insertion_order` |
| Cache reuse and invalidation | `backend/services/cache.py`, `backend/services/chat.py` | `test_cache_hit_and_invalidation` |
| Export, preview, citation authorization | `backend/routes/documents.py`, `backend/routes/chat.py` | `test_citation_export_and_preview_authorization` |
| HLD/LLD folders and diagrams | `HLD/`, `LLD/`, top-level `HLD.md`, `LLD.md` | Files present and linked from `README.md` |
| Repeatable evaluation | `tests/`, `EVALUATION.md` | 22 passed on four final runs; 16 documented checks |
| Deployed demo and public repo | Streamlit Cloud, Railway, GitHub `v1.0.0` | Live health 200, frontend rendered, GitHub `private=false` |

## Honest classifications

- **Implemented and verified:** 24 requirements.
- **Implemented but not fully verified:** 7 requirements (browser-driven workspace
  switching/context, handwritten fidelity, one-vs-all document filter, invalid-upload UX,
  active-firm display, UI evidence workflow, live role/GSTIN answers).
- **Partially implemented:** 4 requirements (emailed invitations, explicit 50-document
  cap, 4xx mapping for invalid uploads, bbox/highlight on every field).
- **Known limitation:** 1 requirement — live Railway OCR manufacturer GSTIN value.

See [EVALUATION.md](EVALUATION.md) and [SUBMISSION.md](SUBMISSION.md) for observed results
and submission status.
