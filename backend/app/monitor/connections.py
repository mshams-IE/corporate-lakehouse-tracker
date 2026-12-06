"""Data Hub connections for live monitoring: one gateway -> one connection per service, and a one-off test.

Adapted from dataflow-map's backend/portal_server.py (hub_sources, test_connection, HUB_PATHS) at 588aa25.
Collectors only issue GET requests.
"""

from __future__ import annotations

import os
import re
import threading
import time

from app.monitor.vendor.dataflow_map.portal import sources as srcmod
from app.monitor.vendor.dataflow_map.portal.settings import SettingsError

HUB_PATHS = {
    "cm": "/cm-api",
    "impala": "/cm-api",
    "kafka": "/cm-api",
    "nifi": "/nifi-app/nifi-api",
    "ssb": "/ssb-sse-api/api/v2",
    "yarn": "/resourcemanager/v1",
    "oozie": "/oozie/v2",
}
SERVICE_LABELS = {
    "cm": "Cloudera Manager (service health)",
    "nifi": "NiFi",
    "kafka": "Kafka (Streams Messaging)",
    "ssb": "SQL Stream Builder / Flink",
    "yarn": "YARN (Spark, MapReduce, Tez)",
    "impala": "Impala queries",
    "oozie": "Oozie",
}
TEST_TIMEOUT = 60


def hub_sources(body: dict) -> list[dict]:
    """One Data Hub (or Data Lake) gateway -> one connection per chosen service, same sign-in."""
    base = str(body.get("base") or "").strip().rstrip("/")
    if not base.startswith(("https://", "http://")):
        raise SettingsError("the gateway URL must start with https://")
    topo = str(body.get("topology") or "cdp-proxy-api").strip().strip("/")
    if "/cdp-proxy" in base:  # a pasted endpoint URL: keep the part before the topology
        base, rest = base.split("/cdp-proxy", 1)
        if not body.get("topology"):
            topo = "cdp-proxy" + rest.split("/", 1)[0]
    if not re.match(r"^[\w.-]+$", topo):
        raise SettingsError("bad topology name")
    services = [s for s in (body.get("services") or []) if s in HUB_PATHS]
    if not services:
        raise SettingsError("pick at least one service")
    name = str(body.get("name") or base.rsplit("/", 1)[-1] or "hub").strip()
    root = f"{base}/{topo}"
    out = []
    for svc in services:
        src = {"service": svc, "name": name, "url": root + HUB_PATHS[svc], "auth": body.get("auth") or "basic", "user": body.get("user"), "secret": body.get("secret"), "ca_file": body.get("ca_file")}
        if svc == "kafka" and body.get("smm", True):
            src["smm_url"] = root + "/smm-api"
        out.append(src)
    return out


def gateway_sources(env=os.environ) -> list[dict]:
    """DFM_GATEWAY_URL: one Knox gateway for everything, one connection per service in DFM_GATEWAY_SERVICES
    (default all). Signs in with DFM_USER + DFM_PASSWORD, or DFM_TOKEN (cdp-proxy-token)."""
    url = (env.get("DFM_GATEWAY_URL") or "").strip()
    if not url:
        return []
    wanted = [s.strip().lower() for s in (env.get("DFM_GATEWAY_SERVICES") or "").split(",") if s.strip()] or list(HUB_PATHS)
    token = bool((env.get("DFM_TOKEN") or "").strip()) and not (env.get("DFM_PASSWORD") or "").strip()
    body = {"base": url, "services": wanted, "auth": "bearer" if token else "basic", "name": (env.get("DFM_GATEWAY_NAME") or "").strip() or None}
    if token and "/cdp-proxy" not in url:
        body["topology"] = "cdp-proxy-token"
    srcs = hub_sources(body)
    for s in srcs:  # secrets come from DFM_PASSWORD / DFM_TOKEN, never stored
        s.pop("secret", None)
        s.pop("user", None)
    return srcs


def test_connection(rec: dict, env=os.environ) -> dict:
    """Run the connection's collector once, now, without saving it."""
    cols, _, problems = srcmod.build([dict(rec, enabled=True)], env, env.get("DFM_CA_FILE") or None)
    if problems:
        return {"ok": False, "error": problems[0].split(":", 1)[-1].strip()}
    c, out = cols[0], {}

    def run():
        t0 = time.time()
        try:
            assets, edges, services = c.collect(time.time())
            out.update(ok=True, items=len(assets), links=len(edges or []), services=len(services or []), sample=[a["name"] for a in assets[:5]] + [s["name"] for s in (services or [])[:5]])
        except Exception as e:  # noqa: BLE001 - reported to the user as the test result
            out.update(ok=False, error=str(e).replace("answered None", "did not answer (check the URL, network and CA file)"))
        out["took_ms"] = int((time.time() - t0) * 1000)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(TEST_TIMEOUT)
    return out or {"ok": False, "error": f"no answer within {TEST_TIMEOUT} s"}
