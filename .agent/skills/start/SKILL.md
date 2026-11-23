---
name: start
description: Start the PartGram web application in the background with auto-reload enabled.
---

# Start PartGram Web Application

Use this skill when the user asks to start, run, or launch the PartGram web app.

## Instructions

1. Start the web app by running `scripts/start.sh` from the repository root:
   ```bash
   scripts/start.sh [port]   # default port is 8000
   ```

2. Evaluate the output:
   - If the script outputs "already running", report the existing URL to the user without restarting.
   - If the script fails, inspect the last 20 lines of `logs/server.log` and report the error.
   - If successful, provide the URL (`http://127.0.0.1:8000`) and note that code edits under `app/` will auto-reload with `--reload`.
