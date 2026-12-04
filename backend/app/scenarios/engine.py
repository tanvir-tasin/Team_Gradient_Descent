"""Scenario replay. Every step goes through the normal ingest code, so a replay exercises the
same validation, rejection log, replay clock and re-scoring as live data would."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.cases.service import seed_demo_case
from app.config import get_settings
from app.core.logging_config import get_logger
from app.db import Base
from app.ingest import samples, service
from app.ingest.files import read_document, read_rows
from app.models import SystemState
from app.scoring.service import current_ranking

log = get_logger("scenario")
Step = Callable[[Session, Path], dict[str, Any]]
_KEPT_ON_RESET = {"app_user", "evaluation_result"}


def _rows(entity: str, name: str) -> Step:
    def run(session: Session, folder: Path) -> dict[str, Any]:
        result = service.ingest_rows(
            session, entity, read_rows(folder / name), source="scenario", filename=name
        )
        return {"file": name, **result.as_dict()}

    return run


def _feed_status(name: str) -> Step:
    def run(session: Session, folder: Path) -> dict[str, Any]:
        result = service.ingest_pressure_feed_status(
            session, read_document(folder / name), source="scenario", filename=name
        )
        return {"file": name, **result.as_dict()}

    return run


def _work_order_update(name: str) -> Step:
    def run(session: Session, folder: Path) -> dict[str, Any]:
        result = service.apply_work_order_update(
            session, read_document(folder / name), source=f"scenario:{name}"
        )
        return {"file": name, **result}

    return run


@dataclass(frozen=True)
class Scenario:
    id: str
    folder: str
    title: str
    condition: str
    expected: str
    watch: tuple[str, ...]
    steps: tuple[Step, ...]


SCENARIOS: dict[str, Scenario] = {
    s.id: s
    for s in (
        Scenario(
            "a",
            "scenario_a_billing_spike",
            "Billing-cycle consumption spike",
            "Consumption jumps on DMA-JTR-002 while inflow and night flow stay flat.",
            "Read as a billing artifact, not a physical loss. Risk does not rise; audit, no crew.",
            ("DMA-JTR-002",),
            (_rows("dma_metrics", "dma_metrics_overlay.csv"),),
        ),
        Scenario(
            "b",
            "scenario_b_report_flood",
            "Many duplicate reports, stable metrics",
            "Ten reports for DMA-DHN-003 in 18 minutes; flow readings are flat.",
            "Report-driven suspicion: deduplicated, verification first, low confidence, review required.",
            ("DMA-DHN-003",),
            (
                _rows("citizen_reports", "citizen_reports_burst.csv"),
                _rows("dma_metrics", "dma_metrics_overlay.csv"),
            ),
        ),
        Scenario(
            "c",
            "scenario_c_stale_pressure",
            "Stale and offline pressure feeds",
            "DMA-GUL-014 sensor stale, DMA-MDP-007 offline, DMA-DHN-003 live.",
            "Per-DMA degraded mode: readings and their timestamps kept, confidence lowered only where the feed is affected.",
            ("DMA-GUL-014", "DMA-MDP-007", "DMA-DHN-003"),
            (_feed_status("pressure_feed_status.json"),),
        ),
        Scenario(
            "d",
            "scenario_d_combined_stress",
            "Heat demand on top of a real leak",
            "DMA-MDP-007 keeps its loss pattern while consumption and inflow rise together.",
            "A multi-cause card that splits extra inflow into demand and loss.",
            ("DMA-MDP-007",),
            (_rows("dma_metrics", "dma_metrics_overlay.csv"),),
        ),
        Scenario(
            "e",
            "scenario_e_case_closure",
            "Work order closed, metrics normalise",
            "WO-8831 is closed as repaired and DMA-GUL-014 readings return towards baseline.",
            "Work order closed in the audit history with its owner preserved; rank refreshes downward.",
            ("DMA-GUL-014",),
            (
                _work_order_update("work_order_update.json"),
                _rows("dma_metrics", "dma_metrics_normalize.csv"),
            ),
        ),
    )
}


class UnknownScenario(KeyError):
    pass


def describe() -> list[dict[str, Any]]:
    return [
        {
            "id": s.id,
            "title": s.title,
            "condition": s.condition,
            "expected_behaviour": s.expected,
            "watch": list(s.watch),
            "folder": f"scenarios/{s.folder}",
        }
        for s in SCENARIOS.values()
    ]


def reset(session: Session) -> dict[str, Any]:
    """Wipe all operational data and reload the baseline from Data_Pack/samples."""
    # Sign-in accounts and stored evaluation results are not operational data; they survive.
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables if t.name not in _KEPT_ON_RESET)
    session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))  # noqa: S608 (table names from our own models)
    session.add(SystemState(id=1))
    session.flush()
    summary = samples.load_samples(session)
    case = seed_demo_case(session)
    session.commit()
    log.info("scenario.reset", as_of=summary["as_of"])
    return {
        "as_of": summary["as_of"],
        "generated_rows": summary["generated_rows"],
        "seeded_case": case.case_ref if case else None,
    }


def _watch_rows(ranking: dict[str, Any], dma_ids: list[str]) -> list[dict[str, Any]]:
    keep = (
        "rank", "dma_id", "priority_score", "assessment", "risk", "confidence", "confidence_band",
        "review_required", "review_reasons", "caps_applied", "degraded", "frozen_since", "next_step",
    )  # fmt: skip
    return [{k: i[k] for k in keep} for i in ranking["items"] if i["dma_id"] in dma_ids]


def replay(session: Session, ids: list[str], reset_first: bool = True) -> dict[str, Any]:
    """Replay one or more scenarios in the given order and re-score.

    With `reset_first` (the default) the replay starts from the clean baseline, so the result
    is the same every time. Pass several ids to replay them together on that one baseline.
    """
    ids = [i.lower() for i in ids]
    unknown = [i for i in ids if i not in SCENARIOS]
    if unknown or not ids:
        raise UnknownScenario(", ".join(unknown) or "none given")
    if reset_first:
        reset(session)

    root = get_settings().data_pack_dir / "scenarios"
    steps: list[dict[str, Any]] = []
    for scenario_id in ids:
        scenario = SCENARIOS[scenario_id]
        for step in scenario.steps:
            steps.append({"scenario": scenario_id, **step(session, root / scenario.folder)})
    session.commit()

    label = "+".join(ids)
    ranking = current_ranking(session, trigger=f"scenario:{label}")
    watch = list(dict.fromkeys(d for i in ids for d in SCENARIOS[i].watch))
    log.info("scenario.replayed", scenarios=label, reset=reset_first, as_of=str(ranking["as_of"]))
    return {
        "scenarios": ids,
        "reset_first": reset_first,
        "as_of": ranking["as_of"],
        "ranker": ranking["ranker"],
        "snapshot_id": ranking["snapshot_id"],
        "global_ingest_status": ranking["global_ingest_status"],
        "expected_behaviour": {i: SCENARIOS[i].expected for i in ids},
        "steps": steps,
        "watch": _watch_rows(ranking, watch),
        "top": _watch_rows(ranking, [i["dma_id"] for i in ranking["items"][:3]]),
    }
