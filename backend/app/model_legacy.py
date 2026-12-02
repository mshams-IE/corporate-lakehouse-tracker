"""Ported domain constants from model.mjs for import and rules."""

CHECKLIST = [
    "Business Context", "Source Inventory", "SLAs & Freshness", "Constraints & Risks",
    "Architecture Diagram", "Ingestion Pattern", "Storage Layers", "Data Model", "Data Contracts",
    "Ingestion Jobs", "Transformations", "Data Quality Tests", "Orchestration", "Error Handling",
    "Performance & Cost", "Docs & Code Review",
    "CI/CD Pipeline", "Secrets & Access", "Backfill & Cutover", "Monitoring & Alerts",
    "Runbook & On-call", "Cost & SLA Review",
]

STEP_PROMPTS = [
    "Business outcome, sponsor, consumers and success measure",
    "Systems, owners, volume, velocity and access references",
    "Freshness, latency, RPO and RTO",
    "Capacity, classification, skills and dependencies",
    "Design decisions and corporate reference revision",
    "Batch, incremental, CDC or streaming",
    "Layers, table formats, partitioning and retention",
    "Grain, keys and change history",
    "Schema, ownership, SLA and change policy",
    "Connector, watermark, replay and idempotency",
    "Business logic and source-to-target mapping",
    "Nulls, uniqueness, reconciliation, freshness and volumes",
    "Schedules, dependencies, retries and backfills",
    "Quarantine, error routes and recovery",
    "Sizing, tuning and resource budget",
    "Review record, documentation and lineage",
    "Release, tests and promotion evidence",
    "Identity, entitlement and secret references",
    "Backfill, reconciliation and rollback",
    "Alerts, thresholds and response owners",
    "Support route, escalation and operational acceptance",
    "Observed SLA, costs and review date",
]

REFERENCE = [
    ("source", "Sources", ["SAP", "CRM", "E-Standards", "Co-Planner", "SharePoint", "Corporate PI", "Streaming source"]),
    ("ingest", "Ingestion", ["Cloudera DataFlow · NiFi", "Kafka", "Flink", "Cloudera AI embeddings"]),
    ("store", "Storage & compute", ["Iceberg on Ozone", "Iceberg on S3", "Context Search", "OpenSearch", "Impala", "Spark"]),
    ("access", "Governance & access", ["Ranger", "Atlas", "Iceberg MCP", "Search MCP", "Metadata MCP"]),
    ("serve", "Consumers", ["BI & Analytics", "Cloudera AI", "Arthur", "Engineering Agent", "Finance Agent", "Planner Agent"]),
]

STEP_STATES = ["Not started", "In progress", "In review", "Blocked", "Done", "Not applicable"]
STATUSES = ["Qualification", "Negotiation", "Onboarded", "Deferred", "Declined"]