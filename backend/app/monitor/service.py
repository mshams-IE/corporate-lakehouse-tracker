"""Live monitoring add-on: live health of each use case's pipelines, from the Cluster Monitor engine.

Off unless TRACKER_LIVE_MONITORING is true. While it's off, nothing here runs: no thread, no files,
no calls to the cluster, and the /api/monitor routes answer only {"enabled": false}.

While it's on, everything stays apart from the rest of the app:
- the engine runs in its own thread and writes only to TRACKER_DATA_DIR/monitor/monitor.db (its own SQLite file);
- the links between use cases and pipelines live in TRACKER_DATA_DIR/monitor/links.json;
- the cluster is read with GET calls only, through connections a Manager adds on Live cluster -> Data sources
  (TRACKER_DATA_DIR/monitor/settings.json, 0600; secrets never sent back), plus DFM_SOURCES / DFM_SOURCES_FILE
  or one gateway in DFM_GATEWAY_URL (same format as Cluster Monitor, see vendor/dataflow_map/portal/sources.py).

With no sources configured (or TRACKER_LIVE_DEMO=on), demo pipelines for the sample use cases are shown.
"""

import json
import logging
import os
import threading
import time
from pathlib import Path

from app.config import get_settings
from app.monitor import connections, demo_feed
from app.monitor.vendor.dataflow_map.portal import api
from app.monitor.vendor.dataflow_map.portal import lineage
from app.monitor.vendor.dataflow_map.portal import sources as srcmod
from app.monitor.vendor.dataflow_map.portal.engine import SERIES_STEP, Engine
from app.monitor.vendor.dataflow_map.portal.model import KINDS, RANK, STAGES, TRANSIENT, worst
from app.monitor.vendor.dataflow_map.portal.settings import Settings, SettingsError
from app.monitor.vendor.dataflow_map.portal.store import Store

logger = logging.getLogger(__name__)

LINK_KINDS = {
    "pipeline": "Pipeline",
    "nifi_flow": "NiFi process group",
    "ssb_project": "SSB project",
    "ssb_job": "SSB job",
    "flink_job": "Flink job",
    "kafka_topic": "Kafka topic",
    "spark_app": "Spark app",
    "yarn_app": "YARN app",
    "oozie_workflow": "Oozie workflow",
    "airflow_dag": "Airflow DAG",
    "table": "Table",
    "any": "Any asset",
}
MAX_LINKS = 20
MAX_ASSETS = 80
MAX_PIPELINE_ASSETS = 150
STATUS_ORDER = ("fail", "warn", "ok", "idle")


SWITCH_FILE = "live_monitoring.json"


def _switch_path() -> Path:
    return Path(get_settings().tracker_data_dir) / SWITCH_FILE


def saved_switch() -> bool | None:
    """The on/off a Manager saved in Settings, or None when nobody has (then the env var decides)."""
    try:
        value = json.loads(_switch_path().read_text(encoding="utf-8")).get("enabled")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, bool) else None


def enabled() -> bool:
    saved = saved_switch()
    return bool(get_settings().tracker_live_monitoring) if saved is None else saved


def switch_info() -> dict:
    saved = saved_switch()
    return {"enabled": enabled(), "source": "env" if saved is None else "settings", "env_default": bool(get_settings().tracker_live_monitoring)}


def set_switch(on: bool) -> dict:
    """Save the Settings switch and start or stop the monitor now, without a restart."""
    path = _switch_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"enabled": bool(on)}), encoding="utf-8")
    os.replace(tmp, path)
    if on:
        start()
    else:
        stop()
    return switch_info()


def _glob(pattern: str) -> str:
    """User pattern (case-insensitive, * and ?) to a SQLite GLOB on lower(name)."""
    p = pattern.strip().lower()
    return p.replace("[", "[[]") if "*" in p or "?" in p else p


class Monitor:
    def __init__(self, data_dir: Path, env=os.environ):
        self.dir = Path(data_dir) / "monitor"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.links_path = self.dir / "links.json"
        self.lock = threading.Lock()
        self.store = Store(str(self.dir / "monitor.db"))
        self.env = env
        self.settings = Settings(str(self.dir))  # connections saved from the app (settings.json, 0600)
        self.problems: list[str] = []
        self.describe: dict = {}
        self.env_sources: list[dict] = []
        self.env_problems: list[str] = []
        try:
            self.env_sources = list(srcmod.load(env) or []) + [srcmod.normalize(s) for s in connections.gateway_sources(env)]
        except (srcmod.SourceError, SettingsError) as e:
            self.env_problems = [f"environment: {e}"]
        self.engine = Engine(self.store, collectors=[], log=logger.info)
        self.demo = False
        self._remove_usecase_demo()
        self.rebuild()
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None

    # ---------------- connections ----------------
    def rebuild(self) -> None:
        """(Re)create the collectors from environment + saved connections. Applies at once, no restart."""
        cols, describe, problems = srcmod.build(self.env_sources + self.settings.sources(), self.env, self.env.get("DFM_CA_FILE") or None)
        self.describe, self.problems = describe, self.env_problems + problems
        self.engine.set_collectors(cols, self.problems)
        mode = (get_settings().tracker_live_demo or "auto").lower()
        demo = mode == "on" or (mode == "auto" and not cols)
        if demo and not self.demo:
            self.demo = True
            self._demo_step(time.time(), backfill=True)
        elif not demo and self.demo:
            self.demo = False
            self._remove_usecase_demo()
            lineage.regroup(self.store, time.time(), SERIES_STEP)

    def _remove_usecase_demo(self) -> None:
        """Take out the sample use cases' pipelines only (Cluster Monitor's own demo data stays)."""
        with self.store.write_lock:
            c = self.store.conn()
            c.execute("DELETE FROM assets WHERE collector=?", (demo_feed.COLLECTOR,))
            c.execute("DELETE FROM edges WHERE collector=?", (demo_feed.COLLECTOR,))
            c.execute("DELETE FROM services WHERE id IN (%s)" % ",".join("?" * len(demo_feed.SERVICES)), ["demo:" + s[0] for s in demo_feed.SERVICES])
            c.commit()
            self.store._bump()

    def env_names(self) -> set[str]:
        return {srcmod.collector_name(s) for s in self.env_sources}

    def sources_view(self) -> dict:
        base = api.sources(self.store, self.engine, self.describe)
        return {
            **base,
            "mode": self.mode(),
            "usecase_demo": self.demo,
            "connections": [Settings.public(x) for x in self.settings.sources()],
            "environment": [{**Settings.public(x, "environment"), "url": x.get("url")} for x in self.env_sources],
            "problems": self.problems,
            "services": connections.SERVICE_LABELS,
        }

    def save_connection(self, raw: dict) -> dict:
        rec = self.settings.upsert(raw, self.env_names())
        self.rebuild()
        return Settings.public(rec)

    def add_hub(self, body: dict) -> list[dict]:
        saved = [Settings.public(self.settings.upsert(src, self.env_names())) for src in connections.hub_sources(body)]
        self.rebuild()
        return saved

    def delete_connection(self, sid: str) -> None:
        self.settings.delete(sid)
        self.rebuild()

    def test_connection(self, raw: dict) -> dict:
        return connections.test_connection(self.settings.resolve(raw), self.env)

    def demo_action(self, action: str, size: str = "small") -> dict:
        if action == "remove":
            out = self.engine.remove_demo()
        else:
            out = self.engine.load_demo(size)
        if self.demo:  # keep the sample use cases' pipelines (they share the 'demo' source)
            self._demo_step(time.time(), backfill=True)
        return out

    # ---------------- cluster-wide pages (Cluster Monitor's own queries) ----------------
    def overview(self) -> dict:
        out = api.overview(self.store, self.engine)
        out["mode"] = self.mode()
        return out

    def pipelines(self, args: dict) -> dict:
        return api.pipelines(self.store, args)

    def jobs(self, args: dict) -> dict:
        out = api.jobs(self.store, args)
        for a in out["items"]:
            a["line"] = metric_line(a)
        return out

    def events(self, args: dict) -> dict:
        return api.events(self.store, args)

    def asset(self, aid: str) -> dict | None:
        a = api.asset_detail(self.store, aid)
        if a:
            a["line"] = metric_line(a)
        return a

    def pipeline_view(self, pid: str, cases: list[dict]) -> dict | None:
        """One pipeline in the same shape as a use case's Live tab, plus the use cases it feeds."""
        p = self.store.one("SELECT * FROM pipelines WHERE id=?", (pid,))
        if not p:
            return None
        p["kinds"] = json.loads(p.get("kinds") or "{}")
        p["services"] = json.loads(p.get("services") or "[]")
        rows = self.store.q(f"SELECT * FROM assets WHERE pipeline_id=? ORDER BY CASE status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END LIMIT {MAX_PIPELINE_ASSETS}", (pid,))
        assets = [self._decorate(r) for r in rows]
        linked = []
        for c in cases:
            links, _ = self.links_for(c["id"], c["name"])
            if links and pid in self._match(links)[1]:
                linked.append({"id": c["id"], "name": c["name"]})
        return {**self._view(assets, [pid]), "pipeline": p, "linked_cases": linked, "truncated": p.get("n_assets", 0) > len(assets)}

    # ---------------- background loop ----------------
    def _demo_step(self, now: float, backfill: bool = False) -> None:
        assets, edges, services = demo_feed.snapshot(now)
        changed = self.store.replace_snapshot(demo_feed.COLLECTOR, "demo", assets, edges, now)
        self.store.put_services(services, "demo", now)
        self.engine._events(changed, "demo", now)
        if backfill:
            lineage.regroup(self.store, now, SERIES_STEP)
            self.store.bulk_series(demo_feed.history(now, 6, SERIES_STEP))

    def start(self) -> None:
        if self.thread:
            return
        self.thread = threading.Thread(target=self._run, name="live-monitoring", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        next_demo = 0.0
        while not self.stop.is_set():
            now = time.time()
            try:
                if self.demo and now >= next_demo:
                    next_demo = now + 5
                    self._demo_step(now)
                self.engine.step(now)
            except Exception:  # the monitor must never take the app down
                logger.exception("live monitoring step failed")
            self.stop.wait(1.0)

    def shutdown(self) -> None:
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=5)

    # ---------------- links ----------------
    def _read_links(self) -> dict:
        try:
            data = json.loads(self.links_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def links_for(self, case_id: str, case_name: str) -> tuple[list[dict], bool]:
        """(links, saved): saved links, else the demo defaults for a sample use case."""
        stored = self._read_links().get(case_id)
        if stored is not None:
            return stored, True
        if self.demo:
            return demo_feed.DEMO_LINKS.get(case_name, []), False
        return [], False

    def save_links(self, case_id: str, links: list[dict]) -> list[dict]:
        clean = []
        for link in links[:MAX_LINKS]:
            kind, pattern = str(link.get("kind", "")), str(link.get("pattern", "")).strip()[:200]
            if kind in LINK_KINDS and pattern:
                clean.append({"kind": kind, "pattern": pattern})
        with self.lock:
            data = self._read_links()
            data[case_id] = clean
            tmp = self.links_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            os.replace(tmp, self.links_path)
        return clean

    # ---------------- reads ----------------
    def _match(self, links: list[dict]) -> tuple[list[dict], list[str]]:
        """Assets for a use case's links: the matched assets plus every member of their pipelines."""
        ids: dict[str, None] = {}
        pids: dict[str, None] = {}
        for link in links:
            kind, g = link.get("kind"), _glob(link.get("pattern", ""))
            if not g:
                continue
            if kind == "pipeline":
                rows = self.store.q("SELECT id FROM pipelines WHERE lower(name) GLOB ?", (g,))
                pids.update({r["id"]: None for r in rows})
                continue
            if kind == "ssb_project":
                sql, args = "SELECT id, pipeline_id FROM assets WHERE kind IN ('ssb_job','flink_job') AND lower(json_extract(attrs, '$.project')) GLOB ?", (g,)
            elif kind == "any":
                sql, args = "SELECT id, pipeline_id FROM assets WHERE lower(name) GLOB ?", (g,)
            else:
                sql, args = "SELECT id, pipeline_id FROM assets WHERE kind=? AND lower(name) GLOB ?", (kind, g)
            for r in self.store.q(sql + " LIMIT 200", args):
                ids[r["id"]] = None
                if r["pipeline_id"]:
                    pids[r["pipeline_id"]] = None
        rows = []
        if pids:
            ph = ",".join("?" * len(pids))
            rows += self.store.q(f"SELECT * FROM assets WHERE pipeline_id IN ({ph}) LIMIT {MAX_ASSETS}", list(pids))
        have = {r["id"] for r in rows}
        rest = [i for i in ids if i not in have][: max(0, MAX_ASSETS - len(rows))]
        if rest:
            ph = ",".join("?" * len(rest))
            rows += self.store.q(f"SELECT * FROM assets WHERE id IN ({ph})", rest)
        return [self._decorate(r) for r in rows], list(pids)

    @staticmethod
    def _decorate(r: dict) -> dict:
        r["metrics"] = json.loads(r.get("metrics") or "{}")
        r["attrs"] = json.loads(r.get("attrs") or "{}")
        r["kind_label"] = KINDS.get(r["kind"], (r["kind"],))[0]
        r["line"] = metric_line(r)
        return r

    def _series(self, pids: list[str], hours: float = 6) -> list[dict]:
        if not pids:
            return []
        ph = ",".join("?" * len(pids))
        return self.store.q(
            f"SELECT ts, SUM(throughput) throughput, MAX(lag) lag, SUM(errors) errors FROM series "
            f"WHERE pipeline_id IN ({ph}) AND ts > ? GROUP BY ts ORDER BY ts",
            list(pids) + [time.time() - hours * 3600],
        )

    def _view(self, assets: list[dict], pids: list[str]) -> dict:
        ids = [a["id"] for a in assets]
        edges = []
        events = []
        if ids:
            ph = ",".join("?" * len(ids))
            edges = self.store.q(f"SELECT src, dst FROM edges WHERE src IN ({ph}) AND dst IN ({ph})", ids + ids)
            pp = ",".join("?" * len(pids)) or "''"
            events = self.store.q(
                f"SELECT id, ts, severity, asset_id, message FROM events WHERE asset_id IN ({ph}) OR pipeline_id IN ({pp}) "
                f"ORDER BY id DESC LIMIT 30",
                ids + pids,
            )
        return {
            "status": worst(a["status"] for a in assets) if assets else None,
            "assets": assets,
            "edges": edges,
            "stages": list(STAGES),
            "series": self._series(pids),
            "events": events,
            "kpis": kpis(assets),
            "diagnosis": diagnose(assets),
            "mode": self.mode(),
        }

    def case_view(self, case_id: str, case_name: str) -> dict:
        links, saved = self.links_for(case_id, case_name)
        assets, pids = self._match(links)
        return {"id": case_id, "links": links, "links_saved": saved, **self._view(assets, pids)}

    def mode(self) -> str:
        live = bool(self.engine.collectors)
        demo = self.demo or bool(self.engine.demo)
        return "live+demo" if live and demo else "live" if live else "demo"

    def summary(self, cases: list[dict]) -> dict:
        out = []
        alerts = []
        for c in cases:
            links, _ = self.links_for(c["id"], c["name"])
            if not links:
                continue
            assets, pids = self._match(links)
            if not assets:
                out.append({**c, "status": "idle", "n_assets": 0, "headline": "No matching assets yet", "spark": []})
                continue
            st = worst(a["status"] for a in assets)
            spark = [round(p["throughput"] or 0, 3) for p in self._series(pids, 3)][-60:]
            out.append({**c, "status": st, "n_assets": len(assets), "headline": headline(assets), "spark": spark,
                        "counts": {s: sum(a["status"] == s for a in assets) for s in STATUS_ORDER},
                        "stages": {g: {"status": worst(a["status"] for a in assets if a["stage"] == g), "n": sum(a["stage"] == g for a in assets)}
                                   for g in STAGES if any(a["stage"] == g for a in assets)}})
            for a in assets:
                if a["status"] in ("fail", "warn") and a["kind"] not in TRANSIENT:
                    alerts.append({"case_id": c["id"], "case_name": c["name"], "severity": a["status"], "asset": a["name"],
                                   "kind": a["kind_label"], "message": reason(a), "since": a.get("updated")})
        out.sort(key=lambda r: (RANK.get(r["status"], 9), r["name"]))
        alerts.sort(key=lambda a: (RANK.get(a["severity"], 9), a["case_name"]))
        services = self.store.q("SELECT id, name, kind, status, health, detail FROM services ORDER BY name")
        collectors = self.store.q("SELECT name, ok, last_run, error FROM collectors ORDER BY name")
        through = sum((r.get("spark") or [0])[-1] for r in out if r.get("spark"))
        return {
            "enabled": True,
            "mode": self.mode(),
            "cases": out,
            "stages": [g for g in STAGES if any(g in (r.get("stages") or {}) for r in out)],
            "alerts": alerts,
            "services": services,
            "collectors": collectors + [{"name": p.split(":", 1)[0], "ok": 0, "last_run": None, "error": p} for p in self.problems],
            "totals": {
                "cases": len(out),
                "assets": sum(r["n_assets"] for r in out),
                **{s: sum(r["status"] == s for r in out) for s in STATUS_ORDER},
                "throughput": round(through, 2),
            },
        }

    def search(self, q: str, limit: int = 20) -> list[dict]:
        g = "*" + _glob(q).strip("*") + "*"
        rows = self.store.q("SELECT name, 'pipeline' kind FROM pipelines WHERE lower(name) GLOB ? LIMIT ?", (g, limit))
        rows += self.store.q("SELECT DISTINCT name, kind FROM assets WHERE lower(name) GLOB ? AND kind != 'impala_query' LIMIT ?", (g, limit))
        rows += self.store.q(
            "SELECT DISTINCT json_extract(attrs, '$.project') name, 'ssb_project' kind FROM assets "
            "WHERE kind IN ('ssb_job','flink_job') AND lower(json_extract(attrs, '$.project')) GLOB ? LIMIT ?",
            (g, limit),
        )
        return [{"kind": r["kind"], "kind_label": LINK_KINDS.get(r["kind"], r["kind"]), "pattern": r["name"]} for r in rows if r["name"]][:limit]


# ---------------- plain-language readouts ----------------
def _num(v: float) -> str:
    v = float(v or 0)
    if v >= 1e6:
        return f"{v / 1e6:.1f}M"
    if v >= 1e3:
        return f"{v / 1e3:.1f}k"
    return f"{v:.0f}" if v >= 10 or v == int(v) else f"{v:.2f}"


def _dur(s: float) -> str:
    s = float(s or 0)
    if s < 90:
        return f"{s:.0f} s"
    if s < 5400:
        return f"{s / 60:.0f} min"
    return f"{s / 3600:.0f} h"


def metric_line(a: dict) -> str:
    m = a.get("metrics") or {}
    if a["kind"] == "nifi_flow":
        out = float(m.get("out_rate") or 0)
        rate = f"{_num(out * 3600)}/h out" if 0 < out < 1 else f"{_num(out)}/s out"
        return rate + (f" · {_num(m.get('queued'))} queued" if m.get("queued", 0) > 1000 else "")
    if a["kind"] == "kafka_topic":
        return f"lag {_num(m.get('lag'))} msgs" if m.get("lag", 0) > 1000 else f"{_num(m.get('in_rate'))}/s in"
    if a["kind"] in ("ssb_job", "flink_job"):
        return f"backpressure {m['backpressure_pct']}%" if m.get("backpressure_pct", 0) > 20 else str(m.get("state") or a.get("attrs", {}).get("state") or "").title()
    if "freshness_s" in m:
        return f"fresh {_dur(m['freshness_s'])}"
    if "progress" in m:
        return f"{m['progress']:.0f}% done" if m.get("progress") not in (None, 100) else "last run ok"
    if "elapsed_s" in m:
        return f"{m['elapsed_s']} s"
    for k in ("rows_per_hour", "rows", "rows_today"):
        if k in m:
            return f"{_num(m[k])} rows" + ("/h" if k == "rows_per_hour" else " today" if k == "rows_today" else "")
    return ""


def reason(a: dict) -> str:
    err = (a.get("attrs") or {}).get("error")
    label = KINDS.get(a["kind"], (a["kind"],))[0]
    word = "is failing" if a["status"] == "fail" else "needs attention"
    line = metric_line(a)
    return f"{label} {a['name']} {word}" + (f": {err}" if err else f" ({line})" if line else "") + "."


def headline(assets: list[dict]) -> str:
    bad = [a for a in assets if a["status"] in ("fail", "warn")]
    if bad:
        a = min(bad, key=lambda x: (RANK[x["status"]], STAGES.index(x["stage"]) if x["stage"] in STAGES else 9))
        return f"{a['name']}: {metric_line(a) or a['status']}"
    ingest = [a for a in assets if a["kind"] == "nifi_flow"] or assets
    return metric_line(ingest[0]) or f"{len(assets)} assets healthy"


def kpis(assets: list[dict]) -> list[dict]:
    if not assets:
        return []
    ok = sum(a["status"] in ("ok", "idle") for a in assets)
    data_in = sum(float((a.get("metrics") or {}).get("out_rate") or 0) for a in assets if a["kind"] == "nifi_flow")
    lag = max([float((a.get("metrics") or {}).get("lag") or 0) for a in assets if a["kind"] == "kafka_topic"] or [0])
    errors = sum(float((a.get("metrics") or {}).get("errors") or 0) for a in assets)
    fresh = [float(a["metrics"]["freshness_s"]) for a in assets if "freshness_s" in (a.get("metrics") or {})]
    out = [
        {"label": "Assets healthy", "value": f"{ok} of {len(assets)}", "tone": "ok" if ok == len(assets) else "warn" if any(a["status"] == "warn" for a in assets) and not any(a["status"] == "fail" for a in assets) else "fail"},
        {"label": "Data in", "value": f"{_num(data_in)}/s", "tone": "ok" if data_in > 0 else "idle"},
        {"label": "Max topic lag", "value": f"{_num(lag)} msgs", "tone": "warn" if lag > 100000 else "ok"},
    ]
    if fresh:
        out.append({"label": "Stalest table", "value": _dur(max(fresh)), "tone": "fail" if max(fresh) > 6 * 3600 else "warn" if max(fresh) > 120 else "ok"})
    else:
        out.append({"label": "Errors", "value": _num(errors), "tone": "fail" if errors else "ok"})
    return out


def diagnose(assets: list[dict]) -> dict:
    if not assets:
        return {"status": None, "title": "Nothing linked yet", "lines": ["Link this use case's NiFi flows, topics, jobs or tables to watch them here."]}
    bad = [a for a in assets if a["status"] in ("fail", "warn") and a["kind"] not in TRANSIENT]
    if not bad:
        return {"status": "ok", "title": "All healthy", "lines": [f"All {len(assets)} linked assets are running normally."]}
    bad.sort(key=lambda a: (STAGES.index(a["stage"]) if a["stage"] in STAGES else 9, RANK[a["status"]]))
    st = worst(a["status"] for a in bad)
    lines = [reason(a) for a in bad[:4]]
    first = bad[0]
    lines.append(f"Start with {KINDS.get(first['kind'], (first['kind'],))[0]} {first['name']}: it is the furthest upstream of the problems.")
    return {"status": st, "title": "Why it is failing" if st == "fail" else "Why it is degraded", "lines": lines}


# ---------------- the single instance ----------------
_monitor: Monitor | None = None
_init_lock = threading.Lock()


def get_monitor() -> Monitor | None:
    """The running monitor, or None while the feature is off."""
    global _monitor
    if not enabled():
        return None
    with _init_lock:
        if _monitor is None:
            _monitor = Monitor(get_settings().tracker_data_dir)
        return _monitor


def start() -> None:
    m = get_monitor()
    if m:
        m.start()


def stop() -> None:
    global _monitor
    with _init_lock:
        if _monitor:
            _monitor.shutdown()
            _monitor = None


def context_for_copilot(cases: list[dict]) -> dict:
    """Compact live health for Monjez, only while the feature is on."""
    m = get_monitor()
    if not m:
        return {}
    s = m.summary(cases)
    return {
        "live_pipelines": {
            "note": "Live health of each use case's linked pipelines on the cluster (read-only monitoring).",
            "use_cases": [
                {"id": c["id"], "name": c["name"], "status": c["status"], "headline": c.get("headline"), "assets": c.get("n_assets")}
                for c in s["cases"]
            ],
            "problems": [a["message"] for a in s["alerts"]][:12],
            "data_hubs": [{"name": x["name"], "status": x["status"], "detail": x["detail"]} for x in s["services"]],
            "cluster": _cluster_brief(m),
        }
    }


def _cluster_brief(m: Monitor) -> dict:
    """Every pipeline on the cluster (Live cluster page), in a few lines: totals and the ones failing or degraded."""
    o = api.overview(m.store, m.engine)
    bad = api.pipelines(m.store, {"status": "fail,warn", "size": 10})["items"]
    return {
        "pipelines": o["pipelines"],
        "needs_attention": [{"name": p["name"], "status": p["status"], "failing_parts": p["n_fail"], "degraded_parts": p["n_warn"]} for p in bad],
        "recent_events": [e["message"] for e in o["events"][:6]],
    }
