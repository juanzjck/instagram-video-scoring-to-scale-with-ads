# Sprint Plan: sprint-11 - Admin Reports Screen, All-Runs Evaluations & Collection Bulk-Job KPI Dashboard

- **Status:** `completed`
- **Sprint Goal:** Deliver the admin #/reports screen with report_runs evaluation tables and a paginated campaign-grouped All-Runs dashboard (sessions, collections, score_only bulk jobs), plus collection-level bulk-job KPI inspection.
- **Features:** FEAT-013, FEAT-020, FEAT-021
- **Branch:** `sprint/sprint-11` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-12-03T04:55:37.876983+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-11-01** | FEAT-013 | Extract importable app/report.py from scripts/report_runs.py without global state mutation | `senior-ai-system-developer` | `qa_passed` | `app/report.py`, `scripts/report_runs.py`, `app/evaluate.py`, `tests/test_report_runs_offline.py` |
| **TASK-11-02** | FEAT-013 | Add admin-only /api/reports/* endpoints for session, multi-session, and collection reports | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `tests/test_report_api_offline.py` |
| **TASK-11-03** | FEAT-020 | Add read-only bulk job aggregate KPI evaluation to app/jobs.py and GET /api/bulk/{job_id} | `senior-ai-system-developer` | `qa_passed` | `app/jobs.py`, `app/main.py`, `app/score_only.py`, `tests/test_bulk_kpis_offline.py` |
| **TASK-11-04** | FEAT-020 | Scope bulk jobs to open collection and update #/collections/<id> top KPI tables | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `tests/test_bulk_ui.py` |
| **TASK-11-05** | FEAT-021 | Implement read-only GET /api/admin/evaluations all-runs aggregator with caching & pagination | `senior-ai-system-developer` | `qa_passed` | `app/evaluate.py`, `app/jobs.py`, `app/main.py`, `tests/test_admin_evaluations_offline.py` |
| **TASK-11-06** | FEAT-013 | Build #/reports admin UI screen with report generator and All-Runs Evaluation Dashboard | `senior-ai-system-developer` | `qa_passed` | `app/static/index.html`, `app/static/app.js`, `tests/test_sessions_ui.py`, `tests/test_bulk_ui.py` |

## Task Details & Acceptance Criteria

### TASK-11-01: Extract importable app/report.py from scripts/report_runs.py without global state mutation
- **Status:** `qa_passed`
- **Description:** Move the pure report builders (generate_session_report, generate_sessions_report, generate_collection_report, list_sessions_and_collections, and table/Markdown/CSV/JSON formatters) from scripts/report_runs.py into importable app/report.py, leaving scripts/report_runs.py as a thin argparse CLI wrapper with byte-identical output. Replace config.activate in server-callable paths with config.pinned(config.session_paths(sid)) + evaluate.run(run_missing=False), keep all ground-truth file reads isolated inside app/evaluate.py, and enforce blank-is-not-zero (None / 'not available').

#### Acceptance Criteria
- [x] app.report evaluates sessions and collections via config.pinned with zero LLM calls and zero mutation of config.DATA; scripts/report_runs.py output remains byte-identical; missing/unlocked metrics preserve None and render 'not available' (never 0).

#### Test Requirements
- Existing tests/test_report_runs_offline.py stays green; parity test verifying app.report matches CLI output for a session and collection; active-session invariance assertion.

**Dev Notes:** Extracted app/report.py using config.pinned + evaluate.has_ground_truth; thin CLI wrapper in scripts/report_runs.py; 21 tests pass in test_report_runs_offline.py

---

### TASK-11-02: Add admin-only /api/reports/* endpoints for session, multi-session, and collection reports
- **Status:** `qa_passed`
- **Description:** Expose admin-only routes in app/main.py using require_admin (401 unauthenticated, 403 brand/tester): GET /api/reports/session/{sid}, GET /api/reports/sessions?ids=&limit=&prompt_id=, and GET /api/reports/collection/{cid}, supporting prompt_id, type=all|classification|videos|features|timing, format=markdown|json|csv, and download=1 (Content-Disposition attachment). Read cached scores only (run_missing=False) via app.report with config.pinned so the open session is never switched and nothing is written under uploads/.

#### Acceptance Criteria
- [x] Admin receives 200 with Markdown, JSON, or CSV report tables and attachment headers when download=1; unauthenticated requests get 401 and brand/tester get 403; active session remains unchanged; zero LLM calls or uploads writes; missing metrics render 'not available'.

#### Test Requirements
- Create tests/test_report_api_offline.py (strict-auth) covering 401/403/200 RBAC, markdown/json/csv formats, download=1 header, CLI parity with report_runs, open-session invariance, missing metric rendering, and zero LLM calls.

**Dev Notes:** Added admin-only /api/reports/{session,sessions,collection} endpoints supporting markdown/json/csv and download=1; 27 tests pass

---

### TASK-11-03: Add read-only bulk job aggregate KPI evaluation to app/jobs.py and GET /api/bulk/{job_id}
- **Status:** `qa_passed`
- **Description:** Implement a read-only job-level KPI aggregator in app/jobs.py (calling score_only.evaluate_answers(job_id, sid) for score_only sessions and config.pinned + evaluate.run(run_missing=False) for full sessions) and expose it under 'aggregate' on GET /api/bulk/{job_id}. Compute Accuracy, Precision, Recall, F1, False SCALE, Winners Caught, TP/FP/FN/TN, Human comparison, metric source (cac_outcome with automatic expected_verdict/expected_scale fallback), plus mixed and providers attribution flags. Preserve None for missing/unlocked metrics (never 0).

#### Acceptance Criteria
- [x] GET /api/bulk/{job_id} returns 'aggregate' KPIs for score_only and full bulk jobs, falls back from cac_outcome to expected_verdict when real CAC has 0 samples, keeps missing/unlocked metrics as None, accurately flags mixed-provider jobs, makes zero LLM calls and zero uploads/ writes, and enforces require_admin (401/403).

#### Test Requirements
- Create tests/test_bulk_kpis_offline.py testing score_only and full job KPI aggregation, cac_outcome -> expected_verdict fallback, unlocked GT -> None, mixed-provider flags, zero session writes/LLM calls, and 401/403 RBAC.

**Dev Notes:** Added read-only bulk job aggregate KPIs (cac_outcome + expected_verdict fallback, human baseline, mixed flags) on GET /api/bulk/{job_id}; 8+15 tests pass

---

### TASK-11-04: Scope bulk jobs to open collection and update #/collections/<id> top KPI tables
- **Status:** `qa_passed`
- **Description:** In app/static/app.js (renderBulkPanel, brJobsHtml, brDetailHtml, collectionDashboard), classify each bulk job from GET /api/bulk against the open collection's runIds (Exact match, N of M runs, Other sessions), add a 'This collection' filter toggle, and add a job selector ('View KPIs above') storing state.coll.bulkJob so collectionDashboard() re-renders the top KPI summary and per-run tables from that bulk job's aggregate/per-session metrics (with cac_outcome -> expected_verdict fallback, context banner, and 'Back to collection runs' reset button). Render null/unavailable metrics as 'not available' or '—'.

#### Acceptance Criteria
- [x] Recent bulk jobs on #/collections/<id> badge exact/partial/other overlap with the collection's runs and support filtering to this collection; selecting a bulk job updates top KPI summary and per-run rows cleanly and shows a banner + 'Back to collection runs' reset; null metrics render 'not available' or '—' (never 0).

#### Test Requirements
- Extend tests/test_bulk_ui.py with Node render checks for collection-overlap badges/toggle in brJobsHtml, top KPI table update from bulkJob.aggregate, reset back to collection runs, and blank-is-not-zero rendering.

**Dev Notes:** Collection bulk job overlap badges, This collection filter, and top KPI/per-run switcher with Back to collection runs reset; 58 UI tests pass

---

### TASK-11-05: Implement read-only GET /api/admin/evaluations all-runs aggregator with caching & pagination
- **Status:** `qa_passed`
- **Description:** Add admin-only (require_admin) GET /api/admin/evaluations in app/main.py backed by helpers in app/evaluate.py and app/jobs.py. Aggregate both full pipeline sessions (uploads/<sid>/ evaluated via config.pinned + evaluate.run(run_missing=False)) and score_only bulk job runs (uploads/_bulk/<job_id>/ via score_only.evaluate_answers), grouped by campaign (with mean/min/max KPIs and human baseline comparison) plus per-run rows. Support filters (campaign, collection_id, prompt_id, model, mode=all|full|score_only, status) and campaign pagination (page, limit) with an mtime-checked in-memory summary cache for 400+ runs. Mark mixed-provider runs (mixed=true, providers) and exclude them from single-provider averages.

#### Acceptance Criteria
- [x] GET /api/admin/evaluations returns paginated campaign groups and nested run rows across full sessions, collections, and score_only bulk jobs; supports all filters; enforces 401/403 RBAC; performs zero LLM calls and zero writes under uploads/; preserves active session; keeps missing/unlocked metrics as None; excludes mixed=true runs from single-provider averages.

#### Test Requirements
- Create tests/test_admin_evaluations_offline.py covering 401/403 RBAC, full + score_only aggregation, campaign grouping + pagination, filter combinations, expected_verdict fallback, unlocked GT -> None, mixed-provider labeling, zero LLM calls, and open-session invariance.

**Dev Notes:** Added read-only GET /api/admin/evaluations with campaign grouping, full+score_only runs, mtime cache, mixed exclusion, and pagination; 15 tests pass

---

### TASK-11-06: Build #/reports admin UI screen with report generator and All-Runs Evaluation Dashboard
- **Status:** `qa_passed`
- **Description:** Add an admin-only top-level 'Reports' nav tab in app/static/index.html and hash route #/reports (renderReports in app/static/app.js, hidden for non-admins). Include: (1) FEAT-021 All-Runs Evaluation Metrics Dashboard (campaign/collection/prompt/model/mode/status filters, campaign summary rows with human comparison and mean/min/max KPIs, expandable per-run rows for full + score_only runs, pagination controls for 400+ runs, and CSV/Markdown export), and (2) FEAT-013 Report Table Generator (pickers for session(s)/collection, prompt version, table type, and format; inline Markdown preview, download buttons for .md/.csv/.json, and deep-link prefill #/reports?session=..|collection=..). Enforce blank-is-not-zero formatting and bump ?v= on script tag.

#### Acceptance Criteria
- [x] Reports tab and #/reports screen are visible only to admins; All-Runs dashboard renders campaign-grouped rows with expandable run breakdown, pagination, filters, and blank-safe cells; Report Generator renders report_runs-matching tables inline and triggers .md/.csv/.json downloads; deep links prefill scopes without changing open server session.

#### Test Requirements
- Add Node UI checks in tests/test_sessions_ui.py and tests/test_bulk_ui.py verifying admin-only Reports nav visibility, #/reports rendering, campaign expand/collapse, pagination/filters, report generator download URLs, and 'not available'/'—' formatting; run full pytest suite and scripts/codemap.py --check.

**Dev Notes:** Added admin-only Reports nav + #/reports screen with All-Runs Evaluation Dashboard and Report Generator; bumped app.js?v=42; 56+ UI tests pass

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** 593 passed, 3 pre-existing xfailed (45.79s); codemap & node --check clean; TestClient route/RBAC & all invariants verified; zero bugs found.

### Invariants Checked
- [x] P5 baseline unchanged (app/p5_template.txt)
- [x] Blank is not zero (None values preserved)
- [x] Rule guard active (< 48h, reach < 1k)
- [x] Ground truth locked (SHA-256)
- [x] All LLM calls via app/llm.py

- No bugs reported.

## Local Deployment

- **Needed:** True
- **Deployed:** True
- **Endpoint Checked:** `http://localhost:8000`
- **Deployment Status:** `healthy (HTTP 200)`
