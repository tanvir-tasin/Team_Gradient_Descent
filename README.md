Live at: http://172.104.41.85/

| User | Password |
|---|---|
| admin | KUXKZRnvJfaDRzEk |
| coordinator | 6CGMNHDWmANgc2Gw |
| crew_lead | 32Ia4s3CZHqozpH2 |
| analyst | N_y8Ry1m0sdBq8Zc |
| Grafana `admin` (server only, port 3001) | qOYCevYhY9Ue_34YflCtCg |

## https://paintball-administration-minds-bookmarks.trycloudflare.com (server 50.19.157.34)

| User | Password |
|---|---|
| admin | xfOYRcXdOzTSFExx |
| coordinator | mILxnuy1ZB82mx0T |
| crew_lead | NKTs2BayvvAzh45L |
| analyst | fWboTAONO9q55vzX |
| Grafana `admin` (server only, port 3001) | xCPlmje_oOqqnhOjwAYXnA |

## Local demo machine (http://127.0.0.1:8080)

All four users: password `admin`. Grafana: `make demo-logins` prints it. Prometheus (port 9090) has no sign-in.

# Water Loss & Leak Prioritization Command Platform

Team Gradient Descent · NSUCEC NeuraHack 2026 Final

A decision-support platform for a city water utility's control room. It combines flow readings, pressure events, work orders and citizen reports into one ranked queue of what to investigate first, shows the evidence behind every rank, says how far each assessment can be trusted, and keeps working when a feed, a model or the database fails.

It recommends. It never dispatches a crew, changes billing or operates a valve. Wording stays at "suspected loss" and "needs verification".


## Run it

Prerequisites: Docker with Compose v2, `make`, `python3` and `curl`.

```bash
make up            # builds and starts everything; creates .env with random secrets on first run
make smoke         # 30 end-to-end checks against the running stack
make demo-logins   # prints the demo usernames, the Grafana login and their generated passwords
```

`make up` migrates the database, loads `Data_Pack/samples/`, extends the metric history, seeds the demo users and one demo case, and waits until every container is healthy.

| What | Where |
|---|---|
| **Operator UI** | http://127.0.0.1:8080 (sign in with a demo login). Its Overview tab shows system health and links to Grafana. |
| API and interactive docs | http://127.0.0.1:8000/docs (use **Authorize** with a demo login) |
| Health | http://127.0.0.1:8000/health |
| Grafana | http://127.0.0.1:3001 (user `admin`, password `GRAFANA_ADMIN_PASSWORD` in `.env`) |
| Prometheus | http://127.0.0.1:9090 |

## Logins and ports

Every service is published on `127.0.0.1` only.

| Service | Address | Username | Password |
|---|---|---|---|
| Operator UI | http://127.0.0.1:8080 | one of the four demo users below | see below |
| API and docs | http://127.0.0.1:8000/docs | same demo users | same |
| Grafana | http://127.0.0.1:3001 | `admin` | generated; `make demo-logins` prints it |
| Prometheus | http://127.0.0.1:9090 | none | none (no sign-in) |
| PostgreSQL | not published | | |

| Demo user | Role | Can do | Password |
|---|---|---|---|
| `coordinator` | Coordinator | Open and assign cases, upload data | generated |
| `crew_lead` | Crew lead | Acknowledge, work and resolve assigned cases | generated |
| `analyst` | Analyst | Review data and rejections, upload data | generated |
| `admin` | Admin | Everything, plus demo controls and fault switches | generated |

Passwords are created at random on the first `make up` and kept in `.env`, so each installation has its own. `make demo-logins` prints all five. On the team's own demo machine the four demo users are set to the password `admin`.

If `POSTGRES_USER`, `POSTGRES_PASSWORD` or `POSTGRES_DB` are exported in your shell, Compose uses them instead of `.env` and the API cannot connect. Unset them first.

## What it looks like

| | |
|---|---|
| ![Sign in](docs/screenshots/01-sign-in.png) | ![Queue after scenarios B and C](docs/screenshots/02-queue-scenario-b-and-c.png) |
| Sign in | Ranked queue after replaying B and C: factors on every row, confidence, review flags |
| ![Evidence](docs/screenshots/03-evidence-and-assets.png) | ![Bangla alert](docs/screenshots/04-bangla-alert.png) |
| Evidence: night flow against baseline, weather context, connected assets | The alert in Bangla (also English and Banglish) |
| ![Map](docs/screenshots/05-map.png) | ![Overview](docs/screenshots/06-overview.png) |
| Map on OpenStreetMap | Overview dashboard with live alerts |
| ![Demo controls](docs/screenshots/07-demo-controls.png) | ![Case](docs/screenshots/08-case.png) |
| Demo controls: scenario replay with its result, fault switches | A case: progress, history, verified audit trail |

### Monitoring

| | |
|---|---|
| ![Grafana operations dashboard](docs/screenshots/10-grafana-operations.png) | ![Grafana analysis dashboard](docs/screenshots/11-grafana-analysis.png) |
| Grafana, operations dashboard, after replaying B and C and the invalid-ingest sample | Grafana, water loss analysis dashboard |
| ![Prometheus targets](docs/screenshots/12-prometheus-targets.png) | ![Prometheus alert rules](docs/screenshots/13-prometheus-alerts.png) |
| Prometheus scraping the api and intelligence containers | The nine alert rules, in two groups: decision safety and platform |

More on metrics, logs and alerts is in [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md).

## Demo: scenarios B and C

**In the UI:** sign in as `admin`, open **Demo controls**, press **Replay B**, **Replay C** or **Replay B and C**, then open **Priority queue**. The fault switches and the reset are on the same page. Sign in as `coordinator`, `crew_lead` or `analyst` to see each role's view and actions.

**From the command line**, sign in as `admin` once and keep the token:

```bash
TOKEN=$(curl -s -d "username=admin&password=$(grep '^ADMIN_PASSWORD=' .env | cut -d= -f2-)" \
  http://127.0.0.1:8000/api/v1/auth/token | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')
api() { curl -s -H "Authorization: Bearer $TOKEN" "$@"; }
```

| Step | Command | What to look at |
|---|---|---|
| Baseline queue | `api http://127.0.0.1:8000/api/v1/priorities` | DMA-GUL-014 and DMA-MDP-007 lead, both high confidence, each with a suggested slot on the one free night crew |
| One decision card | `api http://127.0.0.1:8000/api/v1/priorities/DMA-GUL-014` | Evidence, alternatives considered, what a person must decide, card in English, Bangla and Banglish |
| **Scenario B** | `api -X POST http://127.0.0.1:8000/api/v1/scenarios/b/replay` | DMA-DHN-003 enters at rank 3 as report-driven suspicion: 10 reports become 4 distinct signals, low confidence, review required, verification first, no crew suggested |
| **Scenario C** | `api -X POST http://127.0.0.1:8000/api/v1/scenarios/c/replay` | DMA-GUL-014 (stale) drops to medium and keeps its rank; DMA-MDP-007 (offline) drops to low and needs review; DMA-DHN-003 (live) is untouched |
| B and C together | `api -X POST -H 'Content-Type: application/json' -d '{"ids":["b","c"]}' http://127.0.0.1:8000/api/v1/scenarios/replay` | Both sets of changes on one baseline |
| Back to baseline | `api -X POST http://127.0.0.1:8000/api/v1/scenarios/reset` | |

Each replay restores the baseline first, so it gives the same result every time. `make replay S="b c"` does the same from the command line. Scenarios A, D and E replay the same way.

## Demo: resilience

| Failure | Command | Result |
|---|---|---|
| Model service down | `make demo-intelligence-down`, read the queue, `make demo-intelligence-up` | Fallback ranker, every item marked for manual review, no crew suggested; recovers by itself in about 15 seconds |
| Database down | `make demo-db-down`, read the queue, `make demo-db-up` | Queue stays up read-only from its last copy; writes get 503 with `Retry-After` |
| One role down | `api -X POST -H 'Content-Type: application/json' -d '{"disabled_roles":["citizen"]}' http://127.0.0.1:8000/api/v1/admin/faults` | Remaining roles are fused; the gap is listed on every item |
| Invalid ingest | `make load-invalid` | All 6 rows rejected with reason codes and logged |

Details and observed results are in [docs/RESILIENCE.md](docs/RESILIENCE.md).

## Tests and evidence

```bash
make test               # unit, property and golden tests; no database needed
make test-integration   # everything, against a throwaway PostgreSQL
make load-test          # writes docs/LOAD_TEST_REPORT.md
make evaluate           # reruns the ablation study
make validate           # checks patterns against the organizers' tags
make check-dashboards   # runs every Grafana panel query
```

CI runs the tests, a clean Compose start, the smoke test and the dashboard check on every push. When CI passes on `main`, a second workflow publishes the two application images to GitHub Container Registry.

## Documentation

| Document | Content |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) · [PDF](docs/ARCHITECTURE.pdf) | Diagram, services, data flow, key decisions; the PDF is the four-page visual version |
| [docs/INTELLIGENCE.md](docs/INTELLIGENCE.md) | The roles, the fusion policy, the confidence formula, validation |
| [docs/DATA_NOTE.md](docs/DATA_NOTE.md) | How history was extended, data quirks handled, assumptions, limits |
| [docs/RESPONSIBLE_DESIGN.md](docs/RESPONSIBLE_DESIGN.md) | Human-review boundaries, false positives, wording, privacy |
| [docs/RESILIENCE.md](docs/RESILIENCE.md) | The five failure conditions and how to reproduce each |
| [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) | Health, logs, metrics, dashboards, alerts |
| [docs/SECURITY.md](docs/SECURITY.md) | Measures in place, scan results, known gaps |
| [docs/LOAD_TEST_REPORT.md](docs/LOAD_TEST_REPORT.md) | Method and results |
| [docs/evaluation/ROLE_ABLATION.md](docs/evaluation/ROLE_ABLATION.md) | Ablation study |
| [docs/evaluation/OFFLINE_VALIDATION.md](docs/evaluation/OFFLINE_VALIDATION.md) | Agreement with the organizers' labels |
| [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) | The plan this was built from, with a requirement-by-requirement table |

## Layout

```
backend/app/ingest/        validation, rejection log, history extension
backend/app/intelligence/  the four roles, fusion policy, crew plan, explanations
backend/app/scoring/       request builder, service client, fallback ranker, snapshots
backend/app/cases/         case workflow and audit trail
backend/app/scenarios/     scenario replay and reset
backend/app/evaluation/    ablation study and offline validation
frontend/                  operator UI (React, Tailwind, Leaflet on OpenStreetMap)
monitoring/                Prometheus config and alert rules, Grafana dashboards
scripts/, loadtest/        smoke test, dashboard check, load test
Data_Pack/                 organizer data, unchanged
```
