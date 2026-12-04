"""Ablation study for the intelligence roles.

Each study removes or replaces one part of the approach and measures what is lost:

1. Temporal detector variants on labelled synthetic events.
2. Stability of the real tagged rows across random baseline draws.
3. Deduplication levels on the scenario B report flood, including how many of the organizers'
   own duplicate_of links are recovered when those links are hidden.
"""

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.evaluation import datapack
from app.evaluation.synth import EVENT_CLASSES, LEAK_CLASSES, SyntheticCase, make_dataset
from app.intelligence.contracts import ReportIn
from app.intelligence.gazetteer import Gazetteer
from app.intelligence.policy import DEFAULT_POLICY, Policy
from app.intelligence.roles.citizen import annotate_reports, citizen_role, group_reports
from app.intelligence.roles.temporal import (
    LOSS_PATTERNS,
    PooledAnomalyModel,
    TemporalFeatures,
    baseline_rows,
    classify,
    compute_features,
)

Detector = Callable[[TemporalFeatures], str]
# What each synthetic event should be called by a detector that names patterns.
EXPECTED_PATTERN = {
    "normal": {"normal"},
    "leak_step": {"suspected_physical_loss", "emerging_drift"},
    "leak_drift": {"suspected_physical_loss", "emerging_drift"},
    "billing_artifact": {"billing_artifact"},
    "demand_surge": {"demand_surge"},
    "loss_plus_demand": {"loss_plus_demand"},
    "meter_fault": {"unusual_pattern_unclassified"},
}


def _synthetic_anomaly_model(cases: list[SyntheticCase], policy: Policy) -> PooledAnomalyModel:
    vectors = []
    # Train on quiet histories only, as in production where the pool is baseline days.
    for case in [c for c in cases if c.event != "leak_drift"][::3]:
        f = compute_features(case.metrics, case.evaluate_at, policy.temporal)
        if f is None or f.base_inflow is None:
            continue
        for row in baseline_rows(case.metrics, f.day, policy.temporal):
            vectors.append(
                [
                    row.night_flow_kl_h / f.base_night_flow - 1,
                    row.metered_consumption_kl / f.base_consumption - 1,
                    row.inflow_kl / f.base_inflow - 1,  # type: ignore[operator]
                    (row.inflow_kl - row.metered_consumption_kl - (f.base_apparent_loss or 0))  # type: ignore[operator]
                    / f.base_inflow,
                ]
            )
    return PooledAnomalyModel(vectors, policy.temporal)


def detector_variants(policy: Policy, model: PooledAnomalyModel) -> dict[str, Detector]:
    t = policy.temporal
    night_only = t.night_flow_full_scale * t.loss_threshold * 2  # same bar as loss strength 0.25

    return {
        "A. night-flow threshold only": lambda f: (
            "suspected_physical_loss" if f.night_flow_uplift >= night_only else "normal"
        ),
        "B. single anomaly score (Isolation Forest)": lambda f: (
            "suspected_physical_loss" if model.is_anomalous(f.relative_vector()) else "normal"
        ),
        "C. mass balance, no signature rules": lambda f: (
            "suspected_physical_loss" if f.loss_strength >= t.loss_threshold else "normal"
        ),
        "D. signature rules without CUSUM": lambda f: classify(f, t, use_cusum=False),
        "E. signature rules with CUSUM": lambda f: classify(f, t),
        "F. full role (E + anomaly check)": lambda f: _with_anomaly_check(f, t, model),
    }


def _with_anomaly_check(f: TemporalFeatures, t: Any, model: PooledAnomalyModel) -> str:
    pattern = classify(f, t)
    if pattern == "normal" and model.is_anomalous(f.relative_vector()):
        return "unusual_pattern_unclassified"
    return pattern


def _evaluate(detector: Detector, cases: list[SyntheticCase], policy: Policy) -> dict[str, Any]:
    outcome: Counter[str] = Counter()
    correct_label = 0
    delays: list[int] = []
    missed_drifts = 0
    bins: dict[str, list[int]] = {"under 2 %": [0, 0], "2 to 5 %": [0, 0], "over 5 %": [0, 0]}
    flagged_any: Counter[str] = Counter()
    for case in cases:
        f = compute_features(case.metrics, case.evaluate_at, policy.temporal)
        assert f is not None
        predicted = detector(f)
        said_leak = predicted in LOSS_PATTERNS
        is_leak = case.event in LEAK_CLASSES
        outcome[("tp" if said_leak else "fn") if is_leak else ("fp" if said_leak else "tn")] += 1
        outcome[f"n_{case.event}"] += 1
        if not is_leak and said_leak:
            outcome[f"fp_{case.event}"] += 1
        correct_label += predicted in EXPECTED_PATTERN[case.event]
        flagged_any[case.event] += predicted != "normal"
        if case.event == "leak_step":
            size = (
                "under 2 %"
                if case.magnitude < 0.02
                else "2 to 5 %"
                if case.magnitude < 0.05
                else "over 5 %"
            )
            bins[size][0] += 1
            bins[size][1] += said_leak
        if case.event == "leak_drift":
            delay = None
            for offset in range((case.evaluate_at - case.event_start).days + 1):
                day_features = compute_features(
                    case.metrics, case.event_start + timedelta(days=offset), policy.temporal
                )
                if day_features is not None and detector(day_features) in LOSS_PATTERNS:
                    delay = offset
                    break
            if delay is None:
                missed_drifts += 1
            else:
                delays.append(delay)

    def rate(numerator: int, denominator: int) -> float | None:
        return None if denominator == 0 else round(numerator / denominator, 3)

    return {
        "leak_recall": rate(outcome["tp"], outcome["tp"] + outcome["fn"]),
        "leak_precision": rate(outcome["tp"], outcome["tp"] + outcome["fp"]),
        "step_leak_recall_by_size": {k: rate(hit, n) for k, (n, hit) in bins.items()},
        "meter_fault_noticed": rate(flagged_any["meter_fault"], outcome["n_meter_fault"]),
        "normal_days_flagged_as_anything": rate(flagged_any["normal"], outcome["n_normal"]),
        "false_leak_rate_normal": rate(outcome["fp_normal"], outcome["n_normal"]),
        "false_leak_rate_billing_artifact": rate(
            outcome["fp_billing_artifact"], outcome["n_billing_artifact"]
        ),
        "false_leak_rate_demand_surge": rate(outcome["fp_demand_surge"], outcome["n_demand_surge"]),
        "pattern_accuracy": rate(correct_label, len(cases)),
        "drift_mean_days_to_detect": None if not delays else round(sum(delays) / len(delays), 2),
        "drifts_never_detected": missed_drifts,
    }


def temporal_ablation(
    per_class: int = 300, noise_scale: float = 1.0, policy: Policy = DEFAULT_POLICY
) -> dict[str, Any]:
    cases = make_dataset(per_class=per_class, noise_scale=noise_scale)
    model = _synthetic_anomaly_model(cases, policy)
    return {
        "cases": len(cases),
        "per_class": per_class,
        "classes": list(EVENT_CLASSES),
        "noise_scale": noise_scale,
        "variants": {
            name: _evaluate(detector, cases, policy)
            for name, detector in detector_variants(policy, model).items()
        },
    }


# Expected pattern for each organizer tag. MDP-007 keeps 8.8 % extra consumption after its heat
# surge, so its leak days are correctly read as loss plus demand.
_TAG_TO_PATTERNS = {
    "physical_leak_onset": {"suspected_physical_loss", "loss_plus_demand"},
    "billing_batch_artifact": {"billing_artifact"},
    "heat_demand_surge": {"demand_surge", "loss_plus_demand"},
}


def seed_robustness(seeds: int = 200, policy: Policy = DEFAULT_POLICY) -> dict[str, Any]:
    """Re-draw the generated baseline many times and re-classify every organizer-tagged row.

    The baseline is generated, so a conclusion that flipped with the random seed would be an
    artifact of the generator. This measures how often each tagged row keeps its label.
    """
    overlays = (
        "scenario_a_billing_spike/dma_metrics_overlay.csv",
        "scenario_d_combined_stress/dma_metrics_overlay.csv",
    )
    agree: Counter[str] = Counter()
    untagged_false_alarms = untagged_total = 0
    rows: list[str] = []
    for seed in range(seeds):
        metrics, labels = datapack.load_metrics(*overlays, seed_offset=seed, with_labels=True)
        for dma_id, series in metrics.items():
            for point in series:
                if point.is_generated:
                    continue
                f = compute_features(series, point.ts, policy.temporal)
                if f is None:
                    continue
                pattern = classify(f, policy.temporal)
                tag = labels.get((dma_id, point.ts))
                key = f"{dma_id} {point.ts:%m-%d} ({tag or 'untagged'})"
                if tag:
                    agree[key] += pattern in _TAG_TO_PATTERNS[tag]
                    if seed == 0:
                        rows.append(key)
                elif dma_id not in ("DMA-GUL-014", "DMA-MDP-007"):
                    # GUL-014 ramps up before its tag, so its untagged days are not "normal".
                    untagged_total += 1
                    untagged_false_alarms += pattern in LOSS_PATTERNS
    return {
        "seeds": seeds,
        "tagged_rows": {key: round(agree[key] / seeds, 3) for key in rows},
        "untagged_quiet_rows_checked": untagged_total,
        "untagged_quiet_rows_called_leak": untagged_false_alarms,
    }


def dedup_ablation(policy: Policy = DEFAULT_POLICY) -> dict[str, Any]:
    landmarks, geos = datapack.load_gazetteer_inputs()
    gazetteer = Gazetteer(landmarks, geos, policy.citizen.fuzzy_match_score)
    reports = datapack.load_reports("scenario_b_report_flood/citizen_reports_burst.csv")
    as_of = datetime(2025, 12, 1, 18, 0, tzinfo=UTC)
    annotated = annotate_reports(reports, gazetteer, policy.citizen)
    names = {
        0: "no deduplication",
        1: "level 1: duplicate_of links",
        2: "levels 1-2: + near-identical text",
        3: "levels 1-3: + same incident",
    }
    levels = {}
    for level, name in names.items():
        out = citizen_role("DMA-DHN-003", annotated, as_of, policy.citizen, dedup_levels=level)
        levels[name] = {
            "distinct_signals": out.details["distinct_signals"],
            "effective_count": out.details["effective_count"],
            "citizen_signal": out.signal,
        }

    # Hide the organizers' duplicate_of links and see how many the text and incident levels
    # recover on their own. The links are used only as the answer key here.
    hidden = [ReportIn(**{**r.model_dump(), "duplicate_of": None}) for r in reports]
    blind = annotate_reports(hidden, gazetteer, policy.citizen)
    truth = [(r.report_id, r.duplicate_of) for r in reports if r.duplicate_of]
    recovered: dict[str, int] = {}
    for label, wanted in (("near-identical text only", 2), ("text + same incident", 3)):
        hits = 0
        by_dma: dict[str | None, list[Any]] = {}
        for r in blind:
            by_dma.setdefault(r.resolution.dma_id, []).append(r)
        membership: dict[str, int] = {}
        for members in by_dma.values():
            # Level 1 has nothing to use, so levels 2 and 3 are tested on their own.
            for index, group in enumerate(group_reports(members, policy.citizen, levels=wanted)):
                for r in group:
                    membership[r.report.report_id] = hash((members[0].report.report_id, index))
        for child, parent in truth:
            hits += membership.get(child) == membership.get(parent)
        recovered[label] = hits
    return {
        "scenario_b_raw_reports": 10,
        "levels": levels,
        "hidden_duplicate_links": len(truth),
        "links_recovered": recovered,
    }


_STATES: dict[str, tuple[str, ...]] = {"baseline": (), "scenario B": ("b",), "scenario C": ("c",)}
_WATCH = {"baseline": "DMA-GUL-014", "scenario B": "DMA-DHN-003", "scenario C": "DMA-MDP-007"}


def _summary(response: Any, watch: str) -> dict[str, Any]:
    item = next(i for i in response.items if i.dma_id == watch)
    return {
        "top_three": [f"{i.dma_id} ({i.priority_score})" for i in response.items[:3]],
        "watched": watch,
        "watched_rank": item.rank,
        "watched_risk": item.risk,
        "watched_confidence": item.confidence,
        "watched_band": item.confidence_band,
        "watched_review_required": item.review_required,
        "watched_assessment": item.assessment,
        "watched_next_step": item.next_step,
        "watched_crew_suggested": item.suggested_crew is not None,
    }


def role_ablation(policy: Policy = DEFAULT_POLICY) -> dict[str, Any]:
    """Remove one role at a time and re-score the queue. Shows that every role moves the rank,
    and how confidence reacts to a missing role."""
    from app.intelligence.pipeline import score

    out: dict[str, Any] = {}
    for state, scenarios in _STATES.items():
        rows = {}
        for label, disabled in (
            ("all roles", ()),
            ("without temporal", ("temporal",)),
            ("without hydraulic", ("hydraulic",)),
            ("without citizen", ("citizen",)),
            ("without impact", ("impact",)),
        ):
            request = datapack.build_request(*scenarios, disabled_roles=disabled)
            rows[label] = _summary(score(request, policy), _WATCH[state])
        out[state] = rows
    return out


def fusion_policy_ablation() -> dict[str, Any]:
    """Switch off the conflict rules, then the confidence ceilings, and see what the two demo
    scenarios would have shown. These switches exist only for this study."""
    from app.intelligence.pipeline import score

    def variant(**changes: bool) -> Policy:
        fusion = DEFAULT_POLICY.fusion.model_copy(update=changes)
        return DEFAULT_POLICY.model_copy(update={"fusion": fusion})

    variants = {
        "full policy": DEFAULT_POLICY,
        "no conflict rules": variant(enable_conflict_rules=False),
        "no confidence ceilings": variant(enable_confidence_caps=False),
        "neither": variant(enable_conflict_rules=False, enable_confidence_caps=False),
    }
    cases = {
        "scenario B, DMA-DHN-003 (report flood, flat metrics)": (("b",), "DMA-DHN-003"),
        "scenario C, DMA-GUL-014 (stale feed)": (("c",), "DMA-GUL-014"),
        "scenario C, DMA-MDP-007 (sensor offline)": (("c",), "DMA-MDP-007"),
    }
    return {
        case: {
            name: _summary(score(datapack.build_request(*scenarios), policy), watch)
            for name, policy in variants.items()
        }
        for case, (scenarios, watch) in cases.items()
    }


def run_all(per_class: int = 300, seeds: int = 200) -> dict[str, Any]:
    return {
        "policy_version": DEFAULT_POLICY.version,
        "temporal": temporal_ablation(per_class=per_class),
        "temporal_noisy": temporal_ablation(per_class=per_class, noise_scale=3.0),
        "seed_robustness": seed_robustness(seeds=seeds),
        "dedup": dedup_ablation(),
        "roles": role_ablation(),
        "fusion_policy": fusion_policy_ablation(),
    }
