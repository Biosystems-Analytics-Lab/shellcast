#!/bin/sh
# Download Cloud SQL Auth Proxy binaries for local development.
#
# Analysis Docker mounts analysis/cloud-sql-proxy and runs it *inside Linux*,
# so that file must always be a Linux binary (even on a Windows/macOS host).
#
# Web local dev uses a host-native binary under web/ (Unix socket on
# macOS/Linux; .exe + TCP on Windows — see docs/web/01-GETTING_STARTED.md).
#
# Usage (repo root):
#   sh cloud-sql-proxy-setup.sh
# Windows PowerShell alternative: .\cloud-sql-proxy-setup.ps1

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

PROXY_VERSION="v2.22.0"
BASE_URL="https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/${PROXY_VERSION}"

OS="$(uname -s 2>/dev/null || echo unknown)"
ARCH="$(uname -m 2>/dev/null || echo unknown)"

# Git Bash / MSYS / Cygwin on Windows
case "${OS}" in
  MINGW*|MSYS*|CYGWIN*) IS_WINDOWS=1 ;;
  *) IS_WINDOWS=0 ;;
esac

# Linux binary for the analysis container (override with DOCKER_ARCH=amd64|arm64)
DOCKER_ARCH="${DOCKER_ARCH:-}"
if [ -z "${DOCKER_ARCH}" ]; then
  case "${OS}-${ARCH}" in
    Darwin-arm64|Linux-aarch64) DOCKER_ARCH=arm64 ;;
    *) DOCKER_ARCH=amd64 ;;
  esac
fi

case "${DOCKER_ARCH}" in
  amd64|arm64) ;;
  *)
    echo "DOCKER_ARCH must be amd64 or arm64 (got: ${DOCKER_ARCH})" >&2
    exit 1
    ;;
esac

ANALYSIS_LINUX_BIN="cloud-sql-proxy.linux.${DOCKER_ARCH}"

# Host-native binary for web (and optional Windows host TCP)
if [ "${IS_WINDOWS}" -eq 1 ]; then
  case "${ARCH}" in
    x86_64|amd64) HOST_WEB_BIN="cloud-sql-proxy.windows.amd64.exe" ;;
    aarch64|arm64) HOST_WEB_BIN="cloud-sql-proxy.windows.arm64.exe" ;;
    *)
      echo "Unsupported Windows arch: ${ARCH}" >&2
      exit 1
      ;;
  esac
  WEB_DEST="${ROOT}/web/cloud-sql-proxy.exe"
  HOST_ANALYSIS_DEST="${ROOT}/analysis/cloud-sql-proxy.exe"
else
  case "${OS}-${ARCH}" in
    Darwin-arm64) HOST_WEB_BIN="cloud-sql-proxy.darwin.arm64" ;;
    Darwin-x86_64) HOST_WEB_BIN="cloud-sql-proxy.darwin.amd64" ;;
    Linux-x86_64) HOST_WEB_BIN="cloud-sql-proxy.linux.amd64" ;;
    Linux-aarch64) HOST_WEB_BIN="cloud-sql-proxy.linux.arm64" ;;
    *)
      echo "Unsupported platform: ${OS} ${ARCH}" >&2
      echo "On Windows use Git Bash, or run: powershell -File cloud-sql-proxy-setup.ps1" >&2
      echo "See https://github.com/GoogleCloudPlatform/cloud-sql-proxy/releases" >&2
      exit 1
      ;;
  esac
  WEB_DEST="${ROOT}/web/cloud-sql-proxy"
  HOST_ANALYSIS_DEST=""
fi

download_proxy() {
  src_name="$1"
  dest="$2"
  echo "Downloading ${src_name} -> ${dest}"
  curl -fsSL "${BASE_URL}/${src_name}" -o "${dest}"
  chmod +x "${dest}" 2>/dev/null || true
}

# Always: Linux binary for Docker-mounted analysis proxy
download_proxy "${ANALYSIS_LINUX_BIN}" "${ROOT}/analysis/cloud-sql-proxy"

# Host web binary
download_proxy "${HOST_WEB_BIN}" "${WEB_DEST}"

# On Windows also keep a host .exe next to the Linux analysis binary (optional TCP outside Docker)
if [ -n "${HOST_ANALYSIS_DEST}" ]; then
  download_proxy "${HOST_WEB_BIN}" "${HOST_ANALYSIS_DEST}"
fi

# Web Unix socket dir (macOS/Linux only; Windows web should use TCP)
if [ "${IS_WINDOWS}" -eq 0 ]; then
  mkdir -p /tmp/shellcast-csql
  chmod 777 /tmp/shellcast-csql
fi

echo ""
echo "Done."
echo "  Analysis (Docker / Linux): ${ROOT}/analysis/cloud-sql-proxy  (${ANALYSIS_LINUX_BIN})"
if [ -n "${HOST_ANALYSIS_DEST}" ]; then
  echo "  Analysis (Windows host):   ${HOST_ANALYSIS_DEST}"
fi
echo "  Web (this host):           ${WEB_DEST}"
if [ "${IS_WINDOWS}" -eq 1 ]; then
  echo "  Note: Windows web local DB should use TCP (SQLALCHEMY_DATABASE_URI or DB_HOST/PORT),"
  echo "        not Unix sockets. Analysis Docker uses the Linux binary above."
else
  echo "  Web socket dir: /tmp/shellcast-csql/  (DB_UNIX_SOCKET_PATH_PREFIX in .env)"
fi
