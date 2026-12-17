#!/usr/bin/env bash
# Start the local stack (Postgres + S3 + app in Docker) and print the URL. Safe to run again: secrets and data
# are kept, and the import runs only while the database is empty. Stop with scripts/stop-local.sh.
# Usage: scripts/run-local.sh        (PARTGRAM_PORT=8081 scripts/run-local.sh for another port)
set -euo pipefail
source "$(dirname "$0")/../docker/local-env.sh"
cd "$APP_ROOT"
PY="$APP_ROOT/.venv/bin/python"
APP_WAIT_S="${PARTGRAM_APP_WAIT_S:-1800}"      # the first start restores every file into the container

require_docker
[[ -x "$PY" ]] || die "$PY not found; create the venv and install requirements.txt first"
[[ -f scripts/storage.py ]] || die "scripts/storage.py not found"

check_port() {
  local who
  who="$(lsof -nP -iTCP:"$1" -sTCP:LISTEN 2>/dev/null | awk 'NR==2 {print $1 " (pid " $2 ")"}')" || true
  [[ -z "$who" ]] && return 0
  [[ -n "$(docker ps -q --filter "label=com.docker.compose.project=$PARTGRAM_PROJECT" --filter "publish=$1")" ]] && return 0
  die "port $1 ($2) is already used by $who. Stop it, or set $3 to another port."
}
check_port "$PARTGRAM_PORT" "app" PARTGRAM_PORT
check_port "$PARTGRAM_DB_PORT" "Postgres" PARTGRAM_DB_PORT
check_port "$PARTGRAM_S3_PORT" "S3" PARTGRAM_S3_PORT

# Docker's disk grows on the Mac's own disk; a full disk would stop Postgres in the middle of a write.
# The first run copies everything, so it needs more room than a normal start.
if [[ -f "$PARTGRAM_STATE_DIR/import-verified" ]]; then min_gb=1; else min_gb=4; fi
min_gb="${PARTGRAM_MIN_FREE_GB:-$min_gb}"
free_gb="$(df -g "$HOME" | awk 'NR==2 {print $4}')"
(( free_gb >= min_gb )) || die "only ${free_gb} GB free on this Mac (needs ${min_gb}); free some space first"

# --- secrets: only missing keys are appended, existing lines are never touched
umask 077
mkdir -p "$PARTGRAM_STATE_DIR"/{postgres,s3,s3-meta}
touch "$SECRETS"; chmod 600 "$SECRETS"
if [[ -z "$(secret POSTGRES_PASSWORD)" && -d "$PARTGRAM_STATE_DIR/postgres/pgdata" ]]; then
  die "POSTGRES_PASSWORD is missing in $SECRETS but the database already exists; restore that line first"
fi
add_secret() {
  [[ -n "$(secret "$1")" ]] && return 0
  [[ -s "$SECRETS" && -n "$(tail -c 1 "$SECRETS")" ]] && echo >> "$SECRETS"
  echo "$1=$(openssl rand -hex "$2")" >> "$SECRETS"
  echo "created $1 in $SECRETS"
}
add_secret POSTGRES_PASSWORD 24
add_secret S3_ACCESS_KEY 10
add_secret S3_SECRET_KEY 24
add_secret JWT_SECRET 32
load_secrets

if [[ -f .env ]]; then export PARTGRAM_ENV_FILE="$APP_ROOT/.env"; fi
if [[ -f old/FirstTest-prompts/.env ]]; then export PARTGRAM_ENV_FALLBACK="$APP_ROOT/old/FirstTest-prompts/.env"; fi

echo "== starting Postgres and S3"
dc up -d --wait --wait-timeout 180 db s3 || { dc logs --tail 40 db s3; die "Postgres or S3 did not become healthy"; }

# --- first run: import the host's files and users, then check every one of them
storage() {
  DATABASE_URL="postgresql://partgram:$POSTGRES_PASSWORD@127.0.0.1:$PARTGRAM_DB_PORT/partgram" \
  S3_ENDPOINT="http://127.0.0.1:$PARTGRAM_S3_PORT" S3_BUCKET=partgram REQUIRE_JWT_SECRET=1 \
    "$PY" scripts/storage.py "$@"
}
VERIFIED="$PARTGRAM_STATE_DIR/import-verified"     # written once verify passed; the app never starts before that
status="$(storage status --json)" || die "scripts/storage.py status failed"
imported="$(printf '%s' "$status" | "$PY" -c 'import json,sys; print("yes" if json.load(sys.stdin)["imported"] else "no")')" \
  || die "could not read the storage status"
if [[ "$imported" == no ]]; then
  if lsof -nP -iTCP:8000 -sTCP:LISTEN >/dev/null 2>&1; then
    echo "WARNING: something runs on port 8000. If it is this app (/start), stop it: files it changes now make the check fail."
  fi
  rm -f "$VERIFIED"
  echo "== first run: importing uploads/ and the users (read only; this takes a while)"
  storage import || die "the import failed; the files on this Mac were not changed and the app was not started"
fi
if [[ ! -f "$VERIFIED" ]]; then
  echo "== checking every imported file against the original"
  storage verify || die "the check found differences; the app was not started and the files on this Mac were not changed"
  date -u +%Y-%m-%dT%H:%M:%SZ > "$VERIFIED"
fi

echo "== building and starting the app"
# no build attestations: they carry a timestamp, so an unchanged app would get a new image and restart every time
BUILDX_NO_DEFAULT_ATTESTATIONS=1 dc build --quiet app || die "the image build failed"
dc up -d app || { dc logs --tail 40 app; die "the app did not start"; }
cid="$(dc ps -aq app)"
started=$SECONDS; next=30
while :; do
  state="$(docker inspect -f '{{.State.Status}} {{.State.Health.Status}}' "$cid")" || die "the app container is gone"
  [[ "$state" == "running healthy" ]] && break
  waited=$((SECONDS - started))
  if [[ "$state" != running* && "$state" != created* || "$state" == *unhealthy || $waited -ge $APP_WAIT_S ]]; then
    dc logs --tail 60 app
    die "the app is not healthy after ${waited}s (state: $state). Log above; the data is safe."
  fi
  if (( waited >= next )); then echo "   still starting (${waited}s); the first start restores all files"; next=$((next + 30)); fi
  sleep 2
done
echo
echo "PartGram is running: http://127.0.0.1:$PARTGRAM_PORT"
echo "data: $PARTGRAM_STATE_DIR   stop: scripts/stop-local.sh"
