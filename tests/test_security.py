import pytest

from conftest import make_client


def test_unauthenticated_requests_are_rejected(db_reset):
    with make_client(user="") as c:
        assert c.get("/api/state").status_code == 401
        assert c.get("/api/portfolio").status_code == 401


def test_dev_mode_fallback_requires_flag(db_reset, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("TRACKER_DEV_MODE", "1")
    get_settings.cache_clear()
    try:
        with make_client(user="") as c:
            r = c.get("/api/state")
            assert r.status_code == 200
            assert r.json()["role"] == "Manager" and r.json()["dev_mode"] is True
    finally:
        monkeypatch.delenv("TRACKER_DEV_MODE")
        get_settings.cache_clear()


@pytest.mark.parametrize("path", ["/../../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd", "/..%2f..%2fetc/passwd", "/assets/../../config.py", "/static/../config.py"])
def test_spa_fallback_never_leaves_static_dir(client, path):
    r = client.get(path)
    assert "root:" not in r.text
    assert "pydantic_settings" not in r.text
    assert r.status_code in (200, 404)


def test_unknown_api_path_is_404_not_spa(client):
    assert client.get("/api/nope").status_code == 404
    assert client.get("/api").status_code in (404, 405)


def test_workbench_perm_unauthorized_is_forbidden(as_user):
    c = as_user("someone", perm="UNAUTHORIZED")
    assert c.get("/api/state").status_code == 403


def test_managers_env_overrides_member_table(client, as_user):
    r = client.put("/api/settings/members", json={"username": "mgr", "role": "Viewer"})
    assert r.status_code in (200, 400)
    assert client.get("/api/state").json()["role"] == "Manager"


def test_default_roles_from_workbench_permission(as_user):
    assert as_user("ro-user", perm="RO").get("/api/state").json()["role"] == "Viewer"
    assert as_user("rw-user", perm="RW").get("/api/state").json()["role"] == "Contributor"


def test_write_guard_requires_header_and_origin(db_reset):
    body = {"fields": {"name": "X"}}
    with make_client() as c:
        no_header = c.post("/api/use-cases", json=body, headers={"X-Tracker-Write": ""})
        assert no_header.status_code == 403
        bad_origin = c.post("/api/use-cases", json=body, headers={"Origin": "https://evil.example"})
        assert bad_origin.status_code == 403
        null_origin = c.post("/api/use-cases", json=body, headers={"Origin": "null"})
        assert null_origin.status_code == 403
        suffix_origin = c.post("/api/use-cases", json=body, headers={"Origin": "http://testserver.evil.example"})
        assert suffix_origin.status_code == 403
        ok = c.post("/api/use-cases", json=body)
        assert ok.status_code == 200


def test_read_only_posts_are_also_guarded(db_reset):
    with make_client() as c:
        assert c.post("/api/change-sets/preview", json={"ops": []}, headers={"X-Tracker-Write": ""}).status_code == 403
        assert c.post("/api/export/excel", json={}, headers={"Origin": "https://evil.example"}).status_code == 403


def test_viewer_is_read_only_but_can_use_read_posts(demo, as_user):
    viewer = as_user("v", perm="RO")
    uc = demo.get("/api/portfolio").json()["rows"][0]
    assert viewer.get("/api/portfolio").status_code == 200
    assert viewer.patch(f"/api/use-cases/{uc['id']}", json={"version": uc["version"], "fields": {"sponsor": "x"}}).status_code == 403
    assert viewer.post("/api/use-cases", json={"fields": {"name": "N"}}).status_code == 403
    assert viewer.post("/api/export/excel", json={}).status_code == 200
    assert viewer.post("/api/change-sets/preview", json={"ops": []}).status_code == 200
    assert viewer.post("/api/change-sets/apply", json={"ops": []}).status_code == 403


def test_role_matrix(demo, as_user):
    contributor = as_user("c", perm="RW")
    uc = demo.get("/api/portfolio").json()["rows"][0]
    cid = uc["id"]
    assert contributor.patch(f"/api/use-cases/{cid}", json={"version": uc["version"], "fields": {"sponsor": "New sponsor"}}).status_code == 200
    assert contributor.post("/api/alerts/snooze", json={"key": "stale:x", "days": 2}).status_code == 200
    assert contributor.post(f"/api/use-cases/{cid}/stage", json={"stage": "Build", "reason": "x"}).status_code == 403
    assert contributor.post(f"/api/use-cases/{cid}/advance", json={}).status_code == 403
    assert contributor.post(f"/api/use-cases/{cid}/state", json={"state": "On hold", "reason": "x"}).status_code == 403
    assert contributor.delete(f"/api/use-cases/{cid}").status_code == 403
    assert contributor.put("/api/settings/budget", json={"budget": 10}).status_code == 403
    assert contributor.post("/api/settings/demo").status_code == 403
    assert contributor.get("/api/settings/backup").status_code == 403
    assert contributor.post("/api/import/excel/preview", json={"mapping": {}, "rows": []}).status_code == 403
    stage_op = {"op": "set_stage", "id": cid, "stage": "Build", "reason": "x"}
    assert contributor.post("/api/change-sets/apply", json={"ops": [stage_op]}).status_code == 403


def test_member_table_assigns_roles(demo, as_user):
    assert demo.put("/api/settings/members", json={"username": "promoted", "role": "Manager"}).status_code == 200
    assert as_user("promoted", perm="RO").get("/api/state").json()["role"] == "Manager"
    assert demo.put("/api/settings/members", json={"username": "demoted", "role": "Viewer"}).status_code == 200
    assert as_user("Demoted", perm="RW").get("/api/state").json()["role"] == "Viewer"


def test_static_resolver_rejects_traversal():
    from app.main import STATIC, _static_file

    assert _static_file("../config.py") is None
    assert _static_file("assets/../../config.py") is None
    assert _static_file("/etc/passwd") is None
    assert _static_file("") is None
    assert (STATIC / "index.html").is_file() == bool(_static_file("index.html"))
