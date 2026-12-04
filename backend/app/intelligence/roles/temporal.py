"""Role 1: temporal / NRW anomaly.

Everything is measured against the DMA's own baseline, never against absolute levels. The
pattern rules implement the signatures stated in the data pack README:

* leak: night flow rises and apparent loss (inflow - consumption) widens;
* billing artifact: consumption jumps, inflow and night flow stay flat, apparent loss negative;
* demand surge: consumption and inflow rise together, night flow flat.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

import numpy as np
from sklearn.ensemble import IsolationForest

from app.intelligence.contracts import Evidence, MetricPoint, Pattern, RoleOutput
from app.intelligence.policy import TemporalPolicy

ROLE = "temporal"
VERSION = "1.0.0"
LOSS_PATTERNS = {"suspected_physical_loss", "loss_plus_demand", "emerging_drift"}


@dataclass
class TemporalFeatures:
    current: MetricPoint
    previous: MetricPoint | None
    day: datetime
    baseline_rows: int
    real_days: int
    base_night_flow: float
    base_consumption: float
    base_inflow: float | None
    base_apparent_loss: float | None
    night_flow_uplift: float
    consumption_change: float
    inflow_change: float | None
    apparent_loss: float | None
    apparent_loss_excess: float | None
    apparent_loss_excess_share: float | None
    night_flow_z: float
    cusum: float
    rising: bool
    day_over_day_night_flow: float | None
    loss_strength: float
    loss_band_kl_day: tuple[float, float]

    def relative_vector(self) -> list[float] | None:
        """Scale-free description of the day, used by the pooled anomaly model."""
        if self.inflow_change is None or self.apparent_loss_excess_share is None:
            return None
        return [
            self.night_flow_uplift,
            self.consumption_change,
            self.inflow_change,
            self.apparent_loss_excess_share,
        ]


def _day(ts: datetime) -> datetime:
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def baseline_rows(
    metrics: list[MetricPoint], day: datetime, policy: TemporalPolicy
) -> list[MetricPoint]:
    start = day - timedelta(days=policy.baseline_window_days + policy.baseline_gap_days)
    end = day - timedelta(days=policy.baseline_gap_days)
    return [m for m in metrics if start <= m.ts < end]


def loss_strength(
    night_flow_uplift: float, excess_share: float | None, policy: TemporalPolicy
) -> float:
    night = min(1.0, max(0.0, night_flow_uplift / policy.night_flow_full_scale))
    if excess_share is None:
        return 0.5 * night  # without inflow only half of the evidence exists
    loss = min(1.0, max(0.0, excess_share / policy.apparent_loss_full_scale))
    return 0.5 * night + 0.5 * loss


def compute_features(
    metrics: list[MetricPoint],
    as_of: datetime,
    policy: TemporalPolicy,
    cusum_reset_at: datetime | None = None,
) -> TemporalFeatures | None:
    """Features for the latest reading at or before `as_of`. None if there is no usable data."""
    rows = sorted((m for m in metrics if m.ts <= as_of), key=lambda m: m.ts)
    if not rows:
        return None
    current = rows[-1]
    day = _day(current.ts)
    base = baseline_rows(rows, day, policy)
    if not base:
        return None

    base_night = median(m.night_flow_kl_h for m in base)
    base_cons = median(m.metered_consumption_kl for m in base)
    with_inflow = [m for m in base if m.inflow_kl is not None]
    base_inflow = median(m.inflow_kl for m in with_inflow) if with_inflow else None  # type: ignore[type-var]
    base_al = (
        median(m.inflow_kl - m.metered_consumption_kl for m in with_inflow)  # type: ignore[operator]
        if with_inflow
        else None
    )

    uplift = current.night_flow_kl_h / base_night - 1
    cons_change = current.metered_consumption_kl / base_cons - 1
    inflow_change = al = al_excess = al_share = None
    if current.inflow_kl is not None and base_inflow is not None and base_al is not None:
        inflow_change = current.inflow_kl / base_inflow - 1
        al = current.inflow_kl - current.metered_consumption_kl
        al_excess = al - base_al
        al_share = al_excess / base_inflow

    # Robust spread: MAD scaled to a standard deviation, with a floor so a very quiet
    # baseline cannot turn noise into huge z-scores.
    mad = median(abs(m.night_flow_kl_h - base_night) for m in base)
    sigma = max(1.4826 * mad, policy.mad_floor_share * base_night)
    z = (current.night_flow_kl_h - base_night) / sigma

    # One-sided CUSUM on standardised night flow. It accumulates small daily rises that no
    # single-day threshold would catch. It restarts after a repair.
    window_start = day - timedelta(days=policy.cusum_days)
    if cusum_reset_at is not None:
        window_start = max(window_start, cusum_reset_at)
    cusum = 0.0
    for m in rows:
        if window_start < m.ts <= current.ts:
            cusum = max(0.0, cusum + (m.night_flow_kl_h - base_night) / sigma - policy.cusum_k)

    earlier = [m for m in rows if _day(m.ts) < day]
    previous = earlier[-1] if earlier else None
    dod = None if previous is None else current.night_flow_kl_h / previous.night_flow_kl_h - 1
    rising = previous is not None and current.night_flow_kl_h > previous.night_flow_kl_h

    estimates = [max(0.0, (current.night_flow_kl_h - base_night) * 24)]
    if al_excess is not None:
        estimates.append(max(0.0, al_excess))

    return TemporalFeatures(
        current=current,
        previous=previous,
        day=day,
        baseline_rows=len(base),
        real_days=sum(1 for m in rows if not m.is_generated and m.ts < day),
        base_night_flow=base_night,
        base_consumption=base_cons,
        base_inflow=base_inflow,
        base_apparent_loss=base_al,
        night_flow_uplift=uplift,
        consumption_change=cons_change,
        inflow_change=inflow_change,
        apparent_loss=al,
        apparent_loss_excess=al_excess,
        apparent_loss_excess_share=al_share,
        night_flow_z=z,
        cusum=cusum,
        rising=rising,
        day_over_day_night_flow=dod,
        loss_strength=loss_strength(uplift, al_share, policy),
        loss_band_kl_day=(min(estimates), max(estimates)),
    )


def classify(f: TemporalFeatures, policy: TemporalPolicy, use_cusum: bool = True) -> str:
    """Primary pattern from the README signatures. Order matters: most specific first."""
    flat_night = abs(f.night_flow_uplift) < policy.flat_night_flow
    cons_up = f.consumption_change >= policy.demand_min_rise
    inflow_up = f.inflow_change is not None and f.inflow_change >= policy.demand_min_rise
    if (
        f.consumption_change >= policy.billing_min_consumption_rise
        and f.inflow_change is not None
        and abs(f.inflow_change) < policy.billing_max_inflow_change
        and flat_night
        and f.apparent_loss is not None
        and f.apparent_loss < 0
    ):
        return "billing_artifact"
    if f.loss_strength >= policy.loss_threshold:
        return "loss_plus_demand" if cons_up and inflow_up else "suspected_physical_loss"
    if cons_up and inflow_up and flat_night:
        return "demand_surge"
    if (
        use_cusum
        and f.loss_strength >= policy.ambiguous_floor
        and f.cusum > policy.cusum_h
        and f.rising
    ):
        return "emerging_drift"  # too small for one day, but it keeps accumulating
    return "normal"


def signal_for(pattern: str, f: TemporalFeatures, policy: TemporalPolicy) -> float:
    if pattern in LOSS_PATTERNS:
        return f.loss_strength
    if f.loss_strength >= policy.ambiguous_floor or pattern == "unusual_pattern_unclassified":
        return 0.0
    return policy.flat_signal


class PooledAnomalyModel:
    """Isolation Forest over scale-free daily features pooled across all DMAs.

    It is trained on baseline days only, which are mostly generated, so it cannot tell a leak
    from a billing artifact. Its one job is to catch days that are unusual in a way none of the
    signature rules describes, so they are surfaced as "unusual pattern" instead of "normal".
    """

    def __init__(self, vectors: list[list[float]], policy: TemporalPolicy) -> None:
        self.ready = len(vectors) >= 30
        if not self.ready:
            return
        data = np.asarray(vectors, dtype=float)
        self._model = IsolationForest(
            n_estimators=policy.anomaly_trees, random_state=0, contamination="auto"
        ).fit(data)
        scores = self._model.score_samples(data)
        # Below the 1st percentile of baseline scores, minus a margin: about one normal day
        # in a hundred is expected to cross it.
        self.threshold = float(np.quantile(scores, 0.01)) - policy.anomaly_margin

    def score(self, vector: list[float]) -> float:
        return float(self._model.score_samples(np.asarray([vector], dtype=float))[0])

    def is_anomalous(self, vector: list[float] | None) -> bool | None:
        if not self.ready or vector is None:
            return None
        return self.score(vector) < self.threshold


def fit_anomaly_model(
    metrics_by_dma: dict[str, list[MetricPoint]], as_of: datetime, policy: TemporalPolicy
) -> PooledAnomalyModel:
    vectors: list[list[float]] = []
    for metrics in metrics_by_dma.values():
        latest = compute_features(metrics, as_of, policy)
        if latest is None:
            continue
        for row in baseline_rows(sorted(metrics, key=lambda m: m.ts), latest.day, policy):
            if row.inflow_kl is None or latest.base_inflow is None:
                continue
            base_al = latest.base_apparent_loss or 0.0
            vectors.append(
                [
                    row.night_flow_kl_h / latest.base_night_flow - 1,
                    row.metered_consumption_kl / latest.base_consumption - 1,
                    row.inflow_kl / latest.base_inflow - 1,
                    (row.inflow_kl - row.metered_consumption_kl - base_al) / latest.base_inflow,
                ]
            )
    return PooledAnomalyModel(vectors, policy)


def _quality(f: TemporalFeatures, flags: list[str], policy: TemporalPolicy) -> float:
    quality = 1.0
    for flag in dict.fromkeys(flags):
        quality *= policy.flag_quality.get(flag, 0.6)
    if f.real_days < policy.min_real_days:
        quality *= policy.thin_history_quality
    if f.current.inflow_kl is None:
        quality *= policy.missing_inflow_quality
    return round(quality, 4)


def _pct(value: float | None) -> float | None:
    return None if value is None else round(value * 100, 1)


def temporal_role(
    dma_id: str,
    metrics: list[MetricPoint],
    as_of: datetime,
    policy: TemporalPolicy,
    *,
    overlay_flags: list[str] | None = None,
    cusum_reset_at: datetime | None = None,
    anomaly_model: PooledAnomalyModel | None = None,
) -> RoleOutput:
    f = compute_features(metrics, as_of, policy, cusum_reset_at)
    if f is None:
        return RoleOutput(
            role=ROLE, version=VERSION, status="degraded", quality=0.0, gaps=["no_metric_history"]
        )

    pattern = classify(f, policy)
    anomalous = anomaly_model.is_anomalous(f.relative_vector()) if anomaly_model else None
    recovering = (
        cusum_reset_at is not None
        and pattern == "normal"
        and f.previous is not None
        and f.current.night_flow_kl_h < f.previous.night_flow_kl_h
        and f.previous.night_flow_kl_h / f.base_night_flow - 1 >= policy.widening_min_share
    )
    if recovering:
        pattern = "recovering"  # still above baseline, but falling after a repair
    elif pattern == "normal" and anomalous:
        pattern = "unusual_pattern_unclassified"
    signal = signal_for(pattern, f, policy)

    patterns = [Pattern(code=pattern, strength=round(f.loss_strength, 3))]
    if pattern in LOSS_PATTERNS:
        step = (
            f.day_over_day_night_flow is not None
            and f.day_over_day_night_flow >= policy.step_min_jump
        )
        if f.night_flow_uplift >= policy.flat_night_flow:
            code = "night_flow_step" if step else "night_flow_drift"
            patterns.append(Pattern(code=code, strength=round(f.night_flow_uplift, 3)))
        if (
            f.apparent_loss_excess_share is not None
            and f.apparent_loss_excess_share >= policy.widening_min_share
        ):
            patterns.append(
                Pattern(
                    code="apparent_loss_widening", strength=round(f.apparent_loss_excess_share, 3)
                )
            )

    flags = list(f.current.flags) + [x for x in (overlay_flags or []) if x != "ok"]
    gaps: list[str] = []
    status = "ok"
    if f.baseline_rows < policy.min_baseline_rows:
        gaps.append("short_baseline")
        status, signal = "degraded", 0.0
    if f.current.inflow_kl is None:
        gaps.append("inflow_missing_apparent_loss_unknown")
    if f.real_days < policy.min_real_days:
        gaps.append("thin_real_history")
    if any(flag in ("stale", "estimated", "interpolated") for flag in flags):
        status = "degraded"
        gaps.append("readings_flagged_" + "_".join(sorted({x for x in flags if x != "ok"})))

    cur = f.current

    def reading(field: str, value: float | None, unit: str) -> Evidence:
        return Evidence(
            source="dma_metric",
            ref=cur.ref,
            field=field,
            value=value,
            unit=unit,
            observed_at=cur.ts,
            is_generated=cur.is_generated,
        )

    evidence = [
        reading("night_flow_kl_h", cur.night_flow_kl_h, "kL/h"),
        reading("metered_consumption_kl", cur.metered_consumption_kl, "kL/day"),
        reading("inflow_kl", cur.inflow_kl, "kL/day"),
        Evidence(
            source="baseline",
            field="night_flow_median",
            value=round(f.base_night_flow, 2),
            unit="kL/h",
            note=f"{f.baseline_rows} baseline days, {f.real_days} real days of history",
        ),
        Evidence(source="derived", field="night_flow_uplift_pct", value=_pct(f.night_flow_uplift)),
        Evidence(
            source="derived",
            field="apparent_loss_kl_day",
            value=None if f.apparent_loss is None else round(f.apparent_loss, 1),
            unit="kL/day",
        ),
    ]

    return RoleOutput(
        role=ROLE,
        version=VERSION,
        status=status,
        signal=round(signal, 3),
        quality=_quality(f, flags, policy),
        patterns=patterns,
        evidence=evidence,
        gaps=gaps,
        details={
            "dma_id": dma_id,
            "observed_at": cur.ts,
            "flags": list(dict.fromkeys(flags)),
            "night_flow_uplift_pct": _pct(f.night_flow_uplift),
            "consumption_change_pct": _pct(f.consumption_change),
            "inflow_change_pct": _pct(f.inflow_change),
            "apparent_loss_kl_day": None if f.apparent_loss is None else round(f.apparent_loss, 1),
            "apparent_loss_excess_kl_day": (
                None if f.apparent_loss_excess is None else round(f.apparent_loss_excess, 1)
            ),
            "night_flow_z": round(f.night_flow_z, 1),
            "cusum": round(f.cusum, 1),
            "cusum_alarm": f.cusum > policy.cusum_h,
            "loss_strength": round(f.loss_strength, 3),
            # A loss estimate is only meaningful when the pattern is a loss.
            "loss_band_kl_day": (
                [round(f.loss_band_kl_day[0]), round(f.loss_band_kl_day[1])]
                if pattern in LOSS_PATTERNS or pattern == "recovering"
                else [0, 0]
            ),
            # Mass balance: extra inflow splits exactly into extra demand and extra loss.
            "inflow_excess_kl_day": (
                None
                if f.base_inflow is None or cur.inflow_kl is None
                else round(cur.inflow_kl - f.base_inflow, 1)
            ),
            "demand_component_kl_day": round(cur.metered_consumption_kl - f.base_consumption, 1),
            "baseline_rows": f.baseline_rows,
            "real_days": f.real_days,
            "anomaly_model_flag": anomalous,
        },
    )
