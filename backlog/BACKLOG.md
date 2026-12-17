# PartGram Product Backlog

*Last updated: 2026-12-17T17:26:03.644923+00:00*

## Summary

| ID | Type | Priority | Title | Status | Sprint | Criteria |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **FEAT-001** | feature | - | Role-Based Access Control: Brand vs Admin User Roles | `completed` | sprint-1 | 7 criteria |
| **FEAT-002** | feature | - | Admin Session Execution Parity & Superuser Lifecycle Management | `completed` | sprint-2 | 8 criteria |
| **FEAT-003** | feature | - | Blind Manual Review Shareable Links for Testers | `completed` | sprint-2 | 8 criteria |
| **FEAT-004** | feature | - | Admin-Mandated Production Pipeline Prompt Configuration | `completed` | sprint-2 | 8 criteria |
| **FEAT-005** | feature | - | Normal User Dataset Upload & Admin-Prompt Pipeline Execution | `completed` | sprint-2 | 9 criteria |
| **FEAT-006** | feature | - | Brand Minimalist Execution UI & Admin-Controlled Model Infrastructure | `in_sprint` | sprint-5 | 7 criteria |
| **FEAT-007** | feature | - | CLI Evaluation Report Command with Tabular Run Performance Metrics | `completed` | - | 6 criteria |
| **FEAT-008** | feature | - | Interactive Username & Password Authentication Gateway and Session Logout | `completed` | sprint-3 | 7 criteria |
| **FEAT-009** | feature | - | Admin User Management and Role Assignment | `completed` | sprint-3 | 8 criteria |
| **FEAT-010** | feature | - | Mandatory JWT Authentication for Session Retrieval and Post-Login UI Loading | `completed` | sprint-4 | 6 criteria |
| **FEAT-011** | feature | - | Campaign Recap Generation Reliability, Prompt Version Resolution, and Resilient Media Assembly | `completed` | sprint-4 | 5 criteria |
| **BUG-001** | bug | P1 | Sessions list blocked while a pipeline runs: user cannot open a session to check its status | `in_sprint` | sprint-5 | 5 criteria |
| **FEAT-012** | feature | P2 | Admin assigns sessions to tester accounts and reviews each tester's inputs | `in_sprint` | sprint-6 | 6 criteria |
| **BUG-002** | bug | P1 | Brand users cannot see (and may not get) the admin-chosen production prompt | `in_sprint` | sprint-5 | 5 criteria |
| **FEAT-013** | feature | P2 | Admin Reports screen (separate from sessions) to generate evaluation tables via report_runs logic | `completed` | sprint-11 | 7 criteria |
| **BUG-003** | bug | P1 | Campaign recap video fails to generate from the app | `needs_clarification` | - | 4 criteria |
| **FEAT-014** | feature | P2 | Admin per-user overview: each user's sessions and the choices they made | `in_sprint` | sprint-6 | 6 criteria |
| **FEAT-015** | feature | P2 | Admin deletes a whole collection (parent + all child runs) via soft delete to trash | `in_sprint` | sprint-7 | 7 criteria |
| **FEAT-016** | feature | P2 | Admin bulk-deletes selected child runs of one collection (soft delete, reason recorded) | `in_sprint` | sprint-7 | 7 criteria |
| **FEAT-017** | feature | P2 | Admin Trash screen: see deleted sessions/runs/collections, restore them, purge permanently | `in_sprint` | sprint-7 | 7 criteria |
| **FEAT-018** | feature | P1 | Admin bulk runs from the Dashboard (multi-session, prompt/model, full or score-only) | `completed` | sprint-8 | 11 criteria |
| **FEAT-019** | feature | P1 | Admin: resume stopped runs, choosing Claude API or this machine | `completed` | sprint-9 | 11 criteria |
| **BUG-004** | bug | P1 | Stale stopped bulk job re-scores every video after its run was finished elsewhere | `completed` | sprint-10 | 3 criteria |
| **BUG-005** | bug | P2 | No API key check on a new paid bulk start | `completed` | sprint-10 | 2 criteria |
| **TEST-001** | test | P2 | Tests write temporary sessions into the real uploads/ folder | `completed` | sprint-10 | 2 criteria |
| **FEAT-020** | feature | P1 | Collection Dashboard: scope bulk job list and update top KPI tables from selected bulk job | `completed` | sprint-11 | 5 criteria |
| **FEAT-021** | feature | P1 | Admin All-Runs Evaluation Metrics Dashboard (sessions, collections, and bulk jobs) | `completed` | sprint-11 | 7 criteria |
| **FEAT-022** | feature | P2 | Redesign /reports Admin Screen for Visual Hierarchy, Scannability & Usability | `completed` | sprint-12 | 5 criteria |
| **FEAT-023** | feature | P2 | Add Mean Run Duration and Human Review Time to #/reports All-Runs Dashboard | `completed` | sprint-12 | 5 criteria |
| **CHORE-001** | chore | P0 | Encrypted, verified backup of uploads/ on the external drive | `completed` | sprint-13 | 5 criteria |
| **FEAT-024** | feature | P1 | Local Docker stack (Postgres, mock S3, app) started by /run-local | `completed` | sprint-13 | 5 criteria |
| **FEAT-025** | feature | P1 | Storage layer: users and session data in Postgres, media in S3 | `completed` | sprint-13 | 5 criteria |
| **CHORE-002** | chore | P1 | Import existing sessions and users, then verify every file | `completed` | sprint-13 | 4 criteria |
| **SEC-001** | security | P1 | Replace the hard-coded default JWT secret | `completed` | sprint-13 | 3 criteria |
| **CHORE-003** | chore | P2 | Cutover: password document on the Desktop, then remove uploads/ from the Mac | `completed` | sprint-13 | 4 criteria |
| **SEC-002** | security | P1 | Deleted or demoted users keep access until their token expires | `completed` | sprint-15 | 2 criteria |
| **SEC-003** | security | P1 | GET /api/auth/users lists every account without login | `completed` | sprint-15 | 1 criteria |
| **PERF-001** | perf | P1 | Slow runs list and evaluations: session.json re-read ~41,000 times, results not persisted | `completed` | - | 3 criteria |
| **FEAT-026** | feature | P2 | Bento redesign of the review card, Evaluation results, collection Dashboard and Recap | `completed` | sprint-14 | 9 criteria |
| **SEC-004** | security | P1 | Blind review cards send AI notes to the reviewer's browser | `completed` | sprint-14 | 2 criteria |
| **SEC-005** | security | P1 | Admin routes work without a login | `completed` | sprint-15 | 3 criteria |
| **BUG-006** | bug | P0 | Encrypted backup built on the exFAT drive turned into zeros after a remount | `completed` | sprint-15 | 3 criteria |
| **FEAT-027** | feature | P2 | Admin form to enter a new prompt on the Prompts page | `ready_for_sprint` | - | 8 criteria |
| **FEAT-028** | feature | - | Sessions screen, menu and sign-in in the new design | `completed` | - | 4 criteria |
| **FEAT-029** | feature | - | Dataset, Prompts, Reports, Users, Trash and Stopped runs in the tile layout | `completed` | - | 4 criteria |

## Ticket Details

### FEAT-001: Role-Based Access Control: Brand vs Admin User Roles
- **Type:** feature
- **Priority:** Unset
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
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-2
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
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-2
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

### FEAT-004: Admin-Mandated Production Pipeline Prompt Configuration
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-2
- **Description:** Allow Admin users to designate and enforce a global production prompt version (from the validated P6-family prompt library) that all non-admin users (such as Brand users) will strictly use when executing the scoring pipeline, preventing unauthorized prompt overrides and ensuring quality governance.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & Pipeline): Extend uploads/_prompts/library.json to persist system_default_prompt managed via Admin-only endpoint POST /api/prompt-versions/set-production. In app/prompt_versions.py, update default prompt resolution so sessions and pipeline execution default to this designated production prompt. In app/main.py, enforce that non-admin (Brand) users calling /api/videos/{video_id}/process or /api/process-all run strictly with the Admin-mandated prompt; reject or ignore custom prompt query overrides from non-admin callers (HTTP 403 Forbidden). In app/static/, provide an Admin control to 'Set as Production Prompt' and render a locked prompt badge for Brand users showing the active production version.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): Enforce prompt immutability and adoption gating: P5 cannot be set as the production prompt (fixed text-only baseline). A prompt version can only be designated as production if it has passed adoption validation (beats baseline) or includes a logged admin override reason (>= 10 characters). Pipeline execution with the production prompt must strictly respect all repo invariants: blank-is-not-zero, post-model rule guards (< 48h, reach < 1,000 -> DEFER_TO_HUMAN), and prompt injection screening in app/guard.py. Cache keys under score_<prompt_id>.json remain version-isolated.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Offline test suite in tests/test_mandated_prompt_offline.py will verify: 1. Admin successfully sets production prompt version; 2. Brand user attempting to set production prompt receives HTTP 403 Forbidden; 3. When a Brand user triggers pipeline execution, the system strictly executes the Admin-mandated prompt; 4. Brand user attempting to override with custom prompt parameter receives HTTP 403 Forbidden; 5. Newly created sessions automatically inherit the active production prompt; 6. Attempting to set P5 as production prompt is rejected with 400/409; 7. Regression check in tests/test_integration_offline.py.
- **Agreed Technical Strategy:** 1. Add system_default_prompt attribute to uploads/_prompts/library.json with getter/setter in app/prompt_versions.py. 2. Create Admin-gated endpoint POST /api/prompt-versions/set-production in app/main.py. 3. Enforce production prompt in pipeline process endpoints, restricting prompt overrides to Role.ADMIN. 4. Auto-assign the system default prompt to newly created sessions. 5. Update UI in app/static/ to display production status and lock prompt selector for non-admin roles. 6. Implement comprehensive offline tests in tests/test_mandated_prompt_offline.py.

#### Acceptance Criteria
- [ ] Admin users can designate any valid, adopted P6-family prompt version as the system production prompt
- [ ] Non-admin (Brand) users executing pipeline processing strictly run with the Admin-mandated production prompt
- [ ] Non-admin attempts to pass custom prompt parameters to pipeline execution endpoints are rejected with HTTP 403 Forbidden
- [ ] Brand users cannot modify or set the system production prompt (HTTP 403 Forbidden)
- [ ] Newly created sessions automatically initialize with the active Admin-mandated production prompt
- [ ] P5 baseline prompt cannot be set as the production prompt (HTTP 400/409)
- [ ] The Admin UI provides an explicit action to promote an adopted prompt to Production, and Brand UI indicates the enforced prompt version
- [ ] All offline unit and integration tests pass without network or external dependencies

#### Test Plan
- tests/test_mandated_prompt_offline.py: Verify Admin setting system production prompt and persistence in library.json
- tests/test_mandated_prompt_offline.py: Verify 403 Forbidden when Brand user attempts to configure production prompt
- tests/test_mandated_prompt_offline.py: Verify pipeline runs by Brand users execute strictly using the mandated prompt
- tests/test_mandated_prompt_offline.py: Verify 403 Forbidden when Brand user attempts to override prompt parameter
- tests/test_mandated_prompt_offline.py: Verify rejection of P5 as production prompt
- tests/test_integration_offline.py: Ensure zero regressions across existing pipeline offline tests
- scripts/start.sh + curl: Live endpoint testing of production prompt configuration and enforced execution

---

### FEAT-005: Normal User Dataset Upload & Admin-Prompt Pipeline Execution
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-2
- **Description:** Enable normal (Brand) users to upload campaign datasets through a streamlined interface and execute the end-to-end scoring pipeline automatically bound to the Admin-mandated production prompt, with strict tenant isolation, data contract validation, and zero access to prompt editing or ground truth.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & Pipeline): Build a self-service upload and pipeline execution flow in app/main.py and app/static/. When a authenticated Brand user creates a session via POST /api/sessions/create or uploads CSVs via POST /api/sessions/{session_id}/upload, the session is created under uploads/<session_id>/ tagged with owner_id and automatically initialized with prompts.active set to pv.system_default() (the Admin production prompt). Normal users can trigger full processing via POST /api/videos/{video_id}/process or POST /api/process-all without supplying prompt parameters. Provide live pipeline progress polling via GET /api/sessions/{session_id}/status and render the review deck. In app/static/, present a dedicated Brand view with dataset validation feedback, an informative 'Enforced Production Prompt' indicator, pipeline execution controls, and review card navigation, while hiding all prompt tuning, ground truth, and admin settings.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): Strictly enforce repo invariants throughout the normal user journey: 1. Invariant tenant isolation: Brand users can only access and run sessions matching their owner_id. 2. Prompt enforcement: Pipeline execution strictly uses the Admin-mandated prompt; passing custom prompt parameters returns HTTP 403 Forbidden. 3. Data contract: Uploaded CSVs must conform strictly to data-template headers with blank-is-not-zero (missing values remain None). 4. Post-model rule guard (< 48h, reach < 1,000, missing metrics -> DEFER_TO_HUMAN) executes in code. 5. Injection defense: Dataset captions, comments, and reviewer notes are screened via app/guard.py. 6. Ground truth isolation: Normal users are strictly barred from ground truth routes.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Offline test suite in tests/test_normal_user_pipeline_offline.py will verify: 1. Brand user uploads valid CSVs and session initializes with brand owner_id and Admin-mandated prompt; 2. Malformed CSVs return HTTP 422 with actionable column errors; 3. Normal user triggers pipeline execution and fake LLM receives the Admin-mandated prompt template; 4. Normal user attempting prompt override parameter receives HTTP 403 Forbidden; 5. Tenant isolation: Brand user A blocked from viewing or executing Brand user B sessions; 6. Normal user blocked from prompt-versions and ground truth endpoints (HTTP 403); 7. Zero regression on tests/test_integration_offline.py.
- **Agreed Technical Strategy:** 1. Implement scoped dataset upload endpoint in app/main.py and app/dataset.py validating schema against data-template headers and associating owner_id. 2. Auto-bind the Admin-mandated production prompt from uploads/_prompts/library.json to newly created sessions. 3. Update pipeline run endpoints (/api/process-all, /api/videos/{id}/process) to execute using the session's bound prompt for normal users while rejecting prompt override attempts with HTTP 403. 4. Build a dedicated Brand user experience in app/static/ with dataset uploader, progress tracker, and review deck. 5. Enforce tenant isolation and block normal users from admin-only routes. 6. Implement comprehensive offline tests in tests/test_normal_user_pipeline_offline.py.

#### Acceptance Criteria
- [ ] Normal (Brand) users can upload campaign datasets (CSVs/media) and create isolated sessions tagged with their owner_id
- [ ] Newly uploaded sessions automatically inherit and bind the Admin-mandated production prompt
- [ ] Normal users can trigger end-to-end pipeline execution (media extraction, Whisper transcription, vision, scoring, rule guard) with a single click
- [ ] Pipeline execution for normal users strictly runs using the Admin-mandated prompt, rejecting custom prompt overrides with HTTP 403 Forbidden
- [ ] Uploaded datasets are strictly validated against data-template schemas, returning descriptive HTTP 422 errors for invalid headers or data
- [ ] Normal users can view review cards and submit review decisions only for videos in their own sessions
- [ ] Normal users are strictly barred from viewing or editing prompt versions, ground truth answer keys, and system evaluations
- [ ] All repo invariants (blank-is-not-zero, post-model rule guards, prompt injection defense) are enforced during normal user runs
- [ ] All offline unit and integration tests pass without network or external dependencies

#### Test Plan
- tests/test_normal_user_pipeline_offline.py: Verify dataset upload, owner_id tagging, and automatic binding of Admin production prompt
- tests/test_normal_user_pipeline_offline.py: Verify CSV schema validation and HTTP 422 response for malformed headers
- tests/test_normal_user_pipeline_offline.py: Verify normal user pipeline execution triggers fake LLM with Admin-mandated prompt
- tests/test_normal_user_pipeline_offline.py: Verify 403 Forbidden on prompt override attempts and cross-tenant session access
- tests/test_normal_user_pipeline_offline.py: Verify 403 Forbidden on admin-only routes (prompt iteration, ground truth upload)
- tests/test_integration_offline.py: Ensure zero regression across existing offline tests
- scripts/start.sh + curl: Live endpoint testing of normal user upload, pipeline execution, and review card flow

---

### FEAT-006: Brand Minimalist Execution UI & Admin-Controlled Model Infrastructure
- **Type:** feature
- **Priority:** Unset
- **Status:** `in_sprint`
- **Sprint:** sprint-5
- **Description:** Simplify the Brand user interface to display exclusively the active model badge and the Run Pipeline button, strictly centralizing all infrastructure governance (LLM provider, model choice, prompt version, and execution target: local machine vs cloud API) under Admin-only configuration.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & Pipeline): Protect PUT /api/llm with require_role(Role.ADMIN) so only Admins can configure the LLM provider, model, and execution target. Classify providers into execution modes (cloud_api: Anthropic, OpenAI, Gemini; local_machine: Ollama, local OpenAI-compatible, Claude Code CLI). Expose GET /api/llm/status providing read-only model and execution target metadata for Brand users. In app/static/, for Brand users, completely hide the LLM configuration accordion, provider radios, base URL settings, and prompt iterations, rendering only a clean read-only badge (e.g. 'Model: claude-sonnet-4-6 · Cloud API') and the prominent 'Run Pipeline' button.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): Enforce strict security and cost governance: Brand users are completely barred from changing LLM providers, models, or endpoints (HTTP 403 Forbidden), eliminating runaway API spending or unauthorized model switching. The provider abstraction in app/llm.py remains unchanged, and cached runs remain isolated under runs/<video_id>/llm/<model_id>/score_<prompt_id>.json. All repo invariants (blank-is-not-zero, post-model rule guards, prompt injection screening) remain actively enforced during both cloud API and local machine runs. Offline tests strictly use fakes without paid API keys.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Offline test suite in tests/test_model_governance_offline.py will verify: 1. Admin successfully updates LLM provider, model, and execution target via PUT /api/llm; 2. Brand user calling PUT /api/llm is rejected with HTTP 403 Forbidden; 3. Brand user calling GET /api/llm/status receives read-only model information; 4. Brand user pipeline runs strictly execute against the Admin-configured model and execution target; 5. UI tests verify that non-admin views do not render provider selection inputs; 6. Zero regressions on existing 323 offline pytest tests.
- **Agreed Technical Strategy:** 1. Secure PUT /api/llm in app/main.py with require_role(Role.ADMIN), rejecting non-admin modification attempts with HTTP 403. 2. Enhance GET /api/llm and add GET /api/llm/status to provide execution mode classification (cloud_api vs local_machine). 3. Ensure Brand sessions automatically inherit and execute the Admin-configured LLM provider and model. 4. Streamline app/static/index.html and app/static/app.js to hide infrastructure controls for Brand users, displaying only the active model badge and the primary Run Pipeline button. 5. Implement comprehensive offline tests in tests/test_model_governance_offline.py.

#### Acceptance Criteria
- [ ] Only Admin users can modify the LLM provider, model, and execution target (local machine vs cloud API)
- [ ] Brand users attempting to update LLM configuration via PUT /api/llm receive HTTP 403 Forbidden
- [ ] Brand users can view read-only active model details and execution mode indicator
- [ ] The Brand UI displays only the active model badge and the primary Run Pipeline button, hiding all model/provider configuration forms and prompt selectors
- [ ] Pipeline execution triggered by Brand users strictly runs using the Admin-mandated model and execution target
- [ ] All repo invariants (blank-is-not-zero, post-model rule guards, prompt injection defense, offline fakes) are maintained
- [ ] All offline unit and integration tests pass without external network or paid API dependencies

#### Test Plan
- tests/test_model_governance_offline.py: Verify Admin successfully sets LLM provider, model, and execution mode
- tests/test_model_governance_offline.py: Verify Brand user receives HTTP 403 Forbidden on PUT /api/llm
- tests/test_model_governance_offline.py: Verify read-only status endpoint returns current model and execution mode
- tests/test_model_governance_offline.py: Verify pipeline runs by Brand users execute strictly using the Admin-configured model
- tests/test_integration_offline.py: Ensure zero regressions across full test suite
- scripts/start.sh + curl: Live endpoint testing of model configuration and role-based permissions on localhost

---

### FEAT-007: CLI Evaluation Report Command with Tabular Run Performance Metrics
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** Unassigned
- **Description:** Provide a command-line tool (scripts/report_runs.py) that reads session run outputs and cached scores, computes comprehensive classification performance metrics (Accuracy, Recall, Precision, F1-score, TP, FP, FN, TN) against ground truth expected verdicts and real CAC outcomes, and renders structured, readable tables in ASCII and Markdown formats.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & CLI): Implement scripts/report_runs.py accepting session_id, --format (table|markdown|json), --prompt, and --out arguments. Integrate with app/evaluate.py (evaluate.run with run_missing=False) to extract classification confusion metrics, per-video verdict breakdowns, feature extraction accuracy, and timing statistics. Format output into clean, structured ASCII terminal tables (and GitHub-flavored Markdown tables) displaying Executive Summary, Classification Performance Matrix (Accuracy, Precision, Recall, F1, TP, FP), Per-Video Verdict Details, and Feature Extraction Accuracy.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails): Enforce core repo invariants: 1. Ground truth isolation: All answer key lookups occur exclusively through app/evaluate.py; the CLI never parses ground truth CSVs directly. 2. Blank-is-not-zero: Missing scores, outcomes, or metrics remain None and render as 'N/A' rather than 0 or 0.0%, preventing divide-by-zero errors. 3. Zero paid API calls: Default execution strictly relies on cached run JSONs in runs/<video_id>/, requiring no active API key or network access. 4. Untrusted input protection: Any displayed model explanations or reviewer notes pass through guard.sanitize_plain().
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Build offline test suite in tests/test_report_runs_offline.py validating: 1. CLI correctly calculates and formats Accuracy, Recall, Precision, and F1 across P5 and P6 runs; 2. Markdown output matches valid GFM table syntax; 3. Sessions with missing metrics or partial runs handle None values gracefully without crashing; 4. Helpful warning displayed when a session lacks ground truth; 5. CLI exit codes (0 for success, non-zero for invalid session/arguments); 6. Zero regressions across the existing 323 offline pytest tests.
- **Agreed Technical Strategy:** 1. Implement scripts/report_runs.py utilizing argparse and app.config/app.evaluate modules. 2. Build table formatting helpers to format ASCII grid tables and Markdown tables without external heavyweight dependencies. 3. Connect evaluate.classification and verdict_metrics to display Accuracy, Recall, Precision, F1, TP, FP, FN, TN for P5 text-only and P6 multimodal against both Expected Verdict and CAC Outcome. 4. Include per-video breakdown and feature extraction accuracy tables. 5. Write comprehensive offline tests in tests/test_report_runs_offline.py.

#### Acceptance Criteria
- [ ] CLI command can be executed via python scripts/report_runs.py <session_id> with optional --format (table|markdown|json)
- [ ] Displays a comprehensive classification performance table with Accuracy, Precision, Recall, F1, TP, FP, FN, and TN
- [ ] Compares P5 baseline and P6 multimodal prompts against both Ground Truth expected verdicts and CAC business outcomes
- [ ] Includes per-video breakdown table displaying video ID, scenario, scores, verdicts, rule overrides, and ground truth
- [ ] Strictly adheres to blank-is-not-zero, rendering missing metrics and un-scaled CAC outcomes as 'N/A' without math errors
- [ ] Runs 100% offline from cached run artifacts with zero external API calls or network access

#### Test Plan
- tests/test_report_runs_offline.py: Verify CLI execution and metric computation for accuracy, recall, precision, and F1
- tests/test_report_runs_offline.py: Verify terminal ASCII and Markdown table output formatting
- tests/test_report_runs_offline.py: Verify handling of partial runs, un-scored videos, and sessions without ground truth
- tests/test_integration_offline.py: Full regression test run across existing offline test suite

---

### FEAT-008: Interactive Username & Password Authentication Gateway and Session Logout
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-3
- **Description:** Replace the prototype auto-login dropdown with a dedicated login gateway modal requiring valid username/email and password credentials to access PartGram. Introduce session lifecycle management, persistent JWT authentication, topbar user profile display with role badge, and a secure Logout capability that returns users to the login gateway.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & UI Lead): Enhance app/auth.py to support lookup by either username/handle (e.g. 'admin', 'nike') or email ('admin@partgram.ai'). Build a dedicated login modal overlay in app/static/index.html and app/static/app.js. When unauthenticated, lock the dashboard view and prompt for credentials. On successful POST /api/auth/login, persist token/user in localStorage, close modal, and render the role-appropriate dashboard view. In the top navigation bar, replace the prototype switcher with the authenticated user profile (Name, Role Chip, and 'Log Out' button). On logout, clear storage, revoke UI state, and reopen login modal.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Guardrails Lead): Security & Invariant verification: 1. Keep password hashing strictly offline and secure using PBKDF2-HMAC-SHA256 with salt in data/users.json; no plain passwords in logs or storage. 2. Ground truth isolation: Unauthenticated users or Brand users cannot access ground truth files or evaluation routes (401/403 enforced by FastAPI dependencies). 3. Injection defense: Sanitize username/password inputs using app/guard.py before authentication lookups. 4. Blank-is-not-zero: User models preserve None fields without coercion. 5. Automated test safety: Preserve auto_auth_for_legacy_tests in tests/conftest.py so offline automated pytest suites run without interactive login gates.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Offline test plan in tests/test_auth_login_ui_offline.py covering: 1. Successful login via both shorthand username ('admin') and email ('admin@partgram.ai') with password 'partgram123'; 2. Rejection of invalid credentials with 401 and meaningful error message; 3. Logout action clears token and denies protected route access; 4. HTML/JS static verification ensuring login modal elements (inputs, submit button, error banner) and logout button exist; 5. Role-gated view rendering (Admin sees prompts and eval tabs; Brand sees only datasets/reviews); 6. Zero regressions across all existing offline pytest tests.
- **Agreed Technical Strategy:** 1. Update app/auth.py authenticate_user to resolve either username handle (user_admin/admin) or email. 2. In app/static/index.html, construct the login modal overlay (#login-modal) with username/email input, password input, error banner, and quick-fill demo chips. Replace #user-switcher with logged-in user display and #btn-logout. 3. In app/static/app.js, implement checkAuthOnLoad(), showLoginModal(), handleLoginSubmit(), and handleLogout(). Guard main view rendering until authentication succeeds. 4. In app/static/style.css, add modal backdrop, dialog, form styling, and logout button styles. 5. Write comprehensive offline tests in tests/test_auth_login_ui_offline.py.

#### Acceptance Criteria
- [ ] Unauthenticated visitors are presented with the login gateway before accessing the dashboard
- [ ] Users can authenticate using either username/handle (e.g., 'admin') or email address with their password
- [ ] Invalid credentials display a user-friendly error message without revealing sensitive internal details
- [ ] Successful authentication sets JWT token and loads role-appropriate interface (Admin vs Brand)
- [ ] Top navigation bar displays active user profile (Name, Role badge) and a functional 'Log Out' button
- [ ] Logging out clears credentials from storage and immediately redirects/resets to the login gateway
- [ ] All offline pytest tests and repo invariants pass with zero network or paid API calls

#### Test Plan
- tests/test_auth_login_ui_offline.py: Offline tests for username/email authentication, invalid credentials, and logout flow
- tests/test_auth_rbac_offline.py: Verify existing RBAC and session isolation remain fully functional
- tests/test_sessions_ui.py: Verify HTML/JS structure for login modal, inputs, and logout button
- scripts/start.sh + curl: Live verification of login and logout API flows on localhost:8000

---

### FEAT-009: Admin User Management and Role Assignment
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-3
- **Description:** Provide an administrative interface and REST API endpoints enabling Admin users to create new user accounts, assign and reassign roles (admin, brand, tester), configure brand affiliations, and manage user lifecycles with self-lockout prevention.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Senior Dev 1 (Architecture & API Lead): Implement user management repository in app/auth.py (save_users, create_user, update_user, delete_user). Add admin endpoints in app/main.py: GET /api/admin/users, POST /api/admin/users, PUT /api/admin/users/{user_id}, DELETE /api/admin/users/{user_id}, guarded by require_admin. In the frontend, introduce a dedicated 'Users' tab in app/static/index.html (visible only to Admin) with a user list table, user creation modal, and role reassignment controls in app/static/app.js.
- **Dev 2 (Invariants & Edge Cases):** Senior Dev 2 (Invariants & Security Lead): 1. Gating & RBAC: Strictly enforce require_admin on all user management routes (401 unauth, 403 brand). 2. Self-lockout prevention: Block admin users from deleting or demoting their own active account. 3. Password safety: Passwords hashed strictly via PBKDF2-HMAC-SHA256; password hashes are never returned in API payloads. 4. Untrusted input protection: Sanitize name, email, and brand_name inputs using guard.sanitize_plain. 5. Blank is not zero: Missing brand_name remains None. 6. Test isolation: Tests must isolate data/users.json using tmp_path to prevent persistent file contamination.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Offline test suite in tests/test_user_management_offline.py covering: 1. Admin creates user with email, name, role, password; 2. Newly created user successfully logs in via /api/auth/login with assigned role; 3. Non-admin users attempting to access /api/admin/users receive 403 Forbidden; 4. Rejection of duplicate email addresses and invalid roles (400/422); 5. Role update successfully promotes/demotes role; 6. Admin self-deletion attempt is rejected; 7. UI elements for Users tab and creation form verified; 8. Zero regressions across existing offline test suite.
- **Agreed Technical Strategy:** 1. Add user persistence helpers (save_users, create_user, update_user_role, delete_user) and Pydantic schemas in app/auth.py. 2. Implement /api/admin/users CRUD endpoints in app/main.py guarded by require_admin. 3. Add Users navigation tab and user management panel in app/static/index.html and app/static/app.js. 4. Implement offline test suite in tests/test_user_management_offline.py. 5. Verify live API behavior with scripts/start.sh and curl.

#### Acceptance Criteria
- [ ] Only authenticated Admin users can access user management endpoints; Brand and unauthenticated requests return 403/401
- [ ] Admin users can create new accounts with email, full name, role (admin, brand, tester), optional brand name, and password
- [ ] Duplicate email addresses or malformed user inputs return clear 400/422 validation errors
- [ ] Newly created users can immediately log in via /api/auth/login and obtain valid JWT tokens with their assigned role
- [ ] Admin users can update and reassign user roles and brand affiliations
- [ ] Self-lockout guard prevents an admin from deleting or demoting their own active user account
- [ ] Password hashes use PBKDF2-HMAC-SHA256 and are never exposed in API response payloads
- [ ] Frontend includes a dedicated Users tab visible exclusively to Admin users for viewing and managing accounts

#### Test Plan
- tests/test_user_management_offline.py: Verify CRUD operations, validation rules, self-deletion guard, and RBAC permissions
- tests/test_auth_rbac_offline.py: Ensure newly assigned roles correctly enforce session scoping and endpoint permissions
- tests/test_sessions_ui.py: Verify UI structure for Users tab and creation modal
- scripts/start.sh + curl: Live endpoint verification on localhost:8000 for user creation, login, and role updates

---

### FEAT-010: Mandatory JWT Authentication for Session Retrieval and Post-Login UI Loading
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-4
- **Description:** Ensure all session listings and lifecycle operations require authenticated JWT Bearer credentials. Prevent unauthenticated callers from listing sessions (returning HTTP 401), and defer frontend session data fetching in app.js until after the user successfully completes interactive login or verifies an active JWT session.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Dev 1 (Architecture & API Lead): In app/main.py, update /api/sessions and /api/collections to require Depends(auth.get_current_user) instead of get_current_user_optional, returning 401 for unauthenticated calls. In app/static/app.js, remove pre-authentication invocations of renderHome() on initial page load; wire renderHome() and session fetching exclusively within initAuth() following successful JWT authentication or token verification via /api/auth/me.
- **Dev 2 (Invariants & Edge Cases):** Dev 2 (Invariants & Security Lead): 1. Security & Privacy: No session metadata, campaigns, or video counts leak to unauthenticated users. 2. Tenant Scoping: Authenticated Brand users only receive sessions matching their brand owner ID, while Admins view all sessions. 3. Invariant Preservation: P5 baseline immutability, blank-is-not-zero, and locked ground truth remain strictly preserved. 4. Test Safety: Ensure tests/conftest.py legacy overrides allow automated test modules to query /api/sessions without requiring interactive UI logins.
- **QA (Testability & Acceptance):** QA Lead (Quality & Testability): Offline test suite in tests/test_auth_rbac_offline.py verifying: 1. Unauthenticated GET /api/sessions returns 401 Unauthorized; 2. Expired or invalid JWT returns 401; 3. Valid Admin JWT returns all sessions; 4. Valid Brand JWT returns only owned sessions; 5. UI tests in tests/test_sessions_ui.py verifying session data fetching is deferred until post-login; 6. Live API verification with curl.
- **Agreed Technical Strategy:** 1. Protect /api/sessions and /api/collections with Depends(auth.get_current_user) in app/main.py. 2. Defer renderHome() and session fetching in app/static/app.js until JWT authentication is established. 3. Update offline test suites to verify strict 401 gating on unauthenticated session requests. 4. Verify live behavior on localhost:8000 with curl.

#### Acceptance Criteria
- [ ] Unauthenticated GET /api/sessions requests return HTTP 401 Unauthorized with standard Bearer challenge
- [ ] Unauthenticated GET /api/collections requests return HTTP 401 Unauthorized
- [ ] Authenticated Admin users retrieve all sessions with valid JWT token
- [ ] Authenticated Brand users retrieve only their owned sessions with valid JWT token
- [ ] Frontend app.js does not fetch /api/sessions or render session list until JWT authentication is verified
- [ ] Logging out clears sessions from view and requires interactive re-login before sessions reload

#### Test Plan
- tests/test_auth_rbac_offline.py: Verify 401 gating on unauthenticated /api/sessions and tenant filtering with valid JWT
- tests/test_sessions_ui.py: Verify UI lifecycle and deferred session fetching in app.js
- scripts/start.sh + curl: Live verification of 401 unauthenticated and 200 with JWT Bearer token on localhost:8000

---

### FEAT-011: Campaign Recap Generation Reliability, Prompt Version Resolution, and Resilient Media Assembly
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** sprint-4
- **Description:** Fix and enhance the campaign recap video generation pipeline (/api/campaigns/{campaign_id}/recap and UI Recap tab). Resolve scoring stage dynamically using the session run prompt version (P6.x) instead of hardcoded P6 baseline, implement deterministic fallback narration if LLM script generation fails or hallucinates numbers, ensure resilient audio synthesis fallback when TTS/say is unavailable or producing 0 bytes, and improve UI progress feedback and error surfacing.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Enable prompt_id resolution in recap.select(), recap.build(), and pipeline.status() by honoring runs.view_prompt() and pv.active(); pass prompt_id through GET /api/campaigns and POST /api/campaigns/{campaign_id}/recap; associate generated recap metadata with the active prompt version; ensure session context is verified.
- **Dev 2 (Invariants & Edge Cases):** Enforce repo invariants: blank metrics render as N/A never 0; injection defense via guard.defuse(); zero paid API call fallback in offline mode; provide deterministic template-based script generator if LLM fails or invents numbers; implement safe WAV fallback if speech synthesis generates empty audio.
- **QA (Testability & Acceptance):** Create comprehensive offline test suite tests/test_recap_offline.py covering: dynamic prompt stage resolution (P6.2/P6.4), fallback script generation, zero-duration audio fallback, GET /api/campaigns scored count accuracy, POST recap 200 payload verification, and UI button enabled states.
- **Agreed Technical Strategy:** 1. Update recap.select() and recap.build() to accept optional prompt_id and default to runs.view_prompt() or pv.active(). 2. Update list_campaigns() and pipeline.status() to reflect actual scored prompt stage so UI button is not wrongly disabled. 3. Add deterministic template fallback in write_script() when LLM fails or exceeds retry attempts. 4. Add duration-based silent WAV synthesis fallback in genmedia.speak() if output is empty. 5. Enhance UI recap tab with loading states, clear error messages, and prompt version selector.

#### Acceptance Criteria
- [ ] Recap generation succeeds for sessions scored with any P6-family prompt version (e.g. P6.2, P6.4) without 409 NotReady
- [ ] GET /api/campaigns returns accurate scored video count matching the session run prompt version, enabling Generate recap button
- [ ] Fallback script narration activates seamlessly if LLM complete() raises an exception or invents numbers
- [ ] Recap video assembly succeeds even if TTS/say produces 0-duration audio by synthesizing duration-matched audio
- [ ] UI Recap tab displays human-readable progress during generation and detailed error message if generation fails

#### Test Plan
- Unit tests in tests/test_recap_offline.py for prompt stage resolution in select() and build()
- Integration tests for POST /api/campaigns/{campaign_id}/recap verifying video.mp4, recap.vtt, chart.png generation
- Fallback tests for script generation and audio synthesis under failure conditions
- UI template tests verifying button enabling logic and error container rendering

---

### BUG-001: Sessions list blocked while a pipeline runs: user cannot open a session to check its status
- **Type:** bug
- **Priority:** P1
- **Status:** `in_sprint`
- **Sprint:** sprint-5
- **Description:** While any pipeline/iteration job runs, clicking a session on the home Sessions list fails with 'Could not open: the pipeline is running; wait for it to finish'. Users must be able to enter any session at any time (at least read-only) to see its status and progress, including the session whose run is in progress.
- **Affected:** app/main.py, app/jobs.py, app/dataset.py, app/config.py, app/pipeline.py, app/ingest.py, app/static/app.js
- **Related:** FEAT-010

#### Bug Report
- **Severity:** medium
- **Expected:** User can open any session from the Sessions list at any time and see its status; running job keeps writing to its own session
- **Actual:** POST /api/sessions/{id}/open -> 409 {'detail': 'the pipeline is running; wait for it to finish'}; UI shows 'Could not open: the pipeline is running; wait for it to finish'
- **Steps to reproduce:**
  1. Log in, open a session with videos and click Start pipeline
  2. Go back to home Sessions list while the job is running
  3. Click any session (including the running one) -> 'Could not open: the pipeline is running; wait for it to finish'

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Root cause: app/main.py:612 open_session calls _not_while_running() (main.py:122) -> 409. The lock exists because the server has one global active session: dataset._activate (dataset.py:340) -> config.activate swaps config.DATA/RUNS, clears ingest.load_inputs cache and calls jobs.reset(). The job thread (jobs._run -> pipeline.process) reads config.RUNS/DATA lazily, so switching mid-run would redirect writes of the running job into another session. Fix: pin the job to its session (capture dataset_id/paths at jobs.start, record it in _state['session_id']; pipeline/ingest stage paths resolved from the pinned folder, not the mutable global), make jobs.reset() a no-op for a job of another session (already no-op while running, keep), then allow open while running. Frontend openSession (app.js:362) must also tolerate flushDraft/PUT /api/session refusal.
- **Dev 2 (Invariants & Edge Cases):** Invariants: never let a running job write into a different session's runs/ (score caches, locked ground truth, decisions); locked GT and evaluate.py untouched; no LLM/provider change. While a job runs, mutating routes (regenerate, upload, copy, delete, adopt, start) stay 409; only open/read becomes allowed. Opening another session while a job runs = read-only view of that session; the running session's card/progress keeps polling /api/pipeline status. Edge cases: opening the running session itself, opening a child of the same collection, ingest.load_inputs lru_cache shared across threads (must key by folder), job finishing after user switched (on_finish/iteration freeze and runs.py run record must target the pinned session), multi-user JWT access check still applied.
- **QA (Testability & Acceptance):** Regression test fails before fix (409 on open while jobs.running) and passes after; plus isolation test: start fake job on session A, open session B mid-run, assert all job outputs land in A/runs and B is untouched; mutating routes still 409 while running.
- **Agreed Technical Strategy:** Pin each job to the session it was started in (session_id + resolved DATA/RUNS captured at jobs.start, used by the job thread instead of the mutable config globals). Remove _not_while_running() from POST /api/sessions/{id}/open only. UI: session list stays clickable during a run; inside a non-running session show a 'pipeline running in <session>' banner with mutating buttons disabled; inside the running session show live progress.

#### Acceptance Criteria
- [ ] While a pipeline or iteration runs, clicking any session in the Sessions list opens it (200), no 'pipeline is running' error
- [ ] Opening the running session shows live job progress (done/total, per-video state)
- [ ] Opening another session mid-run never changes where the running job writes: all score caches, run record and iteration freeze land in the job's session
- [ ] Mutating routes (dataset regenerate/upload, copy, delete, adopt, start pipeline) still return 409 while a job runs
- [ ] Session access control (JWT owner/admin check) still enforced on open

#### Test Plan
- Offline: monkeypatch jobs.running -> True, POST /api/sessions/{id}/open returns 200 (fails today with 409)
- Offline isolation: start a job with fake pipeline.process that blocks on an Event on session A, open session B, release, assert files only under uploads/A/runs
- Offline: copy/delete/start still 409 while running
- UI (tests/test_sessions_ui.py style): session items not disabled while state.job.running; banner rendered

---

### FEAT-012: Admin assigns sessions to tester accounts and reviews each tester's inputs
- **Type:** feature
- **Priority:** P2
- **Status:** `in_sprint`
- **Sprint:** sprint-6
- **Description:** As a super admin (role admin) I want to assign a session to a registered tester user so that the tester can log in, see only the sessions assigned to them, enter blind decisions / manual review there, and I can see that tester's inputs per session (verdicts, notes, elapsed time, submitted status) next to the AI verdict. Today testers only exist as anonymous FEAT-003 review-link tokens with a free-text name; there is no assignment, no tester login view and no per-tester inputs view.
- **Affected:** app/main.py, app/auth.py, app/dataset.py, app/static/app.js, app/static/blind_review.html
- **Related:** FEAT-003, FEAT-009, FEAT-001, BUG-001

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Strategy: store assignments in session.json as 'assignees': [{user_id, assigned_by, assigned_at}] (dataset.py, same pattern as owner_id). Admin endpoints in main.py: POST/DELETE /api/sessions/{id}/assignees (require_role(ADMIN), target must be an existing user with Role.TESTER from data/users.json via auth.py), GET /api/sessions/{id}/tester-inputs?user_id= returning that tester's decisions.jsonl rows (mode blind_card, reviewer_id) plus their manual_review sheet. Tester flow: GET /api/sessions filters to assigned sessions for role tester; tester reuses the FEAT-003 blind card serializer and decision endpoint but authenticated by their login JWT instead of a link token, records written with reviewer_id=user.id (not free-text name). UI app.js: assign dropdown of tester users in the admin session item; 'Tester inputs' panel per session; tester landing shows only assigned sessions in blind mode. Admin user management (FEAT-009) already lets admin create a user with role tester.
- **Dev 2 (Invariants & Edge Cases):** Invariants: tester endpoints stay blind (no score/verdict/explanation/prompt over the wire, server-side strip as FEAT-003); testers never reach ground truth, evaluation, iterations, prompts, pipeline start or dataset edits (403); _check_session_access must allow tester only on assigned sessions and brands keep owner rule; locked ground truth untouched; evaluate.py remains sole reader of answer keys; notes still pass guard.scan. Edge cases: unassign keeps already-submitted inputs (audit trail) but blocks further writes; deleting a tester user leaves rows labeled with id; a tester assigned to multiple sessions; child sessions copied from a parent do NOT inherit assignees unless admin chooses. Pre-existing risk to fix in passing: submit_blind_decision writes to config.DECISIONS_LOG / _check() of the ACTIVE session, not the token's session_id — tester writes must resolve the target session's folder explicitly (ties to BUG-001 session pinning). No LLM / provider change.
- **QA (Testability & Acceptance):** Offline tests: admin assigns tester -> session.json assignees updated; non-admin assign -> 403; assigning a non-tester user -> 422; tester GET /api/sessions lists only assigned; tester opens unassigned session -> 403; tester card has zero AI fields; tester decision recorded with reviewer_id and lands in the assigned session's decisions.jsonl even when another session is active; admin tester-inputs returns exactly that tester's rows; unassigned tester can no longer submit (403) but past rows remain visible to admin.
- **Agreed Technical Strategy:** 1) session.json 'assignees' + dataset helpers assign/unassign/list. 2) Admin endpoints POST/DELETE /api/sessions/{id}/assignees and GET /api/sessions/{id}/tester-inputs. 3) Extend _check_session_access for Role.TESTER (assigned only) and filter GET /api/sessions. 4) Tester login reuses blind card + decision code path with JWT auth, reviewer_id=user.id, writing into the target session folder explicitly. 5) UI: admin assign control + Tester inputs panel; tester landing lists assigned sessions in blind mode. 6) Offline test file tests/test_tester_assignment_offline.py.

#### Acceptance Criteria
- [ ] Admin can assign and unassign one or more tester users to a session from the Sessions UI; only users with role tester are selectable
- [ ] A logged-in tester sees only assigned sessions and can review them blind (no AI score, verdict, explanation or prompt in API responses)
- [ ] Tester decisions are stored with the tester's user id in the assigned session's decisions log, regardless of which session is active on the server
- [ ] Admin sees per session a Tester inputs view: each tester's verdict, note, elapsed time per video, next to the AI verdict and with submitted status
- [ ] Testers get 403 on unassigned sessions, ground truth, evaluation, prompts, iterations, pipeline start and dataset edits; brand owner rules unchanged
- [ ] Unassigning blocks new tester writes but keeps existing inputs visible to admin

#### Test Plan
- tests/test_tester_assignment_offline.py: assign/unassign permissions and validation (403 non-admin, 422 non-tester user)
- tests/test_tester_assignment_offline.py: tester session list filtering and 403 on unassigned session
- tests/test_tester_assignment_offline.py: blind payload has no AI fields for tester JWT
- tests/test_tester_assignment_offline.py: decision lands in assigned session folder with reviewer_id while another session is active
- tests/test_tester_assignment_offline.py: admin tester-inputs returns only that tester's rows; still visible after unassign
- Regression: tests/test_blind_review_offline.py and tests/test_auth_rbac_offline.py stay green

---

### BUG-002: Brand users cannot see (and may not get) the admin-chosen production prompt
- **Type:** bug
- **Priority:** P1
- **Status:** `in_sprint`
- **Sprint:** sprint-5
- **Description:** After an admin sets the production prompt (POST /api/prompts/production), a brand user's Dataset tab still shows 'Active (P6)' instead of the chosen version, and sessions created before the change keep scoring with their old frozen prompt. The brand has no reliable way to see which prompt their run will use.
- **Affected:** app/main.py, app/prompt_versions.py, app/runs.py, app/static/app.js, tests/conftest.py, tests/test_mandated_prompt_offline.py
- **Related:** FEAT-004, FEAT-005, FEAT-006

#### Bug Report
- **Severity:** high
- **Expected:** Brand sees the admin-chosen production prompt id and their next run uses it
- **Actual:** Brand GET /api/prompts -> 403 {"detail":"Forbidden: role 'admin' required, current role is 'brand'"}; UI swallows it and shows 'Active (P6)'; sessions seeded before the change keep prompts.active=P6 and run with P6
- **Steps to reproduce:**
  1. Brand user creates a session (seeded prompts.active=P6)
  2. Admin sets production prompt to P6.4 in Prompts (POST /api/prompts/production)
  3. Brand opens the session, Dataset tab > 4 Run: label shows 'Active (P6)'; Start pipeline scores with P6

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Root cause, 2 parts. (1) UI: renderSetup (app/static/app.js:795) calls GET /api/prompts, which is admin-only (main.py:1046 require_admin) -> 403 for brand, swallowed by .catch(() => null); the label then falls back to the hardcoded string 'Active (${state.promptList?.active || "P6"})' (app.js:849), so brands always see P6. The brand-readable GET /api/prompts/production (main.py:1060) is never called by the UI. Also listing() returns active=null when no session is open (prompt_versions.py:253). (2) Backend: active_in() (prompt_versions.py:224) prefers session.json prompts.active over system_default(); new sessions are seeded with the then-current production id, so a session created before the admin change stays pinned (observed: brand session 20261126-153946 has prompts.active=P6 and its run used P6, while a later session 20261126-155746 got P6.4). Non-admin scoring (main.py:833) and runs.plan (runs.py:120) use pv.active(), so brands keep running the stale prompt. Fix: add a brand-safe GET /api/prompts/effective (or extend /api/prompts/production) returning {effective_prompt_id, source: session|production, production_prompt_id} for the open session, with no prompt text; UI shows it read-only for brands. For non-admins resolve the run prompt as system_default() unless the session has an explicit admin adoption (adoptions log non-empty), not merely the creation-time seed.
- **Dev 2 (Invariants & Edge Cases):** Invariants: never expose prompt text or version list to brands (GET /api/prompts stays admin-only; new endpoint returns ids only); P5 remains un-settable as production; admin per-session adoption with logged override must still win over production for that session; existing run records (session.json 'run', prompt_sha256) and score caches are not rewritten — only the NEXT run uses the new prompt; a completed run with a different prompt creates a child session per runs.py rules. Edge: production version deleted -> fallback P6 (system_default already handles); no open session. Test hygiene found during repro: tests use the real uploads/_prompts/library.json (conftest isolates users.json and cleans session dirs but not the prompt library), so tests/test_mandated_prompt_offline.py sets the REAL production prompt to P6 on every run — isolate the library path in conftest. Also conftest auto_auth_for_legacy_tests silently runs any module not on its allow-list as admin, which hides brand-permission bugs; new tests must use a listed module name.
- **QA (Testability & Acceptance):** Regression test (strict-auth module): admin sets production to a new version; brand opens a session created before the change; brand GET effective-prompt returns the new id (fails today: brand has no endpoint, /api/prompts -> 403 and UI shows P6); brand pipeline plan/run uses the new id; admin-adopted session keeps its adoption. Library isolation test: running the suite leaves uploads/_prompts/library.json byte-identical.
- **Agreed Technical Strategy:** 1) New brand-readable endpoint returning the effective prompt id for the open session plus production id and source (no text). 2) Non-admin run prompt = production unless the session has a logged admin adoption; stop treating the creation-time seed as an adoption. 3) UI: brands see a read-only 'Prompt: <id> (set by admin)' line in Run; admins keep the selector, label uses the real effective id instead of the hardcoded P6 fallback. 4) conftest: monkeypatch the prompt library path to tmp so tests never touch the real library.

#### Acceptance Criteria
- [ ] After an admin sets production prompt X, a brand user sees X as the prompt in the Run section of every session they own, including sessions created before the change
- [ ] The brand's next pipeline run (plan and start) scores with X; already-scored runs and their records are unchanged
- [ ] A session where an admin explicitly adopted a version (logged in adoptions) keeps that version and shows it as the source
- [ ] Brands still get 403 on GET /api/prompts and never receive prompt text
- [ ] Running the offline test suite does not modify uploads/_prompts/library.json

#### Test Plan
- tests/test_mandated_prompt_offline.py: brand effective-prompt endpoint returns production id; 403 on /api/prompts unchanged
- tests/test_mandated_prompt_offline.py: session seeded with old prompt, admin changes production, brand /api/pipeline/plan reports new prompt_id (fails before fix)
- tests/test_mandated_prompt_offline.py: admin-adopted session keeps adoption over production
- conftest library isolation: sha256 of real library.json identical before/after the suite

---

### FEAT-013: Admin Reports screen (separate from sessions) to generate evaluation tables via report_runs logic
- **Type:** feature
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-11
- **Description:** As a super admin I want a dedicated top-level Reports screen, separate from the sessions (like Prompts, route #/reports), where I pick one or more sessions or a collection, a prompt version, a table type and a format, and generate the evaluation tables (classification metrics, per-video breakdown, content-feature accuracy, timing, cross-session comparison, collection aggregate) reusing the logic in scripts/report_runs.py (FEAT-007); view them in-page and download as Markdown, CSV or JSON. The screen never opens or switches the server's active session.
- **Affected:** scripts/report_runs.py, app/report.py, app/main.py, app/evaluate.py, app/collection.py, app/static/app.js, app/static/index.html, app/config.py
- **Related:** FEAT-007, BUG-001, FEAT-001

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Strategy: move the pure report builders out of scripts/report_runs.py into an importable module app/report.py (generate_session_report:424, generate_sessions_report:502, generate_collection_report:674, format_*_table helpers, list_sessions_and_collections:130); the script becomes a thin argparse wrapper calling app.report so CLI output stays byte-identical. Add admin-only routes in app/main.py: GET /api/reports/session/{sid}?prompt_id=&type=all|classification|videos|features|timing&format=markdown|json, GET /api/reports/sessions?ids=&limit=&prompt_id=, GET /api/reports/collection/{cid}, each with ?download=1 returning an attachment (text/markdown, application/json; csv optional via the same row data). UI (app/static/app.js): 'Reports' panel in the admin Evaluation view (renderEval :1448) and in the collection dashboard (collectionDashboard :1563): pick scope (this session / several sessions / this collection), prompt, report type, format -> render the Markdown table in-page and offer Download. Reads cached scores only (evaluate.run(run_missing=False)) — no model call. UPDATE (user, 2026-11-26): UI is a separate top-level admin screen 'Reports' (nav entry next to Prompts, hash route #/reports, renderReports in app.js), not panels in renderEval/collectionDashboard. Pickers: scope (sessions multi-select from GET /api/sessions incl. collection runs, or a collection from GET /api/collections), prompt version (admin /api/prompts), report type, format; Generate renders Markdown table; Download buttons per format. Optional deep links from a session's Evaluation tab / collection dashboard to #/reports?session=..|collection=.. prefilled.
- **Dev 2 (Invariants & Edge Cases):** Invariants and risks: report_runs.activate_session (:38, called at :431, :557, :837, :884) calls config.activate, i.e. switches the server's GLOBAL active session and clears the ingest cache; calling it from a request would silently change the open session for every user and, mid-run, redirect a running job's writes (same root cause as BUG-001). The app.report port must evaluate a session without mutating global state (pass the folder explicitly or save/restore active session under a lock) and refuse with 409 while a job runs until BUG-001's session pinning lands. evaluate.py stays the only module that opens answer keys (report goes through evaluate.run / collection.evaluations, never reads ground_truth.csv directly except the existence check, which should move into evaluate); locked ground truth never modified; run_missing=False always (no LLM call, no sampling params); blank != 0: missing metrics render 'not available', not 0, in every format. Security: routes require_admin (brands and testers 403). Found in passing: GET /api/collections/{cid}/evaluation (main.py:365) and GET /api/collections/{cid} (main.py:356) have no auth dependency — tighten to require_admin in this ticket.
- **QA (Testability & Acceptance):** Offline tests in tests/test_report_api_offline.py (strict-auth module name so conftest does not auto-admin): admin gets 200 with Markdown containing Accuracy/Precision/Recall/F1/TP/FP/FN/TN; brand and tester 403; unauthenticated 401; JSON format parses; download=1 sets Content-Disposition; output equals scripts/report_runs.py CLI output for the same session (parity); active session id unchanged after generating a report for another session; 409 while jobs.running; no LLM client constructed (fake client asserts zero calls); missing metric renders 'not available'. Regression: tests/test_report_runs_offline.py stays green.
- **Agreed Technical Strategy:** Move pure report builders from scripts/report_runs.py into importable app/report.py (CLI becomes thin wrapper, byte-identical output). Admin-only routes GET /api/reports/session/{sid}, GET /api/reports/sessions?ids=, GET /api/reports/collection/{cid} with prompt_id, type, format=markdown|json|csv and ?download=1 attachment. Reports evaluate sessions by path (config.pinned(config.session_paths(id)) from sprint-5/6), never config.activate; evaluate.run(run_missing=False) only, no model call; evaluate.py stays sole answer-key reader; blank renders 'not available'. Tighten GET /api/collections/{cid} and /evaluation to require_admin. UI: dedicated top-level admin Reports screen (#/reports) separate from sessions, with its own session/collection, prompt, type and format pickers; in-page render plus download. Brands/testers never see the nav entry and get 403.

#### Acceptance Criteria
- [ ] Admins have a top-level Reports screen (nav entry, route #/reports) separate from the sessions; brands and testers do not see it
- [ ] On that screen the admin picks one or more sessions or a collection, a prompt version, a report type and a format, and generates session, multi-session comparison or collection tables rendered in the page
- [ ] Admin can download each report as Markdown, CSV or JSON; content matches scripts/report_runs.py output for the same inputs
- [ ] Generating a report never changes the server's open session (reads by path) and never calls an LLM
- [ ] Report routes and collection evaluation routes return 403 for brand/tester and 401 unauthenticated
- [ ] Missing metrics show 'not available', never 0
- [ ] scripts/report_runs.py CLI keeps working with the same flags and output

#### Test Plan
- tests/test_report_api_offline.py: admin 200 + table columns, brand/tester 403, unauth 401
- tests/test_report_api_offline.py: CLI vs API parity for one session, several sessions and one collection (markdown/json/csv)
- tests/test_report_api_offline.py: active session unchanged after reports on other sessions; works while a job runs in another session (pinned reads)
- tests/test_report_api_offline.py: zero LLM calls; blank metric rendered 'not available'
- tests/test_sessions_ui.py: Reports nav + #/reports route admin-only, pickers render, no Reports entry for brand/tester
- Regression: tests/test_report_runs_offline.py and tests/test_collection_evaluation.py green

---

### BUG-003: Campaign recap video fails to generate from the app
- **Type:** bug
- **Priority:** P1
- **Status:** `needs_clarification`
- **Sprint:** Unassigned
- **Description:** User reports that generating the campaign recap (Recap tab > Generate recap / Regenerate) fails in the app; it should produce the campaign's summary video. Not reproduced offline: on a copy of session 20261126-153946-363185 (Deuna, 10/10 scored, run prompt P6) both recap.build('deuna_ec') and POST /api/campaigns/deuna_ec/recap?force=true return 200 in ~6 s and write recap.mp4 (29.1 s), recap.vtt, chart.png, recap.json (LLM stubbed -> deterministic fallback script, macOS say voice). tests/test_recap_offline.py: 4 passed. logs/server.log stopped being written at 15:58 while the uvicorn reloader (pid 17832, started Nov 23) still serves :8000, and contains no POST /api/campaigns/*/recap, so the failing request was not captured.
- **Affected:** app/recap.py, app/main.py, app/genmedia.py, app/static/app.js
- **Related:** FEAT-011, BUG-001, BUG-002

#### Bug Report
- **Severity:** high
- **Expected:** Generate recap in the Recap tab produces and shows the campaign summary video
- **Actual:** User reports it fails in the app; exact error text not yet provided. Not reproducible offline (API returns 200, mp4 written).
- **Steps to reproduce:**
  1. Open a fully scored session (e.g. Deuna) in the app
  2. Go to the Recap tab and click Generate recap / Regenerate
  3. Observe failure (error text pending from user)

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Code path: UI renderRecap (app/static/app.js:2098) lists GET /api/campaigns and enables the button only if scored >= videos for view_pid (main.py:881-897: prompt_id or runs.view_prompt() or run prompt or pv.active()); makeRecap (app.js:2125) POSTs /api/campaigns/{id}/recap synchronously -> recap.build (recap.py:486): select (:82, NotReady -> 409 when any video unscored for the resolved prompt) -> write_script (:244, LLM with deterministic fallback) -> genmedia.speak per section (OpenAI TTS or macOS say) -> Pillow overlays -> ffmpeg concat + subtitles burn-in (_ff :271 raises 'ffmpeg: ...' -> 502). Candidate causes to confirm with the user's error text: (a) button disabled / 409 'N of M videos are not scored yet' because the resolved view prompt differs from the prompt the session was scored with (session prompts.active seeded with another version, same root cause as BUG-002); (b) 502 from genmedia/ffmpeg (OpenAI TTS key/quota, macOS say voice missing for the language, subtitles filter/libass, missing clip); (c) long synchronous request with a real LLM (claude_code CLI) and the browser gives up: no job/progress; (d) open session switched by another tab/user mid-request (global active session, BUG-001).
- **Dev 2 (Invariants & Edge Cases):** Invariants: charts, badges and captions stay Pillow-drawn, never generated; narration may only use numbers present in the facts (keep invented-number retry + fallback); recap goes through llm.py only, no sampling params; blank != 0 in chart card and facts ('not available'); recap reads cached scores only and never re-scores; ground truth untouched; regenerating never deletes clips or decisions. Edge cases: campaign with no DO_NOT_SCALE video (no 'dont' section), all videos without score (NotReady), video without clip (still-frame fallback), Spanish voice availability, brand owner generating for own campaign (recap routes have no auth dependency today: add owner/admin check). Observability: the running server no longer writes logs/server.log; recap failures must be logged with traceback and the UI must show the API error text.
- **QA (Testability & Acceptance):** Once the error text is known: regression test in tests/test_recap_offline.py reproducing it (fails before, passes after). Regardless: (1) 409 with readable message when videos are unscored for the view prompt, shown in the UI; (2) a session scored under P6 whose prompts.active is another version can still generate from its run's scores; (3) genmedia/ffmpeg failure returns 502 naming the stage and is logged; (4) brand owner 200, other brand 403; (5) recap.mp4 duration > 0 and recap.json has script/cuts.
- **Agreed Technical Strategy:** Blocked on the user's exact error text / screen state. Then: fix the confirmed cause; run recap generation as a background job with progress (like the pipeline job) instead of one long synchronous request; always surface the API error text in the Recap tab; log recap failures with traceback; resolve the recap prompt from the session's run record so it matches the scores shown; add owner/admin access check on recap routes.

#### Acceptance Criteria
- [ ] Clicking Generate recap on a fully scored campaign produces a playable recap.mp4 with captions in the app, for admin and for the owning brand
- [ ] When generation cannot run (unscored videos, TTS/ffmpeg failure), the Recap tab shows the exact reason and the server logs it with traceback
- [ ] The recap uses the same prompt's scores as the run shown in the session (no false 'not scored' after an admin prompt change)
- [ ] Long generations do not time out in the browser (background job with progress) and the open session cannot switch underneath it

#### Test Plan
- tests/test_recap_offline.py: regression for the confirmed failure (fails before fix)
- tests/test_recap_offline.py: 409 message when unscored; recap from run prompt scores when prompts.active differs
- tests/test_recap_offline.py: genmedia/ffmpeg failure -> 502 naming the stage
- tests/test_recap_offline.py: brand owner 200, other brand 403

#### Open Questions
- ❓ What exactly happens when you click Generate recap: is the button greyed out, does the Recap tab show 'Failed to generate recap for <campaign>: <message>' (which message?), does it spin forever, or does the video not play? Which session and which user (admin or brand)?

---

### FEAT-014: Admin per-user overview: each user's sessions and the choices they made
- **Type:** feature
- **Priority:** P2
- **Status:** `in_sprint`
- **Sprint:** sprint-6
- **Description:** As a super admin I want to see, for every user, which sessions they own and what they chose in them: their review decisions per video (SCALE / DO_NOT_SCALE / DEFER_TO_HUMAN, with note, time and whether it agreed with the AI), the run choices they started (prompt version, provider, model, when, status), and their manual-review sheets. Today sessions carry owner_id but the admin UI does not show owners, and review decisions store only a free-text reviewer name, not the logged-in user's id, so choices cannot be attributed to an account.
- **Affected:** app/activity.py, app/main.py, app/runs.py, app/dataset.py, app/static/app.js
- **Related:** FEAT-009, FEAT-012, FEAT-001, BUG-001

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Strategy: (1) Attribution at write time: decide() (app/main.py:941) and the manual-review save/submit routes add user_id (+ role) from current_user to each decisions.jsonl record / sheet, keeping the free-text reviewer for display; runs.py start records started_by user_id in session.json 'run'. (2) Aggregation module app/activity.py (read-only): walks uploads/*/session.json (owner_id, run record, manual_review sheets) and each session's runs/decisions.jsonl, groups by user_id; legacy records without user_id are attributed to the session owner and flagged 'inferred'. (3) Admin routes: GET /api/admin/users/activity (per user: role, sessions owned with name/updated/scored counts/run status, decision counts by verdict, agreement with AI) and GET /api/admin/users/{user_id}/activity?session_id= (the decision list per video with human verdict, AI verdict, note, ts, elapsed). (4) UI app.js: in the Users view (renderUsers :2400) a per-user 'Activity' drawer, and an Owner column/filter on the admin Sessions list (sessionItem :322). Reads files directly, never activates a session.
- **Dev 2 (Invariants & Edge Cases):** Invariants and risks: read-only aggregation must not call config.activate / dataset._activate (switching the global open session; BUG-001) — read session folders by path. Only admins: require_admin on all activity routes; brands/testers 403; never expose password_hash or tokens from users.json. Do not open answer keys (ground truth stays evaluate.py-only); showing AI verdict next to human choice is fine (admin), but blind testers must still never see it (FEAT-012). Blank != 0: missing counts/metrics shown as 'not available'. Existing decisions.jsonl lines are never rewritten (append-only audit); attribution of legacy rows is computed at read time. Edge cases: deleted user (show id, 'deleted user'), sessions with owner_id null (admin-created / legacy -> 'unowned'), collection children (group under parent), anonymous blind-link reviewers (show as 'link: <name>'), large uploads/ (300+ folders) -> cache per session by mtime. Overlap: FEAT-012 per-tester inputs should reuse app/activity.py.
- **QA (Testability & Acceptance):** Offline tests in tests/test_user_activity_offline.py (strict-auth module name so conftest does not auto-admin): new decision records carry user_id of the logged-in user; admin overview lists each user's owned sessions and decision counts by verdict; per-user detail returns their decisions with AI verdict and agreement; legacy rows without user_id attributed to owner and flagged inferred; brand/tester 403, unauth 401; no password_hash in payload; open session id unchanged after calling the routes; unowned sessions grouped as 'unowned'.
- **Agreed Technical Strategy:** 1) Record user_id on review decisions, manual-review sheets and run starts. 2) Read-only app/activity.py aggregating sessions + decisions per user without switching the open session. 3) Admin-only overview and per-user detail routes. 4) Users view Activity drawer + Owner column/filter on admin Sessions list. 5) Offline tests.

#### Acceptance Criteria
- [ ] Admin sees every user with the sessions they own (name, last update, scored videos, run status)
- [ ] Admin can open a user and see, per session and video, what the user chose (verdict, note, time) next to the AI verdict and whether they agreed
- [ ] Admin sees the run choices each user started (prompt version, provider, model, date, status)
- [ ] New decisions and runs record the logged-in user's id; older records are attributed to the session owner and marked as inferred
- [ ] Admin Sessions list shows an Owner column and can filter by user
- [ ] Brands and testers get 403; viewing activity never changes the server's open session; no secrets exposed

#### Test Plan
- tests/test_user_activity_offline.py: decision record includes user_id
- tests/test_user_activity_offline.py: overview per user (sessions, verdict counts) and per-user detail
- tests/test_user_activity_offline.py: legacy rows inferred to owner; unowned sessions grouped
- tests/test_user_activity_offline.py: 403 brand/tester, 401 unauth, no password_hash, open session unchanged
- Regression: tests/test_user_management_offline.py, tests/test_auth_rbac_offline.py green

---

### FEAT-015: Admin deletes a whole collection (parent + all child runs) via soft delete to trash
- **Type:** feature
- **Priority:** P2
- **Status:** `in_sprint`
- **Sprint:** sprint-7
- **Description:** As an admin I want to delete an entire parent collection and all its child run sessions in one action, from the Sessions UI, with a preview of what will go and a typed confirmation. Deleted folders move to a restorable trash (uploads/_trash/<ts>/), not removed permanently. Today only single sessions can be deleted (DELETE /api/sessions/{id}), which leaves dead ids in the parent's children list and orphan 'collection' markers.
- **Affected:** app/collection.py, app/dataset.py, app/main.py, app/runs.py, app/static/app.js
- **Related:** FEAT-013, BUG-001

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Parent = uploads/_collections/<cid>/collection.json (source, children[], source_is_run). Members = collection.run_ids() (collection.py:108): children plus source when source_is_run (auto-created parent via ensure_for, collection.py:344 -> source is run 001 and is deleted); explicit parent (collection.create, collection.py:62) keeps its source. New collection.delete(cid): validate cid with _ID_RE, take present members, move collection folder first, then each member (closing the active session via dataset._activate(None) if it is among them, dataset.py:340), ending in uploads/_trash/<ts>-<cid>/; on partial failure restore the record with only survivors in children so a retry finishes. Routes in main.py next to add_collection_children (:386): GET /api/collections/{cid}/delete-preview and DELETE /api/collections/{cid} (body {confirm_name}), both require_admin. Fix in passing: dataset.delete_session (dataset.py:676) calls collection.forget(cid, sid) to prune children/source refs. UI app.js: admin-only 'Delete collection' in collectionGroup (:340), askDeleteCollection modeled on askDeleteSession (:254): lists runs, source deleted/kept, 'open now' flag, typed name; reset state if open session deleted (:290-293).,
- **Dev 2 (Invariants & Edge Cases):** No LLM involvement (file ops only; llm.py untouched). Locked ground truth, decisions.jsonl and runs/iterations/ live inside each session folder, so soft delete preserves the audit trail; preview must show counts of locked-GT sessions, decisions and iterations. Refuse 409 while an in-process job runs (jobs.running(), jobs.snapshot()['session_id'] in members) or an out-of-process collection test runs (test_summary.json status running; run_collection_test.py is a separate process). The open session is global: if a member is open it is closed for everyone. Collections have no owner_id and children may belong to different brands -> admin only. Existing /api/collections* routes lack auth (separate concern, FEAT-013 tightens them). Orphan markers make runs._siblings/ensure_for raise KeyError (runs.py:111, collection.py:349) -> pruning on single delete and tolerance for missing parent needed. Never rmtree a raw id: validate cid and each member with DATASET_ID_RE + resolved-parent check. Prompt library unaffected (_active_in_sessions only blocks prompt deletion). Append one audit line per delete to uploads/_trash/deletions.jsonl (who, when, cid, members, trash path).
- **QA (Testability & Acceptance):** Tests must monkeypatch config.UPLOADS to tmp_path (cleanup_test_sessions ignores _collections) and use a module name on conftest's strict-auth allow list or as_user overrides so 403/401 are real. Cover: auto parent deletes run 001, explicit parent keeps source, preview is read-only, brand/tester 403, unauth 401, 409 while job runs in member or collection test running, active member closed, single child delete regression + pruning, traversal/malformed ids 404, sha256 of untouched sessions identical, partial failure reports per id and retry completes, wrong confirm_name 422.
- **Agreed Technical Strategy:** Admin-only soft delete. GET /api/collections/{cid}/delete-preview returns members (name, owner, locked GT, decision/iteration counts, open now), whether the source is deleted (source_is_run) or kept, and running state. DELETE /api/collections/{cid} with {confirm_name} equal to the collection name moves the collection folder and every member session to uploads/_trash/<ts>-<cid>/ (hidden by the leading underscore), closes the open session if it is a member, writes an audit line, and returns moved ids. 409 while any member is running (in-process job or collection test). Partial failure leaves a consistent record (survivors stay in children) so retry completes. dataset.delete_session prunes the parent's children/source and missing parents no longer crash runs. Restore and purge of trash are out of scope (follow-up).

#### Acceptance Criteria
- [ ] Admin can delete a collection from the Sessions UI after a preview listing every member run and typing the collection name; parent and all member sessions disappear from /api/sessions and /api/collections
- [ ] Auto-created parents (source_is_run) also move run 001; explicitly created parents keep their source session untouched
- [ ] Deleted folders are moved to uploads/_trash/<ts>-<cid>/ with locked ground truth, decisions and iterations intact, and an audit line (user, time, cid, members, trash path) is appended
- [ ] Preview shows per member: owner, locked ground truth, decision and iteration counts, open-now flag; preview changes nothing on disk
- [ ] Brand/tester get 403, unauthenticated 401, wrong confirm_name 422, unknown/malformed cid 404; nothing moved in any of these cases
- [ ] Returns 409 and moves nothing while a job runs in any member or a collection test is running; an open member session is closed
- [ ] Deleting a single child session prunes it from its parent's children; orphan markers no longer crash plan/start

#### Test Plan
- tests/test_collection_delete_permissions_offline.py: test_admin_deletes_parent_and_all_children, test_auto_parent_moves_source_run_001, test_manual_parent_keeps_original_source
- tests/test_collection_delete_permissions_offline.py: test_preview_lists_targets_and_changes_nothing, test_trash_keeps_locked_gt_decisions_iterations_and_audit_line
- tests/test_collection_delete_permissions_offline.py: test_brand_and_tester_403, test_unauthenticated_401, test_wrong_confirm_name_422, test_traversal_and_malformed_ids_rejected
- tests/test_collection_delete_permissions_offline.py: test_409_while_job_runs_in_member, test_409_while_collection_test_running, test_active_member_session_is_closed
- tests/test_collection_delete_permissions_offline.py: test_other_sessions_untouched_sha256, test_partial_failure_reports_and_is_retryable, test_single_child_delete_prunes_parent_and_plan_survives_orphan

---

### FEAT-016: Admin bulk-deletes selected child runs of one collection (soft delete, reason recorded)
- **Type:** feature
- **Priority:** P2
- **Status:** `in_sprint`
- **Sprint:** sprint-7
- **Description:** As an admin I want to select several child run sessions inside one collection (checkboxes on its run list) and delete them in one action. The parent collection stays; removed runs leave its children list and move to the restorable trash (uploads/_trash/<ts>-<cid>/). Run 001 of an auto-created collection (its source) cannot be selected. Because removing runs changes the collection's evaluation numbers, the admin must give a reason and every removal stays visible in the collection record and evaluation. Builds on FEAT-015 (trash, preview, audit, single-delete pruning).
- **Affected:** app/collection.py, app/dataset.py, app/main.py, app/runs.py, app/static/app.js
- **Related:** FEAT-015, FEAT-013

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Endpoints next to add_collection_children (main.py ~:656), require_admin: POST /api/collections/{cid}/runs/delete-preview {ids} (read-only; per id name, index, owner, assignees, locked GT, decision/iteration counts, open-now, running; refused ids with reason) and POST /api/collections/{cid}/runs/delete {ids, confirm, reason}. Shared helper collection._trash_sessions(ids, label) -> (moved, failed) used by FEAT-015 delete(cid) and new delete_runs(cid, ids): validate each id (DATASET_ID_RE + resolved parent), close open session via dataset._activate(None), os.rename into uploads/_trash/<ts>-<cid>/, append deletions.jsonl line, remove each moved id from children and _write after every move. Run numbers not renumbered (rec next_index never reuses). evaluations/run_records recompute from remaining runs; report.json/test_summary.json from run_collection_test.py are stale snapshots (preview warns; harness resume must not recreate removed runs). UI app.js: admin checkboxes per run in collectionGroup (~:352) and collectionDashboard (~:1655) except run 001 when source_is_run, select-all, sticky bulk bar 'N selected · Delete…', askDeleteRuns modeled on askDeleteSession; reset state if open session removed.,
- **Dev 2 (Invariants & Edge Cases):** No LLM involvement. Members computed server-side from collection.run_ids(rec); any id outside it -> 422 for the whole request (no silent skip, prevents probing/deleting foreign sessions); dedupe; empty -> 422; cap at MAX_CHILDREN; cid validated with _ID_RE. Run 001 when source_is_run refused (422 'delete the whole collection instead') since rec.source feeds add_children. 409 if a job runs (jobs.snapshot session_id / _not_while_running) or the out-of-process collection test runs (test_summary.json). Hold collection._eval_lock during moves (evaluations() switches active session per child). Trash keeps locked GT, decisions.jsonl, manual-review sheets, iterations, assignees. activity._folders skips _trash so tester work on removed runs drops out of activity views: preview lists assignees and review counts. Research integrity: removing bad runs inflates mean/min accuracy, so a written reason is required and rec.removed_runs[] keeps {session_id, name, index, by, at, reason, trash_path}; collection view and evaluation show 'N runs removed'. A removed run that is another collection's source is flagged in preview.,
- **QA (Testability & Acceptance):** Module tests/test_collection_bulk_delete_offline.py with tmp uploads fixture (cleanup_test_sessions ignores _collections/_trash) and as_user overrides so 403/401 are real. Criteria: only selected runs moved, others sha256-identical; preview read-only; outside-collection ids, empty list, wrong confirm, missing reason -> 422 nothing moved; duplicates deduped; brand/tester 403, unauth 401; 409 when any selected running; open selected session closed; run 001 refused; all non-source runs selected leaves parent kept; audit line + removed_runs entry; evaluation excludes removed runs and shows removed count; partial failure reported per id and retry completes.
- **Agreed Technical Strategy:** Admin-only soft bulk delete of selected runs inside one collection, sharing FEAT-015's trash helper. Preview endpoint (read-only) then delete endpoint with {ids, confirm: 'delete N runs', reason}. All ids must belong to the collection (else 422, nothing moved); run 001 of an auto-created collection is refused; 409 while any job or collection test runs. Selected folders move to uploads/_trash/<ts>-<cid>/, are removed from children one by one (consistent on partial failure, retry completes), open session closed if selected, deletions.jsonl audit line plus rec.removed_runs[] entry with reason. Collection view and evaluation recompute from remaining runs and show 'N runs removed (reasons)'. Run numbers keep gaps. Restore from trash out of scope.

#### Acceptance Criteria
- [ ] Admin can tick several runs of one collection and delete them after a preview, typing 'delete N runs' and a reason; only those runs leave the collection and move to uploads/_trash/<ts>-<cid>/, the parent stays, every other session is byte-identical
- [ ] Preview lists per selected run: owner, assignees, locked ground truth, decision/iteration counts, open-now and running flags, and changes nothing on disk
- [ ] Ids not in the collection, an empty list, a wrong confirm text or a missing reason return 422 and move nothing; duplicate ids are deduplicated
- [ ] Run 001 of an auto-created collection cannot be selected (no checkbox; API 422)
- [ ] Brand/tester 403, unauthenticated 401; 409 and nothing moved while a job or collection test runs; an open selected session is closed
- [ ] Each removal is recorded in deletions.jsonl and in the collection's removed_runs (who, when, reason, trash path); collection view and evaluation recompute from remaining runs and show 'N runs removed'
- [ ] Partial failure reports per-id results; failed runs stay in children and a retry completes

#### Test Plan
- tests/test_collection_bulk_delete_offline.py: test_admin_deletes_selected_runs_only_sha256_untouched, test_preview_is_read_only
- tests/test_collection_bulk_delete_offline.py: test_ids_outside_collection_422_nothing_moved, test_empty_list_422_and_duplicates_deduped, test_wrong_confirm_or_missing_reason_422
- tests/test_collection_bulk_delete_offline.py: test_brand_and_tester_403, test_unauthenticated_401, test_409_if_any_running, test_open_selected_session_closed
- tests/test_collection_bulk_delete_offline.py: test_run_001_refused_when_source_is_run, test_all_non_source_runs_selected_parent_kept
- tests/test_collection_bulk_delete_offline.py: test_audit_line_and_removed_runs_entry, test_collection_evaluation_excludes_removed_and_shows_count, test_partial_failure_reported_and_retry_completes

---

### FEAT-017: Admin Trash screen: see deleted sessions/runs/collections, restore them, purge permanently
- **Type:** feature
- **Priority:** P2
- **Status:** `in_sprint`
- **Sprint:** sprint-7
- **Description:** As an admin I want a Trash screen listing every session, run and collection that was deleted (by an admin or a brand), so I can recover them byte-for-byte or purge them permanently. Today a single session delete (DELETE /api/sessions/{id}) removes the folder for good; with this ticket all user deletes become soft (moved to uploads/_trash/), share one trash helper with FEAT-015/FEAT-016, and are kept until an admin purges them by hand.
- **Affected:** app/trash.py, app/dataset.py, app/collection.py, app/main.py, app/config.py, app/static/app.js, app/static/index.html
- **Related:** FEAT-015, FEAT-016

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** New app/trash.py with one lock: trash(kind, ids, cid, by, reason) -> entry, entries(), entry(eid), restore(eid, ids=None, standalone=False), purge(eid). dataset.delete_session (dataset.py:727, rmtree today) -> kind=session; FEAT-015 collection.delete -> kind=collection; FEAT-016 delete_runs -> kind=runs. Internal undo paths (collection.remove_run :376, discard_if_empty :385) keep hard delete via private dataset._rmtree_session. Layout per operation uploads/_trash/<ts>-<sid|cid>/ with manifest.json {eid, kind, deleted_by, deleted_at, reason, cid, collection_snapshot{name, source, source_is_run, children, next_index}, items[{id, name, owner_id, collection{id,index}, restored_at}], restored_at}, sessions/<sid>/, collection/<cid>/; uploads/_trash/deletions.jsonl logs delete/restore/purge. _trash is ignored by list_sessions, activity._folders, config.session_paths, collection._all (DATASET_ID_RE rejects leading _). Routes require_admin + _not_while_running: GET /api/admin/trash, GET /api/admin/trash/{eid}, POST /api/admin/trash/{eid}/restore {ids?, standalone?}, DELETE /api/admin/trash/{eid} {confirm: eid}; eid strict regex + resolved parent == _trash. Restore: same id only (409 if taken); collection entry restores collection folder first then members; run re-appended to existing parent children at its original index; parent missing -> 409 naming the trash entry holding the parent, or standalone=true drops the collection marker; never activates a restored session; hold collection._eval_lock. UI: top-level admin Trash tab (#/trash, hidden for non-admins like Prompts), renderTrash list with per-item checkboxes, Restore, Purge (typed confirm), disk usage; refresh lists after restore.,
- **Dev 2 (Invariants & Edge Cases):** No LLM involvement. Locked ground truth: restore by os.rename back to uploads/<same id> keeps every byte (GT csv, dated copy, sha in session.json); never restore under a new id (uploaded clips are absolute file:// URIs into the session folder, ids referenced by children, decisions, activity, assignees); recompute and return GT sha after restore. Ids are microsecond timestamps / col-...-%f so conflicts are rare but checked (409, nothing changed). FEAT-016 removed_runs entries are marked restored_at/restored_by, never erased (evaluation audit trail). Parent at MAX_CHILDREN -> 409. Owner deleted since: restore anyway, show 'owner missing'. Assignees kept in session.json; deleted testers already fail is_assigned; preview lists them. Prompt version adopted by a trashed session may have been deleted meanwhile (_active_in_sessions scans live sessions only): restore warns and active_in falls back to system_default. 409 while a job runs or a collection test runs (test_summary.json); harness resume can refill missing children, so restore must not race it. Purge admin only, typed confirm, audit line, rmtree only on a resolved path under _trash. Brands keep deleting their own sessions (now soft) but cannot see the trash; UI tells them an admin can recover.,
- **QA (Testability & Acceptance):** Module tests/test_trash_restore_offline.py with the tmp uploads fixture (conftest cleanup ignores _ folders) and as_user overrides so 403/401 are real (module not on the strict-auth allow list). Update existing tests that expect the folder gone after DELETE /api/sessions/{id}. Criteria: single delete soft + audit + gone from /api/sessions; trash list fields; restore byte-identical incl. locked GT still locked (409 on edit); run re-attached at original index; parent missing -> 409 or standalone; collection restore with members; id conflict 409 nothing changed; purge typed confirm 422 else permanent + audit; brand/tester 403, unauth 401; 409 while job runs; traversal eids rejected; restored session back in activity; brand owner delete still 200 and soft.
- **Agreed Technical Strategy:** Unify all user deletes (single session, FEAT-016 runs, FEAT-015 collection) on app/trash.py: one folder per delete operation under uploads/_trash/ with manifest.json, audit in deletions.jsonl. Admin-only Trash screen (#/trash) and routes to list, inspect, restore (all or selected ids) and purge (typed confirm). Restore moves folders back by rename to their original ids (409 on conflict), re-attaches runs to an existing parent at their original index, refuses when the parent is missing unless the admin chooses standalone (collection marker removed), marks removed_runs entries restored, never activates a session, and is blocked while a job or collection test runs. Kept forever until manual purge; screen shows disk usage. Brands' deletes also go to trash but only admins see or restore it. Depends on FEAT-015/FEAT-016 (shared trash layout); build in the same sprint or right after.

#### Acceptance Criteria
- [ ] Every user delete (single session by admin or brand, bulk runs, whole collection) moves folders to uploads/_trash/<ts>-<id>/ with a manifest and an audit line; nothing user-created is removed permanently except by purge
- [ ] Admins have a top-level Trash screen listing entries with kind, names, member ids, deleted by, deleted at, reason, and total disk usage; brands and testers do not see it
- [ ] Restore brings back every file byte for byte under the original id; locked ground truth stays locked (edits 409) and the restored session reappears in sessions and activity lists
- [ ] Restoring a run re-attaches it to its existing parent at its original index and marks its removed_runs entry restored; if the parent is missing the restore is refused naming the trash entry holding the parent, unless the admin chooses standalone (collection marker removed)
- [ ] Restoring a collection entry restores the collection and its selected members; an id already in use returns 409 and nothing changes
- [ ] Purge requires typing the entry id (422 otherwise), removes the entry permanently and writes an audit line; entries are never purged automatically
- [ ] Trash routes are admin only (brand/tester 403, unauthenticated 401), return 409 while a job or collection test runs, and reject malformed or traversal entry ids

#### Test Plan
- tests/test_trash_restore_offline.py: test_single_delete_moves_to_trash_not_rmtree, test_brand_owner_delete_still_200_and_soft, test_trash_list_fields_and_disk_usage
- tests/test_trash_restore_offline.py: test_restore_session_sha256_identical_gt_still_locked_409, test_restored_session_reappears_in_sessions_and_activity
- tests/test_trash_restore_offline.py: test_restore_run_reattached_at_original_index_removed_runs_marked, test_restore_run_parent_missing_409_or_standalone, test_restore_collection_with_members, test_restore_id_conflict_409_nothing_changed
- tests/test_trash_restore_offline.py: test_purge_requires_typed_confirm_422, test_purge_removes_permanently_and_audits
- tests/test_trash_restore_offline.py: test_brand_tester_403_unauth_401, test_409_while_job_or_collection_test_running, test_traversal_entry_ids_rejected
- Regression: update existing delete tests (e.g. tests/test_admin_session_parity_offline.py) for soft delete; full suite green

---

### FEAT-018: Admin bulk runs from the Dashboard (multi-session, prompt/model, full or score-only)
- **Type:** feature
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-8
- **Description:** As an admin, on the Dashboard screen I select several sessions and start one bulk job over all of them, choosing the prompt version (P6.x), the provider/model, and the mode: Full (vision + scoring for every video, new run per session) or Score-only (rerun only the P-scoring, rule guard, injection guard and evaluation on cached keyframes/transcript/vision features). Score-only is lightweight: answers are stored like scripts/score_only.py (answers.jsonl per session, no session copies). One job at a time; a busy server returns 409.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Reuse the run machinery without switching the open session: split runs._start_job into a session-id version run under config.pinned(paths) (never runs._start_child / dataset._activate). jobs.py gets kind 'bulk' that walks the selected sessions sequentially inside the existing one-job lock. Full mode = one new run per session via runs semantics (in place if no run, child via collection.add_run if completed; vision reused only when provider+model match). Score-only mode = reuse scripts/score_only.py logic moved into an app module: cached preprocess + features.json for the target model required, then pipeline.run_prompt -> scoring.score -> llm.py; answers written to uploads/_bulk/<job_id>/<session_id>/answers.jsonl. Endpoints (require_admin): GET /api/bulk/plan, POST /api/bulk, POST /api/bulk/cancel, bulk block in GET /api/pipeline/status. Queue persisted in uploads/_bulk/<job_id>/job.json so a restart resumes. UI: admin-only Bulk run panel on the Dashboard with session multi-select, prompt picker (P5 excluded), provider/model picker as renderLlmPicker, Full/Score-only toggle, confirm with cost preview, progress banner and Cancel. Found while reading: POST /api/collections and POST /api/collections/{cid}/children have no auth.
- **Dev 2 (Invariants & Edge Cases):** Invariants: admin only; only P6.x (P5 is the fixed baseline, refused like runs.plan does); prompt_sha256 recorded per run/answer; all scoring through pipeline.summary/scoring.score/llm.py so no sampling params, rule guard in code (model verdict kept), injection guard apply; blank stays None; ground truth never written, evaluate.py the only reader. Edge cases: score-only must never call analyse() for missing features (hidden paid vision call) - strict path that fails up front; session without ground truth allowed, evaluation shows not available; unknown/deleted prompt -> 422 at plan, KeyError per video handled; ProviderUnavailable/VisionUnsupported stop the job, RateLimited marks partial and stops new calls; on startup orphaned 'running' runs/jobs become partial; DELETE /api/prompts/{id} returns 409 while a bulk job uses it. Cost: plan shows sessions x videos x (vision unless reused + 1 scoring), disk estimate for full children; paid providers need explicit confirm; claude_code concurrency <= 2; started_by audited.
- **QA (Testability & Acceptance):** New tests/test_bulk_runs_offline.py using the tests/test_runs.py env pattern (monkeypatched vision.analyse, scoring.llm.complete, media.transcribe counters), RBAC fixtures brand_nike_client/unauth_client (module added to conftest auto-auth exclusion), provider fakes from tests/test_llm_providers.py. Not offline-testable: real cost/latency, real refusals, confirm dialog look -> live smoke on a separate port with throwaway users file, cached runs or Ollama only.
- **Agreed Technical Strategy:** Admin-only bulk job on the Dashboard over N selected sessions with one (prompt P6.x, provider, model, mode). Plan endpoint (no model call, writes nothing) previews calls, missing-vision videos, disk and confirm text; start rejects 409 when any job runs or when score-only lacks features for the chosen model (listing videos). Full mode creates one run per session through runs semantics, pinned to that session (open session untouched). Score-only reuses cached preprocess + same-model features and writes lightweight answers.jsonl under uploads/_bulk/<job_id>/<session_id>/ with prompt id+sha, provider, model, verdicts before/after rule guard; evaluation computed against each session's locked ground truth via evaluate.py. Sequential execution in the one-job lock, cancel between videos, persisted job file for resume after restart, partial on provider errors. P5 is not scored in bulk. Also add require_admin to POST /api/collections and POST /api/collections/{cid}/children.

#### Acceptance Criteria
- [ ] POST /api/bulk, GET /api/bulk/plan and POST /api/bulk/cancel use require_admin: brand/tester -> 403, no token -> 401, and a refused request creates nothing under uploads/.
- [ ] Request takes session_ids (>=1, existing), prompt_id, provider, model, mode in {full, score_only}; unknown prompt, P5, unconfigured provider or unknown session -> 422 with nothing created.
- [ ] Score-only makes zero vision, Whisper and ffmpeg calls; if any selected session lacks cached features for the chosen provider+model, start returns 409 listing session/video ids before any model call (no fallback to full).
- [ ] Score-only writes uploads/_bulk/<job_id>/<session_id>/answers.jsonl and creates no session copies; each answer records prompt_id, prompt_sha256 (matching the library), provider, model, model verdict and final verdict.
- [ ] Full mode calls vision once per video per session and records a run (prompt_id, prompt_sha256, provider, model, mode, started_by) per session following runs semantics; answers are cached under llm/<provider>--<model>/ and never reuse another model's cache.
- [ ] The admin's open session is unchanged after a bulk job (dataset._activate never called).
- [ ] P5 files (app/p5_template.txt, app/flatten.py) and locked ground truth are byte-identical after a bulk job; ground truth edits still return 409; blank metrics stay None and rule-guard videos end DEFER_TO_HUMAN with the model verdict kept.
- [ ] A second job start while any job runs returns 409; Cancel stops between videos; a provider error marks the job/session partial and a rerun redoes only missing (session, video) pairs; a job left running by a restart becomes partial and resumable.
- [ ] Paid providers (anthropic, openai, gemini) require confirm=true; without it start returns 409 with the cost preview. claude_code and ollama need no confirm. The plan endpoint makes no model call and writes nothing.
- [ ] Dashboard shows an admin-only Bulk run panel (session multi-select, prompt, provider/model, Full/Score-only, confirm, progress, Cancel) and per-session results with not available for missing values; non-admins do not see it.
- [ ] POST /api/collections and POST /api/collections/{cid}/children require admin.

#### Test Plan
- test_bulk_non_admin_403_and_writes_nothing / test_bulk_unauthenticated_401
- test_bulk_validation_422 (unknown prompt, P5, unknown session, bad mode, unconfigured provider)
- test_score_only_zero_vision_transcribe_calls and test_score_only_no_session_copies_writes_answers_jsonl
- test_score_only_missing_features_409_lists_videos_before_any_call
- test_full_mode_vision_per_video_and_run_record_fields
- test_model_switch_never_reuses_other_model_cache
- test_open_session_unchanged_after_bulk
- test_p5_and_ground_truth_bytes_unchanged; test_blank_metrics_none_and_guard_defers
- test_concurrent_start_409; test_cancel_between_videos; test_provider_error_partial_then_resume_only_missing; test_orphaned_running_job_marked_partial_on_startup
- test_paid_provider_requires_confirm; test_plan_writes_nothing_calls_no_model
- test_no_sampling_params_sent (assert no temperature/top_p/top_k kwargs to complete)
- test_collection_create_and_children_require_admin
- Live smoke on a separate port with throwaway users file: plan + score-only bulk over 2 sessions with cached features

---

### FEAT-019: Admin: resume stopped runs, choosing Claude API or this machine
- **Type:** feature
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-9
- **Description:** As an admin I see every stopped run on one 'Stopped runs' page (partial bulk jobs and partial single-session runs, incl. collection runs), with why it stopped (cancelled / server restart / provider error / usage limit with reset time), and I resume it choosing the provider: 'Claude API' (anthropic, paid) or 'This machine' (claude_code, subscription). Resume scores only the missing videos. Switching provider keeps the same run (marked mixed) when the model id is the same; a different model id falls back to a new child run. Resume is always manual (no auto-resume at the usage-limit reset).

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Stopped = session.json run.status partial (video error, cancel, recover_orphans) or job.json status partial (incl. stop_error RateLimited); collection-test runs are session runs. New admin page #/stopped backed by GET /api/admin/stopped scanning uploads/*/session.json and uploads/_bulk/*/job.json (kind, session/collection, prompt, provider/model, scored/videos, reason, resets_at). Badges on the Dashboard bulk table and the session run banner. Resume: POST /api/admin/runs/{sid}/resume {provider?, model?, confirm} runs runs.run_for_session pinned inside a one-session bulk-style job (open session untouched); POST /api/bulk/{job_id}/resume gains optional provider/model. Reuse _bulk_gate for the paid confirm + call estimate. Mixed run (same model id only): run.passes [{provider, model, started_at, videos}], run.mixed=true, same run n; per-video cache resolved from the pass that scored it (stage_file callers in views and evaluate.py); copy finished features.json across provider slugs (vision does not depend on prompt), never copy score answers. Score-only answers.jsonl lines carry provider. Bug alongside: single-session jobs.start does not stop on RateLimited.
- **Dev 2 (Invariants & Edge Cases):** Invariants: a run is one (prompt, provider, model) today (runs._same_setup) - mixed runs are the explicit, recorded exception, same prompt + same model id only, provenance per video; caches stay per provider--model; P6.x only, P5 never rerun; blank != 0, rule guard after the new provider's answer, locked ground truth unchanged; no sampling params; admin only. Paid safety: cost preview + confirm on every paid resume; free models.list() key check before start/resume (catches dead key, not low credit); widen STOP_ERRORS (app/score_only.py) with AuthenticationError, PermissionDeniedError, BadRequestError mentioning credit balance; 529 overloaded retried, not a stop; ANTHROPIC_API_KEY never in claude_code env. claude_code: RateLimited(resets_at) stored in job.json/run record so UI shows 'resumable after HH:MM'; not logged in -> ProviderUnavailable (binary check only; login check needs verification). Three stop reasons shown: cancelled, stop_error, interrupted_at (one video may be redone). One-job slot: resume while busy -> 409, never queued.
- **QA (Testability & Acceptance):** Today resume_bulk reuses job settings and BulkResume carries only confirm; run_for_session with another provider makes a child that reruns everything - mixed-run mode is the core change. New tests/test_resume_stopped_runs.py reusing env/real_auth fixtures and fakes from tests/test_bulk_runs_offline.py, plus a recording fake per adapter (fake Anthropic client, fake claude -p subprocess) appending (provider, model, video_id). Not offline-testable: real claude -p login/usage-limit message, real Anthropic 401/billing, UI flow beyond a throwaway-port curl smoke.
- **Agreed Technical Strategy:** Admin 'Stopped runs' page lists partial bulk jobs and partial session runs with stop reason and resets_at. Resume (manual only) takes an optional provider/model: same provider = plain resume; different provider with the same model id = same run marked mixed (run.passes per provider with their videos, run.mixed=true, features.json copied across slugs, score answers never copied, evaluations/exports labelled mixed and per-video provenance kept); different model id = new child run as today. Paid (anthropic) resume needs confirm with call estimate and a free models.list() key check before taking the one-job slot. Stop errors widened (401, permission, credit balance, rate limit) for bulk and single-session jobs; RateLimited reset time stored and shown. Open session never changes; P5, blank!=0, rule guard and locked ground truth intact.

#### Acceptance Criteria
- [ ] GET /api/admin/stopped lists partial bulk jobs and partial session runs with kind, prompt, provider/model, scored/videos, reason (cancelled / interrupted / stop_error) and resets_at when known; 401 without token, 403 for brand/tester, writes nothing.
- [ ] Resume with the same provider makes model calls only for missing videos (zero for videos already cached) and skips sessions already done.
- [ ] Resume switching provider with the same model id keeps the same run number, sets run.mixed=true and appends a pass {provider, model, started_at, videos}; new answers go under runs/<vid>/llm/<new provider>--<model>/, the old provider's cache is unchanged, and each video's result is attributed to the provider that scored it in views, evaluation and export.
- [ ] Resume switching to a different model id creates a new child run (current behaviour) and says so in the preview.
- [ ] Score-only bulk resume on another provider records provider per answers.jsonl line; if same-model vision features are missing it still returns 409 listing videos (no hidden vision calls).
- [ ] Paid (anthropic) resume without confirm=true returns 409 confirm_required with a call estimate and no adapter call; a dead key (fake models.list 401) is rejected before the job takes the slot. claude_code resume needs no confirm.
- [ ] AuthenticationError (401), PermissionDeniedError, credit-balance BadRequestError and RateLimited/429 stop a bulk job and a single-session run (status partial, stop_error set, no further video starts); RateLimited stores resets_at and the UI shows 'resumable after HH:MM'; 529 overloaded does not stop the job.
- [ ] Resume while any job runs returns 409 busy; resuming a done job returns 409 complete; unknown job/session returns 404. Nothing auto-resumes.
- [ ] The admin's open session (config.DATASET_ID and its session.json llm) is byte-identical after any resume; the ANTHROPIC_API_KEY is never passed to the claude_code subprocess.
- [ ] Invariants hold: rule guard runs after the new provider's answer with the model verdict kept, blank metrics stay None, P5 files and locked ground truth bytes unchanged, no sampling params, codemap --check passes.
- [ ] UI: admin-only 'Stopped runs' page and Resume dialog with a provider choice 'Claude API (paid)' / 'This machine (subscription)', model picker, call estimate and paid confirm; mixed runs labelled in Dashboard/Evaluation.

#### Test Plan
- tests/test_resume_stopped_runs.py: test_list_stopped_admin_only_and_writes_nothing; test_list_shows_reason_and_resets_at
- test_resume_same_provider_calls_only_missing_videos (recorded call list == missing ids)
- test_resume_switch_same_model_is_mixed_same_run_n; test_resume_switch_calls_cc_adapter_not_anthropic (and vice versa)
- test_mixed_run_attribution_in_views_evaluation_export; test_switch_leaves_other_provider_cache_untouched; test_features_copied_scores_not_copied
- test_resume_switch_other_model_creates_child
- test_score_only_resume_records_provider_per_line; test_score_only_switch_missing_features_409
- test_resume_paid_without_confirm_409_zero_calls; test_resume_paid_dead_key_rejected_before_slot; test_resume_claude_code_no_confirm
- test_stop_errors_401_permission_credit_ratelimit_stop_bulk_and_single_session; test_overloaded_529_does_not_stop; test_ratelimited_stores_resets_at; flip tests/test_bulk_qa_sprint8.py::test_dead_key_401_stops_the_bulk_job from xfail to pass
- test_resume_busy_409; test_resume_complete_409; test_resume_unknown_404; test_no_auto_resume
- test_open_session_unchanged_after_resume; test_api_key_not_in_claude_code_env
- test_p5_ground_truth_bytes_unchanged_and_blank_none_after_mixed_resume; static UI test for the Stopped runs page and provider choice
- Live smoke on a throwaway port/users/uploads with fake adapters: stop a claude_code run with a fake RateLimited, resume on anthropic (fake) with confirm, check mixed record

---

### BUG-004: Stale stopped bulk job re-scores every video after its run was finished elsewhere
- **Type:** bug
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-10
- **Description:** A partial bulk job stays in GET /api/admin/stopped and its resume plans a new child that re-scores every video, even when the target session's run was already completed another way (admin run resume or Start pipeline). On the Claude API this is paid duplicate work.
- **Affected:** app/jobs.py:392 (bulk_resume_plan, todo :414), app/jobs.py:462 (stopped), app/jobs.py:366 (run_resume_plan)
- **Related:** FEAT-019

#### Bug Report
- **Severity:** high
- **Expected:** A bulk session whose target run is already done (by any job) counts as done: the job drops off the stopped list (or shows 0 calls) and resume makes no model calls; run_resume_plan refuses or reconciles a run whose run.job_id points to a partial bulk job
- **Actual:** jobs.stopped() and bulk_resume_plan only read job.sessions[sid].status, never the target session's run record
- **Steps to reproduce:**
  1. claude_code bulk job on session S3 stops partway (usage limit)
  2. Finish S3's run another way: POST /api/admin/runs/S3/resume, or Start pipeline inside S3
  3. GET /api/admin/stopped still lists the bulk job
  4. GET /api/bulk/<job>/resume/plan returns action child with 3 scoring calls; resuming creates a child that re-scores everything

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** N/A
- **Dev 2 (Invariants & Edge Cases):** N/A
- **QA (Testability & Acceptance):** N/A
- **Agreed Technical Strategy:** Reconcile bulk job sessions with the target session's run record (status done -> mark the bulk session done, persist to job.json) in stopped(), bulk_resume_plan and resume_bulk; a job with every session reconciled becomes done. Keep vision/score caches untouched.

#### Acceptance Criteria
- [ ] After a bulk job's target run is finished elsewhere, the job is not listed in /api/admin/stopped (or marked done) and its resume plan shows 0 calls / blocking complete
- [ ] Resuming such a job makes zero model calls and creates no child
- [ ] Jobs whose target run is still partial behave as today

#### Test Plan
- Flip tests/test_resume_qa_sprint9.py::test_stale_bulk_job_after_its_run_was_resumed_elsewhere from strict xfail to pass
- test_partial_bulk_job_still_listed_when_target_run_partial

---

### BUG-005: No API key check on a new paid bulk start
- **Type:** bug
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-10
- **Description:** POST /api/bulk with a paid provider (anthropic/openai/gemini) skips llm.check_key; only resume (_resume_gate) runs it. A dead key still stops the job after its first failed call, but the agreed strategy is a free key check before start and resume.
- **Affected:** app/main.py:1343 (POST /api/bulk), app/main.py:1406 (_resume_gate)
- **Related:** FEAT-018

#### Bug Report
- **Severity:** low
- **Expected:** 422 key_rejected with the reason before the job takes the one-job slot; zero messages calls
- **Actual:** Job starts, makes one failing scoring call, then stops partial with ProviderAuthError
- **Steps to reproduce:**
  1. Set a dead ANTHROPIC_API_KEY (or fake models API raising 401)
  2. POST /api/bulk with provider anthropic, confirm true

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** N/A
- **Dev 2 (Invariants & Edge Cases):** N/A
- **QA (Testability & Acceptance):** N/A
- **Agreed Technical Strategy:** Call llm.check_key(provider, model) in the POST /api/bulk gate after confirm and before jobs.start_bulk, same 422 key_rejected shape as resume; the plan endpoint stays free of key calls.

#### Acceptance Criteria
- [ ] Dead key on a paid bulk start -> 422 key_rejected, nothing written under uploads/_bulk, zero messages.create calls
- [ ] claude_code/ollama starts unchanged; good key starts as today

#### Test Plan
- test_bulk_start_paid_dead_key_422_before_slot; test_bulk_start_claude_code_no_key_check

---

### TEST-001: Tests write temporary sessions into the real uploads/ folder
- **Type:** test
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-10
- **Description:** tests/test_admin_session_parity_offline.py (4 folders), tests/test_blind_review_offline.py (5) and tests/test_normal_user_pipeline_offline.py (4) create and delete session folders plus a temporary _trash directly in the real uploads/. They clean up on success, but a failing or interrupted test can leave sessions in real data, and they caused random failures when other processes used uploads/.
- **Affected:** tests/test_admin_session_parity_offline.py, tests/test_blind_review_offline.py, tests/test_normal_user_pipeline_offline.py
- **Related:** FEAT-019

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** N/A
- **Dev 2 (Invariants & Edge Cases):** N/A
- **QA (Testability & Acceptance):** N/A
- **Agreed Technical Strategy:** Move these tests onto the tmp uploads fixture pattern (monkeypatch config.UPLOADS and derived paths, as tests/test_runs.py / tests/test_bulk_runs_offline.py do); add a session-scoped guard in conftest that fails if any test writes under the real uploads/.

#### Acceptance Criteria
- [ ] Full suite leaves the real uploads/ byte-identical (snapshot before/after) and creates nothing there during the run
- [ ] The three files pass on tmp uploads with the same assertions

#### Test Plan
- conftest guard test: real uploads/ untouched during the suite; run the full suite 3x with no flakes

---

### FEAT-020: Collection Dashboard: scope bulk job list and update top KPI tables from selected bulk job
- **Type:** feature
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-11
- **Description:** On the Collection Dashboard (#/collections/<id>), network_logs/invoice-generated-sri-waiting-not-error-yet.har shows GET /api/bulk returns all bulk jobs globally without indicating whether a job targets the open collection's runs or other sessions, while collectionDashboard() above only renders the collection's own runs against cac_outcome (showing '—' when real CAC is absent, as on Deuna). Selecting a bulk job in Recent bulk jobs only expands #br-detail below instead of updating the KPI summary and per-run tables above. Add collection-overlap labeling/filtering on the bulk job list and allow selecting a bulk job to populate the top KPI tables (Accuracy, Recall, Precision, F1, False SCALE, Winners Caught) with fallback from cac_outcome to expected_verdict/expected_scale.
- **Affected:** app/main.py, app/jobs.py, app/score_only.py, app/static/app.js
- **Related:** FEAT-018, FEAT-019

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** 1. Backend (app/main.py, app/jobs.py, app/score_only.py): Extend GET /api/bulk/{job_id} (or add GET /api/bulk/{job_id}/evaluation) to return a job-level aggregate summary (mean/min/max accuracy, precision, recall, F1, mean/total false SCALE, winners caught) computed read-only across finished sessions for both score_only (so.evaluate_answers) and full (evaluate.run(run_missing=False)) modes, plus per-provider breakdown for unmixed vs mixed passes. 2. Frontend (app/static/app.js): In brJobsHtml(), compare each job's settings.session_ids against the open collection's runIds to badge exact match / partial overlap / other sessions and default-filter or toggle 'This collection only' vs 'All jobs'. When the admin selects a bulk job ('Show KPIs above' / clicking a job), re-render collectionDashboard() above with that job's aggregate and per-session KPIs (plus a banner and 'Back to collection runs' button), supporting expected_verdict/expected_scale fallback when cac_outcome has 0 samples.
- **Dev 2 (Invariants & Edge Cases):** Enforce read-only evaluation (zero LLM calls, zero writes to session folders or job.json); preserve blank-is-not-zero by keeping missing cac_outcome, unlocked ground truth, and partial/error sessions as None and rendering 'not available' / '—' (never 0); keep all ground truth reads isolated inside app/evaluate.py (via so.evaluate_answers / evaluate.run); preserve require_admin RBAC on all /api/bulk* endpoints so brand/tester users never access bulk job metadata or cross-session KPIs; clearly flag mixed-provider jobs (mixed: true, providers) and exclude mixed entries from single-provider comparisons.
- **QA (Testability & Acceptance):** Verify offline backend aggregation and UI state transitions without network or paid API calls: test exact-match vs partial vs foreign bulk job labeling against collection runIds; test top KPI table update for score_only (Deuna-style expected_verdict fallback with no CAC) and full (XTB-style cac_outcome); verify switching back to collection runs restores the original view; verify null/unlocked metrics stay None/'not available' and non-admin requests return 401/403.
- **Agreed Technical Strategy:** 1. Add read-only job-level KPI aggregation helper in app/jobs.py (calling so.evaluate_answers for score_only and evaluate.run(run_missing=False) for full) exposed on GET /api/bulk/{job_id} under 'aggregate' (with both cac_outcome and expected_verdict/expected_scale measures, None when unavailable). 2. In app/static/app.js renderBulkPanel/brJobsHtml, classify each job in GET /api/bulk against b.runIds (Exact match / N of M runs / Other sessions) and add a 'This collection' filter toggle. 3. Add a 'View KPIs above' / active job selector in brJobsHtml/brDetailHtml that updates state.coll.bulkJob and re-renders collectionDashboard() above with Accuracy, Precision, Recall, F1, False SCALE, and per-run rows (with cac_outcome -> expected_verdict fallback and a 'Back to collection runs' reset). 4. Add offline pytest coverage in tests/test_bulk_kpis_offline.py and Node JS render checks in tests/test_bulk_ui.py.

#### Acceptance Criteria
- [ ] Recent bulk jobs on #/collections/<id> clearly badges whether each job matches all runs of the open collection, a subset, or other sessions, with a filter toggle for this collection's jobs
- [ ] Selecting a bulk job updates the top collectionDashboard() KPI summary table and per-run table with that job's evaluated metrics (Accuracy, Precision, Recall, F1, False SCALE, Winners Caught) and shows a clear banner with a reset button back to the collection's own runs
- [ ] KPI tables display cac_outcome metrics when available and automatically fall back to expected_verdict / expected_scale when real CAC outcomes are absent (e.g. Deuna)
- [ ] Missing metrics, unscored sessions, and unlocked ground truth remain None on the backend and render as 'not available' or '—' in the UI, never 0
- [ ] Viewing or switching bulk job KPIs makes zero LLM/vision calls, writes nothing under uploads/, and keeps /api/bulk* strictly admin-only (401/403 for non-admins)

#### Test Plan
- tests/test_bulk_kpis_offline.py: Test job-level KPI aggregation for score_only and full bulk jobs, expected_verdict fallback when cac_outcome is absent, unlocked ground truth returning None, mixed-provider attribution, zero session writes, and 401/403 RBAC
- tests/test_bulk_ui.py: Node-based render tests verifying collection-overlap badges/filtering in brJobsHtml, top KPI table re-rendering from a selected bulk job, reset to collection runs, and 'not available'/'—' rendering for null metrics
- .venv/bin/python -m pytest -q tests && .venv/bin/python scripts/codemap.py --check

---

### FEAT-021: Admin All-Runs Evaluation Metrics Dashboard (sessions, collections, and bulk jobs)
- **Type:** feature
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-11
- **Description:** As an admin user, I want to view the evaluation metrics (Accuracy, Precision, Recall, F1, False SCALE/FP, Winners Caught, Human comparison, and timing) across all runs in the system—individual sessions, collection runs, and score-only bulk jobs—inside the admin #/reports screen (FEAT-013), grouped by campaign with expandable run rows, pagination for 400+ runs, and filters by campaign, prompt version, provider/model, mode, and status.
- **Affected:** app/main.py, app/evaluate.py, app/collection.py, app/jobs.py, app/static/index.html, app/static/app.js
- **Related:** FEAT-013, FEAT-018, FEAT-020

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** 1. Backend (app/main.py, app/evaluate.py, app/jobs.py): Add admin-only GET /api/admin/evaluations (filters: campaign/brand, collection_id, prompt_id, model, mode=all|full|score_only, status, page/limit) evaluating both full pipeline sessions via config.pinned(config.session_paths(sid)) + evaluate.run(run_missing=False) and score_only bulk job runs via so.evaluate_answers(job_id, sid). Aggregate campaign summary groups (mean/min/max across runs, plus human baseline comparison) and paginated campaign groups with expandable per-run rows, backed by an mtime-checked read-through summary cache so 400+ sessions load rapidly without mutating config.DATA. 2. Frontend (app/static/index.html, app/static/app.js): Integrate into the admin #/reports screen planned by FEAT-013 as its default All-Runs Evaluation Dashboard section with campaign header rows, expandable per-run breakdown, filter bar, pagination controls, and export hooks.
- **Dev 2 (Invariants & Edge Cases):** Enforce strictly read-only evaluation (run_missing=False, zero LLM/vision calls, zero sampling parameters, zero writes into session folders). Never call config.activate() from a request; always use config.pinned() under lock so concurrent jobs are unaffected. Preserve blank-is-not-zero end to end: unlocked ground truth, missing CAC outcomes, and undefined precision/F1 remain None on the API and render as 'not available' or '—', never 0. Keep ground truth file access strictly isolated to app/evaluate.py. Gate endpoints with require_admin (401 unauthenticated, 403 non-admin). Clearly mark mixed-provider runs (mixed=true, providers) and exclude them from single-provider averages.
- **QA (Testability & Acceptance):** Confirmed placement (#/reports screen from FEAT-013), scope (full pipeline runs + score_only bulk jobs), and table layout (grouped by campaign with expandable run rows + pagination). Offline tests in tests/test_admin_evaluations_offline.py must cover 401/403 RBAC, full + score_only evaluation parity, expected_verdict fallback when real CAC is absent, unlocked ground truth returning None/'not available', mixed-provider attribution, campaign grouping + pagination accuracy, zero LLM calls, and open-session invariance. Node UI tests in tests/test_sessions_ui.py / tests/test_bulk_ui.py must cover admin-only visibility, campaign expand/collapse, blank-is-not-zero rendering, and pagination/filter controls.
- **Agreed Technical Strategy:** Expose an admin-only GET /api/admin/evaluations endpoint that aggregates campaign-grouped and per-run evaluation metrics across both full pipeline sessions (via config.pinned + evaluate.run(run_missing=False)) and score_only bulk jobs (via so.evaluate_answers), with pagination, multi-facet filtering, mtime-keyed summary caching, and blind human reviewer comparison. Render inside the admin #/reports view (FEAT-013) as campaign summary rows with expandable per-run detail rows, blank-safe formatting, and export.

#### Acceptance Criteria
- [ ] Admin can view all-runs evaluation metrics (Accuracy, Precision, Recall, F1, False SCALE, Winners Caught, Human comparison) inside the admin #/reports screen (FEAT-013)
- [ ] Includes both full pipeline session/collection runs and score_only bulk job runs
- [ ] Default view groups runs by campaign with expandable per-run detail rows and server/client pagination suited for 400+ runs
- [ ] Supports filtering by campaign/collection, prompt version, provider/model, mode (full vs score_only), and run status
- [ ] Uses cac_outcome when present and falls back to expected_verdict / expected_scale when real CAC is absent, keeping missing/unlocked values as None / 'not available' (never 0)
- [ ] Strictly read-only (zero LLM calls, zero writes to session folders) and never switches the server's open session (uses config.pinned)
- [ ] Admin-only RBAC: non-admin roles receive 403 Forbidden and unauthenticated requests receive 401 Unauthorized; UI entry is hidden for non-admins

#### Test Plan
- tests/test_admin_evaluations_offline.py: Test 401/403 RBAC, full + score_only aggregation, campaign grouping + pagination, expected_verdict fallback, unlocked ground truth -> None, mixed-provider labeling, filters, zero LLM calls, and open session invariance
- tests/test_sessions_ui.py / tests/test_bulk_ui.py: Node render checks for #/reports all-runs section visibility (admin-only), campaign-grouped expandable rows, blank-is-not-zero rendering, pagination, and filter controls

---

### FEAT-022: Redesign /reports Admin Screen for Visual Hierarchy, Scannability & Usability
- **Type:** feature
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-12
- **Description:** Improve the visual design, layout, typography, spacing, and interaction polish of the admin #/reports screen inside PartGram's mint-and-ink palette (#2ECC8F / #1A1A2E). Move inline .rep-* rules from app/static/index.html into responsive app/static/style.css rules, introduce a top workspace header with clean sub-tabs ('All-Runs Evaluation' and 'Report Builder', auto-selecting Report Builder on deep links like #/reports?session=..|collection=..), un-cramp KPI cards with AI-vs-Human visual comparison bars, add active filter chips, and make the campaign-grouped evaluation table sortable with sticky headers and distinct visual hierarchy.
- **Affected:** app/static/index.html, app/static/style.css, app/static/app.js, tests/test_sessions_ui.py, tests/test_bulk_ui.py, tests/test_resume_ui.py
- **Related:** FEAT-013, FEAT-021

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** 1. Styles (app/static/index.html, app/static/style.css): Extract the inline .rep-* style block out of index.html into modular, mobile-responsive rules in style.css refined within PartGram's mint-and-ink tokens (#2ECC8F, #1DB97A, #1A1A2E, #F5F7F5, #F0FFF8); bump style.css?v= and app.js?v=. 2. Layout & Sub-tabs (app/static/app.js): Add a focused #/reports workspace header with top sub-tabs switching between 'All-Runs Evaluation' (default on #/reports) and 'Report Builder' (auto-selected on #/reports?session=..|sessions=..|collection=.. deep links or switchable anytime). 3. All-Runs Evaluation Polish: Replace cramped 5-column KPI boxes with spacious, readable KPI cards (separating Accuracy, Precision/Recall/F1 cleanly, showing spread ranges and AI-vs-Human visual comparison bars); render active filter chips with quick individual clear buttons; add sticky table headers, client-side column sorting on Accuracy/Precision/Recall/F1/False SCALE/Winners Caught/Campaign, sharper visual distinction between collapsible campaign summary rows and indented run detail rows, and cleaner by_llm / mixed-runs presentation. 4. Report Builder Polish: Cleaner scope segmented controls, refined session multi-select cards, and clear inline Markdown/CSV/JSON preview framing.
- **Dev 2 (Invariants & Edge Cases):** Keep strictly frontend-only with zero changes to app/evaluate.py, app/report.py, app/jobs.py, app/main.py, or app/p5_template.txt. Preserve blank-is-not-zero across every redesigned KPI card, comparison meter bar, sort comparator (nulls always sorted last/separately, never treated as 0), and table cell ('not available' / '—', never 0 or 0%). Preserve adminOnly nav visibility, isAdminUser() route bounce, zero active-session mutation, esc()-sanitized Markdown/CSV/JSON previews, visible keyboard focus, and reduced-motion/mobile responsiveness.
- **QA (Testability & Acceptance):** Confirmed sub-tab architecture ('All-Runs Evaluation' | 'Report Builder'), KPI + AI-vs-Human bar + sortable sticky campaign table + filter chip upgrades, and mint-and-ink styling in style.css. Update tests/test_sessions_ui.py, tests/test_bulk_ui.py, and tests/test_resume_ui.py for bumped ?v= tags and sub-tab routing (default All-Runs tab vs Report Builder deep link), column sorting (including null handling), active filter chip removal, AI-vs-Human meter rendering when null vs numeric, admin-only RBAC, and blank-is-not-zero invariants.
- **Agreed Technical Strategy:** Extract inline #/reports styles into responsive PartGram mint-and-ink CSS in app/static/style.css, restructure renderReports() around clean top sub-tabs ('All-Runs Evaluation' vs 'Report Builder' with deep-link auto-tab selection), upgrade All-Runs with spacious KPI cards, AI-vs-Human visual comparison bars, active filter chips, and a sortable sticky-header campaign/run table, and refine Report Builder controls and preview styling without altering backend endpoints.

#### Acceptance Criteria
- [ ] All .rep-* styles moved out of app/static/index.html into responsive app/static/style.css using PartGram's mint-and-ink palette (#2ECC8F / #1A1A2E), with bumped style.css?v= and app.js?v=
- [ ] #/reports displays a workspace header with sub-tabs switching cleanly between 'All-Runs Evaluation' (default) and 'Report Builder' (auto-selected on ?session=/ ?collection= deep links)
- [ ] All-Runs Evaluation view renders spacious KPI cards, AI-vs-Human visual comparison bars, removable active filter chips, and a sortable sticky-header campaign-grouped table with clear hierarchy between campaign headers and nested run rows
- [ ] Blank-is-not-zero preserved everywhere: null/unlocked metrics render 'not available' / '—', comparison bars omit or show unavailable states cleanly, and sorting places null metrics consistently without coercing to 0
- [ ] Admin-only RBAC, zero active-session switching, and esc()-escaped Markdown/CSV/JSON report previews remain intact and responsive on mobile widths

#### Test Plan
- tests/test_sessions_ui.py: verify style.css/app.js ?v= tags, inline <style> removal from index.html, sub-tab switching between All-Runs Evaluation and Report Builder (including deep-link auto-tab), admin-only guard, and safe Report Builder rendering
- tests/test_bulk_ui.py: verify redesigned KPI cards, AI-vs-Human comparison bars, active filter chip clearing, campaign table sorting with null handling, and blank-is-not-zero invariants
- tests/test_resume_ui.py + full offline suite: update ?v= version assertions and run .venv/bin/python -m pytest -q tests && .venv/bin/python scripts/codemap.py --check

---

### FEAT-023: Add Mean Run Duration and Human Review Time to #/reports All-Runs Dashboard
- **Type:** feature
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-12
- **Description:** Display both AI run duration (mean/min-max run duration and per-video mean when recorded) and human blind review time (mean time per video/run) side by side across the #/reports All-Runs Evaluation Dashboard: in a top KPI summary card, in each campaign summary row, in each nested run row (explicit Review Time / Duration column rather than tucked in subtitles), and in All-Runs CSV/Markdown exports.
- **Affected:** app/jobs.py, app/static/app.js, tests/test_admin_evaluations_offline.py, tests/test_bulk_ui.py
- **Related:** FEAT-021, FEAT-022

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** 1. Backend (app/jobs.py): In all_evaluations() campaign summaries and top-level summary/by_llm aggregates, compute mean_duration_s, min_duration_s, max_duration_s, timed_runs (count of runs with duration_s != None), and mean_per_video_s (mean of timing.end_to_end.mean_s across runs when present) for AI run execution, alongside pooled and per-campaign human.mean_minutes (and human.mean_s) for blind review time. Also populate mean_per_video_s on each run entry from timing.end_to_end.mean_s when available. 2. Frontend (app/static/app.js): On #/reports All-Runs Evaluation Dashboard, add a top KPI card + column for Review Time / Duration showing AI mean run duration (with per-video mean + min-max spread on campaign headers) side by side with human blind review mean time; expose each run's duration_s, per-video mean, and human mean time in nested run rows; include mean_duration_s, mean_per_video_s, and human_mean_minutes in repAllRunsCsv/repAllRunsMarkdown exports.
- **Dev 2 (Invariants & Edge Cases):** Enforce blank-is-not-zero across every time aggregation: runs without duration_s, runs without per-video timing, and runs/campaigns without human review minutes must be excluded from the mean denominator (timed_runs) and remain None on the API, rendering 'not available' or '—' in UI and CSV/Markdown (never 0 or 0s). Keep AI run duration clearly labeled and distinct from human blind review time (never mix seconds and minutes). Strictly read-only: zero LLM calls, zero writes under uploads/, and existing mtime cache keys remain valid.
- **QA (Testability & Acceptance):** Confirmed target screen (#/reports All-Runs Evaluation Dashboard) and dual metrics (AI run duration + human blind review time side by side). Extend tests/test_admin_evaluations_offline.py to verify mean_duration_s/min_duration_s/max_duration_s/timed_runs/mean_per_video_s and human.mean_minutes skip None values accurately and return None when 0 runs are timed. Extend tests/test_bulk_ui.py to verify the #/reports KPI card, campaign summary cell, nested run row cell, CSV/Markdown export columns, and 'not available' / '—' rendering for untimed runs.
- **Agreed Technical Strategy:** Extend app/jobs.py all_evaluations() (top summary, by_llm, campaign summaries, and run rows) with null-safe AI run duration and per-video mean stats alongside human blind review mean time, then surface both metrics side by side in the #/reports All-Runs Evaluation KPI cards, campaign/run table column, and CSV/Markdown exports in app/static/app.js.

#### Acceptance Criteria
- [ ] #/reports All-Runs Evaluation top KPI cards show AI mean run duration and human blind review mean time side by side
- [ ] Campaign summary rows display mean (with min-max range) AI run duration alongside campaign human blind review mean time
- [ ] Each nested run row shows its AI run duration (and per-video mean when recorded) alongside that run's human blind review mean time
- [ ] All-Runs CSV and Markdown exports include the AI duration and human mean review time fields
- [ ] Blank-is-not-zero preserved: untimed runs are skipped in means, return None when no timed runs exist, and render 'not available' / '—' (never 0)

#### Test Plan
- tests/test_admin_evaluations_offline.py: test mean_duration_s, min/max, timed_runs, mean_per_video_s, and human.mean_minutes across full + score_only runs with mixed None values and zero-timed campaigns returning None
- tests/test_bulk_ui.py: Node render checks for #/reports top KPI card, campaign/run Review Time cells, CSV/Markdown exports, and '—' / 'not available' when times are null

---

### CHORE-001: Encrypted, verified backup of uploads/ on the external drive
- **Type:** chore
- **Priority:** P0
- **Status:** `completed`
- **Sprint:** sprint-13
- **Description:** Archive uploads/ (167,262 files, 44.7 GB logical) into one encrypted file in the user's chosen folder on the external drive, before any migration. The drive is exFAT with 128 KB blocks, so one image is used instead of a folder copy. Originals stay on the Mac.
- **Affected:** uploads/

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Encrypted macOS disk image (hdiutil, AES-256) written straight to the drive: opens natively, no 45 GB staging copy on the Mac (11 GB free). Hash manifest of the originals first.
- **Dev 2 (Invariants & Edge Cases):** The password never reaches git, tickets, logs or command arguments (stdin only). App stopped so files do not change.
- **QA (Testability & Acceptance):** Mount read-only and compare every file's hash with the manifest; counts must match exactly.
- **Agreed Technical Strategy:** Manifest, encrypted image, read-only mount, full hash comparison, keep originals.

#### Acceptance Criteria
- [ ] One encrypted image is on the external drive
- [ ] Opening it needs the password
- [ ] File count and every SHA-256 match the originals
- [ ] uploads/ on the Mac is unchanged
- [ ] No password in git, tickets or logs

#### Test Plan
- Mount read-only and compare the full manifest
- A wrong password is refused

---

### FEAT-024: Local Docker stack (Postgres, mock S3, app) started by /run-local
- **Type:** feature
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-13
- **Description:** One Claude command starts Postgres 16, an S3-compatible store (MinIO) and the FastAPI app, imports data on first run, waits for health and prints the URL. Ports 5434, 9000/9001 and 8080 avoid the other PartGram containers.
- **Affected:** app/recap.py, app/genmedia.py, .claude/commands/run-local.md

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** compose.yaml, Dockerfile, scripts/run-local.sh and .claude/commands/run-local.md. App runs at the same absolute path as the repo, since saved data can hold file:// URLs. Database and object data live in a Mac folder outside the repo, not in a Docker volume.
- **Dev 2 (Invariants & Edge Cases):** Generated secrets in a gitignored env file; .env never copied into the image. Recap fonts and the `say` voice are macOS-only and need Linux replacements. The Mac's Claude Code login is not available in the container (API key or setup-token).
- **QA (Testability & Acceptance):** Cold start, second start without re-import, and restart keep data. Clear message when Docker is off or a port is taken.
- **Agreed Technical Strategy:** Compose stack with health checks and an idempotent start script.

#### Acceptance Criteria
- [ ] /run-local starts all three services and prints the URL
- [ ] A second run does not import again or lose data
- [ ] Data survives `docker compose down -v`
- [ ] All ports listen on 127.0.0.1 only
- [ ] No secret in git or in the image

#### Test Plan
- `docker compose config` validates
- Cold start, restart and down/up smoke test
- Inspect the image for .env

#### Open Questions
- ❓ The first MinIO image pull produced no image and the cause was not checked: confirm a working tag or pick another S3 mock.

---

### FEAT-025: Storage layer: users and session data in Postgres, media in S3
- **Type:** feature
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-13
- **Description:** Users are read and written directly in Postgres. Sessions, runs, scores, jobs, collections, decisions, logs and report data go to Postgres; clips, frames, audio and recaps to S3, each unique file once by SHA-256. The app keeps a working folder, because ffmpeg and Whisper need files.
- **Affected:** app/auth.py, app/main.py, app/media.py, app/config.py
- **Related:** FEAT-024

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** New app/store.py: schema, content-addressed objects, restore on start, change sync with retry, flush on shutdown, SQL views for sessions, scores, jobs and decisions. Without DATABASE_URL the app behaves as today.
- **Dev 2 (Invariants & Edge Cases):** P5 baseline untouched, blank is not zero, ground-truth bytes and lock preserved. Keep raw bytes next to JSONB. Never fall back to seed users when the database fails. Unlink hard-linked frames/audio before ffmpeg overwrites them. Purging trash also removes unreferenced objects.
- **QA (Testability & Acceptance):** Offline tests stay on files and never reach a real database. Cover round-trip, delete, move to trash, database outage and crash recovery.
- **Agreed Technical Strategy:** Postgres and S3 as durable stores with a synced working folder; DB-first file access is a later step.

#### Acceptance Criteria
- [ ] User create, edit and login work from Postgres
- [ ] A changed file reaches Postgres/S3 within 10 seconds
- [ ] An emptied working folder is restored byte for byte
- [ ] A database failure never enables seed accounts
- [ ] The existing offline suite stays green

#### Test Plan
- New tests/test_store_offline.py: round-trip, dedupe, delete, outage
- Live round-trip against the Docker stack
- Full pytest suite

---

### CHORE-002: Import existing sessions and users, then verify every file
- **Type:** chore
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-13
- **Description:** Import all ~400 sessions, shared folders and the user accounts into Postgres/S3. Managing users in the database was requested by the user.
- **Affected:** uploads/ (read only), data/users.json (read only)
- **Related:** CHORE-001, FEAT-024, FEAT-025

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Run from the host: reading 167k files through a Docker mount is slow. Hash, upload unique media (about 310 MB, estimated by name and size), bulk load rows.
- **Dev 2 (Invariants & Edge Cases):** data/users.json is only read, never edited, moved or committed. Import refuses to overwrite a database that already has data.
- **QA (Testability & Acceptance):** Verification reads back from Postgres and S3 and compares with the originals, not with the import's own records.
- **Agreed Technical Strategy:** Idempotent import plus an independent verify command that exits non-zero on any mismatch.

#### Acceptance Criteria
- [ ] Every file in uploads/ is accounted for with a matching SHA-256
- [ ] User count and fields match data/users.json
- [ ] uploads/ and data/users.json are unchanged
- [ ] PAKA and one XTB session open with clip, frames and report

#### Test Plan
- Verify command on the full import
- Corrupt one test object: verify must fail
- UI/API smoke test

---

### SEC-001: Replace the hard-coded default JWT secret
- **Type:** security
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-13
- **Description:** app/auth.py falls back to a JWT secret written in the source when JWT_SECRET is not set.
- **Affected:** app/auth.py
- **Related:** FEAT-024

#### Bug Report
- **Severity:** high
- **Expected:** The token is rejected
- **Actual:** From reading the code, the token would be accepted (not executed)
- **Steps to reproduce:**
  1. Start the app without JWT_SECRET
  2. Sign an admin token with the default from app/auth.py
  3. Call an admin endpoint with it

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Root cause: hard-coded default in os.environ.get. /run-local generates a random JWT_SECRET.
- **Dev 2 (Invariants & Edge Cases):** Changing the secret signs everyone out and invalidates existing blind review links.
- **QA (Testability & Acceptance):** A token signed with the old default must get 401.
- **Agreed Technical Strategy:** Random secret from /run-local; in Docker mode the app refuses to start without one.

#### Acceptance Criteria
- [ ] The Docker stack uses a random secret
- [ ] A token signed with the public default is rejected
- [ ] Startup fails clearly when the secret is missing in Docker mode

#### Test Plan
- Regression test: token signed with the default secret is rejected

---

### CHORE-003: Cutover: password document on the Desktop, then remove uploads/ from the Mac
- **Type:** chore
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-13
- **Description:** Write one document on the user's Desktop with the generated passwords (archive, Postgres, MinIO). Only after the user confirms, remove uploads/ from the Mac; the encrypted archive and the Docker stack hold the data.
- **Affected:** uploads/
- **Related:** CHORE-001, CHORE-002

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Password document is created outside the repo with owner-only permissions (600).
- **Dev 2 (Invariants & Edge Cases):** Removal cannot be undone. Gate: backup and import verified, and the user has tested the app and opened the archive with the password.
- **QA (Testability & Acceptance):** Right before removal, verify archive and database again and check that uploads/ has not changed since the backup.
- **Agreed Technical Strategy:** Passwords first, user test, final verification, explicit confirmation, removal.

#### Acceptance Criteria
- [ ] Password document is on the Desktop, permissions 600, and its password opens the archive
- [ ] No password in git, tickets or logs
- [ ] The user explicitly confirms before uploads/ is removed
- [ ] The Docker app works after removal

#### Test Plan
- Open the archive with the documented password
- Smoke test after removal

---

### SEC-002: Deleted or demoted users keep access until their token expires
- **Type:** security
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-15
- **Description:** get_current_user_optional falls back to the claims inside the token when the user no longer exists, so a deleted account keeps working until the token expires (7 days by default). Found during sprint-13; existing behaviour, not changed there.
- **Affected:** app/auth.py

#### Bug Report
- **Severity:** high
- **Expected:** 401
- **Actual:** By code reading, the request is accepted until the token expires
- **Steps to reproduce:**
  1. Log in as a test user
  2. Delete that user as admin
  3. Call an authenticated endpoint with the old token

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Reject tokens whose user id is not in the user store.
- **Dev 2 (Invariants & Edge Cases):** Tests and demo flows may rely on tokens for unknown users; review links use their own token type.
- **QA (Testability & Acceptance):** Delete a user, reuse the token: 401.
- **Agreed Technical Strategy:** Require an existing user for every normal access token.

#### Acceptance Criteria
- [ ] A deleted user's token gets 401 at once
- [ ] Blind review links keep working

#### Test Plan
- Regression test: delete the user, then call an authenticated endpoint

---

### SEC-003: GET /api/auth/users lists every account without login
- **Type:** security
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-15
- **Description:** The route was made for the old demo role switcher, but returns auth.load_users(): id, email, name, role and brand of every real account, without a token. No password hashes. Found by QA in sprint-13; existing behaviour. Only reachable from this Mac today; must be fixed before any deployment.
- **Affected:** app/main.py
- **Related:** SEC-001, SEC-002

#### Bug Report
- **Severity:** high
- **Expected:** 401
- **Actual:** 200 with the details of every account
- **Steps to reproduce:**
  1. curl http://127.0.0.1:8080/api/auth/users without a token

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** app/main.py list_auth_users: require admin, or remove the route (app.js has no reference to it).
- **Dev 2 (Invariants & Edge Cases):** tests/test_auth_rbac_offline.py::test_auth_users_seed_list calls it without a token and must change.
- **QA (Testability & Acceptance):** No token: 401. Brand token: 403.
- **Agreed Technical Strategy:** Remove the unused route or protect it with auth.require_admin.

#### Acceptance Criteria
- [ ] No account data is returned without an admin login

#### Test Plan
- Regression test for no token and brand token

---

### PERF-001: Slow runs list and evaluations: session.json re-read ~41,000 times, results not persisted
- **Type:** perf
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** Unassigned
- **Description:** GET /api/admin/evaluations takes about 17 s on the first call after a start (405 sessions) and 1.9 s when cached in memory. GET /api/collections/{cid}/evaluation takes 2.2-3.8 s on every call for 100 runs.
- **Affected:** app/config.py, app/jobs.py, app/collection.py, app/store.py

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** config._session_value parses session.json on every call; per-session results live only in process memory. Cache the parsed file by stat signature and persist the per-session results.
- **Dev 2 (Invariants & Edge Cases):** Numbers must stay identical. The cache key must change with every input: scores, features, CSVs, ground truth, reviews, decisions, prompt library, session.json and the code itself.
- **QA (Testability & Acceptance):** Compare old and new output for every session and collection; change each input and check that the result refreshes.
- **Agreed Technical Strategy:** 1) memoise session.json by stat signature; 2) persist evaluation results and reuse them in both pages.

#### Acceptance Criteria
- [ ] Output identical to the old code for all sessions and collections
- [ ] Evaluations load in about 2 s after a restart when nothing changed
- [ ] A changed input is never served from the cache

#### Test Plan
- Offline tests for invalidation per input
- Before/after comparison on the real data (read only)

---

### FEAT-026: Bento redesign of the review card, Evaluation results, collection Dashboard and Recap
- **Type:** feature
- **Priority:** P2
- **Status:** `completed`
- **Sprint:** sprint-14
- **Description:** Improve the web app's design with a bento layout where the user decides at a glance; dense data stays in tables. Keeps PartGram mint-and-ink tokens, vanilla JS/CSS, no CDN and no new dependency. Signature: on the review card the verdict tile leads and the 9:16 clip stands beside it as the tall tile. User decisions (2026-12-16): the card vs text timing study is finished, so the review card is redesigned; text on mint buttons becomes dark ink.
- **Affected:** app/static/style.css, app/static/app.js, app/static/index.html, app/static/blind_review.html, app/evaluate.py (timing split only)
- **Related:** FEAT-022

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** 12-column .bento grid with .tile added to the existing .panel and size classes; container queries on the content area (12 columns above 900 px, 6 at 600-900, 1 below). Review card (renderCard, card mode only): verdict + score + range 8 columns, clip 4 x 2 rows, reasons 8, engagement 6, content features 6, keyframes 12, transcript 12. Results (renderResults): recall, false SCALE and AI-vs-human time tiles first, then tables; export, thresholds and answer keys last. Dashboard: one tile per prompt, runs table full width. Recap: video 4, facts + narration 8. Not bento: Sessions, activity, forms, users/trash/stopped tables, prompts; they only inherit the shared tokens and accessibility fixes. Do not touch .rep-* (FEAT-022). main must not be the grid (updateJobBanner prepends to it); keep ids and data attributes used by app.js; one video per card; sticky decision bar outside the grid.
- **Dev 2 (Invariants & Edge Cases):** Hard constraints: null shows 'not available', never 0 or an empty bar; banners (rule guard, injection) full width before the verdict; final and model verdict as today; text mode unchanged; blind and tester views never reuse renderCard nor show AI-shaped placeholders; forbidden tiles are absent from the DOM; esc() on all user/model text; polling patches by id and does not add re-renders; ground-truth lock texts and confirmation kept. Contrast today: white on #2ECC8F 2.07, hover 2.54, blind SCALE/DEFER 3.30/2.15, muted/tester/admin chips 3.86/3.90/4.12; ink on mint is 8.24.
- **QA (Testability & Acceptance):** UI tests are string checks plus Node evaluation of app.js slices, no browser. New tests/test_bento_ui.py; update the app.js?v=43 and style.css?v=27 assertions. Visual matrix on a throwaway copy of the app (own port, seed users, synthetic data, no keys): four screens plus blind review x 360/768/1440 x populated, empty, nulls, long Spanish text, override/injection.
- **Agreed Technical Strategy:** Verdict tile first and clip to its right, so DOM order, reading order and Tab order match without CSS order tricks; on a phone the verdict precedes the clip. Phases, each shippable: 1) shared grid, ink-on-mint and accessibility fixes; 2) Evaluation results; 3) collection Dashboard and Recap; 4) review card; 5) blind review page: contrast, keyboard and phone layout only. Before phase 4, export the current timing results and report timings from before and after the release separately.

#### Acceptance Criteria
- [ ] At 1440 px the review card shows verdict, score, range and the clip without scrolling; rule-guard and injection banners come before the verdict
- [ ] Only the review card, Evaluation results, collection Dashboard and Recap use bento; forms and dense tables keep their layout
- [ ] At 360, 768 and 1440 px no page scrolls sideways; wide tables scroll inside their tile
- [ ] Missing values show 'not available', never 0, an empty tile or an empty bar; a real 0 shows 0
- [ ] Blind review and tester screens show no AI verdict, score, prompt, model or AI notes, not even as empty tiles
- [ ] Admin, brand and tester see the same controls and tabs as before
- [ ] DOM, visual and Tab order match (no CSS order or dense packing); focus is visible; the blind review list works by keyboard; reduced motion is respected
- [ ] Text contrast is at least 4.5:1 and interface parts 3:1, with ink text on mint buttons; verdicts are never shown by colour alone
- [ ] Scoring and API calls are unchanged; decision timings from before and after the new card are never pooled

#### Test Plan
- tests/test_bento_ui.py: renderCard for scored, unscored, nulls, real zero, no clip, override, injection and text mode
- Evaluation, Dashboard and Recap with null payloads; role matrix; planted AI values never rendered on the blind page
- CSS checks: breakpoints, no order/dense, token contrast computed from style.css; endpoint list in app.js unchanged
- Timing split before/after the release date covered by an offline evaluation test
- Update version assertions in test_sessions_ui.py and test_resume_ui.py; full suite and codemap --check
- Browser screenshots before/after on a throwaway copy, never the live stack or real accounts

---

### SEC-004: Blind review cards send AI notes to the reviewer's browser
- **Type:** security
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-14
- **Description:** Both blind review routes (the public link and the logged-in tester card) return AI-made content. Verdict, score and features are removed, but AI frame notes, AI-read on-screen text, injection flags and the name of the provider that scored the video stay in the JSON. _strip_ai does not list these keys, so applying it to the public route is not enough. The pages do not show them; developer tools do. This can bias a blind review. Confirmed by reading the code, not by a live request.
- **Affected:** app/pipeline.py, app/main.py, app/static/blind_review.html
- **Related:** FEAT-003

#### Bug Report
- **Severity:** medium
- **Expected:** No AI-made content in the response
- **Actual:** Frame notes and flags made by the AI are present
- **Steps to reproduce:**
  1. Create a blind review link for a scored session
  2. Open it and inspect the card response in developer tools

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Build the blind card from an allow-list of factual fields in pipeline.blind_card, used by both routes, instead of removing known AI fields one by one.
- **Dev 2 (Invariants & Edge Cases):** Keep media URLs and factual metrics; check that _AI_KEYS covers frame notes and injection flags. Also escape quotes in the esc() of blind_review.html and drop the raw video_id from onclick.
- **QA (Testability & Acceptance):** Plant AI values in every stage and assert none appear in the link's JSON.
- **Agreed Technical Strategy:** One allow-listed blind card for link reviewers and testers: caption, brand, creator, clip, captions, transcript, frame images with times, factual metrics and the factual text summary. One shared regression test.

#### Acceptance Criteria
- [ ] Neither blind route returns any AI-made field (notes, on-screen text, flags, provider, prompt, score, verdict, features)
- [ ] Both blind pages still show clip, frames, metrics and caption

#### Test Plan
- Regression test with planted AI values at every stage, run against both blind routes

---

### SEC-005: Admin routes work without a login
- **Type:** security
- **Priority:** P1
- **Status:** `completed`
- **Sprint:** sprint-15
- **Description:** NO_TESTER only refuses a logged-in tester; a request with no login passes. 34 routes depend on an optional login only, among them the review card, decisions, export, ground truth, dataset upload and reset, processing and session edits. A blind reviewer can read the AI verdict of the open session this way, and anyone who can reach the server can change its data. Found in TASK-14-01; GET /api/videos and /api/decisions confirmed 200 without login on the local stack, the rest listed from the route dependencies. The Docker stack listens on 127.0.0.1 only, which limits it to this computer.
- **Affected:** app/main.py, app/auth.py, app/static/app.js
- **Related:** SEC-002, SEC-003, SEC-004

#### Bug Report
- **Severity:** high
- **Expected:** 401 without a login
- **Actual:** 200
- **Steps to reproduce:**
  1. Open a session as admin
  2. Request /api/videos without an Authorization header

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Replace _deny_tester with a dependency that requires a login and refuses testers; keep the blind link, login, health and static routes public.
- **Dev 2 (Invariants & Edge Cases):** <img> and <video> cannot send the Authorization header: clips, captions, keyframes and recap media need another way (cookie or short-lived signed URL). Check brand ownership on the open session and the import/collection scripts that call the API.
- **QA (Testability & Acceptance):** One test walks every route: anything outside a short public list must answer 401 without a login.
- **Agreed Technical Strategy:** Login required by default, with an explicit public list checked by a test. Do it together with SEC-002 and SEC-003 before the app is reachable from other computers.

#### Acceptance Criteria
- [ ] Every route outside the public list answers 401 without a login
- [ ] Testers still get 403 on admin routes and can do their blind review
- [ ] Clips, keyframes and recap videos still play for logged-in users

#### Test Plan
- Route walk against an explicit public list
- Admin, brand, tester and blind link flows

---

### BUG-006: Encrypted backup built on the exFAT drive turned into zeros after a remount
- **Type:** bug
- **Priority:** P0
- **Status:** `completed`
- **Sprint:** sprint-15
- **Description:** The archive of CHORE-001 passed its check on 2026-12-16 and was unreadable on 2026-12-17: 2,320 of its 2,425 MB were zeros. The image was built in place on the exFAT drive and checked without a remount, so the check read it from memory. Found by the final verification before removing uploads/ (TASK-13-10); nothing had been deleted.
- **Affected:** scripts/backup_uploads.py
- **Related:** CHORE-001, CHORE-003

#### Bug Report
- **Severity:** critical
- **Expected:** The image opens and every file matches
- **Actual:** hdiutil: no mountable file systems; the file starts with zeros
- **Steps to reproduce:**
  1. Build an encrypted disk image in place on the exFAT drive and verify it
  2. Unmount and mount the drive
  3. Attach the image

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** N/A
- **Dev 2 (Invariants & Edge Cases):** N/A
- **QA (Testability & Acceptance):** N/A
- **Agreed Technical Strategy:** Build the image on the Mac, copy it to the drive front to back, remount the drive, compare the hash, then check every file in the image.

#### Acceptance Criteria
- [ ] The drive is remounted before the check
- [ ] The image on the drive equals the one that was built
- [ ] All files match and the originals did not change

#### Test Plan
- Trial on a small exFAT image
- Full backup with --verify

---

### FEAT-027: Admin form to enter a new prompt on the Prompts page
- **Type:** feature
- **Priority:** P2
- **Status:** `ready_for_sprint`
- **Sprint:** Unassigned
- **Description:** The Prompts page (#/prompts, e.g. http://localhost:8080/#/prompts) has no direct way to enter a new prompt. The only path is the small 'New version from this' button in a table row, which opens an editor below the table pre-filled with that parent's text. Add an admin-only 'New prompt' button at the top of the page that opens a form: start from (P6 or any saved version; default the production prompt), note, prompt text (typed, pasted or loaded from a .txt/.md file), live checks, and Save. Saving creates the next immutable P6.x version; it never scores, adopts or sets production.
- **Affected:** app/static/app.js, app/static/style.css, app/static/index.html, tests/test_prompt_versions.py
- **Related:** FEAT-004

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** Frontend change in app/static/app.js (renderPromptLibrary, promptAction, state.pvEdit) plus style.css. Reuse the existing editor and POST /api/prompts {parent, text, note}; pv.create already validates, hashes, allocates the id and refuses duplicates. The form adds a parent select (P5 left out), a 'start empty' choice, a file picker read in the browser, and a character counter. Keep the row button: it opens the same form with the parent chosen.
- **Dev 2 (Invariants & Edge Cases):** P5 stays fixed and cannot be a parent. Versions stay immutable and ids are never reused. The server remains the authority: client checks only mirror pv.validate ({video_summary} exactly once, other braces doubled, 100,000 characters). A parent is still required because lineage and diff use it, also when the text is written from scratch. Every prompt route is already require_admin; brand and tester must not see the form. No model call, so saving costs nothing. Escape all text with esc(). Switching parent must not silently discard typed text.
- **QA (Testability & Acceptance):** Offline tests for the form markup and the POST body, refusals shown next to the field with the text kept, and 403 for brand and tester. Browser check at 360, 768 and 1440 px and by keyboard only.
- **Agreed Technical Strategy:** One shared form component for 'New prompt' and 'New version from this', backed by the existing POST /api/prompts. No new endpoint and no change to the library format.

#### Acceptance Criteria
- [ ] An admin sees a 'New prompt' button at the top of #/prompts that opens the form and moves focus to it
- [ ] The form has parent (no P5), note and text fields, and can load the text from a local .txt or .md file
- [ ] Saving creates the next P6.x version, shows its id and lists it in the table without a page reload
- [ ] A missing or repeated {video_summary}, a single literal brace, an empty text, over 100,000 characters or a duplicate is refused with a clear message, and the typed text is kept
- [ ] Changing the parent or cancelling asks first when typed text would be lost
- [ ] Saving makes no model call, starts no run, and does not change the production or any session's active prompt
- [ ] Brand and tester users cannot open the form and get 403 from POST /api/prompts
- [ ] The form works by keyboard and does not scroll sideways at 360 px

#### Test Plan
- Node test of the rendered form: admin only, parent list without P5, POST body, error keeps the text
- API tests: 201 with the next id, 400 for each validation rule, 403 for brand and tester, production and active prompt unchanged
- Browser check on a throwaway server with a throwaway library, never the real one

---

### FEAT-028: Sessions screen, menu and sign-in in the new design
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** Unassigned
- **Description:** Bento Sessions screen built from the approved mockup: last session with one 9:16 cell per Reel coloured by verdict, start / repeat a campaign, job progress, to-do list, parent sessions with runs on demand, session cards with their next step, search and owner filter. Admin pages move under an Admin menu, the reviewer name and card/text switch show only while reviewing, sign-in is a full page, and the app ships its own font.

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** N/A
- **Dev 2 (Invariants & Edge Cases):** N/A
- **QA (Testability & Acceptance):** N/A
- **Agreed Technical Strategy:** GET /api/sessions/verdicts (read only, testers refused, brands get their own, runs of a collection left out) feeds tiles drawn in app.js; every existing session action stays under Details and actions.

#### Acceptance Criteria
- [ ] Verdicts equal each session's own video list
- [ ] Testers never receive verdicts; a brand only its own sessions
- [ ] Every earlier session and collection action is reachable
- [ ] No sideways scroll at 1440, 900 and 390 px

#### Test Plan
- tests/test_sessions_home_offline.py plus a headless browser pass on made-up data

---

### FEAT-029: Dataset, Prompts, Reports, Users, Trash and Stopped runs in the tile layout
- **Type:** feature
- **Priority:** Unset
- **Status:** `completed`
- **Sprint:** Unassigned
- **Description:** The six pages that kept their old layout after FEAT-028 now open with a large tile, show items as cards and keep every action.
- **Related:** FEAT-028

#### Deliberation Summary
- **Dev 1 (Architecture & Strategy):** N/A
- **Dev 2 (Invariants & Edge Cases):** N/A
- **QA (Testability & Acceptance):** N/A
- **Agreed Technical Strategy:** Shared opening tile (.pg) and item card (.item) on the existing grid; same ids, data attributes and routes; no backend change. The home page's 600-1080px grid rule is scoped to the home page.

#### Acceptance Criteria
- [ ] Every control of the six pages is still there and works
- [ ] No sideways page scroll at 1440, 900 and 390 px
- [ ] Panels opened from a card appear above the cards, on screen
- [ ] Missing values stay not available, never 0

#### Test Plan
- tests/test_pages_bento_offline.py and the UI suite
- Headless Chrome on a throwaway server with made-up data

---
