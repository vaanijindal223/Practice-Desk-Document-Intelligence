# Submission — Practice Desk: Document Intelligence for Accountants

## 1. Submission links

| Item | Value |
|---|---|
| Public GitHub repository | https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence |
| Live Streamlit frontend | https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/ |
| Railway backend base URL | https://practice-desk-document-intelligence-production.up.railway.app |
| Backend health endpoint | https://practice-desk-document-intelligence-production.up.railway.app/health |
| API documentation | https://practice-desk-document-intelligence-production.up.railway.app/docs |
| Release tag | `v1.0.0` |
| Verified application commit | `d97f54a4803300ee1d33e0a6e84d95d44a8a4c46` (deployed to Railway and used for final test runs) |
| Final submission commit | The final documentation commit at repository HEAD; `v1.0.0` is updated to this commit. Its exact SHA is reported in the submission response and intentionally not written here to avoid a self-referential value. |

The repository is public (`private=false`, default branch `main`, verified through the
GitHub API). The release tag is force-updated from the earlier application-era tag so it
points at the final documented submission state.

## 2. Demo access instructions

The live app has a Streamlit viewer sign-in followed by the Practice Desk login form.

- **Public demo emails:** `admin@juniper.demo`, `accountant@juniper.demo`,
  `client@juniper.demo`, `accountant@meridian.demo`, `admin@cedar.demo`.
- **Password:** supplied privately in the UBI submission form; kept only in the
  gitignored `.demo_credentials.local` and never committed.
- Use `admin@juniper.demo` for Juniper Transit and Meridian Venue Works; use
  `admin@cedar.demo` for Cedar Fulfilment (a separate firm).

Step-by-step walkthrough with expected answers and citations:
[DEMO_GUIDE.md](DEMO_GUIDE.md).

## 3. Documentation links

| Document | Purpose |
|---|---|
| [README.md](README.md) | Overview, features, stack, local setup, env config, deployment, demo, tests, limitations |
| [HLD.md](HLD.md) | Architecture diagrams, multi-tenancy, pipelines, deployment, security, scale design |
| [HLD/High_Level_Design.md](HLD/High_Level_Design.md) | Required top-level `HLD/` folder copy |
| [HLD/Architecture_Diagram.md](HLD/Architecture_Diagram.md) | Upload/processing/index/chat and request diagrams |
| [LLD.md](LLD.md) | Schema, endpoints, auth, lifecycle, leases, recovery, ranking, cache |
| [LLD/Low_Level_Design.md](LLD/Low_Level_Design.md) | Required top-level `LLD/` folder copy |
| [LLD/API_Contracts.md](LLD/API_Contracts.md) | Endpoint request/response contracts |
| [LLD/Database_Design.md](LLD/Database_Design.md) | ER diagram and table definitions |
| [LLD/Sequence_Diagram.md](LLD/Sequence_Diagram.md) | Upload-to-search and retry sequences |
| [EVALUATION.md](EVALUATION.md) | 16 repeatable checks with preconditions, steps, expected and observed results |
| [evaluation/Evaluation_Report.md](evaluation/Evaluation_Report.md) | Folder copy of the evaluation report |
| [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md) | Decisions, debugging root cause, requirement audit, limitations |
| [evaluation/Implementation_Notes.md](evaluation/Implementation_Notes.md) | Folder copy of implementation notes |
| [DEMO_GUIDE.md](DEMO_GUIDE.md) | Evaluator walkthrough |
| [docs/DEMO_GUIDE.md](docs/DEMO_GUIDE.md) | Demo guide copy |
| [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) | Submission checklist status |
| [REQUIREMENTS_CHECKLIST.md](REQUIREMENTS_CHECKLIST.md) | Requirement evidence index |

## 4. Test summary

Command: `.\.venv\Scripts\python.exe -m pytest -q`

| Run | Result |
|---|---|
| Final-code run 1 | **22 passed, 6 warnings in 89.34s** |
| Final-code run 2 | **22 passed, 6 warnings in 95.56s** |
| Final-code run 3 | **22 passed, 6 warnings in 94.78s** |
| Final submission verification run | **22 passed, 6 warnings in 87.53s** (exit code 0) |

Collection: **22 tests collected in 0.53s** — 3 OCR-recovery unit tests and 19
fixture-driven workflow tests. The six warnings are third-party deprecation notices.

## 5. Final verification performed

| Check | Observed result |
|---|---|
| Public frontend | Streamlit page rendered with Practice Desk title, subtitle and login/register form; bare client gets 303 to Streamlit auth, cookie-jar client reaches final 200 |
| Backend health | HTTP 200: `{"status":"ok","database":"/data/practice_desk.db","ocr_available":true,"demo_mode":true}` |
| Public GitHub | HTTP 200, `private=False`, `full_name=vaanijindal223/Practice-Desk-Document-Intelligence`, `default_branch=main` |
| Demo API logins | All five demo emails logged in with expected firm roles and workspace lists |
| Workspaces | Juniper Transit (3 ready documents), Meridian Venue Works (4 ready), Cedar Fulfilment (2 ready) |
| Test suite | 22 passed on four final runs (see above) |
| Requirement audit | 36 assignment requirements mapped with classification and evidence in `IMPLEMENTATION_NOTES.md` |
| Security audit | No committed credentials/private env/API keys/JWT secrets; no unauthorized fixture redistribution; no unnecessary generated files; docs aligned with source |

## 6. Known limitations

1. **Railway OCR manufacturer GSTIN.** The deployed OCR cannot reliably extract the
   manufacturer GSTIN value from the registration scan, although local OCR can. The app
   detects the missing value, flags `extraction_uncertain`, and cites
   `03_manufacturer_registration_scan.pdf p.1` for manual verification rather than
   inventing a value.
2. **Juniper timber-total answer.** It returns noisy extractive text with citations rather
   than a clean structured answer; retrieval/ranking were intentionally unchanged.
3. **Automated browser login/interactions.** Completed in the final end-to-end pass:
   sign-in, dashboard, documents/extraction viewer, chat with evidence and workspace
   management all rendered correctly. Upload/retry were not clicked in the browser;
   they remain covered by the automated API suite.
4. **SQLite + single worker.** Chosen for assignment scope. Production would use
   PostgreSQL, object storage, a distributed queue with separate worker pools, a shared
   Redis cache, autoscaling and fair per-tenant scheduling (see [HLD.md](HLD.md) §7).
5. **Minor gaps honestly classified in the audit:** no emailed invitations, no explicit
   50-document workspace cap, invalid upload inputs raise `ValueError` rather than a
   mapped 4xx response, and bounding boxes are not populated for every extracted field.

## 7. Remaining submission blockers

None. Application code was frozen at verified commit
`d97f54a4803300ee1d33e0a6e84d95d44a8a4c46`; this finalization changed documentation and
the configuration example only. The live demo, public repository, health endpoint, demo
access, tests, documentation and release tag are all verified. Limitations above are
disclosed rather than hidden and do not block submission.
