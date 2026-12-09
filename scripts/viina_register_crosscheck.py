import csv
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

BASE = next(Path("triage").rglob("death_wording_attack_context_review_first.csv")).parent
REGISTER = Path("register_snapshot/fatality-ledger/incidents.json")
OUT = Path("crosscheck-output")
OUT.mkdir(exist_ok=True)

incidents = json.loads(REGISTER.read_text(encoding="utf-8"))

def norm_text(value):
    value = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode("ascii")
    value = value.lower().replace("’", "'").replace("'", "")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    return re.sub(r"\s+", " ", value)

PLACE_ALIASES = {
    "kiev": "kyiv", "odessa": "odesa", "zaporizhzhya": "zaporizhzhia",
    "kropyvnytskyy": "kropyvnytskyi", "nikolaev": "mykolaiv",
}
def norm_place(value):
    n = norm_text(value)
    return PLACE_ALIASES.get(n, n)

REGION_ALIASES = {
    "kiev city": "kyiv city", "kyiv city": "kyiv city",
    "kiev": "kyiv region", "kyiv": "kyiv region",
    "odessa": "odesa region", "odesa": "odesa region",
    "donetsk": "donetsk region", "kharkiv": "kharkiv region",
    "zaporizhzhya": "zaporizhzhia region", "zaporizhzhia": "zaporizhzhia region",
    "dnipropetrovs k": "dnipropetrovsk region", "dnipropetrovsk": "dnipropetrovsk region",
    "sumy": "sumy region", "chernihiv": "chernihiv region",
    "kherson": "kherson region", "mykolaiv": "mykolaiv region",
    "poltava": "poltava region", "vinnytsia": "vinnytsia region",
    "kirovohrad": "kirovohrad region", "zhytomyr": "zhytomyr region",
    "volyn": "volyn region", "rivne": "rivne region",
    "ternopil": "ternopil region", "lviv": "lviv region",
    "ivano frankivsk": "ivano frankivsk region", "chernivtsi": "chernivtsi region",
    "zakarpattia": "zakarpattia region", "cherkasy": "cherkasy region",
}
def norm_region(value):
    n = norm_text(value)
    return REGION_ALIASES.get(n, n)

def norm_url(value):
    value = str(value or "").strip()
    if not value:
        return ""
    p = urlsplit(value)
    host = (p.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/+$", "", p.path or "")
    return urlunsplit(("https", host, path, "", "")).lower()

def split_pipe(value):
    return [x.strip() for x in str(value or "").split(" | ") if x.strip()]

by_url = defaultdict(set)
by_date_place = defaultdict(list)
by_date_region = defaultdict(list)
for inc in incidents:
    date = str(inc.get("incident_date") or "")
    loc = inc.get("location") or {}
    settlement = norm_place(loc.get("settlement"))
    region = norm_region(loc.get("region"))
    for source in inc.get("sources") or []:
        url = norm_url(source.get("url"))
        if url:
            by_url[url].add(inc["incident_id"])
    if date and settlement:
        by_date_place[(date, settlement)].append(inc)
    if date and region:
        by_date_region[(date, region)].append(inc)

def read_rows(filename):
    with (BASE / filename).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def crosswalk(rows, filename):
    results = []
    reverse = defaultdict(lambda: {"url": set(), "date_place": set()})
    counts = Counter()
    for row in rows:
        raw_date = str(row.get("date") or "").strip()
        date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}" if len(raw_date) == 8 else raw_date
        place = norm_place(row.get("places"))
        region = norm_region(row.get("oblasts"))
        candidate_id = str(row.get("event_id_1pd") or "").strip()
        urls = [norm_url(x) for x in split_pipe(row.get("urls"))]
        url_ids = set()
        for url in urls:
            url_ids.update(by_url.get(url, set()))
        same_place = by_date_place.get((date, place), []) if date and place else []
        place_ids = {x["incident_id"] for x in same_place}
        match_class = "exact_source_url" if url_ids else (
            "same_date_and_settlement" if place_ids else "no_exact_or_date_place_match"
        )
        for iid in url_ids:
            reverse[iid]["url"].add(candidate_id)
        for iid in place_ids:
            reverse[iid]["date_place"].add(candidate_id)
        counts[match_class] += 1
        results.append({
            **row,
            "match_class": match_class,
            "exact_source_url_incident_ids": ";".join(sorted(url_ids)),
            "same_date_settlement_incident_ids": ";".join(sorted(place_ids)),
            "register_candidates_same_date_region": ";".join(sorted(
                x["incident_id"] for x in by_date_region.get((date, region), [])
            )),
        })
    with (OUT / filename).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    return counts, reverse

narrow = read_rows("death_wording_attack_context_review_first.csv")
broad = read_rows("death_wording_candidates.csv")
narrow_counts, narrow_reverse = crosswalk(narrow, "viina_first_review_crosswalk.csv")
broad_counts, broad_reverse = crosswalk(broad, "viina_broad_death_wording_crosswalk.csv")

coverage = []
for inc in incidents:
    iid = inc["incident_id"]
    n = narrow_reverse.get(iid, {"url": set(), "date_place": set()})
    b = broad_reverse.get(iid, {"url": set(), "date_place": set()})
    coverage.append({
        "incident_id": iid,
        "incident_date": inc.get("incident_date"),
        "settlement": (inc.get("location") or {}).get("settlement"),
        "region": (inc.get("location") or {}).get("region"),
        "documented_deaths": inc.get("documented_deaths"),
        "scope_classification": inc.get("scope_classification"),
        "evidence_classification": inc.get("evidence_classification"),
        "first_review_exact_url_candidate_ids": ";".join(sorted(n["url"])),
        "first_review_same_date_place_candidate_ids": ";".join(sorted(n["date_place"])),
        "broad_exact_url_candidate_ids": ";".join(sorted(b["url"])),
        "broad_same_date_place_candidate_ids": ";".join(sorted(b["date_place"])),
        "first_review_status": "exact_source_url" if n["url"] else (
            "date_place_possible_overlap" if n["date_place"] else "no_candidate_in_first_review_subset"
        ),
        "broad_status": "exact_source_url" if b["url"] else (
            "date_place_possible_overlap" if b["date_place"] else "no_candidate_in_broad_death_wording_subset"
        ),
    })
with (OUT / "register_incident_coverage.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(coverage[0].keys()))
    writer.writeheader()
    writer.writerows(coverage)

def matched_incident_count(reverse, kind):
    return sum(1 for value in reverse.values() if value[kind])

audit = {
    "register_snapshot": {
        "repository": "abdymok/40",
        "commit": "37bde8bb5bed04c2d8e2c5d703846dde92797150",
        "file": "fatality-ledger/incidents.json",
        "incident_records": len(incidents),
        "incident_date_range": [min(x["incident_date"] for x in incidents), max(x["incident_date"] for x in incidents)],
        "documented_deaths_sum": sum(int(x.get("documented_deaths") or 0) for x in incidents),
    },
    "viina_candidate_sets": {
        "first_review": {
            "rows": len(narrow), "class_counts": dict(narrow_counts),
            "register_incidents_with_exact_url_overlap": matched_incident_count(narrow_reverse, "url"),
            "register_incidents_with_date_place_overlap": matched_incident_count(narrow_reverse, "date_place"),
        },
        "broad_death_wording": {
            "rows": len(broad), "class_counts": dict(broad_counts),
            "register_incidents_with_exact_url_overlap": matched_incident_count(broad_reverse, "url"),
            "register_incidents_with_date_place_overlap": matched_incident_count(broad_reverse, "date_place"),
        },
    },
    "method": {
        "exact_source_url": "Normalized exact URL equality between VIINA source URLs and register source URLs. Strong source overlap, not independent verification.",
        "same_date_and_settlement": "Exact incident date and normalized settlement equality. Possible overlap only; distinct incidents can occur in one place on one day.",
        "date_region_context": "Same date and normalized region shown separately. Context only, not counted as a match.",
        "not_matched": "No exact URL or same-date/same-settlement match in this subset. Does not prove absence from the full VIINA data.",
        "limits": "VIINA candidates are filtered by model label and headline lexicon. One-per-day grouping can combine distinct events. No record is adjudicated, added, removed, or changed.",
    },
}
(OUT / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
(OUT / "README.md").write_text(
    "# VIINA / ukraine@war register cross-check\n\n"
    "Discovery-only crosswalk. No register records are changed or adjudicated.\n\n"
    "exact_source_url means a normalized exact URL match. same_date_and_settlement means an exact incident-date and normalized settlement match and is only a possible overlap. no_exact_or_date_place_match means neither rule matched in this candidate subset; it does not prove absence from all VIINA data. Date/region coincidences are included as context, not counted as matches.\n\n"
    "The register snapshot is pinned to commit 37bde8bb5bed04c2d8e2c5d703846dde92797150 in abdymok/40. Both the 1,066-row first-review subset and 1,321-row broad death-wording subset are cross-checked. Original URLs, VIINA group IDs, headlines and register incident IDs are retained.\n\n"
    "Caution: VIINA t_civcas_b identifies reports mentioning civilian casualties, not deaths specifically. Its one-per-day filter can group distinct events. No match class is an adjudication.\n",
    encoding="utf-8"
)
print(json.dumps(audit, ensure_ascii=False, indent=2))
