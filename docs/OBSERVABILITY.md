# Observability

## Health

| Endpoint | Meaning |
|---|---|
| `GET /healthz` | The process is up |
| `GET /readyz` | The database is reachable and migrated (503 otherwise) |
| `GET /health` | Per component: database, intelligence service, ingest status, each role, each sensor feed with its age, the ranker in use, fault switches |

`/health` reports `ok`, `degraded` (a role, the model service or ingest is impaired) or `down` (no database).

## Logs

Both services write one JSON object per line to stdout: `ts`, `level`, `event`, `service`, `component`, `request_id`, plus event fields. `docker compose logs api` shows them.

| Event | When |
|---|---|
| `request.completed` | Every API request, with route, status and duration |
| `ingest.rejected` | A row was rejected: entity, line and reason codes only |
| `ingest.batch_completed` | Counts per batch |
| `fusion.decision` | One per DMA per scoring run: rank, assessment, risk, confidence, ceilings, policy version |
| `fusion.conflict` | A conflict rule fired |
| `scoring.fallback_activated` | The model service could not be reached |
| `scoring.snapshot_stored` | A new ranking was stored |
| `feed.status_applied` | Sensor feed statuses changed |
| `case.transition` | A case changed status: actor, role, from, to |
| `fault.switch_changed` | An admin changed a fault switch |
| `database.unavailable` | A database call failed |
| `auth.login`, `auth.login_failed` | Sign-in attempts |

Phone numbers and e-mail addresses are masked in every logged string. Citizen report text is never logged.

## Metrics

Both services expose `/metrics`. Prometheus scrapes them every 5 seconds.

| Metric | Meaning |
|---|---|
| `http_requests_total`, `http_request_duration_*` | Traffic, status and latency per route |
| `ingest_rows_total{entity,result}` | Rows accepted, skipped as duplicates, rejected |
| `ingest_rejections_total{entity,reason}` | Rejections by reason code |
| `scoring_runs_total{ranker,trigger}` | Scoring runs, primary or fallback |
| `scoring_duration_seconds`, `scoring_stage_duration_seconds{stage}` | Time per run and per stage |
| `fallback_active`, `intelligence_up` | Model service state |
| `role_status{role}` | 1 ok, 0.5 degraded, 0 unavailable |
| `queue_items{band}` | Queue by confidence band |
| `review_required_items`, `degraded_dmas` | Items needing review; DMAs on degraded data |
| `fusion_conflicts_total{rule}`, `confidence_caps_total{cap}` | Conflict rules fired; ceilings in force |
| `case_transitions_total{from_status,to_status}`, `cases_by_status{status}` | Case workflow |
| `database_up`, `stale_snapshots_served_total` | Database state as seen by the api |
| `replay_clock_timestamp_seconds` | The replay clock |

## Dashboards

Grafana loads two dashboards from files, with no manual setup.

- **Operations: service health and decision safety** (Prometheus). Service status, ranker in use, traffic, latency percentiles, error rate, role status, queue by confidence band, scoring time by stage, conflicts, ceilings, rejections and case activity.
- **Water loss analysis: queue, signals and evaluation** (PostgreSQL). The ranked queue and what moved each rank, night flow and apparent loss per DMA, reports against distinct signals, sensor feeds, queue history, cases with their audit trail, and the four ablation tables.

The PostgreSQL datasource uses a read-only user limited to the `reporting` views. The analysis dashboard's time range is fixed to late 2025, where the data pack's dates fall.

Dashboards are generated from `monitoring/grafana/build_dashboards.py`. `make check-dashboards` runs every panel's query through Grafana and fails on any error; CI runs it too.

Operations, captured after replaying scenarios B and C and running the invalid-ingest sample:

![Grafana operations dashboard](screenshots/10-grafana-operations.png)

Water loss analysis:

![Grafana analysis dashboard](screenshots/11-grafana-analysis.png)

The operator UI has its own Overview tab for a quick look, with the alerts currently firing and links out to these dashboards:

![Overview tab](screenshots/06-overview.png)

## Alert rules

Defined in `monitoring/prometheus/rules.yml` and visible in Prometheus under Alerts.

| Alert | Fires when |
|---|---|
| `ServiceDown` | The api or intelligence service stops answering scrapes |
| `DatabaseUnavailable` | The api cannot reach the database |
| `HighErrorRate` | More than 5% of api requests fail |
| `SlowRequests` | api p95 latency is above 500 ms |
| `FallbackRankerActive` | The queue is ordered by fallback rules |
| `IntelligenceRoleUnavailable` | A role is unavailable |
| `DegradedDmas` | Any DMA is scored on stale, flagged or missing data |
| `ItemsAwaitingReview` | Items have needed review for 5 minutes |
| `IngestRejectionSpike` | More than 5 rows rejected in 5 minutes |

There is no Alertmanager: alerts are shown, not routed.
