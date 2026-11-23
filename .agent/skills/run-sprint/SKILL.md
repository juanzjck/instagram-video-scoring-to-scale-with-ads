---
name: run-sprint
description: Execute an active sprint by instantiating an AI system developer for each task in dependency order, merging changes into the develop branch upon completion, running QA verification (offline tests, invariants, live API checks), and deploying changes locally if needed.
---

# Run Sprint (Execution, Merge, QA & Local Deployment)

Use this skill when the user asks to execute, run, or implement a planned sprint.

## Execution Flow

```
User Prompt: /run-sprint [sprint_id]
```

### Step 1: Sprint Validation & Git Setup

1. Load the sprint details:
   ```bash
   .venv/bin/python scripts/sprint.py show <sprint_id>
   ```
2. **Git Branching Policy (Mandatory):**
   - Ensure working tree is clean on `develop`.
   - Create and checkout a dedicated sprint branch from `develop`:
     ```bash
     git status --short
     git checkout develop
     git checkout -b sprint/<sprint_id>
     ```
   - All task implementations, commits, and tests must be performed on this `sprint/<sprint_id>` branch.
3. Set sprint status to `in_progress`:
   ```bash
   .venv/bin/python scripts/sprint.py update-sprint <sprint_id> in_progress
   ```

---

### Step 2: Task Execution (Instance AI Developer for Each Task)

For each task in the sprint (in dependency order):

1. **Mark Task In Progress:**
   ```bash
   .venv/bin/python scripts/sprint.py update-task <sprint_id> <task_id> in_progress
   ```

2. **Instance AI System Developer Agent:**
   Spawn or execute with role `senior-ai-system-developer`:
   - Pass task description, target files, acceptance criteria, and invariant rules.
   - Implement the code changes matching existing repo patterns.
   - Add/update offline unit tests in `tests/` using offline fakes (no paid API calls, no network).
   - Verify task-specific tests pass:
     ```bash
     .venv/bin/python -m pytest -q tests/<test_file>.py
     ```

3. **Mark Task Dev Complete:**
   ```bash
   .venv/bin/python scripts/sprint.py update-task <sprint_id> <task_id> dev_complete --notes "Implemented changes and passed unit tests."
   ```

---

### Step 3: Merge Changes to Develop Branch

When all developer tasks for the sprint are `dev_complete`:

1. Merge the sprint branch into `develop`:
   ```bash
   git checkout develop
   git merge --no-ff sprint/<sprint_id> -m "Merge sprint <sprint_id> tasks into develop"
   ```
2. Ensure working tree is clean and all modified files are tracked.

> [!CAUTION]
> **STRICT INVARIANT: NEVER MERGE TO MAIN OR MASTER**
> The AI agent is strictly forbidden from merging into or touching `main` or `master`. Merging from `develop` into `main`/`master` (production releases) is exclusively reserved for the human user.

---

### Step 4: QA Verification Hand-off

Hand over the merged code to the **QA Engineer** agent for rigorous verification:

1. **Execute Complete Offline Suite:**
   ```bash
   .venv/bin/python -m pytest -q tests
   ```

2. **Verify Invariants Checklist:**
   - [ ] P5 prompt baseline unchanged (`app/p5_template.txt` verbatim).
   - [ ] Missing metrics remain `None` and display `not available` (blank is not zero).
   - [ ] Rule guard active in code (< 48h, reach < 1k, missing core metrics).
   - [ ] Ground truth locked (SHA-256 intact, only `evaluate.py` opens answer keys).
   - [ ] Provider abstraction preserved in `app/llm.py` with zero paid API calls.

3. **Live API Verification (if API or UI was modified):**
   - Start test server: `scripts/start.sh 8765`
   - Test endpoints with `curl -s http://127.0.0.1:8765/docs` and relevant API routes.
   - Stop test server: `scripts/stop.sh 8765`

4. **Record QA Verdict:**
   - **If all tests pass and invariants hold:**
     ```bash
     .venv/bin/python scripts/sprint.py record-qa <sprint_id> PASS --summary "All pytest tests passed, invariants verified."
     ```
     *(Note: This marks all tasks `qa_passed`, sprint `completed`, and backlog features `completed`)*
   - **If any test fails or bug is detected:**
     ```bash
     .venv/bin/python scripts/sprint.py record-qa <sprint_id> FAIL --summary "<Failure details>"
     ```
     Report reproducible bug report (severity, steps, code line, failure output) and return to developer for correction.

---

### Step 5: Local Deployment (if needed)

If QA verdict is **PASS** and local deployment is requested or needed (e.g. backend app or UI was changed):

1. Stop existing server if running:
   ```bash
   scripts/stop.sh 8000
   ```
2. Start server in background:
   ```bash
   scripts/start.sh 8000
   ```
3. Verify local health check:
   ```bash
   curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:8000/
   ```
4. Record deployment status:
   ```bash
   .venv/bin/python scripts/sprint.py record-deploy <sprint_id> --endpoint "http://localhost:8000" --status "healthy (HTTP 200)"
   ```

---

### Step 6: Final Report

Output a comprehensive sprint execution report:
- **Sprint Status:** `completed` (or `has_bugs`)
- **Tasks Executed:** list of tasks with developer notes
- **Merge Status:** merged to `develop`
- **QA Report:** test counts, duration, invariants verified, verdict
- **Local Deployment:** status and URL (`http://127.0.0.1:8000`)
- **Backlog Updated:** features marked `completed`
