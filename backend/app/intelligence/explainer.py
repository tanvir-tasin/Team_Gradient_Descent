"""Role 5 (optional in the brief): grounded explanations.

Deterministic templates filled only from the fused item. No number can appear here that is
not already a field of the item, and a test checks exactly that. Wording stays within
"suspected loss", "needs verification" and "unusual pattern"; nothing here accuses anyone.
"""

from datetime import datetime, timedelta
from typing import Any

from app.intelligence.contracts import QueueItem

BST = timedelta(hours=6)  # Bangladesh Standard Time, UTC+6
_BN_DIGITS = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
_FLAT_PCT = 3.0  # below this a night-flow change is described as "normal", not as a number

_ASSESSMENT_EN = {
    "suspected_physical_loss": "Suspected physical loss",
    "loss_plus_demand": "Suspected physical loss on top of higher demand",
    "emerging_drift": "Emerging night-flow drift (suspected loss, early)",
    "report_driven_suspicion": "Report-driven suspicion, not confirmed by flow data",
    "hydraulic_stress_unconfirmed": "Hydraulic stress, flow analysis unavailable",
    "billing_artifact": "Likely billing or metering artifact, not a leak",
    "demand_surge": "Demand surge, no loss pattern",
    "recovering": "Recovering after repair",
    "unusual_pattern_unclassified": "Unusual pattern, not recognised",
    "insufficient_data": "Insufficient data",
    "normal": "No unusual pattern",
    "fallback_ranked": "Ranked by fallback rules; no intelligence available",
}
_PATTERN_EN = {
    "night_flow_drift": "night-flow drift",
    "night_flow_step": "night-flow step",
    "apparent_loss_widening": "apparent loss widening",
    "pressure_stress": "pressure event",
    "aged_work_order": "long-open work order",
    "report_cluster": "report cluster",
    "amplified_report_burst": "amplified report burst",
}
_STEP_EN = {
    "acoustic_survey": "Acoustic crew: verify before any excavation",
    "field_verification": "Verification first: on-site pressure check and call-back to reporters; no excavation",
    "meter_billing_audit": "Meter and billing audit by the NRW analyst; no field crew",
    "dma_review": "DMA review by the NRW analyst",
    "monitor": "Monitor; no field action",
    "monitor_recovery": "Monitor recovery over the next readings",
    "restore_data_feed": "Restore the data feed before judging this DMA",
    "none": "No action",
    "manual_review": "Manual review by the coordinator before any action",
}
_STEP_BN = {
    "acoustic_survey": "পরবর্তী নিরাপদ পদক্ষেপ হলো শব্দ শনাক্তকারী যন্ত্র দিয়ে পাইপে লিক আছে কি না যাচাই করতে মাঠে দল পাঠানো। যাচাইয়ের আগে খনন নয়।",
    "field_verification": "পরবর্তী নিরাপদ পদক্ষেপ হলো আগে সরেজমিনে পানির চাপ যাচাই করা এবং অভিযোগকারীদের সাথে কথা বলা। এখনই খনন নয়।",
    "meter_billing_audit": "পরবর্তী পদক্ষেপ হলো মিটার ও বিলিং তথ্য নিরীক্ষা করা। মাঠে দল পাঠানোর প্রয়োজন নেই।",
    "dma_review": "পরবর্তী পদক্ষেপ হলো বিশ্লেষকের মাধ্যমে এই এলাকার তথ্য পর্যালোচনা করা।",
    "monitor": "আপাতত পর্যবেক্ষণে রাখুন। মাঠে কোনো পদক্ষেপের প্রয়োজন নেই।",
    "monitor_recovery": "মেরামতের পর পরবর্তী রিডিংগুলো পর্যবেক্ষণে রাখুন।",
    "restore_data_feed": "আগে তথ্য সরবরাহ ঠিক করুন, তারপর মূল্যায়ন করুন।",
    "none": "কোনো পদক্ষেপের প্রয়োজন নেই।",
    "manual_review": "যেকোনো পদক্ষেপের আগে সমন্বয়কারীর নিজে যাচাই করা প্রয়োজন।",
}
_STEP_BANGLISH = {
    "acoustic_survey": "Porborti nirapod podokkhep: acoustic jontro diye pipe-e leak ache ki na jachai korte mathe dol pathano. Jachaiyer age khonon noy.",
    "field_verification": "Porborti nirapod podokkhep: age sorejomine panir chap jachai kora ebong obhijogkarider sathe kotha bola. Ekhoni khonon noy.",
    "meter_billing_audit": "Porborti podokkhep: meter o billing tothyo nirikkha kora. Mathe dol pathanor dorkar nei.",
    "dma_review": "Porborti podokkhep: bisleshoker maddhome ei elakar tothyo porjalochona kora.",
    "monitor": "Apatoto porjobekkhone rakhun. Mathe kono podokkhep dorkar nei.",
    "monitor_recovery": "Meramoter por porborti reading gulo porjobekkhone rakhun.",
    "restore_data_feed": "Age tothyo shorboraho thik korun, tarpor mullayon korun.",
    "none": "Kono podokkhep dorkar nei.",
    "manual_review": "Jekono podokkheper age shomonnoykarir nije jachai kora proyojon.",
}
_BAND_BN = {"high": "উচ্চ", "medium": "মাঝারি", "low": "কম"}
_BAND_BANGLISH = {"high": "uccho", "medium": "majhari", "low": "kom"}
_ASSESSMENT_BN = {
    "suspected_physical_loss": "সম্ভাব্য পানি অপচয় (যাচাই প্রয়োজন)",
    "loss_plus_demand": "বাড়তি চাহিদার সাথে সম্ভাব্য পানি অপচয় (যাচাই প্রয়োজন)",
    "emerging_drift": "রাতের প্রবাহ ধীরে ধীরে বাড়ছে (প্রাথমিক সতর্কতা)",
    "report_driven_suspicion": "অভিযোগ-নির্ভর সন্দেহ, প্রবাহের তথ্যে এখনো নিশ্চিত নয়",
    "hydraulic_stress_unconfirmed": "চাপজনিত সমস্যা, প্রবাহ বিশ্লেষণ পাওয়া যায়নি",
    "billing_artifact": "সম্ভবত বিলিং বা মিটারের তথ্যগত অসঙ্গতি, লিক নয়",
    "demand_surge": "চাহিদা বেড়েছে, অপচয়ের লক্ষণ নেই",
    "recovering": "মেরামতের পর স্বাভাবিক হচ্ছে",
    "unusual_pattern_unclassified": "অস্বাভাবিক ধরন, কারণ চিহ্নিত হয়নি",
    "insufficient_data": "পর্যাপ্ত তথ্য নেই",
    "normal": "অস্বাভাবিক কিছু পাওয়া যায়নি",
    "fallback_ranked": "বিশ্লেষণ সেবা বন্ধ; বিকল্প নিয়মে ক্রম নির্ধারিত",
}
_ASSESSMENT_BANGLISH = {
    "suspected_physical_loss": "Shombhabbo pani opochoy (jachai proyojon)",
    "loss_plus_demand": "Barti chahidar sathe shombhabbo pani opochoy (jachai proyojon)",
    "emerging_drift": "Rater probaho dhire dhire barche (prathomik shotorkota)",
    "report_driven_suspicion": "Obhijog-nirbhor shondeho, probaher tothye ekhono nishchit noy",
    "hydraulic_stress_unconfirmed": "Chap-jonito shomossha, probaho bisleshon pawa jayni",
    "billing_artifact": "Shombhoboto billing ba meter-er tothyogoto oshonggoti, leak noy",
    "demand_surge": "Chahida bereche, opochoyer lokkhon nei",
    "recovering": "Meramoter por shabhabik hocche",
    "unusual_pattern_unclassified": "Oshabhabik dhoron, karon chinhito hoyni",
    "insufficient_data": "Porjapto tothyo nei",
    "normal": "Oshabhabik kichu pawa jayni",
    "fallback_ranked": "Bisleshon sheba bondho; bikolpo niyome krom nirdharito",
}


def bn(value: Any) -> str:
    """Render a number with Bangla digits."""
    return str(value).translate(_BN_DIGITS)


def local_time(ts: datetime) -> str:
    return (ts + BST).strftime("%H:%M")


def _num(value: float) -> str:
    """Drop a trailing .0 so 18.0 reads as 18."""
    return f"{value:g}"


def _signed(value: float) -> str:
    """+18.3, -0.1, and plain 0 instead of -0."""
    value = round(value, 1)
    return "0" if value == 0 else f"{value:+g}"


def _facts(item: QueueItem) -> dict[str, Any]:
    t = item.role_details.get("temporal", {})
    h = item.role_details.get("hydraulic", {})
    c = item.role_details.get("citizen", {})
    i = item.role_details.get("impact", {})
    orders = [
        e for e in item.evidence if e.source == "work_order" and e.field == "age_days" and e.ref
    ]
    oldest = max(orders, key=lambda e: e.value, default=None)
    return {
        "uplift": t.get("night_flow_uplift_pct"),
        "baseline_days": t.get("baseline_rows"),
        "apparent_loss": t.get("apparent_loss_kl_day"),
        "consumption": t.get("consumption_change_pct"),
        "inflow": t.get("inflow_change_pct"),
        "inflow_excess": t.get("inflow_excess_kl_day"),
        "demand_part": t.get("demand_component_kl_day"),
        "loss_part": t.get("apparent_loss_excess_kl_day"),
        "reports": c.get("raw_count") or 0,
        "distinct": c.get("distinct_signals") or 0,
        "window": c.get("window_hours"),
        "feed": h.get("feed_status"),
        "feed_age": h.get("feed_age_minutes"),
        "last_live": h.get("last_live_at"),
        "wo": oldest,
        "sites": i.get("sites") or [],
        "band": item.loss_band_kl_day,
    }


def english_card(item: QueueItem) -> str:
    f = _facts(item)
    pattern = _ASSESSMENT_EN.get(item.assessment, item.assessment)
    extras = [_PATTERN_EN[p] for p in item.patterns if p in _PATTERN_EN]
    if extras:
        pattern += " (" + ", ".join(dict.fromkeys(extras)) + ")"

    evidence = []
    if f["uplift"] is not None:
        against = f"{f['baseline_days']}d baseline" if f["baseline_days"] else "earlier readings"
        evidence.append(f"night flow {_signed(f['uplift'])}% vs {against}")
    if (
        item.assessment in ("billing_artifact", "demand_surge", "loss_plus_demand")
        and f["inflow"] is not None
    ):
        evidence.append(f"consumption {_signed(f['consumption'])}%, inflow {_signed(f['inflow'])}%")
    if item.assessment == "billing_artifact" and f["apparent_loss"] is not None:
        evidence.append(f"apparent loss {_num(f['apparent_loss'])} kL/day")
    if item.assessment == "loss_plus_demand" and f["inflow_excess"] is not None:
        evidence.append(
            f"extra inflow {_num(f['inflow_excess'])} kL/day = {_num(f['demand_part'])} demand + "
            f"{_num(f['loss_part'])} loss"
        )
    if f["reports"]:
        counted = f"{f['distinct']} distinct" if f["distinct"] else "not deduplicated"
        evidence.append(f"{f['reports']} reports in {_num(f['window'])}h ({counted})")
    if f["wo"] is not None:
        evidence.append(f"{f['wo'].ref} open {_num(f['wo'].value)}d")

    impact = []
    if any(f["band"]):
        impact.append(f"suspected loss band {f['band'][0]}-{f['band'][1]} kL/day")
    for site in f["sites"][:2]:
        impact.append(f"{site['type']} within {site['distance_m']} m of DMA centre")

    caveats = []
    if f["feed"] in ("stale", "offline") and f["last_live"] is not None:
        caveats.append(
            f"pressure feed {f['feed']} for {f['feed_age']} min; scores held from last live "
            f"reading at {local_time(f['last_live'])} BST"
        )
    elif f["feed"] == "no_sensor":
        caveats.append("no pressure sensor in this DMA")
    for code, text in (
        ("thin_real_history", "few real days of history; baseline is mostly generated"),
        ("inflow_missing", "inflow not reported; apparent loss unknown"),
        ("readings_estimated_stale", "flow readings flagged stale and estimated"),
        ("readings_stale", "flow readings flagged stale"),
        ("readings_estimated", "flow readings flagged estimated"),
    ):
        if code in item.caveats:
            caveats.append(text)
    caveats += [
        f"{c.removeprefix('role_unavailable_')} analysis unavailable"
        for c in item.caveats
        if c.startswith("role_unavailable_")
    ]

    lines = [
        f"PRIORITY CASE: {item.dma_id} | Rank #{item.rank}",
        f"Pattern: {pattern}",
        f"Evidence: {'; '.join(evidence) or 'no unusual readings'}",
        f"Impact: {'; '.join(impact) or 'no loss estimate'}",
        f"Next step: {_STEP_EN.get(item.next_step, item.next_step)}",
        f"Confidence: {item.confidence:.2f} ({item.confidence_band})"
        + (" - human review required" if item.review_required else ""),
        f"Caveat: {'; '.join(caveats) or 'none'}",
        "Signals that disagree: " + ("; ".join(c.summary for c in item.conflicts) or "none"),
        "Alternatives considered: "
        + "; ".join(
            f"{a.hypothesis.replace('_', ' ')} - {a.verdict.replace('_', ' ')}"
            for a in item.alternatives_considered
        ),
        "A person decides: " + " ".join(item.human_decisions or ["Nothing needs a decision now."]),
    ]
    if item.ranker == "fallback":
        lines.insert(
            1,
            "NOTE: intelligence service unavailable. Ranked by the fallback rules; review everything manually.",
        )
    return "\n".join(lines)


def bangla_alert(item: QueueItem) -> str:
    f = _facts(item)
    parts = [
        f"{item.dma_id} ({item.dma_name}): {_ASSESSMENT_BN.get(item.assessment, item.assessment)}।"
    ]
    if f["reports"]:
        text = f"এই এলাকায় গত {bn(_num(f['window']))} ঘণ্টায় {bn(f['reports'])}টি অভিযোগ এসেছে"
        if f["distinct"]:
            text += f", যার মধ্যে স্বতন্ত্র {bn(f['distinct'])}টি"
        parts.append(text + "।")
    if f["uplift"] is not None and item.assessment != "normal":
        if abs(f["uplift"]) < _FLAT_PCT:
            parts.append("রাতে পানির প্রবাহ স্বাভাবিক আছে।")
        else:
            direction = "বেশি" if f["uplift"] >= 0 else "কম"
            parts.append(f"রাতে পানির প্রবাহ স্বাভাবিকের চেয়ে {bn(_num(abs(f['uplift'])))}% {direction}।")
    if f["feed"] == "stale" and f["feed_age"] is not None:
        parts.append(f"পানির চাপ মাপার সেন্সর থেকে তথ্য আসতে {bn(f['feed_age'])} মিনিট দেরি হচ্ছে।")
    elif f["feed"] == "offline" and f["feed_age"] is not None:
        parts.append(f"পানির চাপ মাপার সেন্সর {bn(f['feed_age'])} মিনিট ধরে বন্ধ আছে।")
    if item.conflicts:
        parts.append("বিভিন্ন উৎসের তথ্য একে অপরের সাথে মিলছে না।")
    parts.append(f"তাই এই মূল্যায়নের ওপর আস্থা {_BAND_BN[item.confidence_band]}।")
    if item.review_required:
        parts.append("সিদ্ধান্ত নেওয়ার আগে একজন কর্মকর্তার পর্যালোচনা প্রয়োজন।")
    parts.append(_STEP_BN.get(item.next_step, ""))
    return " ".join(p for p in parts if p)


def banglish_alert(item: QueueItem) -> str:
    f = _facts(item)
    parts = [
        f"{item.dma_id} ({item.dma_name}): {_ASSESSMENT_BANGLISH.get(item.assessment, item.assessment)}."
    ]
    if f["reports"]:
        text = f"Ei elakay goto {_num(f['window'])} ghontay {f['reports']}ti obhijog esheche"
        if f["distinct"]:
            text += f", jar moddhe shotontro {f['distinct']}ti"
        parts.append(text + ".")
    if f["uplift"] is not None and item.assessment != "normal":
        if abs(f["uplift"]) < _FLAT_PCT:
            parts.append("Rate panir probaho shabhabik ache.")
        else:
            direction = "beshi" if f["uplift"] >= 0 else "kom"
            parts.append(
                f"Rate panir probaho shabhabiker cheye {_num(abs(f['uplift']))}% {direction}."
            )
    if f["feed"] == "stale" and f["feed_age"] is not None:
        parts.append(
            f"Panir chap mapar sensor theke tothyo ashte {f['feed_age']} minute deri hocche."
        )
    elif f["feed"] == "offline" and f["feed_age"] is not None:
        parts.append(f"Panir chap mapar sensor {f['feed_age']} minute dhore bondho ache.")
    if item.conflicts:
        parts.append("Bibhinno utsher tothyo eke oporer sathe milche na.")
    parts.append(f"Tai ei mullayoner opor astha {_BAND_BANGLISH[item.confidence_band]}.")
    if item.review_required:
        parts.append("Shiddhanto newar age ekjon kormokortar porjalochona proyojon.")
    parts.append(_STEP_BANGLISH.get(item.next_step, ""))
    return " ".join(p for p in parts if p)


def explain(item: QueueItem) -> dict[str, str]:
    return {"en": english_card(item), "bn": bangla_alert(item), "banglish": banglish_alert(item)}
