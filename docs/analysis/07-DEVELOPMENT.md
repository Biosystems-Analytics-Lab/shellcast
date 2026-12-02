# 7. Development and deployment

> **Doc 7 of 8** · [← 6. Notifications](06-NOTIFICATIONS_ANALYSIS.md) · [Index](README.md) · [Next: 8. Troubleshooting →](08-TROUBLESHOOTING.md)

How to change `shellcast-analysis` code safely and update the production analysis server.

## Repository workflow

Source code lives on [GitHub](https://github.com/Biosystems-Analytics-Lab/shellcast). Clone, commit, and pre-commit setup: [GETTING_STARTED.md](../../GETTING_STARTED.md).

## Where to change common behavior

| Goal | Location |
|------|----------|
| PQPF download / GRIB processing | `src/pqpf_procs.py`, `src/utils.py` |
| NC geospatial logic | `src/nc_pqpf/nc_pqpf.py` |
| SC zonal stats | `src/sc_pqpf/sc_pqpf.py` |
| FL seasons / accumulation | `src/fl_pqpf/fl_pqpf.py`, `src/fl_pqpf/tp_xmrg.py` |
| Email content / filtering | `src/notifications.py` |
| Notification config / URLs / secrets | `src/management.py`, `analysis_settings.ini` |
| DB connection strings | `src/utils.py` (`get_connection_string`) |
| Cron order / states run | `analysis/docker/run-analysis-job.sh` (and `docker/crontab`) |
| Shapefile names / bounds | `analysis_settings.ini` `[NC]` / `[SC]` / `[FL]` |

## Local development tips

- Prefer **Docker** (`docker compose` from `analysis/`) so GDAL/CDO/wgrib match production — see [01-GETTING_STARTED.md](01-GETTING_STARTED.md).
- Use `SAVE_TO_DB = false` in `analysis_settings.ini` to avoid writing test data to production databases.
- Run **one state** at a time, e.g. `docker compose run --rm analysis bash /opt/shellcast/docker/run-with-proxy.sh python nc_main.py`
- Logs: `shellcast-analysis/logs/` (cron) and state logs under the analysis data/log mounts
- Tests: `analysis/shellcast-analysis/run_tests.py`, `src/tests/test_email_notification.py`

## Deploying to the production analysis host

Production runs the **same git checkout** under Docker (`analysis/docker-compose.yml` + scheduler). There is no separate `Downloads/analysis` tree.

### 1. Backup local secrets (optional but wise)

Copy aside (do not commit): `analysis_settings.ini`, `gmail-api-token.json`, and any credential JSON files.

### 2. Pull code

```bash
cd /path/to/shellcast   # git root on the analysis host
git pull
```

Rebuild if the `Dockerfile` or system packages changed:

```bash
cd analysis
docker compose build
```

### 3. Do not overwrite (gitignored)

| File | Why |
|------|-----|
| `analysis_settings.ini` | Production `SAVE_TO_DB`, DB passwords, keys |
| `gmail-api-*.json` | Auth |
| `data/` | GRIB cache and shapefiles |
| `analysis/cloud-sql-proxy` | Linux proxy binary mounted into Docker |

`git pull` does not change gitignored files. Avoid `rsync` of the whole tree onto production over those files.

### 4. Restart scheduler if needed

```bash
cd analysis
docker compose up -d scheduler
```

### 5. Deploy web if notifications changed

If `notifications.py` or unsubscribe behavior changed, deploy the relevant **shellcast-web-{nc,sc,fl}** apps so `/u/<token>` and `EMAIL_SECRET_KEY` stay aligned. See [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md).

### 6. Smoke test

From `analysis/`:

```bash
docker compose run --rm -e SHELLCAST_DRY_RUN=1 analysis \
  bash /opt/shellcast/docker/run-analysis-job.sh
# or one state (saves if SAVE_TO_DB is true):
docker compose run --rm analysis \
  bash /opt/shellcast/docker/run-with-proxy.sh python nc_main.py
```

Check logs and DB before the next scheduled run.

## Changing notification rules

- **Recipients:** `filter_users_by_preferences()` and `user_wants_email_notifications()` in `notifications.py`
- **Email body:** `NotificationEmailContentGenerator` in same file
- **Unsubscribe:** `_generate_unsubscribe_link()` (analysis) + web `one_click_unsubscribe` (each state)

Update `src/tests/test_email_notification.py` when filter logic changes.

## Changing database schema

SQL reference scripts: `analysis/shellcast-analysis/db_scripts/`. Apply changes to Cloud SQL deliberately; update stored procedures if notification queries change. See [DATABASE.md](../DATABASE.md) and [DATABASE_STORED_PROCEDURES.md](../DATABASE_STORED_PROCEDURES.md) (which procedures are used, unused, and state-specific).

## Related

- [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md)
- [01-GETTING_STARTED.md](01-GETTING_STARTED.md)
- [08-TROUBLESHOOTING.md](08-TROUBLESHOOTING.md)
