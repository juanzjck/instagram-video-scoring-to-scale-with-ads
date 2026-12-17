#!/usr/bin/env bash
# Stop the local stack. All data stays in ~/.partgram-local and the next scripts/run-local.sh continues with it.
set -euo pipefail
source "$(dirname "$0")/../docker/local-env.sh"
require_docker
if [[ -z "$(docker ps -aq --filter "label=com.docker.compose.project=$PARTGRAM_PROJECT")" ]]; then
  echo "the local stack is not running"; exit 0
fi
load_secrets
dc down          # app first (45 s to save its last changes), then S3 and Postgres; no -v, so volumes stay
echo "stopped; data kept in $PARTGRAM_STATE_DIR"
