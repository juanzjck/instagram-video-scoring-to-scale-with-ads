# Sprint Plan: sprint-1 - Role-Based Access Control: Brand vs Admin User Roles

- **Status:** `completed`
- **Sprint Goal:** Implement JWT authentication, role verification dependencies, session tenant isolation, admin-only endpoint guards (prompt versions and ground truth), and UI role switcher.
- **Features:** FEAT-001
- **Branch:** `sprint/sprint-1` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-23T04:50:21.688177+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-1-01** | FEAT-001 | Authentication Core, User Models, and Seed Data Store | `senior-ai-system-developer` | `qa_passed` | `app/auth.py`, `data/users.json`, `tests/test_auth_rbac_offline.py` |
| **TASK-1-02** | FEAT-001 | Auth API Endpoints and Admin-Gated Routes | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/auth.py`, `tests/test_auth_rbac_offline.py` |
| **TASK-1-03** | FEAT-001 | Session Tenant Scoping and Cross-Brand Isolation | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/dataset.py`, `tests/test_auth_rbac_offline.py` |
| **TASK-1-04** | FEAT-001 | UI Top Navigation Role Switcher and Dynamic View Permissions | `senior-ai-system-developer` | `qa_passed` | `app/static/index.html`, `app/static/app.js`, `app/static/style.css`, `tests/test_sessions_ui.py` |
| **TASK-1-05** | FEAT-001 | QA Conftest Fixtures, Regression Suite, and Invariant Verification | `senior-ai-system-developer` | `qa_passed` | `tests/conftest.py`, `tests/test_auth_rbac_offline.py`, `tests/test_integration_offline.py` |

## Task Details & Acceptance Criteria

### TASK-1-01: Authentication Core, User Models, and Seed Data Store
- **Status:** `qa_passed`
- **Description:** Create seed users in data/users.json (admin@partgram.ai with ADMIN role, brand@nike.la with BRAND role). Implement app/auth.py with User/Role models, JWT/HMAC token issuance/verification, and FastAPI dependencies get_current_user and require_role.

#### Acceptance Criteria
- [x] data/users.json loads seed users for admin and brand roles
- [x] app/auth.py generates and verifies signed tokens with role and user claims
- [x] Missing or invalid token raises HTTP 401 Unauthorized

#### Test Requirements
- tests/test_auth_rbac_offline.py::test_token_generation_and_validation
- tests/test_auth_rbac_offline.py::test_invalid_token_rejected

**Dev Notes:** Implemented app/auth.py, data/users.json, and verified unit tests.

---

### TASK-1-02: Auth API Endpoints and Admin-Gated Routes
- **Status:** `qa_passed`
- **Description:** Add /api/auth/token and /api/auth/me endpoints in app/main.py. Protect administrative endpoints (/api/prompt-versions*, /api/prompt-versions/adopt, /api/prompt-versions/iterate, ground truth upload, and evaluation triggers) with require_role(Role.ADMIN).

#### Acceptance Criteria
- [x] POST /api/auth/token returns valid JWT for valid credentials
- [x] Brand users receive HTTP 403 Forbidden when accessing /api/prompt-versions or ground truth endpoints
- [x] Admin users successfully access all admin-gated endpoints
- [x] Unauthenticated requests to protected endpoints return HTTP 401 Unauthorized

#### Test Requirements
- tests/test_auth_rbac_offline.py::test_admin_endpoint_forbidden_for_brand
- tests/test_auth_rbac_offline.py::test_admin_endpoint_allowed_for_admin

**Dev Notes:** Implemented /api/auth/* endpoints and protected admin routes with require_admin. Passed 401/403 tests.

---

### TASK-1-03: Session Tenant Scoping and Cross-Brand Isolation
- **Status:** `qa_passed`
- **Description:** Tag created sessions in uploads/<session_id>/session.json with owner_id. Restrict session retrieval and modification (/api/sessions, /card, /decide, /run) so Brand users can only access their own sessions while Admin users retain global access. Legacy sessions default to Admin.

#### Acceptance Criteria
- [x] Brand users only see and manage sessions matching their owner_id
- [x] Brand user A accessing Brand user B session receives HTTP 403 Forbidden or 404 Not Found
- [x] Admin users can view, run, and score sessions across all brands

#### Test Requirements
- tests/test_auth_rbac_offline.py::test_brand_session_tenant_isolation
- tests/test_auth_rbac_offline.py::test_admin_can_access_any_brand_session

**Dev Notes:** Implemented session owner_id tagging, session scoping in list_sessions, and cross-tenant access checks.

---

### TASK-1-04: UI Top Navigation Role Switcher and Dynamic View Permissions
- **Status:** `qa_passed`
- **Description:** Add interactive role/user switcher dropdown in app/static/index.html and app/static/app.js. Store active token, inject Authorization header into API calls, and dynamically display or hide Admin controls (Prompt Iteration, Ground Truth Upload, Model Config) based on user role.

#### Acceptance Criteria
- [x] Top navigation displays interactive user/role switcher dropdown
- [x] Switching user updates active token and Authorization Bearer header in fetch requests
- [x] Admin panels (prompt versions, evaluations) are hidden in Brand view and visible in Admin view

#### Test Requirements
- tests/test_sessions_ui.py::test_role_switcher_ui_elements

**Dev Notes:** Implemented top navigation role switcher in index.html, style.css, and app.js. Verified UI tests.

---

### TASK-1-05: QA Conftest Fixtures, Regression Suite, and Invariant Verification
- **Status:** `qa_passed`
- **Description:** Add reusable pytest client fixtures in tests/conftest.py for admin, brand_a, brand_b, and unauthenticated clients. Verify complete offline test suite passes and all PartGram invariants remain intact (locked ground truth, immutable P5 baseline, blank is not zero, rule guard).

#### Acceptance Criteria
- [x] All offline unit and integration tests pass cleanly with zero network or paid API calls
- [x] Invariants checklist fully verified: locked ground truth, blank is not zero, rule guard, immutable P5
- [x] Live endpoint verification passes via scripts/start.sh and curl

#### Test Requirements
- pytest -q tests/test_auth_rbac_offline.py
- pytest -q tests/test_integration_offline.py

**Dev Notes:** Added conftest.py fixtures and verified all 304 offline tests pass.

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** All 304 offline pytest tests passed in 31.46s. Live curl verified: Unauth=401, Brand=403, Admin=200. Invariants verified.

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
