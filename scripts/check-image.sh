#!/bin/sh
# Start the image with a placeholder key and no reachable platform, and check
# it behaves the way a deployment expects.
#
#   scripts/check-image.sh <image>
set -eu

IMAGE="$1"
NAME="api-check-$$"
PORT="${CHECK_PORT:-38080}"

trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT

fail() {
  echo "FAIL: $1" >&2
  docker logs "$NAME" >&2 || true
  exit 1
}

uid="$(docker run --rm --entrypoint id "$IMAGE" -u)"
[ "$uid" != "0" ] || fail "the image runs as root"
echo "ok: runs as uid $uid"

docker run --detach --name "$NAME" --publish "127.0.0.1:${PORT}:3000" \
  --env FS_SECRET_KEY=fsrt_test_placeholder \
  --env FS_CORE_URL=http://127.0.0.1:9 \
  "$IMAGE" >/dev/null || fail "the container did not start (is port ${PORT} free?)"

status() {
  curl --silent --output /dev/null --write-out '%{http_code}' --max-time 5 "$@" || true
}

attempts=0
until [ "$(status "http://127.0.0.1:${PORT}/healthz")" = "200" ]; do
  attempts=$((attempts + 1))
  [ "$attempts" -lt 50 ] || fail "/healthz did not answer 200"
  sleep 0.2
done
echo "ok: /healthz answers 200"

[ "$(status "http://127.0.0.1:${PORT}/readyz")" = "503" ] ||
  fail "/readyz must answer 503 until the configuration loads"
echo "ok: /readyz answers 503 without a reachable platform"

[ "$(status --request POST "http://127.0.0.1:${PORT}/v1/example")" = "401" ] ||
  fail "an unsigned request to a protected route must get 401"
echo "ok: an unsigned request gets 401"

docker stop --time 20 "$NAME" >/dev/null
code="$(docker inspect --format '{{.State.ExitCode}}' "$NAME")"
# 0 when the server is the container's first process; 143 (stopped by
# SIGTERM after shutting down) when an init process runs it.
case "$code" in
  0 | 143) echo "ok: stops cleanly on SIGTERM (exit $code)" ;;
  *) fail "the container exited with code $code on SIGTERM" ;;
esac
