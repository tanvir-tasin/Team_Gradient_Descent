"""fault switches and reporting views

Revision ID: 0005
Revises: 0004
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


# Read-only views for Grafana. They expose numbers and statuses only: no citizen report text,
# no case notes, no user accounts. The Grafana database user can read this schema and nothing else.
REPORTING_VIEWS = """
CREATE SCHEMA IF NOT EXISTS reporting;

CREATE VIEW reporting.night_flow AS
SELECT m.dma_id, d.name AS dma_name, m.ts, m.night_flow_kl_h, m.metered_consumption_kl, m.inflow_kl,
       m.inflow_kl - m.metered_consumption_kl AS apparent_loss_kl, m.is_generated, m.source
FROM dma_metric m JOIN dma d USING (dma_id);

CREATE VIEW reporting.queue_history AS
SELECT s.id AS snapshot_id, s.created_at, s.as_of, s.ranker, s.trigger, s.policy_version,
       (i->>'rank')::int AS rank, i->>'dma_id' AS dma_id, i->>'dma_name' AS dma_name,
       (i->>'priority_score')::float AS priority_score, (i->>'risk')::float AS risk,
       (i->>'confidence')::float AS confidence, i->>'confidence_band' AS confidence_band,
       i->>'assessment' AS assessment, (i->>'review_required')::boolean AS review_required,
       (i->>'degraded')::boolean AS degraded, i->>'next_step' AS next_step,
       (i->'factor_breakdown'->>'temporal')::float AS factor_temporal,
       (i->'factor_breakdown'->>'hydraulic')::float AS factor_hydraulic,
       (i->'factor_breakdown'->>'citizen')::float AS factor_citizen,
       (i->'factor_breakdown'->>'impact_score')::float AS impact_score,
       (i->'role_details'->'citizen'->>'raw_count')::int AS reports_raw,
       (i->'role_details'->'citizen'->>'distinct_signals')::int AS reports_distinct
FROM ranking_snapshot s, jsonb_array_elements(s.payload->'items') AS i;

CREATE VIEW reporting.queue_latest AS
SELECT * FROM reporting.queue_history
WHERE snapshot_id = (SELECT max(id) FROM ranking_snapshot);

CREATE VIEW reporting.cases AS
SELECT case_ref, dma_id, title, status, owner, assignee_role AS sent_to, assigned_crew_id, next_step,
       work_order_id, closure_reason, opened_as_of, created_at, updated_at
FROM case_file;

CREATE VIEW reporting.case_events AS
SELECT c.case_ref, c.dma_id, e.seq, e.event_type, e.from_status, e.to_status, e.actor_role,
       e.occurred_as_of, e.recorded_at
FROM case_event e JOIN case_file c ON c.id = e.case_id;

CREATE VIEW reporting.report_counts AS
SELECT date_trunc('hour', ts) AS hour, coalesce(dma_id_hint, 'no hint') AS dma_id, channel, language,
       count(*) AS reports, count(*) FILTER (WHERE duplicate_of IS NOT NULL) AS flagged_duplicates
FROM citizen_report GROUP BY 1, 2, 3, 4;

CREATE VIEW reporting.ingest_batches AS
SELECT id AS batch_id, entity, source, filename, received, accepted, skipped_duplicate, rejected, created_at
FROM ingest_batch;

CREATE VIEW reporting.ingest_rejections AS
SELECT r.batch_id, r.entity, r.row_number, reason, r.created_at
FROM ingest_rejection r, unnest(r.reasons) AS reason;

CREATE VIEW reporting.sensor_feeds AS
SELECT sensor_id, dma_id, feed_status, last_live_at, reported_at FROM sensor_feed_status;

CREATE VIEW reporting.work_orders AS
SELECT wo_id, dma_id, type, status, priority_hint, sla_hours_remaining, assignee_role, opened_at, closed_at
FROM work_order;

CREATE VIEW reporting.ablation_temporal AS
SELECT n.noise, v.key AS variant,
       (v.value->>'leak_recall')::float AS leak_recall,
       (v.value->>'leak_precision')::float AS leak_precision,
       (v.value->>'false_leak_rate_billing_artifact')::float AS billing_artifacts_called_leak,
       (v.value->>'false_leak_rate_demand_surge')::float AS demand_surges_called_leak,
       (v.value->>'pattern_accuracy')::float AS pattern_named_correctly,
       (v.value->>'drift_mean_days_to_detect')::float AS days_to_detect_drift,
       (v.value->>'meter_fault_noticed')::float AS unmodelled_faults_noticed,
       (v.value->>'normal_days_flagged_as_anything')::float AS normal_days_flagged
FROM evaluation_result e,
     (VALUES ('as observed', 'temporal'), ('three times', 'temporal_noisy')) AS n(noise, block),
     jsonb_each(e.payload->n.block->'variants') AS v
WHERE e.name = 'role_ablation';

CREATE VIEW reporting.ablation_roles AS
SELECT st.key AS state, r.key AS roles, r.value->>'watched' AS watched_dma,
       (r.value->>'watched_rank')::int AS rank, (r.value->>'watched_risk')::float AS risk,
       (r.value->>'watched_confidence')::float AS confidence, r.value->>'watched_band' AS band,
       (r.value->>'watched_review_required')::boolean AS review_required,
       r.value->'top_three'->>0 AS first_in_queue
FROM evaluation_result e, jsonb_each(e.payload->'roles') AS st, jsonb_each(st.value) AS r
WHERE e.name = 'role_ablation';

CREATE VIEW reporting.ablation_fusion_policy AS
SELECT c.key AS scenario_case, p.key AS policy, p.value->>'watched_assessment' AS assessment,
       p.value->>'watched_next_step' AS next_step, (p.value->>'watched_confidence')::float AS confidence,
       p.value->>'watched_band' AS band, (p.value->>'watched_review_required')::boolean AS review_required,
       (p.value->>'watched_crew_suggested')::boolean AS crew_suggested
FROM evaluation_result e, jsonb_each(e.payload->'fusion_policy') AS c, jsonb_each(c.value) AS p
WHERE e.name = 'role_ablation';

CREATE VIEW reporting.ablation_dedup AS
SELECT l.key AS deduplication, (l.value->>'distinct_signals')::int AS distinct_signals,
       (l.value->>'effective_count')::float AS effective_count,
       (l.value->>'citizen_signal')::float AS citizen_signal
FROM evaluation_result e, jsonb_each(e.payload->'dedup'->'levels') AS l
WHERE e.name = 'role_ablation';
"""


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.create_table('evaluation_result',
    sa.Column('name', sa.String(length=64), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('name')
    )
    op.add_column('system_state', sa.Column('disabled_roles', postgresql.ARRAY(sa.String(length=32)), server_default='{}', nullable=False))
    op.add_column('system_state', sa.Column('force_fallback', sa.Boolean(), server_default='false', nullable=False))
    # ### end Alembic commands ###
    op.execute(REPORTING_VIEWS)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS reporting CASCADE")
    # ### commands auto generated by Alembic - please adjust! ###
    op.drop_column('system_state', 'force_fallback')
    op.drop_column('system_state', 'disabled_roles')
    op.drop_table('evaluation_result')
    # ### end Alembic commands ###
