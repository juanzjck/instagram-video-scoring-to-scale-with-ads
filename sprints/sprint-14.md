# Sprint Plan: sprint-14 - Blind review fix and bento redesign

- **Status:** `has_bugs`
- **Sprint Goal:** Stop AI content reaching blind reviewers, then give the review card, Evaluation results, collection Dashboard and Recap a readable bento layout without changing scoring.
- **Features:** SEC-004, FEAT-026
- **Branch:** `sprint/sprint-14` (branched from `develop`, merges to `develop` only; never merge to `main`/`master`)
- **Last Updated:** 2026-12-17T08:13:57.943866+00:00

## Tasks Breakdown

| Task ID | Feature | Title | Assigned Role | Status | Files |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TASK-14-01** | SEC-004 | Blind card returns only factual fields | `senior-ai-system-developer` | `failed` | `app/pipeline.py`, `app/main.py`, `app/static/blind_review.html`, `tests/test_blind_review_offline.py`, `tests/test_tester_assignment_offline.py` |
| **TASK-14-02** | FEAT-026 | Shared bento grid, ink-on-mint and accessibility base | `senior-ai-system-developer` | `failed` | `app/static/style.css`, `app/static/app.js`, `app/static/index.html`, `tests/test_bento_ui.py`, `tests/test_sessions_ui.py`, `tests/test_resume_ui.py` |
| **TASK-14-03** | FEAT-026 | Evaluation results: top tiles | `senior-ai-system-developer` | `failed` | `app/static/style.css`, `app/static/app.js`, `app/static/index.html`, `tests/test_bento_ui.py` |
| **TASK-14-04** | FEAT-026 | Collection Dashboard and Recap tiles | `senior-ai-system-developer` | `failed` | `app/static/style.css`, `app/static/app.js`, `app/static/index.html`, `tests/test_bento_ui.py` |
| **TASK-14-05** | FEAT-026 | Keep card timings from before and after the redesign apart | `senior-ai-system-developer` | `failed` | `app/evaluate.py`, `app/config.py`, `app/static/app.js`, `tests/test_bento_ui.py` |
| **TASK-14-06** | FEAT-026 | Review card bento | `senior-ai-system-developer` | `failed` | `app/static/style.css`, `app/static/app.js`, `app/static/index.html`, `tests/test_bento_ui.py` |
| **TASK-14-07** | FEAT-026 | Blind review page: contrast, keyboard and phone layout | `senior-ai-system-developer` | `failed` | `app/static/blind_review.html`, `tests/test_bento_ui.py` |
| **TASK-14-08** | FEAT-026 | Full check in a real browser | `senior-ai-system-developer` | `qa_passed` | `tests/test_bento_ui.py`, `documentation/CODEBASE_MAP.md` |

## Task Details & Acceptance Criteria

### TASK-14-01: Blind card returns only factual fields
- **Status:** `failed`
- **Description:** Allow-list in pipeline.blind_card, used by the public link and the tester route. In blind_review.html escape quotes in esc() and replace the inline onclick that holds a raw video_id with a data attribute.

#### Acceptance Criteria
- [ ] Planted AI values never appear in either blind response
- [ ] Clip, captions, frames, metrics, caption and text summary still work on both pages
- [ ] Admin and brand review card is unchanged

#### Test Requirements
- Planted-value test on both routes
- A video id or caption with quotes cannot break out of an attribute

---

### TASK-14-02: Shared bento grid, ink-on-mint and accessibility base
- **Status:** `failed`
- **Description:** 12-column .bento with .tile and size classes, container breakpoints at 900 and 600 px, ink text on mint buttons, darker muted/tester/admin chips, global visible focus, reduced motion and [hidden] rule. Add .bento beside .top/.grid2; leave .rep-* alone. Bump the static versions and their six test assertions.

#### Acceptance Criteria
- [ ] Text contrast at least 4.5:1 and focus ring 3:1, computed from the CSS tokens
- [ ] No CSS order or dense packing
- [ ] Testers do not see the Card/Text switch
- [ ] No screen changes structure yet

#### Test Requirements
- Contrast and breakpoint checks on style.css
- Version assertions updated

---

### TASK-14-03: Evaluation results: top tiles
- **Status:** `failed`
- **Description:** renderResults opens with recall, false SCALE and AI vs human time tiles, then the tables; export, thresholds and answer keys move last.

#### Acceptance Criteria
- [ ] Missing values show 'not available' with no empty bar; a real 0 shows 0
- [ ] No accuracy number before the ground truth is locked; lock texts and confirmation unchanged
- [ ] Wide tables scroll inside their tile

#### Test Requirements
- renderResults with null, zero, locked and unlocked payloads

---

### TASK-14-04: Collection Dashboard and Recap tiles
- **Status:** `failed`
- **Description:** One tile per prompt inside #coll-dashboard with the runs table full width; recap video beside its facts and narration. #br-panel stays outside the refreshed area.

#### Acceptance Criteria
- [ ] Dashboard works with 0, 1 and 100 runs, partial and running
- [ ] A refresh does not move focus or reset the bulk panel
- [ ] Recap with no video shows a clear message

#### Test Requirements
- Dashboard and recap with empty, partial and full payloads

---

### TASK-14-05: Keep card timings from before and after the redesign apart
- **Status:** `failed`
- **Description:** First save the current timing results to a local file outside git, because it can hold reviewer names. Then split reviewer_timing by decision timestamp at the new card's release time and label both groups in Evaluation results. No change to saved decisions.

#### Acceptance Criteria
- [ ] Old and new card timings are never averaged together
- [ ] Existing decisions are not rewritten
- [ ] A decision without a timestamp counts as before the release
- [ ] Accuracy and all other evaluation numbers are identical to before

#### Test Requirements
- Split test around the release time, including missing timestamps

---

### TASK-14-06: Review card bento
- **Status:** `failed`
- **Description:** Card mode only: banners, then verdict + score + range, tall clip to its right, then reasons, engagement, content features, keyframes, transcript. Text mode and the sticky decision bar stay as they are. A finished background job must not reload a card in use.

#### Acceptance Criteria
- [ ] At 1440 px verdict, score, range and clip are visible without scrolling
- [ ] Guard banners come before the verdict and are never collapsed
- [ ] On a phone the verdict comes before the clip; DOM, visual and Tab order match
- [ ] Background job completion keeps playback, override note and timer
- [ ] Old .top and .grid2 rules removed

#### Test Requirements
- renderCard scored, unscored, nulls, zero, no clip, override, injection, text mode
- Job-completion test for a card in use

---

### TASK-14-07: Blind review page: contrast, keyboard and phone layout
- **Status:** `failed`
- **Description:** Readable Scale/Defer buttons, queue items as buttons, one-column layout at 360 px, versioned stylesheet. No new content.

#### Acceptance Criteria
- [ ] Queue and decisions work by keyboard
- [ ] No sideways scrolling at 360 px
- [ ] No AI-shaped field or placeholder

#### Test Requirements
- Markup, contrast and planted-value checks

---

### TASK-14-08: Full check in a real browser
- **Status:** `qa_passed`
- **Description:** Throwaway copy of the app on its own port with seed users, synthetic data and no keys. Four screens plus blind review at 360, 768 and 1440 px: populated, empty, missing values, long Spanish text, override, injection, each role. Fix what it finds, then full suite and codemap.

#### Acceptance Criteria
- [x] No page scrolls sideways at any width
- [x] Before and after screenshots for the user
- [x] Live stack, real accounts and data/users.json untouched
- [x] P5, flatten, scoring and API calls unchanged

#### Test Requirements
- Full offline suite
- codemap.py --check

---

## QA Verification Report

- **Verdict:** `PASS`
- **Pytest Summary:** 741 passed, 3 skipped, 3 xfailed; QA findings fixed and re-checked in Chrome at 360/768/1440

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
- **Endpoint Checked:** `http://localhost:8000/docs`
- **Deployment Status:** `healthy`
