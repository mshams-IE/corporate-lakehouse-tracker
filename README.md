# AI Use Case Command Center

A workspace for platform managers to run the whole use case lifecycle on **Cloudera AI Workbench**, with **Cloudera AI Inference** as the language model. It replaces the tracking spreadsheet: one place to see every use case, what needs attention today, who has capacity, and what to say at the SteerCo.

Lifecycle: Intake, Qualify, Scope, Discover, Design, Build, Deploy, Live, plus On hold and Rejected. Stages, SLAs, exit criteria and checklists are editable in Settings.

## What you can do

| Page | What it is for |
| --- | --- |
| **Today** | AI brief with cited sources, ranked attention inbox with one-click fixes, KPI trends, pipeline funnel, next 14 days. |
| **Portfolio** | Editable grid (inline and bulk edit, saved views, custom columns), drag-and-drop board with stage gates, timeline, Excel import wizard and export, new use case from an email or notes with duplicate detection. |
| **Use case** | Stage stepper with SLA clock, gate checks with a recorded reason to override, checklist, actions, dependencies, effort, architecture editor (React Flow, SVG, draw.io and PowerPoint export), full activity feed. |
| **Team and capacity** | Weekly heat map, effort entries, capacity-aware replanning with preview and apply. |
| **Insights** | AI analysis of delivery risk, sequence and capacity, and reusable data products. Every finding links to its use cases. |
| **Reports** | Weekly status and SteerCo packs for the whole portfolio or for one use case, drafted from live data, editable, exported to PowerPoint, Excel or HTML, as a full pack with a slide or sheet per use case, or into your own PowerPoint or Excel template. Includes a "since last SteerCo" comparison. |
| **منجز · Monjez** (`Ctrl/Cmd+K`) | Portfolio copilot: streaming answers grounded in your data, plain-language changes with a reviewable preview, and update-from-meeting-notes with an approval queue. |
| **Settings** | Lifecycle editors, alert thresholds, people and roles, custom fields, reference architecture, legacy import, backup download. |

Everything works without a model (rules-based fallbacks, labelled as such). With a model configured, AI output is validated against your records before it is shown or saved.

## Deploy on Cloudera AI (AMP, one-click install)

This repo **is** the AMP: `.project-metadata.yaml` at the root tells Cloudera AI to bootstrap and start the app when you **Launch Project**.

### From the AMP gallery (custom Git AMP)

**Private GitHub repos:** Workbench clones the repo from its servers, not your laptop. A plain `https://github.com/...` URL cannot prompt for a password (`could not read Username for 'https://github.com'`). Use one of these:

| Approach | What to put in **Git URL** |
| --- | --- |
| **HTTPS + PAT (usual)** | `https://<github-username>:<token>@github.com/mshams-IE/corporate-lakehouse-tracker` — create a [fine-grained or classic PAT](https://github.com/settings/tokens) with **Contents: read** on this repo only. Use the token as the password; do not commit the URL. |
| **SSH** | `git@github.com:mshams-IE/corporate-lakehouse-tracker` — only if your Cloudera admin has registered a deploy key or SSH credential Workbench can use. |
| **Internal mirror** | Your enterprise Git URL (GHE/GitLab) that Workbench already reaches without extra auth. |

1. In **Cloudera AI Workbench**, open **AMPs** and add or import this repository (if your admin allows custom AMPs):
   - Git URL as above (not anonymous HTTPS for a private repo).
   - Branch **`main`** or **`cursor/use-case-command-center-4e7d`** until merge.
2. Click **Configure Project** and set:
   - **`TRACKER_MANAGERS`** (required): your Workbench username, and any other managers, comma-separated.
   - **`CAII_BASE_URL`** / **`CAII_MODEL`**: optional; AI features fall back to workspace rules without them.
   - **`TRACKER_DATA_DIR`**: optional; default `data`.
   - **`APP_SUBDOMAIN`**: optional; the app's web address, default `usecases`. Subdomains are unique across the workspace, so give each deployment its own (for example `usecases-acme`). If you keep the default and it is already taken, a short suffix from the project id is added and the job log shows the address.
3. Click **Launch Project**. The AMP runs automatically, in order:
   - **Bootstrap Command Center** (`cml/bootstrap_amp.py`): `pip install`, verify `backend/app/static`, Alembic migrate, seed lifecycle.
   - **Deploy Command Center web app** (`cml/deploy_app.py`): creates the **Use Case Command Center** application (`cml/start_app.py` on `CDSW_APP_PORT`) on the `APP_SUBDOMAIN` subdomain, or restarts it if it already exists.
4. When import finishes, open the **Use Case Command Center** application from the project **Applications** tab.
5. In the app: **Settings → Data** → **Load demo data** (empty workspace) or import legacy data.
6. Optional: in a project session, `DIGEST_RECIPIENTS=a@x.com python cml/configure_jobs.py` to create or update scheduled digest jobs.

No separate install or init jobs are required after launch. For troubleshooting only: `python cml/bootstrap_amp.py`, `python cml/init_db.py`, or `python cml/install_deps.py`.

AMP job scripts resolve the project root via `cml/paths.py` (current working directory or `CDSW_WORKING_DIRECTORY`), so they work when Workbench runs them as a session job rather than `python cml/...` with a normal `__file__`. The application start script (`cml/start_app.py`) detects an IPython/notebook event loop and launches `uvicorn` in a child process so `asyncio.run()` is not invoked inside the kernel.

The scheduled job renders the digest, a portfolio workbook and a SteerCo deck to `data/reports/outbox/latest/`. Delivery is a separate Job (`cml/deliver_digest.py`) that attaches those files; it never opens the database.

### Roles

Roles come from Workbench identity headers (`Remote-User`, `Remote-User-Perm`):

| Role | Source | Can |
| --- | --- | --- |
| Viewer | Workbench read-only access | Read everything, ask Copilot, export, preview changes. |
| Contributor | Workbench read-write access | Viewer plus edit records, checklists, actions, effort, reports, and apply Copilot changes. |
| Manager | `TRACKER_MANAGERS` or a Settings override | Contributor plus move stages, pause or reject, import, edit lifecycle, roles and the team, delete, approve architectures. |

Every write requires the `X-Tracker-Write: 1` header and a same-origin `Origin`, which protects against cross-site requests. Stage overrides, pausing and rejecting require a reason, which is stored in the audit trail and shown in the activity feed.

### Reports: scopes, full pack and templates

- **Scope.** A report covers the **whole portfolio** (end-to-end weekly progress) or **one use case** (also available from the use case page, "Report on this use case"). A one-use-case report only draws on that case's stage events, checklist, actions, dependencies and effort, and only cites those records.
- **Full pack.** Export, Full pack adds a detail slide (PowerPoint) or sheet (Excel, plus a "Status by use case" overview) for every use case after the summary.
- **Template library.** A Manager uploads `.pptx` or `.xlsx` templates once (Reports page, Template library); everyone can use them. No placeholder tags are needed. Export, Using a template: the app reads the template as it is, proposes content for each text box, table, labelled cell and table region, and shows every proposal for you to edit or untick. Nothing is written until you click Download, which fills a copy; the stored template is never changed. With a model connected the proposals come from the model, validated against the report's records (unknown places and invented sources are rejected, with one repair attempt). Without a model the app fills dates, titles, headings that match report sections, and use-case tables from workspace records, and says so.
- **Limits.** Templates are limited to 10 MB, macro-enabled and legacy formats (`.pptm`, `.xlsm`, `.ppt`, `.xls`) are rejected, as are archives that expand unreasonably. Formulas in Excel templates are never overwritten, and text starting with `=`, `+`, `-` or `@` is stored as text. Charts and pictures inside Excel templates are not preserved by the Excel writer, so keep those in PowerPoint templates. Free-form filling is best effort: very long text is not auto-shrunk, so check the layout after download. A PowerPoint slide can be repeated once per use case (up to 15) when the model recognises a per-use-case layout in a whole-portfolio report. Templates are stored in the database, so the backup download includes them.

### AI connection

The app reads the Workbench JWT from `/tmp/jwt` on every call, so token rotation is picked up. For local development set `CDP_TOKEN`. Structured output uses JSON schema and falls back to guided JSON and then plain parsing. Requests are limited by `CAII_MAX_CONCURRENCY` (default 4) with backoff on 429 and 503. Settings, General has a connection test.

Some CAI/Nemotron endpoints return an empty string `content` and put the answer in `content` part arrays or `reasoning_content`; the client normalizes those shapes before the connection test or Copilot runs.

## UI (Workbench)

The web UI ships as static assets under `backend/app/static/` (built from `frontend/`). **Phase 1** adds:

- **Light default + dark toggle** in the header (saved in browser `localStorage`).
- **Reusable branding** (Settings → Brand). Cloudera is the default brand; Zephyra Energy, a fictitious sample company in the app's original teal look (with Powered by Cloudera), is a built-in brand you can switch to. A manager can add a brand per customer or project: paste the company website to detect its colours and logo, or upload the logo (works offline), pick a suggested palette or enter hex codes, check the live light/dark preview and readability check, then save. The brand's accent colour marks AI-only surfaces such as منجز Monjez, AI briefs and AI badges. Brands are stored in `TRACKER_DATA_DIR/branding.json`, so they survive a workspace reset, and the active brand also styles the SteerCo deck and the weekly digest.
- **Today** hero brief animation and staggered KPI cards (respects `prefers-reduced-motion`).
- **منجز Monjez** copilot drawer with a robotic persona and phase-aware status (idle / thinking / streaming / error).

After UI changes: `npm run build --prefix frontend` and commit `backend/app/static/`. The production bundle includes `framer-motion` for subtle motion (~tens of KB gzip added to the main chunk).

### Live monitoring (optional, off by default)

The app can show live health of the Cloudera pipelines behind each use case, using the Cluster Monitor engine (vendored from `dataflow-map` under `backend/app/monitor/vendor/`, see `VENDORED.md`). With the switch off, the app is unchanged: no new routes answer, no thread starts and no screens change.

- **Settings → General → Live monitoring**: a Manager switches it on or off for everyone, with no restart. Once used, this switch wins over the environment variable.
- **`TRACKER_LIVE_MONITORING`**: `1` to switch it on by default (used until a Manager sets the switch in Settings). Adds a Live now card on Today, live chips on Portfolio cards and the use case header, a Live tab on each use case (animated flow, 6 h replay, diagnosis, link pipelines), a live health matrix and Data Hubs on Platform, a header bell for live alerts, and live health answers in Monjez.
- **Live cluster** (sidebar, only while it is on): Cluster Monitor's own pages for the whole cluster. Overview (service health, 3 h throughput, needs attention, everything tracked, recent events), Pipelines (every auto-discovered pipeline, searchable), a page per pipeline (the same flow, replay and diagnosis as the Live tab, plus the use cases it feeds), Jobs and assets (searchable, with a detail panel), Events, and Data sources. Any pipeline or asset can be linked to a use case from there (Contributors).
- **Data sources** (Live cluster → Data sources, Managers): add a Data Hub by pasting its gateway URL, ticking its services and signing in (workload password or Knox token); test, edit or delete each connection; load or remove Cluster Monitor's demo cluster (small, medium, telecom). Changes apply without a restart. Connections are kept in `TRACKER_DATA_DIR/monitor/settings.json` (owner-only); passwords and tokens never leave the server.
- **`TRACKER_LIVE_DEMO`**: `auto` (default) shows demo pipelines for the sample use cases until a cluster is connected; `on` always adds them; `off` never does.
- **`DFM_SOURCES`** or **`DFM_SOURCES_FILE`**: the cluster endpoints to collect from (NiFi, Kafka, SSB/Flink, YARN, Impala via CM, Oozie, CM), in Cluster Monitor's format. Credentials come from **`DFM_USER`** / **`DFM_PASSWORD`** or **`DFM_TOKEN`**, and **`DFM_CA_FILE`** for a private CA. Or set one Knox gateway with **`DFM_GATEWAY_URL`** (optionally **`DFM_GATEWAY_SERVICES`**, e.g. `nifi,kafka,ssb`; default all). Connections from environment variables are shown read-only on Data sources. Collectors only issue GET requests.

Monitor data lives in its own SQLite file at `TRACKER_DATA_DIR/monitor/monitor.db`, and use case links (by NiFi process group, SSB project, topic or table name patterns) in `TRACKER_DATA_DIR/monitor/links.json`. The tracker's own database is not touched. API routes are under `/api/monitor/*`; only saving links is a write (Contributor).

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..

export TRACKER_DEV_MODE=1 TRACKER_DATA_DIR=data     # dev mode signs you in as a local Manager
# optional: CAII_BASE_URL=... CAII_MODEL=... CDP_TOKEN=...
python cml/init_db.py
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. `TRACKER_DEV_MODE` must not be set in a deployment: without it, requests that lack a Workbench identity get a 401.

For frontend work, run the API as above and `npm run dev --prefix frontend` (proxies `/api` to port 8000).

Database changes go through Alembic (`alembic revision --autogenerate -m "..."`), applied automatically on startup and by `cml/init_db.py`.

## Migrate from the previous tracker

Settings, Data: choose the exported workspace JSON file. You see counts and map each person's email to a Workbench username before importing. Stages map Qualification to Qualify, Negotiation to Scope, Develop to Build, commissioned to Live, Deferred to On hold and Declined to Rejected.

For spreadsheets, use Portfolio, Import: upload `.xlsx` or `.csv`, check the column mapping and value normalization, review the validated preview, then commit as one audited change.

## Tests

```bash
npm test                          # backend: pytest (security, records, imports, AI, reports, migrations)
npm run test:web                  # frontend: Vitest unit and component tests
npm run test:e2e                  # Playwright walkthrough against demo data (first run: cd frontend && npx playwright install chromium)
```

CI runs all three, a TypeScript check, and verifies that the committed bundle in `backend/app/static/` matches a fresh build. After changing anything under `frontend/`, run `npm run build --prefix frontend` and commit the result so Workbench does not need Node.js at runtime.
