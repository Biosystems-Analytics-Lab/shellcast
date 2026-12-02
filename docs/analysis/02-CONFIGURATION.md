# 2. Analysis configuration

> **Doc 2 of 8** · [← 1. Getting started](01-GETTING_STARTED.md) · [Index](README.md) · [Next: 3. State analysis →](03-STATE_ANALYSIS.md)

ShellCast analysis (Docker) needs one local settings file, **`analysis_settings.ini`**: databases, shapefile names, and notification flags.

Cloud SQL proxy path, instance name, and cron schedule live in `analysis/docker/` (`run-with-proxy.sh`, `crontab`), not in a host shell path file. `analysis_paths.sh` is unused by the Docker workflow.

The runtime settings file is **gitignored**. Copy from the tracked template:

```bash
cp analysis_settings.template.ini analysis_settings.ini
```

## Files on each machine

| File | In Git? | Purpose |
|------|---------|---------|
| `analysis_settings.template.ini` | Yes | Template for Python settings |
| `analysis_settings.ini` | **No** | Runtime Python settings |
| `gmail-api-desktop-credentials.json` | **No** | Gmail OAuth client |
| `gmail-api-token.json` | **No** | Gmail OAuth token |
| `data/` | **No** | GRIB, inputs, outputs |
| `analysis/cloud-sql-proxy` | **No** | Linux Cloud SQL proxy binary mounted into Docker |

## analysis_settings.ini sections

### `[NC]`, `[SC]`, `[FL]`

Per-state PQPF settings:

- `DB_NAME` — MySQL database name for that state
- `LEASE_SHP`, `CMU_SHP` (NC) — shapefile names under `data/pqpf/{state}/inputs/`
- Column names for lease ID, CMU, rain thresholds
- `LON_WE`, `LAT_SN` — longitude and latitude bounds used to crop the PQPF files (e.g. `-79:-75`, `33:37`)
- `THRESHOLD` — SC rain threshold for zonal stats

### `[gcp.mysql]`

Cloud SQL credentials (via proxy):

```ini
DB_USER = ...
DB_PASS = ...
HOST = 127.0.0.1
PORT = 3306
```

### Spatial inputs (all states)

Spatial inputs are **local files** under `data/pqpf/{nc,sc,fl}/inputs/`. Nothing is downloaded from Google Cloud Storage. Before the Florida PQPF run, `get_input_files()` in `pqpf_procs.py` only checks that the lease shapefile named in `[FL] LEASE_SHP` (`.shp`, `.shx`, `.dbf`) is there; if not, it emails the developers and stops the run. Update the shapefiles manually when organizations publish new boundaries.

See [04-DATA_PREP_README.md](04-DATA_PREP_README.md) for spatial prep overview; file names and layout are in local [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md) (gitignored).

### `[Notification]`

Shared email settings:

| Key | Purpose |
|-----|---------|
| `GMAIL_API_CREDENTIAL_FILE` | OAuth client JSON filename (in `shellcast-analysis/`) |
| `GMAIL_API_TOKEN_FILE` | Saved token after first Gmail auth |
| `DB_STORED_PROCEDURE` | Usually `SelectUserLeaseProbsToday` (see [DATABASE_STORED_PROCEDURES.md](../DATABASE_STORED_PROCEDURES.md)) |
| `EMAIL_SENDER` | From address for Gmail API sends |
| `EMAIL_SECRET_KEY` | Fallback signing key for unsubscribe tokens |

### `[NC.Notification]`, `[SC.Notification]`, `[FL.Notification]`

| Key | Purpose |
|-----|---------|
| `ENABLE_NOTIFICATIONS` | `true` / `false` — run email after PQPF |
| `EMAIL_SECRET_KEY` | Per-state key; must match that state's GAE `EMAIL_SECRET_KEY` for unsubscribe links |

Read by `NotificationConfig` in `src/management.py`.

### `[Developer]`

| Key | Purpose |
|-----|---------|
| `EMAIL_RECEIVER` | Comma-separated dev addresses. They get the alert emails of all three states despite the section name (see [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md#developer-alert-emails)) |

### `[NC.SaveToDB]`, `[SC.SaveToDB]`, `[FL.SaveToDB]`

| Key | Purpose |
|-----|---------|
| `SAVE_TO_DB` | `true` — write today's probabilities to Cloud SQL |

**Production must use `true`.** If `false`, stored procedure returns no users for notifications and the public map has no new forecast.

## Environment variables

**PPP** = NOAA Weather Prediction Center **Probabilistic Precipitation Portal**, the HTTPS source of the PQPF GRIB2 files.

| Variable | Used for |
|----------|----------|
| `EMAIL_SECRET_KEY` | Overrides config file secret for token signing (optional) |
| `SHELLCAST_DRY_RUN` | `1`/`true`/`yes`/`on`: run the whole analysis but do not save to the database or send any email |
| `PPP_TEST_MODE` | Same switches as above, and use the newest PPP cycle and its earliest 24-hour windows (any time of day; results are not meaningful) |
| `PPP_CYCLE` | `YYYYMMDDHH`: use this PPP forecast cycle instead of the current one (reruns) |

### `[Web]`

Base URLs for unsubscribe links (`NotificationConfig.web_base_url`):

| Key | Purpose |
|-----|---------|
| `WEB_URL_NC` | NC app base URL (no trailing slash) |
| `WEB_URL_SC` | SC app base URL |
| `WEB_URL_FL` | FL app base URL |

## Related

- [01-GETTING_STARTED.md](01-GETTING_STARTED.md)
- [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md)
- [DATABASE.md](../DATABASE.md)
