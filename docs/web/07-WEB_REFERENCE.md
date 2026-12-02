# 7. Web reference (detailed guide)

> **Doc 7 of 7** · [← 6. Troubleshooting](06-TROUBLESHOOTING.md) · [Index](README.md)

Long-form reference carried forward from the original `WEB.md`. For day-to-day work, prefer the numbered guides [01](01-GETTING_STARTED.md)–[06](06-TROUBLESHOOTING.md), [05-DEVELOPMENT.md](05-DEVELOPMENT.md) (and [subsections](05-development/)), and [README.md](README.md).

ShellCast was initially developed for North Carolina and later expanded to South Carolina and Florida. The web application was duplicated for SC and FL and modified accordingly. For scalability, separating APIs from front-end web components may be considered in the future — see [05-development/TODOs.md](05-development/TODOs.md).

Local web setup assumes **macOS or Linux** (Unix socket paths). Windows can work with adjusted paths; see [01-GETTING_STARTED.md](01-GETTING_STARTED.md).

## Table of Contents

1. [Code Structure](#1-code-structure)
2. [Notable Technologies Used](#2-notable-technologies-and-services-used)
3. [General Notes](#3-general-notes)
4. [Development Environment Setup](#4-development-environment-setup)
5. [Common Development Tasks](#5-common-development-tasks)
6. [Frontend notes](#6-frontend-notes)
7. [Contact Information](#7-contact-information)

## 1. Code Structure

Each state app lives under `web/shellcast-web-{nc,sc,fl}/`:

- `main.py` — Flask application factory and local entrypoint
- `app.yaml` / `app.yaml.template` — **production** App Engine config (`app.yaml` is gitignored; copy from the template)
- `env.template` / `.env` — **local development** config (`.env` is gitignored; copy from the template)
- `cron.yaml` — App Engine cron jobs
- `.gcloudignore` — files excluded from GAE deploy uploads
- `requirements.txt` — app dependencies
- `package.json` — OpenLayers build (NC; artifacts copied to SC/FL) — see [01-GETTING_STARTED.md](01-GETTING_STARTED.md) §5
- **templates/** — Jinja templates (`.html`) for each page
- **static/** — CSS, JS, images, GeoJSON, and built OpenLayers assets
- **models/** — SQLAlchemy ORM models
- **routes/** — Flask blueprints / route modules

There is **no** `config.py` / `config-template.py`. Settings come from environment variables loaded from `.env` locally or from `app.yaml` `env_variables` on GAE. There is currently **no** checked-in web unit-test suite (see [05-development/TODOs.md](05-development/TODOs.md)).

## 2. Notable Technologies and Services Used

- [Flask](https://flask.palletsprojects.com/) — backend web framework
- [SQLAlchemy](https://www.sqlalchemy.org/) — ORM / database access
- [Jinja](https://jinja.palletsprojects.com/) — HTML templates
- [Python 3](https://www.python.org/) — App Engine standard runtime (match a [supported version](https://cloud.google.com/appengine/docs/standard/python3/runtime))
- [OpenLayers](https://openlayers.org/) **9.2.4** (`ol` npm package) — map library; built into `static/lib/ol.js` and `ol.css` via `npm run build` in `shellcast-web-nc` — see [01-GETTING_STARTED.md](01-GETTING_STARTED.md) §5
- [git](https://git-scm.com/) — version control
- [Google App Engine](https://cloud.google.com/appengine) — hosts the three state web services
- [Google Cloud SQL](https://cloud.google.com/sql) — MySQL 8.0 for persistent data
- [Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/mysql/sql-proxy) — local DB access (web uses Unix socket; analysis uses a separate path — see below)
- [Firebase](https://firebase.google.com/) — Authentication (Admin SDK + client UI)

## 3. General Notes

- The GitHub repository and App Engine are **not** auto-synced. Deploy explicitly with `gcloud app deploy` — see [04-DEPLOY_GAE.md](04-DEPLOY_GAE.md) and [§5.3](#53-deploy-the-app-to-google-app-engine).
- Source code: [https://github.com/Biosystems-Analytics-Lab/shellcast](https://github.com/Biosystems-Analytics-Lab/shellcast). Clone / pre-commit / push: [GETTING_STARTED.md](../../GETTING_STARTED.md).

## 4. Development Environment Setup

Prefer the short path in [01-GETTING_STARTED.md](01-GETTING_STARTED.md). The sections below expand the same workflow.

### 4.1 Clone the GitHub repository

```bash
git clone https://github.com/Biosystems-Analytics-Lab/shellcast.git
```

Keep the clone path reasonably short if you rely on Unix sockets (macOS socket path length limits). Current web proxy sockets use `/tmp/shellcast-csql/` to avoid long repo paths.

### 4.2 Setup Python virtual environment

Web apps still run in a **Python virtual environment** (not Docker). One shared venv under `web/` covers NC/SC/FL:

```bash
cd web
python3 -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install --upgrade pip
pip install -r shellcast-web-nc/requirements.txt
```

`python-dotenv` is required so `.env` loads at startup.

### 4.3 Install and initialize Google Cloud SDK

Install and initialize the [Google Cloud SDK](https://cloud.google.com/sdk/docs/quickstart) (`gcloud`). Optional for local run; required for deploy.

### 4.4 Database access (Cloud SQL)

You do **not** need a local MySQL server for normal web development. The apps talk to **Google Cloud SQL** through the Auth Proxy.

A local MySQL client is optional (for ad-hoc SQL). Install from [MySQL Community downloads](https://dev.mysql.com/downloads/mysql/) only if you want it.

### 4.5 Cloud SQL Auth Proxy (web vs analysis)

| Context | How DB is reached |
|---------|-------------------|
| **Web local** (venv) | Unix socket via `web/cloud-sql-proxy` → `/tmp/shellcast-csql/` |
| **Web on GAE** | Platform-mounted socket at `/cloudsql/` (no local proxy) |
| **Analysis** | Separate binary / Docker workflow, typically **TCP** — see [docs/analysis/01-GETTING_STARTED.md](../analysis/01-GETTING_STARTED.md) and [docs/analysis/05-DAILY_OPERATIONS.md](../analysis/05-DAILY_OPERATIONS.md) |

#### 4.5.1 One-time setup (repo root)

```bash
sh cloud-sql-proxy-setup.sh
cp my-cloud-sql-proxy.template.sh my-cloud-sql-proxy.sh
# Edit instance_connection_name (Cloud Console → SQL → Connection name)
chmod +x my-cloud-sql-proxy.sh
```

This installs `web/cloud-sql-proxy` (web) and `analysis/cloud-sql-proxy` (analysis), and creates `/tmp/shellcast-csql/`.

#### 4.5.2 Start the proxy for web development

From the **repository root** (do **not** `source` the script):

```bash
./my-cloud-sql-proxy.sh web
```

Leave that terminal running. Match `.env` to the socket directory and connection name:

```bash
DB_UNIX_SOCKET_PATH_PREFIX=/tmp/shellcast-csql/
CLOUD_SQL_INSTANCE_NAME=your-project:region:instance-name
```

For analysis (TCP on port 3306), use `./my-cloud-sql-proxy.sh analysis` or the analysis Docker setup — not the web Unix-socket path.

### 4.6 Configuration: `.env` (dev) and `app.yaml` (production)

| Environment | File | Notes |
|-------------|------|-------|
| Local development | `.env` (from `env.template`) | Loaded by the Flask app; **never commit** |
| Google App Engine | `app.yaml` (from `app.yaml.template`) | `env_variables` for production; **gitignored** |

```bash
cd web/shellcast-web-nc   # or sc / fl
cp env.template .env
# Fill secrets from a project administrator

cp app.yaml.template app.yaml   # when preparing a deploy
```

Important groups in `.env` / `app.yaml`: Flask (`SECRET_KEY`, `EMAIL_SECRET_KEY`, `HOST`, `PORT`), database (`DB_USER`, `DB_PASS`, `DB_NAME`), Cloud SQL socket settings, SQLAlchemy pool options, and state-specific notification keys. Details: [01-GETTING_STARTED.md](01-GETTING_STARTED.md) §3–4.

On GAE, use:

```yaml
env_variables:
  DB_UNIX_SOCKET_PATH_PREFIX: "/cloudsql/"
  CLOUD_SQL_INSTANCE_NAME: "your-project:region:instance-name"
```

Link the App Engine service to the Cloud SQL instance in GCP (Console → App Engine → Settings → Cloud SQL connections).

### 4.7 Setup Google service account credentials for Firebase Admin SDK

Firebase Auth uses the Admin SDK to verify ID tokens. On App Engine, Application Default Credentials are available automatically. Locally, set `GOOGLE_APPLICATION_CREDENTIALS` to a Firebase service-account JSON key.

1. Firebase console → Project settings → Service accounts → Generate new private key. Store the file securely (for example `firebase-admin-sdk-credentials.json` inside the repo is gitignored / gcloudignored — or keep it outside the repo).
2. Export the path:

```bash
# Linux / macOS
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/firebase-admin-sdk-credentials.json"

# Windows PowerShell
$env:GOOGLE_APPLICATION_CREDENTIALS="C:\path\to\firebase-admin-sdk-credentials.json"
```

## 5. Common Development Tasks

### 5.1 Use the Cloud SQL proxy (web)

```bash
# From repository root
./my-cloud-sql-proxy.sh web
```

`Ctrl+C` stops the proxy. For analysis TCP, use `./my-cloud-sql-proxy.sh analysis` or Docker — see analysis docs.

### 5.2 Run the application locally

1. Activate `web/venv`.
2. Start the web Cloud SQL proxy ([§5.1](#51-use-the-cloud-sql-proxy-web)).
3. Ensure `.env` is populated and `GOOGLE_APPLICATION_CREDENTIALS` is set if you need sign-in.
4. Run:

```bash
cd web
source venv/bin/activate
cd shellcast-web-nc   # or sc / fl
python main.py
```

5. Open the URL printed in the console (NC often uses **http://127.0.0.1:3361** — check `PORT` in `.env`).

Before a production deploy, smoke-test with Gunicorn as in [04-DEPLOY_GAE.md](04-DEPLOY_GAE.md).

### 5.3 Deploy the app to Google App Engine

1. Confirm project and account: `gcloud info` (use your GCP project ID).
2. From **inside** `shellcast-web-{state}` (so `main.py` and `app.yaml` are the app root):

```bash
gcloud app deploy
# or without sending traffic:
gcloud app deploy --no-promote
```

Deploy **NC first** (FL/SC depend on NC for SMS orchestration). Full checklist: [04-DEPLOY_GAE.md](04-DEPLOY_GAE.md).

### 5.4 Clean up Google App Engine storage

ShellCast uses App Engine quotas (services and versions). Delete unused versions and unused staging images to stay within free limits and avoid surprise charges. See [App Engine pricing](https://cloud.google.com/appengine/pricing) and [COMMANDS.md](05-development/COMMANDS.md).

#### 5.4.1 Delete old versions of the app

In Google Cloud Console → **App Engine** → **Versions**, delete unused versions per service.

#### 5.4.2 Delete container images

If you need rollback, keep staging artifacts you still need.

1. Cloud Console → **Cloud Storage** → `staging.[project].appspot.com`
2. Browse `containers/images` and delete unused hashed objects, or use `gsutil` carefully.

See [Clean up images in Container Registry](https://cloud.google.com/artifact-registry/docs/transition/clean-up-images-gcr). After a full wipe, the next deploy may need `gcloud app deploy --no-cache`.

### 5.5 Pushing code to GitHub

ShellCast is maintained at [https://github.com/Biosystems-Analytics-Lab/shellcast](https://github.com/Biosystems-Analytics-Lab/shellcast). NCSU campus GitHub (`github.ncsu.edu`) has been retired; use a single `origin` remote and `git push` as described in [GETTING_STARTED.md](../../GETTING_STARTED.md).

_Historical note:_ The project was once mirrored from NCSU Enterprise GitHub to the public repo. That dual-remote workflow (`git push all`) is no longer needed.

## 6. Frontend notes

HTML comes from Jinja templates under `templates/`; JS/CSS/images live under `static/`. Dynamic map and preferences UI are largely driven by page JS.

### 6.1 Third-party libraries

- [Bootstrap](https://getbootstrap.com/) — UI components
- [NCSU Bootstrap CSS](https://brand.ncsu.edu/bootstrap/v4/docs/4.1/content/reboot/) — NC State Bootstrap foundation (where used)
- [Bootstrap Table](https://bootstrap-table.com/) — tables on index / related pages
- [Firebase JS](https://firebase.google.com/docs/web/setup) — client authentication
- [Firebase UI](https://firebase.google.com/docs/auth/web/firebaseui) — drop-in auth UI
- [OpenLayers](https://openlayers.org/) — map (`static/lib/ol.js`)

### 6.2 Templates

Templates are **`.html`** files (Jinja syntax inside). Examples in each state app:

- `templates/base.html` — nav, footer, shared chrome
- `templates/index.html` / `templates/map.html` — home and map
- `templates/about.html`, `templates/how-it-works.html`, `templates/faqs.html`
- `templates/preferences.html`, `templates/signin.html`
- `templates/notification-service.html`, `templates/unsubscribed.html`, …

Dynamic fragments are often filled from JS rather than server-side loops in the template.

### 6.3 JavaScript and CSS

Page assets are grouped under `static/` directories that roughly match templates. `static/common/` holds shared JS/CSS (including auth). Modern JS features (`let`/`const`, arrow functions, `async`/`await`) are used widely; many files use an IIFE as a page entrypoint.

## 7. Contact Information

Questions, feedback, or suggestions: [GitHub issues](https://github.com/Biosystems-Analytics-Lab/shellcast/issues). You can also reach out to Makiko Shukunobe (mshukun at ncsu dot edu) or Natalie Nelson (nnelson4 at ncsu dot edu).
