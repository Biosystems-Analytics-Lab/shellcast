#!/bin/bash
# Log cleanup (run at the end of run-analysis-job.sh, so once a day):
#   1) prefetch_*.log: delete after KEEP_DAYS days (default 30)
#   2) cron.log: when larger than MAX_BYTES (default 10 MB), rotate it and keep KEEP_COPIES
#      old copies (cron.log.1 is the newest). Every cron job reopens cron.log with ">>", so
#      renaming it between jobs is safe.
# The Python logs (logs/<state>/info.log, error.log) rotate by size inside Python already.
# Scheduled job output goes only to cron.log (no per-run scheduled_*.log copy).
set -u

KEEP_DAYS="${KEEP_DAYS:-30}"
MAX_BYTES="${MAX_BYTES:-10485760}"
KEEP_COPIES="${KEEP_COPIES:-3}"

LOG_DIR="${LOG_DIR:-/opt/shellcast/shellcast-analysis/logs}"
cd "${LOG_DIR}" || exit 0

find . -maxdepth 1 -type f -name 'prefetch_*.log' \
  -mtime +"${KEEP_DAYS}" -print -delete | sed 's/^/Deleted old log: /'

if [[ -f cron.log ]]; then
  size=$(stat -c %s cron.log 2>/dev/null || echo 0)
  if (( size > MAX_BYTES )); then
    rm -f "cron.log.${KEEP_COPIES}"
    for (( i = KEEP_COPIES - 1; i >= 1; i-- )); do
      [[ -f "cron.log.${i}" ]] && mv "cron.log.${i}" "cron.log.$((i + 1))"
    done
    mv cron.log cron.log.1
    : > cron.log
    echo "Rotated cron.log (${size} bytes)"
  fi
fi
