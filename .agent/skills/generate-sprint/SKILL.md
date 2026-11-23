---
name: generate-sprint
description: Generate a structured sprint plan from features in the PartGram backlog, decomposing them into atomic tasks with assigned developer roles, dependencies, target files, acceptance criteria, and offline test plans.
---

# Generate Sprint from Backlog

Use this skill when the user asks to plan, create, or generate a sprint from items in the product backlog.

## Execution Flow

```
User Prompt: /generate-sprint [sprint_id] [--features FEAT-001,FEAT-002]
```

### Step 1: Inspect Backlog

1. Check current backlog items:
   ```bash
   .venv/bin/python scripts/backlog.py list
   ```
2. Identify features in `ready_for_sprint` status (or specific IDs requested by the user).
3. If no features are ready, notify the user and suggest running `/add-feature` first.

---

### Step 2: Sprint Scoping & Decomposition

1. Determine the sprint identifier (e.g. `sprint-1`, `sprint-2`) and sprint title/goal.
2. Define the sprint branch: Every sprint targets a dedicated branch created from `develop` (`sprint/<sprint_id>`).
   > [!IMPORTANT]
   > **Git Branching Rule:** Sprints must always branch off `develop` (`git checkout develop && git checkout -b sprint/<sprint_id>`). When finished, work merges back into `develop`. NEVER branch from or merge into `main` or `master` — promoting to `main`/`master` is exclusively performed by the user.
3. For each selected feature, break down the agreed technical strategy into **atomic implementation tasks**:
   - Each task should represent a discrete unit of work assignable to an AI developer.
   - Specify:
     - **Task Title & Description**
     - **Assigned Role:** `senior-ai-system-developer`
     - **Target Files:** specific files in `app/`, `scripts/`, or `tests/`
     - **Dependencies:** prior tasks that must complete first
     - **Acceptance Criteria:** specific functional checks
     - **Test Requirements:** exact offline pytest tests to create or verify

---

### Step 3: Create Sprint and Tasks via CLI

1. Initialize the sprint:
   ```bash
   .venv/bin/python scripts/sprint.py create <sprint_id> \
     --title "<Sprint Title>" \
     --goal "<Sprint Goal>" \
     --features "<FEAT-001,FEAT-002>"
   ```
   *(Note: This automatically marks associated backlog features as `in_sprint`)*

2. Add each decomposed task:
   ```bash
   .venv/bin/python scripts/sprint.py add-task <sprint_id> \
     --feature "<FEAT-001>" \
     --title "<Task Title>" \
     --desc "<Task Description>" \
     --role "senior-ai-system-developer" \
     --files "app/module.py,tests/test_module.py" \
     --deps "TASK-01-01" \
     --criteria "<Acceptance Criterion 1>" \
     --test-req "<Test Requirement 1>"
   ```

3. Render Markdown sprint documentation:
   ```bash
   .venv/bin/python scripts/sprint.py render <sprint_id>
   ```

---

### Step 4: Present Sprint Plan to User

Show a structured sprint summary:
- **Sprint ID & Goal**
- **Features Included**
- **Task Table:** ID, Feature, Title, Target Files, Dependencies, Status (`pending`)
- **Execution Strategy:** Order of execution honoring dependencies
- **Next Action:** Recommend running `/run-sprint <sprint_id>` to initiate development and verification.
