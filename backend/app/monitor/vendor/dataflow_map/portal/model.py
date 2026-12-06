"""
The portal's vocabulary: what kinds of things it tracks, which stage of a pipeline they belong to,
and how each service's own states map onto four portal statuses.

Every collector (live or demo) produces the same normalized records, so the store, the pipeline
grouping and the UI never need to know which service a record came from.
"""

# status, worst first. 'idle' = stopped / finished / no traffic; not an error.
STATUSES = ("fail", "warn", "ok", "idle")
RANK = {s: i for i, s in enumerate(STATUSES)}


def worst(statuses):
    """The worst status of a set ('idle' only when everything is idle)."""
    seen = [s for s in statuses if s in RANK]
    if not seen:
        return "idle"
    active = [s for s in seen if s != "idle"]
    return min(active, key=RANK.get) if active else "idle"


# kind -> (label, service, stage). Stages are the columns of a drill-down flow map.
KINDS = {
    "nifi_flow":      ("NiFi flow", "NiFi", "ingest"),
    "kafka_topic":    ("Kafka topic", "Kafka", "stream"),
    "ssb_job":        ("SSB job", "SQL Stream Builder", "process"),
    "flink_job":      ("Flink job", "Flink", "process"),
    "spark_app":      ("Spark app", "YARN", "process"),
    "yarn_app":       ("YARN app", "YARN", "process"),
    "oozie_workflow": ("Oozie workflow", "Oozie", "orchestrate"),
    "airflow_dag":    ("Airflow DAG", "CDE", "orchestrate"),
    "table":          ("Table", "Impala / Hive", "store"),
    "impala_query":   ("Impala query", "Impala", "serve"),
    "hive_query":     ("Hive query", "Hive", "serve"),
}
STAGES = ("orchestrate", "ingest", "stream", "process", "store", "serve")

# kinds that start a pipeline even on their own (a lone topic or table is not a pipeline)
PIPELINE_ROOTS = {"nifi_flow", "ssb_job", "flink_job", "oozie_workflow", "airflow_dag"}
# kinds that come and go quickly; shown in the jobs list, kept out of pipeline grouping unless linked
TRANSIENT = {"impala_query", "hive_query"}


def stage(kind):
    return KINDS.get(kind, ("", "", "process"))[2]


# ---- native state -> portal status ----
def flink_status(state):
    s = (state or "").upper()
    if s in ("RUNNING",):
        return "ok"
    if s in ("FAILED", "FAILING", "ERROR"):
        return "fail"
    if s in ("RESTARTING", "CREATED", "INITIALIZING", "RECONCILING", "STARTING", "SUSPENDED"):
        return "warn"
    return "idle"     # STOPPED, CANCELED, FINISHED, unknown


def yarn_status(state, final_status=None, waiting_s=0, wait_warn_s=300):
    s, f = (state or "").upper(), (final_status or "").upper()
    if s in ("FAILED", "KILLED") or f in ("FAILED", "KILLED"):
        return "fail"
    if s == "RUNNING":
        return "ok"
    if s in ("ACCEPTED", "SUBMITTED", "NEW", "NEW_SAVING"):
        return "warn" if waiting_s > wait_warn_s else "ok"     # a short wait for resources is normal
    return "idle"     # FINISHED + SUCCEEDED


def oozie_status(state):
    s = (state or "").upper()
    if s in ("FAILED", "KILLED"):
        return "fail"
    if s in ("RUNNING", "SUCCEEDED"):
        return "ok"          # running, or the last run succeeded
    if s in ("SUSPENDED", "PREP"):
        return "warn"
    return "idle"


def impala_query_status(state, duration_ms=0, slow_ms=300000):
    s = (state or "").upper()
    if s in ("EXCEPTION", "FAILED", "ERROR"):
        return "fail"
    if s in ("RUNNING", "CREATED", "STARTED"):
        return "warn" if duration_ms and duration_ms > slow_ms else "ok"
    return "idle"     # FINISHED


def cm_health(summary):
    s = (summary or "").upper()
    return {"GOOD": "ok", "CONCERNING": "warn", "BAD": "fail", "DISABLED": "idle"}.get(s, "idle")


def nifi_status(running, stopped, invalid, queued_pct=0, errors=0, backpressure_pct=80):
    if invalid or errors:
        return "warn"
    if queued_pct >= backpressure_pct:
        return "warn"
    if running:
        return "ok"
    return "idle" if stopped or not running else "ok"


def asset(id, kind, name, status="ok", source="live", collector="", **kw):
    """One normalized record. metrics: numbers (in/out per second, lag, queued, errors, ...).
    attrs: anything else worth showing (state, user, queue, owner, url, ...)."""
    label, service, stg = KINDS.get(kind, (kind, "", "process"))
    return {"id": id, "kind": kind, "name": name, "service": kw.pop("service", service),
            "stage": kw.pop("stage", stg), "status": status, "source": source, "collector": collector,
            "owner": kw.pop("owner", ""), "started": kw.pop("started", None),
            "metrics": kw.pop("metrics", {}) or {}, "attrs": kw.pop("attrs", {}) or {}}
