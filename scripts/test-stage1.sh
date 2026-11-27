#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
project="merchantmind-stage1-test-$$"
export API_PORT="${E2E_API_PORT:-8003}"
export DASHBOARD_PORT="${E2E_DASHBOARD_PORT:-3003}"
export E2E_API_URL="http://127.0.0.1:$API_PORT"
export E2E_DASHBOARD_URL="http://127.0.0.1:$DASHBOARD_PORT"
export DEMO_MODE=true OPENAI_API_KEY=

cleanup() {
  docker compose -p "$project" down --volumes
}
trap cleanup EXIT

docker compose -p "$project" up --build --detach --wait --wait-timeout 120
docker compose -p "$project" exec -T api python -m merchantmind.seed
npm --prefix dashboard run test:e2e
