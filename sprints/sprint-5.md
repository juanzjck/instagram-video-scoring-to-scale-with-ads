# Sprint Plan: sprint-5 - Session-Pinned Jobs, Brand Prompt Visibility & Admin-Controlled Model Governance

- **Status:** `completed`
- **Sprint Goal:** Let users open any session while a pipeline runs without redirecting the job's writes (BUG-001), make brands see and run the admin-chosen production prompt (BUG-002), and centralize LLM provider/model/execution-target control under admin with a minimal brand Run UI (FEAT-006).
- **Features:** BUG-001, BUG-002, FEAT-006
- **Branch:** `sprint/sprint-5` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-26T22:11:50.060343+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-5-01** | BUG-001 | Pin pipeline/iteration jobs to their starting session | `senior-ai-system-developer` | `qa_passed` | `app/jobs.py`, `app/pipeline.py`, `app/ingest.py`, `app/config.py`, `app/dataset.py`, `app/runs.py`, `tests/test_session_pinning_offline.py` |
| **TASK-5-02** | BUG-001 | Allow opening sessions while a job runs; keep mutating routes locked | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `tests/test_session_pinning_offline.py` |
| **TASK-5-03** | BUG-001 | UI: session list clickable during a run, running banner and live progress | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `app/static/style.css`, `tests/test_sessions_ui.py` |
| **TASK-5-04** | BUG-002 | Isolate prompt library in tests and add brand-safe effective-prompt endpoint | `senior-ai-system-developer` | `qa_passed` | `tests/conftest.py`, `app/prompt_versions.py`, `app/main.py`, `tests/test_mandated_prompt_offline.py` |
| **TASK-5-05** | BUG-002 | Non-admin runs resolve production prompt unless admin adoption logged | `senior-ai-system-developer` | `qa_passed` | `app/prompt_versions.py`, `app/runs.py`, `app/main.py`, `tests/test_mandated_prompt_offline.py` |
| **TASK-5-06** | FEAT-006 | Admin-only LLM config and read-only GET /api/llm/status with execution mode | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/config.py`, `tests/test_model_governance_offline.py` |
| **TASK-5-07** | FEAT-006 | Brand minimalist Run UI: model + prompt badge and Run Pipeline only | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `app/static/index.html`, `app/static/style.css`, `tests/test_sessions_ui.py` |
| **TASK-5-08** | FEAT-006 | Regression sweep, invariant check, codemap refresh | `senior-ai-system-developer` | `qa_passed` | `tests/`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-5-01: Pin pipeline/iteration jobs to their starting session
- **Status:** `qa_passed`
- **Description:** At jobs.start capture session_id + resolved DATA/RUNS folders; record _state['session_id']. Job thread (pipeline.process, ingest.load_inputs, runs.py run record, iteration freeze, on_finish) resolves paths from the pinned folder, not mutable config globals. Key ingest.load_inputs cache by folder. jobs.reset() stays a no-op while a job of another session runs.

#### Acceptance Criteria
- [x] Switching the active session mid-run never changes where the running job writes: score caches, run record and iteration freeze land in the job's session
- [x] ingest.load_inputs cache is keyed by folder; no cross-session cache bleed

#### Test Requirements
- tests/test_session_pinning_offline.py::test_job_writes_stay_in_pinned_session (fake pipeline.process blocks on Event on A, activate B, release, assert files only under uploads/A/runs)

**Dev Notes:** config session paths are module properties with a thread-local pin (current_paths/pinned); jobs.start captures paths, job thread + on_finish run pinned; status.session_id; ingest.load_inputs cached per folder (_load_inputs(folder), load_inputs.cache_clear kept). runs.py/iterations.py unchanged: they already write via captured sid/folder, now also pinned. Tests: test_job_writes_stay_in_pinned_session, test_iteration_freeze_stays_in_pinned_session (both fail without the pin).

---

### TASK-5-02: Allow opening sessions while a job runs; keep mutating routes locked
- **Status:** `qa_passed`
- **Description:** Remove _not_while_running() from POST /api/sessions/{id}/open only. Keep 409 on regenerate/upload/copy/delete/adopt/pipeline start. Keep JWT owner/admin access check. Expose running job's session_id in GET /api/pipeline status.

#### Acceptance Criteria
- [x] POST /api/sessions/{id}/open returns 200 while jobs.running (fails with 409 before fix)
- [x] Mutating routes still return 409 while running; brand opening a non-owned session still 403

#### Test Requirements
- tests/test_session_pinning_offline.py::test_open_while_running_200
- tests/test_session_pinning_offline.py::test_mutating_routes_409_while_running

**Dev Notes:** Removed _not_while_running() from POST /api/sessions/{id}/open only; owner check kept (test_open_while_running_still_checks_owner, 403); GET /api/pipeline/status carries session_id. Tests: test_open_while_running_200, test_mutating_routes_409_while_running (dataset create/reset, copy, delete, adopt, PUT llm, pipeline start).

---

### TASK-5-03: UI: session list clickable during a run, running banner and live progress
- **Status:** `qa_passed`
- **Description:** app.js: session items not disabled while state.job.running; openSession tolerates flushDraft/PUT /api/session refusal. Inside a non-running session show 'pipeline running in <session>' banner with mutating buttons disabled; inside the running session show live done/total and per-video state.

#### Acceptance Criteria
- [x] Clicking any session during a run opens it with no 'pipeline is running' error
- [x] Running session shows live progress; other sessions show banner and disabled mutating buttons

#### Test Requirements
- tests/test_sessions_ui.py::test_sessions_clickable_while_running

**Dev Notes:** app.js: jobIsHere/jobElsewhere helpers; videoStatus/jobLine ignore another session's job; updateJobBanner (prepended to main, re-added by poll) shows 'Pipeline running in <session>' or live done/total here; openSession tolerates refused flushDraft and drops the previous unsaved draft; copy/delete/generate/new-campaign disabled while running, re-enabled on finish. style.css .banner.job-running. Test: test_sessions_clickable_while_running (node-executed).

---

### TASK-5-04: Isolate prompt library in tests and add brand-safe effective-prompt endpoint
- **Status:** `qa_passed`
- **Description:** conftest: point prompt library (uploads/_prompts/library.json) at a tmp path so the suite never mutates the real one. Add GET /api/prompts/effective returning {effective_prompt_id, source: session|production, production_prompt_id} for the open session, ids only, no prompt text; any authenticated role. GET /api/prompts stays admin-only.

#### Acceptance Criteria
- [x] Suite run leaves sha256 of real library.json unchanged
- [x] Brand gets effective prompt id without prompt text; brand still 403 on GET /api/prompts

#### Test Requirements
- tests/test_mandated_prompt_offline.py::test_brand_effective_prompt_endpoint
- tests/test_mandated_prompt_offline.py::test_suite_does_not_touch_real_library

**Dev Notes:** conftest isolate_prompt_library: pv._lib_path -> per-test temp library (empty, migrated, production P6) while config.UPLOADS is the real folder; tests that move UPLOADS keep their own. GET /api/prompts/effective (any authenticated role, session-owner check, declared before /api/prompts/{id}) -> pv.effective(): {effective_prompt_id, source, production_prompt_id}, ids only. Tests: test_brand_effective_prompt_endpoint, test_suite_does_not_touch_real_library (commit 52e2e58).

---

### TASK-5-05: Non-admin runs resolve production prompt unless admin adoption logged
- **Status:** `qa_passed`
- **Description:** active_in()/run prompt resolution for non-admin scoring (main.py) and runs.plan: use system_default() unless session adoptions log is non-empty; creation-time seed no longer pins. Existing run records and score caches untouched; completed run with different prompt follows child-session rules. P5 still not settable as production.

#### Acceptance Criteria
- [x] Session seeded with P6, admin sets production P6.4: brand /api/pipeline/plan reports P6.4 and start scores with it
- [x] Admin-adopted session keeps its adopted version (source=session); prior run records unchanged

#### Test Requirements
- tests/test_mandated_prompt_offline.py::test_seeded_session_follows_new_production
- tests/test_mandated_prompt_offline.py::test_admin_adoption_wins_over_production

**Dev Notes:** pv.active_in(): a session's prompts.active counts only when its adoptions log is non-empty (pv._adopted); else system_default(). Applied globally so admin and brand see the same effective id (listing.active, plan, start, process, export, evaluate). Brand views (/api/videos, card) now show runs.view_prompt() or active, like admin, so a completed run's answers stay visible. Run records/caches/session.json not rewritten. Tests: test_seeded_session_follows_new_production, test_admin_adoption_wins_over_production (commit 52e2e58).

---

### TASK-5-06: Admin-only LLM config and read-only GET /api/llm/status with execution mode
- **Status:** `qa_passed`
- **Description:** Protect PUT /api/llm with require_admin (brand/tester 403). Add GET /api/llm/status (any authenticated role): provider, model, execution_mode (cloud_api: anthropic/openai/gemini; local_machine: ollama/openai_compatible local/claude_code), no keys or base URLs. Brand-triggered runs use admin-configured provider/model. app/llm.py unchanged.

#### Acceptance Criteria
- [x] Admin PUT /api/llm succeeds; brand PUT /api/llm returns 403
- [x] GET /api/llm/status returns model + execution_mode with no secrets; brand run plan uses admin-configured model

#### Test Requirements
- tests/test_model_governance_offline.py::test_put_llm_admin_only
- tests/test_model_governance_offline.py::test_llm_status_readonly
- tests/test_model_governance_offline.py::test_brand_run_uses_admin_model

**Dev Notes:** PUT /api/llm, GET /api/llm and GET /api/llm/models require_admin (409-while-running kept). New GET /api/llm/status (any role, session-owner checked): provider, model, execution_mode via config.execution_mode; openai_compatible is local_machine only for localhost/127.0.0.1/::1, otherwise cloud_api. LLM choice stays per session (session.json llm, else env default), only writable via admin PUT /api/llm. plan/start 403 on non-admin prompt_id. Tests: tests/test_model_governance_offline.py (4).

---

### TASK-5-07: Brand minimalist Run UI: model + prompt badge and Run Pipeline only
- **Status:** `qa_passed`
- **Description:** For brand role, hide LLM accordion, provider radios, base URL, prompt selector and iterations; render read-only badge 'Model: <model> · Cloud API|Local · Prompt: <effective id>' from /api/llm/status + /api/prompts/effective, plus primary Run Pipeline button. Remove hardcoded 'Active (P6)' fallback; admin view unchanged.

#### Acceptance Criteria
- [x] Brand Dataset/Run section shows only badge + Run Pipeline; no provider/prompt inputs rendered
- [x] Badge shows admin-chosen production prompt id, never hardcoded P6

#### Test Requirements
- tests/test_sessions_ui.py::test_brand_run_section_minimal

**Dev Notes:** Brand Run section = brandRunSection(): read-only badge (Model · Cloud API|Local machine · Prompt from /api/llm/status + /api/prompts/effective) + Run Pipeline; no LLM picker, prompt selector, re-run checkbox; /api/prompts and /api/llm not fetched for brands. Admin prompt selector label uses effective_prompt_id (no P6 fallback). Test: tests/test_sessions_ui.py::test_brand_run_section_minimal.

---

### TASK-5-08: Regression sweep, invariant check, codemap refresh
- **Status:** `qa_passed`
- **Description:** Full offline suite green; verify invariants (locked GT untouched, evaluate.py sole answer-key reader, blank-not-zero, rule/injection guards, no sampling params). Regenerate documentation/CODEBASE_MAP.md via scripts/codemap.py; --check passes. Live smoke on :8000 with curl for open-while-running, effective prompt, llm status.

#### Acceptance Criteria
- [x] Full offline pytest suite passes with zero regressions
- [x] scripts/codemap.py --check exits 0

#### Test Requirements
- ../.venv/bin/python -m pytest -q tests

---

## QA Verification Report

- **Verdict:** `PASS_WITH_ISSUES`
- **Pytest Summary:** Offline suite (data/users.json stashed): 378 passed, 2 xfailed in 51.8s (372 sprint baseline + 6 new QA tests; 2 strict xfails document pre-existing access bugs). With the local uncommitted data/users.json: 7 failed, 367 passed, 2 xfailed, 4 errors - all in auth seed-user tests (pre-existing, environment). codemap --check exit 0. Real uploads/_prompts/library.json sha256 unchanged by suite. Live smoke on :8011 (throwaway JWT secret, local fake openai_compatible + stalled local clip server, no paid calls): role matrix for /api/llm*, /api/prompts*, plan as specified; open-while-running 200 (owner 403 kept), mutating routes 409, job status session_id stays on job session, in-flight download written only in the job's session.

### Invariants Checked
- [x] P5 baseline unchanged (app/p5_template.txt, app/flatten.py: no diff since 794806f)
- [x] app/llm.py unchanged; no sampling params in app/
- [x] Blank is not zero (blank tests green)
- [x] Rule guard active (< 48h, reach < 1k, missing core metric) - test_rule_guard_overrides_the_model, non-Anthropic guard test green
- [x] Injection guard tests green; guard.py unchanged
- [x] Ground truth locked (SHA-256) / 409 tests green; no answer-key reader added by the sprint
- [x] Real prompt library sha256 unchanged by the suite
- [x] Job pinned to its session (offline tests + live check)
- [x] codemap --check exits 0

### Reported Bugs
- ⚠️ **major:** POST /api/pipeline/start has no session-owner check: a brand can start a paid run in another brand's open session - 
- ⚠️ **minor:** GET /api/pipeline/plan has no session-owner check (another brand reads provider/model/video count) - 
- ⚠️ **minor:** Admin-only prompt_id on plan/start is bypassable without a token (optional auth treats anonymous as allowed) - 

## Local Deployment

- **Needed:** True
- **Deployed:** True
- **Endpoint Checked:** `http://localhost:8000/docs`
- **Deployment Status:** `healthy`
