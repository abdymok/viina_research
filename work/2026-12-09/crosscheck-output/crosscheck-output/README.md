# VIINA / ukraine@war register cross-check

Discovery-only crosswalk. No register records are changed or adjudicated.

VIINA date is the source report publication date, not necessarily the incident date. The cross-check tests exact source URL, report-publication-date plus settlement (using the register source published_at date), and incident-date plus settlement separately. Region-level coincidences are context only.

The all-candidate crosswalk covers every VIINA event_1pd group with t_civcas_b=1 from 1 October through 9 December 2026. Separate lexical subsets flag death wording and death wording plus attack context while excluding obvious traffic/crime and possible negation terms. These are triage flags, not casualty adjudication.

The register snapshot is pinned to commit 37bde8bb5bed04c2d8e2c5d703846dde92797150 in abdymok/40. Original URLs, headlines, VIINA group IDs and register incident IDs are retained.

VIINA t_civcas_b identifies reports mentioning civilian casualties, not deaths specifically. The one-per-day filter can group distinct events. No match class is an adjudication.
