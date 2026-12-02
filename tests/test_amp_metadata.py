from pathlib import Path

import yaml


def test_project_metadata_runs_bootstrap_then_starts_app():
    meta = yaml.safe_load(Path(".project-metadata.yaml").read_text())
    tasks = meta["tasks"]
    types = [t["type"] for t in tasks]
    assert types == ["create_job", "run_job", "start_application"]
    assert tasks[0]["entity_label"] == "bootstrap" and tasks[0]["script"] == "cml/bootstrap_amp.py"
    assert tasks[1]["entity_label"] == "bootstrap"
    app = tasks[2]
    assert app["type"] == "start_application" and app["script"] == "cml/start_app.py"
    assert app.get("static_subdomain") is True
    assert types.index("run_job") < types.index("start_application")