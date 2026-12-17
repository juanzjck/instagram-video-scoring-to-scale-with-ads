# Sourced by scripts/run-local.sh and scripts/stop-local.sh: names, ports, secrets and the `dc` helper.
# Overridable: PARTGRAM_STATE_DIR, PARTGRAM_PROJECT, PARTGRAM_PORT, PARTGRAM_DB_PORT, PARTGRAM_S3_PORT.
APP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
PARTGRAM_STATE_DIR="${PARTGRAM_STATE_DIR:-$HOME/.partgram-local}"
PARTGRAM_PROJECT="${PARTGRAM_PROJECT:-partgram-ai}"
PARTGRAM_PORT="${PARTGRAM_PORT:-8080}"
PARTGRAM_DB_PORT="${PARTGRAM_DB_PORT:-5434}"
PARTGRAM_S3_PORT="${PARTGRAM_S3_PORT:-9000}"
export APP_ROOT PARTGRAM_STATE_DIR PARTGRAM_PORT PARTGRAM_DB_PORT PARTGRAM_S3_PORT
SECRETS="$PARTGRAM_STATE_DIR/secrets.env"

die() { echo "ERROR: $*" >&2; exit 1; }

require_docker() {
  command -v docker >/dev/null || die "Docker is not installed."
  docker info >/dev/null 2>&1 || die "Docker is not running. Open Docker Desktop, wait until it is ready and try again."
}

# One value from secrets.env; the file is never sourced (it also holds a password this stack does not use).
secret() { sed -n "s/^$1=//p" "$SECRETS" 2>/dev/null | head -n 1; }

load_secrets() {
  local k
  for k in POSTGRES_PASSWORD S3_ACCESS_KEY S3_SECRET_KEY JWT_SECRET; do
    export "$k=$(secret "$k")"
    [[ -n "${!k}" ]] || die "$k is missing in $SECRETS; run scripts/run-local.sh"
  done
  # optional: a `claude setup-token` token, for the claude_code provider inside the container
  if [[ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" && -n "$(secret CLAUDE_CODE_OAUTH_TOKEN)" ]]; then
    export CLAUDE_CODE_OAUTH_TOKEN="$(secret CLAUDE_CODE_OAUTH_TOKEN)"
  fi
}

# --env-file /dev/null: Compose must not parse the repo's .env (it would warn about, and so print, parts of it).
dc() { docker compose --env-file /dev/null -p "$PARTGRAM_PROJECT" -f "$APP_ROOT/compose.yaml" "$@"; }
