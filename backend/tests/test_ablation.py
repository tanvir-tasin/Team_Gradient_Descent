"""The ablation study must keep supporting the claims the documentation makes from it."""

import pytest

from app.evaluation.ablation import (
    dedup_ablation,
    fusion_policy_ablation,
    role_ablation,
    seed_robustness,
    temporal_ablation,
)
from app.evaluation.report import render_markdown


@pytest.fixture(scope="module")
def temporal():
    return temporal_ablation(per_class=120)["variants"]


def test_single_anomaly_score_cannot_tell_a_leak_from_an_artifact(temporal):
    score_only = temporal["B. single anomaly score (Isolation Forest)"]
    full = temporal["F. full role (E + anomaly check)"]
    assert score_only["false_leak_rate_demand_surge"] > 0.2
    assert full["false_leak_rate_demand_surge"] < 0.02
    assert full["false_leak_rate_billing_artifact"] < 0.02
    assert full["leak_precision"] > score_only["leak_precision"]


def test_mass_balance_finds_small_leaks_that_a_night_flow_threshold_misses(temporal):
    night_only = temporal["A. night-flow threshold only"]["step_leak_recall_by_size"]
    full = temporal["F. full role (E + anomaly check)"]["step_leak_recall_by_size"]
    assert full["2 to 5 %"] > night_only["2 to 5 %"] + 0.4


def test_signature_rules_are_what_name_the_pattern(temporal):
    assert temporal["C. mass balance, no signature rules"]["pattern_accuracy"] < 0.5
    assert temporal["D. signature rules without CUSUM"]["pattern_accuracy"] > 0.8


def test_anomaly_check_notices_faults_no_rule_describes_without_flagging_normal_days(temporal):
    without = temporal["E. signature rules with CUSUM"]
    full = temporal["F. full role (E + anomaly check)"]
    assert without["meter_fault_noticed"] < 0.02
    assert full["meter_fault_noticed"] > 0.1
    assert full["normal_days_flagged_as_anything"] < 0.03


def test_tagged_rows_keep_their_label_across_baseline_draws():
    result = seed_robustness(seeds=10)
    assert len(result["tagged_rows"]) == 8
    assert all(share == 1.0 for share in result["tagged_rows"].values())
    assert result["untagged_quiet_rows_called_leak"] == 0


def test_each_dedup_level_and_the_report_render():
    result = dedup_ablation()
    signals = [row["distinct_signals"] for row in result["levels"].values()]
    assert signals == [10, 6, 6, 4]
    assert result["links_recovered"] == {"near-identical text only": 3, "text + same incident": 4}
    markdown = render_markdown(
        {
            "policy_version": "1.0.0",
            "temporal": temporal_ablation(per_class=20),
            "temporal_noisy": temporal_ablation(per_class=20, noise_scale=3.0),
            "seed_robustness": seed_robustness(seeds=2),
            "dedup": result,
        }
    )
    assert "## 4. Deduplication levels" in markdown


def test_the_safety_behaviour_comes_from_the_fusion_policy_not_by_accident():
    study = fusion_policy_ablation()
    flood = study["scenario B, DMA-DHN-003 (report flood, flat metrics)"]
    assert flood["full policy"]["watched_band"] == "low"
    assert flood["full policy"]["watched_review_required"] is True
    # Without the conflict rule the same flood would read as a quiet, trusted DMA.
    assert flood["no conflict rules"]["watched_band"] == "high"
    assert flood["no conflict rules"]["watched_review_required"] is False
    offline = study["scenario C, DMA-MDP-007 (sensor offline)"]
    assert offline["full policy"]["watched_band"] == "low"
    assert offline["no confidence ceilings"]["watched_band"] == "medium"
    assert offline["no confidence ceilings"]["watched_crew_suggested"] is True


def test_role_ablation_covers_the_three_states():
    study = role_ablation()
    assert set(study) == {"baseline", "scenario B", "scenario C"}
    baseline = study["baseline"]
    assert baseline["all roles"]["top_three"][0].startswith("DMA-GUL-014")
    assert baseline["without citizen"]["top_three"][0].startswith("DMA-MDP-007")
    assert baseline["without temporal"]["watched_review_required"] is True


def test_offline_validation_agrees_with_every_organizer_tag():
    from app.evaluation import validation

    result = validation.run()
    assert len(result["tagged_rows"]) == 8 and result["tagged_agree"] == 8
    assert result["quiet_rows_not_normal"] == 0
    holdout = {r["dma_id"]: r for r in result["holdout"]}
    assert holdout["DMA-BRD-005"]["pattern"] == "suspected_physical_loss"  # 8.5 -> 14.2 kL/h
    assert "inflow_missing_apparent_loss_unknown" in holdout["DMA-BRD-005"]["gaps"]
    assert holdout["DMA-UTT-011"]["pattern"] == "normal"  # the negative control
    assert "## Holdout injection" in validation.render_markdown(result)
