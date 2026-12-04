#!/usr/bin/env python3
"""Generates the two provisioned Grafana dashboards. Edit here, then run:

    python3 monitoring/grafana/build_dashboards.py

Keeping the dashboards as code makes every panel's query reviewable in one place.
"""

import json
from pathlib import Path

OUT = Path(__file__).parent / "dashboards"
PROM = {"type": "prometheus", "uid": "prometheus"}
PG = {"type": "postgres", "uid": "postgres"}
_next_id = 0


def _panel(kind, title, x, y, w, h, targets, datasource, description="", **extra):
    global _next_id
    _next_id += 1
    panel = {
        "id": _next_id, "type": kind, "title": title, "description": description,
        "datasource": datasource, "gridPos": {"x": x, "y": y, "w": w, "h": h}, "targets": targets,
    }  # fmt: skip
    panel.update(extra)
    return panel


def prom(expr, legend="", instant=False):
    return {
        "datasource": PROM,
        "expr": expr,
        "legendFormat": legend,
        "instant": instant,
        "range": not instant,
    }


def sql(query, fmt="table"):
    return {
        "datasource": PG,
        "rawSql": query,
        "format": fmt,
        "rawQuery": True,
        "editorMode": "code",
    }


def row(title, y):
    global _next_id
    _next_id += 1
    return {
        "id": _next_id,
        "type": "row",
        "title": title,
        "collapsed": False,
        "gridPos": {"x": 0, "y": y, "w": 24, "h": 1},
    }


def thresholds(*steps):
    return {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in steps]}


def stat(title, x, y, w, target, datasource=PROM, steps=None, mappings=None, unit="none", desc=""):
    defaults = {"unit": unit, "thresholds": thresholds(*(steps or [(None, "green")]))}
    if mappings:
        defaults["mappings"] = [
            {"type": "value", "options": {str(k): {"text": v} for k, v in mappings.items()}}
        ]
    return _panel(
        "stat", title, x, y, w, 4, [target], datasource, desc,
        fieldConfig={"defaults": defaults, "overrides": []},
        options={"reduceOptions": {"calcs": ["lastNotNull"]}, "colorMode": "background", "graphMode": "none"},
    )  # fmt: skip


def series(title, x, y, w, h, targets, datasource=PROM, unit="none", desc="", stack=False):
    custom = {"fillOpacity": 10, "lineWidth": 2, "showPoints": "auto"}
    if stack:
        custom["stacking"] = {"mode": "normal"}
    return _panel(
        "timeseries", title, x, y, w, h, targets, datasource, desc,
        fieldConfig={"defaults": {"unit": unit, "custom": custom}, "overrides": []},
        options={"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull"]}, "tooltip": {"mode": "multi"}},
    )  # fmt: skip


def table(title, x, y, w, h, query, desc=""):
    return _panel(
        "table", title, x, y, w, h, [sql(query)], PG, desc,
        fieldConfig={"defaults": {"custom": {"filterable": True}}, "overrides": []},
        options={"showHeader": True, "cellHeight": "sm"},
    )  # fmt: skip


def bars(title, x, y, w, h, targets, datasource=PROM, desc=""):
    return _panel(
        "bargauge", title, x, y, w, h, targets, datasource, desc,
        fieldConfig={"defaults": {"unit": "none", "min": 0, "thresholds": thresholds((None, "blue"))}, "overrides": []},
        options={"orientation": "horizontal", "displayMode": "gradient", "reduceOptions": {"calcs": ["lastNotNull"]}},
    )  # fmt: skip


def dashboard(uid, title, description, panels, time_from, time_to, refresh):
    return {
        "uid": uid, "title": title, "description": description, "tags": ["nrw-command-platform"],
        "schemaVersion": 39, "version": 1, "editable": False, "graphTooltip": 1, "timezone": "Asia/Dhaka",
        "time": {"from": time_from, "to": time_to}, "refresh": refresh, "panels": panels,
        "annotations": {"list": []}, "templating": {"list": []}, "links": [],
    }  # fmt: skip


UP_DOWN = {0: "DOWN", 1: "UP"}
RED_GREEN = [(None, "red"), (1, "green")]
GREEN_RED = [(None, "green"), (1, "red")]
GREEN_AMBER = [(None, "green"), (1, "orange")]

operations = dashboard(
    "nrw-operations",
    "Operations: service health and decision safety",
    "Live service metrics from Prometheus. Times are Bangladesh time.",
    [
        row("Is it running?", 0),
        stat("API", 0, 1, 4, prom('up{job="api"}', instant=True), steps=RED_GREEN, mappings=UP_DOWN),
        stat("Intelligence service", 4, 1, 4, prom('up{job="intelligence"}', instant=True), steps=RED_GREEN, mappings=UP_DOWN),
        stat("Database (seen from API)", 8, 1, 4, prom("database_up", instant=True), steps=RED_GREEN, mappings=UP_DOWN,
             desc="0 while the API cannot reach PostgreSQL. The queue is then served read-only from its last copy."),
        stat("Ranker in use", 12, 1, 4, prom("fallback_active", instant=True), steps=GREEN_RED,
             mappings={0: "PRIMARY", 1: "FALLBACK"}, desc="FALLBACK means every item needs manual review."),
        stat("DMAs on degraded data", 16, 1, 4, prom("degraded_dmas", instant=True), steps=GREEN_AMBER),
        stat("Items needing human review", 20, 1, 4, prom("review_required_items", instant=True), steps=GREEN_AMBER),
        row("API traffic", 5),
        series("Request rate by route", 0, 6, 8, 8, [prom('sum by (handler) (rate(http_requests_total{job="api"}[1m]))', "{{handler}}")], unit="reqps"),
        series("Latency (all routes)", 8, 6, 8, 8, [
            prom(f'histogram_quantile({q}, sum by (le) (rate(http_request_duration_highr_seconds_bucket{{job="api"}}[1m])))', name)
            for q, name in ((0.5, "p50"), (0.95, "p95"), (0.99, "p99"))
        ], unit="s"),
        series("Error rate", 16, 6, 8, 8, [
            prom('sum(rate(http_requests_total{job="api",status="5xx"}[1m])) / clamp_min(sum(rate(http_requests_total{job="api"}[1m])), 0.001)', "5xx share"),
            prom('sum(rate(http_requests_total{job="api",status="4xx"}[1m])) / clamp_min(sum(rate(http_requests_total{job="api"}[1m])), 0.001)', "4xx share"),
        ], unit="percentunit"),
        row("Intelligence and fusion", 14),
        bars("Role status (1 ok, 0.5 degraded, 0 unavailable)", 0, 15, 6, 7, [prom("role_status", "{{role}}", instant=True)]),
        bars("Queue by confidence band", 6, 15, 6, 7, [prom("queue_items", "{{band}}", instant=True)]),
        series("Scoring time by stage", 12, 15, 6, 7, [
            prom("rate(scoring_stage_duration_seconds_sum[1m]) / clamp_min(rate(scoring_stage_duration_seconds_count[1m]), 0.001)", "{{stage}}")
        ], unit="s"),
        series("Scoring runs by ranker", 18, 15, 6, 7, [prom("sum by (ranker) (increase(scoring_runs_total[1m]))", "{{ranker}}")], stack=True),
        bars("Conflict rules fired (total)", 0, 22, 8, 6, [prom("sum by (rule) (fusion_conflicts_total)", "{{rule}}", instant=True)]),
        bars("Confidence ceilings in force (total)", 8, 22, 8, 6, [prom("sum by (cap) (confidence_caps_total)", "{{cap}}", instant=True)]),
        series("Stale snapshots served during database outage", 16, 22, 8, 6, [prom("increase(stale_snapshots_served_total[1m])", "served")]),
        row("Ingest and cases", 28),
        bars("Rows rejected by reason (total)", 0, 29, 8, 7, [prom("sum by (reason) (ingest_rejections_total)", "{{reason}}", instant=True)]),
        series("Rows ingested by outcome", 8, 29, 8, 7, [prom("sum by (result) (increase(ingest_rows_total[1m]))", "{{result}}")], stack=True),
        bars("Cases by status", 16, 29, 4, 7, [prom("cases_by_status > 0", "{{status}}", instant=True)]),
        series("Case transitions", 20, 29, 4, 7, [prom("sum by (to_status) (increase(case_transitions_total[1m]))", "to {{to_status}}")]),
    ],
    "now-15m", "now", "5s",
)  # fmt: skip

analysis = dashboard(
    "nrw-analysis",
    "Water loss analysis: queue, signals and evaluation",
    "Domain views from PostgreSQL, read through a read-only user. The data pack is dated late 2025, so the time range is fixed to that period.",
    [
        row("The queue now", 0),
        table("Ranked queue (latest snapshot)", 0, 1, 16, 9,
              "SELECT rank, dma_id, dma_name, priority_score, assessment, risk, confidence, confidence_band, review_required, degraded, next_step, ranker FROM reporting.queue_latest ORDER BY rank",
              "The same queue the operator sees, with the factors behind each rank."),
        table("What moved each rank (log-odds points)", 16, 1, 8, 9,
              "SELECT dma_id, factor_temporal AS temporal, factor_hydraulic AS hydraulic, factor_citizen AS citizen, impact_score AS impact FROM reporting.queue_latest ORDER BY rank"),
        row("Signals", 10),
        series("Night flow per DMA (kL/h), generated baseline then real readings", 0, 11, 12, 9,
               [sql("SELECT ts AS time, dma_id AS metric, night_flow_kl_h AS value FROM reporting.night_flow WHERE $__timeFilter(ts) ORDER BY ts", "time_series")], PG,
               desc="Each DMA is judged against its own baseline, never against another DMA."),
        series("Apparent loss per DMA (inflow minus consumption, kL/day)", 12, 11, 12, 9,
               [sql("SELECT ts AS time, dma_id AS metric, apparent_loss_kl AS value FROM reporting.night_flow WHERE $__timeFilter(ts) AND apparent_loss_kl IS NOT NULL ORDER BY ts", "time_series")], PG,
               desc="Widens with a leak. Goes negative on a billing batch: that is an artifact, not a leak."),
        series("Citizen reports per hour by channel", 0, 20, 8, 8,
               [sql("SELECT hour AS time, channel AS metric, sum(reports)::int AS value FROM reporting.report_counts WHERE $__timeFilter(hour) GROUP BY 1, 2 ORDER BY 1", "time_series")], PG, stack=True),
        table("Reports received against distinct signals", 8, 20, 8, 8,
              "SELECT dma_id, reports_raw AS raw_reports, reports_distinct AS distinct_signals, confidence_band, assessment FROM reporting.queue_latest WHERE reports_raw > 0 ORDER BY reports_raw DESC",
              "A burst of reports is not a burst of evidence."),
        table("Sensor feeds", 16, 20, 8, 8, "SELECT sensor_id, dma_id, feed_status, last_live_at FROM reporting.sensor_feeds ORDER BY sensor_id"),
        row("How the queue changed", 28),
        table("Confidence and rank across snapshots", 0, 29, 14, 8,
              "SELECT snapshot_id, as_of, trigger, ranker, dma_id, rank, priority_score, confidence, confidence_band, review_required FROM reporting.queue_history WHERE rank <= 3 ORDER BY snapshot_id DESC, rank LIMIT 60"),
        table("Ingest rejections", 14, 29, 10, 8, "SELECT created_at, entity, row_number, reason FROM reporting.ingest_rejections ORDER BY created_at DESC LIMIT 50"),
        row("Cases", 37),
        table("Cases and ownership", 0, 38, 14, 7, "SELECT case_ref, dma_id, status, owner, sent_to, assigned_crew_id, next_step, work_order_id, closure_reason FROM reporting.cases ORDER BY case_ref DESC"),
        table("Audit trail", 14, 38, 10, 7, "SELECT case_ref, seq, event_type, from_status, to_status, actor_role, occurred_as_of FROM reporting.case_events ORDER BY case_ref DESC, seq"),
        row("Evaluation: ablation study", 45),
        table("Temporal detector variants (2,100 labelled synthetic events)", 0, 46, 24, 8,
              "SELECT variant, leak_recall, leak_precision, billing_artifacts_called_leak, demand_surges_called_leak, pattern_named_correctly, days_to_detect_drift, unmodelled_faults_noticed, normal_days_flagged FROM reporting.ablation_temporal WHERE noise = 'as observed' ORDER BY variant",
              "Synthetic events follow the signatures in the data pack README. This shows how well each variant separates those signatures; it is not accuracy on a real network."),
        table("Removing one role at a time", 0, 54, 12, 10, "SELECT state, roles, watched_dma, rank, risk, confidence, band, review_required, first_in_queue FROM reporting.ablation_roles ORDER BY state, roles"),
        table("Switching off parts of the fusion policy", 12, 54, 12, 10, "SELECT scenario_case, policy, assessment, confidence, band, review_required, crew_suggested FROM reporting.ablation_fusion_policy ORDER BY scenario_case, policy"),
        table("Deduplication levels on the scenario B report flood", 0, 64, 12, 6, "SELECT deduplication, distinct_signals, effective_count, citizen_signal FROM reporting.ablation_dedup ORDER BY distinct_signals DESC"),
    ],
    "2025-10-30T18:00:00.000Z", "2025-12-04T18:00:00.000Z", "10s",
)  # fmt: skip

OUT.mkdir(exist_ok=True)
for board in (operations, analysis):
    (OUT / f"{board['uid']}.json").write_text(json.dumps(board, indent=2) + "\n")
    print(
        f"wrote {board['uid']}.json with {sum(p['type'] != 'row' for p in board['panels'])} panels"
    )
