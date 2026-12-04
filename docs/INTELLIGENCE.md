# Intelligence roles and fusion

Four roles feed one fusion and ranking outcome. A fifth produces explanations. All parameters live in one versioned file, `backend/app/intelligence/policy.py`. They are design choices tied to signatures stated in the data pack README or to variation measured in the starter rows. They are not learned: 17 metric rows cannot support that.

## Role 1: temporal / NRW anomaly

Measures each DMA against its own baseline (median of 28 days, ending 3 days before the evaluated day so a developing leak stays out of its own baseline).

- **Mass balance:** apparent loss is inflow minus consumption. Extra inflow splits exactly into extra demand plus extra loss.
- **Loss strength:** half from night-flow uplift (full at +15%), half from excess apparent loss (full at 5% of baseline inflow).
- **Signature rules** from the README: leak (night flow up, apparent loss widens), billing artifact (consumption jumps alone, apparent loss negative), demand surge (consumption and inflow rise together, night flow flat), and the combination of leak and demand.
- **CUSUM** on standardised night flow accumulates small daily rises into an early `emerging_drift` warning. It restarts after a repair.
- **Isolation Forest** over scale-free features pooled across DMAs. It never names a leak. Its one job is to flag days that are unusual in a way no rule describes, as `unusual_pattern_unclassified`.

## Role 2: hydraulic and asset stress

The data pack has no pressure time series, only events with a severity label. The role scores event severity and recency, open work-order age by type, and feed freshness. A DMA with no sensor is its own state, distinct from a stale feed. The work-order type `illegal_connection_review` carries no weight and is never presented as a finding.

## Role 3: citizen reports (Bangla, English, Banglish)

1. Normalise (NFC, Bangla digits, punctuation) and detect the language; the supplied label is stored but not trusted.
2. Tag the symptom from a trilingual lexicon, with fuzzy matching for Banglish spelling.
3. Resolve the DMA: hint, landmark, alias in the text, coordinates, then a misspelt landmark only if every close alias agrees and the numbers match. An ambiguous place ("Mirpur") goes to review with its candidates; nothing is guessed.
4. Deduplicate in three levels: the explicit `duplicate_of` link, near-identical text, and same symptom in the same DMA within an hour. The third level is what joins a Bangla report to its English copy, which share almost no characters.
5. Count independent signals, weighted by channel reliability and symptom clarity.

## Role 4: impact and crew constraints

Impact combines the loss estimate, critical sites, population and SLA urgency. Priority is `100 × risk × (0.5 + 0.5 × impact)`: impact can double a priority but cannot create one without risk. Free crew slots are matched to the queue as an assignment problem. The result is a suggestion; an item that needs review gets none.

## Fusion policy

```
risk       = logistic(−1.5 + 3.0·temporal + 1.5·hydraulic + 1.5·citizen)
confidence = min(0.50·q_temporal + 0.25·q_hydraulic + 0.25·q_citizen, every ceiling in force)
```

| Ceiling | Value | Applies when |
|---|---|---|
| Global | 0.90 | Always: baselines are mostly generated |
| Degraded | 0.79 (never high) | Stale readings or feed, fewer than 3 real days of history, a role unavailable |
| Unsafe | 0.54 (always low) | Sources in conflict, sensor offline, fallback ranker, ingest down |

Bands: high from 0.80, medium from 0.55, low below. `review_required` is set when the band is low, a conflict rule fired, a role is unavailable, report locations are mostly unresolved, or the pattern is not recognised.

| Conflict rule | Condition | Effect |
|---|---|---|
| `C1_reports_vs_flat_metrics` | Strong reports, flat and fresh flow readings | Report-driven suspicion, verification first, hydraulic confidence halved, review |
| `C2_artifact_vs_night_flow` | Billing flag together with a loss pattern | Both shown, review |
| `C3_pressure_vs_flat_flow` | Significant pressure event, flat flow | Review |
| `C4_closed_but_still_high` | Leak work order closed, loss pattern persists | Review |

Stale data lowers confidence and leaves risk at its last known value. That is the "rank frozen" behaviour in the brief's example.

## Invariants (property-tested)

1. Reports alone never push risk above 0.50.
2. Nothing with a stale or offline feed, a conflict, a missing role or the fallback ranker is ever high confidence.
3. A billing artifact never raises risk.
4. Duplicate reports never add evidence.
5. Losing a role never raises confidence, with one exception a property test found: a conflict needs two roles to be seen, so losing one hides it. The item is then still never high and always reviewed.
6. Same inputs and policy version give the same output.
7. `ground_truth_tag` cannot reach the scoring path.

## Explanations

Templates filled only from the fused item, in English, Bangla and Banglish. A test checks that no number appears in any explanation that is not in the item's evidence, and another that no wording accuses anyone.

## Evidence

| Question | Where | Result |
|---|---|---|
| Do the rules read the organizers' examples as intended? | [evaluation/OFFLINE_VALIDATION.md](evaluation/OFFLINE_VALIDATION.md) | 10 of 10 labelled rows agree |
| What does each part of the temporal role add? | [evaluation/ROLE_ABLATION.md](evaluation/ROLE_ABLATION.md), studies 1 and 2 | A single anomaly score calls 44% of demand surges a leak; the full role 0.3% |
| Do results depend on the random baseline? | Study 3 | All 8 tagged rows keep their label across 200 draws |
| What does each deduplication level do? | Study 4 | 10 reports become 10, 6, 6, then 4 signals |
| Does every role affect the rank? | Study 5 | Yes; without the citizen role the top two swap |
| Is the safety behaviour deliberate? | Study 6 | Without the conflict rule, scenario B reads as a trusted, quiet DMA |

The synthetic events in studies 1 and 2 follow the README's own signatures. They show how well each variant separates those signatures, not accuracy on a real network.
