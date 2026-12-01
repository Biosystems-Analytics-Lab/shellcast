#!/bin/bash
# Run a command with the Cloud SQL Auth Proxy open only while it runs.
# Docker equivalent of analysis_run.sh: start proxy -> run command -> stop proxy.
#
# Usage (from analysis/):
#   docker compose run --rm analysis bash /opt/shellcast/docker/run-with-proxy.sh python nc_main.py
#   docker compose run --rm -e PPP_TEST_MODE=1 analysis bash /opt/shellcast/docker/run-with-proxy.sh python nc_main.py
set -u

PROXY="${CLOUD_SQL_PATH:-/opt/shellcast/cloud-sql-proxy}"
INSTANCE="${CLOUD_SQL_INSTANCE_NAME:-YOUR_GCP_PROJECT:REGION:YOUR_INSTANCE}"
PORT="${CLOUD_SQL_PORT:-3306}"
LOG=/tmp/cloud-sql-proxy.log

if [[ $# -eq 0 ]]; then
  echo "Usage: $0 <command> [args...]" >&2
  exit 2
fi
if [[ ! -x "${PROXY}" ]]; then
  echo "Cloud SQL proxy not found or not executable: ${PROXY}" >&2
  exit 127
fi
if [[ "${INSTANCE}" == *"YOUR_GCP_PROJECT"* || "${INSTANCE}" == *"YOUR_INSTANCE"* ]]; then
  echo "Set CLOUD_SQL_INSTANCE_NAME to project:region:instance (not the placeholder)." >&2
  exit 1
fi
if [[ -z "${GOOGLE_APPLICATION_CREDENTIALS:-}" || ! -f "${GOOGLE_APPLICATION_CREDENTIALS}" ]]; then
  echo "Google credentials not found. On Windows run: gcloud auth application-default login" >&2
  exit 1
fi

"${PROXY}" --port "${PORT}" "${INSTANCE}" >"${LOG}" 2>&1 &
PROXY_PID=$!

cleanup() {
  if kill -0 "${PROXY_PID}" 2>/dev/null; then
    echo "Shutting down Cloud SQL proxy..."
    kill -INT "${PROXY_PID}"
    wait "${PROXY_PID}" 2>/dev/null
  fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

echo "Starting Cloud SQL proxy (${INSTANCE}) on 127.0.0.1:${PORT}..."
for _ in $(seq 1 30); do
  if (echo >"/dev/tcp/127.0.0.1/${PORT}") 2>/dev/null; then
    ready=1
    break
  fi
  if ! kill -0 "${PROXY_PID}" 2>/dev/null; then
    echo "Cloud SQL proxy exited early:" >&2
    cat "${LOG}" >&2
    exit 1
  fi
  sleep 1
done
if [[ -z "${ready:-}" ]]; then
  echo "Cloud SQL proxy did not open port ${PORT} in 30 s:" >&2
  cat "${LOG}" >&2
  exit 1
fi
echo "Cloud SQL proxy ready."

"$@"
