"""Create or update the scheduled Jobs for this project using the CML API (cmlapi).

Run once from a Workbench session after the Application is deployed:

    python cml/configure_jobs.py                       # uses DIGEST_RECIPIENTS from the environment
    DIGEST_RECIPIENTS=a@x.com,b@x.com python cml/configure_jobs.py

Re-running updates the jobs in place. The digest Job emails the recipients on success with the
rendered files from data/reports/outbox/latest/ attached.
"""

import os
import sys

try:
    import cmlapi
except ImportError:
    sys.exit("cmlapi is only available inside a Cloudera AI Workbench session.")

DIGEST_FILES = [f"data/reports/outbox/latest/{n}" for n in ("digest.html", "portfolio.xlsx", "steerco.pptx")]
JOBS = [
    {
        "name": "Weekly digest delivery",
        "script": "cml/deliver_digest.py",
        "schedule": "0 7 * * 1",
        "cpu": 1,
        "memory": 1,
        "attachments": DIGEST_FILES,
        "email": True,
    },
    {
        "name": "Nightly maintenance check",
        "script": "cml/init_db.py",
        "schedule": "30 2 * * *",
        "cpu": 1,
        "memory": 1,
        "attachments": [],
        "email": False,
    },
]


def main() -> None:
    client = cmlapi.default_client()
    project_id = os.environ["CDSW_PROJECT_ID"]
    recipients = [r.strip() for r in os.environ.get("DIGEST_RECIPIENTS", "").split(",") if r.strip()]
    existing = {j.name: j for j in client.list_jobs(project_id=project_id, page_size=100).jobs}
    for spec in JOBS:
        body = cmlapi.CreateJobRequest(
            project_id=project_id,
            name=spec["name"],
            script=spec["script"],
            kernel="python3",
            cpu=spec["cpu"],
            memory=spec["memory"],
            schedule=spec["schedule"],
            attachments=spec["attachments"],
            recipients=[cmlapi.Recipient(email=r, notify_on_success=True, notify_on_failure=True, notify_on_timeout=True) for r in recipients] if spec["email"] else [],
        )
        job = existing.get(spec["name"])
        if job:
            client.update_job(body, project_id=project_id, job_id=job.id)
            print(f"Updated job: {spec['name']}")
        else:
            client.create_job(body, project_id=project_id)
            print(f"Created job: {spec['name']}")
    if not recipients:
        print("Note: DIGEST_RECIPIENTS is empty, so no emails will be sent. Set it and re-run.")


if __name__ == "__main__":
    main()
