"""Create (or restart) the Command Center web application with a configurable subdomain.

The AMP spec does not allow environment variables inside `start_application`, and an application
subdomain must be unique across the whole workspace. So the AMP runs this script instead:

- APP_SUBDOMAIN sets the subdomain (default "usecases").
- If APP_SUBDOMAIN is not set and "usecases" is already taken by another project, a suffix from this
  project's id is added so a second deployment still starts.
- Re-running restarts the existing application instead of creating a second one.

It can also be run by hand from a Workbench session: `python cml/deploy_app.py`.
"""

from __future__ import annotations

import json
import os
import re
import sys

APP_NAME = "Use Case Command Center"
DEFAULT_SUBDOMAIN = "usecases"
SCRIPT = "cml/start_app.py"


def clean_subdomain(value: str) -> str:
    """Lowercase letters, digits and hyphens only, as Cloudera AI requires."""
    sub = re.sub(r"[^a-z0-9-]+", "-", value.strip().lower()).strip("-")
    return re.sub(r"-{2,}", "-", sub)[:63]


def fallback_subdomain(base: str, project_id: str) -> str:
    suffix = re.sub(r"[^a-z0-9]", "", project_id.lower())[:6] or "2"
    return clean_subdomain(f"{base}-{suffix}")


def _is_subdomain_conflict(exc: Exception) -> bool:
    text = str(exc).lower()
    return "subdomain" in text and ("duplicate" in text or "unique" in text or "exists" in text or "taken" in text)


def _runtime_identifier(client, project_id: str) -> str | None:
    """Use the runtime of the AMP's own jobs, so the app matches the project's runtime."""
    try:
        for job in client.list_jobs(project_id=project_id, page_size=100).jobs:
            if getattr(job, "runtime_identifier", None):
                return job.runtime_identifier
    except Exception:  # noqa: BLE001
        pass
    try:
        flt = json.dumps({"kernel": "Python 3.10", "edition": "Standard", "editor": "JupyterLab"})
        runtimes = client.list_runtimes(search_filter=flt, page_size=100).runtimes
        if runtimes:
            return sorted(runtimes, key=lambda r: r.image_identifier)[-1].image_identifier
    except Exception:  # noqa: BLE001
        pass
    return None


def main() -> None:
    try:
        import cmlapi
    except ImportError:
        sys.exit("cmlapi is only available inside a Cloudera AI Workbench session or job.")

    client = cmlapi.default_client()
    project_id = os.environ["CDSW_PROJECT_ID"]
    requested = clean_subdomain(os.environ.get("APP_SUBDOMAIN", ""))
    subdomain = requested or DEFAULT_SUBDOMAIN
    domain = os.environ.get("CDSW_DOMAIN", "")

    apps = client.list_applications(project_id=project_id, page_size=100).applications
    existing = next((a for a in apps if a.name == APP_NAME), None)
    if existing:
        client.restart_application(project_id=project_id, application_id=existing.id)
        print(f"Restarted {APP_NAME} at subdomain '{existing.subdomain}'.")
        if requested and existing.subdomain != requested:
            print(f"APP_SUBDOMAIN is '{requested}'. To move the app, delete it in Applications and run this job again.")
        if domain:
            print(f"Open: https://{existing.subdomain}.{domain}")
        return

    def create(sub: str):
        body = cmlapi.CreateApplicationRequest(
            name=APP_NAME,
            description="React UI and FastAPI backend. Authentication uses Workbench headers.",
            project_id=project_id,
            subdomain=sub,
            script=SCRIPT,
            kernel="python3",
            cpu=2,
            memory=4,
            bypass_authentication=False,
            runtime_identifier=_runtime_identifier(client, project_id),
        )
        return client.create_application(body, project_id=project_id)

    try:
        app = create(subdomain)
    except Exception as exc:  # noqa: BLE001
        if not _is_subdomain_conflict(exc):
            raise
        if requested:
            sys.exit(f"The subdomain '{requested}' is already used by another application in this workspace. Set APP_SUBDOMAIN to a different value in Project Settings > Advanced and run this job again.")
        subdomain = fallback_subdomain(DEFAULT_SUBDOMAIN, project_id)
        print(f"'{DEFAULT_SUBDOMAIN}' is already used by another project, so using '{subdomain}'. Set APP_SUBDOMAIN to choose your own.")
        app = create(subdomain)
    print(f"Created {APP_NAME} at subdomain '{app.subdomain}'.")
    if domain:
        print(f"Open: https://{app.subdomain}.{domain}")


if __name__ == "__main__":
    main()
