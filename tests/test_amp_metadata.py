from pathlib import Path

import yaml

import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cml"))
from deploy_app import clean_subdomain, fallback_subdomain  # noqa: E402


def test_project_metadata_runs_bootstrap_then_deploys_app():
    meta = yaml.safe_load(Path(".project-metadata.yaml").read_text())
    tasks = meta["tasks"]
    types = [t["type"] for t in tasks]
    assert types == ["create_job", "run_job", "create_job", "run_job"]
    assert tasks[0]["entity_label"] == "bootstrap" and tasks[0]["script"] == "cml/bootstrap_amp.py"
    assert tasks[1]["entity_label"] == "bootstrap"
    assert tasks[2]["entity_label"] == "deploy_app" and tasks[2]["script"] == "cml/deploy_app.py"
    assert tasks[3]["entity_label"] == "deploy_app"
    assert Path(tasks[2]["script"]).is_file()


def test_subdomain_is_configurable():
    meta = yaml.safe_load(Path(".project-metadata.yaml").read_text())
    assert meta["environment_variables"]["APP_SUBDOMAIN"]["default"] == "usecases"
    assert "APP_SUBDOMAIN" in meta["description"]


def test_subdomain_cleaning_and_fallback():
    assert clean_subdomain("  Use Cases_Acme!! ") == "use-cases-acme"
    assert clean_subdomain("") == ""
    assert fallback_subdomain("usecases", "ab12-CD34-ef") == "usecases-ab12cd"
