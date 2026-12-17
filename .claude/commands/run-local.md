---
description: Start the local Docker stack (Postgres + S3 + app) and print the URL
allowed-tools: Bash(scripts/run-local.sh:*)
---

Run `scripts/run-local.sh` from the repo root **in the background** (the first run imports, checks and restores all
files and can take many minutes) and wait for it to finish. It is safe to run again: data and secrets are kept.

On success, reply with the URL it prints. If it fails, show its `ERROR:` line and the log tail, and stop: do not
retry, delete anything under `~/.partgram-local/`, or free a port by stopping another program or container.
Never print the contents of `~/.partgram-local/secrets.env`.
