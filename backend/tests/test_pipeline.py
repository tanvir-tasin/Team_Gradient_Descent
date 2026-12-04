"""Fusion, confidence, ranking, crew plan and explanations on the real data pack.

The expected values are the golden table in docs/IMPLEMENTATION_PLAN.md, section 8.
"""

import re
from datetime import UTC, datetime

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.evaluation.datapack import build_request
from app.intelligence import pipeline
from app.intelligence.contracts import ReportIn, RoleOutput
from app.intelligence.fusion import fuse
from app.intelligence.policy import DEFAULT_POLICY as POLICY
from app.scoring import fallback


@pytest.fixture(scope="module")
def runs():
    cache = {}

    def run(*scenarios, **kwargs):
        key = (scenarios, tuple(sorted(kwargs.items())))
        if key not in cache:
            cache[key] = pipeline.score(build_request(*scenarios, **kwargs))
        return cache[key]

    return run


def item(response, dma_id):
    return next(i for i in response.items if i.dma_id == dma_id)


def row(response, dma_id):
    i = item(response, dma_id)
    return (i.rank, i.priority_score, i.risk, i.confidence, i.confidence_band)


# ---- golden table -------------------------------------------------------------------------


def test_baseline_queue(runs):
    r = runs()
    assert r.as_of == datetime(2025, 12, 1, 16, 14, tzinfo=UTC)
    assert row(r, "DMA-GUL-014") == (1, 78.7, 0.95, 0.90, "high")
    assert row(r, "DMA-MDP-007") == (2, 78.4, 0.90, 0.90, "high")
    assert row(r, "DMA-DHN-003") == (4, 3.5, 0.05, 0.90, "high")
    assert row(r, "DMA-JTR-002") == (3, 3.9, 0.05, 0.75, "medium")
    assert not any(i.review_required for i in r.items)
    assert [i.rank for i in r.items] == list(range(1, 9))


def test_scenario_b_report_flood_is_verification_first_and_low_confidence(runs):
    r = runs("b")
    dhn = item(r, "DMA-DHN-003")
    assert row(r, "DMA-DHN-003") == (3, 8.5, 0.13, 0.54, "low")
    assert dhn.assessment == "report_driven_suspicion"
    assert dhn.next_step == "field_verification"
    assert dhn.review_required
    assert [c.code for c in dhn.conflicts] == ["C1_reports_vs_flat_metrics"]
    assert dhn.confidence_breakdown["hydraulic"] == 0.5  # hydraulic confidence lowered
    assert dhn.role_details["citizen"]["raw_count"] == 10
    assert dhn.role_details["citizen"]["distinct_signals"] == 4
    assert dhn.suggested_crew is None  # nobody is sent on reports alone
    # The flood does not disturb the two real leaks.
    assert row(r, "DMA-GUL-014") == (1, 78.7, 0.95, 0.90, "high")
    assert row(r, "DMA-MDP-007") == (2, 78.4, 0.90, 0.90, "high")


def test_scenario_c_degrades_each_dma_separately(runs):
    r = runs("c")
    gul, mdp = item(r, "DMA-GUL-014"), item(r, "DMA-MDP-007")
    assert r.global_ingest_status == "degraded"
    # Stale: confidence drops to medium, score and rank are held.
    assert row(r, "DMA-GUL-014") == (1, 78.7, 0.95, 0.64, "medium")
    assert gul.degraded and not gul.review_required
    assert gul.frozen_since == datetime(2025, 12, 1, 14, 32, tzinfo=UTC)
    assert gul.caps_applied == ["stale_readings", "stale_pressure_feed"]
    assert gul.confidence_breakdown == {"temporal": 0.48, "hydraulic": 0.6, "citizen": 1.0}
    # Offline: low, review required, no crew suggested.
    assert row(r, "DMA-MDP-007") == (2, 78.4, 0.90, 0.54, "low")
    assert mdp.review_required and mdp.review_reasons == ["low_confidence"]
    assert mdp.next_step == "field_verification"
    assert mdp.suggested_crew is None
    # Live sensor: untouched.
    assert row(r, "DMA-DHN-003") == (4, 3.5, 0.05, 0.90, "high")
    assert not item(r, "DMA-DHN-003").degraded
    # Readings keep their original observation time.
    assert gul.role_details["temporal"]["observed_at"] == datetime(2025, 12, 1, tzinfo=UTC)


def test_scenarios_b_and_c_together(runs):
    r = runs("b", "c")
    assert row(r, "DMA-GUL-014") == (1, 78.7, 0.95, 0.64, "medium")
    assert row(r, "DMA-MDP-007") == (2, 78.4, 0.90, 0.54, "low")
    assert row(r, "DMA-DHN-003") == (3, 8.5, 0.13, 0.54, "low")


def test_scenario_a_billing_spike_does_not_raise_risk(runs):
    before, after = item(runs(), "DMA-JTR-002"), item(runs("a"), "DMA-JTR-002")
    assert after.assessment == "billing_artifact"
    assert after.risk == before.risk == 0.05
    assert after.next_step == "meter_billing_audit"
    assert after.suggested_crew is None
    verdicts = {a.hypothesis: a.verdict for a in after.alternatives_considered}
    assert verdicts["billing_or_metering_artifact"] == "supported"
    assert verdicts["physical_loss"] == "rejected"


def test_scenario_d_is_a_multi_cause_card(runs):
    mdp = item(runs("d"), "DMA-MDP-007")
    assert (mdp.rank, mdp.assessment) == (1, "loss_plus_demand")
    assert "demand" in mdp.explanation["en"] and "loss" in mdp.explanation["en"]
    verdicts = {a.hypothesis: a.verdict for a in mdp.alternatives_considered}
    assert verdicts["physical_loss"] == verdicts["demand_surge"] == "supported"


def test_scenario_e_rank_refreshes_after_closure(runs):
    before, after = item(runs(), "DMA-GUL-014"), item(runs("e"), "DMA-GUL-014")
    assert (before.rank, before.priority_score) == (1, 78.7)
    assert (after.rank, after.priority_score) == (2, 25.0)
    assert after.assessment == "recovering"
    assert after.next_step == "monitor_recovery"
    assert not after.conflicts


# ---- every role affects the rank (ablation) -----------------------------------------------


@pytest.mark.parametrize("role", ["temporal", "hydraulic", "citizen", "impact"])
def test_removing_any_role_changes_the_queue_and_never_raises_confidence(runs, role):
    full, ablated = runs(), runs(disabled_roles=(role,))
    scores = lambda r: [(i.dma_id, i.priority_score) for i in r.items]  # noqa: E731
    assert scores(full) != scores(ablated)
    for i in ablated.items:
        assert i.confidence <= item(full, i.dma_id).confidence
        assert i.confidence_band != "high"
        assert i.review_required
        assert f"role_unavailable:{role}" in i.review_reasons


def test_without_the_citizen_role_the_top_two_swap(runs):
    r = runs(disabled_roles=("citizen",))
    assert [i.dma_id for i in r.items[:2]] == ["DMA-MDP-007", "DMA-GUL-014"]
    assert r.disabled_roles == ["citizen"]


def test_a_crashing_role_is_isolated(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("sensor library exploded")

    monkeypatch.setattr(pipeline.hydraulic, "hydraulic_role", boom)
    r = pipeline.score(build_request())
    assert len(r.items) == 8
    assert all(i.role_status["hydraulic"] == "unavailable" for i in r.items)
    assert all(i.role_status["temporal"] == "ok" for i in r.items)
    assert item(r, "DMA-GUL-014").rank in (1, 2)  # the leak is still at the top


# ---- crew constraints ---------------------------------------------------------------------


def test_one_night_crew_with_two_slots_is_suggested_never_dispatched(runs):
    plan = runs().crew_plan
    assert plan["advisory"] is True
    assert [c["crew_id"] for c in plan["available_crews"]] == ["CREW-N1"]
    assert plan["free_slots"] == 2
    assert {u["crew_id"]: u["reason"] for u in plan["unavailable_crews"]} == {
        "CREW-N2": "busy",
        "CREW-D1": "off_shift",
        "CREW-D2": "off_shift",
        "CREW-D3": "off_shift",
    }
    gul, mdp = item(runs(), "DMA-GUL-014"), item(runs(), "DMA-MDP-007")
    assert (gul.suggested_crew.crew_id, gul.suggested_crew.slot) == ("CREW-N1", "1 of 2")
    assert (mdp.suggested_crew.slot, mdp.suggested_crew.cross_zone) == ("2 of 2", True)
    assert gul.suggested_crew.advisory is True


def test_no_crew_on_shift_is_said_plainly(runs):
    r = runs("d")  # 3 December: the night shift in crews.csv is over
    assert r.crew_plan["free_slots"] == 0
    assert item(r, "DMA-MDP-007").crew_note == "No suitable crew has a free slot on this shift."


# ---- explanations are grounded ------------------------------------------------------------

_NUMBER = re.compile(r"\d+(?:\.\d+)?")
_BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")


def _numbers_in(value) -> set[str]:
    """Every number that appears anywhere in the item's structured data."""
    found: set[str] = set()
    if isinstance(value, dict):
        for k, v in value.items():
            found |= _numbers_in(k) | _numbers_in(v)
    elif isinstance(value, list | tuple):
        for v in value:
            found |= _numbers_in(v)
    elif isinstance(value, bool) or value is None:
        pass
    elif isinstance(value, int | float):
        found |= {f"{abs(value):g}", f"{abs(round(value, 1)):g}", f"{abs(value):.2f}"}
    else:
        found |= set(_NUMBER.findall(str(value)))
    return found


@pytest.mark.parametrize("scenarios", [(), ("a",), ("b",), ("c",), ("b", "c"), ("d",), ("e",)])
def test_no_explanation_contains_a_number_that_is_not_in_the_evidence(runs, scenarios):
    for i in runs(*scenarios).items:
        data = i.model_dump(exclude={"explanation"})
        allowed = _numbers_in(data)
        local = i.role_details["hydraulic"].get("last_live_at")
        if local is not None:  # the card shows the same instant in Bangladesh time
            allowed |= set(_NUMBER.findall((local + pipeline.explainer.BST).strftime("%H:%M")))
        for language, text in i.explanation.items():
            numbers = set(_NUMBER.findall(text.translate(_BN)))
            assert numbers <= allowed, (i.dma_id, language, numbers - allowed)


def test_card_matches_the_shape_in_the_brief(runs):
    card = item(runs("c"), "DMA-GUL-014").explanation["en"]
    for line in ("PRIORITY CASE: DMA-GUL-014 | Rank #1", "Pattern:", "Evidence:", "Impact:",
                 "Next step:", "Caveat:", "Signals that disagree:", "Alternatives considered:",
                 "A person decides:"):  # fmt: skip
        assert line in card
    assert "night flow +18.3% vs 28d baseline" in card
    assert "WO-8831 open 13.4d" in card
    assert "suspected loss band 36-80 kL/day" in card
    assert "pressure feed stale for 208 min" in card
    assert "20:32 BST" in card  # 14:32 UTC shown in local time


def test_bangla_and_banglish_alerts(runs):
    gul = item(runs("c"), "DMA-GUL-014").explanation
    assert "১৮.৩%" in gul["bn"] and "আস্থা মাঝারি" in gul["bn"] and "২০৮ মিনিট" in gul["bn"]
    assert "18.3%" in gul["banglish"] and "astha majhari" in gul["banglish"]
    dhn = item(runs("b"), "DMA-DHN-003").explanation
    assert "১০টি অভিযোগ" in dhn["bn"] and "আস্থা কম" in dhn["bn"] and "পর্যালোচনা প্রয়োজন" in dhn["bn"]


_FORBIDDEN = re.compile(
    r"theft|thief|steal|stolen|illegal|fraud|culprit|চুরি|চোর|অবৈধ|জালিয়াতি|churi|chor\b|oboidho", re.I
)


def test_wording_never_accuses_anyone(runs):
    request = build_request("b", "c")
    texts = []
    for response in (
        runs(),
        runs("a"),
        runs("b", "c"),
        runs("d"),
        runs("e"),
        fallback.rank(request, "test"),
    ):
        for i in response.items:
            texts += (
                list(i.explanation.values()) + i.human_decisions + [c.summary for c in i.conflicts]
            )
            texts += [a.reason for a in i.alternatives_considered] + [i.crew_note or ""]
    assert not [t for t in texts if _FORBIDDEN.search(t)]


# ---- fallback ranker ----------------------------------------------------------------------


def test_fallback_ranker_keeps_an_order_and_claims_nothing():
    r = fallback.rank(build_request("b"), reason="ConnectError")
    assert r.ranker == "fallback"
    assert [i.dma_id for i in r.items[:2]] == ["DMA-GUL-014", "DMA-MDP-007"]
    for i in r.items:
        assert i.review_required and i.review_reasons == ["fallback_ranker"]
        assert i.confidence_band == "low" and i.confidence <= POLICY.fusion.cap_unsafe
        assert i.suggested_crew is None
        assert "fallback" in i.explanation["en"].lower()
    assert r.crew_plan["suggested"] == []


# ---- invariants of the fusion policy (property tests) --------------------------------------

signals = st.floats(min_value=-1, max_value=1, allow_nan=False)
qualities = st.floats(min_value=0, max_value=1, allow_nan=False)
feeds = st.sampled_from(["live", "stale", "offline", "no_sensor"])
flag_sets = st.lists(
    st.sampled_from(["ok", "stale", "estimated", "interpolated", "billing_batch"]), max_size=3
)


def role(name, signal, quality, **details):
    status = details.pop("status", "ok")
    gaps = details.pop("gaps", [])
    return RoleOutput(
        role=name,
        version="t",
        status=status,
        signal=signal,
        quality=quality,
        details=details,
        gaps=gaps,
    )


@settings(max_examples=300, deadline=None)
@given(c_signal=st.floats(min_value=0, max_value=1), c_quality=qualities)
def test_reports_alone_never_push_risk_above_one_half(c_signal, c_quality):
    fused = fuse(
        role("temporal", 0, 1),
        role("hydraulic", 0, 1),
        role("citizen", c_signal, c_quality),
        POLICY.fusion,
    )
    assert fused.risk <= 0.5


@settings(max_examples=500, deadline=None)
@given(ts=signals, hs=signals, cs=signals, tq=qualities, hq=qualities, cq=qualities, feed=feeds, flags=flag_sets,
       thin=st.booleans(), missing=st.sampled_from([None, "temporal", "hydraulic", "citizen"]))  # fmt: skip
def test_degraded_or_conflicting_items_are_never_high_confidence(
    ts, hs, cs, tq, hq, cq, feed, flags, thin, missing
):
    t = role("temporal", ts, tq, flags=flags, gaps=["thin_real_history"] if thin else [])
    h = role("hydraulic", hs, hq, feed_status=feed, pressure_component=max(0.0, hs))
    c = role("citizen", max(0.0, cs), cq, raw_count=5, distinct_signals=2)
    if missing:
        blank = RoleOutput(role=missing, version="-", status="unavailable", signal=0, quality=0)
        t, h, c = (blank if r.role == missing else r for r in (t, h, c))
    fused = fuse(t, h, c, POLICY.fusion)
    assert 0 <= fused.confidence <= POLICY.fusion.cap_global
    unsafe = feed == "offline" and missing != "hydraulic"
    degraded = (
        "stale" in flags and missing != "temporal" or feed == "stale" and missing != "hydraulic"
    )
    if degraded or thin and missing != "temporal" or missing or fused.conflicts or unsafe:
        assert fused.confidence_band != "high"
    if fused.conflicts or unsafe:
        assert fused.confidence_band == "low"
        assert fused.review_required
    if fused.confidence_band == "low":
        assert fused.review_required


@settings(max_examples=200, deadline=None)
@given(
    ts=signals,
    hs=signals,
    cs=st.floats(min_value=0, max_value=1),
    tq=qualities,
    hq=qualities,
    cq=qualities,
)
def test_losing_a_role_never_raises_confidence(ts, hs, cs, tq, hq, cq):
    t, h, c = role("temporal", ts, tq, flags=[]), role("hydraulic", hs, hq), role("citizen", cs, cq)
    full = fuse(t, h, c, POLICY.fusion)
    for gone in ("temporal", "hydraulic", "citizen"):
        blank = RoleOutput(role=gone, version="-", status="unavailable", signal=0, quality=0)
        ablated = fuse(*[blank if r.role == gone else r for r in (t, h, c)], POLICY.fusion)
        # Whatever happens, an item with a missing role is never "high" and always reviewed.
        assert ablated.confidence_band != "high"
        assert ablated.review_required
        # One exception to "never raises", found by this test: a conflict needs two roles to
        # be seen. Lose one of them and the disagreement can no longer be detected, so the
        # conflict ceiling (low) gives way to the missing-role ceiling (medium).
        if not full.conflicts:
            assert ablated.confidence <= full.confidence


def test_scoring_is_deterministic():
    first = pipeline.score(build_request("b", "c")).model_dump(exclude={"timings_ms"})
    second = pipeline.score(build_request("b", "c")).model_dump(exclude={"timings_ms"})
    assert first == second


def test_extra_duplicate_reports_do_not_move_the_queue(runs):
    request = build_request("b")
    copies = [
        ReportIn(**{**r.model_dump(), "report_id": f"{r.report_id}-x{n}"})
        for r in request.reports
        for n in range(5)
        if r.report_id.startswith("RPT-B")
    ]
    flooded = pipeline.score(request.model_copy(update={"reports": request.reports + copies}))
    assert row(flooded, "DMA-DHN-003") == row(runs("b"), "DMA-DHN-003")


def test_ground_truth_tags_cannot_reach_scoring():
    import inspect

    from app.intelligence import contracts
    from app.scoring import builder

    assert not hasattr(builder, "ValidationLabel")  # the scoring path never imports the labels
    assert "ground_truth" not in inspect.getsource(contracts)
    assert "ground_truth" not in build_request().model_dump_json()
