"""Case workflow: who owns an investigation, where it stands, and a tamper-evident history.

Nothing here acts on the network. A case records decisions that people made.
"""

import csv
import hashlib
import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import User
from app.core.logging_config import get_logger
from app.core.metrics import CASE_TRANSITIONS, CASES_OPEN
from app.ingest.service import get_state
from app.models import Case, CaseEvent, Crew, Dma, WorkOrder

log = get_logger("case")
OPEN_STATUSES = ("new", "assigned", "acknowledged", "in_progress", "escalated", "resolved")
CLOSED_STATUSES = ("closed", "closed_false_positive")
FALSE_POSITIVE_REASONS = (
    "billing_artifact",
    "demand_surge",
    "duplicate_reports",
    "sensor_fault",
    "other",
)
NOTE_KINDS = ("note", "field_update", "signal_validation")
GENESIS = "0" * 64
SYSTEM = User("system:work-order-sync", "Work order sync", "system")
SEED = User("system:seed", "Baseline seed", "system")


@dataclass(frozen=True)
class Action:
    from_statuses: frozenset[str]
    to_status: str
    roles: frozenset[str]
    note_required: bool = False
    needs_assignee: bool = False
    needs_reason: bool = False


def _action(frm: str, to: str, roles: str, **kwargs: bool) -> Action:
    return Action(frozenset(frm.split()), to, frozenset(roles.split()), **kwargs)


# The whole workflow in one table: assign -> act -> resolve or escalate.
ACTIONS: dict[str, Action] = {
    "assign": _action("new assigned escalated", "assigned", "coordinator", needs_assignee=True),
    "acknowledge": _action("assigned", "acknowledged", "crew_lead"),
    "start": _action("acknowledged", "in_progress", "crew_lead"),
    "resolve": _action("in_progress", "resolved", "crew_lead", note_required=True),
    "close": _action("resolved", "closed", "coordinator", note_required=True),
    "escalate": _action(
        "assigned acknowledged in_progress",
        "escalated",
        "crew_lead coordinator",
        note_required=True,
    ),
    "false_positive": _action(
        "new assigned acknowledged in_progress escalated resolved",
        "closed_false_positive",
        "analyst coordinator",
        note_required=True,
        needs_reason=True,
    ),
}


# How a case is titled from the assessment it was opened on. Wording stays at "suspected".
_TITLE = {
    "suspected_physical_loss": "Suspected physical loss",
    "loss_plus_demand": "Suspected loss with higher demand",
    "emerging_drift": "Emerging night-flow drift",
    "report_driven_suspicion": "Report-driven suspicion",
    "hydraulic_stress_unconfirmed": "Hydraulic stress to verify",
    "billing_artifact": "Billing artifact review",
    "demand_surge": "Demand surge review",
    "recovering": "Recovery check",
    "unusual_pattern_unclassified": "Unusual pattern",
}


class CaseError(Exception):
    def __init__(self, code: str, message: str, status_code: int) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def _event_hash(prev_hash: str, case_ref: str, event: CaseEvent) -> str:
    body = {
        "case_ref": case_ref,
        "seq": event.seq,
        "event_type": event.event_type,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "actor": event.actor,
        "actor_role": event.actor_role,
        "note": event.note,
        "details": event.details,
        "occurred_as_of": event.occurred_as_of.astimezone(UTC).isoformat()
        if event.occurred_as_of
        else None,
        "recorded_at": event.recorded_at.astimezone(UTC).isoformat(),
    }
    canonical = json.dumps(
        body, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str
    )
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


def _append(
    session: Session,
    case: Case,
    actor: User,
    event_type: str,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    note: str | None = None,
    details: dict[str, Any] | None = None,
) -> CaseEvent:
    last = session.scalars(
        select(CaseEvent)
        .where(CaseEvent.case_id == case.id)
        .order_by(CaseEvent.seq.desc())
        .limit(1)
    ).first()
    event = CaseEvent(
        case_id=case.id,
        seq=(last.seq + 1) if last else 1,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        actor=actor.username,
        actor_role=actor.role,
        note=note,
        details=details or {},
        occurred_as_of=get_state(session).as_of,
        recorded_at=datetime.now(UTC),
        prev_hash=last.hash if last else GENESIS,
        hash="",
    )
    event.hash = _event_hash(event.prev_hash, case.case_ref or "", event)
    session.add(event)
    case.version += 1
    session.flush()
    log.info(
        "case.transition" if to_status and to_status != from_status else "case.event",
        case_ref=case.case_ref,
        dma_id=case.dma_id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        actor=actor.username,
        actor_role=actor.role,
    )
    if to_status and to_status != from_status:
        CASE_TRANSITIONS.labels(from_status or "none", to_status).inc()
        refresh_gauges(session)
    return event


def refresh_gauges(session: Session) -> None:
    counts = dict(session.execute(select(Case.status, func.count()).group_by(Case.status)).all())
    for status in (*OPEN_STATUSES, *CLOSED_STATUSES):
        CASES_OPEN.labels(status).set(counts.get(status, 0))


def _clean_note(note: str | None) -> str | None:
    note = (note or "").strip()
    return note[:2000] or None


def _resolve_assignee(
    session: Session, assignee_role: str | None, crew_id: str | None
) -> tuple[str, str | None]:
    crew = None
    if crew_id:
        crew = session.get(Crew, crew_id)
        if crew is None:
            raise CaseError("unknown_crew", f"Crew {crew_id} does not exist.", 422)
    role = (assignee_role or (crew.assignee_role if crew else None) or "").strip()
    if not role:
        raise CaseError("assignee_required", "Say who the case is sent to: a role or a crew.", 422)
    return role[:64], crew_id


def open_case_for_dma(session: Session, dma_id: str) -> Case | None:
    return session.scalars(
        select(Case).where(Case.dma_id == dma_id, Case.status.in_(OPEN_STATUSES)).limit(1)
    ).first()


def create_case(
    session: Session,
    actor: User,
    dma_id: str,
    *,
    queue_item: dict[str, Any] | None,
    snapshot_id: int | None,
    note: str | None = None,
    assignee_role: str | None = None,
    crew_id: str | None = None,
    title: str | None = None,
    next_step: str | None = None,
    work_order_id: str | None = None,
) -> Case:
    """Open a case for a DMA, normally from its current queue item."""
    dma = session.get(Dma, dma_id)
    if dma is None:
        raise CaseError("unknown_dma", f"DMA {dma_id} does not exist.", 404)
    existing = open_case_for_dma(session, dma_id)
    if existing is not None:
        raise CaseError(
            "case_already_open", f"{existing.case_ref} is already open for {dma_id}.", 409
        )
    note = _clean_note(note)
    item = queue_item or {}
    if item.get("review_required") and not note:
        raise CaseError(
            "review_note_required",
            "This item needs human review. Add a note saying what you checked before opening a case.",
            422,
        )
    if work_order_id is None:
        linked = session.scalars(
            select(WorkOrder)
            .where(WorkOrder.dma_id == dma_id, WorkOrder.status != "closed")
            .order_by(WorkOrder.opened_at)
            .limit(1)
        ).first()
        work_order_id = linked.wo_id if linked else None

    case = Case(
        dma_id=dma_id,
        title=(title or f"{_TITLE.get(item.get('assessment', ''), 'Investigation')} in {dma.name}")[
            :200
        ],
        status="new",
        owner=actor.username,
        next_step=next_step or item.get("next_step") or "dma_review",
        work_order_id=work_order_id,
        snapshot_id=snapshot_id,
        opened_context={
            k: item.get(k)
            for k in (
                "rank",
                "priority_score",
                "assessment",
                "risk",
                "confidence",
                "confidence_band",
                "review_required",
                "review_reasons",
                "ranker",
            )
            if k in item
        },  # fmt: skip
        opened_as_of=get_state(session).as_of,
        version=0,
    )
    session.add(case)
    session.flush()
    case.case_ref = f"CASE-{case.id:04d}"
    _append(
        session, case, actor, "created", to_status="new", note=note,
        details={"snapshot_id": snapshot_id, "work_order_id": work_order_id, **case.opened_context},
    )  # fmt: skip
    if assignee_role or crew_id:
        transition(session, actor, case.id, "assign", version=case.version, assignee_role=assignee_role,
                   crew_id=crew_id, note=note, review_required=False)  # fmt: skip
    return case


def transition(
    session: Session,
    actor: User,
    case_id: int,
    action_name: str,
    *,
    version: int,
    note: str | None = None,
    assignee_role: str | None = None,
    crew_id: str | None = None,
    reason_code: str | None = None,
    review_required: bool = False,
) -> Case:
    action = ACTIONS.get(action_name)
    if action is None:
        raise CaseError(
            "unknown_action",
            f"Unknown action '{action_name}'. Use one of: {', '.join(ACTIONS)}.",
            422,
        )
    case = session.scalars(select(Case).where(Case.id == case_id).with_for_update()).first()
    if case is None:
        raise CaseError("not_found", "Case not found.", 404)
    if actor.role not in action.roles and actor.role not in ("admin", "system"):
        raise CaseError(
            "role_not_allowed",
            f"A {actor.role} may not {action_name} a case. Allowed: {', '.join(sorted(action.roles))}.",
            403,
        )
    if case.version != version:
        raise CaseError(
            "version_conflict",
            f"The case changed since you loaded it (now version {case.version}). Reload and try again.",
            409,
        )
    if case.status not in action.from_statuses:
        raise CaseError(
            "invalid_transition",
            f"Cannot {action_name} a case that is {case.status.replace('_', ' ')}.",
            409,
        )
    note = _clean_note(note)
    if action.note_required and not note:
        raise CaseError("note_required", f"A note is required to {action_name} a case.", 422)

    details: dict[str, Any] = {}
    if action.needs_assignee:
        if review_required and not note:
            raise CaseError(
                "review_note_required",
                "The queue marks this DMA for human review. Add a note saying what you checked before sending it to a crew.",
                422,
            )
        role, crew = _resolve_assignee(session, assignee_role, crew_id)
        details = {
            "assignee_role": role,
            "crew_id": crew,
            "previous_assignee_role": case.assignee_role,
        }
        case.assignee_role, case.assigned_crew_id = role, crew
    if action.needs_reason:
        if reason_code not in FALSE_POSITIVE_REASONS:
            raise CaseError(
                "reason_required", f"Give a reason code: {', '.join(FALSE_POSITIVE_REASONS)}.", 422
            )
        details["reason_code"] = reason_code
        case.closure_reason = reason_code
    if action_name == "close":
        case.closure_reason = "resolved"

    previous = case.status
    case.status = action.to_status
    event_type = "reassigned" if action_name == "assign" and previous == "assigned" else action_name
    _append(
        session,
        case,
        actor,
        event_type,
        from_status=previous,
        to_status=case.status,
        note=note,
        details=details,
    )
    return case


def add_note(session: Session, actor: User, case_id: int, note: str, kind: str = "note") -> Case:
    case = session.scalars(select(Case).where(Case.id == case_id).with_for_update()).first()
    if case is None:
        raise CaseError("not_found", "Case not found.", 404)
    text = _clean_note(note)
    if not text:
        raise CaseError("note_required", "The note is empty.", 422)
    if kind not in NOTE_KINDS:
        raise CaseError("unknown_kind", f"Kind must be one of: {', '.join(NOTE_KINDS)}.", 422)
    _append(session, case, actor, kind, from_status=case.status, to_status=case.status, note=text)
    return case


def close_for_work_order(
    session: Session, work_order: WorkOrder, changes: dict[str, Any], source: str
) -> str | None:
    """A work order was closed in the field. Close its linked case and record why.

    The case keeps its owner and assignee; the event says the closure came from the work order.
    """
    case = session.scalars(
        select(Case)
        .where(Case.work_order_id == work_order.wo_id, Case.status.in_(OPEN_STATUSES))
        .with_for_update()
    ).first()
    if case is None:
        return None
    previous = case.status
    case.status = "closed"
    case.closure_reason = work_order.resolution_code or "work_order_closed"
    _append(
        session,
        case,
        SYSTEM,
        "closed_by_work_order_update",
        from_status=previous,
        to_status="closed",
        note=work_order.notes,
        details={
            "work_order_id": work_order.wo_id,
            "resolution_code": work_order.resolution_code,
            "closed_at": work_order.closed_at.isoformat() if work_order.closed_at else None,
            "source": source,
            "owner_preserved": case.owner,
            "assignee_preserved": case.assignee_role,
            "work_order_changes": changes,
        },
    )
    return case.case_ref


def seed_demo_case(session: Session) -> Case | None:
    """One high-priority case so ownership is visible from the first screen.

    It mirrors what the starter data already says: WO-8831 on DMA-GUL-014 is with the night
    crew lead. The events are attributed to the seed, not to a person who did not act.
    """
    order = session.get(WorkOrder, "WO-8831")
    if order is None or order.status == "closed" or open_case_for_dma(session, order.dma_id):
        return None
    case = create_case(
        session,
        SEED,
        order.dma_id,
        queue_item=None,
        snapshot_id=None,
        title="Suspected physical loss in Mohammadpur Beribadh",
        next_step="acoustic_survey",
        work_order_id=order.wo_id,
        note="Seeded from the starter data: work order WO-8831 is open for this DMA.",
    )
    case.owner = "coordinator"
    transition(
        session, SEED, case.id, "assign", version=case.version, assignee_role=order.assignee_role,
        crew_id="CREW-N1" if session.get(Crew, "CREW-N1") else None,
        note="Starter data: WO-8831 is assigned to the night crew lead.",
    )  # fmt: skip
    return case


# ---- reading -----------------------------------------------------------------------------


def events_of(session: Session, case_id: int) -> list[CaseEvent]:
    return list(
        session.scalars(
            select(CaseEvent).where(CaseEvent.case_id == case_id).order_by(CaseEvent.seq)
        )
    )


def verify_chain(session: Session, case: Case) -> dict[str, Any]:
    """Recompute every hash. Any edit, deletion or reordering of events breaks the chain."""
    previous = GENESIS
    events = events_of(session, case.id)
    for event in events:
        if event.prev_hash != previous or event.hash != _event_hash(
            previous, case.case_ref or "", event
        ):
            return {"valid": False, "events": len(events), "broken_at_seq": event.seq}
        previous = event.hash
    return {"valid": True, "events": len(events), "head": previous}


def available_actions(case: Case, role: str) -> list[str]:
    return [
        name
        for name, action in ACTIONS.items()
        if case.status in action.from_statuses and (role in action.roles or role == "admin")
    ]


def case_view(case: Case, role: str | None = None) -> dict[str, Any]:
    view: dict[str, Any] = {
        "id": case.id,
        "case_ref": case.case_ref,
        "dma_id": case.dma_id,
        "title": case.title,
        "status": case.status,
        "is_open": case.status in OPEN_STATUSES,
        "owner": case.owner,
        "sent_to": case.assignee_role,
        "assigned_crew_id": case.assigned_crew_id,
        "next_step": case.next_step,
        "work_order_id": case.work_order_id,
        "closure_reason": case.closure_reason,
        "opened_context": case.opened_context,
        "snapshot_id": case.snapshot_id,
        "version": case.version,
        "opened_as_of": case.opened_as_of,
        "created_at": case.created_at,
        "updated_at": case.updated_at,
    }
    if role is not None:
        view["available_actions"] = available_actions(case, role)
    return view


def event_view(event: CaseEvent) -> dict[str, Any]:
    return {
        "seq": event.seq,
        "event_type": event.event_type,
        "from_status": event.from_status,
        "to_status": event.to_status,
        "actor": event.actor,
        "actor_role": event.actor_role,
        "note": event.note,
        "details": event.details,
        "occurred_as_of": event.occurred_as_of,
        "recorded_at": event.recorded_at,
        "prev_hash": event.prev_hash,
        "hash": event.hash,
    }


def _csv_safe(value: Any) -> str:
    """Stop a spreadsheet from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def audit_csv(case: Case, events: list[CaseEvent]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["case_ref", "seq", "occurred_as_of", "recorded_at", "event_type", "from_status", "to_status",
         "actor", "actor_role", "note", "details", "hash"]
    )  # fmt: skip
    for e in events:
        writer.writerow(
            _csv_safe(v)
            for v in (
                case.case_ref, e.seq, e.occurred_as_of.isoformat() if e.occurred_as_of else "",
                e.recorded_at.isoformat(), e.event_type, e.from_status, e.to_status, e.actor,
                e.actor_role, e.note, json.dumps(e.details, ensure_ascii=False, sort_keys=True), e.hash,
            )
        )  # fmt: skip
    return out.getvalue()
