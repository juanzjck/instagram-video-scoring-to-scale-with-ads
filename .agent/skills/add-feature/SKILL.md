---
name: add-feature
description: Add a new feature to the PartGram backlog by coordinating a deliberation between two Senior AI System Developers and one QA Engineer to verify specifications, assess completeness of information, agree on implementation strategy, and record the refined feature.
---

# Add Feature to Backlog (Multi-Agent Deliberation)

Use this skill when the user wants to propose or add a new feature, capability, or architectural enhancement to PartGram.

## Multi-Agent Deliberation Protocol

When this skill is triggered with a feature request:

```
User Prompt: /add-feature <feature description or specification>
```

You must orchestrate a collaborative deliberation involving three distinct agent perspectives:
1. **Senior AI System Developer 1 (Architecture & Pipeline Lead):** Focuses on system architecture, FastAPI endpoints, pipeline stages, state management in `uploads/`, caching in `runs/<video_id>/`, and integration with `app/llm.py`.
2. **Senior AI System Developer 2 (Invariants, Guardrails & LLM Lead):** Focuses on repo invariants (P5 baseline immutability, blank-is-not-zero, post-model rule guards, injection defense in `guard.py`, locked ground truth), multi-provider abstractions, edge cases, and failure modes.
3. **QA Engineer (Quality & Testability Lead):** Focuses on testability, acceptance criteria, required offline pytest coverage (`tests/`), fake provider fixtures, regression risks, and curl API verification.

---

### Step 1: Initial Multi-Perspective Analysis

Analyze the proposed feature from each role:

- **Senior AI Dev 1 Analysis:**
  - What core components need to change or be created?
  - How does this integrate with the existing pipeline stages?
  - What is the recommended architectural strategy?

- **Senior AI Dev 2 Analysis:**
  - What repo invariants are touched, and how do we ensure none are violated?
  - Are there edge cases, provider divergence risks, or injection vulnerabilities?
  - Is there a simpler, lower-risk alternative strategy?

- **QA Engineer Analysis:**
  - Is the specification complete and unambiguous? What is missing?
  - What are the concrete, testable Acceptance Criteria?
  - What offline tests and fakes are required?

---

### Step 2: Agent Deliberation & Information Completeness Check

The three roles deliberate:
1. Compare Dev 1's architecture strategy with Dev 2's invariant/risk analysis.
2. Address QA's questions regarding testability and ambiguities.
3. **Information Completeness Gate:**
   - **Check:** *Do we have all required information to implement this feature without speculation?*
   - **If NO (Ambiguities / Missing Requirements):**
     Formulate the specific questions with recommended choices and present them to the user (via `ask_question` or direct prompt). Record the feature with status `needs_clarification`.
   - **If YES (Complete & Agreed):**
     Consolidate into an agreed technical blueprint with status `ready_for_sprint`.

---

### Step 3: Record Feature into Backlog

Use `scripts/backlog.py` to persist the refined feature into `backlog/backlog.json` and generate `backlog/BACKLOG.md`:

```bash
.venv/bin/python scripts/backlog.py add \
  --title "<Concise Feature Title>" \
  --desc "<Detailed Feature Description>" \
  --dev1 "<Dev 1 Architecture & Pipeline Perspective>" \
  --dev2 "<Dev 2 Invariants & Guardrails Perspective>" \
  --qa "<QA Testability & Acceptance Perspective>" \
  --strategy "<Agreed Technical Implementation Strategy>" \
  --criteria "<Acceptance Criterion 1>" \
  --criteria "<Acceptance Criterion 2>" \
  --test-plan "<Test Plan Item 1>" \
  --status "ready_for_sprint"
```

If open questions remain, pass `--question "<Open Question>"` and set `--status "needs_clarification"`.

---

### Step 4: Summary Report to User

Present a clear Markdown summary to the user:
- **Feature ID & Title** (e.g., `FEAT-001: Multi-Model Vision Support`)
- **Status:** `ready_for_sprint` (or `needs_clarification`)
- **Deliberation Summary:**
  - Senior Dev 1 viewpoint & architectural approach
  - Senior Dev 2 viewpoint & invariant safeguards
  - QA viewpoint & quality gates
  - Agreed technical strategy
- **Acceptance Criteria & Test Plan**
- **Next Action:** Recommend `/generate-sprint` to plan execution.
