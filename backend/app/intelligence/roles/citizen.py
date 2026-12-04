"""Role 3: citizen reports.

A burst of reports is not a burst of evidence. Reports are resolved to a DMA, deduplicated in
three levels, and counted as independent signals weighted by how reliable their channel is.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.intelligence.contracts import Evidence, Pattern, ReportIn, RoleOutput
from app.intelligence.gazetteer import Gazetteer, Resolution
from app.intelligence.policy import CitizenPolicy
from app.intelligence.text import detect_language, normalize, tag_symptom

ROLE = "citizen"
VERSION = "1.0.0"


@dataclass
class AnnotatedReport:
    report: ReportIn
    normalized: str
    detected_language: str
    symptom: str
    resolution: Resolution


def annotate_reports(
    reports: list[ReportIn], gazetteer: Gazetteer, policy: CitizenPolicy
) -> list[AnnotatedReport]:
    out = []
    for report in reports:
        text = normalize(report.text)
        out.append(
            AnnotatedReport(
                report=report,
                normalized=text,
                detected_language=detect_language(text),
                symptom=tag_symptom(text, policy.phrase_match_score),
                resolution=gazetteer.resolve(report),
            )
        )
    return out


class _Groups:
    """Union-find over report ids."""

    def __init__(self, ids: list[str]) -> None:
        self.parent = {i: i for i in ids}

    def find(self, item: str) -> str:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)

    def members(self) -> list[list[str]]:
        groups: dict[str, list[str]] = {}
        for item in self.parent:
            groups.setdefault(self.find(item), []).append(item)
        return list(groups.values())


def group_reports(
    reports: list[AnnotatedReport], policy: CitizenPolicy, levels: int = 3
) -> list[list[AnnotatedReport]]:
    """Group reports of one DMA into independent signals.

    Level 1: the explicit duplicate_of link.
    Level 2: near-identical text (character n-gram TF-IDF cosine) inside the incident window.
    Level 3: same symptom inside the incident window. This is what joins a Bangla report and
             its English copy, which share almost no characters.
    """
    reports = sorted(reports, key=lambda r: (r.report.ts, r.report.report_id))
    by_id = {r.report.report_id: r for r in reports}
    groups = _Groups(list(by_id))
    window = timedelta(minutes=policy.incident_window_minutes)

    if levels >= 1:
        for r in reports:
            if r.report.duplicate_of in by_id:
                groups.union(r.report.report_id, r.report.duplicate_of)

    if levels >= 2 and len(reports) > 1 and any(r.normalized for r in reports):
        try:
            matrix = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)).fit_transform(
                [r.normalized for r in reports]
            )
            similarity = cosine_similarity(matrix)
        except ValueError:  # every text was empty after normalization
            similarity = None
        if similarity is not None:
            for i, a in enumerate(reports):
                for j in range(i + 1, len(reports)):
                    b = reports[j]
                    if b.report.ts - a.report.ts > window:
                        break
                    if similarity[i, j] >= policy.near_duplicate_cosine:
                        groups.union(a.report.report_id, b.report.report_id)

    def as_reports(ids: list[str]) -> list[AnnotatedReport]:
        return sorted((by_id[i] for i in ids), key=lambda r: (r.report.ts, r.report.report_id))

    if levels >= 3:
        # A group speaks with the voice of its earliest report.
        latest_by_symptom: dict[str, AnnotatedReport] = {}
        for members in sorted(
            (as_reports(g) for g in groups.members()), key=lambda g: g[0].report.ts
        ):
            symptom = members[0].symptom
            last = latest_by_symptom.get(symptom)
            if last is not None and members[0].report.ts - last.report.ts <= window:
                groups.union(members[0].report.report_id, last.report.report_id)
            newest = max(members, key=lambda r: r.report.ts)
            if last is None or newest.report.ts > last.report.ts:
                latest_by_symptom[symptom] = newest

    return sorted((as_reports(g) for g in groups.members()), key=lambda g: g[0].report.ts)


def effective_count(groups: list[list[AnnotatedReport]], policy: CitizenPolicy) -> float:
    """Each group counts once, by its most reliable channel and how clear its symptom is."""
    total = 0.0
    for members in groups:
        channel = max(policy.channel_weight.get(r.report.channel, 0.5) for r in members)
        total += channel * policy.symptom_weight.get(members[0].symptom, 0.3)
    return total


def citizen_role(
    dma_id: str,
    annotated: list[AnnotatedReport],
    as_of: datetime,
    policy: CitizenPolicy,
    dedup_levels: int = 3,
) -> RoleOutput:
    """Score one DMA from all annotated reports (resolved or not)."""
    start = as_of - timedelta(hours=policy.window_hours)
    recent = [r for r in annotated if start < r.report.ts <= as_of]
    mine = [r for r in recent if r.resolution.dma_id == dma_id]
    maybe_mine = [
        r for r in recent if r.resolution.dma_id is None and dma_id in r.resolution.candidates
    ]

    gaps = []
    quality = 1.0
    if maybe_mine:
        quality = round(len(mine) / (len(mine) + len(maybe_mine)), 4)
        gaps.append(f"{len(maybe_mine)}_reports_with_ambiguous_location")

    if not mine:
        return RoleOutput(
            role=ROLE,
            version=VERSION,
            signal=0.0,  # silence is not evidence: buried leaks are rarely reported
            quality=quality,
            gaps=gaps,
            details={
                "dma_id": dma_id,
                "raw_count": 0,
                "distinct_signals": 0,
                "effective_count": 0.0,
                "ambiguous_location_reports": [r.report.report_id for r in maybe_mine],
            },
        )

    groups = group_reports(mine, policy, dedup_levels)
    n_eff = effective_count(groups, policy)
    signal = min(1.0, n_eff / policy.full_signal_count)
    social = sum(r.report.channel == "social" for r in mine) / len(mine)

    evidence = [
        Evidence(
            source="citizen_report",
            ref=members[0].report.report_id,
            field="reports_in_group",
            value=len(members),
            observed_at=members[0].report.ts,
            note=f"{members[0].symptom}; channels: "
            + ", ".join(sorted({r.report.channel for r in members})),
        )
        for members in groups
    ]
    patterns = []
    if len(mine) >= 3 and len(mine) / len(groups) >= 2:
        patterns.append(Pattern(code="amplified_report_burst", strength=round(social, 3)))
    if signal >= 0.5:
        patterns.append(Pattern(code="report_cluster", strength=round(signal, 3)))

    return RoleOutput(
        role=ROLE,
        version=VERSION,
        signal=round(signal, 3),
        quality=quality,
        patterns=patterns,
        evidence=evidence,
        gaps=gaps,
        details={
            "dma_id": dma_id,
            "raw_count": len(mine),
            "distinct_signals": len(groups),
            "effective_count": round(n_eff, 2),
            "amplification_ratio": round(len(mine) / len(groups), 2),
            "social_share": round(social, 2),
            "window_hours": policy.window_hours,
            "first_report_at": mine and min(r.report.ts for r in mine),
            "last_report_at": mine and max(r.report.ts for r in mine),
            "groups": [
                {
                    "symptom": members[0].symptom,
                    "report_ids": [r.report.report_id for r in members],
                    "channels": sorted({r.report.channel for r in members}),
                    "languages": sorted({r.detected_language for r in members}),
                }
                for members in groups
            ],
            "resolution_methods": sorted({r.resolution.method for r in mine}),
            "ambiguous_location_reports": [r.report.report_id for r in maybe_mine],
        },
    )
