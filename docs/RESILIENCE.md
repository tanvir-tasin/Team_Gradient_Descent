# Resilience

All five conditions in the brief are handled. Each was run against the live Compose stack; results below are what was observed.

| Condition | Behaviour | How to reproduce |
|---|---|---|
| Model service unavailable | Fallback ranker, manual review on every item, no crew suggested | `make demo-intelligence-down` |
| One role down | Remaining roles fused, gap surfaced | Fault switch |
| Database unavailable | Read-only queue from the last copy; writes refused with 503 | `make demo-db-down` |
| Invalid ingest | Rejected with reason codes, logged | `make load-invalid` |
| Low confidence | Human review required, no crew suggested | Scenario B or C |

## Model service unavailable

The api calls the intelligence service with a 3-second timeout and one retry. On failure a circuit breaker opens for 15 seconds and the fallback ranker takes over. It uses plain arithmetic on stored fields (night-flow change, SLA, work-order priority and age, critical sites, raw report count): no models, no text analysis, no fusion.

Observed: the queue switched to `"ranker": "fallback"` with a banner; all 8 items were `review_required` at confidence 0.40 (low); no crew was suggested; `fallback_active` went to 1 and the `FallbackRankerActive` alert fired. After the service restarted, the next read after the cool-down returned the full ranking without any action.

```bash
make demo-intelligence-down     # then read /api/v1/priorities
make demo-intelligence-up       # the queue recovers within about 15 seconds
```

The same state can be forced without stopping a container: `POST /api/v1/admin/faults {"force_fallback": true}`.

## One role down

Each role runs in isolation. A role that fails or is switched off contributes nothing to risk, has quality 0, caps confidence below high, and is named on every item.

```bash
api -X POST -H 'Content-Type: application/json' -d '{"disabled_roles":["citizen"]}' http://127.0.0.1:8000/api/v1/admin/faults
api -X POST -H 'Content-Type: application/json' -d '{}' http://127.0.0.1:8000/api/v1/admin/faults   # clear
```

Observed with the citizen role off: the ranker stayed `primary`; the top two swapped (DMA-MDP-007 ahead of DMA-GUL-014); every item showed `role_status.citizen = "unavailable"`, review required and at most medium confidence; `/health` reported `degraded`.

A role that crashes is handled the same way; a test replaces a role with one that raises.

## Database unavailable

The api keeps the last ranking it read in memory. When the database cannot be reached:

- queue, card and crew-plan reads return that copy, with `stale_snapshot: true`, `read_only: true` and a banner;
- every write returns 503 with `Retry-After: 5` and a plain message; nothing is partially applied;
- `/readyz` returns 503 and `database_up` goes to 0.

Observed with the database container stopped: the queue kept answering with the banner; opening a case returned 503; the `DatabaseUnavailable` alert fired. After restart, reads returned live data again.

During an outage a request is authorised from its signed, unexpired token alone, because the user table cannot be read. See [SECURITY.md](SECURITY.md).

## Invalid ingest

Rows are validated in three layers. A bad row is rejected, stored redacted with its reason codes, counted in `ingest_rejections_total` and logged with its position only. Valid rows in the same file still load.

## Low confidence and degraded data

Handled by the fusion policy, per DMA. In scenario C the stale DMA drops to medium, the offline DMA to low with review required, and the DMA with a live sensor is untouched. An item that needs review gets no crew suggestion, and a coordinator must add a note before opening a case or assigning a crew.

## Automated checks

`make smoke` covers the role-down and fallback paths on a running stack. `backend/tests/test_resilience_integration.py` covers all of the above, including the database outage.
