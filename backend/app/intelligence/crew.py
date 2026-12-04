"""Crew-constrained planning. Produces suggestions only; nothing is ever dispatched."""

from datetime import datetime
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.intelligence.contracts import CrewIn, CrewSuggestion, QueueItem
from app.intelligence.policy import ImpactPolicy

_BLOCKED = 1e6


def plan_crews(
    items: list[QueueItem], crews: list[CrewIn], as_of: datetime, policy: ImpactPolicy
) -> dict[str, Any]:
    """Match free crew slots to queue items so that total priority served is highest.

    Solved as an assignment problem (Hungarian method): each free job slot is a row, each
    eligible queue item a column, and the cost is the negative priority plus a penalty for
    sending a crew outside its base zone.
    """
    on_shift, unavailable = [], []
    for crew in crews:
        if crew.status == "available" and crew.shift_start <= as_of <= crew.shift_end:
            on_shift.append(crew)
        else:
            reason = crew.status if crew.status != "available" else "off_shift"
            unavailable.append(
                {"crew_id": crew.crew_id, "crew_name": crew.crew_name, "reason": reason}
            )

    slots = [(crew, n + 1) for crew in on_shift for n in range(crew.max_jobs_per_shift or 1)]
    eligible = []
    for item in items:
        wanted = policy.crew_for_step.get(item.next_step)
        if not wanted or item.priority_score < policy.crew_min_priority:
            continue
        if item.review_required:
            item.crew_note = "No crew suggested: a person must review this item first."
            continue
        eligible.append((item, wanted))

    assigned: list[dict[str, Any]] = []
    matched: dict[str, tuple[CrewIn, list[QueueItem]]] = {}
    if slots and eligible:
        cost = np.full((len(slots), len(eligible)), _BLOCKED)
        for i, (crew, _) in enumerate(slots):
            for j, (item, wanted) in enumerate(eligible):
                if crew.crew_type in wanted:
                    cross = (
                        crew.base_zone_code is not None and crew.base_zone_code != item.zone_code
                    )
                    cost[i, j] = -item.priority_score + (
                        policy.crew_cross_zone_penalty if cross else 0
                    )
        for i, j in zip(*linear_sum_assignment(cost), strict=True):
            if cost[i, j] >= _BLOCKED:
                continue
            matched.setdefault(slots[i][0].crew_id, (slots[i][0], []))[1].append(eligible[j][0])
    # Within a crew, the higher priority job takes the earlier slot.
    for crew, jobs in matched.values():
        jobs.sort(key=lambda it: -it.priority_score)
        for slot, item in enumerate(jobs, start=1):
            item.suggested_crew = CrewSuggestion(
                crew_id=crew.crew_id,
                crew_name=crew.crew_name,
                crew_type=crew.crew_type,
                slot=f"{slot} of {crew.max_jobs_per_shift or 1}",
                cross_zone=crew.base_zone_code is not None
                and crew.base_zone_code != item.zone_code,
            )
            assigned.append({"crew_id": crew.crew_id, "slot": slot, "dma_id": item.dma_id})

    waiting = []
    for item, _ in eligible:
        if item.suggested_crew is None:
            item.crew_note = "No suitable crew has a free slot on this shift."
            waiting.append(item.dma_id)

    return {
        "advisory": True,
        "note": "Suggestions for the coordinator. The system does not dispatch crews.",
        "free_slots": len(slots),
        "available_crews": [
            {
                "crew_id": c.crew_id,
                "crew_name": c.crew_name,
                "crew_type": c.crew_type,
                "base_zone_code": c.base_zone_code,
                "max_jobs_per_shift": c.max_jobs_per_shift or 1,
                "shift_end": c.shift_end,
            }
            for c in on_shift
        ],
        "unavailable_crews": unavailable,
        "suggested": sorted(assigned, key=lambda a: (a["crew_id"], a["slot"])),
        "waiting_for_a_crew": waiting,
    }
