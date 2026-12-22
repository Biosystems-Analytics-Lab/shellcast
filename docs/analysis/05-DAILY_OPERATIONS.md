# 5. Daily operations (production analysis)

> **Doc 5 of 8** · [← 4. Data prep](04-DATA_PREP_README.md) · [Index](README.md) · [Next: 6. Notifications →](06-NOTIFICATIONS_ANALYSIS.md)

How the **production** morning run works on the analysis host. First-time Docker setup, build, and dry-run commands: [01-GETTING_STARTED.md](01-GETTING_STARTED.md). Code deploy: [07-DEVELOPMENT.md](07-DEVELOPMENT.md).

## What runs each morning

Production expects `SAVE_TO_DB = true` and `ENABLE_NOTIFICATIONS = true` in `analysis_settings.ini` (grower emails still only go to users who opted in).

1. **6:00 AM Eastern** — host task starts Docker Desktop and ensures the `scheduler` container is up ([Host tasks](#host-tasks-why-and-current-times))
2. **6:40 AM Eastern** — container cron starts `docker/run-analysis-job.sh`
3. That script opens the Cloud SQL proxy only while the job runs, then runs `python nc_main.py` → `sc_main.py` → `fl_main.py` → `check_saved.py`
4. Each main script:
   - Runs PQPF (and FL: XMRG + PQPF)
   - Writes today’s probabilities to Cloud SQL
   - Sends grower forecast emails when enabled and users opted in
5. `check_saved.py` emails the developers if any state has no rows for today
6. **7:00 AM Eastern** — host task runs the same saved-data check again (covers a missed 6:40 job)

## Schedule (current setting)

| Piece | Current setting |
|-------|-----------------|
| Analysis job | **6:40 AM Eastern** every day |
| Cron lines (UTC) | `40 11 * * *` in winter (EST, UTC−5 → 11:40Z); `40 10 * * *` in summer (EDT, UTC−4 → 10:40Z). A `date +%z` guard runs only the matching line (`docker/crontab`) |
| Why 6:40 | Finish before ~7 AM grower notifications, on data that is usually already published |
| After the job | Job output is appended to `shellcast-analysis/logs/cron.log`. `docker/cleanup-logs.sh` rotates `cron.log` when it grows past 10 MB |

The scheduler container’s clock is **UTC** so daylight saving does not shift the cron minute. The job itself sets `TZ=America/New_York` for Florida XMRG and similar local-time logic.

### PQPF timing limits (why you cannot pick an arbitrary clock time)

PQPF “rain days” are fixed on **12Z → 12Z** windows (7 AM EST / 8 AM EDT), not on local midnight. ShellCast day 1 is the 24-hour window ending at the next 12Z after the cycle date. The PPP **cycle** is chosen from the **run’s UTC hour** (current hour and the three hours before it).

| If you move the job… | What happens |
|----------------------|--------------|
| **Much earlier** (for example before ~06Z) | The newest useful cycle may not be online yet → “No usable PPP forecast cycle” or incomplete days |
| **Around 6:40 AM Eastern (current)** | Matches when the portal usually has a cycle that covers days 1–3, in time for ~7 AM emails |
| **Much later** | Forecast windows are still the same 12Z buckets; grower emails are just late. Day 3 may already be the short daytime window on some cycles (`PPP_DAY3_SHORT_END`) |

Changing only the crontab without understanding those windows will not redefine “today” for PQPF. Details: [03-STATE_ANALYSIS.md](03-STATE_ANALYSIS.md#pqpf-all-states).

## Host tasks (why and current times)

Cron inside the `scheduler` container can only run if **Docker Desktop is up** and the container is running. The container also cannot notice a morning when the PC was off or Docker never started. Two **Windows Task Scheduler** tasks on the production PC cover that:

| Task | Time (Eastern) | Why |
|------|----------------|-----|
| `ShellCast Docker Start` | 6:00 AM | Start Docker Desktop (and wait until it is ready), then `docker compose up -d scheduler`, so the 6:40 cron is alive |
| `ShellCast Check Saved` | 7:00 AM | Run `check_saved.py` in a one-off container. If the 6:40 job never ran or saved nothing, developers still get an email. Appends to `logs/host_check.log` |

They run only while a user is logged in (Docker Desktop needs a session). If the PC is off or Docker cannot start, neither task can send mail.

**One-time setup (not a daily script).** The block below is Windows `schtasks` commands that *create* those two Task Scheduler entries once on the production PC. They are not run by hand every morning; after they exist, Windows starts them at 6:00 and 7:00. Replace `PATH_TO_REPO` with the absolute path to your clone. Remove with `schtasks /Delete /TN "<name>" /F`.

```text
schtasks /Create /F /TN "ShellCast Docker Start" /SC DAILY /ST 06:00 /TR "cmd /c docker desktop start && cd /d PATH_TO_REPO\analysis && docker compose up -d scheduler"
schtasks /Create /F /TN "ShellCast Check Saved" /SC DAILY /ST 07:00 /TR "cmd /c docker desktop start && cd /d PATH_TO_REPO\analysis && docker compose run --rm -T analysis bash /opt/shellcast/docker/run-check.sh"
```

`cd` into `analysis/` so Compose auto-loads gitignored `docker-compose.override.yml` (Cloud SQL instance name). An explicit `-f ...\docker-compose.yml` alone skips the override and the job fails on the placeholder instance name.

First-time Docker login and credentials mount: [01-GETTING_STARTED.md](01-GETTING_STARTED.md).

## What success looks like

| Check | Where |
|-------|--------|
| Job finished (exit 0) | `shellcast-analysis/logs/cron.log` |
| Today’s PQPF GRIBs present | `shellcast-analysis/data/pqpf/raw/` |
| State logs clean | `analysis/logs/{nc,sc,fl}/info.log` (and `error.log`) |
| DB has today’s probabilities | Each state’s `cmu_probabilities` with `DATE(created) = CURDATE()` |
| Grower emails (production) | Gmail sent folder; `notification_log` where that table exists |
| Developer “nothing saved” alert only if needed | Inbox for `[Developer] EMAIL_RECEIVER`; `logs/host_check.log` |

## Logs to check on a bad morning

| Path | Content |
|------|---------|
| `shellcast-analysis/logs/cron.log` | Full scheduled job output |
| `shellcast-analysis/logs/<state>_problem.txt` | Why that state did not save today, when the run recorded a reason |
| `shellcast-analysis/logs/host_check.log` | 7:00 AM saved-data check |
| `shellcast-analysis/logs/ppp_used.txt` | Written by `pqpf_procs` each PQPF run: cycle and forecast hours used (and skipped cycles) |
| `shellcast-analysis/logs/ppp_f_hours.txt` | Written by `pqpf_procs` while listing the portal: forecast hours online per cycle |
| `analysis/logs/{nc,sc,fl}/info.log` | Per-state informational |
| `analysis/logs/{nc,sc,fl}/error.log` | Per-state errors |



## Related

- [01-GETTING_STARTED.md](01-GETTING_STARTED.md) — setup, build, dry run, start scheduler
- [07-DEVELOPMENT.md](07-DEVELOPMENT.md) — deploying code to production
- [08-TROUBLESHOOTING.md](08-TROUBLESHOOTING.md) — failures
- [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md) — grower and developer email
