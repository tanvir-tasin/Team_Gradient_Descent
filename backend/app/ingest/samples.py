"""Loads the baseline files from Data_Pack/samples in dependency order."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging_config import get_logger
from app.ingest import service
from app.ingest.files import read_document, read_rows
from app.models import Dma

log = get_logger("ingest")

# Order matters: everything else refers to dma_master.
BASELINE_FILES = (
    ("dma_master", "dma_master.csv"),
    ("critical_sites", "critical_sites.csv"),
    ("crews", "crews.csv"),
    ("landmark_gazetteer", "landmark_gazetteer.csv"),
    ("dma_metrics", "dma_metrics.csv"),
    ("work_orders", "work_orders.csv"),
    ("pressure_events", "pressure_events.csv"),
    ("citizen_reports", "citizen_reports.csv"),
)


def is_empty(session: Session) -> bool:
    return session.scalar(select(func.count()).select_from(Dma)) == 0


def load_samples(session: Session) -> dict[str, Any]:
    """Load every baseline file, then extend the metric history. Safe to run twice."""
    samples = get_settings().data_pack_dir / "samples"
    summary: dict[str, Any] = {"batches": []}
    for entity, name in BASELINE_FILES:
        result = service.ingest_rows(
            session, entity, read_rows(samples / name), source="starter", filename=name
        )
        summary["batches"].append(result.as_dict())
    boundaries = samples / "dma_boundaries.geojson"
    if boundaries.exists():
        result = service.ingest_boundaries(
            session, read_document(boundaries), source="starter", filename=boundaries.name
        )
        summary["batches"].append(result.as_dict())
    summary["generated_rows"] = service.extend_history(session)
    state = service.get_state(session)
    summary["as_of"] = state.as_of.isoformat() if state.as_of else None
    log.info("samples.loaded", as_of=summary["as_of"], generated_rows=summary["generated_rows"])
    return summary
