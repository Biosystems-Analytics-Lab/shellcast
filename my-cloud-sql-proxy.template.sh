#!/bin/sh
# Run from repo root: ./my-cloud-sql-proxy.sh [analysis|web]
# Do not use "source" — this script exec's the proxy and replaces the process.
#
# Setup:
#   cp my-cloud-sql-proxy.template.sh my-cloud-sql-proxy.sh
#   Edit instance_connection_name (Cloud Console → SQL → Connection name)
#   chmod +x my-cloud-sql-proxy.sh

ROOT="$(cd "$(dirname "$0")" && pwd)"
instance_connection_name="your-project:region:instance-name"

mode="${1:-web}"

OS="$(uname -s 2>/dev/null || echo unknown)"
case "${OS}" in
  MINGW*|MSYS*|CYGWIN*) IS_WINDOWS=1 ;;
  *) IS_WINDOWS=0 ;;
esac

case "$mode" in
  analysis|tcp)
    # On Windows host use .exe; Linux binary is for Docker only.
    if [ "${IS_WINDOWS}" -eq 1 ] && [ -f "${ROOT}/analysis/cloud-sql-proxy.exe" ]; then
      PROXY="${ROOT}/analysis/cloud-sql-proxy.exe"
    else
      PROXY="${ROOT}/analysis/cloud-sql-proxy"
    fi
    ;;
  web|nc|sc|fl)
    if [ "${IS_WINDOWS}" -eq 1 ]; then
      PROXY="${ROOT}/web/cloud-sql-proxy.exe"
    else
      PROXY="${ROOT}/web/cloud-sql-proxy"
      # macOS sun_path limit is 104 chars; repo path + instance name exceeds it.
      SOCKET_DIR="${SHELLCAST_CLOUDSQL_DIR:-/tmp/shellcast-csql}"
      mkdir -p "${SOCKET_DIR}"
      chmod 777 "${SOCKET_DIR}"
    fi
    ;;
  *)
    echo "Usage: $0 [analysis|web]" >&2
    echo "  analysis - TCP port 3306 (analysis)" >&2
    echo "  web      - Unix socket on macOS/Linux; TCP on Windows" >&2
    exit 1
    ;;
esac

if [ ! -f "${PROXY}" ]; then
  echo "Missing ${PROXY}" >&2
  echo "Run: sh cloud-sql-proxy-setup.sh" >&2
  echo "  or: powershell -File cloud-sql-proxy-setup.ps1" >&2
  exit 127
fi

case "$mode" in
  analysis|tcp)
    exec "${PROXY}" --port 3306 "${instance_connection_name}"
    ;;
  web|nc|sc|fl)
    if [ "${IS_WINDOWS}" -eq 1 ]; then
      # Windows has no Cloud SQL Unix sockets; use TCP like analysis.
      exec "${PROXY}" --port 3306 "${instance_connection_name}"
    else
      exec "${PROXY}" --unix-socket "${SOCKET_DIR}" "${instance_connection_name}"
    fi
    ;;
esac
