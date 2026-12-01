#!/bin/bash
# The scheduled job (started by cron, or by hand): NC, SC and FL with the Cloud SQL proxy
# open only while it runs. Same flow as analysis_run.sh.
#
# This SAVES to Cloud SQL (and emails the developers on failures). For a dry run that saves
# nothing and sends no emails, set SHELLCAST_DRY_RUN=1, e.g. by hand:
#   docker compose run --rm -e SHELLCAST_DRY_RUN=1 analysis bash /opt/shellcast/docker/run-analysis-job.sh
#
# By hand (any time of day, test windows; test mode is always a dry run):
#   docker compose run --rm -e PPP_TEST_MODE=1 analysis bash /opt/shellcast/docker/run-analysis-job.sh
set -u

# cron starts with an empty environment: load the container's (written at startup).
if [[ -f /etc/shellcast-env ]]; then
  # shellcheck disable=SC1091
  source /etc/shellcast-env
fi

export TZ=America/New_York

cd /opt/shellcast/shellcast-analysis || exit 1
mkdir -p logs

echo "$(date -u '+%Y-%m-%d %H:%M:%S') UTC  Scheduled run start (dry run: ${SHELLCAST_DRY_RUN:-off}, test mode: ${PPP_TEST_MODE:-off})"
bash /opt/shellcast/docker/run-with-proxy.sh bash -c \
  'rc=0; codes=""
   for s in NC SC FL; do
     python "${s,,}_main.py"; c=$?
     [ "$c" -ne 0 ] && rc=1
     codes="$codes $s=$c"
   done
   # Emails the developers when a state has nothing saved today, for any reason
   python check_saved.py $codes || rc=1
   exit $rc'
code=$?
echo "$(date -u '+%Y-%m-%d %H:%M:%S') UTC  Scheduled run finished (exit code ${code})"

# Housekeeping after the job (cron.log rotation). Never changes the job's exit code.
bash /opt/shellcast/docker/cleanup-logs.sh || true

exit "${code}"
