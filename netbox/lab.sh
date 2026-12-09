#!/usr/bin/env bash
# Local NetBox for the fabric lab: netbox/lab.sh up | status | down | reset | token
#   up      start NetBox (first run downloads netbox-docker and the images)
#   status  check that the API answers with the lab token
#   down    stop the containers, keep the data
#   reset   delete all NetBox data and start again empty
#   token   print the API token for scripts (NETBOX_URL and NETBOX_TOKEN lines)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "$here/versions.env"
export VERSION
work="$here/.netbox-docker"     # netbox-docker checkout, not committed
secrets="$here/.env.local"      # generated credentials, not committed
project="fabric-netbox"
port="${NETBOX_PORT:-8000}"

die() { echo "lab.sh: $*" >&2; exit 1; }
command -v docker >/dev/null || die "Docker is not installed or not on PATH"
docker info >/dev/null 2>&1 || die "Docker is not running (start Docker Desktop or OrbStack)"

rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"; }

ensure_checkout() {
  if [ -d "$work/.git" ] && [ "$(git -C "$work" describe --tags 2>/dev/null)" = "$NETBOX_DOCKER_TAG" ]; then return; fi
  rm -rf "$work"
  echo "Downloading netbox-docker $NETBOX_DOCKER_TAG"
  git clone -q --depth 1 --branch "$NETBOX_DOCKER_TAG" https://github.com/netbox-community/netbox-docker.git "$work"
}

ensure_secrets() {
  if [ ! -f "$secrets" ]; then
    umask 077
    { echo "NETBOX_ADMIN_PASSWORD=$(rand 24)"
      echo "NETBOX_API_KEY=$(rand 12)"
      echo "NETBOX_API_SECRET=$(rand 40)"; } >"$secrets"
    echo "Created $secrets (admin password and API token for this lab)"
  fi
  set -a; source "$secrets"; set +a
}

compose() {
  docker compose -p "$project" -f "$work/docker-compose.yml" -f "$here/docker-compose.override.yml" "$@"
}

token() { echo "nbt_${NETBOX_API_KEY}.${NETBOX_API_SECRET}"; }

wait_ready() {
  echo -n "Waiting for NetBox on http://127.0.0.1:$port "
  for _ in $(seq 1 120); do
    if curl -fsS -o /dev/null -H "Authorization: Bearer $(token)" "http://127.0.0.1:$port/api/status/"; then echo " ready"; return 0; fi
    echo -n "."; sleep 5
  done
  echo; die "NetBox did not answer within 10 minutes; see: docker compose -p $project logs netbox"
}

cmd="${1:-}"
case "$cmd" in
  up)
    ensure_checkout; ensure_secrets
    compose pull -q
    compose up -d
    wait_ready
    echo "Web UI:  http://127.0.0.1:$port  (user admin, password in $secrets)"
    ;;
  status)
    ensure_secrets
    out="$(curl -fsS -H "Authorization: Bearer $(token)" "http://127.0.0.1:$port/api/status/" 2>/dev/null)" \
      || die "NetBox is not answering on port $port with the lab token (try: netbox/lab.sh up)"
    python3 -c 'import json,sys; s=json.load(sys.stdin); print("NetBox", s["netbox-version"], "| workers running:", s["rq-workers-running"])' <<<"$out"
    ;;
  down)
    ensure_checkout; ensure_secrets
    compose down
    ;;
  reset)
    ensure_checkout; ensure_secrets
    compose down -v --remove-orphans
    compose up -d
    wait_ready
    echo "NetBox is empty again (only the admin user and its token)"
    ;;
  token)
    ensure_secrets
    echo "NETBOX_URL=http://127.0.0.1:$port"
    echo "NETBOX_TOKEN=$(token)"
    ;;
  *)
    sed -n '2,8p' "$0"; exit 2
    ;;
esac
