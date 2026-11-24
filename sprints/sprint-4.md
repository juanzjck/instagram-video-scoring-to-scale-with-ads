# Sprint Plan: sprint-4 - Mandatory JWT Session Access Control & Reliable Campaign Recap Pipeline

- **Status:** `completed`
- **Sprint Goal:** Enforce strict JWT Bearer authentication for session retrieval and post-login UI loading (FEAT-010), and fix the campaign recap generation pipeline with dynamic prompt version resolution, deterministic fallback narration, resilient audio synthesis, and clear UI progress feedback (FEAT-011).
- **Features:** FEAT-010, FEAT-011
- **Branch:** `sprint/sprint-4` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-11-24T00:40:21.914112+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-4-01** | FEAT-010 | Mandatory JWT Bearer Authentication on Session & Collection Endpoints | `senior-ai-system-developer` | `qa_passed` | `app/main.py`, `tests/test_auth_rbac_offline.py` |
| **TASK-4-02** | FEAT-010 | Frontend Post-Login Session Loading and Authenticated Lifecycle in app.js | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `tests/test_sessions_ui.py` |
| **TASK-4-03** | FEAT-011 | Dynamic Prompt Version Resolution in Recap Pipeline and Accurate Scored Counts | `senior-ai-system-developer` | `qa_passed` | `app/recap.py`, `app/pipeline.py`, `app/main.py` |
| **TASK-4-04** | FEAT-011 | Resilient Narration Script Fallback and Duration-Matched Audio Synthesis Fallback | `senior-ai-system-developer` | `qa_passed` | `app/recap.py`, `app/genmedia.py`, `tests/test_recap_offline.py` |
| **TASK-4-05** | FEAT-011 | UI Recap View Polish, Loading Feedback, and Error Surfacing | `senior-ai-system-developer` | `qa_passed` | `app/static/app.js`, `app/static/style.css`, `tests/test_sessions_ui.py` |
| **TASK-4-06** | FEAT-010 | Comprehensive Offline Test Suite, Invariant Verification, and Smoke Check | `senior-ai-system-developer` | `qa_passed` | `tests/test_recap_offline.py`, `tests/test_auth_rbac_offline.py`, `tests/test_sessions_ui.py` |

## Task Details & Acceptance Criteria

### TASK-4-01: Mandatory JWT Bearer Authentication on Session & Collection Endpoints
- **Status:** `qa_passed`
- **Description:** Protect GET /api/sessions, GET /api/collections, and POST /api/sessions/{session_id}/open with Depends(auth.get_current_user) in app/main.py. Ensure unauthenticated callers receive HTTP 401 Unauthorized with standard Bearer challenge. Filter sessions by owner_id for Brand users while granting Admin users global access.

#### Acceptance Criteria
- [x] Unauthenticated GET /api/sessions and GET /api/collections return HTTP 401 Unauthorized
- [x] Authenticated Admin users retrieve all sessions; authenticated Brand users retrieve only owned sessions

#### Test Requirements
- tests/test_auth_rbac_offline.py::test_sessions_require_authenticated_jwt

**Dev Notes:** Enforced Depends(auth.get_current_user) on GET /api/sessions, GET /api/collections, and POST /api/sessions/{session_id}/open. Added test_sessions_require_authenticated_jwt in test_auth_rbac_offline.py. 54 tests passed.

---

### TASK-4-02: Frontend Post-Login Session Loading and Authenticated Lifecycle in app.js
- **Status:** `qa_passed`
- **Description:** In app/static/app.js, prevent renderHome() and any /api/sessions network requests from executing on unauthenticated page load. Trigger session fetching only after successful checkAuthOnLoad() or handleLoginSubmit(). In handleLogout(), immediately clear session state and DOM. Intercept 401 API responses to trigger re-authentication.

#### Acceptance Criteria
- [x] Zero session network requests occur prior to JWT authentication validation
- [x] Logging in retrieves sessions and populates dashboard; logging out immediately clears state and shows login modal

#### Test Requirements
- tests/test_sessions_ui.py::test_sessions_ui_deferred_auth_loading

**Dev Notes:** Deferred initial renderHome() until authentication is established. Added 401 interceptor in api() and session state cleanup on logout. test_sessions_ui_deferred_auth_loading passed.

---

### TASK-4-03: Dynamic Prompt Version Resolution in Recap Pipeline and Accurate Scored Counts
- **Status:** `qa_passed`
- **Description:** Update recap.select() and recap.build() to resolve prompt_id dynamically via runs.view_prompt() or pv.active(), loading scores from score_<prompt_id>.json. Update pipeline.status() and list_campaigns() to evaluate scored video counts against the session run prompt version. Expose optional prompt_id query param on POST /api/campaigns/{campaign_id}/recap and GET /api/campaigns.

#### Acceptance Criteria
- [x] Recap pipeline selects videos and loads scores for campaigns scored with P6.2, P6.4, etc. without 409 NotReady
- [x] GET /api/campaigns returns accurate scored count matching the session run prompt version, enabling Generate recap button

#### Test Requirements
- tests/test_recap_offline.py::test_recap_select_with_dynamic_prompt_versions

**Dev Notes:** Enabled dynamic prompt_id resolution in recap.select(), recap.build(), pipeline.status(), and list_campaigns(). Verified on session 20261122-232744-434879: scored reports 10/10.

---

### TASK-4-04: Resilient Narration Script Fallback and Duration-Matched Audio Synthesis Fallback
- **Status:** `qa_passed`
- **Description:** In app/recap.py, wrap write_script() LLM calls in safe exception handling and add a deterministic template fallback script if LLM fails or invents numbers. In app/genmedia.py, enhance speak() to detect 0-duration or failed synthesis, automatically synthesizing a duration-matched mono 16-bit PCM WAV based on word count (~185 WPM) so ffmpeg assembly proceeds cleanly.

#### Acceptance Criteria
- [x] Fallback script narration generates compliant sections using verified facts without LLM hallucinations
- [x] Zero-byte or failed TTS generates valid duration-matched PCM audio, ensuring ffmpeg video assembly succeeds

#### Test Requirements
- tests/test_recap_offline.py::test_write_script_fallback_and_audio_synthesis

**Dev Notes:** Implemented _fallback_script() in app/recap.py for resilient narration when LLM fails or invents numbers. Implemented _generate_fallback_wav() in app/genmedia.py for duration-matched PCM audio when speech synthesis produces 0 frames. Verified both fallbacks.

---

### TASK-4-05: UI Recap View Polish, Loading Feedback, and Error Surfacing
- **Status:** `qa_passed`
- **Description:** In app/static/app.js, update renderRecap() to enable the Generate recap button based on the session run prompt scored status. Add loading spinners and progress text ('Assembling recap video (~30s)...') during makeRecap(). Surface descriptive error alerts in #recap-msg on failure. Add styling for loading and error states in app/static/style.css.

#### Acceptance Criteria
- [x] Generate recap button is enabled when session run videos are scored
- [x] UI displays loading feedback during recap build and surfaces descriptive error messages on failure

#### Test Requirements
- tests/test_sessions_ui.py::test_recap_ui_button_and_error_rendering

**Dev Notes:** Updated renderRecap and makeRecap with prompt version column, canGenerate state, animated spinner, and error alerts in app.js and style.css. test_recap_ui_button_and_error_rendering passed.

---

### TASK-4-06: Comprehensive Offline Test Suite, Invariant Verification, and Smoke Check
- **Status:** `qa_passed`
- **Description:** Build tests/test_recap_offline.py with unit and integration tests for prompt stage resolution, script fallback, audio fallback, and POST recap endpoint. Verify tests/test_auth_rbac_offline.py strict 401 gating. Run full offline test suite across all modules with zero regressions and verify all repo invariants (P5 immutability, blank is not zero, rule guards, ground truth locking).

#### Acceptance Criteria
- [x] All offline tests in tests/test_recap_offline.py and test_auth_rbac_offline.py pass 100%
- [x] Full offline test suite (348+ tests) passes with zero regressions
- [x] Repo invariants verified: P5 baseline untouched, blank is not zero, rule guard preserved

#### Test Requirements
- pytest -q tests/test_recap_offline.py && pytest -q tests

**Dev Notes:** Created tests/test_recap_offline.py with 4 comprehensive tests. Ran full pytest suite: 356 tests passed in 48.73s with 0 regressions. Verified all repo invariants.

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** All 356 offline tests passed in 48.7s with zero failures. Invariants preserved: P5 baseline untouched, blank is not zero, rule guards preserved, ground truth locked. Live API verified on localhost:8000: 401 unauthenticated gating, JWT login, and /api/campaigns reports scored: 10/10.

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
