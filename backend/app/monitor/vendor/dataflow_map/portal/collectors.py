"""
Live collectors: each one asks one service, read-only, for EVERYTHING it runs, and turns the answer
into normalized assets and links. No use case configuration is needed.

  cm_health   Cloudera Manager  service health lights                      every 60 s
  nifi        NiFi              every process group (top level) + topics    every 30 s (links every 5 min)
  kafka       CM / SMM          every topic: in-rate (CM), consumer lag (SMM if set)   every 30 s
  ssb         SQL Stream Builder every project and job, links from job SQL  every 60 s
  yarn        ResourceManager   every running app + apps finished in the last hour (Spark, Flink, MR, Tez)  every 30 s
  impala      Cloudera Manager  Impala queries of the last 15 minutes       every 30 s
  oozie       Oozie             workflows of the last day (if Oozie is there)  every 120 s

Every call is a GET through the same Knox user as the data flow map (connectors.Cluster), so the
portal sees what Ranger lets that user see. Each collector has its own timer and its own error
state (Data sources page), so one service being down never blanks the rest.

Sizing for a big cluster: one list call per service per round (NiFi recursive status, YARN
apps, SSB projects), never one call per job per refresh; heavy detail (NiFi processor settings for
topic links, SSB job SQL) is refreshed on a slower timer and cached.
"""
import re
import time
import urllib.parse

from .model import (asset, cm_health, flink_status, impala_query_status, nifi_status, oozie_status,
                    yarn_status)


def _items(d, *keys):
    for k in keys:
        if isinstance(d, dict):
            d = d.get(k)
    return d if isinstance(d, list) else []


class Collector:
    name, every = "base", 60
    keep_missing_s = 0

    def __init__(self, cl, opts=None, name=None):
        self.cl, self.opts = cl, opts or {}
        self.next_run = 0.0
        if name:                     # one instance per source, e.g. "nifi@flow-hub"
            self.name = name

    def collect(self, now):
        """-> (assets, edges or None, services or None)"""
        raise NotImplementedError


class CMHealth(Collector):
    name, every = "cm_health", 60

    def collect(self, now):
        api = self.cl._cm()
        if not api:
            raise RuntimeError("Cloudera Manager did not answer (check the URL, sign-in and CA file)")
        code, d = self.cl.http.get(f"{api}/clusters", self.cl.cm_auth)
        if code != 200:
            raise RuntimeError(f"CM /clusters answered {code}")
        services = []
        for c in _items(d, "items"):
            cname = c.get("name")
            code, s = self.cl.http.get(f"{api}/clusters/{urllib.parse.quote(cname)}/services?view=summary",
                                       self.cl.cm_auth)
            for svc in _items(s, "items"):
                bad = [h.get("name", "") for h in svc.get("healthChecks") or [] if h.get("summary") in ("BAD", "CONCERNING")]
                label = svc.get("displayName") or svc.get("name")
                if self.opts.get("label"):
                    label = f"{label} · {self.opts['label']}"
                services.append({"id": f"cm:{cname}:{svc.get('name')}", "name": label,
                                 "kind": (svc.get("type") or "").lower(), "status": cm_health(svc.get("healthSummary")),
                                 "health": svc.get("healthSummary") or "", "detail": ", ".join(bad[:4])})
        return [], None, services


class NiFi(Collector):
    """One recursive status call for numbers; processor settings (topic / table links) every 5 min."""
    name, every = "nifi", 30
    LINKS_EVERY = 300

    def __init__(self, cl, opts=None, name=None):
        super().__init__(cl, opts, name)
        self.links, self.links_at = [], 0.0

    def collect(self, now):
        code, d = self.cl.nifi("/flow/process-groups/root")
        if code != 200 or not isinstance(d, dict):
            raise RuntimeError(f"NiFi answered {code}")
        groups = _items(d, "processGroupFlow", "flow", "processGroups")
        code, st = self.cl.nifi("/flow/process-groups/root/status?recursive=false")
        snaps = {}
        if isinstance(st, dict):
            for c in _items(st, "processGroupStatus", "aggregateSnapshot", "processGroupStatusSnapshots"):
                s = c.get("processGroupStatusSnapshot") or {}
                snaps[s.get("id")] = s
        code, bb = self.cl.nifi("/flow/bulletin-board?limit=500")
        errors = {}
        for b in _items(bb, "bulletinBoard", "bulletins"):
            bl = b.get("bulletin") or {}
            if (bl.get("level") or "").upper() == "ERROR":
                g = b.get("groupId") or bl.get("groupId")
                errors[g] = errors.get(g, 0) + 1
        out = []
        for g in groups:
            c = g.get("component") or {}
            gid = c.get("id") or g.get("id")
            s = snaps.get(gid, {})
            run, stop, inv = g.get("runningCount") or 0, g.get("stoppedCount") or 0, g.get("invalidCount") or 0
            q = s.get("flowFilesQueued") or 0
            # bytes/flowfiles in NiFi status are 5-minute totals
            fin, fout = (s.get("flowFilesIn") or 0) / 300.0, (s.get("flowFilesOut") or 0) / 300.0
            fsent = (s.get("flowFilesSent") or 0) / 300.0
            err = errors.get(gid, 0)
            out.append(asset("nifi:" + gid, "nifi_flow", c.get("name") or gid,
                             nifi_status(run, stop, inv, 0, err), "live", self.name,
                             metrics={"in_rate": round(fin + (s.get("flowFilesReceived") or 0) / 300.0, 2),
                                      "out_rate": round(fout + fsent, 2), "queued": q,
                                      "bytes_in_5m": s.get("bytesIn") or 0, "errors": err,
                                      "processors_running": run, "processors_stopped": stop,
                                      "processors_invalid": inv, "active_threads": s.get("activeThreadCount") or 0},
                             attrs={"comments": (c.get("comments") or "")[:300], "version": (c.get("versionControlInformation") or {}).get("version")}))
        if now - self.links_at > self.LINKS_EVERY:
            self.links, self.links_at = self._links([a["id"][5:] for a in out]), now
        return out, self.links, None

    def _links(self, gids):
        edges = []
        for gid in gids:
            params = self.cl.nifi_parameters(gid)
            res = lambda v: re.sub(r"#\{([^}]+)\}", lambda m: params.get(m.group(1), m.group(0)), v or "")
            _, d = self.cl.nifi(f"/process-groups/{gid}/processors?includeDescendantGroups=true")
            for p in _items(d, "processors"):
                comp = p.get("component") or {}
                typ, props = comp.get("type", ""), (comp.get("config") or {}).get("properties") or {}
                topic = res(props.get("Topic Name") or props.get("topic") or "")
                if topic and "#{" not in topic:
                    for t in topic.split(","):
                        t = t.strip()
                        if "PublishKafka" in typ:
                            edges.append(("nifi:" + gid, "kafka:" + t, "nifi"))
                        elif "ConsumeKafka" in typ:
                            edges.append(("kafka:" + t, "nifi:" + gid, "nifi"))
                if "PutIceberg" in typ or "PutHive" in typ or "PutKudu" in typ:
                    t = res(props.get("table-name") or props.get("Table Name") or "")
                    ns = res(props.get("catalog-namespace") or props.get("Catalog Namespace") or "")
                    if t and "#{" not in t:
                        edges.append(("nifi:" + gid, "table:" + (f"{ns}.{t}" if ns else t).lower(), "nifi"))
        return edges


class Kafka(Collector):
    name, every = "kafka", 30

    def collect(self, now):
        rates = self.cl.kafka_topic_rates()
        if rates is None:
            raise RuntimeError("Cloudera Manager did not return Kafka metrics (check the URL, sign-in and CA file)")
        lag = self._smm_lag() if self.opts.get("smm_api") else {}
        out = []
        for t in sorted(set(rates) | set(lag)):
            if t.startswith("__"):
                continue
            r, lg = float(rates.get(t) or 0), lag.get(t, 0)
            st = "warn" if lg > max(self.opts.get("lag_warn", 100000), r * 300) else ("ok" if r > 0 else "idle")
            out.append(asset("kafka:" + t, "kafka_topic", t, st, "live", self.name,
                             metrics={"in_rate": round(r, 2), "lag": lg}))
        return out, None, None

    def _smm_lag(self):
        """Streams Messaging Manager: consumer lag per topic (sum over its consumer groups)."""
        code, d = self.cl.http.get(self.opts["smm_api"].rstrip("/") + "/api/v2/admin/metrics/aggregated/groups",
                                   self.cl.auth)
        lag = {}

        def walk(o):
            if isinstance(o, dict):
                t = o.get("topicName") or o.get("topic")
                v = o.get("lag")
                if isinstance(t, str) and isinstance(v, (int, float)):
                    lag[t] = lag.get(t, 0) + v
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        if code == 200:
            walk(d)
        return lag


class SSB(Collector):
    """Every SSB project and job. Job SQL (for links) is re-read every 5 minutes."""
    name, every = "ssb", 60
    SQL_EVERY = 300

    def __init__(self, cl, opts=None, name=None):
        super().__init__(cl, opts, name)
        self.sql_cache = {}      # (pid, jid) -> (at, reads, writes)

    def collect(self, now):
        from ..connectors import as_list, find_sql, sql_edges
        code, d = self.cl.ssb("/projects")
        if code != 200:
            raise RuntimeError(f"SSB answered {code}")
        out, edges = [], []
        for p in as_list(d):
            pid, pname = p.get("id"), p.get("name") or str(p.get("id"))
            vt = {}
            for t in self.cl.ssb_tables(pid):
                md, tn = t.get("metadata") or {}, t.get("table_name")
                if md.get("topic"):
                    vt[tn] = "kafka:" + md["topic"]
                elif md.get("catalog-table"):
                    vt[tn] = "table:" + f"{md.get('catalog-database') or 'default'}.{md['catalog-table']}".lower()
            for j in self.cl.ssb_jobs(pid):
                jid = j.get("job_id", j.get("id"))
                state = str(j.get("state") or "").upper()
                aid = f"ssb:{pid}:{jid}"
                c = self.sql_cache.get((pid, jid))
                if not c or now - c[0] > self.SQL_EVERY:
                    sql = find_sql(self.cl.ssb_job(pid, jid) or j)
                    reads, writes, _ = sql_edges(sql)
                    c = self.sql_cache[(pid, jid)] = (now, reads, writes)
                for r in c[1]:
                    edges.append((vt.get(r, "table:" + r.lower()), aid, "ssb-sql"))
                for w in c[2]:
                    edges.append((aid, vt.get(w, "table:" + w.lower()), "ssb-sql"))
                out.append(asset(aid, "ssb_job", j.get("name") or str(jid), flink_status(state), "live", self.name,
                                 owner=j.get("user") or "", attrs={"state": state, "project": pname,
                                                                    "flink_job_id": j.get("flink_job_id")},
                                 metrics={"state": state}))
        return out, edges, None


class Yarn(Collector):
    """All YARN apps that are running, waiting, or ended in the last hour."""
    name, every = "yarn", 30
    keep_missing_s = 0

    def collect(self, now):
        base = self.opts.get("yarn_api") or f"{self.cl.api}/resourcemanager/v1"
        since = int((now - 3600) * 1000)
        apps = []
        for q in ("states=RUNNING,ACCEPTED,SUBMITTED,NEW",
                  f"states=FINISHED,FAILED,KILLED&finishedTimeBegin={since}"):
            code, d = self.cl.http.get(f"{base}/cluster/apps?{q}", self.cl.auth)
            if code != 200:
                raise RuntimeError(f"ResourceManager answered {code} (set yarn_api / DFM_YARN_API if YARN is elsewhere)")
            apps += _items(d, "apps", "app")
        out = []
        for a in apps:
            typ = (a.get("applicationType") or "").upper()
            kind = "spark_app" if typ == "SPARK" else ("flink_job" if "FLINK" in typ else "yarn_app")
            st = yarn_status(a.get("state"), a.get("finalStatus"), (a.get("elapsedTime") or 0) / 1000)
            out.append(asset("yarn:" + a.get("id", ""), kind, a.get("name") or a.get("id"), st, "live", self.name,
                             owner=a.get("user") or "", started=(a.get("startedTime") or 0) / 1000 or None,
                             service="YARN",
                             metrics={"progress": a.get("progress"), "memory_mb": a.get("allocatedMB") or 0,
                                      "vcores": a.get("allocatedVCores") or 0,
                                      "elapsed_s": int((a.get("elapsedTime") or 0) / 1000)},
                             attrs={"state": a.get("state"), "final_status": a.get("finalStatus"),
                                    "queue": a.get("queue"), "user": a.get("user"), "app_type": typ,
                                    "diagnostics": (a.get("diagnostics") or "")[:400], "url": a.get("trackingUrl")}))
        return out, None, None


class Impala(Collector):
    name, every = "impala", 30

    def collect(self, now):
        api = self.cl._cm()
        if not api:
            raise RuntimeError("Cloudera Manager did not answer (check the URL, sign-in and CA file)")
        code, d = self.cl.http.get(f"{api}/clusters", self.cl.cm_auth)
        frm = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 900))
        out = []
        for c in _items(d, "items"):
            cname = urllib.parse.quote(c.get("name"))
            _, s = self.cl.http.get(f"{api}/clusters/{cname}/services", self.cl.cm_auth)
            for svc in _items(s, "items"):
                if svc.get("type") != "IMPALA":
                    continue
                url = (f"{api}/clusters/{cname}/services/{urllib.parse.quote(svc['name'])}/impalaQueries?"
                       + urllib.parse.urlencode({"from": frm, "limit": self.opts.get("impala_limit", 500)}))
                code, q = self.cl.http.get(url, self.cl.cm_auth)
                for x in _items(q, "queries"):
                    dur = x.get("durationMillis") or 0
                    stmt = x.get("statement") or ""
                    out.append(asset("impala:" + x.get("queryId", ""), "impala_query", stmt[:80] or x.get("queryId"),
                                     impala_query_status(x.get("queryState"), dur), "live", self.name,
                                     owner=x.get("user") or "",
                                     metrics={"elapsed_s": round(dur / 1000, 1), "rows": x.get("rowsProduced") or 0},
                                     attrs={"state": x.get("queryState"), "user": x.get("user"),
                                            "statement": stmt[:2000], "database": x.get("database"),
                                            "type": x.get("queryType")}))
        return out, None, None


class Oozie(Collector):
    name, every = "oozie", 120

    def collect(self, now):
        base = self.opts.get("oozie_api") or f"{self.cl.api}/oozie/v2"
        code, d = self.cl.http.get(f"{base}/jobs?jobtype=wf&len=200", self.cl.auth)
        if code != 200:
            raise RuntimeError(f"Oozie answered {code}")
        out = []
        for w in _items(d, "workflows"):
            out.append(asset("oozie:" + w.get("id", ""), "oozie_workflow", w.get("appName") or w.get("id"),
                             oozie_status(w.get("status")), "live", self.name, owner=w.get("user") or "",
                             attrs={"state": w.get("status"), "user": w.get("user"), "start": w.get("startTime"),
                                    "end": w.get("endTime")}, metrics={"state": w.get("status")}))
        return out, None, None


ALL = {c.name: c for c in (CMHealth, NiFi, Kafka, SSB, Yarn, Impala, Oozie)}
