"""Demo pipelines for the sample use cases, so live monitoring can be shown without a cluster.

They go through the same store, grouping and API as data from real collectors, tagged source='demo'.
The story matches the sample workspace: Predictive maintenance falls behind on a 40-minute cycle,
CRM documents is blocked by a Ranger permission, and the other two run normally.
"""

import math
import time

from app.monitor.vendor.dataflow_map.portal.model import asset

COLLECTOR = "usecase-demo"
CYCLE = 40 * 60     # s: Predictive maintenance is healthy for 10 minutes, then falls behind for 30
HEALTHY = 10 * 60

# Default links for the sample use cases (matched by name), used until someone saves links for them.
DEMO_LINKS = {
    "Predictive maintenance feed": [{"kind": "pipeline", "pattern": "Plant telemetry"}],
    "Semantic search & MCP": [{"kind": "pipeline", "pattern": "Semantic search content"}],
    "CRM document pipeline": [{"kind": "nifi_flow", "pattern": "CRM_Docs_*"}],
    "Standards document ingestion": [{"kind": "oozie_workflow", "pattern": "standards_batch*"}],
}

# (id, kind, name, pipeline label)
NODES = [
    ("pm-nifi", "nifi_flow", "PlantTelemetry ingest", "Plant telemetry"),
    ("pm-topic", "kafka_topic", "plant.telemetry.v2", "Plant telemetry"),
    ("pm-ssb", "ssb_job", "anomaly_scoring", "Plant telemetry"),
    ("pm-spark", "spark_app", "feature_build_hourly", "Plant telemetry"),
    ("pm-raw", "table", "pm.sensor_readings", "Plant telemetry"),
    ("pm-anom", "table", "pm.anomalies", "Plant telemetry"),
    ("pm-dash", "impala_query", "Maintenance dashboard", "Plant telemetry"),
    ("ss-nifi", "nifi_flow", "ContentCrawl", "Semantic search content"),
    ("ss-topic", "kafka_topic", "docs.chunks", "Semantic search content"),
    ("ss-spark", "spark_app", "embed_chunks", "Semantic search content"),
    ("ss-table", "table", "kb.chunk_vectors", "Semantic search content"),
    ("crm-nifi", "nifi_flow", "CRM_Docs_Ingest", "CRM documents"),
    ("crm-topic", "kafka_topic", "crm.docs.raw", "CRM documents"),
    ("crm-table", "table", "crm.documents", "CRM documents"),
    ("std-oozie", "oozie_workflow", "standards_batch2", "Engineering standards"),
    ("std-table", "table", "std.documents", "Engineering standards"),
]
EDGES = [
    ("pm-nifi", "pm-topic"), ("pm-topic", "pm-ssb"), ("pm-nifi", "pm-raw"), ("pm-ssb", "pm-anom"),
    ("pm-raw", "pm-spark"), ("pm-anom", "pm-dash"), ("pm-raw", "pm-dash"),
    ("ss-nifi", "ss-topic"), ("ss-topic", "ss-spark"), ("ss-spark", "ss-table"),
    ("crm-nifi", "crm-topic"), ("crm-topic", "crm-table"),
    ("std-oozie", "std-table"),
]
SERVICES = [
    ("datalake", "Data Lake", "cm"), ("flow", "Flow Management", "nifi"), ("streams", "Streams Messaging", "kafka"),
    ("analytics", "Streaming Analytics", "ssb"), ("engineering", "Data Engineering", "yarn"), ("mart", "Data Mart", "impala"),
]


def _id(n: str) -> str:
    return "demo:uc:" + n


def behind(now: float) -> float:
    """0 while Predictive maintenance keeps up, rising to 1 at the end of the slow phase."""
    t = now % CYCLE
    return 0.0 if t < HEALTHY else (t - HEALTHY) / (CYCLE - HEALTHY)


def pm_rates(now: float) -> tuple[float, float, float]:
    """(events in per second, events processed per second, messages behind) at time now."""
    d = behind(now)
    rate_in = 21300 + 380 * math.sin(now / 410) + 220 * math.sin(now / 97)
    rate_out = rate_in * (1 - 0.33 * d) - 40
    lag = 900 + 20 * abs(math.sin(now / 50)) + 0.33 * rate_in * (CYCLE - HEALTHY) * d * d / 2
    return rate_in, rate_out, lag


def snapshot(now: float | None = None) -> tuple[list[dict], list[tuple], list[dict]]:
    now = now or time.time()
    rate_in, rate_out, lag = pm_rates(now)
    d = behind(now)
    slow = d > 0.15
    hour = now / 3600
    m = {
        "pm-nifi": ("ok", {"in_rate": round(rate_in, 1), "out_rate": round(rate_in, 1), "queued": 120, "errors": 0}, {}),
        "pm-topic": ("warn" if slow else "ok", {"in_rate": round(rate_in, 1), "lag": int(lag)}, {}),
        "pm-ssb": ("warn" if slow else "ok", {"state": "RUNNING", "in_rate": round(rate_out, 1), "backpressure_pct": round(12 + 56 * d)},
                   {"state": "RUNNING", "project": "PM_Anomaly", "parallelism": "4 of 6" if slow else "6 of 6",
                    **({"error": "Backpressure: a TaskManager restarted and the job resumed at parallelism 4 of 6"} if slow else {})}),
        "pm-spark": ("ok", {"progress": 100, "elapsed_s": 400}, {"state": "FINISHED"}),
        "pm-raw": ("ok", {"rows_per_hour": 18_100_000}, {}),
        "pm-anom": ("warn" if slow else "ok", {"freshness_s": round(lag / max(rate_out, 1)) + 5}, {}),
        "pm-dash": ("ok", {"elapsed_s": 1.8}, {}),
        "ss-nifi": ("ok", {"in_rate": round(0.09 + 0.01 * math.sin(hour), 3), "out_rate": round(0.09 + 0.01 * math.sin(hour), 3), "queued": 0, "errors": 0}, {}),
        "ss-topic": ("ok", {"in_rate": 0.09, "lag": 3}, {}),
        "ss-spark": ("ok", {"progress": 100, "elapsed_s": 540}, {"state": "FINISHED"}),
        "ss-table": ("ok", {"rows": 1_400_000}, {}),
        "crm-nifi": ("fail", {"in_rate": 0, "out_rate": 0, "queued": 1842, "errors": 312},
                     {"error": "PutIceberg refused with 403 Forbidden by Ranger on crm.documents"}),
        "crm-topic": ("idle", {"in_rate": 0, "lag": 0}, {}),
        "crm-table": ("fail", {"freshness_s": 26 * 3600}, {"error": "No new rows for 26 hours"}),
        "std-oozie": ("ok", {"progress": 62}, {"state": "RUNNING"}),
        "std-table": ("ok", {"rows_today": 4210}, {}),
    }
    assets = []
    for nid, kind, name, label in NODES:
        st, metrics, attrs = m[nid]
        assets.append(asset(_id(nid), kind, name, st, "demo", COLLECTOR, metrics=metrics, attrs={"pipeline": label, **attrs}))
    edges = [(_id(a), _id(b), "demo") for a, b in EDGES]
    svc_status = {"flow": "fail", "analytics": "warn" if slow else "ok"}
    detail = {"flow": "1 flow failing", "analytics": "Backpressure on anomaly_scoring" if slow else ""}
    services = [{"id": "demo:" + sid, "name": name, "kind": kind, "status": svc_status.get(sid, "ok"),
                 "health": {"ok": "GOOD", "warn": "CONCERNING", "fail": "BAD"}[svc_status.get(sid, "ok")], "detail": detail.get(sid, "")}
                for sid, name, kind in SERVICES]
    return assets, edges, services


def history(now: float, hours: int = 6, step: int = 60) -> list[tuple]:
    """Back-filled series points for the demo pipelines: (pipeline_id, ts, throughput, lag, errors, source)."""
    pts = []
    base = now - (now % step)
    for k in range(int(hours * 3600 / step), 0, -1):
        ts = base - k * step
        rate_in, _, lag = pm_rates(ts)
        pts.append(("p:label:Plant telemetry", ts, round(rate_in, 2), lag, 0, "demo"))
        pts.append(("p:label:Semantic search content", ts, round(0.09 + 0.01 * math.sin(ts / 3600), 3), 3, 0, "demo"))
        pts.append(("p:label:CRM documents", ts, 0.0, 0, 312, "demo"))
        pts.append(("p:label:Engineering standards", ts, 0.0, 0, 0, "demo"))
    return pts
