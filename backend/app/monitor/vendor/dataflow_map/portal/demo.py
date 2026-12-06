"""
Demo data: a made-up telecom cluster that looks and moves like a real one.

- Loaded and removed as a unit. Every row it writes has source='demo' and an id starting with
  'demo:', so removing it (button on the Data sources page, POST /api/v1/demo, or
  `python run_portal.py demo remove`) deletes exactly the demo rows and nothing live.
- Sizes: small (12 pipelines), medium (60), telecom (400 pipelines, ~1,500 batch jobs and a
  stream of Impala queries; several thousand assets) to try the portal at operator scale.
- It goes through the same store, pipeline grouping and API as live data, so what works with the
  demo works with the cluster. It only knows nothing about your real jobs.
- Deterministic: the same size gives the same pipelines (seeded), so it survives a restart.
"""
import math
import random
import time

from .model import asset

SIZES = {
    "small":   {"pipelines": 12,  "batch_jobs": 25,   "queries": 15},
    "medium":  {"pipelines": 60,  "batch_jobs": 200,  "queries": 60},
    "telecom": {"pipelines": 400, "batch_jobs": 1500, "queries": 300},
}
SEED = 20261204

DOMAINS = [
    ("CDR mediation", "cdr", 45000), ("Fraud detection", "fraud", 12000), ("SIM swap alerts", "simswap", 800),
    ("Roaming usage", "roaming", 6000), ("RAN KPI probes", "ran_kpi", 30000), ("Core network events", "core_evt", 25000),
    ("Real-time campaign", "campaign", 4000), ("IoT telemetry", "iot", 20000), ("Customer 360 updates", "cust360", 1500),
    ("Billing events", "billing", 9000), ("Network faults", "faults", 400), ("Data usage alerts", "usage", 7000),
    ("VoLTE quality", "volte", 5000), ("5G slice monitoring", "slice5g", 3500), ("Prepaid top-ups", "topup", 1200),
    ("Churn signals", "churn", 600), ("Location analytics", "location", 15000), ("SMS firewall", "smsfw", 3000),
    ("Interconnect billing", "interconnect", 2500), ("Device activations", "devices", 300),
]
BATCH = [("Daily revenue assurance", "rev_assure"), ("Nightly usage rollup", "usage_rollup"),
         ("Weekly churn model", "churn_model"), ("Monthly invoice run", "invoice"), ("Network capacity plan", "capacity"),
         ("Subscriber master sync", "sub_master"), ("Regulatory retention", "retention"), ("Tariff analytics", "tariff")]
REGIONS = ["North", "South", "East", "West", "Central", "Metro", "Coastal", "Highlands"]
TEAMS = ["network-analytics", "fraud-ops", "marketing-data", "billing-eng", "noc", "iot-platform", "cx-analytics"]
USERS = ["svc_etl", "svc_stream", "analyst1", "dsci_team", "svc_billing", "noc_ops"]
QUEUES = ["root.streaming", "root.batch", "root.adhoc", "root.default"]

SERVICES = [("cm", "Cloudera Manager"), ("nifi", "NiFi"), ("kafka", "Kafka"), ("smm", "Streams Messaging Manager"),
            ("ssb", "SQL Stream Builder"), ("flink", "Flink"), ("yarn", "YARN"), ("spark", "Spark"),
            ("impala", "Impala"), ("hive", "Hive"), ("oozie", "Oozie"), ("atlas", "Atlas"), ("ranger", "Ranger"),
            ("ozone", "Ozone"), ("knox", "Knox")]


class Demo:
    def __init__(self, size="small"):
        if size not in SIZES:
            raise ValueError(f"unknown demo size '{size}' (small, medium, telecom)")
        self.size = size
        self.cfg = SIZES[size]
        self.rng = random.Random(SEED)
        self.nodes = {}          # id -> model dict (static params + live values)
        self.edges = []          # (src, dst, origin)
        self.flows = []          # per pipeline: ordered list of node ids, upstream first
        self.incidents = {}      # node id -> {"type", "until"}
        self.batch = []          # standalone batch apps (rotate)
        self.queries = []
        self.qseq = 0
        self.last = time.time()
        self._build()

    # ---------------- topology ----------------
    def _node(self, nid, kind, name, pipe, rate=0.0, **kw):
        n = {"id": nid, "kind": kind, "name": name, "pipe": pipe, "rate": rate, "phase": self.rng.random() * 6.28,
             "period": self.rng.uniform(600, 1800), "lag": 0.0, "queued": 0, "total": 0.0, **kw}
        self.nodes[nid] = n
        return nid

    def _edge(self, a, b):
        self.edges.append((a, b, "demo"))

    def _build(self):
        r = self.rng
        n = self.cfg["pipelines"]
        self._telco()
        for i in range(1, n):
            if i % 10 in (3, 7, 9):
                self._batch_pipeline(i)
            else:
                self._stream_pipeline(i)
        # a few that are switched off, as on any real cluster
        for p in r.sample(range(1, n), max(1, n // 25)):
            for nid in self.flows[p]:
                self.nodes[nid]["stopped"] = True
        for i in range(self.cfg["batch_jobs"]):
            self.batch.append(self._new_batch(i, fresh=True))
        for _ in range(self.cfg["queries"]):
            self.queries.append(self._new_query(fresh=True))
        # a few problems already going on when the demo starts
        now = time.time()
        for flow in r.sample(self.flows[1:], max(2, n // 30)):
            nid = r.choice([x for x in flow if self.nodes[x]["kind"] in ("ssb_job", "flink_job", "kafka_topic", "nifi_flow")]
                           or flow)
            if not self.nodes[nid].get("stopped"):
                typ = {"kafka_topic": "lag", "nifi_flow": "backpressure"}.get(self.nodes[nid]["kind"], "failed")
                self.incidents[nid] = {"type": typ, "until": now + r.uniform(120, 900), "since": now}
        self.ups, self.downs = {}, {}
        for a, b, _ in self.edges:
            self.downs.setdefault(a, []).append(b)
            self.ups.setdefault(b, []).append(a)

    def _label(self, i, names):
        base = names[i % len(names)]
        return base[0] if i < len(names) else f"{base[0]} · {REGIONS[(i // len(names)) % len(REGIONS)]}" + (
            f" {i // (len(names) * len(REGIONS)) + 1}" if i >= len(names) * len(REGIONS) else ""), base

    def _telco(self):
        """The pipeline the detailed data flow map shows (opens that map on drill-down)."""
        p, ids = "Telco CDR fraud & campaigns", []
        pl = dict(pipe=p, owner="fraud-ops", map="telco-demo")
        ids.append(self._node("demo:nifi:telco", "nifi_flow", "TelcoCDRDemo v3", rate=18000, split=True, **pl))
        for t in ("cdr_voice", "cdr_sms", "cdr_data"):
            ids.append(self._node(f"demo:kafka:{t}", "kafka_topic", t, **pl))
            self._edge(ids[0], f"demo:kafka:{t}")
        ids.append(self._node("demo:ssb:enrich", "ssb_job", "Telco_CDR_Enrichment", **pl))
        for t in ("cdr_voice", "cdr_sms", "cdr_data"):
            self._edge(f"demo:kafka:{t}", "demo:ssb:enrich")
        ids.append(self._node("demo:table:telcort_sources.cdr_enriched", "table", "telcort_sources.cdr_enriched", **pl))
        self._edge("demo:ssb:enrich", ids[-1])
        ids.append(self._node("demo:kafka:cdr_enriched", "kafka_topic", "cdr_enriched", **pl))
        self._edge("demo:ssb:enrich", ids[-1])
        for job, tab, keep in (("Telco_Fraud_Detection", "telcort_fraud.fraud_alerts", 0.002),
                               ("Telco_Realtime_Campaign", "telcort_marketing_campaign.campaign_events", 0.01)):
            j = self._node(f"demo:ssb:{job}", "ssb_job", job, keep=keep, **pl)
            t = self._node(f"demo:table:{tab}", "table", tab, **pl)
            self._edge("demo:kafka:cdr_enriched", j)
            self._edge(j, t)
            ids += [j, t]
        self.flows.append(ids)

    def _stream_pipeline(self, i):
        r = self.rng
        (label, (dname, slug, rate)) = self._label(i, DOMAINS)
        sfx = f"_{i:03d}"
        own = TEAMS[i % len(TEAMS)]
        pl = dict(pipe=label, owner=own)
        rate = rate * r.uniform(0.3, 1.4)
        db = f"{own.replace('-', '_')}"
        ids = [self._node(f"demo:nifi:{slug}{sfx}", "nifi_flow", f"Ingest {label}", rate=rate, **pl)]
        raw = self._node(f"demo:kafka:{slug}_raw{sfx}", "kafka_topic", f"{slug}_raw{sfx}", **pl)
        self._edge(ids[0], raw)
        jk = "ssb_job" if i % 2 else "flink_job"
        enr = self._node(f"demo:{jk}:{slug}_enrich{sfx}", jk, f"{slug.title()}_Enrich{sfx}", **pl)
        out = self._node(f"demo:kafka:{slug}_enriched{sfx}", "kafka_topic", f"{slug}_enriched{sfx}", **pl)
        t1 = self._node(f"demo:table:{db}.{slug}_enriched{sfx}", "table", f"{db}.{slug}_enriched{sfx}", **pl)
        self._edge(raw, enr)
        self._edge(enr, out)
        self._edge(enr, t1)
        ids += [raw, enr, out, t1]
        if r.random() < 0.7:
            det = self._node(f"demo:{jk}:{slug}_detect{sfx}", jk, f"{slug.title()}_Detect{sfx}", keep=r.uniform(0.001, 0.05), **pl)
            t2 = self._node(f"demo:table:{db}.{slug}_alerts{sfx}", "table", f"{db}.{slug}_alerts{sfx}", **pl)
            self._edge(out, det)
            self._edge(det, t2)
            ids += [det, t2]
        self.flows.append(ids)

    def _batch_pipeline(self, i):
        r = self.rng
        (label, (bname, slug)) = self._label(i, BATCH)
        sfx = f"_{i:03d}"
        own = TEAMS[(i + 3) % len(TEAMS)]
        pl = dict(pipe=label, owner=own)
        ok = "airflow_dag" if i % 2 else "oozie_workflow"
        ids = [self._node(f"demo:{ok}:{slug}{sfx}", ok, f"{slug}{sfx}", **pl)]
        db = own.replace("-", "_")
        src = self._node(f"demo:table:{db}.{slug}_input{sfx}", "table", f"{db}.{slug}_input{sfx}", **pl)
        ids.append(src)
        prev = src
        for step in ("prepare", "aggregate")[: 1 + (r.random() < 0.6)]:
            a = self._node(f"demo:spark:{slug}_{step}{sfx}", "spark_app", f"{slug}_{step}{sfx}", rate=r.uniform(2e4, 3e5), **pl)
            t = self._node(f"demo:table:{db}.{slug}_{step}d{sfx}", "table", f"{db}.{slug}_{step}d{sfx}", **pl)
            self._edge(ids[0], a)
            self._edge(prev, a)
            self._edge(a, t)
            ids += [a, t]
            prev = t
        self.flows.append(ids)

    def _new_batch(self, i, fresh=False):
        r = self.rng
        now = time.time()
        dur = r.uniform(60, 3600)
        start = now - r.uniform(0, dur * (2 if fresh else 0.05))
        kind = "spark_app" if r.random() < 0.8 else "yarn_app"
        name = (f"{r.choice(['adhoc', 'report', 'etl', 'ml', 'export'])}_{r.choice([d[1] for d in DOMAINS])}_{i:04d}")
        return {"id": f"demo:yarn:application_1733300000000_{i:05d}", "kind": kind, "name": name,
                "user": r.choice(USERS), "queue": r.choice(QUEUES), "start": start, "dur": dur,
                "fail": r.random() < 0.04, "mem": r.choice([4096, 8192, 16384, 32768]), "cores": r.choice([2, 4, 8, 16]),
                "app_type": "SPARK" if kind == "spark_app" else r.choice(["MAPREDUCE", "TEZ"])}

    def _new_query(self, fresh=False):
        r = self.rng
        self.qseq += 1
        now = time.time()
        dur = r.choice([0.4, 1, 2, 5, 12, 40, 400]) * r.uniform(0.5, 1.5)
        start = now - (r.uniform(0, dur * 3) if fresh else 0)
        tbl = r.choice([d[1] for d in DOMAINS])
        stmt = r.choice([f"SELECT region, COUNT(*) FROM {tbl}_enriched WHERE event_time > now() - INTERVAL 1 HOUR GROUP BY region",
                         f"SELECT * FROM {tbl}_alerts ORDER BY ts DESC LIMIT 100",
                         f"SELECT msisdn, SUM(bytes) FROM {tbl}_enriched GROUP BY msisdn ORDER BY 2 DESC LIMIT 20",
                         f"COMPUTE STATS {tbl}_enriched"])
        return {"id": f"demo:impala:q{self.qseq:07d}", "start": start, "dur": dur, "user": r.choice(USERS),
                "stmt": stmt, "fail": r.random() < 0.03, "rows": int(r.uniform(1, 5e6))}

    # ---------------- live values ----------------
    def _wave(self, n, now):
        return max(0.0, 1 + 0.25 * math.sin(now / n["period"] * 6.28 + n["phase"]) + self.rng.uniform(-0.05, 0.05))

    def _incidents(self, now, dt):
        r = self.rng
        self.incidents = {k: v for k, v in self.incidents.items() if v["until"] > now}
        # about one new incident per 40 pipelines per minute
        expected = len(self.flows) / 40 * dt / 60
        for _ in range(int(expected) + (r.random() < expected % 1)):
            flow = r.choice(self.flows)
            nid = r.choice(flow)
            n = self.nodes[nid]
            if n.get("stopped") or nid in self.incidents:
                continue
            typ = {"nifi_flow": r.choice(["backpressure", "bulletins"]), "kafka_topic": "lag",
                   "ssb_job": r.choice(["failed", "restarting"]), "flink_job": r.choice(["failed", "restarting"]),
                   "spark_app": "failed", "oozie_workflow": "failed", "airflow_dag": "failed"}.get(n["kind"])
            if typ:
                self.incidents[nid] = {"type": typ, "until": now + r.uniform(90, 420), "since": now}

    def tick(self, now=None):
        """Advance the simulation. Returns (updates, batch_assets) for the store."""
        now = now or time.time()
        dt = max(1.0, min(120.0, now - self.last))
        self.last = now
        self._incidents(now, dt)
        updates = []
        for flow in self.flows:
            vals = {}
            for nid in flow:
                n = self.nodes[nid]
                inc = self.incidents.get(nid, {}).get("type")
                ins = [vals[s] / (len(self.downs[s]) if self.nodes[s].get("split") else 1)
                       for s in self.ups.get(nid, ()) if s in vals]
                st, m = "ok", {}
                if n.get("stopped"):
                    vals[nid] = 0.0
                    updates.append((nid, "idle", {"in_rate": 0, "out_rate": 0, "errors": 0}))
                    continue
                k = n["kind"]
                if k == "nifi_flow":
                    out = n["rate"] * self._wave(n, now)
                    q = 40 + out * 0.02 * self.rng.uniform(0.5, 1.5)
                    if inc == "backpressure":
                        q, out, st = 9000 + self.rng.uniform(0, 900), out * 0.4, "warn"
                    err = 0
                    if inc == "bulletins":
                        err, st = int(self.rng.uniform(1, 12)), "warn"
                    m = {"in_rate": out * 1.0, "out_rate": out, "queued": int(q), "queued_pct": min(100, q / 100),
                         "errors": err, "processors_running": 14, "processors_invalid": 0}
                elif k == "kafka_topic":
                    inn = sum(ins)
                    downstream_failed = any(self.incidents.get(d, {}).get("type") == "failed"
                                            for d in self.downs.get(nid, ()))
                    if downstream_failed or inc == "lag":
                        n["lag"] += inn * dt * (1 if downstream_failed else 0.3)
                    else:
                        n["lag"] = max(inn * self.rng.uniform(0.2, 1.5), n["lag"] * 0.5)
                    st = "warn" if n["lag"] > max(5000, inn * 10) else "ok"
                    out = inn
                    m = {"in_rate": inn, "out_rate": 0 if downstream_failed else inn, "lag": int(n["lag"]),
                         "partitions": 12 if inn > 5000 else 6, "consumers": 1 + (inn > 0)}
                elif k in ("ssb_job", "flink_job"):
                    inn = sum(ins)
                    out = inn * n.get("keep", 0.98)
                    state = "RUNNING"
                    if inc == "failed":
                        st, out, inn, state = "fail", 0.0, 0.0, "FAILED"
                    elif inc == "restarting":
                        st, out, state = "warn", out * 0.3, "RESTARTING"
                    m = {"in_rate": inn, "out_rate": out, "state": state, "checkpoint_ms": int(self.rng.uniform(200, 3000)),
                         "backpressure_pct": int(self.rng.uniform(0, 15)), "restarts": 1 if inc == "restarting" else 0}
                elif k in ("oozie_workflow", "airflow_dag"):
                    state = "FAILED" if inc == "failed" else ("RUNNING" if (now // 600) % 3 == 0 else "SUCCEEDED")
                    st = "fail" if state == "FAILED" else "ok"      # between runs, last run succeeded
                    out = 1.0 if state == "RUNNING" else 0.0
                    m = {"state": state, "last_run_s": int(self.rng.uniform(300, 2400))}
                elif k == "spark_app":
                    up = [s for s in self.ups.get(nid, ()) if self.nodes[s]["kind"] in ("oozie_workflow", "airflow_dag")]
                    running = any(vals.get(s, 0) > 0 for s in up)
                    if inc == "failed":
                        st, out, state = "fail", 0.0, "FAILED"
                    else:
                        st, state = ("ok", "RUNNING") if running else ("idle", "FINISHED")
                        out = n["rate"] * self._wave(n, now) if running else 0.0
                    m = {"in_rate": out, "out_rate": out, "state": state, "executors": 12 if running else 0}
                elif k == "table":
                    out = sum(ins)
                    n["total"] += out * dt
                    m = {"in_rate": out, "rows_written": int(n["total"]), "files": 40 + int(n["total"] / 5e6)}
                    st = "ok" if out > 0 else "idle"
                else:
                    out = 0.0
                vals[nid] = out
                if inc == "failed" and k in ("ssb_job", "flink_job", "spark_app", "oozie_workflow", "airflow_dag"):
                    m["error"] = self._error_text(k)
                updates.append((nid, st, {kk: (round(v, 2) if isinstance(v, float) else v) for kk, v in m.items()}))
        return updates, self._transient(now)

    def _error_text(self, kind):
        return self.rng.choice({
            "ssb_job": ["java.lang.OutOfMemoryError: Java heap space", "Kafka consumer group rebalance timed out",
                        "Checkpoint expired before completing"],
            "flink_job": ["TaskManager lost (container killed by YARN for exceeding memory limits)",
                          "Checkpoint expired before completing"],
            "spark_app": ["Job aborted due to stage failure: ExecutorLostFailure", "AnalysisException: Table not found"],
            "oozie_workflow": ["Action spark-node failed: JA018"],
            "airflow_dag": ["Task aggregate_daily failed after 3 retries"],
        }.get(kind, ["failed"]))

    def _transient(self, now):
        out = []
        for i, b in enumerate(self.batch):
            age = now - b["start"]
            if age > b["dur"] + self.rng.uniform(600, 3600):
                b = self.batch[i] = self._new_batch(i)
                b["start"] = now
                age = 0
            if age < 15:
                state, final = "ACCEPTED", "UNDEFINED"
            elif age < b["dur"]:
                state, final = "RUNNING", "UNDEFINED"
            else:
                state, final = ("FAILED", "FAILED") if b["fail"] else ("FINISHED", "SUCCEEDED")
            st = {"ACCEPTED": "ok", "RUNNING": "ok", "FAILED": "fail", "FINISHED": "idle"}[state]
            prog = min(100, int(age / b["dur"] * 100)) if state == "RUNNING" else (100 if final == "SUCCEEDED" else 0)
            out.append(asset(b["id"], b["kind"], b["name"], st, "demo", "demo-batch", owner=b["user"], started=b["start"],
                             metrics={"progress": prog, "memory_mb": b["mem"] if state == "RUNNING" else 0,
                                      "vcores": b["cores"] if state == "RUNNING" else 0,
                                      "elapsed_s": int(min(age, b["dur"]))},
                             attrs={"state": state, "final_status": final, "queue": b["queue"], "user": b["user"],
                                    "app_type": b["app_type"]}))
        keep = []
        for q in self.queries:
            age = now - q["start"]
            if age > q["dur"] + 600:
                q = self._new_query()
            keep.append(q)
        self.queries = keep
        for q in self.queries:
            age = now - q["start"]
            state = "RUNNING" if age < q["dur"] else ("EXCEPTION" if q["fail"] else "FINISHED")
            st = {"RUNNING": "warn" if age > 300 else "ok", "EXCEPTION": "fail", "FINISHED": "idle"}[state]
            out.append(asset(q["id"], "impala_query", q["stmt"][:80], st, "demo", "demo-batch", owner=q["user"],
                             started=q["start"], metrics={"elapsed_s": round(min(age, q["dur"]), 1),
                                                          "rows": q["rows"] if state == "FINISHED" else 0},
                             attrs={"state": state, "user": q["user"], "statement": q["stmt"]}))
        return out

    # ---------------- store records ----------------
    def topology_assets(self):
        out = []
        for n in self.nodes.values():
            attrs = {"pipeline": n["pipe"]}
            if n.get("map"):
                attrs["map"] = n["map"]
            out.append(asset(n["id"], n["kind"], n["name"], "idle" if n.get("stopped") else "ok", "demo", "demo",
                             owner=n.get("owner", ""), attrs=attrs))
        return out

    def services(self, now=None):
        now = now or time.time()
        out = []
        for sid, name in SERVICES:
            bad = (sid == "kafka" and any(v["type"] == "lag" for v in self.incidents.values())) or \
                  (sid == "yarn" and int(now // 300) % 7 == 3)
            out.append({"id": "demo:" + sid, "name": name, "kind": sid, "status": "warn" if bad else "ok",
                        "health": "CONCERNING" if bad else "GOOD",
                        "detail": ("Consumer lag above threshold on some topics" if sid == "kafka" and bad else
                                   "Queue root.batch at 92% of capacity" if bad else "")})
        return out

    def history(self, pipelines, hours=2, step=60, now=None):
        """Back-filled sparkline points for freshly loaded demo pipelines."""
        now = now or time.time()
        pts = []
        for p in pipelines:
            base = p["throughput"] or 0.0
            ph = self.rng.random() * 6
            for k in range(int(hours * 3600 / step), 0, -1):
                ts = now - (now % step) - k * step
                v = base * max(0, 1 + 0.25 * math.sin(ts / 1200 + ph) + self.rng.uniform(-0.05, 0.05))
                pts.append((p["id"], ts, round(v, 2), p["lag"] * self.rng.uniform(0.5, 1.2), 0, "demo"))
        return pts

