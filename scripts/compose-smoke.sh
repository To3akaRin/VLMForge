#!/usr/bin/env bash
set -euo pipefail

project_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${project_root}"

smoke_env="$(mktemp "${TMPDIR:-/tmp}/vlmforge-smoke.XXXXXX")"
cp .env.example "${smoke_env}"

started_by_script=false
cleanup() {
  exit_code=$?
  if [[ "${exit_code}" -ne 0 ]]; then
    docker compose --env-file "${smoke_env}" logs --tail=200 || true
  fi
  if [[ "${started_by_script}" == "true" && "${VLMFORGE_SMOKE_KEEP_STACK:-0}" != "1" ]]; then
    docker compose --env-file "${smoke_env}" down || true
  fi
  rm -f "${smoke_env}"
  exit "${exit_code}"
}
trap cleanup EXIT

if [[ -z "$(docker compose ps -q)" ]]; then
  docker compose --env-file "${smoke_env}" up --build -d
  started_by_script=true
fi

for _ in $(seq 1 90); do
  if curl --silent --fail http://127.0.0.1:8000/health/ready >/dev/null; then
    break
  fi
  sleep 2
done
curl --silent --show-error --fail http://127.0.0.1:8000/health/ready

demo_json="$(curl --silent --show-error --fail -X POST http://127.0.0.1:8000/api/v1/demo)"
run_id="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["id"])' <<<"${demo_json}")"

run_status="queued"
for _ in $(seq 1 90); do
  run_json="$(curl --silent --show-error --fail "http://127.0.0.1:8000/api/v1/runs/${run_id}")"
  run_status="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["data"]["status"])' <<<"${run_json}")"
  if [[ "${run_status}" == "completed" ]]; then
    break
  fi
  if [[ "${run_status}" == "failed" || "${run_status}" == "cancelled" ]]; then
    echo "Replay Demo entered terminal failure status: ${run_status}" >&2
    exit 1
  fi
  sleep 1
done

if [[ "${run_status}" != "completed" ]]; then
  echo "Replay Demo did not complete before timeout; last status=${run_status}" >&2
  exit 1
fi

for report_format in detail json markdown html csv; do
  curl --silent --show-error --fail \
    "http://127.0.0.1:8000/api/v1/reports/${run_id}?format=${report_format}" \
    >/dev/null
done

echo "VLMForge Compose smoke passed: run_id=${run_id}"
