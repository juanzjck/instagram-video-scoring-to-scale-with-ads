# Sprint Plan: sprint-10 - Resume and bulk hardening: stale jobs, paid key check, isolated tests

- **Status:** `completed`
- **Sprint Goal:** No paid duplicate work from stale stopped bulk jobs, a dead API key refused before any paid bulk start, and an offline suite that never writes to the real uploads/.
- **Features:** BUG-004, BUG-005, TEST-001
- **Branch:** `sprint/sprint-10` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-28T19:16:57.540158+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-10-01** | BUG-004 | Reconcile stopped bulk jobs with their target run records | `senior-ai-system-developer` | `dev_complete` | `app/jobs.py`, `tests/test_resume_qa_sprint9.py`, `tests/test_bulk_reconcile.py` |
| **TASK-10-02** | BUG-005 | API key check on new paid bulk start | `senior-ai-system-developer` | `dev_complete` | `app/main.py`, `tests/test_bulk_start_key_check.py` |
| **TASK-10-03** | TEST-001 | Isolate tests from the real uploads/ | `senior-ai-system-developer` | `dev_complete` | `tests/conftest.py`, `tests/test_admin_session_parity_offline.py`, `tests/test_blind_review_offline.py`, `tests/test_normal_user_pipeline_offline.py` |

## Task Details & Acceptance Criteria

### TASK-10-01: Reconcile stopped bulk jobs with their target run records
- **Status:** `dev_complete`
- **Description:** In app/jobs.py, a bulk session whose target session's run record is done (finished by any job: admin run resume, Start pipeline, another bulk) counts as done. Reconcile in stopped() (:462), bulk_resume_plan (:392, todo :414) and resume_bulk; persist the reconciled session status to job.json; a job with every session reconciled becomes done and drops off /api/admin/stopped. run_resume_plan (:366): a run whose run.job_id points to a partial bulk job resumes normally and the bulk job reconciles afterwards (no double listing). Score-only sessions reconcile only from their own answers.jsonl (unchanged). Never touch vision/score caches.

#### Acceptance Criteria
- [ ] Job whose target run was finished elsewhere: not listed in /api/admin/stopped (or listed done), resume plan 0 calls with blocking complete, resume makes zero model calls and creates no child; jobs with a still-partial target behave as today.

#### Test Requirements
- Flip tests/test_resume_qa_sprint9.py::test_stale_bulk_job_after_its_run_was_resumed_elsewhere from strict xfail to pass; test_partial_bulk_job_still_listed_when_target_run_partial; test_reconciled_status_persisted_in_job_json.

**Dev Notes:** _finished_for/_reconcile in stopped, bulk_resume_plan, resume_bulk; run_at_start recorded; commit 82b2b44; sprint9 xfail now passes

---

### TASK-10-02: API key check on new paid bulk start
- **Status:** `dev_complete`
- **Description:** In POST /api/bulk (app/main.py:~1343) call llm.check_key(provider, model) after the confirm gate and before jobs.start_bulk, returning the same 422 {code:key_rejected, message, preview} shape as _resume_gate (:~1406). GET /api/bulk/plan stays free of key calls.

#### Acceptance Criteria
- [ ] Dead key on a paid bulk start -> 422 key_rejected, nothing under uploads/_bulk, zero messages.create calls; claude_code/ollama unchanged; good key starts as today; plan makes no key call.

#### Test Requirements
- test_bulk_start_paid_dead_key_422_before_slot; test_bulk_start_claude_code_no_key_check; test_bulk_plan_makes_no_key_call.

**Dev Notes:** _key_gate shared by start and resume; commit 7fbcc0b; 4 tests

---

### TASK-10-03: Isolate tests from the real uploads/
- **Status:** `dev_complete`
- **Description:** Move tests/test_admin_session_parity_offline.py, tests/test_blind_review_offline.py and tests/test_normal_user_pipeline_offline.py onto the tmp uploads fixture pattern (monkeypatch config.UPLOADS and derived paths, like tests/test_runs.py / tests/test_bulk_runs_offline.py), keeping their assertions. Add a session-scoped autouse guard in tests/conftest.py that snapshots the real uploads/ (names + mtimes, cheap) and fails the session if anything under it was created, changed or removed during the run. Never read data/users.json.

#### Acceptance Criteria
- [ ] Full suite leaves real uploads/ unchanged and creates nothing there during the run (verified by the guard and an external directory poll); the three files pass on tmp uploads with the same assertions; suite green 3x.

#### Test Requirements
- .venv/bin/python -m pytest -q tests three times; guard self-check (a deliberate write to real uploads/ in a throwaway test fails the guard, then removed).

**Dev Notes:** autouse tmp uploads + audit-hook write blocker in conftest; report_runs own fixtures; commit 0554e42; 545 passed 3x

---

## QA Verification Report

- **Verdict:** `PASS_WITH_ISSUES`
- **Pytest Summary:** 563 passed, 3 xfailed (3x clean); real uploads/ poll: no changes. BUG-004/BUG-005/TEST-001 criteria all met; isolated smoke on 8767 passed. Minor pre-existing: same stopped session listed twice when a run_resume job stops again (jobs.stopped app/jobs.py:554; xfail in tests/test_qa_sprint10.py). Obs: legacy same-second fallback (jobs.py:401), transient stale job.json write race, test_recap_offline.py:26 reads real _prompts.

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
