# Sprint Plan: sprint-15 - Login required everywhere, and a backup that survives a remount

- **Status:** `qa_review`
- **Sprint Goal:** No route answers without a login unless it is on a short public list; a token counts only while its account exists; the uploads/ backup is verified from the drive itself.
- **Features:** SEC-002, SEC-003, SEC-005, BUG-006
- **Branch:** `sprint/sprint-15` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-12-17T16:18:29.588426+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-15-01** | SEC-002 | A token counts only while its account exists | `senior-ai-system-developer` | `dev_complete` | `app/auth.py`, `tests/conftest.py`, `tests/test_login_required_offline.py` |
| **TASK-15-02** | SEC-003 | Remove the public account list | `senior-ai-system-developer` | `dev_complete` | `app/main.py`, `tests/test_auth_rbac_offline.py` |
| **TASK-15-03** | SEC-005 | Login required by default, with an explicit public list | `senior-ai-system-developer` | `dev_complete` | `app/main.py`, `tests/test_login_required_offline.py` |
| **TASK-15-04** | SEC-005 | Signed links for clips, captions, keyframes and recaps; downloads and the last save send the login | `senior-ai-system-developer` | `dev_complete` | `app/auth.py`, `app/main.py`, `app/pipeline.py`, `app/dataset.py`, `app/static/app.js` |
| **TASK-15-05** | BUG-006 | Build the backup on the Mac, copy, remount, then verify | `senior-ai-system-developer` | `dev_complete` | `scripts/backup_uploads.py` |

## Task Details & Acceptance Criteria

### TASK-15-01: A token counts only while its account exists
- **Status:** `dev_complete`
- **Description:** 

#### Acceptance Criteria
- [ ] Deleted account: 401 at once; changed role counts at once; a blind link's token is not a login

#### Test Requirements
- Delete and demote with a live token

---

### TASK-15-02: Remove the public account list
- **Status:** `dev_complete`
- **Description:** 

#### Acceptance Criteria
- [ ] GET /api/auth/users is gone; /api/admin/users stays admin only

#### Test Requirements
- No login, brand, admin

---

### TASK-15-03: Login required by default, with an explicit public list
- **Status:** `dev_complete`
- **Description:** 

#### Acceptance Criteria
- [ ] Every route outside PUBLIC_ROUTES answers 401 without a login

#### Test Requirements
- Walk every route

---

### TASK-15-04: Signed links for clips, captions, keyframes and recaps; downloads and the last save send the login
- **Status:** `dev_complete`
- **Description:** 

#### Acceptance Criteria
- [ ] A link opens one file of one session for 12 to 13 hours; media still plays for admin, brand, tester and blind link

#### Test Requirements
- Tampered, expired and other-session links; browser check

---

### TASK-15-05: Build the backup on the Mac, copy, remount, then verify
- **Status:** `dev_complete`
- **Description:** 

#### Acceptance Criteria
- [ ] All 167,262 files match after a remount

#### Test Requirements
- Trial on exFAT, then the real backup

---

## QA Verification Report

- **Verdict:** `PENDING`
- **Pytest Summary:** Not executed yet

### Invariants Checked

- No bugs reported.

## Local Deployment

- **Needed:** False
- **Deployed:** False
- **Endpoint Checked:** ``
- **Deployment Status:** `pending`
