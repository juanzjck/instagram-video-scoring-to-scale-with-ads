---
description: Add a feature to the PartGram backlog via multi-agent deliberation (2 Senior AI Developers + 1 QA)
argument-hint: <feature description>
---

Add this feature to the PartGram backlog: $ARGUMENTS

Follow these steps in order:

1. Spawn 2 `senior-ai-system-developer` perspectives and 1 `qa` perspective to deliberate on the feature:
   - Senior Dev 1 analyzes architecture, pipeline stages, and implementation strategy.
   - Senior Dev 2 analyzes repo invariants (P5 baseline, blank!=0, rule guard, locked ground truth), edge cases, and provider safety.
   - QA evaluates testability, defines concrete acceptance criteria, and designs the offline test plan.

2. Check for completeness of information:
   - If specifications are ambiguous or incomplete, ask the user immediately with recommended options before proceeding.
   - If complete, synthesize the agreed technical strategy and acceptance criteria.

3. Persist the feature into the backlog:
   ```bash
   .venv/bin/python scripts/backlog.py add \
     --title "<Title>" \
     --desc "<Description>" \
     --dev1 "<Dev 1 Viewpoint>" \
     --dev2 "<Dev 2 Viewpoint>" \
     --qa "<QA Viewpoint>" \
     --strategy "<Agreed Strategy>" \
     --criteria "<Criterion 1>" \
     --criteria "<Criterion 2>" \
     --test-plan "<Test Plan 1>" \
     --status "ready_for_sprint"
   ```

4. Report back to the user with the Feature ID, status, agreed strategy, and recommend `/generate-sprint`.
