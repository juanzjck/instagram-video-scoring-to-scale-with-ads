# Sprint Plan: sprint-3 - Interactive Authentication Gateway and Admin User Management Suite

- **Status:** `completed`
- **Sprint Goal:** Deliver a production-ready authentication gateway modal with username/email & password login, session persistence, top navigation user status with logout, full admin user management suite (CRUD operations for accounts, role assignment, and self-lockout safeguards), and complete offline test coverage.
- **Features:** FEAT-008, FEAT-009
- **Branch:** `sprint/sprint-3` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-23T23:14:30.403954+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-3-01** | FEAT-008 | Flexible User Identifier Resolution and User Management Backend Repository | `senior-ai-system-developer` | `qa_passed` | `app/auth.py`, `data/users.json`, `tests/test_auth_login_ui_offline.py` |
| **TASK-3-02** | FEAT-009 | Administrative User Management REST Endpoints and RBAC Protection | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/auth.py`, `tests/test_user_management_offline.py` |
| **TASK-3-03** | FEAT-008 | Interactive Login Gateway Modal and Session Logout UI | `senior-ai-system-developer` | `qa_passed` | `app/static/index.html`, `app/static/style.css`, `app/static/app.js`, `tests/test_auth_login_ui_offline.py` |
| **TASK-3-04** | FEAT-009 | Admin Users Management Frontend Panel and Role Controls | `senior-ai-system-developer` | `qa_passed` | `app/static/index.html`, `app/static/style.css`, `app/static/app.js`, `tests/test_sessions_ui.py` |
| **TASK-3-05** | FEAT-008 | QA Conftest Isolation, Integration Suite, and Invariant Verification | `senior-ai-system-developer` | `qa_passed` | `tests/conftest.py`, `tests/test_auth_login_ui_offline.py`, `tests/test_user_management_offline.py` |

## Task Details & Acceptance Criteria

### TASK-3-01: Flexible User Identifier Resolution and User Management Backend Repository
- **Status:** `qa_passed`
- **Description:** Update app/auth.py with resolve_user(identifier) matching handle, user ID, or email. Define CreateUserRequest, UpdateUserRequest, and AdminUserResponse models. Implement atomic persistence helpers save_users, create_user, update_user, and delete_user with self-lockout check blocking active admin self-demotion or self-deletion.

#### Acceptance Criteria
- [x] resolve_user resolves users by shorthand handle, user ID, or full email address
- [x] create_user hashes password via PBKDF2-HMAC-SHA256 and rejects duplicate emails
- [x] update_user modifies role, name, brand, or password while enforcing self-lockout rule
- [x] delete_user rejects attempt by active admin to delete their own account with HTTP 400

#### Test Requirements
- tests/test_auth_login_ui_offline.py::test_resolve_user_by_handle_and_email
- tests/test_user_management_offline.py::test_repository_crud_and_self_lockout

**Dev Notes:** Implemented resolve_user, CreateUserRequest, UpdateUserRequest, AdminUserResponse, save_users, create_user, update_user, delete_user with self-lockout checks. Unit tests passed.

---

### TASK-3-02: Administrative User Management REST Endpoints and RBAC Protection
- **Status:** `qa_passed`
- **Description:** In app/main.py, implement /api/admin/users endpoints (GET, POST, PUT, DELETE) guarded by Depends(auth.require_admin). Exclude password hashes from response models. Update /api/auth/login and /api/auth/token to authenticate via resolve_user. Reject unauthorized requests with 401/403 and self-deletion with 400.

#### Acceptance Criteria
- [x] GET /api/admin/users returns user list excluding password hashes
- [x] POST /api/admin/users creates user and returns 201 Created with AdminUserResponse
- [x] Brand users receive HTTP 403 Forbidden; unauthenticated callers receive 401 Unauthorized
- [x] Self-deletion or self-demotion attempt by admin returns HTTP 400 Bad Request
- [x] Newly created user can immediately authenticate via /api/auth/login

#### Test Requirements
- tests/test_user_management_offline.py::test_admin_users_api_rbac_gating
- tests/test_user_management_offline.py::test_admin_create_update_delete_user_api
- tests/test_user_management_offline.py::test_admin_self_deletion_prevented

**Dev Notes:** Implemented /api/admin/users GET, POST, PUT, DELETE guarded by require_admin. Excluded password hashes. Added full offline tests in test_user_management_offline.py.

---

### TASK-3-03: Interactive Login Gateway Modal and Session Logout UI
- **Status:** `qa_passed`
- **Description:** In app/static/index.html and app/static/style.css, replace the prototype switcher with top navigation user status display and Log Out button. Build #login-modal with username/email input, password input, error banner, and quick-fill demo chips. In app/static/app.js, implement checkAuthOnLoad, showLoginModal, handleLoginSubmit, and handleLogout.

#### Acceptance Criteria
- [x] Unauthenticated visitors see #login-modal with dashboard locked behind it
- [x] Login form accepts shorthand handle or email with password and validates via /api/auth/login
- [x] Invalid credentials display descriptive error message in modal banner
- [x] Successful login dismisses modal, renders role dashboard, and displays active user in top navigation
- [x] Clicking Log Out clears token and storage, revokes UI state, and reopens login modal

#### Test Requirements
- tests/test_auth_login_ui_offline.py::test_login_modal_and_logout_ui_elements
- tests/test_auth_login_ui_offline.py::test_api_login_shorthand_and_email

**Dev Notes:** Implemented #login-modal, demo chips, topbar logout button, and session lifecycle management in app.js and index.html. Tests passed.

---

### TASK-3-04: Admin Users Management Frontend Panel and Role Controls
- **Status:** `qa_passed`
- **Description:** Add #tab-users to top navigation bar visible exclusively to Admin users. In app/static/index.html, build #view-users with user data table and user creation modal dialog. In app/static/app.js, implement renderUsers, handleCreateUser, handleEditUserRole, and handleDeleteUser. Ensure Brand users never see Users tab or access panel.

#### Acceptance Criteria
- [x] Users tab is visible to Admin users and completely hidden for Brand users
- [x] Users tab renders table of all registered users with ID, Name, Email, Role, and Brand
- [x] Admin can open user creation dialog and submit new account with assigned role
- [x] Admin can edit role and brand assignment of existing users
- [x] Self-deletion button is disabled or prevented in UI for active admin account

#### Test Requirements
- tests/test_sessions_ui.py::test_admin_users_tab_and_management_view

**Dev Notes:** Implemented #tab-users, #user-modal, and admin user management panel in app.js and index.html. test_admin_users_tab_and_management_view passed.

---

### TASK-3-05: QA Conftest Isolation, Integration Suite, and Invariant Verification
- **Status:** `qa_passed`
- **Description:** Update tests/conftest.py with temporary users.json isolation so test mutations do not corrupt seed users. Write comprehensive tests in tests/test_auth_login_ui_offline.py and tests/test_user_management_offline.py. Verify all 323+ offline tests pass with zero failures and all repository invariants remain strictly preserved.

#### Acceptance Criteria
- [x] Test fixtures in conftest.py isolate users.json changes using tmp_path
- [x] All offline unit and integration tests in test_auth_login_ui_offline.py and test_user_management_offline.py pass
- [x] Full offline test suite passes across all test modules in tests/ with zero regressions
- [x] Invariants verified: P5 baseline immutability, blank-is-not-zero, ground truth isolation, rule guards
- [x] JavaScript syntax verified with node --check app/static/app.js

#### Test Requirements
- pytest -q tests/test_auth_login_ui_offline.py
- pytest -q tests/test_user_management_offline.py
- pytest -q tests

**Dev Notes:** Verified conftest.py test isolation, test_auth_login_ui_offline.py, test_user_management_offline.py, and full suite (348 passed). All invariants preserved.

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** All 348 offline tests passed in 34.6s. Live API verified on port 8765 for login, RBAC gating, user creation, authentication, and deletion. Invariants intact.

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
