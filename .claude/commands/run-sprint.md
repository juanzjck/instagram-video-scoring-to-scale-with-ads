---
description: Run an active sprint, execute tasks with AI developers, merge to develop, QA verify, and locally deploy
argument-hint: <sprint_id>
---

Run sprint: $ARGUMENTS

Follow these steps:

1. Load sprint plan:
   ```bash
   .venv/bin/python scripts/sprint.py show $ARGUMENTS
   ```

2. For each task in dependency order:
   - Spawn `senior-ai-system-developer` to implement the task and offline unit tests.
   - Verify task offline tests pass.
   - Update task status: `.venv/bin/python scripts/sprint.py update-task $ARGUMENTS <task_id> dev_complete`.

3. When all developer tasks finish:
   - Merge all changes into the `develop` branch (`git checkout develop && git merge ...`).

4. Hand over to `qa` agent:
   - Run complete test suite: `.venv/bin/python -m pytest -q tests`.
   - Verify repo invariants (P5 untouched, blank!=0, rule guard intact, ground truth locked).
   - If API/UI touched, test endpoints with curl on background server.
   - Record verdict: `.venv/bin/python scripts/sprint.py record-qa $ARGUMENTS PASS` (or FAIL with bug details).

5. If PASS and deployment needed:
   - Restart local server (`scripts/stop.sh && scripts/start.sh`).
   - Check endpoint health (`curl -s http://127.0.0.1:8000/docs`).
   - Record deployment: `.venv/bin/python scripts/sprint.py record-deploy $ARGUMENTS`.

6. Report complete sprint results to the user.
