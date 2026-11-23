---
name: stop
description: Stop the PartGram web application and terminate processes listening on the port.
---

# Stop PartGram Web Application

Use this skill when the user asks to stop, kill, or terminate the PartGram web app.

## Instructions

1. Stop the web app by executing `scripts/stop.sh` from the repository root:
   ```bash
   scripts/stop.sh [port]   # default port is 8000
   ```

2. The script terminates the process recorded in `logs/server.pid` and force-kills any orphaned processes listening on the specified port.

3. Report back to the user indicating which PIDs were stopped or whether no processes were found listening on the port.
