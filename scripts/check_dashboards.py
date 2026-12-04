#!/usr/bin/env python3
"""Run every panel query of the provisioned dashboards through a running Grafana.

    python3 scripts/check_dashboards.py [http://127.0.0.1:3001]

Fails if any query errors. Reports how many panels returned data, so an empty panel is visible.
"""

import base64
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:3001").rstrip("/")


def password() -> str:
    if os.environ.get("GRAFANA_ADMIN_PASSWORD"):
        return os.environ["GRAFANA_ADMIN_PASSWORD"]
    for line in (ROOT / ".env").read_text().splitlines():
        if line.startswith("GRAFANA_ADMIN_PASSWORD="):
            return line.partition("=")[2]
    sys.exit("GRAFANA_ADMIN_PASSWORD not found")


AUTH = "Basic " + base64.b64encode(f"admin:{password()}".encode()).decode()
failures = empty = total = 0
for path in sorted((ROOT / "monitoring" / "grafana" / "dashboards").glob("*.json")):
    board = json.loads(path.read_text())
    print(f"\n{board['title']}")
    for panel in board["panels"]:
        if panel["type"] == "row":
            continue
        rows = 0
        error = None
        for index, target in enumerate(panel["targets"]):
            query = {**target, "refId": chr(65 + index), "intervalMs": 5000, "maxDataPoints": 500}
            body = json.dumps(
                {"queries": [query], "from": board["time"]["from"], "to": board["time"]["to"]}
            ).encode()
            request = urllib.request.Request(  # noqa: S310
                BASE + "/api/ds/query",
                data=body,
                method="POST",
                headers={"Authorization": AUTH, "Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310
                    result = json.load(reply)["results"][query["refId"]]
            except urllib.error.HTTPError as exc:
                result = (
                    json.loads(exc.read() or b"{}")
                    .get("results", {})
                    .get(query["refId"], {"error": f"HTTP {exc.code}"})
                )
            if result.get("error"):
                error = result["error"]
                break
            for frame in result.get("frames", []):
                values = frame.get("data", {}).get("values", [])
                rows += len(values[0]) if values else 0
        total += 1
        if error:
            failures += 1
            print(f"  FAIL   {panel['title']}: {error[:160]}")
        elif rows == 0:
            empty += 1
            print(f"  empty  {panel['title']}")
        else:
            print(f"  ok     {panel['title']} ({rows} rows)")

print(f"\n{total} panels: {total - failures - empty} with data, {empty} empty, {failures} failed.")
sys.exit(1 if failures else 0)
