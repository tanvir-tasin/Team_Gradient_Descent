# Data note

How the data pack was loaded, what was generated, and what that limits.

## What the starter data contains

17 metric rows (4 days for 3 DMAs, 1 day for the other 5), 5 citizen reports, 4 work orders, 3 pressure events, 5 critical sites, 5 crews, 8 landmarks and polygons for 2 of 8 DMAs. All of it is synthetic. Original rows are stored unchanged and are never updated.

## History extension

The brief requires a longer baseline. For each DMA, 28 daily rows are generated, ending the day before its earliest starter row.

| Aspect | Choice | Basis |
|---|---|---|
| Anchor | The DMA's earliest starter row | Assumption: that day is normal operation |
| Night-flow noise | 0.7% (coefficient of variation) | DHN-003 night flow varies by about 0.7% across its four starter days |
| Consumption noise | 0.5% | Set slightly above the roughly 0.3% seen in DHN-003 consumption, excluding its billing-batch day |
| Apparent-loss noise | 5% | Set slightly above the roughly 3.5% seen in DHN-003 apparent loss |
| Weekday effect | None | Starter rows from Friday to Monday show none |
| Inflow | Consumption plus apparent loss | Keeps apparent loss small and steady, as the README describes |
| Seed | CRC32 of the DMA id | Deterministic and reproducible |

Generated rows are marked `source = 'generated'` and `is_generated = true` in the database and the API, and are exported to `data/generated/dma_metrics_generated.csv`. The generator never reads `ground_truth_tag`. Every generated row is checked against the README rule that night flow stays below inflow / 24.

**What this means for results.** Percentage change against baseline, which operators see, depends little on the generator. Z-scores and the CUSUM depend on the chosen noise level. The ablation study re-draws the baseline 200 times and finds every tagged row keeps its label.

## Data quirks and how each is handled

| Quirk | Handling |
|---|---|
| `data_quality_flags` is a string in CSV, an array in the schema | Split on `\|` at parse time |
| `duplicate_of` set on only some duplicates | Honoured where present; text similarity and same-incident grouping find the rest |
| Mixed Bangla, English, Banglish; unreliable `language` label | Language is detected; the supplied label is stored beside it |
| Reports without `dma_id_hint` or coordinates | Landmark, alias in text, coordinates, careful fuzzy match; otherwise flagged for review |
| Scenario C overlays carry flags but no values | Stored as an overlay; readings and their timestamps are untouched |
| `assignee_role` written as the literal `null` | Normalised to null |
| A billing batch raises consumption but not inflow | Detected from the signature and the flag; read as an artifact, never a leak |
| `invalid_ingest.csv` | All 6 rows rejected with reason codes; never loaded at startup |
| `inflow_kl` is optional in the schema | Ingest and scoring work without it, at lower quality |
| `ground_truth_tag` | Moved to a separate table at ingest; unreachable from scoring |

Rejection reasons for `invalid_ingest.csv`: negative value, invalid timestamp, DMA not in the master list, unknown flag, non-numeric value, and missing DMA id.

## Extensions beyond the organizer schemas

The organizer schemas are used unchanged for validation. Added fields are stored beside them: `source`, `is_generated`, `batch_id` and `ingested_at` on metrics; `needs_review` and `review_reasons` on reports. Detected language, symptom and resolved DMA are computed at scoring time and appear in the queue item, not in the stored report.

## Map

The map view draws on an OpenStreetMap basemap (© OpenStreetMap contributors, Open Database License), fetched as tiles by the browser. No OpenStreetMap data is stored or used in scoring. The two DMA polygons come from the data pack; the other six DMAs are drawn as dashed circles around their centre points and labelled approximate, because the pack gives no boundary for them. The data pack states that its coordinates are invented, and the map says so on screen.

## Weather context

Daily rainfall and maximum temperature for Dhaka, 25 October to 5 December 2025, from the Open-Meteo Historical Weather API (https://open-meteo.com/, CC BY 4.0), retrieved 4 December 2026 and stored in `backend/app/context_data/weather_dhaka.csv`. It is shown beside a DMA's evidence so an operator can judge whether rain or heat might explain reports or demand.

It is display context only. No role, the fusion policy or the rank reads it, and a test checks that reading it changes nothing in the queue. The reason is simple: the data pack's readings are synthetic, so real weather would not line up with its events. For example, the pack tags 29 November as a heat demand surge, while the real maximum that day in Dhaka was about 29 °C.

## Asset graph

Each DMA's card can show what is attached to it: its pressure sensor, work orders, pressure events, critical sites, landmarks, crews based in its zone, and other DMAs with the same zone code. The data pack gives no pipe or parent links between DMAs (`parent_dma_id` is empty throughout), so "neighbour" means same zone code and nothing more. When a neighbour also shows an unusual pattern, the card suggests checking for a shared cause such as a boundary valve. This is a hint for the operator and does not change the rank.

## Evaluation data

The ablation study builds labelled synthetic DMA histories (normal, step leak, drifting leak, billing artifact, demand surge, leak plus demand, and an under-reading inflow meter). Their shapes follow the README's signatures. They are used only offline and never enter the operational database.

## Limitations

- Baselines are mostly generated, so no assessment exceeds 0.90 confidence, and DMAs with fewer than 3 real days are capped at medium.
- There is no pressure time series, so "pressure versus demand" analysis is not possible; the hydraulic role works from event severity and recency.
- Five of eight DMAs have no pressure sensor.
- `sla_hours_remaining` is treated as measured when the work order was loaded. It is not counted down with the replay clock.
- Thresholds and weights are design choices, not learned values. They are versioned and tested, but a real deployment would need to calibrate them on real history.
- The loss band is the range between two rough estimates. The README states that night-flow figures in this pack do not match real network ratios, so the band is indicative only.
- The landmark gazetteer is incomplete. Unmatched places go to review rather than being guessed.
