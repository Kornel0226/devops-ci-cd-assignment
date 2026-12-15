#!/usr/bin/env bash
# Telepíti a megadott Docker image-et a sandbox környezetbe.
# Sikertelen health check esetén automatikusan visszaáll az előző verzióra.
#
# Használat: scripts/deploy.sh <image> [host_port]
set -euo pipefail

IMAGE="${1:?Használat: deploy.sh <image> [host_port]}"
PORT="${2:-8080}"
NAME="raktarkezelo"
VOLUME="raktarkezelo-data"

run_container() {
  docker run -d --name "$NAME" \
    --restart unless-stopped \
    -p "${PORT}:8000" \
    -v "${VOLUME}:/data" \
    "$1" >/dev/null
}

wait_healthy() {
  for _ in $(seq 1 30); do
    status=$(docker inspect -f '{{.State.Health.Status}}' "$NAME" 2>/dev/null || echo "missing")
    [ "$status" = "healthy" ] && return 0
    [ "$status" = "unhealthy" ] && return 1
    sleep 2
  done
  return 1
}

PREVIOUS=""
if docker container inspect "$NAME" >/dev/null 2>&1; then
  PREVIOUS=$(docker inspect -f '{{.Config.Image}}' "$NAME")
  echo "Jelenleg futó verzió: $PREVIOUS"
  docker rm -f "$NAME" >/dev/null
fi

echo "Telepítés: $IMAGE -> http://localhost:${PORT}"
run_container "$IMAGE"

if wait_healthy; then
  echo "Az új verzió egészséges (healthy)."
  exit 0
fi

echo "HIBA: az új verzió nem lett egészséges. Konténer naplója:" >&2
docker logs --tail 50 "$NAME" >&2 || true
docker rm -f "$NAME" >/dev/null || true

if [ -n "$PREVIOUS" ]; then
  echo "Visszaállás az előző verzióra: $PREVIOUS" >&2
  run_container "$PREVIOUS"
  wait_healthy && echo "A visszaállás sikerült." >&2
fi
exit 1
