#!/bin/bash
# Make the Florida shell script executable when the analysis tree is a
# Windows bind mount (the executable bit often does not survive the mount).
script="/opt/shellcast/shellcast-analysis/src/fl_pqpf/xmrg_proc.sh"
if [[ -f "${script}" ]]; then
  chmod +x "${script}" || true
fi
exec "$@"
