---
description: Stop the local Docker stack and keep its data
allowed-tools: Bash(scripts/stop-local.sh:*)
---

Run `scripts/stop-local.sh` from the repo root and report its last line. Data stays in `~/.partgram-local/`.
Never add `-v` and never delete that folder.
