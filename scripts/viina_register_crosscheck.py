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
    "zaporizhia": "zaporizhzhia", "vinnytsya": "vinnytsia",
}
def norm_place(value):
    n = norm_text(value)
    return PLACE_ALIASES.get(n, n)

REGION_ALIASES = {
    "kiev city": "kyiv city", "kyiv city": "kyiv city",
    "kiev": "kyiv region", "kyiv": "kyiv region",
    "odessa": "odesa region", "odesa": "odesa region",
    "donetsk": "donetsk region", "kharkiv": "kharkiv region",
    "zaporizhzhya": "zaporizhzhia region", "zaporizhzhia": "zaporizhzhia region", "zaporizhia": "zaporizhzhia region",
    "dnipropetrovs k": "dnipropetrovsk region", "dnipropetrovsk": "dnipropetrovsk region",
    "sumy": "sumy region", "chernihiv": "chernihiv region",
    "kherson": "kherson region", "mykolaiv": "mykolaiv region",
    "poltava": "poltava region", "vinnytsia": "vinnytsia region", "vinnytsya": "vinnytsia region",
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


# Preserve the grouped triage tables as explicit intermediate outputs.
def write_rows(filename, rows):
    if not rows:
        return
    with (out / filename).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

write_rows("viina_grouped_candidates.csv", groups)
write_rows("viina_death_wording_candidates.csv", [g for g in groups if g["death_wording"]])
write_rows("viina_death_attack_review_first.csv", [g for g in groups if g["first_review_lexicon_flag"]])

by_url = defaultdict(set)
by_report_date_place = defaultdict(set)
by_report_date_region = defaultdict(set)
by_incident_date_place = defaultdict(set)
by_incident_date_region = defaultdict(set)
for inc in incidents:
    iid = inc["incident_id"]
    incident_date = str(inc.get("incident_date") or "")
    loc = inc.get("location") or {}
    settlement = norm_place(loc.get("settlement"))
    region = norm_region(loc.get("region"))
    if incident_date and settlement:
        by_incident_date_place[(incident_date, settlement)].add(iid)
    if incident_date and region:
        by_incident_date_region[(incident_date, region)].add(iid)
    for source in inc.get("sources") or []:
        url = norm_url(source.get("url"))
        if url:
            by_url[url].add(iid)
        published_at = str(source.get("published_at") or "")[:10]
        if published_at and settlement:
            by_report_date_place[(published_at, settlement)].add(iid)
        if published_at and region:
            by_report_date_region[(published_at, region)].add(iid)

def crosswalk(rows, filename):
    results = []
    reverse = defaultdict(lambda: {
        "url": set(), "report_place": set(), "incident_place": set(),
        "report_region": set(), "incident_region": set()
    })
    counts = Counter()
    for row in rows:
        raw_date = str(row.get("date") or "").strip()
        report_date = f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:8]}" if len(raw_date) == 8 else raw_date
        places = [norm_place(x) for x in split_values(row.get("places"))]
        regions = [norm_region(x) for x in split_values(row.get("oblasts"))]
        urls = [norm_url(x) for x in split_values(row.get("urls"))]
        url_ids = set()
        for url in urls:
            url_ids.update(by_url.get(url, set()))
        report_place_ids = set()
        incident_place_ids = set()
        report_region_ids = set()
        incident_region_ids = set()
        for place in places:
            report_place_ids.update(by_report_date_place.get((report_date, place), set()))
            incident_place_ids.update(by_incident_date_place.get((report_date, place), set()))
        for region in regions:
            report_region_ids.update(by_report_date_region.get((report_date, region), set()))
            incident_region_ids.update(by_incident_date_region.get((report_date, region), set()))
        if url_ids:
            match_class = "exact_source_url"
        elif report_place_ids:
            match_class = "same_report_date_and_settlement"
        elif incident_place_ids:
            match_class = "same_incident_date_and_settlement"
        elif report_region_ids:
            match_class = "report_date_region_context_only"
        elif incident_region_ids:
            match_class = "incident_date_region_context_only"
        else:
            match_class = "no_exact_or_date_place_match"
        for iid in url_ids:
            reverse[iid]["url"].add(row["event_id_1pd"])
        for iid in report_place_ids:
            reverse[iid]["report_place"].add(row["event_id_1pd"])
        for iid in incident_place_ids:
            reverse[iid]["incident_place"].add(row["event_id_1pd"])
        for iid in report_region_ids:
            reverse[iid]["report_region"].add(row["event_id_1pd"])
        for iid in incident_region_ids:
            reverse[iid]["incident_region"].add(row["event_id_1pd"])
        counts[match_class] += 1
        results.append({
            **row,
            "match_class": match_class,
            "exact_source_url_incident_ids": ";".join(sorted(url_ids)),
            "same_report_date_settlement_incident_ids": ";".join(sorted(report_place_ids)),
            "same_incident_date_settlement_incident_ids": ";".join(sorted(incident_place_ids)),
            "report_date_region_context_incident_ids": ";".join(sorted(report_region_ids)),
            "incident_date_region_context_incident_ids": ";".join(sorted(incident_region_ids)),
        })
    with (out / filename).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)
    if filename == "viina_death_attack_review_crosswalk.csv":
        unmatched_period = [r for r in results if r["match_class"] == "no_exact_or_date_place_match" and "20261005" <= r["date"] <= "20261207"]
        write_rows("unmatched_death_attack_groups_register_period.csv", unmatched_period)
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
    empty = {"url": set(), "report_place": set(), "incident_place": set(), "report_region": set(), "incident_region": set()}
    a = all_reverse.get(iid, empty)
    r = review_reverse.get(iid, empty)
    d = death_reverse.get(iid, empty)
    coverage.append({
        "incident_id": iid,
        "incident_date": inc.get("incident_date"),
        "settlement": (inc.get("location") or {}).get("settlement"),
        "region": (inc.get("location") or {}).get("region"),
        "documented_deaths": inc.get("documented_deaths"),
        "scope_classification": inc.get("scope_classification"),
        "evidence_classification": inc.get("evidence_classification"),
        "all_civcas_exact_url_candidate_ids": ";".join(sorted(a["url"])),
        "all_civcas_same_report_date_place_candidate_ids": ";".join(sorted(a["report_place"])),
        "all_civcas_same_incident_date_place_candidate_ids": ";".join(sorted(a["incident_place"])),
        "all_civcas_report_date_region_candidate_ids": ";".join(sorted(a["report_region"])),
        "all_civcas_incident_date_region_candidate_ids": ";".join(sorted(a["incident_region"])),
        "death_attack_exact_url_candidate_ids": ";".join(sorted(r["url"])),
        "death_attack_same_report_date_place_candidate_ids": ";".join(sorted(r["report_place"])),
        "death_wording_exact_url_candidate_ids": ";".join(sorted(d["url"])),
        "death_wording_same_report_date_place_candidate_ids": ";".join(sorted(d["report_place"])),
        "all_civcas_status": "exact_source_url" if a["url"] else (
            "report_date_place_possible_overlap" if a["report_place"] else (
                "incident_date_place_possible_overlap" if a["incident_place"] else (
                    "report_date_region_context_only" if a["report_region"] else (
                        "incident_date_region_context_only" if a["incident_region"] else "no_candidate_match"
                    )
                )
            )
        ),
    })
with (out / "register_incident_coverage.csv").open("w", encoding="utf-8-sig", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=list(coverage[0].keys()))
    writer.writeheader()
    writer.writerows(coverage)

write_rows("register_incidents_no_viina_overlap.csv", [r for r in coverage if r["all_civcas_status"] == "no_candidate_match"])
write_rows("register_incidents_region_context_only.csv", [r for r in coverage if r["all_civcas_status"] in {"report_date_region_context_only", "incident_date_region_context_only"}])

def count_matched(reverse, kind):
    return sum(1 for v in reverse.values() if v[kind])

all_ids = {x["incident_id"] for x in incidents}
url_ids = {iid for iid, v in all_reverse.items() if v["url"]}
report_place_ids = {iid for iid, v in all_reverse.items() if v["report_place"]}
incident_place_ids = {iid for iid, v in all_reverse.items() if v["incident_place"]}
report_region_ids = {iid for iid, v in all_reverse.items() if v["report_region"]}
incident_region_ids = {iid for iid, v in all_reverse.items() if v["incident_region"]}
all_context_ids = url_ids | report_place_ids | incident_place_ids | report_region_ids | incident_region_ids

audit = {
    "register_snapshot": {
        "repository": "abdymok/40",
        "commit": "37bde8bb5bed04c2d8e2c5d703846dde92797150",
        "file": "fatality-ledger/incidents.json",
        "incident_records": len(incidents),
        "incident_date_range": [min(x["incident_date"] for x in incidents), max(x["incident_date"] for x in incidents)],
        "documented_deaths_sum": sum(int(x.get("documented_deaths") or 0) for x in incidents),
        "source_records": sum(len(x.get("sources") or []) for x in incidents),
    },
    "viina": {
        "source_candidate_rows": len(source_rows),
        "distinct_event_1pd_groups": len(groups),
        "all_civcas_groups": {
            "rows": len(groups), "match_classes": dict(all_counts),
            "register_incidents_with_exact_url_overlap": len(url_ids),
            "register_incidents_with_report_publication_date_and_place_overlap": len(report_place_ids),
            "register_incidents_with_incident_date_and_place_overlap": len(incident_place_ids),
            "register_incidents_with_report_date_region_context": len(report_region_ids),
            "register_incidents_with_incident_date_region_context": len(incident_region_ids),
            "register_incidents_with_no_overlap_even_at_region_level": len(all_ids - all_context_ids),
        },
        "death_wording_groups": {
            "rows": len(death_groups), "match_classes": dict(death_counts),
            "register_incidents_with_exact_url_overlap": count_matched(death_reverse, "url"),
            "register_incidents_with_report_date_place_overlap": count_matched(death_reverse, "report_place"),
        },
        "death_attack_review_groups": {
            "rows": len(review_groups), "match_classes": dict(review_counts),
            "register_incidents_with_exact_url_overlap": count_matched(review_reverse, "url"),
            "register_incidents_with_report_date_place_overlap": count_matched(review_reverse, "report_place"),
        },
    },
    "method": {
        "exact_source_url": "Normalized exact URL equality between VIINA source URLs and register source URLs. Strong source overlap, not independent verification.",
        "same_report_date_and_settlement": "VIINA date is the source report publication date. Compare it with the register source published_at date and normalized incident settlement. Possible overlap only.",
        "same_incident_date_and_settlement": "Compare VIINA report date with register incident date. Secondary diagnostic only; publication and incident dates can differ.",
        "region_context": "Same date and normalized region; context only and not counted as a match.",
        "no_match": "No URL, date/place or date/region overlap in this VIINA candidate subset. Does not prove absence from all VIINA data.",
        "lexicon": "Broad multilingual headline flags for death wording, attack context, traffic/crime terms and possible negation. Triage flags only.",
        "limits": "VIINA t_civcas_b identifies reports mentioning civilian casualties, not deaths specifically. One-per-day grouping can combine distinct events. No register record is changed."
    }
}
(out / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
(out / "README.md").write_text(
    "# VIINA / ukraine@war register cross-check\n\n"
    "Discovery-only crosswalk. No register records are changed or adjudicated.\n\n"
    "VIINA date is the source report publication date, not necessarily the incident date. The cross-check tests exact source URL, report-publication-date plus settlement (using the register source published_at date), and incident-date plus settlement separately. Region-level coincidences are context only.\n\n"
    "The all-candidate crosswalk covers every VIINA event_1pd group with t_civcas_b=1 from 1 October through 9 December 2026. Separate lexical subsets flag death wording and death wording plus attack context while excluding obvious traffic/crime and possible negation terms. These are triage flags, not casualty adjudication.\n\n"
    "The register snapshot is pinned to commit 37bde8bb5bed04c2d8e2c5d703846dde92797150 in abdymok/40. Original URLs, headlines, VIINA group IDs and register incident IDs are retained.\n\n"
    "VIINA t_civcas_b identifies reports mentioning civilian casualties, not deaths specifically. The one-per-day filter can group distinct events. No match class is an adjudication.\n",
    encoding="utf-8"
)
print(json.dumps(audit, ensure_ascii=False, indent=2))
