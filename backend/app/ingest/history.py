"""Baseline history extension (required by the brief, section 12).

The starter data covers one to four days per DMA. For every DMA this generates 28 daily
rows ending the day before its earliest starter row, anchored on that row.

Assumptions, repeated in docs/DATA_NOTE.md:
* The earliest observed day of each DMA is treated as normal operation.
* Day-to-day noise follows what the starter rows show: night flow 0.7 %, consumption 0.5 %,
  apparent loss 5 % (coefficients of variation). Starter rows show no weekday effect, so
  none is added.
* Inflow is consumption plus apparent loss, so apparent loss stays small and steady.

The generator is deterministic (seeded per DMA) and never reads ground_truth_tag.
"""

import zlib
from datetime import datetime, timedelta
from typing import Any

import numpy as np

BASELINE_DAYS = 28
CV_NIGHT_FLOW = 0.007
CV_CONSUMPTION = 0.005
CV_APPARENT_LOSS = 0.05
GENERATOR_VERSION = "1.0.0"


def generate_baseline(
    dma_id: str, anchor: dict[str, Any], seed_offset: int = 0
) -> list[dict[str, Any]]:
    """Return generated rows for one DMA. `anchor` is its earliest starter row.

    `seed_offset` is 0 in production. Evaluation varies it to check that conclusions do not
    depend on one particular random draw.
    """
    rng = np.random.default_rng(zlib.crc32(dma_id.encode("utf-8")) + seed_offset)
    consumption0: float = anchor["metered_consumption_kl"]
    night_flow0: float = anchor["night_flow_kl_h"]
    inflow0: float | None = anchor.get("inflow_kl")
    apparent_loss0 = None if inflow0 is None else inflow0 - consumption0
    anchor_ts: datetime = anchor["ts"]

    rows: list[dict[str, Any]] = []
    for days_back in range(BASELINE_DAYS, 0, -1):
        # Draw order is fixed: consumption, night flow, apparent loss.
        consumption = consumption0 * (1 + rng.normal(0, CV_CONSUMPTION))
        night_flow = night_flow0 * (1 + rng.normal(0, CV_NIGHT_FLOW))
        loss_noise = rng.normal(0, CV_APPARENT_LOSS)
        inflow = None if apparent_loss0 is None else consumption + apparent_loss0 * (1 + loss_noise)
        if inflow is not None and night_flow >= inflow / 24:
            raise ValueError(f"{dma_id}: generated night flow is not below inflow / 24")
        rows.append(
            {
                "dma_id": dma_id,
                "ts": anchor_ts - timedelta(days=days_back),
                "metered_consumption_kl": round(consumption, 3),
                "night_flow_kl_h": round(night_flow, 3),
                "inflow_kl": None if inflow is None else round(inflow, 3),
                "data_quality_flags": ["ok"],
            }
        )
    return rows
