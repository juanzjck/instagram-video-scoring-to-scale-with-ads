# PartGram Product Backlog

*Last updated: 2026-11-23T04:40:35.797042+00:00*

## Summary

| ID | Title | Status | Sprint | Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **FEAT-001** | Role-Based Access Control: Brand vs Admin User Roles | `in_sprint` | sprint-1 | 7 criteria |
| **FEAT-002** | Admin Session Execution Parity & Superuser Lifecycle Management | `ready_for_sprint` | - | 8 criteria |

## Feature Details

### FEAT-001: Role-Based Access Control: Brand vs Admin User Roles
- **Status:** `in_sprint`
- **Sprint:** sprint-1
- **Description:** Implement distinct Brand and Admin user roles with JWT Bearer authentication (FastAPI OAuth2), scoped session ownership in uploads/<id>/, role-gated admin endpoints (prompt versions, ground truth locking, evaluations), and a top-bar role switcher in the UI.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture): Implement app/auth.py with JWT Bearer token issuance and FastAPI dependencies (get_current_user, require_role). Seed default users in data/users.json (admin@partgram.ai, brand@partgram.ai). Associate session ownership (owner_id) in uploads/<id>/session.json. Brand users can create sessions, upload datasets, run scoring, and record decisions for their own campaigns. Admin users have global visibility and manage prompt versions, ground truth, and evaluations. Add a top-bar role switcher in app/static/ to seamlessly toggle roles.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): Strictly enforce ground truth locking invariant: Brand users are completely barred from viewing or uploading ground truth answer keys (Admin-only). Baseline P5 immutability and prompt versioning/adoption are strictly gated behind Admin privileges. Reviewer notes and profile fields from all roles continue to be validated via app/guard.py. Maintain 100% offline testability with local JWT verification without third-party auth services.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Full offline test matrix in tests/test_auth_rbac_offline.py covering: 401 Unauthorized for missing/invalid tokens; 403 Forbidden when Brand accesses Admin endpoints (prompt versions, ground truth); cross-tenant isolation (Brand A blocked from Brand B sessions); Admin unrestricted access across all routes; regression checks in existing suite using authenticated test client fixtures in tests/conftest.py.
- **Agreed Technical Strategy:** 1. Build app/auth.py with JWT utilities, Pydantic schemas, and FastAPI security dependencies. 2. Create data/users.json with seed accounts. 3. Gate endpoints in app/main.py: Admin-only for /api/prompt-versions*, /ground_truth, /evaluate; Brand/Admin access scoped by owner_id for /api/sessions*. 4. Add UI role switcher in app/static/ for demo toggling between Brand and Admin views. 5. Implement offline test suite in tests/test_auth_rbac_offline.py.

#### Acceptance Criteria
- [ ] Unauthenticated requests to protected endpoints return HTTP 401 Unauthorized
- [ ] Brand users can create, run scoring, and record manual decisions only for their owned sessions
- [ ] Brand users receive HTTP 403 Forbidden when attempting to access Admin endpoints (/api/prompt-versions, ground truth upload, system evaluations)
- [ ] Cross-tenant isolation: Brand user A cannot access or modify sessions owned by Brand user B
- [ ] Admin users possess full superuser access across all sessions, prompt iterations, ground truth keys, and system evaluations
- [ ] UI top navigation bar includes a role/user switcher allowing seamless toggling between Brand and Admin views for demo review
- [ ] All offline tests pass with zero network or external authentication service dependencies

#### Test Plan
- tests/test_auth_rbac_offline.py: Comprehensive offline unit & integration tests for token auth, 401/403 gating, and session isolation
- tests/conftest.py: Add authenticated test client fixtures for admin and brand roles
- tests/test_integration_offline.py: Offline regression validation across all core pipeline endpoints
- scripts/start.sh + curl: Live endpoint verification on localhost for login, token auth, and role-based permissions

---

### FEAT-002: Admin Session Execution Parity & Superuser Lifecycle Management
- **Status:** `ready_for_sprint`
- **Sprint:** Unassigned
- **Description:** Ensure Admin users maintain 100% operational parity to execute and manage the end-to-end session lifecycle (dataset creation/upload, media ingestion, Whisper transcription, vision calls, LLM scoring, review card decisions, recap generation, and ground truth evaluation) across all sessions with unrestricted superuser access.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & Pipeline): Admin users must retain unrestricted superuser execution rights across the entire session lifecycle. Architecture ensures Admin privileges strictly subsume all Brand capabilities: creating sessions (via synthetic generation, CSV upload, or zip file), running pipeline stages in app/pipeline.py (media processing, Whisper transcripts, vision calls, scoring, rule guards, recap generation), and recording decisions in app/main.py. In uploads/<session_id>/session.json, Admin can manage and execute sessions regardless of owner_id, and sessions created by Admin can optionally be attributed to a target brand or default to global admin ownership. Caching in runs/<video_id>/ respects force=true re-runs initiated by Admin without breaking existing review cards. UI in app/static/ must provide Admin with the complete operational execution workbench (dataset loader, stage runners, review cards, recap generator) alongside administrative tools.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): All system invariants must remain inviolable during Admin-initiated session runs. The post-model rule guard (< 48h, reach < 1,000, missing core metric -> DEFER_TO_HUMAN) runs deterministically in code for Admin runs exactly as for Brand runs. The blank-is-not-zero rule holds strictly: missing metrics remain None end-to-end. Untrusted inputs (such as Admin review notes or dataset custom text) must continue to pass through the injection defense in app/guard.py. Ground truth answer keys remain cryptographically locked (SHA-256) and strictly isolated from the scoring pipeline so scoring code never has access to answers. Multi-provider execution via app/llm.py must allow Admin to switch providers/models (Claude, OpenAI, Gemini, Ollama) while maintaining clean provider abstraction and zero sampling parameter leakage.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Test strategy requires validating that Admin role can execute every single endpoint and pipeline step without encountering 403 Forbidden or missing functionality. Offline test matrix in tests/test_admin_session_parity_offline.py will verify: Admin session creation, media ingestion, offline scoring execution via fake Anthropic client, manual decision submission, recap video generation, and ground truth evaluation across both Admin-owned and Brand-owned sessions. Verify cross-tenant superuser access: Admin can execute and inspect sessions created by any Brand user. Ensure zero regression on existing offline test suite (tests/test_integration_offline.py). Live verification will test full session execution via curl on localhost using an Admin JWT token.
- **Agreed Technical Strategy:** 1. Ensure all session lifecycle endpoints in app/main.py (/api/sessions, /api/sessions/create, /api/sessions/{id}/upload, /api/sessions/{id}/run, /card/{id}/{vid}, /decide/{id}/{vid}, /recap/{id}, /export/{id}) permit unrestricted access for Role.ADMIN regardless of session owner_id. 2. Support Admin session creation with optional brand attribution (defaults to admin owner if omitted). 3. Preserve complete session execution controls in app/static/ UI when authenticated as Admin, ensuring dataset ingestion, pipeline execution progress, review card deck, and recap video viewer are fully accessible alongside admin panels. 4. Maintain strict invariant enforcement (blank-is-not-zero, post-model rule guard, prompt injection screening, ground truth cryptographic locking). 5. Implement comprehensive offline test coverage in tests/test_admin_session_parity_offline.py and regression test suite.

#### Acceptance Criteria
- [ ] Admin users can create new sessions via synthetic dataset generation, CSV upload, and zip archive with full ingestion support
- [ ] Admin users can trigger and monitor end-to-end pipeline execution (keyframes, Whisper transcription, vision analysis, LLM scoring, and rule guards)
- [ ] Admin users can access review cards and submit manual decisions with review notes validated through injection guard
- [ ] Admin users can generate, stream, and export recap videos for any session
- [ ] Admin users possess unrestricted superuser access to view, execute, re-run (force=true), and manage sessions owned by any brand account
- [ ] The Admin UI presents full session operational controls (dataset ingestion, pipeline execution, review cards, decision forms) alongside admin tooling
- [ ] All repo invariants (blank-is-not-zero, post-model rule guards, P5 baseline immutability, ground truth cryptographic isolation) are strictly preserved during Admin session runs
- [ ] All offline tests pass with fake providers and zero external network or paid API dependencies

#### Test Plan
- tests/test_admin_session_parity_offline.py: Comprehensive offline tests verifying Admin execution of every pipeline stage (ingest, score, review, recap, evaluate)
- tests/test_admin_session_parity_offline.py: Verify Admin superuser cross-tenant execution on brand-owned sessions
- tests/test_integration_offline.py: Offline regression test suite execution to ensure zero regressions across baseline pipeline
- scripts/start.sh + curl: Live endpoint verification on localhost testing Admin JWT token against all session execution endpoints

---
