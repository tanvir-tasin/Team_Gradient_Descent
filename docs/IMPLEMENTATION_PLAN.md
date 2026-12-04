# Implementation plan: Water Loss & Leak Prioritization Command Platform

NSUCEC NeuraHack 2026 Final. Backend first (Python, FastAPI, PostgreSQL, Docker Compose). Frontend design and tooling are decided later; this plan fixes the API contract the frontend will consume.

Every number in this plan marked **verified** was measured on 2026-12-04 against the files in `Data_Pack/`, against PyPI and Docker Hub, or by a scoring prototype run on the real data. Everything marked **policy parameter** is a design choice that lives in one versioned policy file and is protected by tests.

---

## 1. The goal, and how the points are won

The brief closes with one sentence: *help a coordinator choose the next crew safely, with evidence, while the system is still running.* Each phrase is a requirement:

| Phrase | What it demands |
|---|---|
| choose the next crew | A ranked queue that respects crew limits. Only one night crew with two job slots is available. |
| safely | Never high confidence on stale, missing or conflicting data. Never an automatic dispatch, billing change or valve action. |
| with evidence | Every factor in the rank is visible and traces to a stored reading. |
| while the system is still running | Deployed, observable, and still serving a queue when a feed, a role, the model service or the database fails. |

Rubric weights and what a judge will literally check:

| Dimension | Weight | Judge checks | Where this plan earns it |
|---|---|---|---|
| Intelligence and fusion | 25 | At least 3 distinct roles that all affect rank; conflict handling; `confidence` or `review_required` | Sections 7, 8; ablation test proves each role changes the rank |
| Operator app and case workflow | 20 | Queue with visible factors; evidence; assign → act → resolve/escalate with audit | Sections 9, 10, 13 (API now, UI later) |
| Data ingest and scenarios | 15 | 2+ source types; schema validation; rejected rows logged; B and C replay correctly; extended history labelled | Sections 5, 6, 11 |
| Resilience and safe behavior | 15 | Per-DMA degraded mode; fallback ranker; human review, no auto-dispatch; safe wording | Sections 8, 12 |
| Deployment, observability, load test | 15 | Reproducible launch; health, logs or metrics; latency and errors reported | Sections 14, 15, 16 |
| Documentation | 10 | Problem understanding, architecture, data flow, assumptions, limitations, setup | Section 18 |

Only 25 points are for models. The live demo is scenario B or C, chosen by the judge, so those two scenarios are built and tested before anything optional.

---

## 2. Verified facts this plan rests on

### Data pack

| Fact | Consequence |
|---|---|
| 17 metric rows: 4 days for 3 DMAs, 1 day for the other 5. 5 baseline reports. | Nothing can be trained on this. Roles are statistical and rule-based, measured against a generated per-DMA baseline. |
| Data is dated 2025-11-28 to 2025-12-03. | All ages and staleness use a **replay clock**, never wall-clock time. |
| `inflow_kl` is not in the schema's `required` list. `holdout_injection.csv` carries only night flow. | Ingest and the temporal role must work without inflow, at lower quality. |
| Only 3 pressure sensors exist (GUL-014, MDP-007, DHN-003). | 5 of 8 DMAs have no pressure coverage. "No sensor" is a separate state from "stale". |
| There is no pressure time series, only 3 events with a severity label. | "Pressure vs demand" regression is not possible. The hydraulic role uses event severity, recency, work-order age and feed status. |
| `jsonschema` accepts `not-a-timestamp` for `format: date-time` unless a `FormatChecker` is passed. | Validation must enable format checking. |
| Of the 6 rows in `invalid_ingest.csv`, the schema alone rejects 4. An unknown DMA passes it, and so does an empty `dma_id` unless empty cells are treated as missing. | A referential check against `dma_master` is required as a second layer. |
| Character n-gram TF-IDF cosine between `RPT-B-0001` (Bangla) and its flagged duplicate `RPT-B-0003` (English) is **0.06**. | Text similarity alone cannot deduplicate across languages. A language-independent grouping step is required. |
| Bangla text is NFC throughout. Reports and gazetteer use the same encoding of ড়. Both বেড়িবাঁধ and বেড়িবাধ are in the aliases. | NFC normalization plus digit mapping is enough. No external Bangla normalizer is needed. |
| `RPT-1010` and `RPT-1020` are Banglish labelled `en`. `RPT-1003` is Bangla labelled `mixed`. | The `language` column is stored but not trusted. Language is detected. |
| Bare "Mirpur" matches no alias exactly but is a prefix of aliases for two DMAs. | Location matching needs partial-token candidate search so that ambiguity is detected and sent to review. |
| `parent_dma_id` is empty for all 8 DMAs. Polygons exist for 2 of 8. | The asset graph uses `zone_code` adjacency. The map falls back to centroids. |
| Starter data shows no weekday effect (DHN-003 consumption 380.2 to 382.5 from Friday to Monday). Day-to-day night-flow variation is about 0.7%. | The baseline generator adds noise at the observed level and no weekly pattern. |
| The brief's example card says GUL-014 is "+18% vs 28d baseline" with "WO-8831 open 13d". | The prototype reproduces both: +18.3% and 13.3 days. |

### Environment (this machine)

| Fact | Consequence |
|---|---|
| Python 3.12.2. `numpy 2.5.5` and `scipy 1.18.1` require Python 3.12 or newer. | Base image is `python:3.12-slim`. The Python 3.11 in the supplied plan cannot install the current numpy. |
| All backend dependencies in `backend/requirements-dev.txt` are installed in `.venv` and pass `pip check`. | Development can start now. |
| Docker CLI 29.10.1 and Compose v5.8.1 are installed (rootless, in `~/bin`). The daemon does not start: Ubuntu 24.04 AppArmor blocks it until a profile is added with `sudo`. | One `sudo` step is needed from the machine owner. Until then, CI is the only place Compose runs. |
| The git remote is on GitHub. | CI/CD uses GitHub Actions and GHCR. |
| 16 cores, 15 GB RAM. | Recorded in the load-test report. |

---

## 3. Verdict on the supplied plan

The supplied plan covers the right features. It is weak where it relies on assumptions about the data and the tools.

| Item in the supplied plan | Verdict | Change |
|---|---|---|
| Python 3.11 | Wrong | 3.12. Current numpy and scipy do not support 3.11. |
| SQLite with WAL | Replace | PostgreSQL 18. Concurrent ingest under load, row locks for case transitions, JSONB for evidence, and a real database outage to demonstrate. |
| TF-IDF cosine for deduplication | Insufficient | Three levels (section 7.3). Measured 0.06 on a flagged cross-language duplicate. |
| "Strict schema validation" | Incomplete | Schema with format checking, then type coercion, then referential checks. Schema alone misses 2 of 6 invalid rows. |
| Invalid ingest rejects "invalid timestamps or unknown DMA IDs" | Incomplete | The file has 6 different failures. All 6 are rejected with a reason code. |
| Isolation Forest as a headline detector | Demote | It would learn the noise of our own generator. Kept as a corroborating vote only. |
| "Model service down" as a toggle | Strengthen | Scoring runs in its own container, so `docker compose stop intelligence` is a real failure. The toggle stays as a backup. |
| Custom asyncio load script | Replace | Locust: standard tool, HTML and CSV report. |
| Confidence "cap or lower" | Unspecified | Exact formula, ladder of caps, and tested invariants (section 8). |
| 4 roles + explainer + fusion | Keep | The explainer is not a scoring role. An ablation test proves the three signal roles and the impact role each change the rank. |
| Scenario replay with B+C | Keep | Add a replay clock and exact expected outputs. |
| Grafana provisioning, Prometheus | Keep | Add alert rules and component health. |
| `is_synthetic` marker | Keep | Stored as a column, not as a flag token, because the schema's flag enum is closed. |
| Not present: authentication, role permissions, secrets handling | Add | Section 14. |
| Not present: CI/CD | Add | Section 17. |
| Not present: replay clock, "no sensor" state, rank freeze, inflow-optional path | Add | Sections 5, 7, 8. |
| Not present: database failure behaviour, all five resilience rows | Add | Section 12. |
| Not present: rainfall context, asset graph, Banglish alert | Add | Section 19, optional tier. |
| Frontend in the same pass | Defer | Per instruction. The API contract is fixed here; the UI still carries 20 points and needs reserved time. |
| "Scores 100/100" | Drop | Not a plan item. |

---

## 4. Architecture

```mermaid
flowchart LR
  subgraph Sources
    S1[samples CSV / GeoJSON]
    S2[scenario bundles A–E]
    S3[API uploads]
  end
  subgraph api[api container · FastAPI]
    ING[Ingest: parse → schema → referential → reject log]
    ORC[Orchestrator + replay clock]
    FB[Fallback ranker]
    CASE[Cases + audit]
    Q[Priorities API + snapshot cache]
  end
  subgraph intel[intelligence container · FastAPI, stateless]
    R1[Role 1 Temporal / NRW]
    R2[Role 2 Hydraulic / stress]
    R3[Role 3 Citizen reports]
    FU[Fusion policy: risk, confidence, conflicts]
    R4[Role 4 Impact + crew constraints]
    EX[Explainer EN / BN / Banglish]
  end
  DB[(PostgreSQL 18)]
  PR[Prometheus] --> GR[Grafana]
  UI[Operator UI · later]

  S1 & S2 & S3 --> ING --> DB
  ING --> ORC -->|ScoringRequest| R1 & R2 & R3 --> FU --> R4 --> EX -->|ScoringResponse| ORC
  ORC -->|service down or timeout| FB
  ORC --> DB
  Q --> UI
  CASE --> DB
  api -. /metrics .-> PR
  intel -. /metrics .-> PR
```

Decisions:

- **Two application containers from one image.** `api` owns the database, ingest, cases and the queue. `intelligence` is a stateless scoring service: it receives all inputs for one point in time and returns the scored queue. It has no database access, so every role and the fusion policy are pure functions that are unit-tested without Docker or a database.
- **Replay clock.** `system_state.as_of` is the maximum event time ingested so far, and a scenario replay can set it. After loading `samples/` it is `2025-12-01T16:14:00Z`. Every API response carries `as_of` (replay time) and `generated_at` (wall time). The UI shows UTC+6.
- **Snapshots.** Each scoring run writes a `ranking_snapshot`. The queue endpoint reads the latest snapshot through a short in-process cache that keeps the last good copy when the database is unreachable.
- **Fall-back plan if time runs short:** set `INTELLIGENCE_MODE=inprocess` and the `api` container imports the same scoring library directly. Nothing else changes.

### Compose services

| Service | Image | Published | Purpose |
|---|---|---|---|
| `db` | `postgres:18-alpine` | none | Data, audit, snapshots. 18.7 is chosen over 19.0, which is a first release. |
| `api` | built from `python:3.12-slim` | `127.0.0.1:8000` | Public API |
| `intelligence` | same image, different command | none | Scoring service |
| `prometheus` | `prom/prometheus:v3.16.0` | `127.0.0.1:9090` | Metrics and alert rules |
| `grafana` | `grafana/grafana:13.2.7` | `127.0.0.1:3001` | Provisioned dashboard |
| `frontend` | decided later | `0.0.0.0:8080` | Operator UI |
| `loadtest` (profile) | `locustio/locust:2.48.0` | none | Load test |

Launch: `make up`, which creates `.env` with random secrets if it is missing and then runs `docker compose up --build -d`. The database is migrated and `Data_Pack/samples/` is loaded on first start. `make health` confirms readiness.

---

## 5. Stack and data model

Pinned in `backend/requirements.txt` and `backend/requirements-dev.txt`; all installed and verified together on Python 3.12.

| Concern | Choice |
|---|---|
| API | FastAPI 0.165, Uvicorn 0.55, Pydantic 2.14, pydantic-settings |
| Database | PostgreSQL 18, SQLAlchemy 2.1 with psycopg 3 (synchronous sessions, connection pool), Alembic migrations |
| Numerics | numpy 2.5, pandas 3.1, scipy 1.18 (assignment solver), scikit-learn 1.9 (TF-IDF, Isolation Forest) |
| Text | Standard-library `unicodedata` and `re`, rapidfuzz 3.14 for spelling variants |
| Validation | jsonschema 4.26 with `FormatChecker`, using the organizer schemas unchanged |
| Security | PyJWT, pwdlib with Argon2, slowapi rate limits |
| Resilience | httpx with timeouts, tenacity retries, a small circuit breaker |
| Observability | prometheus-client, prometheus-fastapi-instrumentator, structlog JSON logs |
| Tests and CI | pytest, pytest-cov, Hypothesis, ruff, mypy, pip-audit, bandit, Locust |

Synchronous database sessions are deliberate: endpoints are short, the queue is served from a snapshot, and synchronous code is harder to get wrong under time pressure.

Not used, with reasons: LightGBM (no labels to learn from), statsmodels STL (the only seasonality would be one we generated), PostGIS (two rectangles; a point-in-polygon function is enough), Redis (an in-process last-good snapshot covers the cache requirement), Kubernetes (Compose was requested).

### Tables

| Table | Notes |
|---|---|
| `dma`, `dma_boundary`, `critical_site`, `crew`, `landmark`, `landmark_alias` | Master data. Aliases are split on the pipe and stored normalized. |
| `dma_metric` | Organizer fields plus `source` (`starter`, `generated`, `scenario`, `api`), `is_generated`, `ingested_at`, `batch_id`. Flags stored as an array. Original rows are never updated. |
| `validation_label` | `ground_truth_tag` is stripped at ingest and stored only here. The scoring request is built from a query that cannot see this table, and a test asserts it. |
| `sensor_feed_status` | Per sensor: `feed_status`, `last_live_at`, `reported_at`. |
| `dma_quality_overlay` | Scenario C flags with `applies_at`. No metric row is created, so last known readings keep their original timestamps. |
| `pressure_event`, `work_order`, `work_order_event` | Work-order changes are appended to `work_order_event`. |
| `citizen_report`, `report_cluster` | Raw fields plus `detected_language`, `normalized_text`, `symptom`, `resolved_dma_id`, `resolution_method`, `needs_review`, `cluster_id`, `dedup_method`. |
| `case_file`, `case_event` | State, owner, assignee, next step, version column for optimistic locking. Events are append-only and hash-chained. (`case` is an SQL reserved word.) |
| `ingest_batch`, `ingest_rejection` | File, entity, counts, and per-row reason codes with the redacted row. |
| `ranking_snapshot`, `fusion_event` | Full scored queue per run with `policy_version`, trigger and ranker used. |
| `system_state`, `fault_flag`, `app_user` | Replay clock, demo fault switches, seeded demo users. |

---

## 6. Ingest

Three validation layers, applied per row. A row that fails any layer is rejected, counted and logged; the rest of the file is still loaded.

1. **Parse and coerce.** Empty string becomes null. The literal `null` in `assignee_role` becomes null. `data_quality_flags` is split on `|` into an array. Numbers are coerced; failure gives `not_a_number`.
2. **Organizer JSON schema** with `FormatChecker`.
3. **Referential and business rules.** `dma_id` must exist in `dma_master`. `duplicate_of` and `dma_id_hint` are checked but only downgrade the row to `needs_review`, because the brief treats them as hints.

Expected result for `samples/invalid_ingest.csv` (**verified**): 6 of 6 rejected.

| Line | Reason code | Caught by |
|---|---|---|
| 2 | `minimum:metered_consumption_kl` (−50.0) | schema |
| 3 | `format:ts` (`not-a-timestamp`) | schema with format checker |
| 4 | `not_in_master:dma_id` (`DMA-XXX-999`) | referential |
| 5 | `enum:data_quality_flags` (`unknown_flag`) | schema |
| 6 | `not_a_number:metered_consumption_kl` (`abc`) | coercion |
| 7 | `required:dma_id` (empty) | schema, after empty cells are treated as missing |

Known quirks, each with its handling:

| Quirk | Handling |
|---|---|
| Flags are a string in CSV, an array in the schema | Split on pipe at parse time |
| `duplicate_of` only partly filled | Honoured where present, then deduplication levels 2 and 3 (section 7.3) |
| Mixed languages, unreliable label, missing coordinates | Detected language stored beside the label; location resolution chain; unresolved rows flagged |
| Scenario overlays with flags but no values | Stored in `dma_quality_overlay`; readings untouched |
| `assignee_role` written as `null` | Normalized to null |
| Reports without `dma_id_hint` | Gazetteer on the `landmark` field, then alias search in the text, then coordinates, then review |
| `billing_batch` raises consumption only | Detected from the signature and from the flag (section 7.1) |
| `invalid_ingest.csv` | Run through the same endpoint; never loaded at startup |

Entry points: `POST /api/v1/ingest/{entity}` (CSV or JSON), `POST /api/v1/ingest/pressure-feed-status`, `PATCH /api/v1/work-orders/{wo_id}`, and a CLI (`python -m app.cli load-samples | ingest | run-invalid | replay | reset | extend-history | validate-offline`). Uploads are size- and row-limited.

### History extension (required by the brief)

`extend_history` runs once at seed time and is deterministic.

- For each DMA, generate 28 daily rows ending the day before its earliest starter row, anchored on that row's values.
- Noise: night flow 0.7%, consumption 0.5%, apparent loss 5% (coefficients of variation taken from the starter rows). Inflow is consumption plus apparent loss. No weekday effect.
- Seed is the CRC32 of the DMA id. The README invariant "night flow below inflow / 24" is asserted for every row.
- Rows are stored with `source='generated'` and `is_generated=true`, exported to `data/generated/dma_metrics_generated.csv`, and shown as generated in the API. Starter rows are never modified.
- The generator never reads `ground_truth_tag`.

Stated assumption for the data note: the earliest observed day of each DMA is treated as normal operation.

---

## 7. Intelligence roles

Every role returns the same contract for one DMA at `as_of`:

```json
{
  "role": "temporal", "version": "1.0.0", "status": "ok | degraded | unavailable",
  "signal": 0.99,
  "quality": 1.0,
  "patterns": [{"code": "suspected_physical_loss", "strength": 0.99}],
  "evidence": [{"table": "dma_metric", "id": "…", "field": "night_flow_kl_h",
                "value": 21.5, "unit": "kL/h", "observed_at": "2025-12-01T00:00:00Z", "is_generated": false}],
  "gaps": []
}
```

`signal` is evidence for physical loss in the range −1 to +1: positive supports, negative contradicts, zero means no information. `quality` is how far the inputs can be trusted, 0 to 1. Keeping these two apart is what lets the platform say "likely leak, but I cannot trust my data right now".

### 7.1 Role 1: Temporal / NRW anomaly

Baseline for a day *t* is the median of the rows from *t*−31 to *t*−4 days. The three-day gap keeps a developing leak out of its own baseline.

Features, each relative to the DMA's own baseline: night-flow uplift, consumption change, inflow change, apparent loss (`inflow − consumption`) and its excess over baseline, robust z-scores (median and MAD), a one-sided CUSUM on standardized night flow over 7 days (k = 0.5, h = 5), and an Isolation Forest over the relative features, pooled across DMAs. The forest never names a leak: its one job is to surface days that are unusual in a way no signature rule describes.

Pattern rules follow the signatures stated in the data pack README:

| Pattern | Rule |
|---|---|
| `billing_artifact` | consumption ≥ +10%, inflow within ±2%, night flow within ±3%, apparent loss negative |
| `loss_plus_demand` | loss strength ≥ 0.25 and consumption ≥ +5% and inflow ≥ +5% |
| `suspected_physical_loss` | loss strength ≥ 0.25 |
| `demand_surge` | consumption ≥ +5%, inflow ≥ +5%, night flow within ±3% |
| `emerging_drift` | loss strength between 0.10 and 0.25, CUSUM above its limit, night flow still rising |
| `recovering` | a linked work order closed, night flow falling but still above baseline |
| `unusual_pattern_unclassified` | no rule fires, but the pooled Isolation Forest scores the day below the 1st percentile of baseline days |
| `normal` | none of the above |

Loss strength = 0.5 × min(1, night-flow uplift / 15%) + 0.5 × min(1, excess apparent loss / 5% of baseline inflow). Signal is the loss strength when it is at least 0.25, 0 between 0.10 and 0.25, and −0.5 below 0.10 (fresh, flat readings are evidence against a leak).

Loss band in kL/day is the range between two independent estimates: excess apparent loss, and excess night flow × 24. If inflow is missing only the second estimate exists and the role reports the gap.

CUSUM is reset when a linked work order closes.

Results on the tagged rows (**verified**; tags are used only to check, never to score):

| Row | Tag | Pattern returned |
|---|---|---|
| GUL-014, 11-29 / 11-30 / 12-01 | — / — / leak onset | loss from 11-29 (strength 0.26, 0.56, 0.99): detected two days before the tag |
| DHN-003, 11-30 | billing artifact | `billing_artifact` (consumption +37.0%, inflow +0.4%, apparent loss −129.3) |
| MDP-007, 11-29 | heat demand surge | `demand_surge` (consumption +7.4%, inflow +7.3%, night flow +1.4%) |
| MDP-007, 11-30 and 12-01 | leak onset | `loss_plus_demand` (consumption stayed 8.8% above baseline after the surge) |
| JTR-002, 12-02 (scenario A) | billing artifact | `billing_artifact` (consumption +37.5%, inflow +0.3%, apparent loss −150) |
| MDP-007, 12-03 (scenario D) | heat demand surge | `loss_plus_demand` |

### 7.2 Role 2: Hydraulic and asset stress

- Pressure component: event severity (low 0.3, medium 0.6, high 0.9) × recency (ongoing 1.0, ended within 24 h 0.7, within 72 h 0.4, older 0).
- Work-order component: min(1, age in days / 14) × type weight (`suspected_leak` 1.0, `pressure_survey` 0.6, `meter_audit` 0, `illegal_connection_review` 0). The last type is displayed as "connection review (category only)" and never as a finding.
- Signal = 0.6 × pressure + 0.4 × work order. A live sensor with nothing to report gives −0.3. No sensor gives no pressure information.
- The role also reports feed status and `last_live_at` per sensor for the caveat line.

### 7.3 Role 3: Citizen reports (Bangla, English, Banglish)

Pipeline per report:

1. **Normalize.** NFC, remove zero-width joiners, map Bangla digits to ASCII, lowercase Latin, strip punctuation including the danda.
2. **Detect language** from script ratio and a Banglish function-word list (`e`, `pani`, `kom`, `nai`, `matro`, `chap` …). Values: `bn`, `en`, `banglish`, `mixed`. The original label is kept.
3. **Tag the symptom** from a trilingual lexicon, with rapidfuzz for Banglish spelling variants: `no_water`, `low_pressure`, `leak_visible`, `water_quality`, `off_topic_waterlogging`, `vague`. More than one hit gives `ambiguous`.
4. **Resolve the DMA** in order: valid `dma_id_hint`; `landmark` field against the gazetteer; alias search in the text; coordinates inside a polygon or nearest centroid within a radius. Partial-token search collects every DMA an incomplete mention could mean; more than one candidate gives `needs_review` and no guess.
5. **Deduplicate** in three levels:
   - Level 1: explicit `duplicate_of`.
   - Level 2: near-identical text (character 2–4-gram TF-IDF cosine ≥ 0.9, same DMA, 30-minute window).
   - Level 3: same incident (same DMA and same symptom within the window). This is the level that joins the Bangla and English copies.
6. **Count independent signals.** Each group counts once, weighted by its most reliable channel (call centre and ward booth 1.0, app 0.8, social 0.5) and by symptom (clear 1.0, ambiguous 0.5, vague 0.3, off-topic 0). Signal = min(1, effective count / 3). The role also reports raw count, distinct count, share from social media, and the amplification ratio.

Result for scenario B (**verified**): 10 raw reports become 4 distinct signals with an effective count of 1.9; 80% came from social media.

| Group | Reports | Best channel |
|---|---|---|
| `no_water` | 0001, 0002, 0003, 0005, 0008, 0010 | social |
| `low_pressure` | 0004, 0007 | call centre |
| `ambiguous` (waterlogging or no water) | 0006 | social |
| `vague` | 0009 | social |

### 7.4 Role 4: Impact and constraint ranker

Impact = 0.35 × loss + 0.25 × critical sites + 0.15 × population + 0.25 × SLA urgency, each scaled 0 to 1 against fixed references (200 kL/day, site weights hospital 1.0 / clinic 0.8 / school 0.6 / other 0.3, 60,000 people, 168 hours).

Priority = 100 × risk × (0.5 + 0.5 × impact). Likelihood times consequence: impact can double a priority but cannot create one without risk. Ties break on SLA hours remaining, then DMA id.

Crew constraint: crews that are `available` and on shift at `as_of` are expanded into job slots (`max_jobs_per_shift`). `scipy.optimize.linear_sum_assignment` matches slots to queue items whose next step fits the crew type, with a penalty for crossing zones. The output is a **suggestion** shown beside the queue (`suggested_crew`, `slot 1 of 2`). Nothing is dispatched. Items that need review get no crew suggestion until a human clears them.

### 7.5 Role 5 (optional): Explainer

Deterministic templates, filled only from the evidence list. No number can appear that is not a stored field. Three outputs: an English decision card (Pattern, Evidence, Impact, Next step, Caveat, Signals that disagree, Alternatives considered, What a human must decide), a Bangla alert with Bangla numerals, and a Banglish alert. An LLM rewriter can sit behind a feature flag, off by default, with a validator that rejects any output containing a number absent from the evidence.

"Alternatives considered" is generated from the pattern rules that did not fire, for example: *billing artifact rejected: consumption +0.9%, apparent loss positive.*

---

## 8. Fusion and confidence

Fusion produces two separate numbers per DMA. **Risk** says how strong the evidence of physical loss is. **Confidence** says how far that assessment can be trusted. Stale data lowers confidence and leaves risk at its last known value, which is the "rank frozen" behaviour in the brief's example. A dying sensor must not make a real leak slide down the queue.

### Risk

```
z    = −1.5 + 3.0·signal_temporal + 1.5·signal_hydraulic + 1.5·signal_citizen
risk = 1 / (1 + e^−z)
```

An unavailable role contributes 0. Each term is returned in `factor_breakdown`, so the queue shows exactly what moved the rank.

### Confidence

```
q_temporal  = product of flag factors × history factor × completeness factor
              flags: ok 1.0, billing_batch 1.0, estimated 0.8, interpolated 0.8, stale 0.6
              history: 1.0 with 3+ real days before the evaluated day, else 0.8
              completeness: 0.7 when inflow is missing
q_hydraulic = live 1.0, stale 0.6, offline 0.2, no sensor 0.4
q_citizen   = share of reports in the window with a resolved DMA (1.0 when there are none)
any unavailable role → q = 0

confidence_raw = 0.50·q_temporal + 0.25·q_hydraulic + 0.25·q_citizen
confidence     = min(confidence_raw, every cap that applies)
```

| Cap | Ceiling | Why |
|---|---|---|
| Global | 0.90 | Baselines are mostly generated data |
| Any stale flag or stale feed | 0.79 | Never "high" on stale data |
| Fewer than 3 real days of history | 0.79 | Thin evidence |
| Any role unavailable | 0.79 | Part of the picture is missing |
| Unresolved conflict between sources | 0.54 | Disagreement needs a human |
| Sensor offline | 0.54 | No hydraulic observation |
| Fallback ranker active | 0.54 | No intelligence behind the rank |
| Global ingest `down` | 0.54 | |

Bands: **high** ≥ 0.80, **medium** 0.55 to 0.79, **low** below 0.55.

`review_required` is true when the band is low, a conflict rule fired, the fallback ranker produced the item, a role is unavailable, or the report locations are mostly unresolved. `review_reasons` lists the codes. An item that needs review gets no crew suggestion.

### Conflict rules

| Code | Condition | Effect |
|---|---|---|
| `C1_reports_vs_flat_metrics` | Citizen signal ≥ 0.5, temporal signal ≤ 0, temporal data fresh | Assessment `report_driven_suspicion`; next step `field_verification`; hydraulic confidence halved; conflict cap |
| `C2_artifact_vs_night_flow` | Billing signature and night flow up together | Both hypotheses shown; review |
| `C3_pressure_vs_flat_flow` | High-severity pressure event with flat flows | Next step: verify sensor; review |
| `C4_closed_but_still_high` | Work order closed as repaired, loss pattern persists | Escalation suggested; review |
| (note only) | Strong metrics, no reports | Not a conflict; underground leaks are often not reported |

### Next-step policy

| Assessment | Next step |
|---|---|
| Suspected physical loss, confidence medium or high | Acoustic survey; verify before excavation |
| Suspected physical loss, confidence low | Field verification first |
| Loss plus demand | Acoustic survey, with the demand share stated |
| Report-driven suspicion | Field verification; no excavation |
| Billing artifact | Meter and billing audit by the NRW analyst; no crew |
| Demand surge | Monitor; DMA review |
| Recovering | Monitor recovery |

Excavation is never a system recommendation. It is listed under "what a human must decide".

### Output per queue item

```json
{
  "dma_id": "DMA-GUL-014", "rank": 1, "priority_score": 78.7,
  "assessment": "suspected_physical_loss", "patterns": ["night_flow_drift", "apparent_loss_widening"],
  "risk": 0.95,
  "confidence": 0.64, "confidence_band": "medium",
  "confidence_breakdown": {"temporal": 0.48, "hydraulic": 0.60, "citizen": 1.00},
  "caps_applied": ["stale_feed"],
  "review_required": false, "review_reasons": [],
  "degraded": true, "frozen_since": "2025-12-01T14:32:00Z",
  "conflicts": [], "alternatives_considered": ["…"], "human_decisions": ["…"],
  "factor_breakdown": {"prior": -1.5, "temporal": 2.99, "hydraulic": 1.11, "citizen": 0.40,
                       "impact": {"loss": 0.29, "critical_sites": 1.0, "population": 0.70, "sla": 0.79}},
  "loss_band_kl_day": [36, 80],
  "next_step": "acoustic_survey", "suggested_crew": {"crew_id": "CREW-N1", "slot": "1 of 2"},
  "evidence": ["…"], "role_status": {"temporal": "ok", "hydraulic": "degraded", "citizen": "ok"},
  "ranker": "primary", "policy_version": "1.0.0", "as_of": "2025-12-01T18:00:00Z"
}
```

### Invariants (property-tested with Hypothesis)

1. Reports alone never push risk above 0.50.
2. No item with a stale or offline feed, a conflict, a missing role or the fallback ranker is ever in the high band.
3. A billing-artifact signature never raises risk.
4. Adding duplicate reports never raises the effective report count.
5. Removing a role never raises confidence, except that a conflict can no longer be seen once one of its two roles is gone; the item is then still never high and always reviewed.
6. Same inputs and policy version give identical output.
7. `ground_truth_tag` is unreachable from the scoring path.

### Expected outputs (**verified** by prototype, policy 1.0.0)

These become the golden test file. If an implementation change moves a number, the golden file changes in the same commit with a reason.

| State (`as_of`) | Item | Rank | Priority | Risk | Confidence | Notes |
|---|---|---|---|---|---|---|
| Baseline (12-01 16:14Z) | GUL-014 | 1 | 78.7 | 0.95 | 0.90 high | Night flow +18.3%, loss band 36–80 kL/day, work order open 13.3 days |
| | MDP-007 | 2 | 78.4 | 0.90 | 0.90 high | Night flow +55.9%, loss band 150–201 kL/day |
| | DHN-003 | 4 | 3.5 | 0.05 | 0.90 high | Normal |
| | JTR-002 and four others | 3, 5–8 | 2.4–3.9 | 0.05 | 0.75 medium | Capped: one real day of history |
| Scenario B (18:00Z) | DHN-003 | 3 | 8.5 | 0.13 | **0.54 low** | `C1`, review required, 10 raw → 4 distinct, verification first |
| | GUL-014, MDP-007 | 1, 2 | unchanged | | 0.90 high | Flood does not disturb real leaks |
| Scenario C (18:00Z) | GUL-014 | 1 | 78.7 | 0.95 | **0.64 medium** | Stale since 14:32Z, score held |
| | MDP-007 | 2 | 78.4 | 0.90 | **0.54 low** | Offline since 10:05Z, review required |
| | DHN-003 | 4 | 3.5 | 0.05 | 0.90 high | Live; unaffected |
| B + C | | | | | | Both sets of changes together |
| Scenario A (12-02) | JTR-002 | 3 | 3.9 | 0.05 | 0.75 medium | `billing_artifact`; risk does not rise; audit, no crew |
| Scenario D (12-03) | MDP-007 | 1 | 77.8 | 0.88 | 0.90 high | Inflow excess 245 kL = 88 demand + 157 loss |
| Scenario E (12-02) | GUL-014 | 2 | 25.0 | 0.36 | 0.90 high | Fell from 78.7 after closure; night flow +3.9%; reads as `recovering` |
| Citizen role down | MDP-007 / GUL-014 | 1 / 2 | 78.4 / 76.9 | | 0.75 medium | Order swaps: proves the role affects rank |

The baseline top two are 0.3 points apart: MDP-007 loses more water, GUL-014 has the older work order, the tighter SLA and a clinic. The queue must show that trade-off rather than hide it.

---

## 9. Case workflow

States: `new → assigned → acknowledged → in_progress → resolved → closed`, with `escalated` reachable from `assigned`, `acknowledged` and `in_progress`, and `closed_false_positive` (reason code required: `billing_artifact`, `demand_surge`, `duplicate_reports`, `sensor_fault`, `other`).

| Role | May do |
|---|---|
| Control room coordinator | Create from a queue item, assign, reassign, escalate, close |
| Crew / leak detection lead | Acknowledge, start, add field notes, resolve, escalate |
| NRW analyst | Annotate, validate a signal, close as false positive |

- A case stores owner, assignee role and crew, next step, status, the queue item and snapshot it came from.
- Escalate, resolve and close require a note.
- Transitions use optimistic locking; a stale version returns 409.
- `case_event` is append-only. Each event stores the hash of the previous one; `GET /cases/{id}/audit/verify` checks the chain.
- Export as JSON or CSV. CSV cells are neutralized against formula injection.
- Seed data creates one high-priority case for GUL-014 linked to WO-8831, owned by the night crew lead, so ownership is visible from the first screen.

---

## 10. API surface (`/api/v1`)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/token`, `GET /auth/me` |
| Health | `GET /healthz`, `GET /readyz`, `GET /health` (database, cache, ingest, intelligence service, each role, feeds), `GET /metrics` |
| Ingest | `POST /ingest/{entity}`, `POST /ingest/pressure-feed-status`, `PATCH /work-orders/{wo_id}`, `GET /ingest/batches`, `GET /ingest/rejections` |
| Scenarios | `POST /scenarios/{id}/replay`, `POST /scenarios/replay` (list, for B + C), `POST /scenarios/reset` |
| Queue | `GET /priorities`, `GET /priorities/{dma_id}` (full card with explanations in `en`, `bn`, `banglish`), `GET /priorities/history` |
| Context | `GET /dmas`, `GET /dmas/{id}/timeseries`, `GET /map` (GeoJSON with risk and critical sites), `GET /reports/clusters`, `GET /reports?needs_review=true`, `GET /crews/plan` |
| Cases | `POST /cases`, `GET /cases`, `GET /cases/{id}`, `POST /cases/{id}/transitions`, `POST /cases/{id}/notes`, `GET /cases/{id}/audit`, `GET /cases/{id}/audit/export`, `GET /cases/{id}/audit/verify` |
| Policy and demo | `GET /policy` (version and parameters), `GET /admin/faults`, `POST /admin/faults` (admin only, `DEMO_MODE` only) |

Every response carries `policy_version`, `as_of` and `generated_at`. FastAPI publishes the OpenAPI document, which is the contract for the frontend.

---

## 11. Scenario replay

`reset` restores the seeded baseline. Each replay ingests through the normal ingest code, moves the replay clock, and triggers one scoring run. A replay restores the baseline first unless told not to, so it gives the same result every time; several ids replay together on that one baseline.

| Scenario | Steps | Must show |
|---|---|---|
| A | Ingest the overlay for JTR-002 | `billing_artifact`, risk unchanged, routed to analyst audit |
| **B** | Ingest 10 reports and the flat DHN-003 overlay; clock to 18:00Z | Deduplication 10 → 4, `C1`, verification first, review required, low band |
| **C** | Upsert the three sensor statuses; store flag overlays for GUL-014 and MDP-007; set global ingest `degraded`; clock to 18:00Z | Readings and their timestamps unchanged; GUL-014 medium, MDP-007 low, DHN-003 unaffected; banner |
| B + C | Both in one call on the same baseline | For the tie-break |
| D | Ingest two overlay rows for MDP-007 | Multi-cause card with the 88 + 157 split |
| E | Merge `work_order_update.json` by `wo_id` keeping `assignee_role`; append the audit event; close the linked case; ingest the normalized row; rescore | Case closed in audit with owner preserved; GUL-014 falls from 78.7 to 25.0 |

Two end-to-end flows are covered: GUL-014 (detect → explain → prioritize → assign → monitor → recover through E) and DHN-003 (reports → verify → close as false positive).

---

## 12. Resilience

All five conditions in the brief are handled. The first two are the rehearsed demo.

| Condition | Behaviour | How to show it |
|---|---|---|
| Model service unavailable | `api` times out (3 s, 2 retries), opens the circuit and uses the fallback ranker: SLA, work-order priority and age, critical sites, raw report count. Every item is `review_required`, confidence capped low, `ranker: "fallback"`, banner. | `docker compose stop intelligence` |
| One role down | Each role runs in isolation with its own timeout. Fusion uses the rest, sets that role's quality to 0, caps confidence, lists the gap. | `POST /admin/faults {"role": "citizen"}` |
| Invalid ingest | Row rejected with reason code, stored redacted, counted in metrics. | `run-invalid` |
| Low confidence | Review required; no crew suggestion; no dispatch exists anywhere in the system. | Scenario B or C |
| Database or cache problem | Reads serve the last good snapshot with `stale_snapshot: true`; writes return 503 with `Retry-After`; connection attempts are retried with backoff. | `docker compose stop db` |

Safe wording is enforced by a test that scans every template and API string for a deny-list (theft, illegal, fraud, stolen and Bangla equivalents). Approved terms: suspected loss, needs verification, unusual pattern.

---

## 13. Frontend

Built: React, Vite, TypeScript, Tailwind, shadcn/ui, TanStack Query, Leaflet on OpenStreetMap, Recharts, served by nginx in its own container. See `frontend/README.md` for the routes. The original note follows.

The UI is chosen later but must cover: ranked queue with factors and badges, map (two polygons plus centroids, critical sites), inspector with the decision card in three languages, role breakdown, conflicts, case tab with audit and export, scenario and fault controls, role switcher, health and policy version, local time in UTC+6. All of it is served by section 10. The UI is 20 points and mandatory, so its time is reserved in section 20.

---

## 14. Security

| Area | Measure |
|---|---|
| Authentication | OAuth2 password flow, JWT (HS256, short expiry), Argon2 password hashes |
| Authorization | Role dependencies per endpoint: coordinator, crew lead, analyst, admin |
| Secrets | Generated into `.env` by `make up`; `.env` is git-ignored; `.env.example` holds names only; gitleaks in CI |
| Input | Pydantic models with unknown fields forbidden; organizer schemas; upload size and row limits; text length limit from the schema |
| Queries | ORM and bound parameters only |
| Abuse | Rate limits on login and ingest |
| Network | Database not published; API, Prometheus and Grafana bound to loopback; explicit CORS origin |
| Containers | Non-root user, read-only root filesystem, all capabilities dropped, `no-new-privileges`, health checks, pinned image tags |
| Privacy | Log processor masks phone numbers (ASCII and Bangla digits) and e-mail addresses, rounds coordinates, and logs report id and hash instead of report text |
| Audit | Every mutation records actor, role and request id; case events are hash-chained |
| Demo controls | Fault and reset endpoints need the admin role and `DEMO_MODE=true` |
| Supply chain | Exact version pins; pip-audit, bandit and Trivy in CI; Dependabot |

---

## 15. Observability

- **Health:** `/healthz` (process), `/readyz` (database and migrations), `/health` (per component and per role, with feed ages).
- **Logs:** JSON to stdout with `request_id`, `component`, `actor`, `policy_version`. Named events: `ingest.rejected`, `fusion.decision`, `fusion.conflict`, `scoring.fallback_activated`, `feed.degraded`, `case.transition`.
- **Metrics** (both app containers):

| Metric | Labels |
|---|---|
| HTTP duration, count, errors | handler, method, status |
| `ingest_rows_total`, `ingest_rejections_total` | entity, result / reason |
| `scoring_runs_total`, `scoring_duration_seconds` | ranker, trigger |
| `role_duration_seconds`, `role_status` | role |
| `fusion_conflicts_total`, `confidence_caps_total` | rule / cap |
| `queue_items`, `review_required_items` | band |
| `degraded_dmas`, `sensor_feed_age_seconds` | reason / sensor |
| `case_transitions_total`, `cases_open` | from, to / status |
| `intelligence_up`, `fallback_active`, `circuit_state` | |
| `report_dedup_ratio`, `reports_unresolved_total` | |

- **Grafana:** datasource and one dashboard are provisioned from files. Panels: request rate, p50/p95/p99 latency, error rate, rejections by reason, scoring duration by role, role status, degraded DMAs, queue by confidence band, conflicts by rule, case transitions, fallback state.
- **Alert rules** in Prometheus: high error rate, intelligence down, fallback active, any DMA degraded, rejection spike.

---

## 16. Testing and load test

| Layer | Content |
|---|---|
| Unit | Each role, the normalizer, language detection, symptom tagging, location resolution, generator determinism |
| Property | The seven invariants in section 8 |
| Golden | Baseline and scenarios A to E and B + C against the table in section 8 |
| Ablation | Disabling each role changes at least one score or rank |
| Ingest contract | Every sample and scenario file loads; `invalid_ingest.csv` gives the six reason codes |
| API | Auth, role permissions, case state machine, optimistic locking, audit chain, exports |
| Integration | With PostgreSQL in CI |
| Smoke | `scripts/smoke.sh`: start Compose, wait for readiness, assert the baseline top two, replay B, reset, replay C, replay B + C, stop `intelligence` and assert the fallback, stop |
| Offline validation | `validate_offline.py` reads `validation_label` and `holdout_injection.csv` (missing fields filled and flagged `estimated`), and reports a confusion table |

Role and fusion tests need neither Docker nor a database, so they run on any machine today.

**Load test.** Locust, headless, against `GET /api/v1/priorities` (primary path) and `GET /api/v1/priorities/{dma_id}`, at 10, 25 and 50 users for 60 seconds each. Output: HTML and CSV in `docs/load-test/`, summarized in `docs/LOAD_TEST_REPORT.md` with hardware, method, requests per second, p50/p95/p99 and error rate. Target, to be confirmed by the run: p95 under 200 ms and no errors at 50 users.

---

### Ablation study

The approach is evaluated by removing or replacing one part at a time and measuring what is lost. `make evaluate` reruns it and rewrites `docs/evaluation/ROLE_ABLATION.md`; tests assert the claims the documentation makes from it.

| Study | Question | Status |
|---|---|---|
| Temporal detector variants | What do mass balance, signature rules, CUSUM and the anomaly check each add over a night-flow threshold or a single anomaly score? Run on labelled synthetic events at two noise levels. | Done (phase 2) |
| Baseline seed robustness | Do the labels of the organizer-tagged rows depend on the random baseline draw? | Done (phase 2) |
| Deduplication levels | How many distinct signals does scenario B give at each level, and how many hidden `duplicate_of` links are recovered? | Done (phase 2) |
| Role ablation on the queue | How do rank and confidence change with each role removed, in the baseline and in scenarios B and C? | Done (phase 3) |
| Fusion policy ablation | What happens to scenario B without the conflict rule, and to scenario C without the confidence caps? | Done (phase 3) |

The synthetic events follow the signatures stated in the data pack README, so the first study shows how well each variant separates those signatures. It is not a measurement of accuracy on a real network, and the report says so.

### Grafana

Grafana is the visualization layer for both operations and analysis. It gets two provisioned datasources: Prometheus for service metrics, and PostgreSQL through a read-only database user for domain views (night flow against baseline per DMA, the queue with confidence bands, report bursts, case transitions, and the ablation tables).

---

## 17. CI/CD (GitHub Actions)

`ci.yml` on every push and pull request:

1. Lint and format check (ruff); type check (mypy).
2. Unit, property and golden tests with coverage.
3. Integration tests with a PostgreSQL service.
4. Security: pip-audit, bandit, gitleaks, Trivy.
5. Build the image.
6. Compose smoke test (the scripted B and C assertions on a clean runner, which is the "clean machine" check).
7. Short load test; report uploaded as an artifact.

`cd.yml` on `main` and on tags: build and push the image to GHCR tagged with the commit and the version; attach the Compose bundle to the release. A deploy job over SSH to a server is optional and needs a host and secrets.

---

## 18. Documentation deliverables

| File | Content |
|---|---|
| `README.md` | Prerequisites, `make up`, how the data pack loads, health check, demo script for B and C, demo logins |
| `docs/ARCHITECTURE.md` | The diagram in section 4, data flow, role contracts, fusion policy |
| `docs/DATA_NOTE.md` | Generator method and parameters, assumptions, quirks handled, limitations, offline validation |
| `docs/RESPONSIBLE_DESIGN.md` | Human-review boundaries, what the system never does, false positives (billing spike, demand surge, viral reports), wording policy |
| `docs/INTELLIGENCE.md` | Evidence for each role, the confidence formula, invariants, validation results |
| `docs/RESILIENCE.md` | The five conditions and how to reproduce each |
| `docs/OBSERVABILITY.md` | Metrics, log events, dashboard screenshots |
| `docs/LOAD_TEST_REPORT.md` | Method and results |
| `docs/SECURITY.md` | Section 14 as implemented |

---

## 19. Requirement traceability

Nothing in the brief is left out. "Optional tier" items are built last.

| Requirement (brief section) | Met by |
|---|---|
| Ingest 2+ source types (6) | Metrics, reports, work orders, pressure events, feed status (section 6) |
| 2+ risk pattern types with evidence (6) | Six patterns (section 7.1) plus report-driven suspicion |
| Ranked queue with explicit factors (6) | `factor_breakdown` (section 8) |
| Lower confidence or safe fallback on missing, late, conflicting data (6) | Confidence caps, conflict rules, fallback ranker |
| Case workflow assign → act → resolve/escalate (6) | Section 9 |
| Operator-facing application (6) | React UI in `frontend/`: queue (list, map, matrix), DMA record, cases, data review, overview, demo controls |
| Meaningful AI / ML / NLP / statistics / optimization (6) | Robust statistics and CUSUM, Isolation Forest vote, trilingual NLP, log-odds fusion, assignment optimization |
| Reproducible deploy, observability, resilience demo, load test (6, 11) | Sections 4, 12, 15, 16 |
| Recommended: map or ward context (6) | `GET /map` |
| Recommended: report NLP in Bangla and English (6) | Section 7.3, including Banglish |
| Recommended: Bangla / Banglish alert (6) | Section 7.5 |
| Optional: rainfall context (6) | Built: a committed, cited Open-Meteo extract shown beside the evidence; it never changes the rank |
| Optional: crew scheduling sketch (6) | `GET /crews/plan` (section 7.4) |
| Optional: asset graph (6) | Built: DMA, sensor, sites, work orders, pressure events, crews and zone neighbours on the Evidence tab; a same-zone neighbour anomaly hints at a boundary issue |
| 3+ roles feeding one fusion and ranking (7) | Sections 7, 8 |
| Fusion handles conflict and emits confidence or `review_required` (7) | Section 8 |
| Explainability: disagreement, alternatives, human decisions (8) | Sections 7.5, 8 |
| Import scenarios by CLI or API; B and C prepared; B + C together (9) | Section 11 |
| Scenario C and E specifics (9) | Sections 5, 11 |
| 2+ end-to-end flows (9) | Section 11 |
| Resilience conditions (10) | Section 12, all five |
| Hygiene: no hard-coded secrets, validated input, PII redaction (11) | Section 14 |
| CI/CD and Prometheus/Grafana recommended (11) | Sections 15, 17 |
| Load all baseline files; run invalid ingest separately; holdout (12) | Sections 6, 16 |
| Extend history, originals unchanged, generated rows marked (12) | Section 6 |
| Data note (12) | Section 18 |
| Ground-truth tag not in ranking (12) | Separate table plus invariant 7 |
| Deliverables 1 to 10 (13) | Sections 4, 7, 8, 12, 15, 16, 18 |
| Recommended: automated ingest tests, policy version in API, audit export (13) | Sections 16, 10, 9 |
| Pre-demo checklist (14) | Smoke script asserts each line that can be automated |
| Guardrails: synthetic identities, wording, no punitive automation, honest limitations (15) | Sections 12, 14, 18 |

---

## 20. Build order

Backend first. Each phase ends with a check that must pass before the next starts.

| Phase | Work | Exit check | Budget in a 7-hour final |
|---|---|---|---|
| 0 | Repository layout, settings, logging, health, Compose with `db`, `api`, `intelligence`, CI lint and test | `make up` then `/readyz` is green | 0:25 |
| 1 | Models, migration, ingest layers, rejection log, history generator, `load-samples` | Samples loaded; invalid file gives six reason codes | 0:50 |
| 2 | Roles 1 to 3 as pure functions with unit tests | Tagged-row table in 7.1 and the B grouping in 7.3 reproduced | 1:10 |
| 3 | Fusion, confidence, role 4, crew plan, explainer, snapshot, queue API | Baseline golden rows pass | 0:45 |
| 4 | Replay engine: B, C, B + C, then E, A, D; reset | All golden rows pass | 0:35 |
| 5 | Auth, role permissions, cases, audit, export | State-machine tests pass | 0:35 |
| 6 | Fallback ranker, role isolation, database degraded mode, metrics, Prometheus, Grafana, alert rules | Smoke script passes including the fallback step | 0:35 |
| 7 | Load test run and report; security pass; documentation | Report committed; CI green | 0:25 |
| 8 | Frontend against the API | Checklist in brief section 14 walked end to end | 1:20 |
| 9 | Optional tier: rainfall context, asset graph, hash-chain verify endpoint, LLM rewriter | Only if everything above is green | remainder |

With more than one person, phase 8 starts in parallel once phase 3 publishes the OpenAPI contract, and documentation is written alongside each phase.

Cut order if time runs out: optional tier first, then the Isolation Forest vote, then polish on A and D. Never cut: B and C, one complete case flow, the fallback demo, load-test numbers, the README.

---

## 21. Risks and open decisions

| Item | Status |
|---|---|
| Docker daemon on this machine | Blocked on one `sudo` step (AppArmor profile for rootless Docker, or a standard Docker Engine install). Until then Compose is verified only in CI. |
| Pre-building before the final | Not stated in the brief. If allowed, phases 0 to 7 should be finished beforehand. |
| Frontend stack | Deferred by decision. It needs at least 80 minutes. |
| Deployment target for CD | Images are published to GHCR. A server deploy needs a host. |
| Policy parameters | Weights and thresholds are design choices, not learned. The data cannot support learning them. They are versioned, documented and guarded by invariants; the data note says so plainly. |
| `sla_hours_remaining` | Treated as measured at baseline load time. Documented as an assumption. |
| Generated baseline | Z-scores depend on the generator's noise level. Percentage change against baseline is the primary evidence shown to operators. |
