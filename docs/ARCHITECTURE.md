# Architecture

## Diagram

```mermaid
flowchart LR
  subgraph Sources
    S1[Data_Pack samples]
    S2[Scenario bundles A to E]
    S3[API uploads]
  end
  subgraph api[api container]
    ING[Ingest: coerce, schema, referential, reject log]
    CLK[Replay clock and data version]
    BLD[Scoring request builder]
    FB[Fallback ranker]
    SNAP[Ranking snapshots]
    Q[Queue and card API]
    CASE[Cases and audit trail]
    AUTH[Sign-in and role checks]
  end
  subgraph intel[intelligence container, stateless]
    R1[Role 1: temporal / NRW]
    R2[Role 2: hydraulic and asset stress]
    R3[Role 3: citizen reports]
    FU[Fusion policy: risk, confidence, conflicts]
    R4[Role 4: impact and crew constraints]
    EX[Explanations: EN, BN, Banglish]
  end
  DB[(PostgreSQL)]
  PR[Prometheus + alert rules]
  GR[Grafana]
  UI[Operator UI: React in nginx]

  S1 & S2 & S3 --> ING --> DB
  ING --> CLK
  DB --> BLD -->|request| R1 & R2 & R3 --> FU --> R4 --> EX -->|response| SNAP
  BLD -->|service unreachable| FB --> SNAP
  SNAP --> DB
  SNAP --> Q --> UI
  CASE <--> DB
  AUTH --> Q & CASE & ING
  api -. metrics .-> PR
  intel -. metrics .-> PR
  PR --> GR
  DB -. read-only reporting views .-> GR
```

## Services

| Service | Image | Published on | Role |
|---|---|---|---|
| `db` | `postgres:18-alpine` | not published | Data, audit, snapshots |
| `api` | built from `python:3.12-slim` | `127.0.0.1:8000` | Ingest, queue, cases, sign-in |
| `intelligence` | same image, different command | not published | Scoring |
| `frontend` | React build served by `nginx-unprivileged` | `127.0.0.1:8080` | Operator UI; proxies `/api` to `api` |
| `prometheus` | `prom/prometheus:v3.16.0` | `127.0.0.1:9090` | Metrics, alert rules |
| `grafana` | `grafana/grafana:13.2.7` | `127.0.0.1:3001` | Dashboards |

## Data flow

1. **Ingest.** A file or request is validated row by row in three layers. Rejected rows are stored redacted with reason codes; accepted rows are stored unchanged. Each accepted change bumps a data version.
2. **Replay clock.** `as_of` is the latest event time ingested. All ages, staleness and shift checks use it, because the data pack is dated late 2025. Responses carry both `as_of` (replay time) and `generated_at` (wall time).
3. **Scoring.** On the next queue read after a change, the api builds one request holding everything needed for `as_of` and sends it to the intelligence service, which returns the scored queue. A database lock makes sure only one scoring run happens at a time.
4. **Snapshot.** The response is stored. Reads are served from the newest snapshot until the data version changes. Earlier snapshots stay for audit.
5. **Cases.** A coordinator opens a case from a queue item. Every change is appended to a hash-chained audit trail.

## Decisions and why

| Decision | Reason |
|---|---|
| Scoring in its own stateless container | A real outage can be shown by stopping it. The roles are pure functions, so they are tested without a database or Docker. |
| Two numbers, risk and confidence | A failing sensor must lower trust without pushing a real leak down the queue. |
| Fusion as one policy module with named rules | Conflict handling is inspectable and versioned, and the ablation study can switch rules off. |
| Snapshots instead of scoring per request | Reads stay fast (about 10 ms) and every past queue can be explained. |
| PostgreSQL | Concurrent ingest, row locks for case transitions, JSON storage for evidence, and a real database outage to demonstrate. |
| Rules and statistics, not trained models | The data pack has 17 metric rows. Nothing can be learned from it honestly. |
| One api process | Prometheus counters are per process; several workers would report split numbers. The load test shows one process is enough here. |
| Read-only reporting views for Grafana | Dashboards can chart domain data without access to report text, notes or accounts. |

## Delivery

`ci.yml` runs on every push: lint, type check, tests against PostgreSQL, a dependency audit, a static security check, the offline validation, a frontend build, a clean Compose start, the smoke test and the dashboard check. `cd.yml` runs when CI passes on `main` and on version tags: it builds the api and ui images and publishes them to GitHub Container Registry, tagged with the commit.

## Role contract

Every signal role returns the same shape for one DMA: `signal` (evidence for physical loss, −1 to +1), `quality` (how far the inputs can be trusted, 0 to 1), `patterns`, `evidence` (stored facts with their source), `gaps` and `details`. Fusion only ever sees this contract, which is what allows a role to fail or be removed without breaking the rest.
