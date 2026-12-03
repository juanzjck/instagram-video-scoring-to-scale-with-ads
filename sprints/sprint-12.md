# Sprint Plan: sprint-12 - Redesign /reports Admin Screen & Add Mean Run/Review Times

- **Status:** `completed`
- **Sprint Goal:** Add null-safe AI mean run duration and human blind review time to #/reports All-Runs evaluations (FEAT-023), and redesign the #/reports screen with clean sub-tabs, spacious KPI cards with AI-vs-Human bars, filter chips, sortable sticky-header campaign tables, and responsive mint-and-ink styles (FEAT-022).
- **Features:** FEAT-022, FEAT-023
- **Branch:** `sprint/sprint-12` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-12-03T05:43:30.962898+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-12-01** | FEAT-023 | Compute null-safe mean AI run duration and human review time in app/jobs.py all_evaluations() | `senior-ai-system-developer` | `qa_passed` | `app/jobs.py`, `tests/test_admin_evaluations_offline.py` |
| **TASK-12-02** | FEAT-022 | Extract #/reports inline styles from index.html into responsive mint-and-ink style.css rules | `senior-ai-system-developer` | `qa_passed` | `app/static/index.html`, `app/static/style.css` |
| **TASK-12-03** | FEAT-022 | Redesign #/reports UI in app/static/app.js with sub-tabs, visual bars, sortable table and Review Time | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js` |
| **TASK-12-04** | FEAT-023 | Expand UI tests for #/reports redesign and dual Review/Run Time and regenerate codemap | `senior-ai-system-developer` | `qa_passed` | `tests/test_sessions_ui.py`, `tests/test_bulk_ui.py`, `tests/test_resume_ui.py`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-12-01: Compute null-safe mean AI run duration and human review time in app/jobs.py all_evaluations()
- **Status:** `qa_passed`
- **Description:** Extend all_evaluations() in app/jobs.py across run entries, campaign summaries, top summary, and by_llm with mean_duration_s, min_duration_s, max_duration_s, timed_runs, and mean_per_video_s (from timing.end_to_end.mean_s when present) alongside human.mean_minutes and human.mean_s. Exclude untimed runs from denominators, return None when 0 timed runs exist, keep seconds and minutes distinct, and keep evaluation strictly read-only.

#### Acceptance Criteria
- [x] all_evaluations() exposes accurate mean_duration_s, min_duration_s, max_duration_s, timed_runs, and mean_per_video_s alongside human.mean_minutes/mean_s across runs, campaigns, top summary, and by_llm; untimed runs are skipped in means and return None (never 0) when 0 runs are timed.

#### Test Requirements
- Extend tests/test_admin_evaluations_offline.py covering mixed timed/untimed runs, zero-timed campaigns returning None, per-video mean propagation, and by_llm mixed exclusion.

**Dev Notes:** Added null-safe mean_duration_s, min/max, timed_runs, mean_per_video_s and human.mean_s to all_evaluations(); 9+8 tests pass

---

### TASK-12-02: Extract #/reports inline styles from index.html into responsive mint-and-ink style.css rules
- **Status:** `qa_passed`
- **Description:** Remove the inline .rep-* style block from app/static/index.html and author modular, mobile-responsive CSS in app/static/style.css refined within PartGram's mint-and-ink palette (#2ECC8F, #1DB97A, #1A1A2E, #F5F7F5, #F0FFF8) for the #/reports workspace header, sub-tabs, filter chips, spacious KPI cards, AI-vs-Human visual bars, sticky sortable tables, distinct campaign vs run hierarchy, Report Builder segmented controls, focus rings, and reduced motion. Bump style.css?v=27 and app.js?v=43 in app/static/index.html.

#### Acceptance Criteria
- [x] Inline <style> removed from app/static/index.html; app/static/style.css defines responsive mint-and-ink rules for all redesigned #/reports components; style.css?v=27 and app.js?v=43 referenced in index.html.

#### Test Requirements
- Verify clean CSS/HTML structure ready for UI suite validation in TASK-12-04.

**Dev Notes:** Removed inline <style> from index.html; added responsive mint-and-ink #/reports styles in style.css?v=27 and bumped app.js?v=43

---

### TASK-12-03: Redesign #/reports UI in app/static/app.js with sub-tabs, visual bars, sortable table and Review Time
- **Status:** `qa_passed`
- **Description:** Refactor reportsPageHtml, repEvalSectionHtml, repCampaignGroupHtml, repRunRowHtml, repGeneratorSectionHtml, repAllRunsCsv, and repAllRunsMarkdown in app/static/app.js: add workspace header + sub-tabs ('All-Runs Evaluation' default vs 'Report Builder' auto-selected on deep links); render spacious KPI cards including Review Time / Duration (AI mean run duration + per-video mean alongside human blind review mean time); add AI-vs-Human visual comparison bars; render removable active filter chips; add client-side column sorting (null-safe) and sticky table headers with an explicit Review Time / Duration column on campaign headers and nested run rows; and include timing fields in CSV/Markdown exports.

#### Acceptance Criteria
- [x] #/reports renders workspace sub-tabs (All-Runs default, Report Builder on deep link), spacious KPI cards, AI-vs-Human bars, removable active filter chips, sortable sticky campaign table, and explicit AI duration + human review mean time columns/exports; preserves blank-is-not-zero ('not available'/'—'), null-safe sorting, admin RBAC, zero active-session switching, and esc() escaping.

#### Test Requirements
- node --check app/static/app.js exits 0; verified by expanded Node UI tests in TASK-12-04.

**Dev Notes:** Redesigned #/reports in app.js with sub-tabs, spacious KPI cards, AI-vs-Human bars, filter chips, null-safe sortable table, and dual Review/Run Time + exports

---

### TASK-12-04: Expand UI tests for #/reports redesign and dual Review/Run Time and regenerate codemap
- **Status:** `qa_passed`
- **Description:** Update ?v= cache-buster checks and add Node UI tests in tests/test_sessions_ui.py, tests/test_bulk_ui.py, and tests/test_resume_ui.py verifying inline CSS extraction, #/reports sub-tab switching and deep-link routing, KPI cards, AI-vs-Human bars, active filter chip clearing, null-safe column sorting, dual AI duration + human mean review time cells and CSV/Markdown exports, blank-is-not-zero invariants, and admin-only guards; regenerate documentation/CODEBASE_MAP.md.

#### Acceptance Criteria
- [x] All UI tests and full offline pytest suite pass cleanly; scripts/codemap.py --check exits 0.

#### Test Requirements
- .venv/bin/python -m pytest -q tests && .venv/bin/python scripts/codemap.py --check

**Dev Notes:** Updated cache-busters, expanded UI tests for #/reports redesign + dual Review/Run Time, regenerated CODEBASE_MAP.md; 596 passed, 3 xfailed

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** 596 passed, 3 pre-existing xfailed (51.44s); codemap & node --check clean; TestClient route/asset/auth & all invariants verified; zero bugs.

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
