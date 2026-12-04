#!/usr/bin/env python3
"""End-to-end check of a running stack. Uses only the standard library.

    python3 scripts/smoke.py [http://127.0.0.1:8000]

Walks the pre-demo checklist items that can be automated: baseline queue, scenarios B and C
alone and together, invalid ingest, and reset. Exits non-zero on the first failure.
"""

import json
import sys
import urllib.request
from pathlib import Path

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
ROOT = Path(__file__).resolve().parents[1]
checks = 0


def call(method: str, path: str, body: bytes | None = None, content_type: str = "application/json"):
    request = urllib.request.Request(BASE + path, data=body, method=method)  # noqa: S310
    if body is not None:
        request.add_header("Content-Type", content_type)
    with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
        return json.load(reply)


def upload(path: str, file: Path):
    boundary = "smokeboundary"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{file.name}"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode() + file.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    return call("POST", path, body, f"multipart/form-data; boundary={boundary}")


def check(label: str, actual, expected) -> None:
    global checks
    if actual != expected:
        print(f"FAIL  {label}\n      expected {expected!r}\n      got      {actual!r}")
        sys.exit(1)
    checks += 1
    print(f"ok    {label}")


def rows(body, key="items"):
    return {i["dma_id"]: i for i in body[key]}


def band(item):
    return (item["rank"], item["confidence_band"], item["review_required"])


check("stack is ready", call("GET", "/readyz")["status"], "ok")
call("POST", "/api/v1/scenarios/reset", b"")

queue = call("GET", "/api/v1/priorities")
check("baseline ranker is primary", queue["ranker"], "primary")
check("baseline top two", [i["dma_id"] for i in queue["items"][:2]], ["DMA-GUL-014", "DMA-MDP-007"])
check("ranking factors are visible", sorted(queue["items"][0]["factor_breakdown"])[:3], ["citizen", "hydraulic", "impact"])
card = call("GET", "/api/v1/priorities/DMA-GUL-014")["item"]
check("card in three languages", sorted(card["explanation"]), ["banglish", "bn", "en"])
check("two risk pattern types with evidence", len({i["assessment"] for i in queue["items"]} - {"normal"}) >= 2, True)

b = rows(call("POST", "/api/v1/scenarios/b/replay", b""), "watch")
check("B: report flood is rank 3, low confidence, review required", band(b["DMA-DHN-003"]), (3, "low", True))
check("B: verification first", b["DMA-DHN-003"]["next_step"], "field_verification")
citizen = call("GET", "/api/v1/priorities/DMA-DHN-003")["item"]["role_details"]["citizen"]
check("B: 10 reports deduplicated to 4", (citizen["raw_count"], citizen["distinct_signals"]), (10, 4))

c = rows(call("POST", "/api/v1/scenarios/c/replay", b""), "watch")
check("C: stale DMA is medium, rank held", band(c["DMA-GUL-014"]), (1, "medium", False))
check("C: offline DMA is low and needs review", band(c["DMA-MDP-007"]), (2, "low", True))
check("C: live DMA is unaffected", band(c["DMA-DHN-003"]), (4, "high", False))
check("C: last live time is shown", c["DMA-GUL-014"]["frozen_since"][:16], "2025-12-01T14:32")

bc = rows(call("POST", "/api/v1/scenarios/replay", json.dumps({"ids": ["b", "c"]}).encode()), "watch")
check(
    "B+C together on one baseline",
    {d: band(i) for d, i in bc.items()},
    {"DMA-DHN-003": (3, "low", True), "DMA-GUL-014": (1, "medium", False), "DMA-MDP-007": (2, "low", True)},
)

invalid = upload("/api/v1/ingest/dma_metrics", ROOT / "Data_Pack" / "samples" / "invalid_ingest.csv")
check("invalid ingest: all six rows rejected", (invalid["accepted"], invalid["rejected"]), (0, 6))
check("invalid ingest: rejections are logged", len(call("GET", f"/api/v1/ingest/rejections?batch_id={invalid['batch_id']}")), 6)

call("POST", "/api/v1/scenarios/reset", b"")
queue = call("GET", "/api/v1/priorities")
check("reset restores the baseline", [(i["dma_id"], i["priority_score"]) for i in queue["items"][:2]], [("DMA-GUL-014", 78.7), ("DMA-MDP-007", 78.4)])
print(f"\nAll {checks} checks passed against {BASE}.")
