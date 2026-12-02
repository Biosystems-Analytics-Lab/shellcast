# 1. Getting started with ShellCast analysis

> **Doc 1 of 8** · [Index](README.md) · [Next: 2. Configuration →](02-CONFIGURATION.md)

Set up `shellcast-analysis` with **Docker**, then run it once. Daily production (scheduler and host tasks) is covered in [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md).

## What you need

Work through this list in order. Each item has its own section below.

| # | You need | Section |
|---|----------|---------|
| 1 | Docker Desktop (or Docker Engine on Linux) | [1. Install Docker](#1-install-docker) |
| 2 | Google Cloud SDK (`gcloud`) | [2. Install gcloud](#2-install-gcloud) |
| 3 | A clone of this repository | [3. Clone the repository](#3-clone-the-repository) |
| 4 | `analysis_settings.ini` filled in for your machine | [4. Create analysis_settings.ini](#4-create-analysis_settingsini) |
| 5 | Lease shapefiles under `data/pqpf/{nc,sc,fl}/inputs/` | [5. Add input shapefiles](#5-add-input-shapefiles) |
| 6 | Linux Cloud SQL Auth Proxy binary at `analysis/cloud-sql-proxy` | [6. Download the Cloud SQL proxy](#6-download-the-cloud-sql-proxy) |
| 7 | Application Default Credentials from `gcloud` | [7. Log in with gcloud](#7-log-in-with-gcloud) |
| 8 | A built Docker image | [8. Build the image](#8-build-the-image) |
| 9 | One successful dry run | [9. Run a dry test](#9-run-a-dry-test) |
| 10 | Gmail OAuth files (required for production email) | [10. Set up Gmail OAuth](#10-set-up-gmail-oauth) |

Fork, remotes, and pre-commit for contributing code are in the [project setup guide](../../GETTING_STARTED.md) at the repo root.

---

## 1. Install Docker

Install [Docker Desktop](https://docs.docker.com/get-docker/) (Windows or macOS) or Docker Engine (Linux). Confirm:

```bash
docker version
docker compose version
```

**Apple Silicon:** Docker builds a native `linux/arm64` image. In step 6, download the **Linux arm64** proxy, not the macOS binary.

## 2. Install gcloud

Install the [Google Cloud SDK](https://cloud.google.com/sdk/docs/install). Confirm:

```bash
gcloud version
```

You will use it in step 7 for credentials the container mounts.

## 3. Clone the repository

```bash
git clone https://github.com/Biosystems-Analytics-Lab/shellcast.git
cd shellcast/analysis
```

All later commands in this guide assume your current directory is `analysis/` unless noted.

## 4. Create `analysis_settings.ini`

```bash
cd shellcast-analysis
cp analysis_settings.template.ini analysis_settings.ini
```

Edit `analysis_settings.ini` (gitignored). At minimum set:

- `[gcp.mysql]` — `DB_USER`, `DB_PASS`, `HOST` (usually `127.0.0.1`), `PORT` (usually `3306`)
- `[NC]`, `[SC]`, `[FL]` — shapefile names that match the files you add in step 5
- `[*.SaveToDB]` — `SAVE_TO_DB = true` for production; `false` while testing is fine
- `[*.Notification]` — you may leave `ENABLE_NOTIFICATIONS = false` until after the dry run (step 9); turn it on for production after step 10

Full field list: [02-CONFIGURATION.md](02-CONFIGURATION.md).

Return to the compose directory:

```bash
cd ..
```

## 5. Add input shapefiles

Put each state's spatial inputs here (gitignored):

```text
shellcast-analysis/data/pqpf/nc/inputs/
shellcast-analysis/data/pqpf/sc/inputs/
shellcast-analysis/data/pqpf/fl/inputs/
```

File names must match `LEASE_SHP` / `CMU_SHP` in `analysis_settings.ini`. Overview: [04-DATA_PREP_README.md](04-DATA_PREP_README.md). Local inventory (gitignored): [INPUT_DATA_INTERNAL.md](INPUT_DATA_INTERNAL.md).

Florida only checks that the lease shapefile from `[FL] LEASE_SHP` is present. Nothing is downloaded from a bucket.

## 6. Download the Cloud SQL proxy

The container mounts `analysis/cloud-sql-proxy` and runs it **inside Linux**. Download the Linux binary that matches the container architecture (not the Windows or macOS host binary).

| Container architecture | File to download |
|------------------------|------------------|
| `linux/amd64` (typical on Windows / Intel Mac) | `cloud-sql-proxy.linux.amd64` |
| `linux/arm64` (Apple Silicon, native) | `cloud-sql-proxy.linux.arm64` |

From the **repository root** (preferred — downloads the Linux binary for Docker and a host binary when needed):

```bash
sh cloud-sql-proxy-setup.sh
```

On **Windows PowerShell**:

```powershell
.\cloud-sql-proxy-setup.ps1
```

Manual download from `analysis/` (example for amd64, version **v2.22.0**):

```bash
curl -fsSL \
  "https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v2.22.0/cloud-sql-proxy.linux.amd64" \
  -o cloud-sql-proxy
chmod +x cloud-sql-proxy
```

On Apple Silicon Docker, use `linux.arm64` or `.\cloud-sql-proxy-setup.ps1 -DockerArch arm64` / `DOCKER_ARCH=arm64 sh cloud-sql-proxy-setup.sh`.

Set the Cloud SQL instance connection name when you run (do not commit the real value):

```bash
export CLOUD_SQL_INSTANCE_NAME="YOUR_GCP_PROJECT:REGION:YOUR_INSTANCE"
```

`docker/run-with-proxy.sh` reads that env var (placeholder default only).

## 7. Log in with gcloud

On the host (once per machine or when credentials expire):

```bash
gcloud auth application-default login
gcloud config set project YOUR_GCP_PROJECT
```

`docker-compose.yml` mounts that credentials file into the container:

| Host OS | What compose expects |
|---------|----------------------|
| Windows | `${APPDATA}/gcloud/application_default_credentials.json` |
| macOS / Linux | Change the volume to `${HOME}/.config/gcloud/application_default_credentials.json` |

## 8. Build the image

From `analysis/`:

```bash
docker compose build
```

The first build takes a while (climate tools and Python packages). Later rebuilds are faster.

## 9. Run a dry test

Still from `analysis/`. This downloads weather data and runs NC → SC → FL, but does **not** save to the database or send email:

```bash
docker compose run --rm -e SHELLCAST_DRY_RUN=1 analysis \
  bash /opt/shellcast/docker/run-analysis-job.sh
```

Useful alternatives:

```bash
# Interactive shell (working dir: /opt/shellcast/shellcast-analysis)
docker compose run --rm analysis

# One state, with Cloud SQL open only while it runs (saves if SAVE_TO_DB is true)
docker compose run --rm analysis \
  bash /opt/shellcast/docker/run-with-proxy.sh python nc_main.py
```

Host paths `shellcast-analysis/analysis_settings.ini`, `data/`, and `logs/` are the same files the container uses.

**Success looks like**

- The command exits 0
- `shellcast-analysis/logs/{nc,sc,fl}/info.log` has no hard errors
- `shellcast-analysis/logs/ppp_used.txt` shows which PPP cycle was used
- For a non-dry run with `SAVE_TO_DB = true`: today's rows in each state's `cmu_probabilities` table

## 10. Set up Gmail OAuth

**Required for production.** Grower forecast emails and developer alerts both use the Gmail API and the same OAuth files. You may finish steps 1–9 (including a dry run) first, then complete this section before enabling the daily scheduler.

| Who | When the mail is sent |
|-----|------------------------|
| **Growers (users)** | Forecast emails when `ENABLE_NOTIFICATIONS = true` and the user opted in |
| **Developers** | Alerts when analysis fails or data is not saved (`[Developer] EMAIL_RECEIVER`) |

### 10.1 OAuth client JSON

1. In [Google Cloud Console](https://console.cloud.google.com/) for your GCP project, enable **Gmail API**.
2. Configure the OAuth consent screen.
3. Create an OAuth client ID of type **Desktop app** and download the JSON.
4. Save it as `shellcast-analysis/gmail-api-desktop-credentials.json` (do not commit).

Walkthrough: [Create credentials (desktop app)](https://developers.google.com/workspace/guides/create-credentials#desktop-app).

### 10.2 Point settings at the Gmail files

In `analysis_settings.ini`:

```ini
[Notification]
GMAIL_API_CREDENTIAL_FILE = gmail-api-desktop-credentials.json
GMAIL_API_TOKEN_FILE = gmail-api-token.json
EMAIL_SENDER = your-sender@example.com
```

Set `ENABLE_NOTIFICATIONS = true` for the states that should email users.

### 10.3 First browser sign-in

`gmail-api-token.json` is created the first time analysis completes OAuth. Run a path that sends mail (for example after data is in the DB), sign in as `EMAIL_SENDER` in the browser, and approve access. Later runs refresh the token without a browser.

**Re-authenticate:** delete `gmail-api-token.json` and sign in again.

### 10.4 Unsubscribe signing key

Each `[NC.Notification]` / `[SC.Notification]` / `[FL.Notification]` needs an `EMAIL_SECRET_KEY` that matches that state's web app. Generate one:

```bash
docker compose run --rm analysis python src/generate_secret_key.py
```

Details: [06-NOTIFICATIONS_ANALYSIS.md](06-NOTIFICATIONS_ANALYSIS.md).

## After setup: daily schedule

When the dry test works, Gmail OAuth is done (step 10), and you are ready for production mornings:

```bash
docker compose up -d scheduler
docker compose logs -f scheduler
```

Cron inside the container runs at **6:40 AM Eastern**. On Windows, host tasks start Docker at 6:00 AM and check that data was saved at 7:00 AM. Full checklist: [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md).

## Next steps

- [02-CONFIGURATION.md](02-CONFIGURATION.md) — every `analysis_settings.ini` section
- [03-STATE_ANALYSIS.md](03-STATE_ANALYSIS.md) — NC vs SC vs FL analysis
- [05-DAILY_OPERATIONS.md](05-DAILY_OPERATIONS.md) — scheduler, host tasks, logs
- [08-TROUBLESHOOTING.md](08-TROUBLESHOOTING.md) — common failures
