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


class Policy(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: str = "1.0.0"
    temporal: TemporalPolicy = TemporalPolicy()
    hydraulic: HydraulicPolicy = HydraulicPolicy()
    citizen: CitizenPolicy = CitizenPolicy()


DEFAULT_POLICY = Policy()
