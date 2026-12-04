"""Application metrics exposed on /metrics."""

from prometheus_client import Counter, Gauge, Histogram

INGEST_ROWS = Counter("ingest_rows_total", "Rows seen by ingest, by outcome", ["entity", "result"])
INGEST_REJECTIONS = Counter(
    "ingest_rejections_total", "Rejected rows, by reason code", ["entity", "reason"]
)
INGEST_BATCH_SECONDS = Histogram(
    "ingest_batch_duration_seconds", "Time to validate and store one batch", ["entity"]
)
REPLAY_CLOCK = Gauge("replay_clock_timestamp_seconds", "Replay clock (as_of) as a Unix time")

SCORING_RUNS = Counter("scoring_runs_total", "Scoring runs, by ranker used", ["ranker", "trigger"])
SCORING_SECONDS = Histogram("scoring_duration_seconds", "End-to-end time of one scoring run")
SCORING_STAGE_SECONDS = Histogram(
    "scoring_stage_duration_seconds", "Time spent in each scoring stage", ["stage"]
)
FALLBACK_ACTIVE = Gauge("fallback_active", "1 while the queue comes from the fallback ranker")
INTELLIGENCE_UP = Gauge("intelligence_up", "1 if the last call to the intelligence service worked")
QUEUE_ITEMS = Gauge("queue_items", "Queue items by confidence band", ["band"])
REVIEW_REQUIRED_ITEMS = Gauge("review_required_items", "Queue items that need human review")
DEGRADED_DMAS = Gauge("degraded_dmas", "DMAs scored on stale, flagged or missing data")
FUSION_CONFLICTS = Counter("fusion_conflicts_total", "Conflict rules fired", ["rule"])
CONFIDENCE_CAPS = Counter("confidence_caps_total", "Confidence ceilings in force", ["cap"])
ROLE_STATUS = Gauge(
    "role_status",
    "Worst status of a role in the last run: 1 ok, 0.5 degraded, 0 unavailable",
    ["role"],
)
CASE_TRANSITIONS = Counter(
    "case_transitions_total", "Case status changes", ["from_status", "to_status"]
)
CASES_OPEN = Gauge("cases_by_status", "Cases in each status", ["status"])
DATABASE_UP = Gauge("database_up", "1 if the last database call from the api worked")
STALE_SNAPSHOTS_SERVED = Counter(
    "stale_snapshots_served_total",
    "Queue reads answered from the in-memory copy during a database outage",
)
