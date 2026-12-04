"""The ablation study must keep supporting the claims the documentation makes from it."""

import pytest

from app.evaluation.ablation import dedup_ablation, seed_robustness, temporal_ablation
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
