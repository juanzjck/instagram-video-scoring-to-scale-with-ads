# PartGram Product Backlog

*Last updated: 2026-11-23T04:50:07.022865+00:00*

## Summary

| ID | Title | Status | Sprint | Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **FEAT-001** | Role-Based Access Control: Brand vs Admin User Roles | `completed` | sprint-1 | 7 criteria |
| **FEAT-002** | Admin Session Execution Parity & Superuser Lifecycle Management | `ready_for_sprint` | - | 8 criteria |
| **FEAT-003** | Blind Manual Review Shareable Links for Testers | `ready_for_sprint` | - | 8 criteria |

## Feature Details

### FEAT-001: Role-Based Access Control: Brand vs Admin User Roles
- **Status:** `completed`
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

### FEAT-003: Blind Manual Review Shareable Links for Testers
- **Status:** `ready_for_sprint`
- **Sprint:** Unassigned
- **Description:** Allow Admin users to generate secure, shareable review links for external testers to perform blind manual reviews of session videos without seeing pipeline results (AI score, verdict, explanation, or prompt metadata), logging unbiased human decisions directly into the evaluation pipeline.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & Pipeline): Implement tokenized review link generation in app/auth.py and app/main.py (POST /api/sessions/{session_id}/review-links) with configurable expiration and tester tags. Expose dedicated blind review endpoints: GET /review/blind/{token} (standalone lightweight review UI), GET /api/blind-review/{token}/videos, GET /api/blind-review/{token}/videos/{video_id}/card, and POST /api/blind-review/{token}/videos/{video_id}/decision. The blind card serializer completely omits all AI results (score, verdict, model reasoning, spoken summary, prompt metadata) at the backend API level so no pipeline outputs leak over the network. Decisions are written to runs/decisions.jsonl with mode='blind_card', capturing unbiased human decisions, elapsed time, and reviewer notes to directly feed app/evaluate.py.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): Enforce absolute data leakage prevention: AI scores, verdicts, and prompt templates are stripped on the server, not just hidden in CSS/JS. Ground truth answer keys and evaluation metrics are strictly forbidden from blind review endpoints (403 Forbidden). Tester decision notes must pass through app/guard.py injection screening before writing to decisions.jsonl. The blank-is-not-zero invariant must be strictly preserved: missing metrics in the blind review card remain None and display as 'not available'. Signed HMAC/JWT review tokens must enforce expiration and restrict access solely to the designated session.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Test suite in tests/test_blind_review_offline.py will validate: 1. Admin link generation and token issuance. 2. Expired or forged tokens return HTTP 401/403. 3. Payload sanitization: assert zero AI outputs (score, verdict, model reasoning, spoken_summary) in the blind card response. 4. Blind decision submission: verify human verdict (SCALE, DO_NOT_SCALE, DEFER_TO_HUMAN) records cleanly into decisions.jsonl with elapsed_ms and mode='blind_card'. 5. Security boundary: tester tokens are blocked from admin routes, prompt iterations, and ground truth. 6. Injection defense: malicious review notes in decision submissions are properly handled by guard.py.
- **Agreed Technical Strategy:** 1. Implement token generator and validator for blind review links in app/auth.py with session_id, role='tester', mode='blind', and expiry. 2. Add Admin endpoints to generate, list, and revoke review links in app/main.py. 3. Create sanitized blind card endpoint in app/pipeline.py and app/main.py that serves media, keyframes, transcripts, and metrics while strictly omitting pipeline score outputs. 4. Implement blind decision submission endpoint logging to runs/decisions.jsonl with injection validation via app/guard.py. 5. Build dedicated lightweight tester review interface in app/static/ (or accessible via /review/blind/{token}). 6. Add complete offline test suite in tests/test_blind_review_offline.py.

#### Acceptance Criteria
- [ ] Admin users can generate shareable review links with configurable expiration and tester label for any session
- [ ] Testers accessing the review link can view video clips, keyframes, transcripts, metrics, and campaign details without requiring full login
- [ ] The blind review API and UI strictly omit and strip all AI pipeline results (scores, verdicts, explanations, spoken summary, prompt versions)
- [ ] Testers can submit independent verdicts (SCALE, DO_NOT_SCALE, DEFER_TO_HUMAN), notes, and elapsed time per video
- [ ] Submitted decisions are recorded in decisions.jsonl tagged with mode='blind_card' and reviewer identifier
- [ ] Tester tokens are strictly barred from accessing admin endpoints, prompt versions, evaluations, and ground truth
- [ ] Reviewer notes submitted through tester links pass through app/guard.py injection defense
- [ ] All offline unit and integration tests pass without network or external dependencies

#### Test Plan
- tests/test_blind_review_offline.py: Verify token generation, validation, and expiration for review links
- tests/test_blind_review_offline.py: Assert total absence of AI scoring fields in blind card API response
- tests/test_blind_review_offline.py: Verify blind decision submission, decisions.jsonl schema, and guardrail validation
- tests/test_blind_review_offline.py: Verify 401/403 security boundaries preventing tester access to admin/ground-truth routes
- tests/test_integration_offline.py: Ensure zero regression across existing pipeline tests
- scripts/start.sh + curl: Live endpoint testing of review link generation, blind card retrieval, and decision submission

---
