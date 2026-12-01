#!/bin/bash
# The check started from the host (Windows Task Scheduler, 7 AM Eastern): emails the
# developers when a state has nothing saved in the database today, for example when
# the scheduled job never started. See docs/analysis/05-DAILY_OPERATIONS.md.
# Dry run (no email): docker compose run --rm -e SHELLCAST_DRY_RUN=1 analysis bash /opt/shellcast/docker/run-check.sh
set -u

cd /opt/shellcast/shellcast-analysis || exit 1
mkdir -p logs

{
  echo "$(date -u '+%Y-%m-%d %H:%M:%S') UTC  Check start (dry run: ${SHELLCAST_DRY_RUN:-off})"
  bash /opt/shellcast/docker/run-with-proxy.sh python check_saved.py
  code=$?
  echo "$(date -u '+%Y-%m-%d %H:%M:%S') UTC  Check finished (exit code ${code})"
  exit "${code}"
} 2>&1 | tee -a logs/host_check.log

exit "${PIPESTATUS[0]}"
