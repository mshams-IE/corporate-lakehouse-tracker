"""
The portal's inventory: one SQLite file with every asset (job, flow, topic, table, query), the
links between them, the pipelines they form, short metric history, events and collector health.

Why a store at all: collectors write on their own timers and the web API only ever reads from
here, so the number of people looking at the portal never adds load on the cluster, and pages
can filter, sort and page large inventories (tens of thousands of jobs) on the server.

The Store class is the only code that knows it is SQLite. A bigger deployment can replace it
with Postgres (or Iceberg for long history) behind the same methods: see docs/ARCHITECTURE.md.

Every row carries a `source` column ('demo' or 'live'), so demo data is removed in one statement
and never mixes silently with live data.
"""
import json
import os
import sqlite3
import threading
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, service TEXT, stage TEXT,
  status TEXT NOT NULL, source TEXT NOT NULL, collector TEXT, owner TEXT,
  pipeline_id TEXT, started REAL, updated REAL NOT NULL, seen REAL NOT NULL,
  metrics TEXT, attrs TEXT
);
CREATE INDEX IF NOT EXISTS assets_kind ON assets(kind, status);
CREATE INDEX IF NOT EXISTS assets_pipeline ON assets(pipeline_id);
CREATE INDEX IF NOT EXISTS assets_source ON assets(source, collector);
CREATE INDEX IF NOT EXISTS assets_status ON assets(status);
CREATE TABLE IF NOT EXISTS edges (
  src TEXT NOT NULL, dst TEXT NOT NULL, origin TEXT, source TEXT NOT NULL, collector TEXT, seen REAL,
  PRIMARY KEY (src, dst)
);
CREATE INDEX IF NOT EXISTS edges_dst ON edges(dst);
CREATE TABLE IF NOT EXISTS pipelines (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, status TEXT NOT NULL, source TEXT NOT NULL,
  n_assets INTEGER, n_fail INTEGER, n_warn INTEGER, throughput REAL, lag REAL, errors REAL,
  kinds TEXT, services TEXT, owner TEXT, map TEXT, updated REAL
);
CREATE INDEX IF NOT EXISTS pipelines_status ON pipelines(status);
CREATE TABLE IF NOT EXISTS series (
  pipeline_id TEXT NOT NULL, ts REAL NOT NULL, throughput REAL, lag REAL, errors REAL, source TEXT,
  PRIMARY KEY (pipeline_id, ts)
);
CREATE TABLE IF NOT EXISTS services (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT, status TEXT NOT NULL, health TEXT,
  detail TEXT, source TEXT NOT NULL, updated REAL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, severity TEXT NOT NULL,
  asset_id TEXT, pipeline_id TEXT, message TEXT NOT NULL, source TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS collectors (
  name TEXT PRIMARY KEY, ok INTEGER, last_run REAL, duration_ms INTEGER, items INTEGER,
  error TEXT, every_s INTEGER
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

DATA_TABLES = ("assets", "edges", "pipelines", "series", "services", "events")


class Store:
    def __init__(self, path):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._local = threading.local()
        self.write_lock = threading.Lock()     # SQLite has one writer; keep writers in line
        self._mem = None
        if path == ":memory:":                 # tests: one shared connection
            self._mem = sqlite3.connect(":memory:", check_same_thread=False)
            self._mem.row_factory = sqlite3.Row
        c = self.conn()
        c.executescript(SCHEMA)
        c.commit()
        self.version = 0                       # bumps on every write; the API uses it as an ETag

    def conn(self):
        if self._mem is not None:
            return self._mem
        c = getattr(self._local, "c", None)
        if c is None:
            c = sqlite3.connect(self.path, timeout=30, check_same_thread=False)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.c = c
        return c

    def _bump(self):
        self.version += 1

    # ---------------- meta ----------------
    def meta_get(self, key, default=None):
        r = self.conn().execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else default

    def meta_set(self, key, value):
        with self.write_lock:
            c = self.conn()
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, json.dumps(value)))
            c.commit()

    # ---------------- writes from collectors ----------------
    def replace_snapshot(self, collector, source, assets, edges=(), now=None, keep_missing_s=0):
        """Write what one collector saw in one round. Assets it no longer sees are dropped (after
        keep_missing_s, so a finished job stays visible for a while). Returns {asset_id: old_status}
        for assets whose status changed, for events."""
        now = now or time.time()
        changed = {}
        with self.write_lock:
            c = self.conn()
            old = {r["id"]: r["status"] for r in
                   c.execute("SELECT id, status FROM assets WHERE collector=? AND source=?", (collector, source))}
            rows = []
            for a in assets:
                if a["id"] in old and old[a["id"]] != a["status"]:
                    changed[a["id"]] = old[a["id"]]
                rows.append((a["id"], a["kind"], a["name"], a.get("service"), a.get("stage"), a["status"],
                             source, collector, a.get("owner") or "", a.get("started"), now, now,
                             json.dumps(a.get("metrics") or {}), json.dumps(a.get("attrs") or {})))
            c.executemany("""INSERT INTO assets(id, kind, name, service, stage, status, source, collector, owner,
                                                started, updated, seen, metrics, attrs)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                             ON CONFLICT(id) DO UPDATE SET kind=excluded.kind, name=excluded.name,
                               service=excluded.service, stage=excluded.stage, status=excluded.status,
                               source=excluded.source, collector=excluded.collector, owner=excluded.owner,
                               started=excluded.started, updated=excluded.updated, seen=excluded.seen,
                               metrics=excluded.metrics, attrs=excluded.attrs""", rows)
            c.execute("DELETE FROM assets WHERE collector=? AND source=? AND seen < ?",
                      (collector, source, now - keep_missing_s))
            if edges is not None:
                c.executemany("INSERT OR REPLACE INTO edges(src, dst, origin, source, collector, seen) "
                              "VALUES (?,?,?,?,?,?)",
                              [(s, d, o, source, collector, now) for s, d, o in edges])
                c.execute("DELETE FROM edges WHERE collector=? AND source=? AND seen < ?",
                          (collector, source, now - keep_missing_s))
            c.commit()
            self._bump()
        return changed

    def update_metrics(self, updates, now=None):
        """Fast path for frequent numbers: [(asset_id, status, metrics_dict)]. Returns changed statuses."""
        now = now or time.time()
        changed = {}
        with self.write_lock:
            c = self.conn()
            ids = [u[0] for u in updates]
            old = {}
            for i in range(0, len(ids), 900):
                chunk = ids[i:i + 900]
                q = "SELECT id, status FROM assets WHERE id IN (%s)" % ",".join("?" * len(chunk))
                old.update({r["id"]: r["status"] for r in c.execute(q, chunk)})
            for aid, st, _ in updates:
                if aid in old and old[aid] != st:
                    changed[aid] = old[aid]
            c.executemany("UPDATE assets SET status=?, metrics=?, updated=? WHERE id=?",
                          [(st, json.dumps(m), now, aid) for aid, st, m in updates])
            c.commit()
            self._bump()
        return changed

    def put_services(self, services, source, now=None):
        now = now or time.time()
        with self.write_lock:
            c = self.conn()
            c.executemany("INSERT OR REPLACE INTO services(id, name, kind, status, health, detail, source, updated) "
                          "VALUES (?,?,?,?,?,?,?,?)",
                          [(s["id"], s["name"], s.get("kind", ""), s["status"], s.get("health", ""),
                            s.get("detail", ""), source, now) for s in services])
            c.commit()
            self._bump()

    def add_events(self, events, source):
        if not events:
            return
        with self.write_lock:
            c = self.conn()
            c.executemany("INSERT INTO events(ts, severity, asset_id, pipeline_id, message, source) VALUES (?,?,?,?,?,?)",
                          [(e["ts"], e["severity"], e.get("asset_id"), e.get("pipeline_id"), e["message"], source)
                           for e in events])
            c.commit()
            self._bump()

    def collector_status(self, name, ok, duration_ms, items, error="", every_s=None):
        with self.write_lock:
            c = self.conn()
            c.execute("INSERT OR REPLACE INTO collectors(name, ok, last_run, duration_ms, items, error, every_s) "
                      "VALUES (?,?,?,?,?,?,?)", (name, 1 if ok else 0, time.time(), duration_ms, items,
                                                 (error or "")[:500], every_s))
            c.commit()

    def save_pipelines(self, pipelines, assignments, series_points, now, step_s):
        """Replace the pipeline table and asset->pipeline assignment (from lineage.regroup)."""
        with self.write_lock:
            c = self.conn()
            c.execute("DELETE FROM pipelines")
            c.executemany("INSERT INTO pipelines(id, name, status, source, n_assets, n_fail, n_warn, throughput, lag, "
                          "errors, kinds, services, owner, map, updated) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          [(p["id"], p["name"], p["status"], p["source"], p["n_assets"], p["n_fail"], p["n_warn"],
                            p["throughput"], p["lag"], p["errors"], json.dumps(p["kinds"]), json.dumps(p["services"]),
                            p.get("owner", ""), p.get("map") or "", now) for p in pipelines])
            c.execute("UPDATE assets SET pipeline_id=NULL")
            c.executemany("UPDATE assets SET pipeline_id=? WHERE id=?", [(pid, aid) for aid, pid in assignments])
            if series_points:
                bucket = now - (now % step_s)
                c.executemany("INSERT OR REPLACE INTO series(pipeline_id, ts, throughput, lag, errors, source) "
                              "VALUES (?,?,?,?,?,?)", [(pid, bucket, t, l, e, src) for pid, t, l, e, src in series_points])
            c.commit()
            self._bump()

    def prune(self, series_keep_s, events_keep_s, now=None):
        now = now or time.time()
        with self.write_lock:
            c = self.conn()
            c.execute("DELETE FROM series WHERE ts < ?", (now - series_keep_s,))
            c.execute("DELETE FROM series WHERE pipeline_id NOT IN (SELECT id FROM pipelines)")
            c.execute("DELETE FROM events WHERE ts < ?", (now - events_keep_s,))
            c.commit()

    def remove_source(self, source):
        """Delete every row of one source ('demo'). Live data is untouched."""
        with self.write_lock:
            c = self.conn()
            n = c.execute("SELECT COUNT(*) FROM assets WHERE source=?", (source,)).fetchone()[0]
            for t in DATA_TABLES:
                c.execute(f"DELETE FROM {t} WHERE source=?", (source,))
            c.execute("UPDATE assets SET pipeline_id=NULL WHERE pipeline_id NOT IN (SELECT id FROM pipelines)")
            c.commit()
            self._bump()
        return n

    def remove_collector(self, name):
        """Forget a connection that was removed: its status row and the live data it wrote."""
        with self.write_lock:
            c = self.conn()
            c.execute("DELETE FROM collectors WHERE name=?", (name,))
            c.execute("DELETE FROM assets WHERE collector=? AND source='live'", (name,))
            c.execute("DELETE FROM edges WHERE collector=? AND source='live'", (name,))
            if name.startswith("cm_health"):    # health rows carry no collector; the others refill them
                c.execute("DELETE FROM services WHERE source='live'")
            c.commit()
            self._bump()

    def bulk_series(self, points):
        """[(pipeline_id, ts, throughput, lag, errors, source)]: demo history back-fill."""
        with self.write_lock:
            c = self.conn()
            c.executemany("INSERT OR REPLACE INTO series(pipeline_id, ts, throughput, lag, errors, source) "
                          "VALUES (?,?,?,?,?,?)", points)
            c.commit()

    # ---------------- reads ----------------
    def q(self, sql, args=()):
        return [dict(r) for r in self.conn().execute(sql, args)]

    def one(self, sql, args=()):
        r = self.conn().execute(sql, args).fetchone()
        return dict(r) if r else None
