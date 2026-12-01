#!/bin/bash
# Entry point of the "scheduler" service: install the crontab and run cron in the foreground.
# cron jobs start with an almost empty environment, so save this container's environment
# (credentials path, PATH to the Python venv, PROJ_DATA, ...) for the job to load.
set -eu

export -p > /etc/shellcast-env
chmod 600 /etc/shellcast-env

mkdir -p /opt/shellcast/shellcast-analysis/logs
crontab /opt/shellcast/docker/crontab

echo "Scheduler started: $(date -u '+%Y-%m-%d %H:%M:%S') UTC"
echo "Installed crontab:"
crontab -l

exec cron -f
