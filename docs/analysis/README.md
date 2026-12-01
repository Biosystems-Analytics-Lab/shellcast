# ShellCast analysis documentation

Documentation for **daily forecast analysis** (`analysis/shellcast-analysis`) and how it connects to the database and web apps.

Files in this folder are **numbered** (`01-` … `09-`) so you can read them in order. **README.md** (this file) is the index and is not numbered. Operators may also keep a gitignored [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md) (shapefile inventory; not part of the `01`–`09` series).

## Reading order

| # | Document | Purpose |
|---|----------|---------|
| — | **README.md** (this file) | Index, system overview, layout |
| 1 | [01-GETTING_STARTED.md](01-GETTING_STARTED.md) | First successful run on your machine |
| 2 | [02-CONFIGURATION.md](02-CONFIGURATION.md) | `analysis_settings.ini`, `analysis_paths.sh`, secrets |
| 3 | [03-STATE_GUIDES.md](03-STATE_GUIDES.md) | NC vs SC vs FL behavior; **GIS flowcharts** |
| 4 | [04-DATA_PREP_README.md](04-DATA_PREP_README.md) | Spatial input prep overview (all states; FL ArcPy scripts) |
| 5 | [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md) | Production Docker scheduler and host tasks |
| 6 | [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md) | Gmail emails from analysis; web unsubscribe |
| 7 | [07-DEVELOPMENT.md](07-DEVELOPMENT.md) | Changing code and deploying to production |
| 8 | [08-TROUBLESHOOTING.md](08-TROUBLESHOOTING.md) | Common failures |
| 9 | [09-ANALYSIS.md](09-ANALYSIS.md) | Background, PQPF/XMRG specs, GIS processing (Florida XMRG pipeline) |

**Input datasets:** public overview is [04-DATA_PREP_README.md](04-DATA_PREP_README.md). File lists and schemas are in local [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md) (gitignored).

## Who should read what

| Audience | Start here |
|----------|------------|
| New developer / researcher | [01-GETTING_STARTED.md](01-GETTING_STARTED.md) |
| Person running the daily Docker schedule | [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md) |
| Changing code or deploying to production | [07-DEVELOPMENT.md](07-DEVELOPMENT.md) |
| Email alerts from the analysis server | [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md) |
| `analysis_settings.ini` / `analysis_paths.sh` / secrets | [02-CONFIGURATION.md](02-CONFIGURATION.md) |
| NC vs SC vs FL behavior | [03-STATE_GUIDES.md](03-STATE_GUIDES.md) |
| Something failed | [08-TROUBLESHOOTING.md](08-TROUBLESHOOTING.md) |
| Deep background, PQPF/XMRG specs, GIS processing | [09-ANALYSIS.md](09-ANALYSIS.md) |
| Spatial input prep (all states; FL ArcPy scripts) | [04-DATA_PREP_README.md](04-DATA_PREP_README.md) |
| Shapefile inventory / schemas (local, gitignored) | [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md) |

## System overview

```mermaid
flowchart TB
  subgraph daily ["Daily Docker scheduler - analysis/"]
    AR[run-analysis-job.sh]
    NC[nc_main.py]
    SC[sc_main.py]
    FL[fl_main.py]
    CHK[check_saved.py]
    AR --> NC --> SC --> FL --> CHK
  end

  subgraph inputs ["Inputs"]
    NOAA[PQPF GRIB - NOAA WPC PPP portal]
    XMRG[XMRG rainfall - FL only]
    SHP[Local shapefiles]
  end

  subgraph outputs ["Outputs"]
    SQL[(Cloud SQL per state)]
    GMAIL[Gmail - user emails]
  end

  subgraph web ["Web apps - unsubscribe only"]
    WEB["/u/token on NC SC FL GAE"]
  end

  NOAA --> NC & SC & FL
  XMRG --> FL
  SHP --> NC & SC & FL
  NC & SC & FL --> SQL
  FL --> GMAIL
  NC --> GMAIL
  SC --> GMAIL
  GMAIL --> WEB
```

**Email is sent from the analysis machine** (Gmail API). **One-click unsubscribe** is handled by each state's web app (`/u/<token>`), not by analysis code.

## Repository layout

```
analysis/
  Dockerfile / docker-compose.yml
  docker/                   # crontab, run-analysis-job.sh, run-with-proxy.sh, …
  requirements.txt          # Python deps installed in the image
  shellcast-analysis/
    analysis_settings.template.ini  # Copy to analysis_settings.ini (gitignored)
    nc_main.py / sc_main.py / fl_main.py
    check_saved.py          # Post-run DB check (scheduler + host task)
    setup_logging.py
    src/
      pqpf_procs.py         # Shared PQPF steps
      utils.py
      management.py         # DirectoryConfig, NotificationConfig
      notifications.py      # Email send + filtering
      nc_pqpf/ sc_pqpf/ fl_pqpf/
    data/                   # gitignored: GRIB, inputs, outputs
    logs/                   # gitignored: cron.log, state logs, ppp_*.txt
```

## Related docs outside this folder

- [DATABASE.md](../DATABASE.md) — Cloud SQL setup and tables
- [web/README.md](../web/README.md) — web apps (`01-` … `07-`); SMS (Bandwidth), unsubscribe
- [GETTING_STARTED.md](../../GETTING_STARTED.md) — Fork or clone, pre-commit, run locally
- [README.md](../../README.md) — Project overview and architecture
