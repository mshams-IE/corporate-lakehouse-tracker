"""
Read-only queries behind /api/v1/*. Everything is filtered, sorted and paged here, in the store,
so the browser only ever receives one page (e.g. 48 pipeline cards or 100 jobs), however large
the cluster is.
"""
import json
import time

from .model import KINDS, STAGES

PAGE_MAX = 500
PIPE_SORT = {"status": "CASE status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 WHEN 'ok' THEN 2 ELSE 3 END, n_fail DESC, n_warn DESC, name",
             "name": "name", "throughput": "throughput DESC", "lag": "lag DESC", "size": "n_assets DESC"}
JOB_SORT = {"status": "CASE a.status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 WHEN 'ok' THEN 2 ELSE 3 END, a.updated DESC",
            "name": "a.name", "kind": "a.kind, a.name", "started": "COALESCE(a.started, 0) DESC",
            "owner": "a.owner, a.name"}


def _page(args):
    try:
        page = max(1, int(args.get("page", 1)))
        size = max(1, min(PAGE_MAX, int(args.get("size", 50))))
    except ValueError:
        page, size = 1, 50
    return page, size


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _asset(r):
    r = dict(r)
    r["metrics"] = json.loads(r.get("metrics") or "{}")
    r["attrs"] = json.loads(r.get("attrs") or "{}")
    r["kind_label"] = KINDS.get(r["kind"], (r["kind"],))[0]
    return r


def overview(store, engine):
    now = time.time()
    pst = {r["status"]: r["n"] for r in store.q("SELECT status, COUNT(*) n FROM pipelines GROUP BY status")}
    kinds = {}
    for r in store.q("SELECT kind, status, COUNT(*) n FROM assets GROUP BY kind, status"):
        k = kinds.setdefault(r["kind"], {"kind": r["kind"], "label": KINDS.get(r["kind"], (r["kind"],))[0],
                                         "total": 0, "fail": 0, "warn": 0, "ok": 0, "idle": 0})
        k[r["status"]] = r["n"]
        k["total"] += r["n"]
    tot = store.one("SELECT COALESCE(SUM(throughput),0) t, COALESCE(MAX(lag),0) l, COUNT(*) n FROM pipelines")
    series = store.q("SELECT ts, SUM(throughput) t FROM series WHERE ts > ? GROUP BY ts ORDER BY ts", (now - 3 * 3600,))
    return {
        "ts": now, "mode": engine.mode, "demo": store.meta_get("demo"),
        "pipelines": {"total": tot["n"], **{s: pst.get(s, 0) for s in ("fail", "warn", "ok", "idle")}},
        "throughput": tot["t"], "max_lag": tot["l"],
        "throughput_series": [[r["ts"], r["t"]] for r in series],
        "kinds": sorted(kinds.values(), key=lambda k: list(KINDS).index(k["kind"]) if k["kind"] in KINDS else 99),
        "services": store.q("SELECT id, name, kind, status, health, detail, source FROM services ORDER BY "
                            "CASE status WHEN 'fail' THEN 0 WHEN 'warn' THEN 1 ELSE 2 END, name"),
        "events": store.q("SELECT e.id, e.ts, e.severity, e.asset_id, e.pipeline_id, e.message, e.source, p.name pipeline "
                          "FROM events e LEFT JOIN pipelines p ON p.id = e.pipeline_id ORDER BY e.id DESC LIMIT 12"),
        "collectors": store.q("SELECT * FROM collectors ORDER BY name"),
    }


def pipelines(store, args):
    page, size = _page(args)
    where, a = [], []
    if args.get("status"):
        st = [s for s in args["status"].split(",") if s in ("fail", "warn", "ok", "idle")]
        if st:
            where.append("status IN (%s)" % ",".join("?" * len(st)))
            a += st
    if args.get("q"):
        where.append("(name LIKE ? ESCAPE '\\' OR owner LIKE ? ESCAPE '\\' OR id IN "
                     "(SELECT pipeline_id FROM assets WHERE name LIKE ? ESCAPE '\\'))")
        a += [_like(args["q"])] * 3
    if args.get("service"):
        where.append("services LIKE ?")
        a.append(f'%"{args["service"]}"%')
    if args.get("source") in ("demo", "live"):
        where.append("source = ?")
        a.append(args["source"])
    w = ("WHERE " + " AND ".join(where)) if where else ""
    order = PIPE_SORT.get(args.get("sort"), PIPE_SORT["status"])
    total = store.one(f"SELECT COUNT(*) n FROM pipelines {w}", a)["n"]
    rows = store.q(f"SELECT * FROM pipelines {w} ORDER BY {order} LIMIT ? OFFSET ?", a + [size, (page - 1) * size])
    ids = [r["id"] for r in rows]
    spark = {}
    if ids:
        since = time.time() - 3600
        for r in store.q("SELECT pipeline_id, ts, throughput FROM series WHERE ts > ? AND pipeline_id IN (%s) ORDER BY ts"
                         % ",".join("?" * len(ids)), [since] + ids):
            spark.setdefault(r["pipeline_id"], []).append(r["throughput"])
    for r in rows:
        r["kinds"] = json.loads(r["kinds"] or "{}")
        r["services"] = json.loads(r["services"] or "[]")
        r["spark"] = spark.get(r["id"], [])
    return {"total": total, "page": page, "size": size, "items": rows}


def pipeline(store, pid):
    p = store.one("SELECT * FROM pipelines WHERE id=?", (pid,))
    if not p:
        return None
    p["kinds"] = json.loads(p["kinds"] or "{}")
    p["services"] = json.loads(p["services"] or "[]")
    members = [_asset(r) for r in store.q("SELECT * FROM assets WHERE pipeline_id=?", (pid,))]
    ids = {m["id"] for m in members}
    edges, ghosts = [], {}
    if ids:
        idl = list(ids)
        rows = []
        for i in range(0, len(idl), 400):
            ch = idl[i:i + 400]
            ph = ",".join("?" * len(ch))
            rows += store.q(f"SELECT src, dst, origin FROM edges WHERE src IN ({ph}) OR dst IN ({ph})", ch + ch)
        seen = set()
        for e in rows:
            k = (e["src"], e["dst"])
            if k in seen:
                continue
            seen.add(k)
            edges.append(e)
            for end in k:
                if end not in ids and end not in ghosts:   # a topic/table the links name but no collector lists
                    kind = {"kafka": "kafka_topic", "table": "table"}.get(end.split(":", 1)[0], "table")
                    ghosts[end] = {"id": end, "kind": kind, "name": end.split(":", 1)[-1], "status": "idle",
                                   "stage": KINDS[kind][2], "ghost": True, "metrics": {}, "attrs": {},
                                   "kind_label": KINDS[kind][0]}
    series = store.q("SELECT ts, throughput, lag, errors FROM series WHERE pipeline_id=? AND ts > ? ORDER BY ts",
                     (pid, time.time() - 3 * 3600))
    events = store.q("SELECT id, ts, severity, asset_id, message FROM events WHERE pipeline_id=? ORDER BY id DESC LIMIT 30",
                     (pid,))
    return {"pipeline": p, "assets": members + list(ghosts.values()), "edges": edges, "stages": STAGES,
            "series": series, "events": events}


def jobs(store, args):
    page, size = _page(args)
    where, a = [], []
    if args.get("kind"):
        ks = [k for k in args["kind"].split(",") if k in KINDS]
        if ks:
            where.append("a.kind IN (%s)" % ",".join("?" * len(ks)))
            a += ks
    if args.get("status"):
        st = [s for s in args["status"].split(",") if s in ("fail", "warn", "ok", "idle")]
        if st:
            where.append("a.status IN (%s)" % ",".join("?" * len(st)))
            a += st
    if args.get("q"):
        where.append("(a.name LIKE ? ESCAPE '\\' OR a.owner LIKE ? ESCAPE '\\' OR a.id LIKE ? ESCAPE '\\')")
        a += [_like(args["q"])] * 3
    if args.get("pipeline"):
        where.append("a.pipeline_id = ?")
        a.append(args["pipeline"])
    if args.get("source") in ("demo", "live"):
        where.append("a.source = ?")
        a.append(args["source"])
    w = ("WHERE " + " AND ".join(where)) if where else ""
    order = JOB_SORT.get(args.get("sort"), JOB_SORT["status"])
    total = store.one(f"SELECT COUNT(*) n FROM assets a {w}", a)["n"]
    rows = store.q(f"SELECT a.*, p.name pipeline FROM assets a LEFT JOIN pipelines p ON p.id = a.pipeline_id "
                   f"{w} ORDER BY {order} LIMIT ? OFFSET ?",
                   a + [size, (page - 1) * size])
    return {"total": total, "page": page, "size": size, "items": [_asset(r) for r in rows]}


def asset_detail(store, aid):
    r = store.one("SELECT a.*, p.name pipeline FROM assets a LEFT JOIN pipelines p ON p.id=a.pipeline_id WHERE a.id=?",
                  (aid,))
    if not r:
        return None
    out = _asset(r)
    out["events"] = store.q("SELECT id, ts, severity, message FROM events WHERE asset_id=? ORDER BY id DESC LIMIT 20", (aid,))
    out["upstream"] = store.q("SELECT src id FROM edges WHERE dst=?", (aid,))
    out["downstream"] = store.q("SELECT dst id FROM edges WHERE src=?", (aid,))
    return out


def events(store, args):
    page, size = _page(args)
    where, a = [], []
    if args.get("severity"):
        sv = args["severity"].split(",")
        where.append("e.severity IN (%s)" % ",".join("?" * len(sv)))
        a += sv
    w = ("WHERE " + " AND ".join(where)) if where else ""
    total = store.one(f"SELECT COUNT(*) n FROM events e {w}", a)["n"]
    rows = store.q(f"SELECT e.*, p.name pipeline FROM events e LEFT JOIN pipelines p ON p.id=e.pipeline_id {w} "
                   f"ORDER BY e.id DESC LIMIT ? OFFSET ?", a + [size, (page - 1) * size])
    return {"total": total, "page": page, "size": size, "items": rows}


def sources(store, engine, describe=None):
    counts = {r["source"]: r["n"] for r in store.q("SELECT source, COUNT(*) n FROM assets GROUP BY source")}
    return {"mode": engine.mode, "demo": store.meta_get("demo"), "counts": counts,
            "collectors": store.q("SELECT * FROM collectors ORDER BY name"),
            "configured": [c.name for c in engine.collectors], "endpoints": describe or {},
            "demo_sizes": ["small", "medium", "telecom"]}
