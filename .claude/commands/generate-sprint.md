---
description: Generate a structured sprint plan from ready backlog features
argument-hint: [sprint_id] [--features FEAT-001,FEAT-002]
---

Generate a sprint plan for: $ARGUMENTS

Follow these steps:

1. Inspect backlog features:
   ```bash
   .venv/bin/python scripts/backlog.py list --status ready_for_sprint
   ```

2. Decompose selected features into atomic tasks assigned to `senior-ai-system-developer`, detailing target files, dependencies, acceptance criteria, and test requirements.

3. Create the sprint and add tasks:
   ```bash
   .venv/bin/python scripts/sprint.py create <sprint_id> --title "<Title>" --goal "<Goal>" --features "<FEAT-001>"
   .venv/bin/python scripts/sprint.py add-task <sprint_id> --feature "<FEAT-001>" --title "<Title>" --files "app/...,tests/..." --criteria "..."
   .venv/bin/python scripts/sprint.py render <sprint_id>
   ```

4. Display the sprint plan and recommend `/run-sprint <sprint_id>`.
