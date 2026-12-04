"""The single, versioned set of policy parameters used by every role.

These are design choices, not learned values: the data pack is far too small to learn them.
Each threshold is tied to a signature stated in the data pack README or to variation measured
in the starter rows. Change a value here, bump `version`, and update the golden tests.
"""

from pydantic import BaseModel, ConfigDict


class TemporalPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    baseline_window_days: int = 28
    baseline_gap_days: int = 3  # keeps a developing leak out of its own baseline
    min_baseline_rows: int = 7
    night_flow_full_scale: float = 0.15  # uplift that counts as full strength
    apparent_loss_full_scale: float = 0.05  # excess loss as a share of baseline inflow
    loss_threshold: float = 0.25  # loss strength at or above this is a loss pattern
    ambiguous_floor: float = 0.10  # below this, fresh flat readings count against a leak
    flat_signal: float = -0.5
    billing_min_consumption_rise: float = 0.10
    billing_max_inflow_change: float = 0.02
    flat_night_flow: float = 0.03
    demand_min_rise: float = 0.05
    step_min_jump: float = 0.10  # day-over-day night-flow jump that reads as a step
    widening_min_share: float = 0.03
    cusum_k: float = 0.5
    cusum_h: float = 5.0
    cusum_days: int = 7
    mad_floor_share: float = 0.005
    anomaly_trees: int = 100
    anomaly_margin: float = 0.05
    flag_quality: dict[str, float] = {
        "ok": 1.0,
        "billing_batch": 1.0,  # night flow is unaffected; the pattern rule handles consumption
        "estimated": 0.8,
        "interpolated": 0.8,
        "stale": 0.6,
    }
    min_real_days: int = 3
    thin_history_quality: float = 0.8
    missing_inflow_quality: float = 0.7


class HydraulicPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    severity: dict[str, float] = {"low": 0.3, "medium": 0.6, "high": 0.9}
    recency_ongoing: float = 1.0
    recency_24h: float = 0.7
    recency_72h: float = 0.4
    work_order_full_age_days: float = 14.0
    work_order_type: dict[str, float] = {
        "suspected_leak": 1.0,
        "pressure_survey": 0.6,
        "meter_audit": 0.0,
        "illegal_connection_review": 0.0,  # a review category, never evidence of anything
    }
    pressure_weight: float = 0.6
    work_order_weight: float = 0.4
    quiet_live_sensor_signal: float = -0.3
    quiet_threshold: float = 0.05
    feed_quality: dict[str, float] = {"live": 1.0, "stale": 0.6, "offline": 0.2}
    no_sensor_quality: float = 0.4


class CitizenPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    window_hours: float = 24.0
    incident_window_minutes: float = 60.0
    near_duplicate_cosine: float = 0.9
    channel_weight: dict[str, float] = {
        "call_center": 1.0,
        "ward_booth": 1.0,
        "app": 0.8,
        "social": 0.5,
    }
    symptom_weight: dict[str, float] = {
        "no_water": 1.0,
        "low_pressure": 1.0,
        "leak_visible": 1.0,
        "water_quality": 0.3,
        "ambiguous": 0.5,
        "vague": 0.3,
        "off_topic_waterlogging": 0.0,
    }
    full_signal_count: float = 3.0  # effective independent reports that count as full strength
    fuzzy_match_score: float = 88.0  # landmark spelling
    phrase_match_score: float = 85.0  # Banglish symptom phrases
    nearest_centroid_km: float = 1.5


class FusionPolicy(BaseModel):
    """How role signals become risk, and how data quality becomes confidence."""

    model_config = ConfigDict(frozen=True)

    # Risk is a logistic function of weighted signals (log-odds). With these weights, reports
    # alone can never push risk above 0.50, and flow evidence alone tops out near 0.82.
    prior_log_odds: float = -1.5
    weight_temporal: float = 3.0
    weight_hydraulic: float = 1.5
    weight_citizen: float = 1.5

    # Confidence is a weighted mean of role quality, then limited by ceilings.
    confidence_weight_temporal: float = 0.50
    confidence_weight_hydraulic: float = 0.25
    confidence_weight_citizen: float = 0.25
    cap_global: float = 0.90  # baselines are mostly generated data
    cap_degraded: float = 0.79  # stale data, thin history or a missing role: never "high"
    cap_unsafe: float = 0.54  # conflict, offline sensor, fallback, ingest down: always "low"
    band_high: float = 0.80
    band_medium: float = 0.55

    conflict_citizen_min: float = 0.5
    conflict_fresh_quality: float = 0.8
    conflict_hydraulic_discount: float = 0.5
    conflict_pressure_min: float = 0.6
    unresolved_reports_quality: float = 0.5

    # Evaluation switches. Always on in production; the ablation study turns them off.
    enable_conflict_rules: bool = True
    enable_confidence_caps: bool = True


class ImpactPolicy(BaseModel):
    model_config = ConfigDict(frozen=True)

    weight_loss: float = 0.35
    weight_sites: float = 0.25
    weight_population: float = 0.15
    weight_sla: float = 0.25
    loss_reference_kl_day: float = 200.0
    population_reference: float = 60_000.0
    sla_reference_hours: float = 168.0
    site_weight: dict[str, float] = {"hospital": 1.0, "clinic": 0.8, "school": 0.6, "other": 0.3}
    # Priority = 100 x risk x (floor + (1 - floor) x impact): impact can double a priority but
    # cannot create one where there is no risk.
    impact_floor: float = 0.5
    crew_cross_zone_penalty: float = 10.0
    crew_min_priority: float = 20.0
    crew_for_step: dict[str, list[str]] = {
        "acoustic_survey": ["acoustic_survey"],
        "field_verification": ["pressure_survey", "acoustic_survey"],
        "meter_billing_audit": ["meter_audit"],
    }


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: str = "1.0.0"
    temporal: TemporalPolicy = TemporalPolicy()
    hydraulic: HydraulicPolicy = HydraulicPolicy()
    citizen: CitizenPolicy = CitizenPolicy()
    fusion: FusionPolicy = FusionPolicy()
    impact: ImpactPolicy = ImpactPolicy()


DEFAULT_POLICY = Policy()
