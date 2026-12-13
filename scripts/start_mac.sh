#!/usr/bin/env bash
# Start FinAlly in Docker.
# Usage: scripts/start_mac.sh [--build] [--no-browser] [extra docker run args, e.g. -e LLM_MOCK=true]
set -euo pipefail

cd "$(dirname "$0")/.."

IMAGE=finally
CONTAINER=finally
URL=http://localhost:8000

BUILD=false
OPEN_BROWSER=true
EXTRA_ARGS=()
for arg in "$@"; do
  case "$arg" in
    --build) BUILD=true ;;
    --no-browser) OPEN_BROWSER=false ;;
    *) EXTRA_ARGS+=("$arg") ;;
  esac
done

if [ ! -f .env ]; then
  echo "Missing .env - copy .env.example to .env and set OPENROUTER_API_KEY"
  exit 1
fi

if [ "$BUILD" = true ] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -t "$IMAGE" .
fi

docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
docker run -d --name "$CONTAINER" \
  -v finally-data:/app/db \
  -p 8000:8000 \
  --env-file .env \
  ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"} \
  "$IMAGE" >/dev/null

echo "FinAlly is running at $URL"
if [ "$OPEN_BROWSER" = true ]; then
  if command -v open >/dev/null 2>&1; then
    open "$URL" || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
fi
