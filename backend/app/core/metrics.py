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
