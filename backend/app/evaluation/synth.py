"""Labelled synthetic DMA histories for offline evaluation.

The data pack has twelve labelled rows, far too few to measure a detector. This module builds
many DMAs with a known event on the last day(s). The event shapes follow the signatures in the
data pack README, so the results measure how well each detector separates *those* signatures
at different sizes and noise levels. They are not a claim about accuracy on a real network.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import numpy as np

from app.ingest.history import CV_APPARENT_LOSS, CV_CONSUMPTION, CV_NIGHT_FLOW
from app.intelligence.contracts import MetricPoint

EVENT_CLASSES = (
    "normal",
    "leak_step",
    "leak_drift",
    "billing_artifact",
    "demand_surge",
    "loss_plus_demand",
    "meter_fault",
)
LEAK_CLASSES = {"leak_step", "leak_drift", "loss_plus_demand"}
START = datetime(2025, 10, 1, tzinfo=UTC)
BASELINE_DAYS = 31
DRIFT_DAYS = 10


@dataclass
class SyntheticCase:
    case_id: str
    event: str
    magnitude: float  # leak size as a share of baseline inflow (0 when there is no leak)
    metrics: list[MetricPoint]
    event_start: datetime
    evaluate_at: datetime


def _point(ts: datetime, consumption: float, night: float, inflow: float) -> MetricPoint:
    return MetricPoint(
        ts=ts,
        metered_consumption_kl=round(consumption, 3),
        night_flow_kl_h=round(night, 3),
        inflow_kl=round(inflow, 3),
        is_generated=True,
    )


def make_case(
    event: str, index: int, rng: np.random.Generator, noise_scale: float = 1.0
) -> SyntheticCase:
    consumption0 = rng.uniform(200, 700)
    loss0 = consumption0 * rng.uniform(0.02, 0.06)
    inflow0 = consumption0 + loss0
    night0 = inflow0 / 24 * rng.uniform(0.45, 0.65)

    def day(
        ts: datetime, cons_mult: float = 1.0, extra_loss: float = 0.0, night_mult: float = 1.0
    ) -> MetricPoint:
        consumption = consumption0 * cons_mult * (1 + rng.normal(0, CV_CONSUMPTION * noise_scale))
        loss = loss0 * (1 + rng.normal(0, CV_APPARENT_LOSS * noise_scale)) + extra_loss
        # A leak runs all day, so it lifts the overnight minimum by roughly loss / 24.
        leak_night = extra_loss / 24 * rng.uniform(0.85, 1.15)
        night = (night0 * night_mult + leak_night) * (
            1 + rng.normal(0, CV_NIGHT_FLOW * noise_scale)
        )
        return _point(ts, consumption, night, consumption + loss)

    rows = [day(START + timedelta(days=d)) for d in range(BASELINE_DAYS)]
    start = START + timedelta(days=BASELINE_DAYS)
    magnitude = 0.0
    if event == "normal":
        rows.append(day(start))
    elif event == "leak_step":
        magnitude = rng.uniform(0.005, 0.30)  # down to leaks too small to see in one day
        rows.append(day(start, extra_loss=magnitude * inflow0))
    elif event == "leak_drift":
        magnitude = rng.uniform(0.02, 0.30)
        for d in range(DRIFT_DAYS):
            rows.append(
                day(
                    start + timedelta(days=d), extra_loss=magnitude * inflow0 * (d + 1) / DRIFT_DAYS
                )
            )
    elif event == "billing_artifact":
        cons = (
            consumption0
            * rng.uniform(1.15, 1.50)
            * (1 + rng.normal(0, CV_CONSUMPTION * noise_scale))
        )
        night = night0 * (1 + rng.normal(0, CV_NIGHT_FLOW * noise_scale))
        inflow = inflow0 * (1 + rng.normal(0, CV_CONSUMPTION * noise_scale))
        rows.append(_point(start, cons, night, inflow))  # consumption only; inflow does not move
    elif event == "demand_surge":
        rows.append(
            day(start, cons_mult=rng.uniform(1.06, 1.20), night_mult=rng.uniform(0.99, 1.02))
        )
    elif event == "loss_plus_demand":
        magnitude = rng.uniform(0.05, 0.30)
        rows.append(day(start, cons_mult=rng.uniform(1.06, 1.20), extra_loss=magnitude * inflow0))
    elif event == "meter_fault":
        # An inflow meter under-reads: inflow drops, nothing else moves. No README signature
        # describes this, so only a general anomaly check can notice it.
        cons = consumption0 * (1 + rng.normal(0, CV_CONSUMPTION * noise_scale))
        night = night0 * (1 + rng.normal(0, CV_NIGHT_FLOW * noise_scale))
        rows.append(_point(start, cons, night, inflow0 * rng.uniform(0.70, 0.90)))
    else:
        raise ValueError(event)
    return SyntheticCase(f"{event}-{index}", event, magnitude, rows, start, rows[-1].ts)


def make_dataset(
    per_class: int = 300, seed: int = 20261204, noise_scale: float = 1.0
) -> list[SyntheticCase]:
    rng = np.random.default_rng(seed)
    return [make_case(e, i, rng, noise_scale) for e in EVENT_CLASSES for i in range(per_class)]
