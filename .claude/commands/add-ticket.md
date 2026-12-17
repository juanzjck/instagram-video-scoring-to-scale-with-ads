---
description: Add any backlog ticket (feature, bug, chore, refactor, docs, test, spike, security, perf) via multi-agent deliberation
argument-hint: [type] <ticket description>
---

Add this ticket to the PartGram backlog: $ARGUMENTS

Follow these steps in order:

1. Classify the ticket. If the first word of the arguments is a type, use it; otherwise infer it:

   | Type | ID prefix | Use for |
   | :--- | :--- | :--- |
   | `feature` | FEAT | New user-visible capability |
   | `bug` | BUG | Something broken / a fix (wrong output, crash, regression) |
   | `security` | SEC | Vulnerability, auth/permission hole, secret exposure |
   | `perf` | PERF | Slowness, cost, memory, token usage |
   | `refactor` | REF | Restructure code with no behaviour change |
   | `chore` | CHORE | Deps, config, tooling, cleanup |
   | `test` | TEST | Missing or flaky tests, coverage |
   | `docs` | DOC | README, CLAUDE.md, reports, docstrings |
   | `spike` | SPIKE | Time-boxed investigation; outcome is a decision, not code |

   Set a priority: `P0` (blocks work / data or security risk), `P1` (important, next sprint), `P2` (normal), `P3` (nice to have).

2. Investigate before deliberating (bugs, security and perf especially):
   - Locate the code involved (file:line) and, for bugs, try to reproduce: run the relevant offline test or a
     minimal command. Record exact error text, expected vs actual behaviour, and the repro steps.
   - Set severity for bugs/security: `critical` (data loss, false SCALE, auth bypass, locked ground truth broken),
     `high` (feature unusable, no workaround), `medium` (workaround exists), `low` (cosmetic).

3. Deliberate with 2 `senior-ai-system-developer` perspectives and 1 `qa` perspective, scaled to the type:
   - Dev 1: root cause (bugs) or architecture / implementation strategy (other types); files and pipeline stages touched.
   - Dev 2: repo invariants (P5 baseline fixed, blank != 0, rule guard, locked ground truth, `llm.py` only LLM entry,
     no sampling params, never merge to `main`), edge cases, blast radius, provider safety.
   - QA: acceptance criteria and offline test plan. For bugs, a regression test that fails before the fix and passes after.
   - For small `chore` / `docs` tickets, keep each perspective to one line. For `spike`, criteria are the questions
     to answer and the decision to record.

4. If the description is ambiguous or the bug cannot be reproduced, ask the user with recommended options
   before persisting (or persist with `--status needs_clarification` and `--question`).

5. Persist the ticket:
   ```bash
   .venv/bin/python scripts/backlog.py add \
     --type "<feature|bug|chore|refactor|docs|test|spike|security|perf>" \
     --priority "<P0|P1|P2|P3>" \
     --title "<Title>" \
     --desc "<Description>" \
     --dev1 "<Dev 1 Viewpoint>" \
     --dev2 "<Dev 2 Viewpoint>" \
     --qa "<QA Viewpoint>" \
     --strategy "<Agreed Strategy / Fix>" \
     --criteria "<Criterion 1>" --criteria "<Criterion 2>" \
     --test-plan "<Test 1>" \
     --affected "app/<file>.py" \
     --related "<FEAT-xxx>" \
     --status "ready_for_sprint"
   # bugs / security only, add:
     --severity "<critical|high|medium|low>" \
     --expected "<Expected behaviour>" \
     --actual "<Actual behaviour, exact error text>" \
     --repro "<Step 1>" --repro "<Step 2>"
   ```

6. Report back: ticket ID, type, priority (and severity), status, agreed strategy, and recommend `/generate-sprint`.
   List tickets with `.venv/bin/python scripts/backlog.py list [--type bug] [--status ready_for_sprint]`.
