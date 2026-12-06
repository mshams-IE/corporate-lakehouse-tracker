"""
The scheduler: runs each collector on its own timer, the demo simulation when demo data is
loaded, and re-groups pipelines after changes. One background thread; the web server only reads.
"""
import os
import threading
import time
import traceback

from . import lineage
from .demo import Demo
from .model import KINDS, TRANSIENT

DEMO_EVERY = 5          # s between demo ticks
REGROUP_EVERY = 10      # s: pipelines + metric points (only if something changed)
SERIES_STEP = 60        # s per sparkline point
SERIES_KEEP = 6 * 3600  # s of sparkline history kept
EVENTS_KEEP = 24 * 3600
PRUNE_EVERY = 300


class Engine:
    def __init__(self, store, cluster=None, collectors=(), opts=None, log=print):
        self.store, self.cl, self.opts, self.log = store, cluster, opts or {}, log
        self.collectors = list(collectors)
        self.demo = None
        self.lock = threading.RLock()           # demo load / remove vs. the loop
        self.stop = threading.Event()
        self._last_regroup_version = -1
        self._next = {"demo": 0.0, "regroup": 0.0, "prune": 0.0}
        meta = store.meta_get("demo")
        if meta:                                 # demo data was loaded before a restart: keep it moving
            try:
                self.demo = Demo(meta.get("size", "small"))
            except ValueError:
                store.remove_source("demo")
                store.meta_set("demo", None)

    def set_collectors(self, collectors, problems=()):
        """Swap the collector set (connections changed in the app): no restart needed. Data of a
        removed connection is removed with it; problems (e.g. a missing password) are listed."""
        with self.lock:
            new = {c.name for c in collectors}
            for c in self.collectors:
                if c.name not in new:
                    self.store.remove_collector(c.name)
            self.collectors = list(collectors)
            keep = new | {p.split(":", 1)[0] for p in problems}
            for row in self.store.q("SELECT name FROM collectors"):
                if row["name"] not in keep:
                    self.store.remove_collector(row["name"])
            for p in problems:
                name, _, msg = p.partition(":")
                self.store.collector_status(name.strip(), False, 0, 0, msg.strip())
            self._last_regroup_version = -1

    @property
    def mode(self):
        return "live" if (self.cl or self.collectors) else "demo"

    # ---------------- demo data ----------------
    def load_demo(self, size="small"):
        with self.lock:
            t0 = time.time()
            if self.demo or self.store.meta_get("demo"):
                self.store.remove_source("demo")
            d = Demo(size)
            self.store.replace_snapshot("demo", "demo", d.topology_assets(), d.edges)
            updates, batch = d.tick()
            self.store.update_metrics(updates)
            self.store.replace_snapshot("demo-batch", "demo", batch, None)
            self.store.put_services(d.services(), "demo")
            lineage.regroup(self.store, step_s=SERIES_STEP)
            pl = self.store.q("SELECT id, throughput, lag FROM pipelines WHERE source='demo'")
            self.store.bulk_series(d.history(pl, hours=2, step=SERIES_STEP))
            self.store.meta_set("demo", {"size": size, "loaded_at": time.time()})
            self.demo = d
            n = self.store.one("SELECT COUNT(*) n FROM assets WHERE source='demo'")["n"]
            self.log(f"Demo data loaded: {size}, {n} assets, {len(pl)} pipelines in {time.time() - t0:.1f}s")
            return {"size": size, "assets": n, "pipelines": len(pl)}

    def remove_demo(self):
        with self.lock:
            self.demo = None
            n = self.store.remove_source("demo")
            self.store.meta_set("demo", None)
            lineage.regroup(self.store, step_s=SERIES_STEP)
            self.log(f"Demo data removed ({n} assets)")
            return {"removed_assets": n}

    # ---------------- loop ----------------
    def run_forever(self, active=lambda: True):
        """Loop until stopped, or until active() says nobody is looking any more."""
        while not self.stop.is_set() and active():
            try:
                self.step(time.time())
            except Exception:
                self.log("engine step failed:\n" + traceback.format_exc())
            self.stop.wait(1.0)

    def _sync_demo(self, now):
        """Follow demo load / remove done by another process (the command line)."""
        meta = self.store.meta_get("demo")
        if not meta and self.demo:
            self.demo = None
        elif meta and not self.demo:
            try:
                self.demo = Demo(meta.get("size", "small"))
            except ValueError:
                pass

    def step(self, now):
        with self.lock:
            if now >= self._next.get("sync", 0):
                self._next["sync"] = now + 5
                self._sync_demo(now)
            if self.demo and now >= self._next["demo"]:
                self._next["demo"] = now + DEMO_EVERY
                updates, batch = self.demo.tick(now)
                ch = self.store.update_metrics(updates, now)
                ch.update(self.store.replace_snapshot("demo-batch", "demo", batch, None, now))
                self.store.put_services(self.demo.services(now), "demo", now)
                self._events(ch, "demo", now)
        for c in self.collectors:
            if now >= c.next_run:
                c.next_run = now + c.every
                self._run_collector(c, now)
        if now >= self._next["regroup"] and self.store.version != self._last_regroup_version:
            self._next["regroup"] = now + REGROUP_EVERY
            self._last_regroup_version = self.store.version
            changed = lineage.regroup(self.store, now, SERIES_STEP)
            self._pipeline_events(changed, now)
        if now >= self._next["prune"]:
            self._next["prune"] = now + PRUNE_EVERY
            self.store.prune(SERIES_KEEP, EVENTS_KEEP, now)

    def _run_collector(self, c, now):
        t0 = time.time()
        try:
            assets, edges, services = c.collect(now)
            ch = self.store.replace_snapshot(c.name, "live", assets, edges, now, c.keep_missing_s) if (assets or edges) \
                else {}
            if services:
                self.store.put_services(services, "live", now)
            self._events(ch, "live", now)
            self.store.collector_status(c.name, True, int((time.time() - t0) * 1000),
                                        len(assets) + len(services or []), "", c.every)
        except Exception as e:     # one service down never stops the others
            msg = str(e).replace("answered None", "did not answer (check the URL, network and CA file)")
            self.store.collector_status(c.name, False, int((time.time() - t0) * 1000), 0, msg, c.every)

    def _events(self, changed, source, now):
        if not changed:
            return
        ids = list(changed)
        rows = {}
        for i in range(0, len(ids), 900):
            chunk = ids[i:i + 900]
            for r in self.store.q("SELECT id, kind, name, status, pipeline_id, metrics FROM assets WHERE id IN (%s)"
                                  % ",".join("?" * len(chunk)), chunk):
                rows[r["id"]] = r
        ev = []
        for aid, old in changed.items():
            r = rows.get(aid)
            if not r or r["kind"] in TRANSIENT:
                continue
            new = r["status"]
            if not r["pipeline_id"] and new != "fail":
                continue        # stand-alone jobs come and go all day: only their failures are news
            label = KINDS.get(r["kind"], (r["kind"],))[0]
            if new == "fail":
                sev, msg = "critical", f"{label} {r['name']} failed"
            elif new == "warn":
                sev, msg = "warning", f"{label} {r['name']} needs attention"
            elif old in ("fail", "warn") and new in ("ok", "idle"):
                sev, msg = "recovered", f"{label} {r['name']} recovered"
            else:
                continue
            ev.append({"ts": now, "severity": sev, "asset_id": aid, "pipeline_id": r["pipeline_id"], "message": msg})
        self.store.add_events(ev, source)

    def _pipeline_events(self, changed, now):
        ev = {"demo": [], "live": []}
        for pid, (old, new, name) in changed.items():
            src = (self.store.one("SELECT source FROM pipelines WHERE id=?", (pid,)) or {}).get("source", "live")
            if new == "fail":
                ev[src].append({"ts": now, "severity": "critical", "pipeline_id": pid, "message": f"Pipeline {name} is failing"})
            elif old == "fail" and new in ("ok", "idle", "warn"):
                ev[src].append({"ts": now, "severity": "recovered", "pipeline_id": pid,
                                "message": f"Pipeline {name} is running again"})
        for s, e in ev.items():
            self.store.add_events(e, s)


def build_collectors(cl, names=None, opts=None):
    from .collectors import ALL
    names = names or list(ALL)
    out = []
    for n in names:
        n = n.strip()
        if n in ALL:
            out.append(ALL[n](cl, opts))
    return out


def env_list(name, default=""):
    v = (os.environ.get(name) or default).strip()
    return [x.strip() for x in v.split(",") if x.strip()] if v else []
