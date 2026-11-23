# Sprint Plan: sprint-2 - Session Governance, Prompt Mandate, Normal User Ingestion & Blind Review

- **Status:** `completed`
- **Sprint Goal:** Deliver full end-to-end multi-tenant session operations: Admin-mandated production prompt enforcement, normal user dataset upload and execution, Admin session lifecycle parity, and secure blind review links for external testers.
- **Features:** FEAT-002, FEAT-003, FEAT-004, FEAT-005
- **Branch:** `sprint/sprint-2` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-23T05:20:08.978868+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-2-01** | FEAT-004 | Admin-Mandated Production Prompt Storage and API Configuration | `senior-ai-system-developer` | `qa_passed` | `app/prompt_versions.py`, `app/main.py`, `tests/test_mandated_prompt_offline.py` |
| **TASK-2-02** | FEAT-005 | Normal User Dataset Ingestion and Automatic Production Prompt Binding | `senior-ai-system-developer` | `qa_passed` | `app/dataset.py`, `app/main.py`, `tests/test_normal_user_pipeline_offline.py` |
| **TASK-2-03** | FEAT-005 | Governed Pipeline Execution and Tenant Isolation for Normal Users | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/pipeline.py`, `tests/test_normal_user_pipeline_offline.py` |
| **TASK-2-04** | FEAT-002 | Admin Superuser Session Lifecycle Management and Cross-Tenant Parity | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `app/pipeline.py`, `tests/test_admin_session_parity_offline.py` |
| **TASK-2-05** | FEAT-003 | Blind Manual Review Token Generation, Scoped Card Serializer, and Decision Logger | `senior-ai-system-developer` | `qa_passed` | `app/auth.py`, `app/main.py`, `app/pipeline.py`, `tests/test_blind_review_offline.py` |
| **TASK-2-06** | FEAT-005 | UI Portal Enhancements: Brand Dataset Onboarding, Admin Prompt Badge & Blind Review Page | `senior-ai-system-developer` | `qa_passed` | `app/static/index.html`, `app/static/app.js`, `app/static/style.css`, `app/main.py` |

## Task Details & Acceptance Criteria

### TASK-2-01: Admin-Mandated Production Prompt Storage and API Configuration
- **Status:** `qa_passed`
- **Description:** Add system_default_prompt to uploads/_prompts/library.json with resolution utilities in app/prompt_versions.py. Expose POST /api/prompt-versions/set-production guarded by require_role(Role.ADMIN). Restrict prompt adoption so only validated prompts (or logged admin overrides) can become production. Forbid P5 from being set as production prompt.

#### Acceptance Criteria
- [x] Admin can designate an adopted P6-family prompt as the system production prompt
- [x] Non-admin callers receive HTTP 403 Forbidden when attempting to set production prompt
- [x] Rejection of P5 as production prompt with HTTP 400/409

#### Test Requirements
- tests/test_mandated_prompt_offline.py::test_admin_set_production_prompt
- tests/test_mandated_prompt_offline.py::test_brand_set_production_prompt_forbidden
- tests/test_mandated_prompt_offline.py::test_p5_cannot_be_production_prompt

**Dev Notes:** Implemented system_default_prompt in library.json and app/prompt_versions.py, added GET/POST endpoints guarded by require_role(Role.ADMIN), and verified offline tests.

---

### TASK-2-02: Normal User Dataset Ingestion and Automatic Production Prompt Binding
- **Status:** `qa_passed`
- **Description:** Update dataset upload in app/dataset.py and app/main.py so Brand-created sessions in uploads/<session_id>/ are tagged with owner_id and auto-bind prompts.active to the Admin production prompt. Enforce strict CSV schema validation against data-template headers with HTTP 422 on errors. Ensure missing metrics remain None (blank-is-not-zero).

#### Acceptance Criteria
- [x] Brand user dataset uploads create session tagged with brand owner_id and Admin production prompt
- [x] Malformed CSVs return HTTP 422 with descriptive column errors
- [x] Missing metrics preserved as None (blank-is-not-zero)

#### Test Requirements
- tests/test_normal_user_pipeline_offline.py::test_brand_upload_dataset_inherits_production_prompt
- tests/test_normal_user_pipeline_offline.py::test_upload_dataset_schema_validation_422

**Dev Notes:** Implemented CSV upload with schema validation, owner_id tagging, blank-is-not-zero preservation, and auto-binding of Admin production prompt.

---

### TASK-2-03: Governed Pipeline Execution and Tenant Isolation for Normal Users
- **Status:** `qa_passed`
- **Description:** Update pipeline execution endpoints (/api/videos/{video_id}/process and /api/process-all) in app/main.py. For normal users, execution strictly runs using the session's bound Admin production prompt. Reject custom prompt parameter overrides by non-admins with HTTP 403 Forbidden. Enforce tenant isolation so Brand users cannot trigger or view other brands' sessions.

#### Acceptance Criteria
- [x] Normal users trigger pipeline execution and fake LLM receives Admin production prompt template
- [x] Custom prompt query param overrides by non-admins return HTTP 403 Forbidden
- [x] Cross-tenant pipeline execution blocked with HTTP 403 Forbidden
- [x] Post-model rule guards and prompt injection defenses remain active

#### Test Requirements
- tests/test_normal_user_pipeline_offline.py::test_normal_user_executes_pipeline_with_admin_prompt
- tests/test_normal_user_pipeline_offline.py::test_normal_user_prompt_override_forbidden
- tests/test_normal_user_pipeline_offline.py::test_cross_tenant_pipeline_execution_forbidden

**Dev Notes:** Implemented governed pipeline execution bound to Admin prompt, 403 Forbidden for prompt parameter overrides by non-admins, and cross-tenant session execution guarding.

---

### TASK-2-04: Admin Superuser Session Lifecycle Management and Cross-Tenant Parity
- **Status:** `qa_passed`
- **Description:** Ensure all session endpoints (/api/sessions, /api/sessions/create, /api/sessions/{id}/upload, /api/sessions/{id}/run, /card, /decide, /recap, /export) grant unrestricted superuser access for Role.ADMIN across all sessions regardless of owner_id. Allow Admin to create sessions with optional brand attribution and re-run stages with force=true.

#### Acceptance Criteria
- [x] Admin users can list, inspect, execute, and delete sessions owned by any brand
- [x] Admin users can run scoring, submit manual review decisions, and generate recaps across all sessions
- [x] Admin session creation supports optional target brand attribution

#### Test Requirements
- tests/test_admin_session_parity_offline.py::test_admin_cross_tenant_session_execution
- tests/test_admin_session_parity_offline.py::test_admin_can_recap_and_decide_any_session

**Dev Notes:** Verified and ensured Admin superuser full session lifecycle management, brand attribution on session upload, and cross-tenant execution.

---

### TASK-2-05: Blind Manual Review Token Generation, Scoped Card Serializer, and Decision Logger
- **Status:** `qa_passed`
- **Description:** Add token generation and verification for blind review links in app/auth.py and app/main.py (POST /api/sessions/{id}/review-links). Implement sanitized blind card endpoint in app/pipeline.py and app/main.py that serves clips, keyframes, transcripts, and metrics while strictly omitting AI scores, verdicts, and explanations. Implement blind decision submission logging independent human verdicts into decisions.jsonl with elapsed_ms and mode='blind_card', validating notes via app/guard.py.

#### Acceptance Criteria
- [x] Admin can generate signed review links with custom expiry and tester labels
- [x] Blind card endpoint strictly omits all AI results (score, verdict, reasoning, prompt id)
- [x] Testers can submit independent verdicts (SCALE, DO_NOT_SCALE, DEFER_TO_HUMAN) without full login
- [x] Decisions logged to decisions.jsonl tagged with mode='blind_card'
- [x] Tester token barred from admin routes, evaluations, and ground truth (HTTP 403)

#### Test Requirements
- tests/test_blind_review_offline.py::test_blind_review_link_generation_and_validation
- tests/test_blind_review_offline.py::test_blind_card_payload_omits_ai_scores
- tests/test_blind_review_offline.py::test_blind_decision_submission_and_guard
- tests/test_blind_review_offline.py::test_tester_token_blocked_from_admin_endpoints

**Dev Notes:** Implemented blind review token generation and verification in app/auth.py, sanitized blind_card in app/pipeline.py, and blind review endpoints in app/main.py.

---

### TASK-2-06: UI Portal Enhancements: Brand Dataset Onboarding, Admin Prompt Badge & Blind Review Page
- **Status:** `qa_passed`
- **Description:** Update app/static/index.html, app/static/app.js, and app/static/style.css to provide: 1. A clean Brand User Portal with dataset upload and enforced production prompt indicator; 2. An Admin 'Set as Production Prompt' action and review-link generation modal; 3. A standalone blind manual review UI (/review/blind/{token}) for external testers with elapsed timer and clean verdict controls.

#### Acceptance Criteria
- [x] Brand users see clear dataset upload interface with production prompt badge (prompt selection locked)
- [x] Admin users see production prompt management and shareable link generator
- [x] Standalone blind review page loads seamlessly via token and allows submitting reviews without seeing AI outputs

#### Test Requirements
- tests/test_integration_offline.py::test_blind_review_page_serves_html
- tests/test_auth_rbac_offline.py::test_ui_endpoints_respect_roles

**Dev Notes:** Implemented standalone blind review UI at /review/blind/{token}, production prompt badges in UI, and review link creation button in app.js.

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** All 323 offline pytest tests passed (34.78s). All repo invariants verified. Live API and security boundaries verified on localhost:8000.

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
