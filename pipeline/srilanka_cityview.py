"""City View data for the Sri Lanka edition: districts.json and citizens.json.

* districts.json: the industry districts of every city, by the U.S. rule (pipeline/build/districts.py) applied to the
  workers by industry on each city (cities.json `jobs`, from srilanka_economy.py). Those are estimates: the Labour
  Force Survey 2025 gives districts three sectors and provinces 17 industry groups, so a city has its district's sector
  sizes and its province's mix inside each sector. The rule text says so.
* citizens.json: the age of each city's residents (census 2024 single years of age, by DS division, taken in the
  shares of each division the council holds) and the occupations of its workers (LFS 2025 Table 14, by province:
  each city takes its province's mix, applied to its employed residents).

Not here, by design: ethnicity and religion. They feed no row, no figure and no name of this file, and nothing in this
module reads them (docs/SRILANKA.md, "Ethnicity and religion"; tests/test_srilanka_edition.py checks both). The City
View's figures are unnamed, so no names are needed.
"""

from __future__ import annotations

import csv
from collections import defaultdict

from .build.citizens import FIGURES, MAX_HIGH, MAX_LOW, SPECIALIST_HIGH, SPECIALIST_LOW, largest_remainder, specialists
from .build.citizens import MIN_SHARE as SPECIALIST_MIN_SHARE
from .build.districts import (
    BADGE_LQ,
    BADGE_SHARE,
    BY_ID,
    MAX_PER_CITY,
    MIN_JOBS,
    MIN_LQ,
    MIN_SHARE,
    TOP_INDUSTRIES,
    badge_district,
    excess,
    lq,
)
from .core.paths import RAW
from .srilanka_census import median_age, single_years

SOURCE_DIR = RAW / "srilanka"
LFS_YEAR = 2025
CENSUS_YEAR = 2024

# ------------------------------------------------------------------------------------------------ districts
DISTRICTS = {
    "campus": ["professional", "information", "education"],
    "commercial_hub": ["finance"],
    "industrial_zone": ["manufacturing", "mining"],
    "entertainment_complex": ["accommodation"],
    "government_plaza": ["public_admin"],
}
DESCRIPTIONS = {
    "campus": "Knowledge work: professional, scientific and technical services, information and communication, and "
              "education.",
    "commercial_hub": "Banking, finance and insurance.",
    "industrial_zone": "Manufacturing (garments, food and tea processing, rubber goods) plus mining and quarrying.",
    "entertainment_complex": "Accommodation and food service: hotels, guest houses and restaurants.",
    "government_plaza": "Public administration and defence, and compulsory social security. Counted where people live.",
}
RULE_TEXT = (
    f"A district appears when the workers in its industries have a location quotient (the city's share of workers in "
    f"them divided by Sri Lanka's share) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or {MIN_SHARE:.0%} of "
    f"the city's workers. Districts are ranked by how many workers they have above the national norm; up to "
    f"{MAX_PER_CITY} per city. The city type is named after the strongest district, or after a listed district with a "
    f"quotient of at least {BADGE_LQ:g} and at least {BADGE_SHARE:.0%} of the city's workers; 'Capital city' goes "
    f"only to Colombo. These are the U.S. edition's rules, with two differences: the Labour Force Survey publishes no "
    f"detailed industries, so a district is a whole industry group and no speciality can qualify; and the worker "
    f"counts are estimates. The survey ({LFS_YEAR}) gives each administrative district its workers in agriculture, "
    f"industry and services, and each province its workers in 17 industry groups, so a council's workers are its "
    f"district's sector sizes, shared by population, with its province's mix of industries inside each sector. Read a "
    f"district as 'this province's industry, concentrated in this part of it', not as a count of the council's own "
    f"workers. No Harbor, Aerodrome, Encampment, Theater square or Aqueduct is drawn: the survey prints transport as "
    f"one group, no defence or aviation workers, arts only with real estate, and utilities only with construction."
)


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
            "text": f"{d['name']}: {best['lq']:.1f}× Sri Lanka's share of workers", "basis": "estimate"}


def districts_doc(places, nation_jobs, industries):
    """districts.json: the rule applied to every city's `jobs`. `industries` is {key: label} (nation.json)."""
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
    return {
        "version": 1, "vintage": f"DCS Labour Force Survey {LFS_YEAR} (district sectors, province industries)",
        "year": LFS_YEAR, "sources": ["lfs", "census2024"],
        "rule": {"min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "specialty_lq": None,
                 "max_per_city": MAX_PER_CITY, "harbor_needs_water": False, "badge_lq": BADGE_LQ,
                 "badge_share": BADGE_SHARE, "text": RULE_TEXT,
                 "county_note": "DS divisions get no industry districts in the Sri Lankan edition.",
                 "military_encampments": False, "counts": "workers", "estimated": True},
        "catalog": cat,
        "industries": {k: {"title": label, "national_emp": nation_jobs.get(k)} for k, label in industries.items()},
        "national": {"emp": int(total_nat), "avg_pay": None},
        "cities": cities, "counties": {},
    }


# ------------------------------------------------------------------------------------------------ citizens
AGE_BANDS = {"child": (0, 15), "young": (15, 35), "midlife": (35, 65), "elder": (65, 96)}
# LFS Table 14 ISCO-08 major groups -> the City View's workforce keys. Group 0 (armed forces and unidentified
# occupations) is left out of the row: it is under 1% of workers and has no figure of its own.
OCCUPATIONS = {
    "executive": (["1"], "Managers, senior officials and legislators", "ISCO-08 major group 1"),
    "engineer": (["2", "3"], "Professionals, technicians and associate professionals", "ISCO-08 major groups 2 and 3"),
    "clerk": (["4"], "Clerks and clerical support workers", "ISCO-08 major group 4"),
    "service": (["5"], "Service and sales workers", "ISCO-08 major group 5"),
    "farmer": (["6"], "Skilled agricultural, forestry and fishery workers", "ISCO-08 major group 6"),
    "builder": (["7"], "Craft and related trades workers", "ISCO-08 major group 7"),
    "maker": (["8", "9"], "Machine operators, assemblers and elementary occupations", "ISCO-08 major groups 8 and 9"),
}


def _g(key, label, icon, lines):
    return {"key": key, "label": label, "icon": icon, "lines": lines}


GROUPS = {
    "age": [
        _g("child", "Children (0-14)", "c-child", "Census 2024 single years of age: 0 to 14"),
        _g("young", "Young adults (15-34)", "c-young", "Census 2024 single years of age: 15 to 34"),
        _g("midlife", "Middle-aged (35-64)", "c-midlife", "Census 2024 single years of age: 35 to 64"),
        _g("elder", "Elders (65+)", "c-elder", "Census 2024 single years of age: 65 and over"),
    ],
    "workforce": [_g(k, label, f"c-{k}", f"LFS {LFS_YEAR} Table 14 (by province): {lines}")
                  for k, (_, label, lines) in OCCUPATIONS.items()],
}
ROWS = {
    "age": f"Residents by age (Census of Population and Housing {CENSUS_YEAR})",
    "workforce": f"Employed persons by occupation: each province's mix (LFS {LFS_YEAR}), applied to the city's workers",
}
ROW_LABELS = {"workforce": {"sub": "by occupation, province mix", "noun": ["worker", "workers"]}}


def occupations():
    """{adm1 or 'LK': {key: employed}} from LFS 2025 Table 14."""
    out = defaultdict(lambda: defaultdict(float))
    with (SOURCE_DIR / "extracted" / "lfs2025_t14_occupation_province.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for key, (codes, _, _) in OCCUPATIONS.items():
                if r["code"] in codes:
                    out[r["adm1_pcode"]][key] += float(r["employed"])
    return out


def age_row(counts, female):
    bands = {k: round(sum(counts[a] for a in range(lo, hi))) for k, (lo, hi) in AGE_BANDS.items()}
    total = sum(bands.values())
    row = {"total": total, "counts": bands, "shares": {k: round(v / total, 3) for k, v in bands.items()},
           "figures": largest_remainder(bands, FIGURES["age"]), "median": median_age(counts)}
    if female is not None:
        row["female"] = round(female / total, 3)
    return row


def mix_row(mix, workers):
    whole = sum(mix.values())
    counts = {k: round(workers * v / whole) for k, v in mix.items()}
    total = sum(counts.values())
    return {"total": total, "counts": counts, "shares": {k: round(v / total, 3) for k, v in counts.items()},
            "figures": largest_remainder(counts, FIGURES["workforce"])}


def citizens_doc(places, props):
    """citizens.json: age (counted per DS division share) and occupation (province mix on the city's workers)."""
    ages = single_years()
    jobs = occupations()
    province_of = {p["adm3_pcode"]: p["adm1_pcode"] for p in props}
    persons = {}
    from .srilanka_census import ds_population

    for code, row in ds_population().items():
        persons[code] = row["persons"]
    nat = [0.0] * 96
    for counts, _ in ages.values():
        for a, n in enumerate(counts):
            nat[a] += n
    national = {"age": age_row(nat, sum(f for _, f in ages.values())),
                "workforce": mix_row(jobs["LK"], sum(jobs["LK"].values())), "specialists": []}

    def city_row(c):
        counts, female = [0.0] * 96, 0.0
        mix = defaultdict(float)
        for code, n in c["council_parts"].items():
            share = n / persons[code]
            for a, k in enumerate(ages[code][0]):
                counts[a] += k * share
            female += ages[code][1] * share
            for key, v in jobs[province_of[code]].items():
                mix[key] += n * v / sum(jobs[province_of[code]].values())
        parts = {"age": age_row(counts, female), "workforce": mix_row(mix, c["employed"])}
        # Only the age row can stand out: the occupations are the province's mix, so they would present a province
        # statistic as this city's trait.
        parts["specialists"] = specialists({"age": parts["age"]}, national)
        parts["reliable"] = True
        return parts

    return {
        "version": 1, "vintage": f"Census of Population and Housing {CENSUS_YEAR}; Labour Force Survey {LFS_YEAR}",
        "year": CENSUS_YEAR, "sources": ["census2024", "lfs"],
        "figures": {"age": FIGURES["age"], "workforce": FIGURES["workforce"]},
        "rows": dict(ROWS), "row_labels": ROW_LABELS, "groups": GROUPS,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": SPECIALIST_MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures are rounded with the largest-remainder method so each row adds up exactly. A specialist is "
                    f"a category whose share is at least {SPECIALIST_HIGH:g}× or at most {SPECIALIST_LOW:g}× Sri "
                    f"Lanka's share (categories under {SPECIALIST_MIN_SHARE:.0%} both here and nationally are skipped); "
                    f"only the age row is compared, because the occupation row is the province's mix. Age: the "
                    f"{CENSUS_YEAR} census's single years of age for the DS divisions the council covers, each in the "
                    f"share of its people who live under the council; the median age is interpolated within single "
                    f"years. Occupation: the Labour Force Survey {LFS_YEAR} publishes it by province only (Table 14, "
                    f"ISCO-08 major groups), so each city takes its province's mix of employed persons, applied to its "
                    f"estimated workers; armed forces and unidentified occupations are left out. Not shown, because no "
                    f"table below the national level could be read: education, how people get to work and where they "
                    f"were born."},
        "national": national,
        "cities": {c["id"]: city_row(c) for c in places},
    }
