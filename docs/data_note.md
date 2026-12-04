# Data note

## Extended metrics history

The starter `dma_metrics.csv` covers 4 days for 3 DMAs and 1 day for the other 5,
which is too short for a temporal baseline. `scripts/gen_history.py` extends it
backwards and writes `data/dma_metrics_extended.csv`.

**Command:** `python scripts/gen_history.py --days 35 --seed 42` (reproducible).

**Method**
- Each DMA is extended 35 days *before* its first real row, so the real rows stay
  at the end of the series, unchanged.
- Generated days start from the DMA's own first healthy row (flag `ok`, no
  `ground_truth_tag`): GUL-014, DHN-003, MDP-007 use 2025-11-28; the other 5 use
  their only row, 2025-12-01. Later rows are not used as the anchor, because
  they contain the leak, billing and heat events.
- `metered = anchor × weekly factor × (1 + N(0, 1.5%))`
  (Friday ×0.96, Saturday ×0.98: weekend in Bangladesh).
- `inflow = metered + anchor apparent loss × (1 + N(0, 5%))`, so apparent loss
  stays small and steady.
- `night_flow = anchor × (1 + N(0, 3%))`, flat with no drift.
- Checks: no negative values, `night_flow < inflow / 24` in every row,
  no duplicate (dma_id, ts).

**Labelling**
- `is_generated` = `True` for generated rows, `False` for Data_Pack rows.
- `source` = `synthetic_v1` or `data_pack`.
- `gen_label` = the truth for generated rows (`normal` or an event below).
  It is for offline validation only, like `ground_truth_tag`, and is never used
  in ranking.

**Injected past events (for validation)**

| DMA | Date | Event | Signature |
|---|---|---|---|
| DHN-003 | 2025-11-03 | billing_batch_artifact | metered +30%, inflow flat, apparent loss negative, flag `billing_batch` |
| UTT-011 | 2025-11-14 | billing_batch_artifact | same |
| MDP-019 | 2025-11-07..08 | heat_demand_surge | metered and inflow +8% together, night flow flat |
| JTR-002 | 2025-11-20 | heat_demand_surge | same |
| BRD-005 | 2025-11-05..12 | physical_leak_repaired | night flow ramps to +25% over 4 days and holds, apparent loss rises; normal from 11-13 (repaired) |
| MOT-012 | 2025-11-10 | estimated_reading | flag `estimated`, values normal |

**Limitations**
- Values are synthetic: no real hydraulics, seasonality or holidays.
- The noise is independent from day to day, so the baseline is cleaner than real
  SCADA data; anomaly thresholds may look better here than they would in the field.
- The 5 single-day DMAs are anchored on one real row, so their baseline level
  depends on that single day.
