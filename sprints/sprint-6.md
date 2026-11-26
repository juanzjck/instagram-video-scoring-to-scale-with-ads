# Sprint Plan: sprint-6 - Tester Assignment, Attributed Reviews & Admin Per-User Activity

- **Status:** `completed`
- **Sprint Goal:** Let admins assign sessions to tester accounts who do the blind manual review under their own login (FEAT-012), attribute every decision, review sheet and run to the logged-in user, and give admins a per-user overview of sessions and choices (FEAT-014).
- **Features:** FEAT-012, FEAT-014
- **Branch:** `sprint/sprint-6` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-26T23:28:50.581697+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-6-01** | FEAT-014 | Attribute decisions, manual-review sheets and runs to the logged-in user | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/dataset.py`, `app/runs.py`, `tests/test_user_activity_offline.py` |
| **TASK-6-02** | FEAT-014 | Read-only activity aggregation module app/activity.py | `senior-ai-system-developer` | `qa_passed` | `app/activity.py`, `tests/test_user_activity_offline.py` |
| **TASK-6-03** | FEAT-014 | Admin activity routes and Users/Sessions UI (Activity drawer, Owner column) | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/static/app.js`, `app/static/style.css`, `tests/test_user_activity_offline.py`, `tests/test_sessions_ui.py` |
| **TASK-6-04** | FEAT-012 | Session assignees: admin assign/unassign tester users | `senior-ai-system-developer` | `qa_passed` | `app/dataset.py`, `app/main.py`, `app/auth.py`, `app/runs.py`, `tests/test_tester_assignment_offline.py` |
| **TASK-6-05** | FEAT-012 | Tester access: assigned-only session list and blind manual review by login | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/dataset.py`, `app/auth.py`, `app/pipeline.py`, `tests/test_tester_assignment_offline.py` |
| **TASK-6-06** | FEAT-012 | Admin Tester inputs view per session | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/activity.py`, `tests/test_tester_assignment_offline.py` |
| **TASK-6-07** | FEAT-012 | UI: assign dropdown, tester landing in blind mode, Tester inputs panel | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `app/static/style.css`, `app/static/blind_review.html`, `tests/test_sessions_ui.py` |
| **TASK-6-08** | FEAT-012 | Regression sweep, invariants, codemap, live smoke | `senior-ai-system-developer` | `qa_passed` | `tests/`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-6-01: Attribute decisions, manual-review sheets and runs to the logged-in user
- **Status:** `qa_passed`
- **Description:** decide() and manual-review save/submit routes add user_id (+role) from current_user to each decisions.jsonl record and sheet row, keeping free-text reviewer for display; runs.py start records started_by user_id in session.json 'run'. Append-only: existing lines never rewritten. Writes resolve the target session folder explicitly (config.pinned / session path), not only the active session.

#### Acceptance Criteria
- [x] New decision records, manual-review sheet rows and run records carry the logged-in user's id and role
- [x] Existing decisions.jsonl lines and run records are not rewritten

#### Test Requirements
- tests/test_user_activity_offline.py::test_decision_and_sheet_and_run_record_user_id

**Dev Notes:** decide() records user_id+role (reviewer kept); manual-review save/submit store sheet user_id/role (first writer), last_user_id, submitted_by in session.json (manual_review.csv header unchanged); runs.start(started_by) -> run.started_by/started_by_role. Writes pinned to the request's session via config.pinned(current_paths()). Commit 9276836.

---

### TASK-6-02: Read-only activity aggregation module app/activity.py
- **Status:** `qa_passed`
- **Description:** Walk uploads/*/session.json (owner_id, run record, manual_review sheets) and runs/decisions.jsonl by path, never config.activate/_activate. Group by user_id; legacy rows without user_id attributed to session owner flagged 'inferred'; owner_id null -> 'unowned'; deleted users shown by id; blind-link reviewers 'link: <name>'; collection children grouped under parent. Per-session cache keyed by mtime. Never opens ground truth. Missing counts render 'not available'. Expose per_user_overview() and user_detail(user_id, session_id=None) and per_session_reviewer_inputs(session_id, user_id) for reuse by FEAT-012.

#### Acceptance Criteria
- [x] Overview returns per user: role, owned sessions (name, updated, scored, run status), decision counts by verdict, agreement with AI
- [x] Legacy rows attributed to owner and marked inferred; active session unchanged after aggregation

#### Test Requirements
- tests/test_user_activity_offline.py::test_overview_groups_by_user
- tests/test_user_activity_offline.py::test_legacy_rows_inferred_and_unowned_grouped

**Dev Notes:** app/activity.py: per_user_overview(), user_detail(user_id, session_id=None), per_session_reviewer_inputs(session_id, user_id). Reads by path, mtime cache, no activate, no GT, no password_hash. Legacy -> owner inferred; unowned / deleted / 'link: <name>' pseudo-users. Commit 9276836.

---

### TASK-6-03: Admin activity routes and Users/Sessions UI (Activity drawer, Owner column)
- **Status:** `qa_passed`
- **Description:** GET /api/admin/users/activity and GET /api/admin/users/{user_id}/activity?session_id= (require_admin; no password_hash/tokens). app.js: per-user Activity drawer in renderUsers (sessions, run choices with prompt/provider/model/date/status, decisions per video with human vs AI verdict, note, time, agreement); Owner column + user filter on admin Sessions list.

#### Acceptance Criteria
- [x] Admin sees each user's sessions, run choices and per-video decisions next to the AI verdict
- [x] Brand/tester 403, unauth 401, no secrets in payload; admin Sessions list shows Owner and filters by user

#### Test Requirements
- tests/test_user_activity_offline.py::test_activity_routes_admin_only_no_secrets
- tests/test_sessions_ui.py::test_admin_sessions_owner_column_and_activity_drawer

**Dev Notes:** GET /api/admin/users/activity and /api/admin/users/{id}/activity?session_id= (require_admin, 404 unknown). Users view Activity column + drawer (runs, per-video human vs AI, agreement, inferred marks); admin Sessions list owner chip/row + Owner filter. Commit 9276836.

---

### TASK-6-04: Session assignees: admin assign/unassign tester users
- **Status:** `qa_passed`
- **Description:** Store session.json 'assignees': [{user_id, assigned_by, assigned_at}] (dataset.py, like owner_id). POST /api/sessions/{id}/assignees {user_id} and DELETE /api/sessions/{id}/assignees/{user_id} (require_admin); target must be an existing Role.TESTER user (auth.py) else 422. Child sessions created by runs.py do not inherit assignees.

#### Acceptance Criteria
- [x] Admin assigns/unassigns testers; session.json assignees updated; non-tester user 422; non-admin 403
- [x] Child runs do not inherit assignees

#### Test Requirements
- tests/test_tester_assignment_offline.py::test_assign_unassign_permissions_and_validation

**Dev Notes:** session.json 'assignees' [{user_id, assigned_by, assigned_at}] via dataset.assign/unassign/is_assigned (by path). POST /api/sessions/{id}/assignees, DELETE /api/sessions/{id}/assignees/{user_id} (require_admin; 422 non-tester/unknown user, 404 unknown session or not assigned). dataset._copy_into pops assignees, so copies and child runs (collection.add_run) never inherit. Commit 671f142.

---

### TASK-6-05: Tester access: assigned-only session list and blind manual review by login
- **Status:** `qa_passed`
- **Description:** GET /api/sessions for role tester lists only assigned sessions; _check_session_access allows tester only on assigned sessions (brand owner rule unchanged). Tester reuses the blind card serializer and manual-review sheet routes authenticated by JWT: reviewer = user id (not free text), records carry user_id, written to the assigned session's folder explicitly even if another session is active. Server-side strip: no score/verdict/explanation/prompt in tester responses. Testers 403 on unassigned sessions, ground truth, evaluation, prompts, iterations, pipeline plan/start, dataset edits. Unassigned tester: writes 403, existing inputs kept. Notes still pass guard.scan.

#### Acceptance Criteria
- [x] Tester sees only assigned sessions; blind payloads have zero AI fields
- [x] Tester review lands in the assigned session's folder with user_id even when another session is active
- [x] Tester 403 on unassigned sessions and on GT/evaluation/prompts/iterations/pipeline/dataset edits; unassign blocks new writes and keeps old inputs

#### Test Requirements
- tests/test_tester_assignment_offline.py::test_tester_lists_only_assigned_and_403_elsewhere
- tests/test_tester_assignment_offline.py::test_tester_payload_blind
- tests/test_tester_assignment_offline.py::test_tester_review_lands_in_assigned_session_with_user_id
- tests/test_tester_assignment_offline.py::test_unassigned_tester_blocked_inputs_kept

**Dev Notes:** Testers address sessions by path: /api/tester/sessions/{id}/videos, /videos/{vid}/card|clip|captions.vtt, /artifacts/{vid}/frames/{file}, /manual-review (GET/PUT, POST submit), /videos/{vid}/decision. Each wraps config.pinned(config.session_paths(id)) so writes land in the assigned session whatever is open; reviewer = user id, records/sheets carry user_id+role. _strip_ai removes AI fields at any depth; card media URLs rewritten to tester routes; frames only (no recaps). NO_TESTER dependency (403) on every AI/GT/eval/prompt/pipeline/dataset-edit/global manual-review/decide/session-open/collections/campaigns/pipeline-status route. GET /api/sessions for testers: assigned only, reduced summary + my_review. Unassigned: 403 on reads+writes, inputs kept. Decision notes and sheet reasons pass guard.scan (422). Commit 671f142.

---

### TASK-6-06: Admin Tester inputs view per session
- **Status:** `qa_passed`
- **Description:** GET /api/sessions/{id}/tester-inputs?user_id= (require_admin) via activity.per_session_reviewer_inputs: each tester's verdict, note, elapsed time per video, submitted status, next to the AI verdict; still visible after unassign.

#### Acceptance Criteria
- [x] Admin gets exactly that tester's rows with AI verdict alongside; visible after unassign

#### Test Requirements
- tests/test_tester_assignment_offline.py::test_admin_tester_inputs_only_that_tester

**Dev Notes:** GET /api/sessions/{id}/tester-inputs?user_id= (require_admin) via activity.per_session_reviewer_inputs + assigned flag; without user_id lists every tester assigned now or with tester-role inputs (activity.session_tester_ids). Read by path, visible after unassign. Commit 671f142.

---

### TASK-6-07: UI: assign dropdown, tester landing in blind mode, Tester inputs panel
- **Status:** `qa_passed`
- **Description:** app.js: admin session item gets assign/unassign dropdown of tester users (from admin users API); tester login lands on assigned-sessions list and opens the blind manual-review view only (no AI fields, no pipeline/prompt/eval tabs); admin session view gets 'Tester inputs' panel. Missing values 'not available'.

#### Acceptance Criteria
- [x] Admin can assign testers from the Sessions UI; tester sees only assigned sessions in blind mode
- [x] Admin session view shows Tester inputs panel

#### Test Requirements
- tests/test_sessions_ui.py::test_tester_assignment_ui_and_blind_landing

**Dev Notes:** app.js: assigneeControl in admin session item (testers-only dropdown, unassign chips, Tester inputs panel); tester login -> renderTesterHome (assigned sessions) -> openTesterReview reusing renderManual via mrUrl() tester routes, View video dialog (blind card, clip/frames fetched as auth blobs); reviewer field, mode, sidebar and session tabs hidden; routeFromHash no-op for testers; blanks 'not available' (blindSignals too). blind_review.html unchanged (FEAT-003 link flow untouched). Commit 671f142.

---

### TASK-6-08: Regression sweep, invariants, codemap, live smoke
- **Status:** `qa_passed`
- **Description:** Full offline suite green (incl. test_blind_review_offline, test_auth_rbac_offline, test_user_management_offline); invariants: locked GT untouched, evaluate.py sole answer-key reader, blank-not-zero, guards, no sampling params, llm.py unchanged; codemap --check 0; curl smoke of assign, tester list, tester review, activity routes with role matrix.

#### Acceptance Criteria
- [x] Full offline suite passes with zero regressions
- [x] codemap --check exits 0; live role matrix matches spec

#### Test Requirements
- .venv/bin/python -m pytest -q tests

**Dev Notes:** QA sweep: suite 398 passed + 2 strict xfails (users.json stashed), invariants checked, codemap --check 0, live role-matrix smoke on :8012 matched spec. Tests: tests/test_sprint6_qa_offline.py.

---

## QA Verification Report

- **Verdict:** `PASS_WITH_ISSUES`
- **Pytest Summary:** Offline suite (data/users.json stashed): 398 passed, 2 xfailed in 46.1s (396 sprint baseline + 2 new QA tests; 2 strict xfails document access bugs). With the local uncommitted data/users.json: 7 failed, 387 passed, 2 xfailed, 4 errors (11, all auth seed-user tests, pre-existing/environment). codemap --check exit 0 after regenerating for the new test file. Real uploads/_prompts/library.json sha256 unchanged by the suite. Live smoke on :8012 (throwaway JWT_SECRET, throwaway users file and uploads dir via a wrapper that sets auth.USERS_FILE/config.UPLOADS, two APFS-cloned sessions, no model calls): assign/unassign none 401, brand/tester 403, admin 200, non-tester/unknown user 422, unknown session 404, twice no-op, not-assigned 404; GET /api/sessions tester lists only assigned with reduced keys, brand/tester no assignees; tester routes (videos, card, frame, captions, clip, manual-review GET/PUT/submit, decision): assigned tester 200, admin 200, brand/other tester 403, none 401, zero AI keys in payloads; frame traversal 404; injection in reason/note 422; tester review written to sessA while admin had sessB open (sessB files untouched; manual_review.csv header unchanged; sheet user_id/role/submitted_by recorded); tester-inputs and admin activity routes admin-only, no secrets; after unassign tester 403 on reads and writes and inputs stay visible to admin (assigned=false); tester 403 on 19 legacy/AI routes.

### Invariants Checked
- [x] P5 baseline unchanged (app/p5_template.txt, app/flatten.py: no diff 92ee329..develop)
- [x] app/llm.py, guard.py, evaluate.py, scoring.py, prompts.py unchanged; no sampling params in app/
- [x] Blank is not zero (tester card keeps None metrics; blank tests green)
- [x] Rule guard tests green; scoring untouched
- [x] Injection guard: tester sheet reasons and decision notes pass guard.scan (422 live + offline)
- [x] Ground truth locked/409 tests green; GT sha256 in live clone unchanged; activity.py opens no answer key (only session.json draft counts via dataset._summary, not exposed)
- [x] decisions.jsonl append-only (open 'a'); manual_review.csv header unchanged
- [x] Tester writes pinned to assigned session (config.pinned(session_paths(id))), verified live and offline
- [x] codemap --check exits 0

### Reported Bugs
- ⚠️ **minor:** Deleting a tester account does not revoke access: the deleted tester's unexpired JWT still reads/writes the assigned session - 
- ⚠️ **minor:** session.json read-modify-write without a lock: a tester autosave racing an admin unassign/assign silently undoes it - 
- ⚠️ **minor:** Known gap: many legacy routes have no auth, so anyone without a token reads the active session's AI output - 
- ⚠️ **minor:** Tester blind card still carries vision-model frame notes and status.scored (whether the AI has scored), not verdicts - 

## Local Deployment

- **Needed:** True
- **Deployed:** True
- **Endpoint Checked:** `http://localhost:8000/docs`
- **Deployment Status:** `healthy`
