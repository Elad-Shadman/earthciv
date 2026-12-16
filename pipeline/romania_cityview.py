"""City View data of the Romania edition: districts.json and citizens.json (docs/ROMANIA.md, "City View").

* districts.json: the U.S. district rule (pipeline/build/districts.py) applied to every town's employees by industry
  (cities.json `jobs`, from pipeline/romania_economy.py). Those are estimates: INS publishes employees by CAEN section
  for counties only. Education, health and culture are shared out by INS counts by locality (teachers, medical staff,
  staff of libraries, theatres and museums), so a university town or a hospital town stands out from its county; the
  other sections are the county's mix. The rule text says so.
* citizens.json: the age mix of each town from INS POP107D (population by domicile on 1 January, by age group, sex
  and locality): a count, not an estimate. Education, occupation and commuting by UAT exist only in the 2021 census
  tables, which cannot be read from here, so those rows are left out and the text pack says so.
"""

from __future__ import annotations

from collections import defaultdict

from . import romania_tempo as tempo
from .build.citizens import FIGURES, MAX_HIGH, MAX_LOW, SPECIALIST_HIGH, SPECIALIST_LOW, largest_remainder, specialists
from .build.citizens import MIN_SHARE as SPECIALIST_MIN_SHARE
from .build.districts import BADGE_LQ, BADGE_SHARE, BY_ID, MAX_PER_CITY, MIN_JOBS, MIN_LQ, MIN_SHARE, TOP_INDUSTRIES, \
    badge_district, excess, lq
from .romania_economy import EMPLOYEES_YEAR, STAFF

AGE_YEAR = 2026
DISTRICTS = {  # engine district -> cities.json `jobs` keys (romania_economy.INDUSTRIES)
    "campus": ["professional", "information", "education"],
    "commercial_hub": ["finance"],
    "industrial_zone": ["manufacturing", "mining"],
    "theater_square": ["arts"],
    "entertainment_complex": ["accommodation"],
    "government_plaza": ["public_admin"],
    "aqueduct": ["utilities"],
}
DESCRIPTIONS = {
    "campus": "Knowledge work: professional, scientific and technical services (CAEN Rev.3 N), publishing, "
              "telecoms and IT (J, K) and education (Q), universities included.",
    "commercial_hub": "Finance and insurance (L).",
    "industrial_zone": "Manufacturing (C) plus mining and quarrying (B).",
    "theater_square": "Arts, culture, sport and recreation (S).",
    "entertainment_complex": "Hotels and restaurants (I).",
    "government_plaza": "Public administration and defence (P).",
    "aqueduct": "Electricity, gas, water supply, sewerage and waste (D, E).",
}
RULE_TEXT = (
    f"A district appears when the employees in its industries have a location quotient (the town's share of employees "
    f"in them divided by Romania's share of employees, FOM104I) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or "
    f"{MIN_SHARE:.0%} of the town's employees. Districts are ranked by how many employees they have above the national "
    f"norm (employees minus employees divided by the quotient); up to {MAX_PER_CITY} per town. The town type is named "
    f"after the strongest district, or after a listed district with a quotient of at least {BADGE_LQ:g} and at least "
    f"{BADGE_SHARE:.0%} of the town's employees when there is one; 'Capital city' goes only to Bucharest. These are "
    f"the U.S. edition's rules, on estimates: INS publishes employees by CAEN section for counties only "
    f"({EMPLOYEES_YEAR}, FOM104I). Education, health and culture are shared among a county's towns by INS counts by "
    f"locality (teachers, medical staff, and the staff of libraries, theatres and museums), so they are the town's "
    f"own; every other section is the county's mix scaled to the town's employees (FOM104D). No Harbor, Aerodrome or "
    f"Encampment: INS publishes no port, aviation or defence employees by place."
)
AGE_BANDS = {
    "child": ["0- 4 ani", "5- 9 ani", "10-14 ani"],
    "young": ["15-19 ani", "20-24 ani", "25-29 ani", "30-34 ani"],
    "midlife": ["35-39 ani", "40-44 ani", "45-49 ani", "50-54 ani", "55-59 ani", "60-64 ani"],
    "elder": ["65-69 ani", "70-74 ani", "75-79 ani", "80-84 ani", "85 ani si peste"],
}
BAND_ORDER = [b for bands in AGE_BANDS.values() for b in bands]
GROUPS = {"age": [
    {"key": "child", "label": "Children (0-14)", "icon": "c-child", "lines": "POP107D: ages 0 to 14"},
    {"key": "young", "label": "Young adults (15-34)", "icon": "c-young", "lines": "POP107D: ages 15 to 34"},
    {"key": "midlife", "label": "Middle-aged (35-64)", "icon": "c-midlife", "lines": "POP107D: ages 35 to 64"},
    {"key": "elder", "label": "Elders (65+)", "icon": "c-elder", "lines": "POP107D: ages 65 and over"},
]}


def register_sources(source):
    source("ins_pop107d_age", "POP107D: population by domicile on 1 January, by age group, sex and locality",
           "Institutul Național de Statistică (INS)", tempo.source_url("POP107D"), "INS open data (attribution)",
           f"1 January {AGE_YEAR}", ["Ages of the City View's citizens"],
           "People with their domicile in each UAT by five-year age group and sex. Domicile includes people who live "
           "abroad, so the mix leans older than the residents'.", {})


# ------------------------------------------------------------------------------------------------ districts
def catalog():
    out = []
    for id, industries in DISTRICTS.items():
        d = BY_ID[id]
        out.append({"id": id, "name": d["name"], "icon": d["icon"], "color": d["color"], "naics": industries, "sub": {},
                    "badge": {"id": d["badge"]["id"], "label": d["badge"]["label"], "labels": {}},
                    "description": DESCRIPTIONS[id], "caveat": None})
    return out


def badge(best, capital):
    if not best:
        return None
    d = BY_ID[best["id"]]
    label = "Capital city" if capital and d["id"] == "government_plaza" else d["badge"]["label"]
    return {"id": d["badge"]["id"], "label": label, "district": d["id"],
            "text": f"{d['name']}: {best['lq']:.1f}× Romania's share of employees", "basis": "estimate"}


def districts_doc(places, nation_jobs, industries):
    cat = catalog()
    total_nat = sum(nation_jobs.values())
    cities = {}
    for c in places:
        jobs, total = c.get("jobs"), c.get("employed")
        if not jobs or not total:
            cities[c["id"]] = None
            continue
        found = []
        for d in cat:
            emp = sum(jobs.get(k, 0) for k in d["naics"])
            nat = sum(nation_jobs.get(k, 0) for k in d["naics"])
            q = lq(emp, total, nat, total_nat)
            if q is None or q < MIN_LQ or not (emp >= MIN_JOBS or emp / total >= MIN_SHARE):
                continue
            found.append({"id": d["id"], "lq": round(q, 2), "emp": int(emp), "share": round(emp / total, 4),
                          "avg_pay": None, "sub": None, "sub_lq": None, "sub_emp": None, "sub_lower_bound": None,
                          "via": "broad", "strength": round(excess(emp, q)), "suppressed": 0, "lower_bound": False})
        found.sort(key=lambda r: -r["strength"])
        found = found[:MAX_PER_CITY]
        top = []
        for k, emp in jobs.items():
            q = lq(emp, total, nation_jobs.get(k), total_nat)
            if q is not None and emp >= MIN_JOBS:
                top.append({"naics": k, "emp": int(emp), "lq": round(q, 2), "avg_pay": None, "oty_pct": None,
                            "suppressed": 0, "lower_bound": False})
        top.sort(key=lambda r: -r["lq"])
        cities[c["id"]] = {"emp": int(total), "avg_pay": None, "counties": None, "top": top[:TOP_INDUSTRIES],
                           "districts": found, "badge": badge(badge_district(found), bool(c.get("capital")))}
    with_district = sum(1 for v in cities.values() if v and v["districts"])
    print(f"    districts: {with_district} of {len(cities)} towns have at least one")
    return {
        "version": 1, "vintage": f"INS employees {EMPLOYEES_YEAR} (FOM104D, FOM104I) and staff by locality",
        "year": EMPLOYEES_YEAR, "sources": ["ins_fom104", "ins_staff", "ins_fom103g"],
        "rule": {"min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "specialty_lq": None,
                 "max_per_city": MAX_PER_CITY, "harbor_needs_water": False, "badge_lq": BADGE_LQ,
                 "badge_share": BADGE_SHARE, "text": RULE_TEXT,
                 "county_note": "UATs that are not towns (communes) get no industry districts.",
                 "military_encampments": False, "counts": "workers", "estimated": True,
                 "staff_sections": STAFF},
        "catalog": cat,
        "industries": {k: {"title": label, "national_emp": nation_jobs.get(k)} for k, label in industries.items()},
        "national": {"emp": int(total_nat), "avg_pay": None},
        "cities": cities, "counties": {},
    }


# ------------------------------------------------------------------------------------------------ citizens
def read_ages():
    """({siruta: {band: people}}, {siruta: women}) on 1 January AGE_YEAR."""
    rows = tempo.locality_table("POP107D", pick={0: BAND_ORDER, 1: ["Total", "Feminin"]}, years=[AGE_YEAR])
    bands, women = defaultdict(dict), defaultdict(float)
    for r in rows:
        if r["value"] is None:
            continue
        band, sex = r["dims"][0], r["dims"][1]
        if sex == "Total":
            bands[r["siruta"]][band] = r["value"]
        else:
            women[r["siruta"]] += r["value"]
    return bands, women


def median_age(bands):
    total = sum(bands.values())
    seen = 0.0
    for b in BAND_ORDER:
        n = bands.get(b, 0)
        if seen + n >= total / 2 and n:
            lo = int(b.split("-")[0].split()[0])
            width = 5 if "-" in b else 15
            return round(lo + width * (total / 2 - seen) / n, 1)
        seen += n
    return None


def uat_median_ages():
    """{siruta: median age by domicile on 1 January AGE_YEAR} for every UAT (people and Explorer advisors' age)."""
    bands, _ = read_ages()
    return {siruta: median_age(b) for siruta, b in bands.items() if sum(b.values())}


def age_row(bands, women):
    counts = {k: round(sum(bands.get(b, 0) for b in names)) for k, names in AGE_BANDS.items()}
    total = sum(counts.values())
    return {"total": total, "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()},
            "figures": largest_remainder(counts, FIGURES["age"]), "median": median_age(bands),
            "female": round(women / total, 3)}


def citizens_doc(places):
    bands, women = read_ages()
    nat = defaultdict(float)
    for b in bands.values():
        for k, n in b.items():
            nat[k] += n
    national = {"age": age_row(nat, sum(women.values())), "specialists": []}
    cities = {}
    for c in places:
        b = bands.get(c["id"])
        if not b:
            cities[c["id"]] = None
            continue
        row = {"age": age_row(b, women[c["id"]])}
        row["specialists"] = specialists(row, national)
        row["reliable"] = True
        cities[c["id"]] = row
    return {
        "version": 1, "vintage": f"INS population by domicile, 1 January {AGE_YEAR}", "year": AGE_YEAR,
        "sources": ["ins_pop107d_age"], "figures": {"age": FIGURES["age"]},
        "rows": {"age": "People by age"},  # lower-cased into sentences: the source and date are in `vintage`
        "row_labels": {"age": {"sub": "by domicile", "noun": ["registered resident", "registered residents"]}},
        "groups": GROUPS,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": SPECIALIST_MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures are rounded with the largest-remainder method so the row adds up exactly. A specialist is a "
                    f"category whose share is at least {SPECIALIST_HIGH:g}× or at most {SPECIALIST_LOW:g}× Romania's "
                    f"(categories under {SPECIALIST_MIN_SHARE:.0%} both here and nationally are skipped). Age: INS's "
                    f"population by domicile on 1 January {AGE_YEAR} (POP107D), in five-year groups, so children are "
                    f"0-14; the median age is interpolated inside its group. Domicile counts people registered in the "
                    f"town who live abroad, so it leans older than the residents. Education, occupation and commuting "
                    f"by town are only in the 2021 census tables, which the map cannot read yet."},
        "national": national, "cities": cities,
    }
