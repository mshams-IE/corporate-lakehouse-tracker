"""
Pipelines from links.

Collectors record links (edges) between assets: a NiFi flow writes a Kafka topic, an SSB job reads
that topic and writes a table, and so on. Everything that is connected forms one pipeline. That is
how the portal covers every job on the cluster without anyone listing pipelines by hand.

Link sources today: what each collector can see itself (NiFi processor settings, SSB job SQL).
Milestone 2 adds Atlas lineage as another link source, through the same edges table.
"""
import json
import time

from .model import PIPELINE_ROOTS, TRANSIENT, worst

ANCHOR_ORDER = {"nifi_flow": 0, "airflow_dag": 1, "oozie_workflow": 2, "ssb_job": 3, "flink_job": 4,
                "spark_app": 5, "kafka_topic": 6, "table": 7}


class _UF:
    def __init__(self):
        self.p = {}

    def find(self, x):
        p = self.p
        p.setdefault(x, x)
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def regroup(store, now=None, step_s=30):
    """Recompute pipelines from assets + edges, write them, add a metric point per pipeline.
    Returns {pipeline_id: (old_status, new_status, name)} for pipelines whose status changed."""
    now = now or time.time()
    rows = store.q("SELECT id, kind, name, status, source, owner, metrics, attrs FROM assets")
    assets = {r["id"]: r for r in rows}
    edges = store.q("SELECT src, dst FROM edges")
    uf = _UF()
    linked = set()
    for e in edges:
        uf.union(e["src"], e["dst"])
        linked.add(e["src"])
        linked.add(e["dst"])
    # explicit grouping (a NiFi tag or a configured label) joins assets that have no links yet
    for aid, a in assets.items():
        attrs = json.loads(a["attrs"] or "{}")
        a["_attrs"] = attrs
        a["_metrics"] = json.loads(a["metrics"] or "{}")
        if attrs.get("pipeline"):
            uf.union("label:" + attrs["pipeline"], aid)
            linked.add(aid)
    groups = {}
    for aid, a in assets.items():
        if a["kind"] in TRANSIENT and aid not in linked:
            continue
        groups.setdefault(uf.find(aid), []).append(a)

    prev = {r["id"]: (r["status"], r["name"]) for r in store.q("SELECT id, status, name FROM pipelines")}
    pipelines, assign, points, changed = [], [], [], {}
    for members in groups.values():
        kinds = {m["kind"] for m in members}
        if len(members) < 2 and not (kinds & PIPELINE_ROOTS):
            continue    # a lone topic / table / batch app: listed under jobs, not a pipeline
        labels = [m["_attrs"].get("pipeline") for m in members if m["_attrs"].get("pipeline")]
        anchor = min(members, key=lambda m: (ANCHOR_ORDER.get(m["kind"], 9), m["name"].lower(), m["id"]))
        name = labels[0] if labels else anchor["name"]
        pid = "p:" + (("label:" + labels[0]) if labels else anchor["id"])
        st = worst(m["status"] for m in members)
        ingest = [m for m in members if m["kind"] == "nifi_flow"]
        topics = [m for m in members if m["kind"] == "kafka_topic"]
        procs = [m for m in members if m["kind"] in ("ssb_job", "flink_job", "spark_app")]
        base = ingest or topics or procs
        key = "out_rate" if (ingest or not topics) else "in_rate"
        thr = sum(float(m["_metrics"].get(key) or 0) for m in base)
        lag = max([float(m["_metrics"].get("lag") or 0) for m in members] or [0])
        err = sum(float(m["_metrics"].get("errors") or 0) for m in members)
        kc = {}
        for m in members:
            kc[m["kind"]] = kc.get(m["kind"], 0) + 1
        services = sorted({m["kind"].split("_")[0] for m in members})
        src = "demo" if all(m["source"] == "demo" for m in members) else "live"
        maps = [m["_attrs"].get("map") for m in members if m["_attrs"].get("map")]
        owners = [m["owner"] for m in members if m["owner"]]
        pipelines.append({"id": pid, "name": name, "status": st, "source": src, "n_assets": len(members),
                          "n_fail": sum(m["status"] == "fail" for m in members),
                          "n_warn": sum(m["status"] == "warn" for m in members),
                          "throughput": round(thr, 3), "lag": lag, "errors": err, "kinds": kc,
                          "services": services, "owner": owners[0] if owners else "",
                          "map": maps[0] if maps else ""})
        assign += [(m["id"], pid) for m in members]
        points.append((pid, thr, lag, err, src))
        if pid in prev and prev[pid][0] != st:
            changed[pid] = (prev[pid][0], st, name)
    store.save_pipelines(pipelines, assign, points, now, step_s)
    return changed
