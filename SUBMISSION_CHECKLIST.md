# Submission Checklist

Status: **complete and verified**. Application code frozen at
`d97f54a4803300ee1d33e0a6e84d95d44a8a4c46`; finalization changed documentation and
`.env.example` only. See [SUBMISSION.md](SUBMISSION.md) for links and exact results.

## Deliverable 1 — Live demo link

- [x] Public Streamlit frontend: https://practice-desk-document-intelligence-twok7nif5z7v6qpo3yeptm.streamlit.app/
- [x] Page rendered with Practice Desk title, subtitle and login/register form; bare HTTP
  client gets a 303 to Streamlit auth, cookie-jar client reaches final 200.
- [x] Backend: https://practice-desk-document-intelligence-production.up.railway.app/health
  returned 200 with `status=ok`, `ocr_available=true`, `demo_mode=true`.
- [x] Demo emails public; shared password supplied only in the private submission form.
- [x] Automated authenticated browser click-through: login, dashboard, documents/extraction
      viewer, chat answer with evidence and workspace management verified.

## Deliverable 2 — Public GitHub repository

- [x] https://github.com/vaanijindal223/Practice-Desk-Document-Intelligence
- [x] GitHub API: `private=False`, default branch `main`.
- [x] Source, dependency setup, secret-free `.env.example`, README, API/output contract,
      test instructions and local run commands are present.
- [x] Release tag `v1.0.0` updated to the final documentation commit.
- [x] Verified application commit `d97f54a4803300ee1d33e0a6e84d95d44a8a4c46`.

## Deliverable 3 — HLD

- [x] [HLD.md](HLD.md) and [HLD/High_Level_Design.md](HLD/High_Level_Design.md)
- [x] [HLD/Architecture_Diagram.md](HLD/Architecture_Diagram.md)
- [x] Scale assumptions, backlog/query signals, capacity plan, OCR limits, dependency
      failures and storage/index/cost trade-offs in `HLD.md` §7.

## Deliverable 4 — LLD

- [x] [LLD.md](LLD.md) and [LLD/Low_Level_Design.md](LLD/Low_Level_Design.md)
- [x] [LLD/API_Contracts.md](LLD/API_Contracts.md)
- [x] [LLD/Database_Design.md](LLD/Database_Design.md)
- [x] [LLD/Sequence_Diagram.md](LLD/Sequence_Diagram.md)

## Deliverable 5 — Evidence and evaluation

- [x] [EVALUATION.md](EVALUATION.md) / [evaluation/Evaluation_Report.md](evaluation/Evaluation_Report.md)
- [x] 16 repeatable checks with preconditions, steps, expected and observed results.
- [x] Exact runs: `22 passed, 6 warnings in 89.34s`, `22 passed, 6 warnings in 95.56s`,
      `22 passed, 6 warnings in 94.78s`, plus final `22 passed, 6 warnings in 87.53s`.
- [x] Honest no-answer, conflicts, dedupe, retry, restart, cache and OCR uncertainty checks.

## Deliverable 6 — Documentation and security

- [x] [README.md](README.md), [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md),
      [DEMO_GUIDE.md](DEMO_GUIDE.md), [SUBMISSION.md](SUBMISSION.md).
- [x] No committed credentials, private env files, API keys or JWT secrets.
- [x] Fixture ZIP/PDFs, synthetic PDFs, generated pytest output and `data/` are gitignored.
- [x] Docs aligned with source code; `.env.example` retrieval version set to `v2`.

## Final actions

- [x] Final pytest run: 22 passed, exit code 0.
- [x] Final end-to-end pass: full suite, live backend/frontend, five demo logins, GitHub
      and repository state, plus authenticated browser click-through all passed.
- [x] Documentation commit created; `v1.0.0` force-updated and pushed to it.
- [x] Local HEAD, `origin/main` and `v1.0.0` verified to point at the same final SHA.

## Known limitations disclosed

1. Railway OCR cannot reliably extract the manufacturer GSTIN value; app flags uncertainty
   and cites the original document/page.
2. Juniper timber-total answer is noisy extractive text with citations.
3. Browser upload/retry clicks not automated; those flows remain covered by the API suite.
4. SQLite + single worker chosen for scope; production scaling design documented.
