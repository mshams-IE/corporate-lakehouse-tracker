from app.services.platform import block_for


def test_components_map_to_the_right_blocks():
    cases = {
        ("Search MCP", "access"): "search-mcp",
        ("Metadata MCP", "access"): "catalog-mcp",
        ("Iceberg MCP", "access"): "data-mcp",
        ("OpenSearch", "store"): "search",
        ("Impala", "store"): "impala",
        ("Streaming source", "source"): "other-sources",
        ("Kafka", "ingest"): "streaming",
        ("Cloudera AI embeddings", "ingest"): "embeddings",
        ("Ranger", "access"): "governance",
        ("Corporate PI", "source"): "pi",
        ("Power BI", "serve"): "dashboards",
        ("Planner Agent", "serve"): "agents",
        ("Something custom", "store"): "iceberg",
        ("Something custom", "serve"): "business-apps",
    }
    for (name, group), want in cases.items():
        assert block_for(name, group) == want, name


def test_platform_view_counts_use_cases_per_block(demo):
    data = demo.get("/api/platform").json()
    blocks = {b["id"]: b for layer in data["layers"] for b in layer["blocks"]}
    assert "uc2" in blocks["search-mcp"]["cases"] and "uc3" in blocks["search-mcp"]["cases"]
    assert "uc7" in blocks["streaming"]["cases"]
    assert set(blocks["sap"]["cases"]) >= {"uc1", "uc4"}
    assert "uc1" in data["governance"]["cases"]
    uc1 = next(c for c in data["cases"] if c["id"] == "uc1")
    assert {"crm", "nifi", "iceberg", "impala", "data-mcp", "dashboards", "agents"} <= set(uc1["blocks"])
    assert data["mapped"] >= 7 and data["more_sources"] == 52 and len(data["capabilities"]) == 8


def test_platform_settings_are_manager_only(demo, as_user):
    body = {"capabilities": [{"name": "Time travel", "status": "In place"}, {"name": "Agentic AI", "status": "Add"}], "more_sources": 40}
    assert as_user("c", perm="RW").put("/api/settings/platform", json=body).status_code == 403
    r = demo.put("/api/settings/platform", json=body)
    assert r.status_code == 200 and r.json()["more_sources"] == 40
    assert demo.get("/api/platform").json()["capabilities"][1] == {"name": "Agentic AI", "status": "Add"}
    assert demo.put("/api/settings/platform", json={**body, "capabilities": [{"name": "X", "status": "Maybe"}]}).status_code == 422
