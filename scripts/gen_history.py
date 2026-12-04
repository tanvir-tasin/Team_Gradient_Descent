"""Extend dma_metrics history backwards so every DMA has a multi-week baseline.

- Original rows from samples/dma_metrics.csv are kept unchanged (is_generated=False).
- Generated rows are built from each DMA's own first healthy row (the "anchor"),
  with small noise and a weekly pattern. They are marked is_generated=True.
- A few labelled past events (billing artifact, heat surge, repaired leak) are
  injected for validation. Their truth is in `gen_label`, never in
  `ground_truth_tag`, and must not be used for ranking.

Usage:  python scripts/gen_history.py [--days 35] [--seed 42]
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "dma_metrics_extended.csv"
SOURCE = "synthetic_v1"

# Friday (weekend in Bangladesh) and Saturday use a bit less water.
WEEKLY = {4: 0.96, 5: 0.98}  # pandas dayofweek: Mon=0 ... Fri=4, Sat=5

# Past events injected into the generated window, for validation only.
# (dma_id, start_date, kind, n_days)
EVENTS = [
    ("DMA-DHN-003", "2025-11-03", "billing_batch_artifact", 1),
    ("DMA-UTT-011", "2025-11-14", "billing_batch_artifact", 1),
    ("DMA-MDP-019", "2025-11-07", "heat_demand_surge", 2),
    ("DMA-JTR-002", "2025-11-20", "heat_demand_surge", 1),
    ("DMA-BRD-005", "2025-11-05", "physical_leak_repaired", 8),
    ("DMA-MOT-012", "2025-11-10", "estimated_reading", 1),
]


def find_samples() -> Path:
    for p in (ROOT / "Data_Pack" / "samples", ROOT / "Data_Pack" / "Data_Pack" / "samples"):
        if (p / "dma_metrics.csv").exists():
            return p
    raise FileNotFoundError("Could not find Data_Pack/samples/dma_metrics.csv")


def anchor_row(g: pd.DataFrame) -> pd.Series:
    """First healthy row: flag ok and no ground-truth event."""
    healthy = g[(g["data_quality_flags"] == "ok") & (g["ground_truth_tag"].isna())]
    return (healthy if len(healthy) else g).sort_values("ts").iloc[0]


def generate(real: pd.DataFrame, days: int, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for dma_id, g in real.groupby("dma_id"):
        a = anchor_row(g)
        base_metered = a["metered_consumption_kl"]
        base_loss = a["inflow_kl"] - a["metered_consumption_kl"]
        base_night = a["night_flow_kl_h"]

        first_real = g["ts"].min()
        start = first_real - pd.Timedelta(days=days)
        for ts in pd.date_range(start, first_real - pd.Timedelta(days=1), freq="D"):
            w = WEEKLY.get(ts.day_of_week, 1.0)
            metered = base_metered * w * (1 + rng.normal(0, 0.015))
            loss = base_loss * (1 + rng.normal(0, 0.05))
            night = base_night * (1 + rng.normal(0, 0.03))
            rows.append({
                "dma_id": dma_id, "ts": ts,
                "metered_consumption_kl": metered, "night_flow_kl_h": night,
                "inflow_kl": metered + loss, "data_quality_flags": "ok",
                "ground_truth_tag": None, "is_generated": True,
                "gen_label": "normal", "source": SOURCE,
            })
    return pd.DataFrame(rows)


def inject_events(gen: pd.DataFrame) -> pd.DataFrame:
    gen = gen.set_index(["dma_id", "ts"]).sort_index()
    for dma_id, start, kind, n in EVENTS:
        dates = pd.date_range(pd.Timestamp(start, tz="UTC"), periods=n, freq="D")
        for i, ts in enumerate(dates):
            key = (dma_id, ts)
            if key not in gen.index:
                continue
            r = gen.loc[key].copy()
            if kind == "billing_batch_artifact":
                # Metered jumps, inflow does not: apparent loss goes negative.
                r["metered_consumption_kl"] *= 1.30
                r["data_quality_flags"] = "billing_batch"
            elif kind == "heat_demand_surge":
                # Metered and inflow rise together; night flow flat.
                extra = r["metered_consumption_kl"] * 0.08
                r["metered_consumption_kl"] += extra
                r["inflow_kl"] += extra
            elif kind == "physical_leak_repaired":
                # Ramp up 4 days, hold, then repaired (back to normal after n days).
                uplift = min(i + 1, 4) / 4 * 0.25
                r["night_flow_kl_h"] *= 1 + uplift
                r["inflow_kl"] += r["night_flow_kl_h"] * uplift * 24
            elif kind == "estimated_reading":
                r["data_quality_flags"] = "estimated"
            r["gen_label"] = kind
            gen.loc[key] = r
    return gen.reset_index()


def check(df: pd.DataFrame) -> None:
    num = ["metered_consumption_kl", "night_flow_kl_h", "inflow_kl"]
    assert (df[num] >= 0).all().all(), "negative values"
    # README rule: night flow stays below average hourly inflow.
    assert (df["night_flow_kl_h"] < df["inflow_kl"] / 24).all(), "night flow >= inflow/24"
    assert not df.duplicated(["dma_id", "ts"]).any(), "duplicate (dma_id, ts)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=35)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    samples = find_samples()
    real = pd.read_csv(samples / "dma_metrics.csv", parse_dates=["ts"])
    real["is_generated"] = False
    real["gen_label"] = None
    real["source"] = "data_pack"

    gen = generate(real, args.days, np.random.default_rng(args.seed))
    gen = inject_events(gen)
    for c in ("metered_consumption_kl", "inflow_kl", "night_flow_kl_h"):
        gen[c] = gen[c].round(1)

    out = pd.concat([gen, real], ignore_index=True).sort_values(["dma_id", "ts"])
    check(out)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    out["ts"] = out["ts"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    out.to_csv(OUT, index=False)

    print(f"wrote {OUT.relative_to(ROOT)}: {len(out)} rows "
          f"({len(gen)} generated, {len(real)} original)")
    print(out.groupby("dma_id").agg(rows=("ts", "size"), first=("ts", "min"), last=("ts", "max")))
    print("injected events:\n", out[out["gen_label"].notna() & (out["gen_label"] != "normal")]
          [["dma_id", "ts", "gen_label", "data_quality_flags"]].to_string(index=False))


if __name__ == "__main__":
    main()
