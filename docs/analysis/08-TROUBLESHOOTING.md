# 8. Troubleshooting analysis

> **Doc 8 of 8** · [← 7. Development](07-DEVELOPMENT.md) · [Index](README.md)

Common issues when running `shellcast-analysis` locally or on the production **Docker** analysis host.

## Cloud SQL / proxy

| Symptom | Things to check |
|---------|------------------|
| Connection refused on 3306 | Cloud SQL proxy running? `analysis_settings.ini` `HOST`/`PORT` match proxy |
| Access denied | `DB_USER` / `DB_PASS` in `[gcp.mysql]` |
| Wrong data | `DB_NAME` in `[NC]`/`[SC]`/`[FL]` matches intended state |

## PQPF / GRIB

| Symptom | Things to check |
|---------|------------------|
| “No usable PPP forecast cycle found” | The WPC portal (`ftp-wpc.ncep.noaa.gov/prob_precip_portal/co`) is reachable? Newest cycles published yet? See `shellcast-analysis/logs/ppp_f_hours.txt` (what is online per cycle) and `shellcast-analysis/logs/ppp_used.txt` (cycle used or skipped, and why). The developers are emailed |
| A day is missing from the forecast | The chosen cycle had no complete window for that day; the run goes on with the days it has and emails the developers. Check `shellcast-analysis/logs/ppp_used.txt` |
| “All GRB files need to have the same date” | Files from two cycles are in `data/pqpf/raw/`. Delete the folder's files and rerun |
| Data dated before today | The newest cycle on the portal is not from today (UTC); the analysis runs but nothing is saved |
| Test run at any hour | `PPP_TEST_MODE=1` (never saves or emails); `SHELLCAST_DRY_RUN=1` runs the real cycle without saving — see [02-CONFIGURATION.md](02-CONFIGURATION.md) |
| Empty or missing TIFFs | Earlier crop or convert step failed — check `error.log`. A rain threshold with no PPP band (see [03-STATE_ANALYSIS.md](03-STATE_ANALYSIS.md#rain-threshold--ppp-band)) gets no TIFF and its leases get no forecast |
| wgrib2 not found (Florida only) | Used by `xmrg_proc.sh` inside the Docker image. Rebuild/run with that image — see [01-GETTING_STARTED.md](01-GETTING_STARTED.md) |

## Florida-specific

| Symptom | Things to check |
|---------|------------------|
| No TP outputs | XMRG step in `fl_main.py` / `tp_xmrg.py`; `data/tp/` inventory. The developer alert includes the missing file, e.g. `XMRG file not found on NOAA FTP: xmrg1221202612z.grb` |
| Developer alert: no probabilities saved today | The same email now includes `Why:` when the run recorded a reason. See `shellcast-analysis/logs/<state>_problem.txt` and, for Florida, `data/tp/tpxmrg_inventory.json` |
| “Input files missing in …” | The lease shapefile named in `[FL] LEASE_SHP` (`.shp`, `.shx`, `.dbf`) is not in `data/pqpf/fl/inputs/`. Inputs are local files only; copy them there (see [02-CONFIGURATION.md](02-CONFIGURATION.md)) |
| cnvgrib / CDO errors | [01-GETTING_STARTED.md](01-GETTING_STARTED.md) §6 install; [03-STATE_ANALYSIS.md](03-STATE_ANALYSIS.md#xmrg-processing-xmrg_procsh) |

## Database / SAVE_TO_DB

| Symptom | Things to check |
|---------|------------------|
| No rows for today in `cmu_probabilities` | `[*.SaveToDB] SAVE_TO_DB = true` in **production** `analysis_settings.ini` |
| Analysis completes but map stale | Same; or wrong state DB |
| Notification: "No notifications today" | No today's probabilities in DB; procedure `SelectUserLeaseProbsToday` returns empty |

## Email notifications

| Symptom | Things to check |
|---------|------------------|
| Notifications disabled in log | `[STATE.Notification] ENABLE_NOTIFICATIONS = true` |
| Gmail auth error | `gmail-api-token.json` valid; re-run OAuth flow |
| No users after filter | `email_pref = 1` and email set; probabilities meet `prob_pref` |
| Unsubscribe link invalid | `EMAIL_SECRET_KEY` matches between analysis `analysis_settings.ini` and GAE app |
| NC unsubscribe 404 | Deploy `shellcast-web-nc` with `/u/<token>` route |

## Permissions / cron

| Symptom | Things to check |
|---------|------------------|
| Permission denied on `data/` | `chmod` on `shellcast-analysis/data` so the container user can write |
| Scheduler container not running | `docker compose up -d scheduler` from `analysis/` — [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md) |
| Cron silent failure | Redirect output: `>> ~/Desktop/cron.log 2>&1` |

## Python environment

| Symptom | Things to check |
|---------|------------------|
| `No module named pygrib` | Run inside the Docker image (`docker compose run --rm analysis …`); rebuild if the image is old |
| GDAL/rasterio errors | GDAL system libraries; version pins in `requirements.txt` |

## After git pull on production

| Symptom | Things to check |
|---------|------------------|
| Everything broke | Accidentally overwrote `analysis_settings.ini` — restore from backup |
| No DB writes | Pulled repo `analysis_settings.ini` with `SAVE_TO_DB = false` — restore production config |

## Getting help

- Logs: `analysis/logs/{nc,sc,fl}/error.log`
- Issues: [GitHub](https://github.com/Biosystems-Analytics-Lab/shellcast/issues)

## Related

- [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md)
- [02-CONFIGURATION.md](02-CONFIGURATION.md)
- [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md)
