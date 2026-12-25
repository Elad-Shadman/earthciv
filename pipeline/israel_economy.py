"""The economy of the Israel edition: employment, industries, wages and GDP (docs/ISRAEL_INPUTS.md, "How the economy is
built").

* Employment, unemployment and industries: Labour Force Survey 2024 of the Central Bureau of Statistics (CBS). People
  are counted where they live. Industries are published down to the district; rates also for sub-districts and for
  cities of 50,000 or more.
* Wages: National Insurance Institute, survey 326, 2024. The median gross wage of employees per month worked.
* Employee jobs in 20 large cities: CBS, 2024, counted where the work is. A count of jobs and not of people, with
  industries of its own, so it has a field of its own (`workplace_jobs`).
* GDP: CBS, for the nation only. No figure by district was found, and none is estimated.

What a source does not give, or marks "..", is None.
"""

from __future__ import annotations

import json
import re

from .israel_tables import DISTRICT_ROWS, SOURCE_DIR, number, sheet

LFS_YEAR, WAGE_YEAR, JOBS_YEAR = 2024, 2024, 2024
LFS, WAGES, ABSTRACT = "cbs_lfs", "nii_wages", "cbs_abstract"
YIELDS = ("food", "production", "gold", "science", "culture")

# key -> (label, columns of table 2.5). CBS prints manufacturing and mining as one industry.
INDUSTRIES = {
    "agriculture": ("Agriculture, forestry & fishing", "A"),
    "manufacturing": ("Manufacturing, mining & quarrying", "B-C"),
    "utilities": ("Electricity, water & waste", "DE"),
    "construction": ("Construction", "F"),
    "retail": ("Wholesale & retail trade", "G"),
    "transportation": ("Transport, storage & courier", "H"),
    "accommodation": ("Accommodation & food service", "I"),
    "information": ("Information & communications", "J"),
    "finance": ("Finance & insurance", "K"),
    "real_estate": ("Real estate", "L"),
    "professional": ("Professional, scientific & technical", "M"),
    "admin": ("Administrative & support services", "N"),
    "public_admin": ("Public administration & defence", "O"),
    "education": ("Education", "P"),
    "health": ("Health & social work", "Q"),
    "arts": ("Arts, entertainment & recreation", "R"),
    "other": ("Other services & households", "ST"),
}
YIELD_INDUSTRIES = {"food": ["agriculture"], "production": ["manufacturing", "construction"],
                    "science": ["professional", "information"], "culture": ["arts"]}
# Table 11.3 groups industries differently, so its keys are its own.
GDP_INDUSTRIES = {
    "B": ("arts_other", "Arts, other services & households"), "C": ("health", "Health & social work"),
    "D": ("education", "Education"), "E": ("public_admin", "Public administration & defence"),
    "F": ("business", "Finance, real estate, professional & support services"),
    "G": ("information", "Information & communications"), "H": ("transportation", "Transport, storage & courier"),
    "I": ("trade", "Trade, accommodation & food service"), "J": ("construction", "Construction"),
    "K": ("utilities", "Electricity, water & waste"), "L": ("manufacturing", "Manufacturing, mining & quarrying"),
    "M": ("agriculture", "Agriculture, forestry & fishing"), "N": ("housing", "Housing services"),
}
# CBS's code of an industry in the series of employee jobs -> (key, label). High-tech is an industry of its own there,
# taken out of manufacturing, communications and professional services: not the industries of the labour survey.
JOB_INDUSTRIES = {
    3131: ("agriculture", "Agriculture, forestry & fishing"),
    8630: ("manufacturing", "Manufacturing, mining, electricity & water (without high-tech)"),
    8552: ("high_tech", "High-tech"),
    3640: ("construction", "Construction"),
    7485: ("retail", "Wholesale & retail trade"),
    8571: ("transportation", "Transport, storage & courier"),
    3642: ("accommodation", "Accommodation & food service"),
    8550: ("information", "Communications & publishing (without high-tech)"),
    3645: ("finance", "Finance & insurance"),
    3646: ("real_estate", "Real estate"),
    8551: ("professional", "Professional, scientific & technical (without R&D)"),
    3648: ("admin", "Administrative & support services"),
    8548: ("public_admin", "Local government, public administration & defence"),
    3650: ("education", "Education"),
    3651: ("health", "Health & social work"),
    3652: ("arts", "Arts, entertainment & recreation"),
    8549: ("other", "Other services & households"),
}
JOBS_TOTAL, ALL_SIZES = 2, "Total"
# CBS's number of a city in the series -> its locality code. The series spells names its own way ("Richon Letzion").
JOB_CITIES = {1: 70, 2: 7100, 3: 9000, 4: 2610, 5: 6100, 6: 6200, 7: 6400, 8: 6500, 9: 6600, 10: 4000, 11: 3000, 12: 6900,
              13: 1200, 14: 7400, 15: 7900, 16: 8300, 17: 8400, 18: 8600, 19: 8700, 20: 5000}
# The industries CBS withholds, by its number of the city. The series service also drops a value now and then, a different
# one each time, so any other missing value means the file must be downloaded again.
JOBS_WITHHELD = {4: {"public_admin"}, 5: {"agriculture"}, 6: {"agriculture", "public_admin"}, 7: {"public_admin"},
                 13: {"public_admin"}, 19: {"public_admin"}}
WORKERS = (f"Labour Force Survey {LFS_YEAR} (CBS): employed people aged 15 and over, counted where they live. Published "
           "for districts, not for cities.")
YIELD_TEXT = [
    ("food", "🌾", "Food", "#7fbf3f", f"Workers in agriculture, forestry and fishing. {WORKERS}"),
    ("production", "⚙️", "Production", "#d9823b",
     f"Workers in manufacturing, with mining and quarrying, and in construction. {WORKERS}"),
    ("gold", "💰", "Gold", "#f2c94c",
     "GDP at current market prices, for the whole of Israel. No official GDP by district or city was found, so those "
     "are blank."),
    ("science", "🔬", "Science", "#4fa3e0",
     f"Workers in professional, scientific and technical services and in information and communications. {WORKERS}"),
    ("culture", "🎭", "Culture", "#b07ce0", f"Workers in arts, entertainment and recreation. {WORKERS}"),
]
# Codes of CBS's sub-districts -> the row of table 1.15. Jerusalem and Tel Aviv are districts of one sub-district. The
# survey has no row for the Golan (29), which it counts in the Northern District.
SUB_DISTRICTS = {"11": "Jerusalem District", "21": "Zefat Sub-District", "22": "Kinneret Sub-District",
                 "23": "Yizre'el Sub-District", "25": "Yizre'el Sub-District", "24": "Akko Sub-District",
                 "31": "Haifa Sub-District", "32": "Hadera Sub-District", "41": "HaSharon Sub-District",
                 "42": "Petah Tiqwa Sub-District", "43": "Ramla Sub-District", "44": "Rehovot Sub-District",
                 "51": "Tel Aviv District", "52": "Tel Aviv District", "53": "Tel Aviv District",
                 "61": "Ashqelon Sub-District", "62": "Be'er Sheva Sub-District",
                 **{f"7{n}": "Judea and Samaria Area" for n in range(1, 8)}}
# The three names the wage survey writes differently from the localities file.
WAGE_NAMES = {"כוכב יאיר צור יגאל": "כוכב יאיר", "בוסתן אל-מרג'": "בוסתן-אל-מרג'", "מגילות ים המלח": "מגילות"}
TOTAL = 'סה"כ'
WAGE_DISTRICTS = {'סה"כ- נפה ומחוז': "all", "ירושלים": "1", "הצפון": "2", "חיפה": "3", "המרכז": "4", "תל-אביב": "5",
                  "הדרום": "6", "יהודה ושומרון": "7"}


def _label(text):
    """A row's name without its footnote marks; CBS breaks some off ("Judea and Samaria Area(3")."""
    return re.sub(r"\s*\(\d+\)?", "", " ".join((text or "").split())).strip()


def _share(percent):
    return None if percent is None else round(percent / 100, 4)


def district_jobs():
    """{district code or "all": {"employed", "jobs": {industry: people or None}}} from table 2.5, which prints each
    district's employed (thousands) and the percentage in each industry."""
    rows = sheet("labour/lfs_2024_t02_05.xlsx")
    codes = next((r for r in rows if r.get("C") == "T" and r.get("P") == "G"), None)
    if not codes:
        raise ValueError("the industry codes of table 2.5 have moved")
    column = {code: letters for letters, code in codes.items()}
    out = {}
    for row in rows:
        key = DISTRICT_ROWS.get(_label(row.get("A")))
        if not key or key in out or number(row.get("W")) is None:
            continue  # the whole population comes first, then the population groups
        employed = number(row["W"]) * 1000
        jobs = {}
        for name, (_, letters) in INDUSTRIES.items():
            parts = [number(row.get(column[c])) for c in ([letters] if letters == "B-C" else letters)]
            jobs[name] = None if None in parts else round(employed * sum(parts) / 100)
        out[key] = {"employed": round(employed), "jobs": jobs}
    return out


def workplace_jobs(rel, withheld):
    """{CBS's number of the city or district: {"year", "total", "industries": {industry: jobs or None}}}: employee jobs,
    counted where the work is. A figure CBS withholds (`withheld`) has no value."""
    out = {}
    for s in json.loads((SOURCE_DIR / rel).read_text(encoding="utf8"))["DataSet"]["Series"]:
        if s["data"]["name"] != ALL_SIZES:
            continue  # the same jobs by size of employer
        values = [o["Value"] for o in s["obs"] if o["TimePeriod"] == f"{JOBS_YEAR}-01"]
        value = round(values[0]) if values and values[0] is not None else None
        industry = s["path"]["name_id"]["value"]
        place = out.setdefault(s["path"]["level4"]["value"], {"year": JOBS_YEAR, "total": None, "industries": {}})
        if industry == JOBS_TOTAL:
            place["total"] = value
        else:
            place["industries"][JOB_INDUSTRIES[industry][0]] = value
    keys = [key for key, _ in JOB_INDUSTRIES.values()]
    for number_, place in out.items():
        if set(place["industries"]) != set(keys) or not place["total"]:
            raise ValueError(f"{rel}: place {number_} lacks its total or an industry")
        missing = {k for k, v in place["industries"].items() if v is None}
        if missing != withheld.get(number_, set()):
            raise ValueError(f"{rel}: place {number_} has no value for {sorted(missing)}. The service drops values at times: "
                             "delete the file and run pipeline.israel_inputs again")
        place["industries"] = {k: place["industries"][k] for k in keys}
    return out


def labour_rates():
    """{name of a district or sub-district, "TOTAL" for the nation: {"unemployment", "employment"}} from table 1.15."""
    out = {}
    for row in sheet("labour/lfs_2024_t01_15.xlsx"):
        name, rate = _label(row.get("A")), number(row.get("I"))
        if name and rate is not None and name not in out:
            out[name] = {"unemployment": _share(number(row.get("H"))), "employment": _share(rate)}
    missing = {"TOTAL", *SUB_DISTRICTS.values()} - set(out)
    if missing:
        raise ValueError(f"table 1.15 has no row for {sorted(missing)}")
    return out


def city_labour():
    """{locality code: {"employed", "unemployment", "employment"}} of the cities of 50,000 or more, from the Labour Force
    Survey sheet of the local authorities file. Employed = people aged 15 or over × the employment rate."""
    rows = sheet("authorities/local_authorities_2024.xlsx", 3)
    head = " ".join(v for r in rows[:6] for v in (r.get("C", ""), r.get("J", ""), r.get("K", "")))
    if not all(word in head for word in ("בני 15 ומעלה", "שיעור תעסוקה", "אחוז בלתי מועסקים")):
        raise ValueError("the columns of the labour survey sheet have moved")
    out = {}
    for row in rows:
        adults, rate = number(row.get("C")), number(row.get("J"))
        if row.get("B", "").isdigit() and adults and rate is not None:
            out[int(row["B"])] = {"employed": round(adults * rate / 100, 1) * 1000, "employment": _share(rate),
                                  "unemployment": _share(number(row.get("K")))}
    return {code: dict(v, employed=round(v["employed"])) for code, v in out.items()}


def population_2024():
    """{authority code, or "all": residents at the end of 2024}: what the employed of 2024 are a share of."""
    rows = sheet("authorities/local_authorities_2024.xlsx", 1)
    out = {r["B"]: round(number(r["M"])) for r in rows if r.get("B", "").isdigit() and number(r.get("M")) is not None}
    return dict(out, all=round(number(next(r for r in rows if r.get("A") == "כלל ארצי")["M"])))


def _wage_rows(rel, first, column):
    name = None
    for row in sheet(rel)[5:]:
        name = row.get("A") or name
        if row.get(first) == TOTAL and number(row.get(column)) is not None:
            yield name, row, round(number(row[column]))


def wages():
    """Median gross wage per month worked in 2024: ({locality name}, {regional council name}, {district code or "all"}),
    names in Hebrew: the survey has no codes."""
    localities = {n: w for n, _, w in _wage_rows("wages/nii_326_t34_localities.xlsx", "B", "P")}
    councils = {n: w for n, _, w in _wage_rows("wages/nii_326_t35_regional_councils.xlsx", "B", "P")}
    districts = {}
    for name, row, wage in _wage_rows("wages/nii_326_t36_districts.xlsx", "C", "Q"):
        if name in WAGE_DISTRICTS and row.get("B") in (None, TOTAL):
            districts.setdefault(WAGE_DISTRICTS[name], wage)
    return localities, councils, districts


def authority_names():
    """{authority code: its Hebrew name in the localities file}: a locality's own, or its regional council's."""
    header, *rows = sheet("population/localities_2025.xlsx")
    column = {name: letters for letters, name in header.items()}
    code, name = column["סמל יישוב"], column["שם יישוב"]
    owner, owner_name = column["סמל רשות מקומית"], column["שם רשות מקומית"]
    councils = {r[owner]: r.get(owner_name) for r in rows if r.get(owner)}
    return {**councils, **{r[code]: r.get(name) for r in rows if r.get(code)}}, councils


def gdp():
    """The nation's GDP in shekels: total at market prices with its year and average population (table 11.2), and by
    industry at basic prices (table 11.3). Both tables print current prices first."""
    total = [r for r in sheet("abstract/st11_02_gdp.xlsx") if re.fullmatch(r"20\d\d", r.get("A", ""))]
    split = [r for r in sheet("abstract/st11_03_gdp_industry.xlsx") if re.fullmatch(r"20\d\d", r.get("A", ""))]

    def first_run(rows):  # the years at current prices: up to where they start over
        run = rows[:1]
        for r in rows[1:]:
            if int(r["A"]) <= int(run[-1]["A"]):
                break
            run.append(r)
        return run[-1]
    now, parts = first_run(total), first_run(split)
    value, per_person = number(now["I"]) * 1e6, number(now["B"])
    by = {key: round(number(parts[c]) * 1e6) for c, (key, _) in GDP_INDUSTRIES.items()}
    if abs(sum(by.values()) / (number(parts["O"]) * 1e6) - 1) > 0.02:
        raise ValueError("the industries of table 11.3 do not add up to its total")
    return {"gdp": round(value), "gdp_year": int(now["A"]), "gdp_population": round(value / per_person, -2),
            "gdp_by_industry": by, "gdp_basic": round(number(parts["O"]) * 1e6), "gdp_industry_year": int(parts["A"])}


def yields_of(jobs, gold=None):
    if not jobs:
        return dict.fromkeys(YIELDS, None) | {"gold": gold}
    out = {}
    for key, industries in YIELD_INDUSTRIES.items():
        parts = [jobs[i] for i in industries]
        out[key] = None if None in parts else sum(parts)
    return {k: gold if k == "gold" else out[k] for k in YIELDS}


class Economy:
    """The economic fields of the nation, the districts, the cities and the local authorities."""

    def __init__(self, towns):
        self.jobs, self.rates, self.cities, self.people = district_jobs(), labour_rates(), city_labour(), population_2024()
        self.local_wages, self.council_wages, self.district_wages = wages()
        self.names, self.councils = authority_names()
        cities = workplace_jobs("jobs/employee_jobs_cities_2024.json", JOBS_WITHHELD)
        if set(cities) != set(JOB_CITIES):
            raise ValueError("the cities of CBS's series of employee jobs have changed")
        self.workplace = {JOB_CITIES[n]: place for n, place in cities.items()}
        self.sub_district = self._sub_districts(towns)

    @staticmethod
    def _sub_districts(towns):
        """{authority code: sub-district code} where most of the authority's residents live."""
        header, *rows = sheet("population/localities_2025.xlsx")
        column = {name: letters for letters, name in header.items()}
        votes = {}
        for r in rows:
            town = towns.get(int(r.get(column["סמל יישוב"]) or 0))
            if town and town["authority"]:
                mine = votes.setdefault(town["authority"], {})
                sub = r[column["סמל נפה"]]
                mine[sub] = mine.get(sub, 0) + (town["population"] or 0)
        return {a: max(v, key=v.get) for a, v in votes.items() if any(v.values())}

    def nation(self):
        g = gdp()
        jobs, rates = self.jobs["all"], self.rates["TOTAL"]
        return {**jobs, "employed_population": self.people["all"], "unemployment": rates["unemployment"],
                "unemployment_year": LFS_YEAR, "unemployment_by_year": {str(LFS_YEAR): rates["unemployment"]},
                "median_wage": self.district_wages["all"], **g, "gdp_population": int(g["gdp_population"]),
                "yields": yields_of(jobs["jobs"], g["gdp"])}

    def district(self, code, row):
        """`row` is the district's name in the survey."""
        jobs = self.jobs[code]
        return {**jobs, "unemployment": self.rates[row]["unemployment"], "unemployment_year": LFS_YEAR,
                "median_wage": self.district_wages[code], "yields": yields_of(jobs["jobs"])}

    def city(self, code):
        labour = self.cities.get(code, {})
        has = labour.get("unemployment") is not None
        return {"employed": labour.get("employed"), "unemployment": labour.get("unemployment"),
                "unemployment_year": LFS_YEAR if has else None,
                "employed_population": self.people.get(str(code)) if labour else None, "median_wage": self.wage(str(code)),
                "workplace_jobs": self.workplace.get(code)}

    def wage(self, authority):
        name = self.names.get(authority)
        table = self.council_wages if authority in self.councils and self.councils[authority] == name and name not in \
            self.local_wages else self.local_wages
        return table.get(WAGE_NAMES.get(name, name))

    def authority(self, code):
        """Employment and unemployment are the city's own where the survey gives them, else its sub-district's."""
        own = self.cities.get(int(code))
        area = own or self.rates.get(SUB_DISTRICTS.get(self.sub_district.get(code)), {})
        return {"wage": self.wage(code), "employment": area.get("employment"), "unemployment": area.get("unemployment"),
                "labour_area": None if not area else "Own figure" if own else
                SUB_DISTRICTS[self.sub_district[code]].replace("HaSharon", "Sharon")}


def national_workplace_jobs():
    """The jobs of the seven regions added up, which a city's are compared with. Jobs CBS could place in no region are not
    in them."""
    regions = workplace_jobs("jobs/employee_jobs_districts_2024.json", {})
    if len(regions) != 7:
        raise ValueError("the series of employee jobs should have seven regions")
    parts = {key: [r["industries"][key] for r in regions.values()] for key, _ in JOB_INDUSTRIES.values()}
    return {"year": JOBS_YEAR, "total": sum(r["total"] for r in regions.values()),
            "industries": {k: sum(v) for k, v in parts.items()},
            "labels": dict(JOB_INDUSTRIES.values())}


def nation_texts():
    """The keys of nation.json that name the sources, the yields and the industries."""
    lfs = f"CBS Labour Force Survey {LFS_YEAR}"
    return {"gdp_vintage": "CBS Statistical Abstract 2026, tables 11.2 and 11.3 (GDP of 2025, current prices)",
            "employed_year": LFS_YEAR, "employed_vintage": lfs, "unemployment_vintage": f"{lfs}, annual average",
            "wage_year": WAGE_YEAR, "wage_vintage": f"National Insurance Institute, survey 326 ({WAGE_YEAR})",
            "gdp_industries": {key: label for key, label in GDP_INDUSTRIES.values()},
            "yields": [{"key": k, "icon": f"y-{k}", "emoji": emoji, "label": label, "color": color,
                        "unit": "ils" if k == "gold" else "workers", "industries": YIELD_INDUSTRIES.get(k, []),
                        "description": text} for k, emoji, label, color, text in YIELD_TEXT],
            "industries": {k: label for k, (label, _) in INDUSTRIES.items()},
            "workplace_jobs": national_workplace_jobs()}


WAGE_TEXT = (f"Median gross wage of employees per month worked, {WAGE_YEAR}, by where they are registered as living. "
             "Half earn less. Part-time workers count, the self-employed do not.")
SURVEY_TEXT = (f"Labour Force Survey {LFS_YEAR}. The city's own figure where CBS publishes one (50,000 residents or more), "
               "otherwise that of its whole sub-district.")
COUNTY_FIELDS = [
    ("wage", "Median wage", "usd", "₪ a month", WAGES,
     f"{WAGE_TEXT} Blank where the survey has no row: places of fewer than 2,000 residents."),
    ("employment", "Employment rate", "pct", "% of people aged 15+", LFS, f"Employed ÷ people aged 15 or over. {SURVEY_TEXT}"),
    ("unemployment", "Unemployment", "pct", "% of the labour force", LFS, f"Unemployed ÷ labour force. {SURVEY_TEXT}"),
    ("labour_area", "Employment figures of", "text", None, LFS,
     "The area the employment and unemployment rates describe: the authority itself, or its sub-district."),
]


def lenses(lens, where):
    """The three economy lenses; `lens` is lenses_doc's builder."""
    return [
        lens("wage", "Median wage", "l-income", "💵", "₪ a month", "usd",
             ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"], WAGES,
             f"{WAGE_TEXT} In {where}.", group="economy"),
        lens("employment", "Employment rate", "l-people", "🛠️", "% of people aged 15+", "pct",
             ["#1b1035", "#2c4a7c", "#2f8f8b", "#7cc36a", "#f3e96b"], LFS,
             f"Employed ÷ people aged 15 or over, in {where}. {SURVEY_TEXT}", group="economy",
             note="Most authorities show their sub-district's figure. The Golan has none of its own."),
        lens("unemployment", "Unemployment", "l-poverty", "📉", "% of the labour force", "pct",
             ["#1d3b2a", "#3f7a4a", "#a9c46a", "#f0d58a", "#e0894f", "#b23a2e"], LFS,
             f"Unemployed ÷ labour force, in {where}. {SURVEY_TEXT}", group="economy",
             note="Most authorities show their sub-district's figure. The Golan has none of its own."),
    ]
