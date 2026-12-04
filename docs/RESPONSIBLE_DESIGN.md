# Responsible design

## What the platform never does

- It never dispatches a crew. Crew output is a suggestion, labelled as one, and withheld from any item that needs review.
- It never changes billing or service.
- It never controls a valve or any other asset.
- It never states that anyone used water illegally. The work-order type `illegal_connection_review` is shown as a review category and carries no weight in scoring.
- It never shows high confidence on stale, missing or conflicting data. A property test enforces this.

## Where a person decides

| Decision | Who | How the platform holds the line |
|---|---|---|
| Whether to open a case | Coordinator | Cases are only created by a signed-in coordinator |
| Whether to send a crew, and which | Coordinator | The system suggests; assignment is a recorded human action |
| Acting on an item marked for review | Coordinator | A note saying what was checked is required before a case or a crew |
| Whether to excavate | Crew lead and coordinator | Excavation is never a system recommendation; it is listed under "a person decides" |
| Whether a signal was a false positive | NRW analyst | Closing as a false positive needs a reason code and a note |
| Correcting a billing batch | Billing staff | The platform only flags the artifact |

Every decision is written to an append-only audit trail with the actor, role and time. The trail is hash-chained, so a later edit is detectable.

## Known false positives and how they are treated

| Situation | Risk if mishandled | Treatment |
|---|---|---|
| Billing-cycle spike | A crew is sent to a leak that does not exist | Read as a billing artifact from its signature; risk does not rise; routed to audit |
| Heat-driven demand surge | Higher inflow mistaken for loss | Read as demand when consumption and inflow rise together with flat night flow |
| Viral or duplicated reports | A rumour outranks a real leak | Deduplicated across languages; reports alone can never push risk above 0.50; a flood with flat metrics forces review and verification first |
| Stale or offline sensor | Old readings shown as current certainty | Confidence drops per DMA; the score is held; the last live time is shown |
| Repaired leak still looking elevated | A closed job reopened needlessly | Read as recovering; drift detection restarts at the repair |

## Honest uncertainty

- Each item carries a confidence value, a band, the ceilings in force and the reasons review is required.
- Each card lists the alternatives considered and why each was supported, rejected or not excluded.
- Generated baseline rows are labelled everywhere they appear.
- When the fallback ranker is in use, a banner says so and every item is marked for manual review.

## Wording

Explanations use "suspected loss", "needs verification" and "unusual pattern". A test scans every explanation, conflict summary and decision prompt, in all three languages, for accusatory terms.

Explanations are templates filled from stored evidence. No language model writes them, and a test checks that every number in an explanation exists in the item's evidence.

## Privacy

- All identities in the demo are synthetic.
- Citizen report text is never written to logs. Logs carry the report id only.
- Rejected rows are stored with free text replaced by a length and a hash, and with coordinates rounded.
- A log processor masks phone numbers (ASCII and Bangla digits) and e-mail addresses.
- Grafana reads through a database user that can see only reporting views, which hold counts and statuses, not report text or case notes.

## Limitations to state plainly

- Thresholds are design choices on synthetic data. They show the approach; they are not calibrated for a real network.
- The evaluation uses synthetic events built from the data pack's own signatures. It measures consistency with those signatures, not real-world accuracy.
- The platform sees district-level daily readings. It cannot locate a leak; it can only say where to look first.
