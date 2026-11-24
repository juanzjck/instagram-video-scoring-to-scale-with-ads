# PartGram Product Backlog

*Last updated: 2026-11-24T00:20:15.427872+00:00*

## Summary

| ID | Title | Status | Sprint | Criteria |
| :--- | :--- | :--- | :--- | :--- |
| **FEAT-001** | Role-Based Access Control: Brand vs Admin User Roles | `completed` | sprint-1 | 7 criteria |
| **FEAT-002** | Admin Session Execution Parity & Superuser Lifecycle Management | `completed` | sprint-2 | 8 criteria |
| **FEAT-003** | Blind Manual Review Shareable Links for Testers | `completed` | sprint-2 | 8 criteria |
| **FEAT-004** | Admin-Mandated Production Pipeline Prompt Configuration | `completed` | sprint-2 | 8 criteria |
| **FEAT-005** | Normal User Dataset Upload & Admin-Prompt Pipeline Execution | `completed` | sprint-2 | 9 criteria |
| **FEAT-006** | Brand Minimalist Execution UI & Admin-Controlled Model Infrastructure | `ready_for_sprint` | - | 7 criteria |
| **FEAT-007** | CLI Evaluation Report Command with Tabular Run Performance Metrics | `completed` | - | 6 criteria |
| **FEAT-008** | Interactive Username & Password Authentication Gateway and Session Logout | `completed` | sprint-3 | 7 criteria |
| **FEAT-009** | Admin User Management and Role Assignment | `completed` | sprint-3 | 8 criteria |
| **FEAT-010** | Mandatory JWT Authentication for Session Retrieval and Post-Login UI Loading | `in_sprint` | sprint-4 | 6 criteria |
| **FEAT-011** | Campaign Recap Generation Reliability, Prompt Version Resolution, and Resilient Media Assembly | `in_sprint` | sprint-4 | 5 criteria |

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
- **Status:** `ready_for_sprint`
- **Sprint:** Unassigned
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
- **Status:** `in_sprint`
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
- **Status:** `in_sprint`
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
