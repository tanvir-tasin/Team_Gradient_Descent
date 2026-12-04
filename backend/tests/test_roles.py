"""The three signal roles on the real data pack. Expected values come from the plan."""

from datetime import UTC, datetime

import pytest

from app.evaluation import datapack
from app.intelligence.contracts import MetricPoint, ReportIn, SensorStatusIn
from app.intelligence.gazetteer import Gazetteer
from app.intelligence.policy import DEFAULT_POLICY as POLICY
from app.intelligence.roles.citizen import annotate_reports, citizen_role
from app.intelligence.roles.hydraulic import hydraulic_role
from app.intelligence.roles.temporal import fit_anomaly_model, temporal_role
from app.intelligence.text import detect_language, normalize, tag_symptom

BASELINE = datetime(2025, 12, 1, 16, 14, tzinfo=UTC)
EVENING = datetime(2025, 12, 1, 18, 0, tzinfo=UTC)
A = "scenario_a_billing_spike/dma_metrics_overlay.csv"
B_REPORTS = "scenario_b_report_flood/citizen_reports_burst.csv"
D = "scenario_d_combined_stress/dma_metrics_overlay.csv"
E = "scenario_e_case_closure/dma_metrics_normalize.csv"


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


def temporal(dma_id, as_of, *overlays, **kwargs):
    metrics = datapack.load_metrics(*overlays)
    model = fit_anomaly_model(metrics, as_of, POLICY.temporal)
    return temporal_role(
        dma_id, metrics[dma_id], as_of, POLICY.temporal, anomaly_model=model, **kwargs
    )


# ---- role 1: temporal ---------------------------------------------------------------------


def test_gul_014_is_a_drifting_leak_matching_the_brief_example():
    out = temporal("DMA-GUL-014", BASELINE)
    assert [p.code for p in out.patterns] == [
        "suspected_physical_loss",
        "night_flow_drift",
        "apparent_loss_widening",
    ]
    assert out.signal == pytest.approx(0.995, abs=0.01)
    assert out.details["night_flow_uplift_pct"] == pytest.approx(18.3, abs=0.2)  # brief: "+18%"
    assert out.details["loss_band_kl_day"] == [36, 80]
    assert out.details["cusum_alarm"] is True
    assert out.quality == 1.0


def test_leak_is_seen_two_days_before_the_organizer_tag():
    strengths = [
        temporal("DMA-GUL-014", at(f"2025-{day}T12:00")).signal
        for day in ("11-28", "11-29", "11-30")
    ]
    assert strengths[0] == -0.5
    assert strengths[1] == pytest.approx(0.257, abs=0.02)
    assert strengths[2] == pytest.approx(0.562, abs=0.02)


def test_mdp_007_is_loss_on_top_of_lingering_demand():
    out = temporal("DMA-MDP-007", BASELINE)
    assert out.primary_pattern == "loss_plus_demand"
    assert out.signal == 1.0
    assert out.details["loss_band_kl_day"] == [150, 201]


def test_billing_batch_is_an_artifact_not_a_leak():
    for dma_id, as_of, overlays in (
        ("DMA-DHN-003", at("2025-11-30T12:00"), ()),
        ("DMA-JTR-002", at("2025-12-02T00:00"), (A,)),
    ):
        out = temporal(dma_id, as_of, *overlays)
        assert out.primary_pattern == "billing_artifact"
        assert out.signal == -0.5  # counts against a leak
        assert out.details["apparent_loss_kl_day"] < 0
        assert out.details["loss_band_kl_day"] == [0, 0]


def test_heat_demand_surge_is_not_a_leak():
    out = temporal("DMA-MDP-007", at("2025-11-29T12:00"))
    assert out.primary_pattern == "demand_surge"
    assert out.signal == -0.5


def test_scenario_d_splits_extra_inflow_into_demand_and_loss():
    out = temporal("DMA-MDP-007", at("2025-12-03T00:00"), D)
    d = out.details
    assert out.primary_pattern == "loss_plus_demand"
    assert d["inflow_excess_kl_day"] == pytest.approx(245, abs=1.5)
    assert d["demand_component_kl_day"] == pytest.approx(88, abs=1.5)
    assert d["apparent_loss_excess_kl_day"] == pytest.approx(157, abs=1.5)
    # Mass balance: the two parts add up to the whole.
    assert d["demand_component_kl_day"] + d["apparent_loss_excess_kl_day"] == pytest.approx(
        d["inflow_excess_kl_day"], abs=0.5
    )


def test_scenario_e_reads_as_recovering_after_the_repair():
    out = temporal("DMA-GUL-014", at("2025-12-02T00:00"), E, cusum_reset_at=at("2025-12-01T20:15"))
    assert out.primary_pattern == "recovering"
    assert out.signal == 0.0


def test_quiet_dmas_are_normal_and_thin_history_lowers_quality():
    metrics = datapack.load_metrics()
    for dma_id in ("DMA-JTR-002", "DMA-UTT-011", "DMA-BRD-005", "DMA-MOT-012", "DMA-MDP-019"):
        out = temporal_role(dma_id, metrics[dma_id], BASELINE, POLICY.temporal)
        assert (out.primary_pattern, out.signal, out.quality) == ("normal", -0.5, 0.8)
        assert "thin_real_history" in out.gaps


def test_overlay_flags_lower_quality_but_leave_the_reading_alone():
    plain = temporal("DMA-GUL-014", EVENING)
    stale = temporal("DMA-GUL-014", EVENING, overlay_flags=["stale", "estimated"])
    assert stale.signal == plain.signal  # last known value still stands
    assert stale.quality == pytest.approx(0.48)
    assert stale.status == "degraded"
    assert stale.details["observed_at"] == at("2025-12-01T00:00")  # original timestamp kept


def test_missing_inflow_still_works_at_lower_quality():
    # holdout_injection.csv carries night flow only: BRD-005 jumps from 8.5 to 14.2.
    metrics = datapack.load_metrics()["DMA-BRD-005"]
    metrics.append(
        MetricPoint(
            ts=at("2025-12-02T00:00"),
            metered_consumption_kl=378.0,
            night_flow_kl_h=14.2,
            flags=["estimated"],
        )
    )
    out = temporal_role("DMA-BRD-005", metrics, at("2025-12-02T00:00"), POLICY.temporal)
    assert out.primary_pattern == "suspected_physical_loss"
    assert out.signal == 0.5  # only the night-flow half of the evidence exists
    assert "inflow_missing_apparent_loss_unknown" in out.gaps
    assert out.quality == pytest.approx(0.8 * 0.8 * 0.7)


def test_no_history_degrades_instead_of_failing():
    out = temporal_role("DMA-NEW-001", [], BASELINE, POLICY.temporal)
    assert (out.status, out.signal, out.quality) == ("degraded", 0.0, 0.0)


# ---- role 2: hydraulic --------------------------------------------------------------------


def hydraulic(dma_id, as_of=BASELINE, sensors=None):
    events, default_sensors = datapack.load_pressure()
    orders = datapack.load_work_orders()
    return hydraulic_role(
        dma_id,
        events.get(dma_id, []),
        orders.get(dma_id, []),
        default_sensors.get(dma_id, []) if sensors is None else sensors,
        as_of,
        POLICY.hydraulic,
    )


def test_hydraulic_scores_match_the_plan():
    gul = hydraulic("DMA-GUL-014")
    assert gul.signal == pytest.approx(0.741, abs=0.002)
    assert [p.code for p in gul.patterns] == ["pressure_stress", "aged_work_order"]
    wo = next(e for e in gul.evidence if e.ref == "WO-8831")
    assert wo.value == pytest.approx(13.3, abs=0.1)  # brief: "WO-8831 open 13d"
    assert hydraulic("DMA-MDP-007").signal == pytest.approx(0.485, abs=0.002)
    assert hydraulic("DMA-DHN-003").signal == pytest.approx(0.072, abs=0.002)


def test_no_sensor_is_its_own_state():
    out = hydraulic("DMA-UTT-011")
    assert (out.signal, out.quality, out.status) == (0.0, 0.4, "ok")
    assert out.gaps == ["no_pressure_sensor"]
    assert out.details["feed_status"] == "no_sensor"


def test_stale_and_offline_feeds_lower_quality_and_report_the_last_live_time():
    last_live = at("2025-12-01T14:32")
    stale = hydraulic(
        "DMA-GUL-014",
        EVENING,
        [SensorStatusIn(sensor_id="SNS-GUL-14A", feed_status="stale", last_live_at=last_live)],
    )
    assert (stale.quality, stale.status) == (0.6, "degraded")
    assert stale.details["last_live_at"] == last_live
    assert stale.details["feed_age_minutes"] == 208
    offline = hydraulic(
        "DMA-MDP-007",
        EVENING,
        [
            SensorStatusIn(
                sensor_id="SNS-MDP-07B", feed_status="offline", last_live_at=at("2025-12-01T10:05")
            )
        ],
    )
    assert offline.quality == 0.2
    assert offline.gaps == ["pressure_feed_offline"]


def test_closed_work_orders_stop_counting():
    events, sensors = datapack.load_pressure()
    orders = [
        o.model_copy(update={"status": "closed"})
        for o in datapack.load_work_orders()["DMA-GUL-014"]
    ]
    out = hydraulic_role(
        "DMA-GUL-014",
        events["DMA-GUL-014"],
        orders,
        sensors["DMA-GUL-014"],
        BASELINE,
        POLICY.hydraulic,
    )
    assert out.details["work_order_component"] == 0.0


# ---- role 3: citizen reports --------------------------------------------------------------


@pytest.fixture(scope="module")
def gazetteer():
    landmarks, geos = datapack.load_gazetteer_inputs()
    return Gazetteer(landmarks, geos, POLICY.citizen.fuzzy_match_score)


@pytest.fixture(scope="module")
def annotated(gazetteer):
    return annotate_reports(datapack.load_reports(B_REPORTS), gazetteer, POLICY.citizen)


def test_scenario_b_flood_collapses_to_four_signals(annotated):
    out = citizen_role("DMA-DHN-003", annotated, EVENING, POLICY.citizen)
    d = out.details
    assert (d["raw_count"], d["distinct_signals"], d["effective_count"]) == (10, 4, 1.9)
    assert out.signal == pytest.approx(0.633, abs=0.001)
    assert d["social_share"] == 0.8
    groups = {g["symptom"]: [i[-4:] for i in g["report_ids"]] for g in d["groups"]}
    assert groups == {
        "no_water": ["0001", "0002", "0003", "0005", "0008", "0010"],
        "low_pressure": ["0004", "0007"],
        "ambiguous": ["0006"],
        "vague": ["0009"],
    }
    assert "amplified_report_burst" in [p.code for p in out.patterns]


def test_bangla_and_english_copies_end_up_in_one_group(annotated):
    out = citizen_role("DMA-DHN-003", annotated, EVENING, POLICY.citizen)
    no_water = next(g for g in out.details["groups"] if g["symptom"] == "no_water")
    assert no_water["languages"] == ["bn", "en"]


def test_baseline_reports_for_gul_014(annotated):
    out = citizen_role("DMA-GUL-014", annotated, BASELINE, POLICY.citizen)
    assert (out.details["raw_count"], out.details["distinct_signals"]) == (3, 1)
    assert out.signal == pytest.approx(0.267, abs=0.001)


def test_no_reports_is_silence_not_evidence(annotated):
    out = citizen_role("DMA-UTT-011", annotated, BASELINE, POLICY.citizen)
    assert (out.signal, out.quality) == (0.0, 1.0)


def test_old_reports_fall_out_of_the_window(annotated):
    out = citizen_role("DMA-GUL-014", annotated, at("2025-12-03T00:00"), POLICY.citizen)
    assert out.details["raw_count"] == 0


def test_duplicating_a_report_never_adds_evidence(gazetteer):
    reports = datapack.load_reports(B_REPORTS)
    copies = [
        ReportIn(**{**r.model_dump(), "report_id": f"{r.report_id}-copy{i}"})
        for r in reports
        for i in range(3)
    ]
    once = citizen_role(
        "DMA-DHN-003", annotate_reports(reports, gazetteer, POLICY.citizen), EVENING, POLICY.citizen
    )
    flooded = citizen_role(
        "DMA-DHN-003",
        annotate_reports(reports + copies, gazetteer, POLICY.citizen),
        EVENING,
        POLICY.citizen,
    )
    assert flooded.details["raw_count"] == 40
    assert flooded.details["effective_count"] == once.details["effective_count"]


def test_language_labels_are_detected_not_trusted(annotated):
    detected = {r.report.report_id: (r.report.language, r.detected_language) for r in annotated}
    assert detected["RPT-1010"] == ("en", "banglish")
    assert detected["RPT-1020"] == ("en", "banglish")
    assert detected["RPT-1003"] == ("mixed", "bn")
    assert detected["RPT-B-0003"] == ("en", "en")


@pytest.mark.parametrize(
    ("text", "symptom"),
    [
        ("মোহাম্মদপুর বেড়িবাধে পানির চাপ খুব কম", "low_pressure"),
        ("বেড়িবাধে পানি আসে না পুরো রাত", "no_water"),
        ("ধানমন্ডি ২৭-এ পানি নেই।", "no_water"),
        ("Mirpur 10 e shower e pani kom", "low_pressure"),
        ("amader elakay pani nai", "no_water"),
        ("pani nay 2 din dhore", "no_water"),
        ("Dhanmondi road e matro trickle", "low_pressure"),
        ("WASA line dry Dhanmondi 27", "no_water"),
        ("রাস্তায় পাইপ ফেটে পানি পড়ছে", "leak_visible"),
        ("pipe leak near the school gate", "leak_visible"),
        ("ধানমন্ডি ২৭ জলাবদ্ধতা না পানি নেই", "ambiguous"),
        ("help dhanmondi water", "vague"),
    ],
)
def test_symptoms_in_three_languages(text, symptom):
    assert tag_symptom(normalize(text)) == symptom


def test_normalization_handles_bangla_digits_and_punctuation():
    assert normalize("ধানমন্ডি ২৭-এ পানি নেই।") == "ধানমন্ডি 27 এ পানি নেই"
    assert detect_language(normalize("Pani nai, please help")) == "banglish"


def report(text, landmark=None, lat=None, lon=None, hint=None):
    return ReportIn(
        report_id="x", ts=BASELINE, channel="app", text=text, language="en",
        landmark=landmark, lat=lat, lon=lon, dma_id_hint=hint,
    )  # fmt: skip


def test_location_resolution_chain(gazetteer):
    resolve = gazetteer.resolve
    assert resolve(report("no water", hint="DMA-JTR-002")).method == "hint"
    assert (resolve(report("line dry", landmark="Dhanmondi 27")).dma_id) == "DMA-DHN-003"
    by_text = resolve(report("উত্তরা সেক্টর ৭ এ পানি নেই"))
    assert (by_text.dma_id, by_text.method) == ("DMA-UTT-011", "text_alias")
    assert resolve(report("mirpur 12 te pani nai")).dma_id == "DMA-MDP-019"
    by_point = resolve(report("pani nai", lat=23.7565, lon=90.368))
    assert (by_point.dma_id, by_point.method) == ("DMA-GUL-014", "coordinates")


def test_ambiguous_or_unknown_places_go_to_review_not_to_a_guess(gazetteer):
    mirpur = gazetteer.resolve(report("Mirpur e pani nai"))
    assert mirpur.dma_id is None
    assert mirpur.method == "ambiguous"
    assert mirpur.candidates == ["DMA-MDP-007", "DMA-MDP-019"]
    assert mirpur.needs_review
    nowhere = gazetteer.resolve(report("pani nai"))
    assert (nowhere.dma_id, nowhere.method) == (None, "unresolved")
    assert gazetteer.resolve(report("pani nai", hint="DMA-XXX-999")).dma_id is None
    # A misspelt landmark resolves; a different number never does.
    assert gazetteer.resolve(report("no water", landmark="Beribadhh")).method == "fuzzy"
    assert gazetteer.resolve(report("no water", landmark="Mirpur 11")).dma_id is None


def test_ambiguous_reports_lower_quality_for_every_candidate_dma(gazetteer):
    reports = [report("Mirpur e pani nai")]
    annotated = annotate_reports(reports, gazetteer, POLICY.citizen)
    out = citizen_role("DMA-MDP-007", annotated, BASELINE, POLICY.citizen)
    assert out.signal == 0.0  # not counted as evidence for either DMA
    assert out.quality == 0.0
    assert out.gaps == ["1_reports_with_ambiguous_location"]
