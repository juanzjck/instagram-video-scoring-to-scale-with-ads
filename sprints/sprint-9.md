# Sprint Plan: sprint-9 - Resume stopped runs on the Claude API or this machine

- **Status:** `completed`
- **Sprint Goal:** Admins see every stopped run (partial bulk jobs and session runs) with the reason, and resume it manually on the Claude API (paid, confirmed, key-checked) or this machine (claude_code); only missing videos are scored, a same-model provider switch keeps the run as a recorded mixed run, and dead-key/credit/usage-limit errors stop jobs cleanly. Invariants (P5, blank!=0, rule guard, locked ground truth, open session) intact.
- **Features:** FEAT-019
- **Branch:** `sprint/sprint-9` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-28T18:20:43.599765+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-9-01** | FEAT-019 | Stop errors and API key check | `senior-ai-system-developer` | `dev_complete` | `app/score_only.py`, `app/llm.py`, `app/jobs.py`, `app/runs.py`, `tests/test_stop_errors.py`, `tests/test_bulk_qa_sprint8.py` |
| **TASK-9-02** | FEAT-019 | Mixed-run core: resume on another provider with the same model id | `senior-ai-system-developer` | `dev_complete` | `app/runs.py`, `app/pipeline.py`, `tests/test_mixed_runs.py` |
| **TASK-9-03** | FEAT-019 | Mixed-run attribution in views, evaluation and export | `senior-ai-system-developer` | `dev_complete` | `app/evaluate.py`, `app/main.py`, `app/collection.py`, `app/dataset.py`, `tests/test_mixed_runs.py` |
| **TASK-9-04** | FEAT-019 | Stopped-runs API and resume endpoints with provider choice | `senior-ai-system-developer` | `dev_complete` | `app/main.py`, `app/jobs.py`, `app/score_only.py`, `tests/test_resume_stopped_runs.py` |
| **TASK-9-05** | FEAT-019 | UI: Stopped runs page, resume dialog, mixed labels | `senior-ai-system-developer` | `dev_complete` | `app/static/app.js`, `app/static/index.html`, `app/static/style.css`, `tests/test_resume_ui.py` |
| **TASK-9-06** | FEAT-019 | Docs, codemap and isolated smoke | `senior-ai-system-developer` | `dev_complete` | `README.md`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-9-01: Stop errors and API key check
- **Status:** `dev_complete`
- **Description:** Widen STOP_ERRORS (app/score_only.py, used by app/jobs.py bulk) with anthropic AuthenticationError (401), PermissionDeniedError and BadRequestError whose message mentions credit balance; keep 529 overloaded as a per-video error (no stop). Make single-session jobs.start stop on the same stop errors (status partial, stop_error). Store RateLimited.resets_at as stop_error/resets_at in job.json and the run record. Add llm.check_key(provider) -> None | reason using a free models.list() for anthropic (no-op for claude_code/ollama); never put ANTHROPIC_API_KEY into the claude_code env.

#### Acceptance Criteria
- [ ] 401/permission/credit-balance/RateLimited stop bulk and single-session jobs as partial with stop_error; 529 does not stop; resets_at saved; check_key returns a reason for a dead key with zero paid calls; tests/test_bulk_qa_sprint8.py::test_dead_key_401_stops_the_bulk_job passes (xfail removed).

#### Test Requirements
- test_stop_errors_401_permission_credit_ratelimit_stop_bulk_and_single_session; test_overloaded_529_does_not_stop; test_ratelimited_stores_resets_at; test_check_key_dead_key; test_api_key_not_in_claude_code_env.

**Dev Notes:** ProviderAuthError, 429->RateLimited(resets_at), stop_error helper, check_key; single-session/iteration jobs stop on stop errors; commit 2010737

---

### TASK-9-02: Mixed-run core: resume on another provider with the same model id
- **Status:** `dev_complete`
- **Description:** runs.run_for_session gains allow_switch: when a partial run has the same prompt and model id but another provider, resume it in place instead of creating a child: append run.passes [{provider, model, started_at, finished_at, videos:[...]}], set run.mixed=true, keep run n, record per-video provider (e.g. run.video_provider {vid: provider}). Copy finished features.json across provider slugs for the same model (vision does not depend on the prompt), never copy score answers. Different model id -> child as today. Pipeline gets a per-video choice lookup so cached results are read from the provider that scored each video. Plain runs (no switch) behave exactly as before; the first pass is recorded for every run going forward.

#### Acceptance Criteria
- [ ] Same-model switch keeps run n, mixed=true, a pass per provider with its videos; only missing videos call the new adapter; old provider cache unchanged; features copied, scores not; other model id -> child; open session unchanged; non-switch runs unchanged (existing tests green).

#### Test Requirements
- test_resume_switch_same_model_is_mixed_same_run_n; test_resume_switch_calls_cc_adapter_not_anthropic (and reverse); test_switch_leaves_other_provider_cache_untouched; test_features_copied_scores_not_copied; test_resume_switch_other_model_creates_child; test_open_session_unchanged_after_resume.

**Dev Notes:** run_for_session(allow_switch), passes/video_provider/mixed, features copied, pipeline.video_choice/stage_path/load_run; commit 8dec4bb; 13 tests

---

### TASK-9-03: Mixed-run attribution in views, evaluation and export
- **Status:** `dev_complete`
- **Description:** Every reader of a run's score caches (video list, review card, Evaluation, process view, exports, collection evaluations/report) resolves each video from the provider that scored it via the TASK-9-02 lookup; evaluation and exports carry mixed=true and per-video provider; per-provider comparisons exclude mixed runs or label them. evaluate.py stays the only module opening answer keys.

#### Acceptance Criteria
- [ ] A mixed run shows all videos (none 'not scored') with their provider; Evaluation/export label mixed and per-video provider; blank metrics stay None; P5 and ground truth bytes unchanged.

#### Test Requirements
- test_mixed_run_attribution_in_views_evaluation_export; test_p5_ground_truth_bytes_unchanged_and_blank_none_after_mixed_resume.

**Dev Notes:** per-video lookup in evaluate/export/activity/main/recap/iterations/collection; mixed labels; commit c5885cf

---

### TASK-9-04: Stopped-runs API and resume endpoints with provider choice
- **Status:** `dev_complete`
- **Description:** GET /api/admin/stopped (require_admin, read only): partial bulk jobs (uploads/_bulk/*/job.json) and partial session runs (uploads/*/session.json, incl. collection runs) with kind, ids/names, prompt, provider/model, scored/videos, reason (cancelled / interrupted / stop_error), resets_at. POST /api/admin/runs/{sid}/resume {provider?, model?, confirm} runs run_for_session(allow_switch) pinned inside a one-session job in the one-job slot. POST /api/bulk/{job_id}/resume gains optional provider/model (full: same-model switch -> mixed; score_only: provider per answers.jsonl line, missing features 409). Preview (GET .../resume/plan or plan block in 409) shows calls, action (resume / mixed / child), execution_mode. Paid: confirm required (409 confirm_required with estimate, no call) and llm.check_key before taking the slot. 409 busy / complete, 404 unknown. No auto-resume.

#### Acceptance Criteria
- [ ] Admin only (401/403, writes nothing); list shows reason and resets_at; same-provider resume calls only missing videos; switch recorded; paid needs confirm and passes key check before slot; claude_code no confirm; 409 busy/complete, 404 unknown; nothing auto-resumes.

#### Test Requirements
- test_list_stopped_admin_only_and_writes_nothing; test_list_shows_reason_and_resets_at; test_resume_same_provider_calls_only_missing_videos; test_score_only_resume_records_provider_per_line; test_score_only_switch_missing_features_409; test_resume_paid_without_confirm_409_zero_calls; test_resume_paid_dead_key_rejected_before_slot; test_resume_claude_code_no_confirm; test_resume_busy_409; test_resume_complete_409; test_resume_unknown_404; test_no_auto_resume.

**Dev Notes:** GET /api/admin/stopped, run/bulk resume plan + POST with provider/model, paid confirm + check_key; commit 68797de; 14 tests

---

### TASK-9-05: UI: Stopped runs page, resume dialog, mixed labels
- **Status:** `dev_complete`
- **Description:** Admin-only top-level 'Stopped runs' page (#/stopped) listing GET /api/admin/stopped with reason and 'resumable after HH:MM'; Resume dialog with provider choice 'Claude API (paid)' / 'This machine (subscription)', model picker (own picker, never PUT /api/llm), preview (calls, action resume/mixed/child), paid confirm; progress via /api/pipeline/status. Stopped badges on the Dashboard bulk-jobs table and the session run banner; 'mixed' label and per-video provider in Dashboard/Evaluation. Missing values 'not available'.

#### Acceptance Criteria
- [ ] Page and dialog admin only; Resume disabled until preview is current and paid confirm ticked; mixed runs labelled; no PUT /api/llm; JS syntax clean.

#### Test Requirements
- Static/node UI test (tests/test_resume_ui.py) like tests/test_bulk_ui.py; node --check app/static/app.js.

**Dev Notes:** Stopped runs tab #/stopped, resume dialog (Claude API paid / This machine), mixed labels, Stopped chips; commit 693e86a; 5 UI tests

---

### TASK-9-06: Docs, codemap and isolated smoke
- **Status:** `dev_complete`
- **Description:** README section (stopped runs, resume, provider choice, mixed runs, stop errors); regenerate documentation/CODEBASE_MAP.md; live smoke with the scratchpad launcher pattern (throwaway port, users file, uploads, fake adapters): stop a claude_code run with a fake RateLimited, resume on anthropic (fake) with confirm, check the mixed record.

#### Acceptance Criteria
- [ ] Docs cover the feature; codemap --check exits 0; full offline suite green; smoke passes without touching port 8000, data/users.json or real uploads.

#### Test Requirements
- .venv/bin/python -m pytest -q tests; .venv/bin/python scripts/codemap.py --check; isolated smoke.

**Dev Notes:** README section (0c79def); codemap up to date; 526 passed; isolated smoke handed to QA

---

## QA Verification Report

- **Verdict:** `PASS_WITH_ISSUES`
- **Pytest Summary:** 528 passed, 3 xfailed (4x clean). All 11 FEAT-019 criteria met; isolated smoke on 8766 passed (cc usage limit -> stopped list -> anthropic mixed resume). Issues: (1) minor/near-major: stale partial bulk job still listed and resume plans a child re-scoring all videos after its run was finished elsewhere (app/jobs.py:392/462/366; xfail test_stale_bulk_job_after_its_run_was_resumed_elsewhere); (2) no check_key on new paid POST /api/bulk (main.py:1343); (3) cosmetic top-level stop_error null for bulk in status; (4) pre-existing: 3 test files use real uploads/.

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
- **Endpoint Checked:** `http://localhost:8000/docs`
- **Deployment Status:** `healthy`
