import csv, json, re, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

artifact_root = Path("triage")
raw_path = next(artifact_root.rglob("civilian_casualty_candidates_2026-10-01_to_2026-12-09.csv"))
register_path = Path("register_snapshot/fatality-ledger/incidents.json")
out = Path("crosscheck-output")
out.mkdir(exist_ok=True)

with raw_path.open(encoding="utf-8-sig", newline="") as f:
    source_rows = list(csv.DictReader(f))
incidents = json.loads(register_path.read_text(encoding="utf-8"))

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

def uniq(values):
    return list(dict.fromkeys(str(x).strip() for x in values if str(x or "").strip()))

def join_values(values):
    return " | ".join(uniq(values))

# Rebuild one-per-day groups from the candidate source rows, retaining every
# distinct source URL and headline attached to each VIINA event_1pd identifier.
grouped = defaultdict(list)
for row in source_rows:
    grouped[str(row.get("event_id_1pd") or "").strip()].append(row)

death_re = re.compile(r"(загин|загиб|погиб|убит|умер|смерт|жертв|вбив|killed|died|death|dead|fatal|victim)", re.I)
attack_re = re.compile(r"(удар|обстріл|обстрел|атак|бомб|дрон|ракет|бпла|артил|shell|strike|attack|drone|missile|bomb|explosion|shelling|росі|росс|russian)", re.I)
traffic_re = re.compile(r"(дтп|аварі|авари|поезд|потяг|train|traffic accident|road accident|car crash|railway)", re.I)
crime_re = re.compile(r"(убийств|вбивств|кримін|кримин|murder|crime|brawl|fight between|knife attack)", re.I)
negation_re = re.compile(r"(не загин|не погиб|не убит|not killed|no one was killed|no deaths|death claim.*false|denied.*death)", re.I)

groups = []
for group_id, rows in grouped.items():
    texts = uniq(r.get("text") for r in rows)
    places = uniq(r.get("asciiname") for r in rows)
    regions = uniq(r.get("ADM1_NAME") for r in rows)
    urls = uniq(r.get("url") for r in rows)
    sources = uniq(r.get("source") for r in rows)
    all_text = " || ".join(texts)
    dates = uniq(r.get("date") for r in rows)
    times = uniq(r.get("time") for r in rows)
    group = {
        "event_id_1pd": group_id,
        "date": dates[0] if dates else "",
        "time_values": join_values(times),
        "places": join_values(places),
        "oblasts": join_values(regions),
        "source_count": len(sources),
        "sources": join_values(sources),
        "report_rows": len(rows),
        "unique_urls": len(urls),
        "urls": join_values(urls),
        "unique_headlines": len(texts),
        "headlines": all_text,
        "all_event_ids": join_values(uniq(r.get("event_id") for r in rows)),
        "max_t_civcas_score": max([float(r.get("label_t_civcas") or 0) for r in rows] or [0]),
        "max_t_milcas_score": max([float(r.get("label_t_milcas") or 0) for r in rows] or [0]),
        "death_wording": bool(death_re.search(all_text)),
        "attack_context": bool(attack_re.search(all_text)),
        "traffic_context": bool(traffic_re.search(all_text)),
        "crime_context": bool(crime_re.search(all_text)),
        "possible_negation": bool(negation_re.search(all_text)),
    }
    group["first_review_lexicon_flag"] = bool(
        group["death_wording"] and group["attack_context"]
        and not group["traffic_context"] and not group["crime_context"]
        and not group["possible_negation"]
    )
    groups.append(group)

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

def crosswalk(rows, filename):
    results = []
    reverse = defaultdict(lambda: {"url": set(), "date_place": set(), "region": set()})
    counts = Counter()
    for row in rows:
        raw_date = str(row.get("date") or "").strip()
        date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}" if len(raw_date) == 8 else raw_date
        places = [norm_place(x) for x in split_values(row.get("places"))]
        regions = [norm_region(x) for x in split_values(row.get("oblasts"))]
        urls = [norm_url(x) for x in split_values(row.get("urls"))]
        url_ids = set()
        for url in urls:
            url_ids.update(by_url.get(url, set()))
        place_ids = set()
        for place in places:
            place_ids.update(x["incident_id"] for x in by_date_place.get((date, place), []))
        region_ids = set()
        for region in regions:
            region_ids.update(x["incident_id"] for x in by_date_region.get((date, region), []))
        if url_ids:
            match_class = "exact_source_url"
        elif place_ids:
            match_class = "same_date_and_settlement"
        elif region_ids:
            match_class = "date_region_context_only"
        else:
            match_class = "no_exact_or_date_place_match"
        for iid in url_ids:
            reverse[iid]["url"].add(row["event_id_1pd"])
        for iid in place_ids:
            reverse[iid]["date_place"].add(row["event_id_1pd"])
        for iid in region_ids:
            reverse[iid]["region"].add(row["event_id_1pd"])
        counts[match_class] += 1
        results.append({
            **row,
            "match_class": match_class,
            "exact_source_url_incident_ids": ";".join(sorted(url_ids)),
            "same_date_settlement_incident_ids": ";".join(sorted(place_ids)),
            "date_region_context_incident_ids": ";".join(sorted(region_ids)),
        })
    with (out / filename).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    return counts, reverse

def split_values(value):
    return [x.strip() for x in str(value or "").split(" | ") if x.strip()]

all_counts, all_reverse = crosswalk(groups, "viina_all_civcas_groups_crosswalk.csv")
review_groups = [g for g in groups if g["first_review_lexicon_flag"]]
review_counts, review_reverse = crosswalk(review_groups, "viina_death_attack_review_crosswalk.csv")
death_groups = [g for g in groups if g["death_wording"]]
death_counts, death_reverse = crosswalk(death_groups, "viina_death_wording_review_crosswalk.csv")

coverage = []
for inc in incidents:
    iid = inc["incident_id"]
    a = all_reverse.get(iid, {"url": set(), "date_place": set(), "region": set()})
    r = review_reverse.get(iid, {"url": set(), "date_place": set(), "region": set()})
    d = death_reverse.get(iid, {"url": set(), "date_place": set(), "region": set()})
    coverage.append({
        "incident_id": iid,
        "incident_date": inc.get("incident_date"),
        "settlement": (inc.get("location") or {}).get("settlement"),
        "region": (inc.get("location") or {}).get("region"),
        "documented_deaths": inc.get("documented_deaths"),
        "scope_classification": inc.get("scope_classification"),
        "evidence_classification": inc.get("evidence_classification"),
        "all_civcas_exact_url_candidate_ids": ";".join(sorted(a["url"])),
        "all_civcas_same_date_place_candidate_ids": ";".join(sorted(a["date_place"])),
        "all_civcas_same_date_region_context_candidate_ids": ";".join(sorted(a["region"])),
        "death_attack_exact_url_candidate_ids": ";".join(sorted(r["url"])),
        "death_attack_same_date_place_candidate_ids": ";".join(sorted(r["date_place"])),
        "death_wording_exact_url_candidate_ids": ";".join(sorted(d["url"])),
        "death_wording_same_date_place_candidate_ids": ";".join(sorted(d["date_place"])),
        "all_civcas_status": "exact_source_url" if a["url"] else ("date_place_possible_overlap" if a["date_place"] else ("date_region_context_only" if a["region"] else "no_candidate_match")),
    })
with (out / "register_incident_coverage.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(coverage[0].keys()))
    writer.writeheader()
    writer.writerows(coverage)

def count_matched(reverse, kind):
    return sum(1 for v in reverse.values() if v[kind])

all_ids = {x["incident_id"] for x in incidents}
url_ids = {iid for iid, v in all_reverse.items() if v["url"]}
place_ids = {iid for iid, v in all_reverse.items() if v["date_place"]}
region_ids = {iid for iid, v in all_reverse.items() if v["region"]}
region_only_ids = region_ids - url_ids - place_ids
no_context_ids = all_ids - url_ids - place_ids - region_ids

audit = {
    "register_snapshot": {
        "repository": "abdymok/40",
        "commit": "37bde8bb5bed04c2d8e2c5d703846dde92797150",
        "file": "fatality-ledger/incidents.json",
        "incident_records": len(incidents),
        "incident_date_range": [min(x["incident_date"] for x in incidents), max(x["incident_date"] for x in incidents)],
        "documented_deaths_sum": sum(int(x.get("documented_deaths") or 0) for x in incidents),
    },
    "viina": {
        "source_candidate_rows": len(source_rows),
        "distinct_event_1pd_groups": len(groups),
        "all_civcas_groups": {"rows": len(groups), "match_classes": dict(all_counts),
                              "register_incidents_with_exact_url_overlap": count_matched(all_reverse, "url"),
                              "register_incidents_with_same_date_place_overlap": count_matched(all_reverse, "date_place"),
                              "register_incidents_with_date_region_context_only": len(region_only_ids),
                              "register_incidents_with_no_url_place_or_region_context": len(no_context_ids)},
        "death_wording_groups": {"rows": len(death_groups), "match_classes": dict(death_counts),
                                 "register_incidents_with_exact_url_overlap": count_matched(death_reverse, "url"),
                                 "register_incidents_with_same_date_place_overlap": count_matched(death_reverse, "date_place")},
        "death_attack_review_groups": {"rows": len(review_groups), "match_classes": dict(review_counts),
                                       "register_incidents_with_exact_url_overlap": count_matched(review_reverse, "url"),
                                       "register_incidents_with_same_date_place_overlap": count_matched(review_reverse, "date_place")},
    },
    "method": {
        "exact_source_url": "Normalized exact URL equality between VIINA source URLs and register source URLs. Strong source overlap, not independent verification.",
        "same_date_and_settlement": "Exact incident date and normalized settlement equality. Possible overlap only; distinct incidents can occur in one place on one day.",
        "date_region_context_only": "Same date and normalized region; context only and not counted as a match.",
        "no_match": "No exact URL or same-date/same-settlement match in the VIINA candidate subset. Does not prove absence from the full VIINA dataset.",
        "lexicon": "Transparent broad multilingual headline flags for death wording, attack context, traffic/crime terms and possible negation. These are triage flags, not adjudication.",
        "limits": "VIINA t_civcas_b identifies reports mentioning civilian casualties, not deaths specifically. One-per-day grouping can combine distinct events. No register record is changed."
    }
}
(out / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
(out / "README.md").write_text(
    "# VIINA / ukraine@war register cross-check\n\n"
    "Discovery-only crosswalk. No register records are changed or adjudicated.\n\n"
    "The all-candidate crosswalk covers every VIINA event_1pd group with t_civcas_b=1 in the 1 October–9 December 2026 window. Separate subsets flag death-related wording and death wording plus attack context while excluding obvious traffic/crime and possible negation wording. These lexical flags are not a casualty classification.\n\n"
    "exact_source_url means normalized exact URL equality with a register source URL. same_date_and_settlement means exact incident-date and normalized settlement equality and is only a possible overlap. date_region_context_only is context, not a match. no_exact_or_date_place_match does not prove absence from the full VIINA data.\n\n"
    "The register snapshot is pinned to commit 37bde8bb5bed04c2d8e2c5d703846dde92797150 in abdymok/40. All original candidate URLs, headlines, VIINA group IDs and register incident IDs are retained.\n\n"
    "VIINA t_civcas_b identifies reports mentioning civilian casualties, not deaths specifically. The one-per-day filter can group distinct events. No match class is an adjudication.\n",
    encoding="utf-8"
)
print(json.dumps(audit, ensure_ascii=False, indent=2))
