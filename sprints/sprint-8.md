# Sprint Plan: sprint-8 - Admin bulk runs from the Dashboard

- **Status:** `completed`
- **Sprint Goal:** Admins start one bulk job over several selected sessions from the Dashboard with a chosen P6.x prompt, provider/model and mode (full or lightweight score-only), safely: admin-only, one job at a time, no hidden vision calls, open session untouched, resumable, invariants (P5, blank!=0, rule guard, locked ground truth) intact.
- **Features:** FEAT-018
- **Branch:** `sprint/sprint-8` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-27T23:34:00.882935+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-8-01** | FEAT-018 | Security: require_admin on collection create and children routes | `senior-ai-system-developer` | `dev_complete` | `app/main.py`, `tests/test_collection_auth.py` |
| **TASK-8-02** | FEAT-018 | Session-pinned run start (no open-session switch) | `senior-ai-system-developer` | `dev_complete` | `app/runs.py`, `app/collection.py`, `app/main.py`, `tests/test_runs.py` |
| **TASK-8-03** | FEAT-018 | Strict score-only core (app/score_only.py) | `senior-ai-system-developer` | `dev_complete` | `app/score_only.py`, `scripts/score_only.py`, `app/pipeline.py`, `tests/test_score_only_core.py` |
| **TASK-8-04** | FEAT-018 | Bulk job runner in app/jobs.py with persisted job file | `senior-ai-system-developer` | `dev_complete` | `app/jobs.py`, `app/main.py`, `tests/test_bulk_runs_offline.py` |
| **TASK-8-05** | FEAT-018 | Bulk API: plan, start, cancel (admin only) | `senior-ai-system-developer` | `dev_complete` | `app/main.py`, `app/jobs.py`, `tests/test_bulk_runs_offline.py` |
| **TASK-8-06** | FEAT-018 | Dashboard UI: admin Bulk run panel | `senior-ai-system-developer` | `dev_complete` | `app/static/app.js`, `app/static/index.html`, `app/static/styles.css` |
| **TASK-8-07** | FEAT-018 | Docs and codemap | `senior-ai-system-developer` | `dev_complete` | `README.md`, `CLAUDE.md`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-8-01: Security: require_admin on collection create and children routes
- **Status:** `dev_complete`
- **Description:** POST /api/collections and POST /api/collections/{cid}/children in app/main.py have no auth dependency; add require_admin. Independent, ship first.

#### Acceptance Criteria
- [ ] Both routes return 401 without token and 403 for brand/tester; admin behaviour unchanged; refused requests create nothing under uploads/.

#### Test Requirements
- test_collection_create_and_children_require_admin (add module to conftest auto-auth exclusion).

**Dev Notes:** require_admin on both routes; tests/test_collection_auth.py; 64 collection/auth tests pass

---

### TASK-8-02: Session-pinned run start (no open-session switch)
- **Status:** `dev_complete`
- **Description:** Split runs._start_job / child creation into a variant taking an explicit session id and paths, run under config.pinned(paths); uses collection.add_run / ensure_for for completed runs; never calls dataset._activate. Records mode and started_by in the run record. On startup, mark orphaned status=running runs as partial.

#### Acceptance Criteria
- [ ] Starting a run for session X leaves the active session unchanged; run record has prompt_id, prompt_sha256, provider, model, mode, started_by; vision kept only when provider+model match; orphaned running runs become partial at startup; existing Start pipeline behaviour unchanged.

#### Test Requirements
- test_pinned_start_keeps_open_session; test_orphaned_running_run_marked_partial_on_startup; existing tests/test_runs.py stays green.

**Dev Notes:** runs.run_for_session (pinned, cancel/progress hooks), recover_orphans via lifespan; 11 new tests; commit ed09c74

---

### TASK-8-03: Strict score-only core (app/score_only.py)
- **Status:** `dev_complete`
- **Description:** Move scripts/score_only.py logic into app/score_only.py: for a session + (prompt P6.x, provider, model) require cached preprocess and same-model features.json (never call fetch/preprocess/analyse), build summary via pipeline.summary, score via pipeline.run_prompt/scoring.score (rule guard + injection guard, llm.py, no sampling params), append to uploads/_bulk/<job_id>/<session_id>/answers.jsonl {video_id, prompt_id, prompt_sha256, provider, model, model_verdict, final_verdict, score, reasons}. missing_features(session, provider, model) helper for the plan. Evaluation via evaluate.py against the session's locked ground truth; blank stays None. scripts/score_only.py becomes a thin wrapper.

#### Acceptance Criteria
- [ ] Zero vision/Whisper/ffmpeg calls; missing features raise a clear error listing videos before any model call; no session copies; answers record prompt id+sha/provider/model and both verdicts; P5 refused; blank metrics None and guard videos DEFER_TO_HUMAN with model verdict kept; scripts/score_only.py CLI output unchanged.

#### Test Requirements
- test_score_only_zero_vision_transcribe_calls; test_score_only_missing_features_lists_videos; test_score_only_writes_answers_jsonl_no_copies; test_blank_metrics_none_and_guard_defers; test_no_sampling_params_sent.

**Dev Notes:** app/score_only.py core, score_session/missing_features/evaluate_answers; scripts wrapper; 11 new tests; commit 0e84b99

---

### TASK-8-04: Bulk job runner in app/jobs.py with persisted job file
- **Status:** `dev_complete`
- **Description:** New job kind 'bulk' inside the existing one-job lock: walks selected sessions sequentially; full mode uses TASK-8-02 pinned start per session, score_only uses TASK-8-03. State persisted in uploads/_bulk/<job_id>/job.json (settings, per-session status, done (session,video) pairs); cancel flag checked between videos; ProviderUnavailable/VisionUnsupported stop the job, RateLimited marks partial and stops; on startup an orphaned running job becomes partial and resumable (rerun redoes only missing pairs). Expose bulk block in pipeline status.

#### Acceptance Criteria
- [ ] Second start while any job runs -> 409; cancel stops between videos; provider error -> partial, resume redoes only missing pairs; orphaned job partial on startup; status endpoint reports runs_total/runs_done/current session/per-session status.

#### Test Requirements
- test_concurrent_start_409; test_cancel_between_videos; test_provider_error_partial_then_resume_only_missing; test_orphaned_running_job_marked_partial_on_startup.

**Dev Notes:** bulk runner/API; commits 8e29497 (04), fa17d42 (05); 15 tests

---

### TASK-8-05: Bulk API: plan, start, cancel (admin only)
- **Status:** `dev_complete`
- **Description:** GET /api/bulk/plan (session_ids, prompt_id, provider, model, mode): no model call, writes nothing; returns calls estimate (sessions x videos x (vision unless reused + 1 scoring)), missing-features videos for score_only, disk estimate for full, confirm text, paid flag. POST /api/bulk {session_ids, prompt_id, provider, model, mode, confirm}: validation 422 (unknown/P5 prompt, unknown session, bad mode, unconfigured provider), 409 when busy / score_only missing features (listing videos) / paid provider without confirm (with preview). POST /api/bulk/cancel. DELETE /api/prompts/{id} returns 409 while a bulk job uses it. All require_admin.

#### Acceptance Criteria
- [ ] Non-admin 403, no token 401, refused requests write nothing; plan writes nothing and calls no model; 422/409 cases as described; claude_code and ollama need no confirm; full mode records a run per session with prompt sha/provider/model/mode and never reuses another model's cache; P5 files and locked ground truth byte-identical after a job.

#### Test Requirements
- test_bulk_non_admin_403_and_writes_nothing; test_bulk_unauthenticated_401; test_bulk_validation_422; test_paid_provider_requires_confirm; test_plan_writes_nothing_calls_no_model; test_full_mode_vision_per_video_and_run_record_fields; test_model_switch_never_reuses_other_model_cache; test_p5_and_ground_truth_bytes_unchanged; test_prompt_delete_409_while_bulk_uses_it.

**Dev Notes:** bulk runner/API; commits 8e29497 (04), fa17d42 (05); 15 tests

---

### TASK-8-06: Dashboard UI: admin Bulk run panel
- **Status:** `dev_complete`
- **Description:** Admin-only panel on the Dashboard: session multi-select, prompt picker from /api/prompts (P5 excluded), provider/model picker reusing renderLlmPicker, Full/Score-only toggle; Preview calls /api/bulk/plan and shows calls, missing videos, disk, confirm (typed confirm for paid providers); progress banner from pipeline status with Cancel; per-session results (score-only answers summary + evaluation) with 'not available' for missing values. Hidden for non-admins.

#### Acceptance Criteria
- [ ] Panel visible only to admins; start disabled until plan shows no blocking issue; missing values render 'not available', never 0; progress and Cancel work; open session unchanged after a job.

#### Test Requirements
- Live smoke on a separate port with a throwaway users file: plan + score-only bulk over 2 sessions with cached features, cancel mid-job, resume.

**Dev Notes:** Bulk run panel on collection Dashboard (any session selectable); commit d8c6af7; live smoke pending (no throwaway users/uploads env)

---

### TASK-8-07: Docs and codemap
- **Status:** `dev_complete`
- **Description:** README section for bulk runs (modes, storage, cost confirm, limits), CLAUDE.md pointer for app/score_only.py and uploads/_bulk/, regenerate documentation/CODEBASE_MAP.md.

#### Acceptance Criteria
- [ ] Docs describe both modes and limits; scripts/codemap.py --check exits 0; full offline suite green.

#### Test Requirements
- .venv/bin/python -m pytest -q tests; .venv/bin/python scripts/codemap.py --check.

**Dev Notes:** README bulk section (committed); CLAUDE.md pointer added but left uncommitted with the user's pending CLAUDE.md edits; codemap regenerated; 476 passed

---

## QA Verification Report

- **Verdict:** `PASS_WITH_ISSUES`
- **Pytest Summary:** 483 passed, 3 xfailed (3x clean, no flakes). All 11 FEAT-018 criteria met; live smoke on isolated port 8766 passed. Minor bug: dead API key (anthropic AuthenticationError 401) does not stop a bulk job (STOP_ERRORS app/score_only.py:27; xfail test_dead_key_401_stops_the_bulk_job). Obs: GET /api/pipeline/status open without token (pre-existing); UI not browser-tested.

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
