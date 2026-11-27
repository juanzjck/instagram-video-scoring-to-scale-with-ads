# Sprint Plan: sprint-7 - Recoverable Deletes: Collection Delete, Bulk Run Delete & Admin Trash

- **Status:** `completed`
- **Sprint Goal:** Make every user delete recoverable via one trash helper: admins delete a whole collection (FEAT-015) or selected runs of one collection with a recorded reason (FEAT-016), and restore or purge anything from an admin Trash screen (FEAT-017), without ever breaking locked ground truth or evaluation audit trails.
- **Features:** FEAT-015, FEAT-016, FEAT-017
- **Branch:** `sprint/sprint-7` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-27T00:36:47.811899+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-7-01** | FEAT-017 | Trash core: app/trash.py, soft single-session delete, parent pruning | `senior-ai-system-developer` | `qa_passed` | `app/trash.py`, `app/dataset.py`, `app/collection.py`, `app/runs.py`, `app/main.py`, `tests/test_trash_restore_offline.py` |
| **TASK-7-02** | FEAT-015 | Delete whole collection: preview + DELETE route via trash | `senior-ai-system-developer` | `qa_passed` | `app/collection.py`, `app/main.py`, `tests/test_collection_delete_permissions_offline.py` |
| **TASK-7-03** | FEAT-016 | Bulk-delete selected runs: preview, reason, removed_runs record | `senior-ai-system-developer` | `qa_passed` | `app/collection.py`, `app/main.py`, `tests/test_collection_bulk_delete_offline.py` |
| **TASK-7-04** | FEAT-017 | Trash restore and purge + admin trash routes | `senior-ai-system-developer` | `qa_passed` | `app/trash.py`, `app/collection.py`, `app/main.py`, `tests/test_trash_restore_offline.py` |
| **TASK-7-05** | FEAT-016 | UI: delete collection and bulk-delete runs | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `app/static/style.css`, `tests/test_sessions_ui.py` |
| **TASK-7-06** | FEAT-017 | UI: admin Trash screen | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `app/static/index.html`, `app/static/style.css`, `tests/test_sessions_ui.py` |
| **TASK-7-07** | FEAT-017 | Regression sweep, invariants, codemap, live smoke | `senior-ai-system-developer` | `qa_passed` | `tests/`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-7-01: Trash core: app/trash.py, soft single-session delete, parent pruning
- **Status:** `qa_passed`
- **Description:** New app/trash.py with one lock: trash(kind, ids, cid, by, reason) -> entry, entries(), entry(eid). Layout uploads/_trash/<ts>-<sid|cid>/ with manifest.json {eid, kind, deleted_by, deleted_at, reason, cid, collection_snapshot, items[{id, name, owner_id, collection{id,index}, restored_at}], restored_at}, sessions/<sid>/, collection/<cid>/; uploads/_trash/deletions.jsonl audit. Move via os.rename only; validate ids (DATASET_ID_RE + resolved parent), eid strict regex. dataset.delete_session (rmtree today) -> trash kind=session (admin and brand owner deletes); internal undo paths (collection.remove_run, discard_if_empty) keep hard delete via private dataset._rmtree_session. Close open session if trashed. collection.forget(cid, sid) prunes children/source refs on single delete; runs.py/_siblings and collection.ensure_for tolerate a missing parent (no KeyError). Update existing tests that expect the folder gone after DELETE.

#### Acceptance Criteria
- [x] DELETE /api/sessions/{id} (admin or owning brand) moves the folder to uploads/_trash/<ts>-<id>/ with manifest + audit line; session gone from /api/sessions; nothing rmtree'd
- [x] Single delete of a collection run prunes it from the parent's children; an orphan collection marker no longer crashes plan/start

#### Test Requirements
- tests/test_trash_restore_offline.py::test_single_delete_moves_to_trash_not_rmtree
- tests/test_trash_restore_offline.py::test_brand_owner_delete_still_200_and_soft
- tests/test_trash_restore_offline.py::test_single_child_delete_prunes_parent_and_plan_survives_orphan

**Dev Notes:** app/trash.py: trash(kind, ids, cid, by, reason, on_moved) -> manifest, entries(), entry(eid), audit(); EID_RE; _lock RLock. Layout uploads/_trash/<ts>-<sid|cid>/manifest.json + sessions/<sid>/ + collection/<cid>/, deletions.jsonl. Items record id, name, owner_id, collection{id,name,index,position}, path, restored_at/by; collection_snapshot {id,name,source,source_is_run,created_at,children,next_index} whenever cid known. dataset.delete_session(sid, by, reason) soft; _rmtree_session for collection.remove_run. collection.live_mark + forget (prunes children, source_is_run off for run 001 + source_removed, appends removed_runs via='single'). runs._siblings/collection_next and ensure_for treat orphan markers as no collection (ensure_for keeps former_collection). Single delete also 409 if parent's collection test running. Tests: tests/test_trash_restore_offline.py (3), parity test updated to expect trash.

---

### TASK-7-02: Delete whole collection: preview + DELETE route via trash
- **Status:** `qa_passed`
- **Description:** collection.delete(cid, by): members = run_ids(rec) (auto parent includes run 001; explicit parent keeps its source); trash kind=collection moving collection folder + members; partial failure keeps survivors in children so retry completes; hold collection._eval_lock. Routes require_admin: GET /api/collections/{cid}/delete-preview (members with name, owner, assignees, locked GT, decision/iteration counts, open-now, running; source deleted or kept) and DELETE /api/collections/{cid} {confirm_name}. 409 while a job runs (_not_while_running) or a collection test runs (test_summary.json). 422 wrong confirm_name; 404 unknown/malformed cid.

#### Acceptance Criteria
- [x] Admin deletes a collection after preview + typed name; parent and members leave /api/sessions and /api/collections and sit in one trash entry
- [x] Auto parent moves run 001; explicit parent keeps its source untouched; brand/tester 403, unauth 401, 409 while running, 422 wrong name, 404 bad cid; nothing moved on refusal

#### Test Requirements
- tests/test_collection_delete_permissions_offline.py::test_admin_deletes_parent_and_all_children
- tests/test_collection_delete_permissions_offline.py::test_auto_parent_moves_source_run_001
- tests/test_collection_delete_permissions_offline.py::test_manual_parent_keeps_original_source
- tests/test_collection_delete_permissions_offline.py::test_preview_lists_targets_and_changes_nothing
- tests/test_collection_delete_permissions_offline.py::test_permissions_conflicts_and_bad_ids
- tests/test_collection_delete_permissions_offline.py::test_partial_failure_reports_and_is_retryable

**Dev Notes:** collection.delete(cid, by) under _eval_lock: members = children then source when source_is_run; collection folder moves last only if all members moved; on failure the live record keeps only still-present unmoved children, retry makes a second entry. delete_preview(cid). Routes require_admin: GET /api/collections/{cid}/delete-preview, DELETE /api/collections/{cid} {confirm_name} -> {trash_eid, kind, moved, failed, collection_moved, complete, closed_open_session}; order 404 -> 409 (job / test_summary running) -> 422. Tests: tests/test_collection_delete_permissions_offline.py (6).

---

### TASK-7-03: Bulk-delete selected runs: preview, reason, removed_runs record
- **Status:** `qa_passed`
- **Description:** collection.delete_runs(cid, ids, by, reason): ids deduped, all must be in run_ids(rec) else 422 for whole request; empty 422; cap MAX_CHILDREN; run 001 of auto parent refused 422 'delete the whole collection instead'. Trash kind=runs; remove each moved id from children and _write after every move; rec.removed_runs[] {session_id, name, index, by, at, reason, trash_eid}; run numbers keep gaps. Routes require_admin: POST /api/collections/{cid}/runs/delete-preview {ids} and POST /api/collections/{cid}/runs/delete {ids, confirm:'delete N runs', reason}. 409 while job/collection test runs. Collection view and collection evaluation include removed_count and removed_runs (reasons).

#### Acceptance Criteria
- [x] Only selected runs move to trash and leave children; parent stays; other sessions sha256-identical
- [x] Outside ids, empty list, wrong confirm, missing reason -> 422 nothing moved; run 001 of auto parent refused
- [x] removed_runs records who/when/reason/trash entry; collection evaluation recomputes from remaining runs and reports removed count

#### Test Requirements
- tests/test_collection_bulk_delete_offline.py::test_admin_deletes_selected_runs_only_sha256_untouched
- tests/test_collection_bulk_delete_offline.py::test_validation_422_nothing_moved
- tests/test_collection_bulk_delete_offline.py::test_run_001_refused_when_source_is_run
- tests/test_collection_bulk_delete_offline.py::test_removed_runs_and_evaluation_count
- tests/test_collection_bulk_delete_offline.py::test_permissions_and_409_while_running

**Dev Notes:** collection.delete_runs(cid, ids, by, reason) + runs_delete_preview(cid, ids): dedupe, empty/outside/missing-folder/run 001 of auto parent/blank reason -> ValueError (422), cap MAX_CHILDREN; per move prune children + removed_runs {session_id,name,index,by,at,reason,trash_eid,via='bulk',restored_at,restored_by}. Routes require_admin: POST /api/collections/{cid}/runs/delete-preview {ids}, POST /api/collections/{cid}/runs/delete {ids, confirm 'delete N runs' (N distinct; 'delete 1 run' also ok), reason<=1000}. _view and evaluations expose removed_count + removed_runs (not restored) and _view adds source_is_run. Tests: tests/test_collection_bulk_delete_offline.py (5). Full suite 412 passed, 2 xfailed.

---

### TASK-7-04: Trash restore and purge + admin trash routes
- **Status:** `qa_passed`
- **Description:** trash.restore(eid, ids=None, standalone=False): rename back to original ids (409 if taken, nothing changed); collection entry restores collection folder first then selected members; run re-appended to existing parent children at original index (409 if MAX_CHILDREN); parent missing -> 409 naming trash entry holding it unless standalone=true (drop collection marker); mark removed_runs entry restored_at/restored_by; never activate; hold _eval_lock; return recomputed GT sha; warn if adopted prompt version no longer exists. trash.purge(eid): rmtree only on resolved path under _trash, audit line. Routes require_admin + 409 while job/collection test runs: GET /api/admin/trash (entries + disk usage), GET /api/admin/trash/{eid}, POST /api/admin/trash/{eid}/restore {ids?, standalone?}, DELETE /api/admin/trash/{eid} {confirm: eid}. No auto-purge.

#### Acceptance Criteria
- [x] Restore is byte-identical under original ids; locked GT stays locked (edit 409); session reappears in sessions and activity
- [x] Run restore re-attaches at original index and marks removed_runs restored; missing parent -> 409 naming its trash entry, or standalone
- [x] Purge needs typed eid (422 else), is permanent and audited; trash routes admin-only, 409 while running, traversal eids rejected

#### Test Requirements
- tests/test_trash_restore_offline.py::test_restore_session_sha256_identical_gt_still_locked_409
- tests/test_trash_restore_offline.py::test_restore_run_reattached_at_original_index_removed_runs_marked
- tests/test_trash_restore_offline.py::test_restore_run_parent_missing_409_or_standalone
- tests/test_trash_restore_offline.py::test_restore_collection_with_members
- tests/test_trash_restore_offline.py::test_restore_id_conflict_409_nothing_changed
- tests/test_trash_restore_offline.py::test_purge_typed_confirm_permanent_and_audited
- tests/test_trash_restore_offline.py::test_trash_routes_permissions_409_and_traversal

**Dev Notes:** trash.plan(eid, ids=None, standalone=False) preview {collection{id,action,conflict}, items[{id,name,index,action,conflict,parent{id,status live|restored_with_entry|missing,held_by,full}}], other_trash[{id,eid}], blocked[], warnings[{id,code owner_missing|prompt_missing,message}]}; trash.restore(eid, ids, standalone, by) under collection._eval_lock then trash._lock, all checks first (trash.Conflict -> 409), collection folder first, run back at run-number order in live parent, run 001 of auto parent -> source_is_run, removed_runs marked restored (never erased), standalone -> former_collection, never activates; returns {restored, collection_restored, results, ground_truth{sid:{sha256,recorded_sha256,match}}, warnings, other_trash, entry_removed, manifest}; fully restored entry folder removed, final manifest kept in the restore audit line. trash.purge(eid, by): resolved path must be directly under trash root, audited. disk_usage(), entry_bytes(). Routes require_admin: GET /api/admin/trash {entries[+bytes,pending,pending_ids],count,total_bytes}, GET /api/admin/trash/{eid} {entry,bytes,preview}, POST /api/admin/trash/{eid}/restore {ids?,standalone?}, DELETE /api/admin/trash/{eid} {confirm=eid}; 404 -> 409 (job/collection test, POST/DELETE only) -> 422. Tests: tests/test_trash_restore_offline.py (+7). Full suite 419 passed, 2 xfailed.

---

### TASK-7-05: UI: delete collection and bulk-delete runs
- **Status:** `qa_passed`
- **Description:** app.js admin only: 'Delete collection' in collectionGroup with askDeleteCollection (preview list, source deleted/kept, open-now flag, typed collection name); per-run checkboxes in collectionGroup and collectionDashboard (none on run 001 when source_is_run), select-all, sticky bulk bar 'N selected · Delete…', askDeleteRuns (preview, type 'delete N runs', reason). Reset state if open session deleted; refresh lists. Collection dashboard/evaluation shows 'N runs removed' with reasons. Brand delete confirm text says an admin can recover.

#### Acceptance Criteria
- [x] Admin sees Delete collection and run checkboxes; brands/testers do not; run 001 of auto parent has no checkbox
- [x] Collection view shows removed runs count and reasons

#### Test Requirements
- tests/test_sessions_ui.py::test_collection_delete_and_bulk_run_delete_ui

**Dev Notes:** e79b7c9. app.js: admin-only Delete collection (collectionGroup + dashboard header) -> askDeleteCollection (preview members w/ owner, GT, decisions/iterations, open-now/running, source deleted/kept, typed name); per-run checkboxes in collectionGroup and collectionDashboard (none on run 001 when source_is_run, none when the collection record is missing), select all, sticky bulk bar 'N selected · Delete…' -> askDeleteRuns (preview incl. refused ids+reasons, stale report, typed confirm, required reason; sends only previewed ids). Shared delDialog/afterRemoved: open session reset as before, selection pruned, lists/dashboard refreshed. removedRunsBlock shows 'N runs removed' with who/when/reason in collection list + dashboard. Brand single-delete text: moves to trash, an admin can recover it. Evaluation response lacks source/source_is_run, so openCollection (admin) also GETs /api/collections/{cid}. Test: tests/test_sessions_ui.py::test_collection_delete_and_bulk_run_delete_ui. Suite 421 passed, 2 xfailed.

---

### TASK-7-06: UI: admin Trash screen
- **Status:** `qa_passed`
- **Description:** Top-level admin Trash tab (#/trash, hidden for non-admins like Prompts) in index.html/app.js: renderTrash lists entries (kind, names, deleted by, when, reason) and disk usage; per-item checkboxes; Restore (with standalone option when parent missing, showing the 409 message naming the parent entry); Purge with typed eid confirm; warnings (owner missing, prompt version missing); refresh session/collection lists after restore. Blanks 'not available'.

#### Acceptance Criteria
- [x] Admin Trash screen lists entries and restores/purges them; brands/testers never see the tab

#### Test Requirements
- tests/test_sessions_ui.py::test_trash_screen_admin_only_and_actions

**Dev Notes:** e79b7c9. index.html: top-level #tab-trash (hidden; shown for admins only in updateRoleUI, like Prompts/Users). app.js: #/trash in routeFromHash/setView/login re-route; openTrash/renderTrash bounce non-admins home with no API call. trashList: kind, names, eid, items left, deleted by, when, reason, size, total disk usage. trashDetail: collection action/conflict, per-item checkboxes, run no, parent status (live/restored with entry/missing + held_by or purged, full), id conflicts, warnings, other_trash, blocked, already-restored items; Restore selected, Restore as standalone (only when a parent is missing), 409 message shown verbatim; Purge with typed eid. refreshLists() after restore. Blanks 'not available', all text escaped. Test: tests/test_sessions_ui.py::test_trash_screen_admin_only_and_actions. No backend change.

---

### TASK-7-07: Regression sweep, invariants, codemap, live smoke
- **Status:** `qa_passed`
- **Description:** Full offline suite green; invariants: locked GT bytes and sha unchanged through trash/restore, evaluate.py sole answer-key reader, blank-not-zero, guards, no LLM calls; codemap --check 0; live curl smoke on a spare port with throwaway data: delete session/collection/runs, list trash, restore, purge, role matrix.

#### Acceptance Criteria
- [x] Full offline suite passes with zero regressions
- [x] codemap --check exits 0; live role matrix matches spec

#### Test Requirements
- .venv/bin/python -m pytest -q tests

---

## QA Verification Report

- **Verdict:** `PASS_WITH_ISSUES`
- **Pytest Summary:** Before QA: 421 passed, 2 xfailed. After QA tests (tests/test_sprint7_qa_offline.py, commit 3b71101): 426 passed, 3 xfailed (new strict xfail = BUG-1). codemap --check 0. Live smoke on throwaway port 8013 (throwaway uploads, users file, JWT secret): role matrix 401/200/403/403/403 on every new route; soft single delete by owning brand; auto/explicit collection delete; bulk delete with reason + removed_runs; restore session/runs/collection, parent-missing 409 naming the holding entry, standalone, id-conflict 409, purge typed confirm, 409 while job or collection test runs, path traversal on eid/cid/ids all 404/422.

### Invariants Checked
- [x] P5 baseline, app/flatten.py, app/llm.py, app/evaluate.py untouched (git diff 2960241..develop empty)
- [x] Locked ground truth bytes + SHA-256 identical across delete -> restore (live and offline, restore response match=true)
- [x] evaluate.py remains sole answer-key parser; trash._gt only hashes ground_truth.csv bytes (same as dataset lock)
- [x] No LLM calls in trash/collection delete paths (import check test)
- [x] Blank is not zero untouched (no metric code changed)
- [x] No rmtree of session folders outside trash.purge and internal undo dataset._rmtree_session (collection.remove_run)
- [x] Purge cannot escape trash root: strict EID_RE, resolved-parent check, symlinked entry refused (test)
- [x] Lock order collection._eval_lock -> trash._lock everywhere; single delete takes trash._lock only; no deadlock (thread test)
- [x] codemap --check 0

### Reported Bugs
- ⚠️ **major:** DELETE /api/sessions/{id} accepts unauthenticated requests - 
- ⚠️ **minor:** Brand can trash any session without an owner_id - 
- ⚠️ **minor:** Single delete does not take collection._eval_lock - 
- ⚠️ **minor:** After a partial whole-collection delete the live parent keeps source_is_run=true with run 001 in the trash - 

## Local Deployment

- **Needed:** True
- **Deployed:** True
- **Endpoint Checked:** `http://localhost:8000/docs`
- **Deployment Status:** `healthy`
