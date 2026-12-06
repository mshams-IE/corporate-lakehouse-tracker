"""
Where the collectors read from: one entry per service per gateway.

CDP Public Cloud has no single gateway. The Data Lake's Knox exposes Cloudera Manager, Atlas and
Ranger; NiFi, Kafka, SSB/Flink, YARN and Impala run in Data Hubs, each with its own Knox and its own
Cloudera Manager. So the portal takes a list of sources, from DFM_SOURCES (JSON text) or the file
DFM_SOURCES_FILE (default backend/sources.json); see sources.example.json.

    {"service": "nifi", "name": "flow-hub",
     "url": "https://<flow-hub-gateway>/<flow-hub>/cdp-proxy-api/nifi-app/nifi-api",
     "auth": "basic"}

service   what url points at (through Knox)                      collector
  cm      Cloudera Manager API base, without /vNN  (.../cm-api)  service health
  impala  Cloudera Manager API base of the hub running Impala    Impala queries
  kafka   Cloudera Manager API base of the Streams Messaging hub topic rates (+ "smm_url" for lag)
  nifi    NiFi REST API (.../nifi-app/nifi-api)                  NiFi flows
  ssb     SSB API (.../ssb-sse-api/api/v2)                       SSB jobs
  yarn    ResourceManager REST (.../resourcemanager/v1)          YARN apps
  oozie   Oozie REST (.../oozie/v2)                              Oozie workflows

auth (default "basic"):
  basic     workload user + workload password (topology cdp-proxy-api). user: "user" or DFM_USER;
            password: the variable named in "secret_env", else DFM_PASSWORD
  bearer    Knox token as "Authorization: Bearer <token>" (topology cdp-proxy-token);
            token: the variable named in "secret_env", else DFM_TOKEN
  token     Knox token as basic auth with the user "Token"  (cdp-proxy-token)
  passcode  Knox passcode token as basic auth with the user "Passcode"  (cdp-proxy-token)

Secrets are never written in the list itself, only the name of the variable that holds them.
"""
import json
import os
import re

from .collectors import ALL as COLLECTORS

SERVICE_COLLECTOR = {"cm": "cm_health", "impala": "impala", "kafka": "kafka", "nifi": "nifi", "ssb": "ssb",
                     "yarn": "yarn", "oozie": "oozie"}
AUTH = ("basic", "bearer", "token", "passcode")


class SourceError(ValueError):
    pass


def collector_name(src):
    return f"{SERVICE_COLLECTOR[src['service']]}@{src['name']}"


def normalize(s, i=0):
    """Check one source and return it in the stored shape (raises SourceError with a readable reason)."""
    where = f"source #{i + 1}" if not (isinstance(s, dict) and s.get("name")) else f"'{s.get('name')}'"
    if not isinstance(s, dict):
        raise SourceError(f"{where} is not an object")
    svc = str(s.get("service") or "").lower()
    if svc not in SERVICE_COLLECTOR:
        raise SourceError(f"{where}: service must be one of {', '.join(SERVICE_COLLECTOR)}")
    url = str(s.get("url") or "").strip().rstrip("/")
    if not url.startswith("https://") and not url.startswith("http://"):
        raise SourceError(f"{where} ({svc}): the URL must start with https://")
    auth = str(s.get("auth") or "basic").lower()
    if auth not in AUTH:
        raise SourceError(f"{where} ({svc}): sign-in must be one of {', '.join(AUTH)}")
    name = str(s.get("name") or f"{svc}{i + 1}").strip()
    if not re.match(r"^[\w.-]{1,60}$", name):
        raise SourceError(f"{where}: the name may use letters, digits, '-', '_' and '.' only")
    smm = str(s.get("smm_url") or "").strip().rstrip("/")
    if smm and not smm.startswith(("https://", "http://")):
        raise SourceError(f"{where}: the SMM URL must start with https://")
    out = {"service": svc, "name": name, "url": url, "auth": auth, "user": (s.get("user") or "").strip() or None,
           "secret_env": s.get("secret_env"), "smm_url": smm, "ca_file": (s.get("ca_file") or "").strip() or None,
           "every": s.get("every"), "enabled": s.get("enabled", True) is not False}
    if s.get("id"):
        out["id"] = str(s["id"])
    if s.get("secret"):
        out["secret"] = str(s["secret"])
    return out


def load(env=os.environ, default_file=None):
    """The list of sources, or None when none is configured."""
    text = (env.get("DFM_SOURCES") or "").strip()
    path = (env.get("DFM_SOURCES_FILE") or "").strip() or default_file
    if not text and path and os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            text = f.read()
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError as e:
        raise SourceError(f"sources list is not valid JSON: {e}")
    if isinstance(data, dict):
        data = data.get("sources")
    if not isinstance(data, list) or not data:
        raise SourceError('sources must be a JSON list (or {"sources": [...]})')
    out, names = [], set()
    for i, src in enumerate(data):
        n = normalize(src, i)
        key = collector_name(n)
        if key in names:
            raise SourceError(f"two sources are called {key}; give them different names")
        names.add(key)
        out.append(n)
    return out


def auth_header(src, env=os.environ):
    """The Authorization header for one source (raises SourceError if its secret is missing)."""
    from ..connectors import basic
    kind = src["auth"]
    secret = src.get("secret") or ""            # saved from the app's settings page
    if not secret:                              # else an environment variable
        var = src.get("secret_env") or ("DFM_PASSWORD" if kind == "basic" else "DFM_TOKEN")
        secret = env.get(var) or ""
        if not secret:
            what = "password" if kind == "basic" else "token"
            raise SourceError(f"{collector_name(src)}: no {what} saved (and {var} is not set)")
    if kind == "basic":
        return basic(src.get("user") or env.get("DFM_USER") or "admin", secret)
    if kind == "bearer":
        return "Bearer " + secret
    return basic("Token" if kind == "token" else "Passcode", secret)


def build(sources, env=os.environ, default_ca=None):
    """-> (collectors, describe, problems). One Cluster client and one collector per source; a source
    with a missing secret is reported in problems and skipped, the others still run."""
    from ..connectors import Cluster
    collectors, describe, problems = [], {}, []
    n_cm = sum(1 for s in sources if s["service"] == "cm")
    for s in sources:
        if not s.get("enabled", True):
            continue
        cname = SERVICE_COLLECTOR[s["service"]]
        label = f"{cname}@{s['name']}"
        try:
            header = auth_header(s, env)
        except SourceError as e:
            problems.append(str(e))
            continue
        ca = s.get("ca_file") or default_ca
        ep, opts = {}, {"label": s["name"] if n_cm > 1 else ""}
        if s["service"] in ("cm", "impala", "kafka"):
            ep["cm_url"] = s["url"]
            if env.get("DFM_CM_API_VERSION"):
                ep["cm_api_version"] = env["DFM_CM_API_VERSION"]
        elif s["service"] == "nifi":
            ep["nifi_api"] = s["url"]
        elif s["service"] == "ssb":
            ep["ssb_api"] = s["url"]
        elif s["service"] == "yarn":
            opts["yarn_api"] = s["url"]
        elif s["service"] == "oozie":
            opts["oozie_api"] = s["url"]
        if s.get("smm_url"):
            opts["smm_api"] = s["smm_url"]
        cl = Cluster(s["url"], "cdp-proxy-api", s.get("user") or env.get("DFM_USER") or "", "", "",
                     ca if ca and os.path.exists(ca) else None, ep)
        cl.auth = cl.cm_auth = header           # this source's own credentials, for every call
        c = COLLECTORS[cname](cl, opts, name=label)
        if s.get("every"):
            try:
                c.every = max(10, int(s["every"]))
            except (TypeError, ValueError):
                pass
        collectors.append(c)
        describe[label] = f"{s['url']}  ({s['auth']})" + (f"  + SMM {s['smm_url']}" if s.get("smm_url") else "")
    return collectors, describe, problems
