#!/usr/bin/env bash
# Starts freshly built images with the VM's own compose.yaml (read-only file
# system, process and memory limits, no capabilities) and checks that they
# serve. CI only: it creates /var/lib/voyager on the machine it runs on.
#
#   APP_IMAGE=voyager-app:ci CADDY_IMAGE=voyager-caddy:ci deploy/ci/compose-smoke.sh
#
# Leave one empty to start only the other.
set -euo pipefail

[[ "${CI:-}" == true ]] || { echo "for CI runners only" >&2; exit 2; }
[[ -n "${APP_IMAGE:-}${CADDY_IMAGE:-}" ]] || { echo "set APP_IMAGE and/or CADDY_IMAGE" >&2; exit 2; }
[[ ! -e /var/lib/voyager ]] || { echo "/var/lib/voyager exists: is this the VM?" >&2; exit 2; }

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
work="$(mktemp -d)"
cp "$root/deploy/gcp/compose.yaml" "$work/"
cd "$work"

services=()
if [[ -n "${APP_IMAGE:-}" ]]; then services+=(app); fi
if [[ -n "${CADDY_IMAGE:-}" ]]; then services+=(caddy); fi
export APP_IMAGE="${APP_IMAGE:-unused}" CADDY_IMAGE="${CADDY_IMAGE:-unused}"
# localhost: Caddy signs its own certificate instead of asking Let's Encrypt
export SITE_HOST=localhost ACME_EMAIL=ops@example.test OLD_SITE_HOST=old.localhost

cat >app.env <<EOF
JWT_SECRET_KEY=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
ADMIN_PASSWORD=$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')
ALLOW_ANONYMOUS_AI=false
EOF
sudo mkdir -p /var/lib/voyager/data /var/lib/voyager/edge/releases/ci
sudo touch /var/lib/voyager/data/.voyager-data-disk
sudo chown -R 10001 /var/lib/voyager/data
if [[ "$CADDY_IMAGE" != unused ]]; then
  # What deploy.sh does with every new image: content out, symlink switched
  cid="$(docker create "$CADDY_IMAGE")"
  sudo docker cp "$cid:/srv" /var/lib/voyager/edge/releases/ci/srv
  sudo docker cp "$cid:/etc/caddy/Caddyfile" /var/lib/voyager/edge/releases/ci/Caddyfile
  docker rm "$cid" >/dev/null
  sudo ln -s releases/ci /var/lib/voyager/edge/current
fi

cleanup() {
  local rc=$?
  if ((rc)); then docker compose logs --tail 80 || true; fi
  docker compose down -v --timeout 5 >/dev/null 2>&1 || true
  sudo rm -rf /var/lib/voyager
  rm -rf "$work"
  exit "$rc"
}
trap cleanup EXIT

docker compose up -d --no-deps "${services[@]}"

for service in "${services[@]}"; do
  cid="$(docker compose ps -q "$service")"
  for _ in $(seq 90); do
    state="$(docker inspect -f '{{.State.Health.Status}} {{.RestartCount}}' "$cid")"
    [[ "$state" == "healthy 0" ]] && break
    sleep 2
  done
  [[ "$state" == "healthy 0" ]] || { echo "::error::$service is '$state'" >&2; exit 1; }
  if docker exec "$cid" sh -c 'touch /probe 2>/dev/null || touch "$HOME/probe" 2>/dev/null'; then
    echo "::error::$service can write to its own image" >&2
    exit 1
  fi
  echo "ok   $service: healthy, read-only, $(docker inspect -f '{{.HostConfig.PidsLimit}}' "$cid") processes at most"
  docker stats --no-stream --format '     {{.PIDs}} processes, {{.MemUsage}}' "$cid"
done

if [[ " ${services[*]} " == *" caddy "* ]]; then
  curl -fsSk --retry 5 --retry-all-errors https://localhost/ | grep -q '<div id="root"'
  echo "ok   caddy serves the web app over HTTPS"
  to="$(curl -sSk --resolve old.localhost:443:127.0.0.1 -o /dev/null -w '%{http_code} %{redirect_url}' 'https://old.localhost/share/x?y=1')"
  [[ "$to" == "308 https://localhost/share/x?y=1" ]] || { echo "::error::the old name answers '$to'" >&2; exit 1; }
  echo "ok   the name before a move sends browsers to the site"
fi
if ((${#services[@]} == 2)); then
  curl -fsSk https://localhost/health | grep -q '"status"'
  curl -fsSk --resolve old.localhost:443:127.0.0.1 https://old.localhost/health | grep -q '"status"'
  echo "ok   caddy reaches the app, also under the old name"
fi
