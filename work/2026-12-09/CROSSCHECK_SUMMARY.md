# VIINA / ukraine@war register cross-check — 9 December 2026

## Scope

- VIINA filter: `t_civcas_b == 1`, 1 October–9 December 2026.
- 4,894 source-report rows grouped into 3,601 `event_id_1pd` records.
- Register snapshot: 241 incident records, 567 documented deaths, 751 source records.
- Snapshot pinned to `abdymok/40` commit `37bde8bb5bed04c2d8e2c5d703846dde92797150`.
- Snapshot incident dates: 5 October–7 December 2026. The intended project window starts on 1 October, so 1–4 October requires separate backfill.

## Reverse coverage of the 241 register incidents

Priority match classes (mutually exclusive, using the strongest available class per register incident):

| Cross-check status | Register incidents | Existing deaths in those incidents |
|---|---:|---:|
| Exact source URL overlap | 18 | 94 |
| Report publication date + settlement possible overlap | 123 | 342 |
| Incident date + settlement possible overlap | 1 | 1 |
| Date + region context only | 83 | 108 |
| No overlap even at region level | 16 | 22 |

The death figures are existing register counts in each category. They are not new deaths and must not be added to any total. The 18 exact-URL matches occur across 25 VIINA groups.

The raw audit JSON also records non-exclusive reverse overlaps. Those figures differ from the exclusive priority classes above because one register incident can have multiple candidate overlaps. Do not mix the two sets of counts.

## Candidate-side review

- All 3,601 VIINA groups are crosswalked.
- The current broad multilingual death-wording plus attack-context heuristic flags 1,121 groups.
- 378 of those groups fall within the register date span and remain in the review queue after the current URL/date/place/region exclusions.
- The 378 are a review queue, not 378 new incidents or deaths.
- The manual source-review CSV contains 19 candidate rows. These are leads requiring reconciliation, not approved additions.

The earlier text in a local draft of this summary said “12 candidate entries.” That was stale: the current source-review CSV contains 19 rows. Use 19 as the inventory count and preserve this correction in future copies.

## Matching rules and limitations

VIINA's `date` field is the source report publication date, not necessarily the incident date. The comparison prioritizes exact normalized source URL equality, then report-publication-date plus settlement, then incident-date plus settlement. Region-level coincidences are context only.

Exact URL equality is strong source overlap, not proof of one-to-one incident identity. Date/place is only a possible overlap. VIINA's one-per-day filter can group distinct incidents sharing date, place and actor/tactic labels. Its `t_civcas_b` classifier identifies reports mentioning civilian casualties, including injuries; it does not distinguish deaths.

## No register changes

No register records were changed. Every lead requires review against original reporting and, where possible, Ukrainian primary sources. Reconcile duplicates and revised tolls before proposing additions. Keep the register as the authoritative adjudicated record.
