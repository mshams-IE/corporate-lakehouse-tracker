"""
Read-only connectors for the data flow map backend.

Every call here is an HTTP GET (or, for Impala, a read-only SHOW or SELECT statement).
Nothing on the cluster is changed. Passwords stay in memory; cookies stay in memory.
"""
import base64
import binascii
import http.cookiejar
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 20


def basic(user, pw):
    return "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()


def as_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("content", "items", "data", "tables", "jobs", "results", "processors", "processGroups"):
            if isinstance(data.get(k), list):
                return data[k]
    return []


class Http:
    """GET-only HTTP client with a cookie jar (cookies kept in memory only)."""

    def __init__(self, ca_file):
        ctx = ssl.create_default_context(cafile=ca_file) if ca_file else ssl.create_default_context()
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                                  urllib.request.HTTPCookieProcessor(self.jar))

    def get(self, url, auth=None):
        headers = {"Accept": "application/json"}
        if auth:
            headers["Authorization"] = auth
        req = urllib.request.Request(url, method="GET", headers=headers)
        try:
            with self.opener.open(req, timeout=TIMEOUT) as r:
                code, body = r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, None
        except Exception:
            return None, None
        try:
            return code, json.loads(body)
        except ValueError:
            return code, body


class Cluster:
    def __init__(self, gateway_url, topology, user, knox_pw, cm_pw, ca_file, endpoints=None):
        """endpoints: optional per-service addresses (probe_config.ini [services]). Every one that is
        empty falls back to the single Knox gateway, so a one-cluster setup needs none of them.
        Public Cloud (one Knox / CM per Data Hub, Impala in a CDW warehouse) sets them separately."""
        ep = {k: (v or "").strip() for k, v in (endpoints or {}).items()}
        self.http = Http(ca_file)
        self.gw = gateway_url.rstrip("/")
        self.api = f"{self.gw}/{topology}"
        self.topology = topology
        self.user = user
        self.ca_file = ca_file
        self._knox_pw = knox_pw
        self.auth = basic(user, knox_pw)
        self.cm_auth = basic(user, cm_pw or knox_pw)
        host = urllib.parse.urlparse(self.gw).hostname or ""
        self.knox_host = host
        # service addresses (defaults = how it always worked)
        self.nifi_api = (ep.get("nifi_api") or f"{self.api}/nifi-app/nifi-api").rstrip("/")
        self.ssb_api = (ep.get("ssb_api") or f"{self.api}/ssb-sse-api/api/v2").rstrip("/")
        self.sso_url = (ep.get("knoxsso_url") or f"{self.gw}/knoxsso/api/v1/websso").rstrip("/")
        # CM API base = the part before /v58 (direct CM: https://cm-host/api; through Knox: .../cdp-proxy-api/cm-api)
        self.cm = "https://" + (("cm." + host[len("knox."):]) if host.startswith("knox.") else host)
        self.cm_base = (ep.get("cm_url") or f"{self.cm}/api").rstrip("/")
        self.cm_api_version = ep.get("cm_api_version") or None        # e.g. v58; empty = ask CM
        self.impala_host = ep.get("impala_host") or host
        try:
            self.impala_port = int(ep.get("impala_port") or 443)
        except ValueError:
            self.impala_port = 443
        self.impala_path = (ep.get("impala_http_path") or f"gateway/{topology}/impala").lstrip("/")
        self.impala_auth = ep.get("impala_auth") or "LDAP"
        self._cm_api = None
        self._sso = False
        # Flink REST API route: "api" = the same address through the API gateway (/cdp-proxy/ -> /cdp-proxy-api/,
        # on the SSB API's host) with the password, as Public Cloud needs; "sso" = Knox browser login (lab);
        # "auto" (default) = try "api" first and keep whichever works.
        self.flink_route = (ep.get("flink_route") or "auto").lower()
        self._flink_mode = self.flink_route if self.flink_route in ("api", "sso") else None
        self._flink_api_fails = 0

    def describe(self):
        """The addresses in use (printed at start-up, no secrets)."""
        return {"NiFi": self.nifi_api, "SSB": self.ssb_api,
                "Flink": f"route {self.flink_route} (api = via {self.topology}; sso = {self.sso_url})",
                "Cloudera Manager": self.cm_base + (f"/{self.cm_api_version}" if self.cm_api_version else ""),
                "Impala": f"{self.impala_host}:{self.impala_port}/{self.impala_path} ({self.impala_auth})"}

    # ---------------- NiFi ----------------
    def nifi(self, path):
        return self.http.get(f"{self.nifi_api}{path}", self.auth)

    def nifi_find_group(self, text):
        _, d = self.nifi("/flow/search-results?" + urllib.parse.urlencode({"q": text}))
        groups = d.get("searchResultsDTO", {}).get("processGroupResults", []) if isinstance(d, dict) else []
        exact = [g for g in groups if (g.get("name") or "").lower() == text.lower()]   # "X v3" before "X"
        return (exact or groups or [None])[0]

    def nifi_status(self, gid):
        _, d = self.nifi(f"/flow/process-groups/{gid}/status?recursive=true")
        return d.get("processGroupStatus", {}).get("aggregateSnapshot", {}) if isinstance(d, dict) else {}

    def nifi_root_groups(self):
        """Top-level process groups on the canvas: [{id, name, comments}] (None if NiFi did not answer)."""
        code, d = self.nifi("/flow/process-groups/root")
        if code != 200 or not isinstance(d, dict):
            return None
        out = []
        for g in ((d.get("processGroupFlow") or {}).get("flow") or {}).get("processGroups", []):
            c = g.get("component") or {}
            out.append({"id": c.get("id") or g.get("id"), "name": c.get("name", ""), "comments": c.get("comments") or ""})
        return out

    def nifi_child_groups(self, gid):
        """Sub-groups with their processor counts (runningCount, stoppedCount, invalidCount, ...)."""
        _, d = self.nifi(f"/process-groups/{gid}/process-groups")
        return as_list(d)

    def nifi_processors(self, pgid):
        _, d = self.nifi(f"/process-groups/{pgid}/processors")
        return as_list(d)

    def nifi_parameters(self, gid):
        """Non-sensitive parameters of the group's parameter context (sensitive ones are skipped)."""
        _, d = self.nifi(f"/flow/process-groups/{gid}")
        ctx = (d.get("processGroupFlow") or {}).get("parameterContext") if isinstance(d, dict) else None
        if not ctx or not ctx.get("id"):
            return {}
        _, d = self.nifi(f"/parameter-contexts/{ctx['id']}")
        params = {}
        for p in ((d or {}).get("component") or {}).get("parameters", []) if isinstance(d, dict) else []:
            pp = p.get("parameter", {})
            if not pp.get("sensitive") and pp.get("value") is not None:
                params[pp.get("name")] = pp["value"]
        return params

    # ---------------- SSB ----------------
    def ssb(self, path):
        return self.http.get(f"{self.ssb_api}{path}", self.auth)

    def ssb_project_id(self, name):
        _, d = self.ssb("/projects")
        for p in as_list(d):
            if p.get("name") == name:
                return p.get("id")
        return None

    def ssb_tables(self, pid):
        return as_list(self.ssb(f"/projects/{pid}/tables")[1])

    def ssb_jobs(self, pid):
        return as_list(self.ssb(f"/projects/{pid}/jobs")[1])

    def ssb_job(self, pid, jid):
        code, d = self.ssb(f"/projects/{pid}/jobs/{jid}")
        return d if code == 200 and isinstance(d, dict) else None

    # ---------------- Flink (behind Knox's browser login) ----------------
    def _sso_login(self, target):
        q = urllib.parse.urlencode({"originalUrl": target})
        self.http.get(f"{self.sso_url}?{q}", self.auth)
        self._sso = any(c.name == "hadoop-jwt" for c in self.http.jar)

    def _flink_api_url(self, url):
        """The Flink address through the API gateway (password login), or None if it is not a Knox UI address."""
        u = urllib.parse.urlparse(url)
        if "/cdp-proxy/" not in u.path:
            return None
        host = urllib.parse.urlparse(self.ssb_api).netloc or u.netloc
        return urllib.parse.urlunparse(u._replace(netloc=host, path=u.path.replace("/cdp-proxy/", f"/{self.topology}/", 1)))

    def flink(self, jm_url, path, kind=dict):
        """GET from the Flink REST API (dict, or list for kind=list)."""
        url = jm_url.rstrip("/") + "/" + path.lstrip("/")
        if self._flink_mode in (None, "api"):
            api = self._flink_api_url(url)
            if api:
                code, d = self.http.get(api, self.auth)
                if code == 200 and isinstance(d, kind):
                    self._flink_mode, self._flink_api_fails = "api", 0
                    return d
            if self._flink_mode == "api":
                return None
            self._flink_api_fails += 1                  # auto: give the API route 3 tries, then use the browser login
            if api and self._flink_api_fails < 3:
                return None
            self._flink_mode = "sso"
        if not self._sso:
            self._sso_login(url)
        code, d = self.http.get(url)
        if code != 200 or not isinstance(d, kind):     # cookie expired: log in again once
            self._sso_login(url)
            code, d = self.http.get(url)
        return d if code == 200 and isinstance(d, kind) else None

    def flink_job_by_name(self, jm_url, name):
        """Flink job id of the RUNNING job with this name (newest), for SSB jobs that show no flink_job_id."""
        d = self.flink(jm_url, "jobs/overview")
        hits = [j for j in (d or {}).get("jobs", [])
                if j.get("state") == "RUNNING" and str(j.get("name") or "").lower() == str(name or "").lower()]
        return max(hits, key=lambda j: j.get("start-time") or 0)["jid"] if hits else None

    # ---------------- Kafka via Cloudera Manager ----------------
    def _cm(self):
        if not self._cm_api and self.cm_api_version:
            self._cm_api = f"{self.cm_base}/{self.cm_api_version}"
        if not self._cm_api:
            code, v = self.http.get(f"{self.cm_base}/version", self.cm_auth)
            if code == 200 and isinstance(v, str):
                self._cm_api = f"{self.cm_base}/{v.strip()}"
        return self._cm_api

    def kafka_topic_rates(self):
        """{topic: messages per second (latest)}"""
        api = self._cm()
        if not api:
            return None
        q = "SELECT total_kafka_messages_received_rate_across_kafka_broker_topics WHERE category = KAFKA_TOPIC"
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 600))   # last 10 minutes
        code, d = self.http.get(f"{api}/timeseries?" + urllib.parse.urlencode({"query": q, "from": start}),
                                self.cm_auth)
        if code != 200 or not isinstance(d, dict):
            return None
        out = {}
        for item in d.get("items", []):
            for s in item.get("timeSeries", []):
                md = s.get("metadata", {})
                topic = md.get("attributes", {}).get("kafkaTopicName") or md.get("entityName", "")
                vals = [p.get("value") for p in s.get("data", []) if p.get("value") is not None]
                if topic:   # average of 3 one-minute points before the newest (the newest is still filling up)
                    w = vals[-4:-1] or vals[-1:]
                    out[topic] = sum(w) / len(w) if w else 0.0
        return out

    def kafka_topic_hour(self):
        """{topic: messages in the last hour}, from Cloudera Manager's per-minute history."""
        api = self._cm()
        if not api:
            return None
        from datetime import datetime
        q = "SELECT total_kafka_messages_received_rate_across_kafka_broker_topics WHERE category = KAFKA_TOPIC"
        start = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
        code, d = self.http.get(f"{api}/timeseries?" + urllib.parse.urlencode({"query": q, "from": start}),
                                self.cm_auth)
        if code != 200 or not isinstance(d, dict):
            return None
        out = {}
        for item in d.get("items", []):
            for s in item.get("timeSeries", []):
                md = s.get("metadata", {})
                topic = md.get("attributes", {}).get("kafkaTopicName") or md.get("entityName", "")
                pts = [(p.get("timestamp"), p.get("value")) for p in s.get("data", []) if p.get("value") is not None]
                if not topic or not pts:
                    continue
                try:   # rate (msg/s) x seconds covered; point spacing from the timestamps (usually 1 min)
                    ts = [datetime.fromisoformat(str(t).replace("Z", "+00:00")).timestamp() for t, _ in pts]
                    step = (ts[-1] - ts[0]) / (len(ts) - 1) if len(ts) > 1 else 60.0
                except (ValueError, TypeError):
                    step = 60.0
                out[topic] = sum(v for _, v in pts) * step
        return out

    # ---------------- Impala (optional, read-only) ----------------
    def _impala(self):
        """(connection, error). Needs the impyla package."""
        try:
            from impala.dbapi import connect
        except ImportError:
            return None, "the 'impyla' package is not installed"
        try:
            return connect(host=self.impala_host, port=self.impala_port, use_ssl=True, ca_cert=self.ca_file or None,
                           auth_mechanism=self.impala_auth, user=self.user, password=self._knox_pw,
                           use_http_transport=True, http_path=self.impala_path, timeout=30), None
        except Exception as e:
            return None, f"Impala connection failed: {type(e).__name__}: {str(e)[:120]}"

    def impala_select(self, queries):
        """Runs read-only SELECT statements. Returns ({name: rows or None}, error)."""
        conn, err = self._impala()
        if not conn:
            return None, err
        out, first_err = {}, None
        try:
            cur = conn.cursor()
            for name, q in queries.items():
                if not re.match(r"^\s*SELECT\b", q, re.I) or ";" in q:   # guard: only single SELECTs
                    out[name] = None
                    continue
                try:
                    cur.execute(q)
                    out[name] = cur.fetchall()
                except Exception as e:
                    out[name] = None
                    first_err = first_err or f"{type(e).__name__}: {str(e)[:160]}"
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return out, first_err

    # ---------------- Iceberg row counts via Impala (optional) ----------------
    def iceberg_rows(self, tables):
        """{db.table: rows or None}; read-only SHOW TABLE STATS. Needs the impyla package."""
        conn, err = self._impala()
        if not conn:
            return None, f"Iceberg row counts off: {err}"
        out = {}
        try:
            cur = conn.cursor()
            for t in tables:
                if not re.match(r"^[A-Za-z_]\w*\.[A-Za-z_]\w*$", str(t)):
                    out[t] = None           # odd name from job SQL: never put it into a statement
                    continue
                try:
                    cur.execute(f"SHOW TABLE STATS {t}")
                    cols = [c[0].lower() for c in cur.description]
                    rows = cur.fetchall()
                    idx = next((i for i, c in enumerate(cols) if c in ("#rows", "rows", "num_rows")), None)
                    v = rows[-1][idx] if rows and idx is not None else None
                    out[t] = int(v) if v not in (None, "", -1, "-1") else None
                except Exception:
                    out[t] = None           # table missing or no stats
        finally:
            try:
                conn.close()
            except Exception:
                pass
        return out, None


# ---------------- SQL helpers (job SQL -> inputs and outputs) ----------------
def _all_strings(obj, key=""):
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _all_strings(v, k)
    elif isinstance(obj, list):
        for v in obj:
            out += _all_strings(v, key)
    elif isinstance(obj, str):
        out.append(obj)
        if "b64" in key.lower() or "base64" in key.lower() or key.lower() == "sql":
            try:
                out.append(base64.b64decode(obj).decode("utf-8", "replace"))
            except (binascii.Error, ValueError):
                pass
    return out


def find_sql(obj):
    cands = [s for s in _all_strings(obj) if re.search(r"\b(INSERT\s+INTO|SELECT\b.*\bFROM)\b", s, re.I | re.S)]
    return max(cands, key=len) if cands else ""


def sql_edges(sql):
    """(reads, writes, views): views are followed to their real sources; check-reads of own output ignored."""
    sql = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    name = r"`?([\w.${}]+)`?"
    src = r"\b(?:FROM|JOIN)\s+(?:TABLE\s*\(\s*\w+\s*\(\s*TABLE\s+)?" + name
    views = {}
    for m in re.finditer(r"\bCREATE\s+(?:TEMPORARY\s+)?VIEW\s+" + name + r"\s+AS\s+(.*?);", sql, re.I | re.S):
        views[m.group(1)] = set(re.findall(src, m.group(2), re.I))
    reads = set()
    for r in re.findall(src, sql, re.I):
        reads |= views.get(r, {r})
    writes = set(re.findall(r"\bINSERT\s+INTO\s+" + name, sql, re.I))
    reads = {r for r in reads if r.upper() not in ("TABLE", "TUMBLE", "HOP", "CUMULATE")}
    return sorted(reads - writes - set(views)), sorted(writes), sorted(views)


def sql_type_tag(sql):
    """The job type its author wrote in the SQL:  -- @type: aggregation"""
    m = re.search(r"--\s*@type\s*[:=]\s*([A-Za-z][\w-]{0,30})", sql or "", re.I)
    return m.group(1).lower() if m else None


def guess_type(sql):
    """A best guess of what a job does, from the shape of its SQL (None without SQL)."""
    if not sql:
        return None
    body = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    _, writes, _ = sql_edges(body)
    out = " ".join(writes).lower()
    has = lambda pat: re.search(pat, body, re.I | re.S) is not None
    if has(r"\bMATCH_RECOGNIZE\b"):
        return "pattern"
    if "fraud" in out:
        return "fraud"
    if re.search(r"campaign|offer|promo", out):
        return "campaign"
    if re.search(r"alert|alarm|anomal", out):
        return "alerting"
    if has(r"\b(TUMBLE|HOP|CUMULATE|SESSION)\s*\(") or has(r"\bGROUP\s+BY\b") or has(r"\bOVER\s*\("):
        return "aggregation"
    if has(r"\bJOIN\b"):
        return "enrichment"
    if has(r"\bWHERE\b"):
        return "filter"
    return "copy"


def iceberg_tables_in_sql(sql, default_db, user):
    """{virtual table name: db.table} from CREATE TABLE ... WITH ('connector' = 'iceberg', ...) in job SQL."""
    out = {}
    for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?`?([\w.]+)`?\s*\((.*?)\)\s*WITH\s*\((.*?)\)\s*;",
                         sql, re.I | re.S):
        props = dict(re.findall(r"'([^']+)'\s*=\s*'([^']*)'", m.group(3)))
        if props.get("connector") == "iceberg":
            db = props.get("catalog-database", default_db).replace("${ssb.env.userid}", user)
            out[m.group(1)] = f"{db}.{props.get('catalog-table', m.group(1))}"
    return out
