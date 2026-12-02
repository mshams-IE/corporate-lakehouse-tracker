# Corporate Lakehouse: AI Use Case Command Center

Platform manager workspace for end-to-end use case lifecycle, proactive alerts, Copilot, Excel import/export, and SteerCo reporting on **Cloudera AI Workbench** with **Cloudera AI Inference**.

## Deploy on Cloudera AI (AMP)

1. Import this repository as an Applied ML Prototype (`.project-metadata.yaml`).
2. Set project environment variables:
   - `CAII_BASE_URL` — inference endpoint base URL ending in `/v1` (from endpoint details in the AI Inference UI).
   - `CAII_MODEL` — model name from the same page.
   - `TRACKER_MANAGERS` — comma-separated Workbench usernames with manager rights.
3. Run import tasks: **Install dependencies**, then **Initialize database**.
4. Start the **Use Case Command Center** application (binds `127.0.0.1` on `CDSW_APP_PORT`).
5. Optional: schedule the **Weekly digest** job with email attachments (`reports/outbox/latest/digest.html`, `portfolio.xlsx`). Configure SMTP under Admin → Settings.

JWT authentication to inference uses `/tmp/jwt` inside the application pod. For local development, set `CDP_TOKEN`.

## Local development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
export TRACKER_DATA_DIR=data CDP_TOKEN=... CAII_BASE_URL=... CAII_MODEL=...
python cml/init_db.py
cd frontend && npm install && npm run build
cd .. && uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. API only if the frontend build is missing.

## Platform manager quick guide

- **Today** — morning brief, ranked attention inbox, KPI tiles.
- **Portfolio** — spreadsheet grid, pipeline board, Excel export; import and smart intake under **Settings**.
- **Use case** — stage gates, checklist, log updates (AI or local rules).
- **Reports** — weekly draft and PowerPoint export; digest files for email jobs.
- **Team & capacity** — budget and allocations; replan via API (`/api/replan/simulate`).
- **Copilot** — `Ctrl+K` or sidebar; grounded Q&A when inference is configured.

## Migrate from the legacy tracker

Settings → paste `workspace.json` from the previous deployment (`.local/workspace.json` or exported state). Mapping: Qualification→Qualify, Negotiation→Scope, Develop→Build, commissioned→Live, Deferred→On hold, Declined→Rejected.

## Tests

```bash
pytest -q
cd frontend && npm test
```

Prebuilt static assets are committed under `backend/app/static/` so Workbench does not require Node.js at runtime. CI rebuilds them from `frontend/`.