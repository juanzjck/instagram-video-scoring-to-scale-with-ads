# Sprint Plan: sprint-13 - Local data migration: Postgres, mock S3 and Docker

- **Status:** `in_progress`
- **Sprint Goal:** Back up uploads/ encrypted on the external drive, run the app locally on Postgres and S3 through /run-local, verify every imported file, and remove the Mac originals only after the user confirms.
- **Features:** CHORE-001, FEAT-024, FEAT-025, CHORE-002, SEC-001, CHORE-003
- **Branch:** `sprint/sprint-13` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-12-17T04:24:03.030855+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-13-01** | CHORE-001 | Create and verify the encrypted archive | `senior-ai-system-developer` | `in_progress` | `scripts/backup_uploads.sh` |
| **TASK-13-02** | FEAT-024 | Compose stack, image and secrets | `senior-ai-system-developer` | `qa_passed` | `compose.yaml`, `Dockerfile`, `.dockerignore`, `app/recap.py`, `app/genmedia.py` |
| **TASK-13-03** | SEC-001 | Random JWT secret, no public default in Docker | `senior-ai-system-developer` | `qa_passed` | `app/auth.py`, `tests/test_jwt_secret_offline.py` |
| **TASK-13-04** | FEAT-025 | Schema and storage module | `senior-ai-system-developer` | `qa_passed` | `app/store.py`, `app/main.py`, `app/media.py`, `requirements.txt`, `tests/test_store_offline.py` |
| **TASK-13-05** | FEAT-025 | Users in Postgres | `senior-ai-system-developer` | `qa_passed` | `app/auth.py`, `tests/test_store_offline.py` |
| **TASK-13-06** | CHORE-002 | Import and independent verify commands | `senior-ai-system-developer` | `qa_passed` | `scripts/storage.py` |
| **TASK-13-07** | FEAT-024 | /run-local command | `senior-ai-system-developer` | `qa_passed` | `scripts/run-local.sh`, `.claude/commands/run-local.md`, `README.md`, `CLAUDE.md` |
| **TASK-13-08** | CHORE-002 | QA: full suite and live smoke test | `qa` | `qa_passed` | `tests/` |
| **TASK-13-09** | CHORE-003 | Password document on the Desktop | `senior-ai-system-developer` | `dev_complete` | - |
| **TASK-13-10** | CHORE-003 | USER CONFIRMATION REQUIRED: remove uploads/ from the Mac | `senior-ai-system-developer` | `pending` | - |

## Task Details & Acceptance Criteria

### TASK-13-01: Create and verify the encrypted archive
- **Status:** `in_progress`
- **Description:** Hash manifest, AES-256 disk image on the external drive, read-only mount, full comparison.

#### Acceptance Criteria
- [ ] All 167,262 files match
- [ ] Originals unchanged

#### Test Requirements
- Full hash comparison
- Wrong password refused

---

### TASK-13-02: Compose stack, image and secrets
- **Status:** `qa_passed`
- **Description:** Confirm an S3 image; Postgres, S3 and app services; generated secrets; Linux fonts and voice.

#### Acceptance Criteria
- [x] Three healthy services on 127.0.0.1
- [x] No secrets in the image

#### Test Requirements
- docker compose config
- Image inspection

---

### TASK-13-03: Random JWT secret, no public default in Docker
- **Status:** `qa_passed`
- **Description:** Generate the secret and fail fast when it is missing.

#### Acceptance Criteria
- [x] Token signed with the old default gets 401

#### Test Requirements
- Regression test

---

### TASK-13-04: Schema and storage module
- **Status:** `qa_passed`
- **Description:** Tables, views, content-addressed objects, restore and change sync.

#### Acceptance Criteria
- [x] Byte-exact round-trip
- [x] Sync within 10 seconds

#### Test Requirements
- Round-trip, dedupe, delete, outage

---

### TASK-13-05: Users in Postgres
- **Status:** `qa_passed`
- **Description:** load_users / save_users use Postgres when configured; no seed fallback on failure.

#### Acceptance Criteria
- [x] Login and user management work
- [x] An outage never enables seed accounts

#### Test Requirements
- Outage test
- Existing auth tests

---

### TASK-13-06: Import and independent verify commands
- **Status:** `qa_passed`
- **Description:** Read-only import of uploads/ and users; verify reads back from both stores.

#### Acceptance Criteria
- [x] Zero mismatches
- [x] Originals unchanged

#### Test Requirements
- Verify full import
- Corrupted object is detected

---

### TASK-13-07: /run-local command
- **Status:** `qa_passed`
- **Description:** Start, first-run import, health wait, URL; matching stop command and docs.

#### Acceptance Criteria
- [x] One command from cold start to URL
- [x] Second run keeps data

#### Test Requirements
- Cold start, restart, down/up

---

### TASK-13-08: QA: full suite and live smoke test
- **Status:** `qa_passed`
- **Description:** Offline suite, then PAKA and one XTB session in the Docker app: clip, frames, report, login.

#### Acceptance Criteria
- [x] Suite green
- [x] Both sessions work

#### Test Requirements
- pytest
- API/UI smoke test

---

### TASK-13-09: Password document on the Desktop
- **Status:** `dev_complete`
- **Description:** One owner-only document with the archive, Postgres and MinIO passwords, outside the repo.

#### Acceptance Criteria
- [ ] Permissions 600
- [ ] Password opens the archive

#### Test Requirements
- Open the archive with it

---

### TASK-13-10: USER CONFIRMATION REQUIRED: remove uploads/ from the Mac
- **Status:** `pending`
- **Description:** Run only after the user tested the app and archive and explicitly says yes. Verify again first.

#### Acceptance Criteria
- [ ] Explicit confirmation recorded
- [ ] App works after removal

#### Test Requirements
- Final verification
- Smoke test

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** 655 passed, 3 skipped, 3 xfailed; live store tests 3 passed; import verified: 167,262 files, 5 users, 0 differences

### Invariants Checked
- [x] P5 template and flatten.py unchanged
- [x] Blank is not zero
- [x] Rule guard active
- [x] Ground truth bytes and lock preserved

### Reported Bugs
- ⚠️ **high:**  - 
- ⚠️ **high:**  - 

## Local Deployment

- **Needed:** True
- **Deployed:** True
- **Endpoint Checked:** `http://127.0.0.1:8080/healthz`
- **Deployment Status:** `healthy`
