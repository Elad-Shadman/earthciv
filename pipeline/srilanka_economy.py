"""Sri Lanka edition: the economy (Gold = GDP, workers by industry, unemployment, household income, poverty) and its
lenses and the DS-division table (counties.json).

pipeline/srilanka.py calls in here; this module never imports it. Rules, all repeated in docs/SRILANKA.md:

* Gold = GDP at current market prices in rupees (CBSL Provincial GDP, 2024 provisional, base 2015). Provinces and the
  nation are CBSL's figures; Sri Lanka's GDP is the sum of the nine provinces, which equals CBSL's national column.
  CBSL publishes nothing below the province, so a district's GDP is an estimate: each of its province's three
  sectors (agriculture, industry, services) is shared over the province's districts by the district's workers in that
  sector (LFS 2025, Table 13), and the part CBSL does not allocate to sectors (taxes less subsidies) by population.
  A DS division takes its district's GDP by population share (2024 census). Cities sum their parts.
* Citizens = employed persons (LFS 2025): by district for the three sectors (Table 13) and by province for 17
  industry groups (Table 15). A district's industry figure is its sector total shared by its province's mix of
  industries inside that sector, and a DS division's is its district's by population share: estimates. The
  district and province totals are the survey's. nation.json `employed_year` is 2025; each area's
  `employed_population` is its mid-year 2025 population (DCS, 2024-census based), so a share of residents divides
  figures of one year.
* Unemployment = LFS 2025: districts Table 5.3, provinces Table 5.6, Sri Lanka 3.9%. DS divisions take their
  district's rate; a city made of parts of several districts takes the population-weighted mean of their rates.
* Income = HIES 2019 median monthly household income (Table 01) by district, province and nation; poverty = the
  poverty headcount ratio of 2019 (Statistical Abstract Table 4.6) by district.
* Ethnicity and religion never enter anything in here.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict

from .build.cities import PEERS
from .core.paths import RAW
from .srilanka_extract import read_xlsx

SOURCE_DIR = RAW / "srilanka"
EXTRACTED = SOURCE_DIR / "extracted"
LFS_YEAR = 2025
HIES_YEAR = 2019
POVERTY_SURVEY = "2019"
GDP_UNIT = "Rs., current market prices"
PROVINCE_COLUMNS = {"B": "LK1", "C": "LK2", "D": "LK3", "E": "LK4", "F": "LK5", "G": "LK6", "H": "LK7", "I": "LK8",
                    "J": "LK9"}
SECTORS = ("agriculture", "industry", "services")
GDP_INDUSTRIES = {"agriculture": "Agriculture", "industry": "Industry", "services": "Services"}

# key (the other editions' keys, so the industry icons resolve) -> (label, LFS Table 15 codes, LFS sector)
INDUSTRIES = {
    "agriculture": ("Agriculture, forestry & fishing", ["1"], "agriculture"),
    "mining": ("Mining & quarrying", ["2"], "industry"),
    "manufacturing": ("Manufacturing", ["3"], "industry"),
    "construction": ("Construction, electricity, gas & water", ["6"], "industry"),
    "retail": ("Wholesale & retail trade", ["7"], "services"),
    "transportation": ("Transportation & storage", ["8"], "services"),
    "accommodation": ("Accommodation & food service", ["9"], "services"),
    "information": ("Information & communication", ["10"], "services"),
    "finance": ("Finance & insurance", ["11"], "services"),
    "professional": ("Professional, scientific & technical", ["13"], "services"),
    "admin": ("Administrative & support services", ["14"], "services"),
    "public_admin": ("Public administration & defence", ["15"], "services"),
    "education": ("Education", ["16"], "services"),
    "health": ("Health & social work", ["17"], "services"),
    "other": ("Other services & households", ["19", "20"], "services"),
    "real_estate": ("Real estate, arts & recreation", ["other"], "services"),
}
YIELD_INDUSTRIES = {"food": ["agriculture"], "production": ["manufacturing", "construction", "mining"],
                    "science": ["professional", "information"], "culture": ["accommodation"]}
WORKERS_NOTE = ("Employed persons from the Labour Force Survey 2025 (DCS), counted where they live. The survey gives "
                "districts three sectors and provinces 17 industry groups, so a district's industry figure shares its "
                "sector by its province's mix, and a DS division takes its district's by population: an estimate. ")
YIELDS = [
    {"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f", "unit": "workers",
     "industries": YIELD_INDUSTRIES["food"],
     "description": "Workers in agriculture, forestry and fishing (paddy, tea, rubber, coconut, fisheries). "
                    + WORKERS_NOTE},
    {"key": "production", "icon": "y-production", "emoji": "⚙️", "label": "Production", "color": "#d9823b",
     "unit": "workers", "industries": YIELD_INDUSTRIES["production"],
     "description": "Workers in manufacturing (garments, food and tea processing), construction with electricity, gas "
                    "and water, and mining & quarrying. " + WORKERS_NOTE},
    {"key": "gold", "icon": "y-gold", "emoji": "💰", "label": "Gold", "color": "#f2c94c", "unit": "lkr",
     "industries": [],
     "description": "GDP at current market prices in rupees, 2024 (provisional; Central Bank of Sri Lanka, Provincial "
                    "GDP). Provinces and the nation are CBSL's. CBSL publishes no GDP below the province, so districts, "
                    "DS divisions and cities are estimates: each sector of the province shared by the district's "
                    "workers in it, then by population."},
    {"key": "science", "icon": "y-science", "emoji": "🔬", "label": "Science", "color": "#4fa3e0", "unit": "workers",
     "industries": YIELD_INDUSTRIES["science"],
     "description": "Workers in professional, scientific & technical activities and in information & communication. "
                    + WORKERS_NOTE},
    {"key": "culture", "icon": "y-culture", "emoji": "🎭", "label": "Culture", "color": "#b07ce0", "unit": "workers",
     "industries": YIELD_INDUSTRIES["culture"],
     "description": "Workers in accommodation and food service, the trade that serves visitors: the Labour Force "
                    "Survey prints arts, entertainment and recreation only together with real estate, so they cannot "
                    "be counted on their own. " + WORKERS_NOTE},
]


def industry_labels():
    return {k: label for k, (label, _, _) in INDUSTRIES.items()}


# ------------------------------------------------------------------------------------------------- reading
def read_csv(name):
    with (EXTRACTED / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def number(text):
    text = (text or "").strip().replace(",", "")
    if text in ("", "-", ".."):
        return None
    return float(text)


def read_pgdp():
    """(year, {adm1 or 'LK': {agriculture, industry, services, gdp}} in Rs. million, status) for the latest year."""
    rows = next(read_xlsx(SOURCE_DIR / "economy/PGDP_current_market_price_20250205.xlsx"))[1]
    header = next(r for r in rows if (r.get("B") or "").strip() == "Western")
    if {c: (header.get(c) or "").strip() for c in PROVINCE_COLUMNS} != {
            "B": "Western", "C": "Central", "D": "Southern", "E": "Northern", "F": "Eastern", "G": "North Western",
            "H": "North Central", "I": "Uva", "J": "Sabaragamuwa"} or (header.get("K") or "").strip() != "Sri Lanka":
        raise ValueError("CBSL provincial GDP: the province columns have moved")
    blocks, year, status = {}, None, None
    for r in rows:
        label = (r.get("A") or "").strip()
        if label[:4].isdigit() and not any((r.get(c) or "").strip() for c in "BCDEFGHIJK"):
            year = int(label[:4])
            status = "provisional" if "(c)" in label else "revised" if "(b)" in label else None
            blocks[year] = {"status": status, "rows": {}}
            continue
        key = ("agriculture" if label == "Agriculture" else "industry" if label == "Industry" else
               "services" if label == "Services" else "gdp" if label.startswith("Gross Domestic Product") else None)
        if key and year:
            for col, pcode in {**PROVINCE_COLUMNS, "K": "LK"}.items():
                blocks[year]["rows"].setdefault(pcode, {})[key] = float(r[col])
    year = max(blocks)
    return year, blocks[year]["rows"], blocks[year]["status"]


def midyear_2025():
    """{adm2: people} mid-year 2025 (DCS, provisional, 2024-census based), the year of the labour survey."""
    return {r["pcode"]: round(float(r["total_thousands"]) * 1000) for r in read_csv("midyear_population_district.csv")
            if r["year"] == str(LFS_YEAR) and r["pcode"] != "LK"}


# --------------------------------------------------------------------------------------------- the economy
def whole(v):
    return None if v is None else round(v)


def yields_of(jobs, gdp):
    if not jobs:
        return {"food": None, "production": None, "gold": gdp, "science": None, "culture": None}
    return {key: sum(jobs.get(k, 0) for k in YIELD_INDUSTRIES[key]) for key in ("food", "production", "science",
                                                                                 "culture")} | {"gold": gdp}


class Economy:
    """The economy on the 339 DS divisions, the 25 districts, the 9 provinces and the nation."""

    def __init__(self, props, persons):
        self.props, self.persons = props, persons
        self.codes = [p["adm3_pcode"] for p in props]
        self.district_of = {p["adm3_pcode"]: p["adm2_pcode"] for p in props}
        self.province_of_district = {p["adm2_pcode"]: p["adm1_pcode"] for p in props}
        self.district_people = defaultdict(int)
        for c in self.codes:
            self.district_people[self.district_of[c]] += persons[c]
        self.province_people = defaultdict(int)
        for d, n in self.district_people.items():
            self.province_people[self.province_of_district[d]] += n
        self.districts_in = defaultdict(list)
        for d in sorted(self.district_people):
            self.districts_in[self.province_of_district[d]].append(d)
        self.midyear = midyear_2025()
        self._labour()
        self._gdp()
        self._household()

    # --- labour force survey 2025
    def _labour(self):
        t13 = {r["adm2_pcode"]: r for r in read_csv("lfs2025_t13_employment_district.csv") if r["sex"] == "both"}
        self.district_sector = {d: {s: float(t13[d][s]) for s in SECTORS} for d in self.district_people}
        self.national_employed = float(t13["LK"]["employed"])
        by_code = defaultdict(dict)
        for r in read_csv("lfs2025_t15_industry_province.csv"):
            by_code[r["adm1_pcode"]][r["code"]] = float(r["employed"])
        self.province_jobs = {}
        for p, codes in by_code.items():
            self.province_jobs[p] = {k: sum(codes[c] for c in cs) for k, (_, cs, _) in INDUSTRIES.items()}
        # each district: its sector totals shared by the province's industry mix within the sector
        self.district_jobs = {}
        for d, sectors in self.district_sector.items():
            mix = self.province_jobs[self.province_of_district[d]]
            jobs = {}
            for sector in SECTORS:
                keys = [k for k, v in INDUSTRIES.items() if v[2] == sector]
                inside = sum(mix[k] for k in keys)
                for k in keys:
                    jobs[k] = sectors[sector] * mix[k] / inside if inside else 0.0
            self.district_jobs[d] = jobs
        self.unemployment_district = {r["adm2_pcode"]: round(float(r["unemployment_rate_pct"]) / 100, 4)
                                      for r in read_csv("lfs2025_t5_3_unemployment_district.csv")}
        self.unemployment_province = {r["adm1_pcode"]: round(float(r["unemployment_rate_pct"]) / 100, 4)
                                      for r in read_csv("lfs2025_t5_6_province_status.csv")}
        self.national_unemployment = self.unemployment_district["LK"]

    # --- CBSL provincial GDP
    def _gdp(self):
        self.gdp_year, rows, self.gdp_status = read_pgdp()
        self.province_gdp = {p: rows[p] for p in PROVINCE_COLUMNS.values()}
        self.national_gdp_cbsl = rows["LK"]
        total = sum(r["gdp"] for r in self.province_gdp.values())
        if abs(total - rows["LK"]["gdp"]) > 1:  # Rs. million
            raise ValueError(f"CBSL provinces add to {total}, Sri Lanka is {rows['LK']['gdp']}")
        self.district_gdp = {}
        for p, ds in self.districts_in.items():
            g = self.province_gdp[p]
            by = {}
            for s in SECTORS:
                workers = sum(self.district_sector[d][s] for d in ds)
                for d in ds:
                    share = self.district_sector[d][s] / workers if workers else self.district_people[d] / sum(
                        self.district_people[x] for x in ds)
                    by.setdefault(d, {})[s] = g[s] * share
            rest = g["gdp"] - sum(g[s] for s in SECTORS)  # taxes less subsidies on products, not allocated
            people = sum(self.district_people[d] for d in ds)
            for d in ds:
                self.district_gdp[d] = {**by[d], "gdp": sum(by[d].values()) + rest * self.district_people[d] / people}

    # --- HIES 2019 and poverty 2019
    def _household(self):
        rows = read_csv("hies2019_t01_household_income.csv")
        self.income = {r["pcode"]: (float(r["median_income_rs"]), float(r["mean_income_rs"])) for r in rows if r["pcode"]}
        self.poverty = {r["adm2_pcode"]: number(r["poverty_headcount_pct"]) for r in
                        read_csv("abstract_4_6_poverty_headcount_district.csv") if r["survey"] == POVERTY_SURVEY}

    # --- shares of one DS division
    def share(self, code):
        """The DS division's share of its district's census 2024 population."""
        return self.persons[code] / self.district_people[self.district_of[code]]

    def parts_fields(self, parts):
        """Economic figures of an area made of {adm3: people} parts (a DS division is one part with all its people;
        a council is the people of each division it covers). Counts and GDP are shared by people; rates and incomes
        are the population-weighted means of the districts'."""
        gdp_by, jobs, people = defaultdict(float), defaultdict(float), 0
        employed_pop = 0.0
        weights = defaultdict(float)  # district -> people of the area in it
        for code, n in parts.items():
            d = self.district_of[code]
            f = n / self.district_people[d]
            for k, v in self.district_gdp[d].items():
                gdp_by[k] += v * f
            for k, v in self.district_jobs[d].items():
                jobs[k] += v * f
            employed_pop += self.midyear[d] * f
            weights[d] += n
            people += n
        w = sum(weights.values())
        unemployment = sum(self.unemployment_district[d] * n for d, n in weights.items()) / w
        income = sum(self.income[d][0] * n for d, n in weights.items()) / w
        poverty_parts = [(self.poverty.get(d), n) for d, n in weights.items()]
        poverty = (sum(v * n for v, n in poverty_parts) / w / 100) if all(v is not None for v, _ in poverty_parts) else None
        gdp = round(gdp_by["gdp"] * 1e6)
        by = {s: round(gdp_by[s] * 1e6) for s in SECTORS}
        jobs = {k: round(v) for k, v in jobs.items()}
        fields = {
            "gdp": gdp, "gdp_year": self.gdp_year, "gdp_population": people, "gdp_by_industry": by,
            "gdp_basic": sum(by.values()), "gdp_industry_year": self.gdp_year, "gdp_estimated": list(SECTORS),
            "jobs": jobs, "employed": sum(jobs.values()), "employed_population": round(employed_pop),
            "unemployment": round(unemployment, 4), "unemployment_year": LFS_YEAR,
            "median_income": round(income), "poverty": None if poverty is None else round(poverty, 4),
        }
        fields["yields"] = yields_of(jobs, gdp)
        return fields

    def division(self, code):
        if not hasattr(self, "_divisions"):
            self._divisions = {c: self.parts_fields({c: self.persons[c]}) for c in self.codes}
        return self._divisions[code]

    def district(self, d):
        g = self.district_gdp[d]
        jobs = {k: round(v) for k, v in self.district_jobs[d].items()}
        return {"gdp": round(g["gdp"] * 1e6), "jobs": jobs, "employed": round(sum(self.district_sector[d].values())),
                "unemployment": self.unemployment_district[d], "median_income": self.income[d][0],
                "income_mean": self.income[d][1], "poverty": None if self.poverty.get(d) is None else self.poverty[d] / 100}

    # --- a province
    def state_fields(self, p):
        g = self.province_gdp[p]
        jobs = {k: round(v) for k, v in self.province_jobs[p].items()}
        by = {s: round(g[s] * 1e6) for s in SECTORS}
        fields = {
            "gdp": round(g["gdp"] * 1e6), "gdp_year": self.gdp_year, "gdp_population": self.province_people[p],
            "gdp_by_industry": by, "gdp_basic": sum(by.values()), "gdp_industry_year": self.gdp_year,
            "jobs": jobs, "employed": sum(jobs.values()),
            "employed_population": sum(self.midyear[d] for d in self.districts_in[p]),
            "unemployment": round(self.unemployment_province[p], 4), "unemployment_year": LFS_YEAR,
            "median_income": self.income[p][0],
        }
        fields["yields"] = yields_of(jobs, fields["gdp"])
        return fields

    def nation_fields(self, states):
        """Sri Lanka: the sum of the nine provinces (equal to CBSL's national column), LFS national figures."""
        gdp = sum(s["gdp"] for s in states)
        by = {k: sum(s["gdp_by_industry"][k] for s in states) for k in SECTORS}
        jobs = defaultdict(int)
        for s in states:
            for k, v in s["jobs"].items():
                jobs[k] += v
        fields = {
            "gdp": gdp, "gdp_year": self.gdp_year, "gdp_population": sum(self.province_people.values()),
            "gdp_by_industry": by, "gdp_basic": sum(by.values()), "gdp_industry_year": self.gdp_year,
            "gdp_cbsl": round(self.national_gdp_cbsl["gdp"] * 1e6),
            "jobs": dict(jobs), "employed": sum(jobs.values()), "employed_population": sum(self.midyear.values()),
            "unemployment": self.national_unemployment, "unemployment_year": LFS_YEAR,
            "unemployment_by_year": {str(LFS_YEAR): self.national_unemployment},
            "median_income": self.income["LK"][0],
        }
        fields["yields"] = yields_of(fields["jobs"], gdp)
        return fields

    def nation_meta(self):
        status = f" ({self.gdp_status})" if self.gdp_status else ""
        return {"gdp_vintage": f"CBSL Provincial GDP at current market prices, {self.gdp_year}{status}",
                "gdp_unit": GDP_UNIT,
                "unemployment_vintage": f"Labour Force Survey {LFS_YEAR} (annual)",
                "employed_year": LFS_YEAR, "employed_vintage": f"Labour Force Survey {LFS_YEAR}",
                "income_year": HIES_YEAR, "income_vintage": f"HIES {HIES_YEAR}", "gdp_industries": GDP_INDUSTRIES,
                "industries": industry_labels()}


def add_ranks(states, places):
    """States: rank of each yield (1 = most). Cities: ranks of population, GDP, GDP per person, growth and the yields,
    and the PEERS cities nearest in population (the shape the other editions write)."""
    def rank(items, value):
        have = sorted((i for i in items if value(i) is not None), key=lambda i: (-value(i), -i["population"]))
        return {id(i): r for r, i in enumerate(have, 1)}

    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["gdp_population"] if c.get("gdp") is not None and c.get("gdp_population") else None
        return c.get(key) if key in ("population", "gdp", "growth") else (c.get("yields") or {}).get(key)

    for s in states:
        s["ranks"] = {}
    for key in ("food", "production", "gold", "science", "culture"):
        ranked = rank(states, lambda s, key=key: s["yields"][key])
        for s in states:
            if id(s) in ranked:
                s["ranks"][key] = ranked[id(s)]
    for c in places:
        c["ranks"] = {}
    for key in ("population", "gdp", "gdp_per_capita", "growth", "food", "production", "gold", "science", "culture"):
        ranked = rank(places, lambda c, key=key: value(c, key))
        for c in places:
            c["ranks"][key] = ranked.get(id(c))
    for i, c in enumerate(places):
        near = sorted((abs(math.log(o["population"]) - math.log(c["population"])), j)
                      for j, o in enumerate(places) if j != i)
        c["peers"] = [places[j]["id"] for _, j in near[:PEERS]]


# ---------------------------------------------------------------------------------------------------- lenses
INCOME_RAMP = ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"]
POVERTY_RAMP = ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"]
LAND_RAMPS = {
    "forest": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
    "crop": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
    "developed": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
}
EXTRA_GROUPS = [{"id": "prosperity", "name": "Prosperity"}, {"id": "land", "name": "Land"}]


def merge_groups(groups):
    """Lens groups in display order: People, Prosperity, then the rest as given, Land last."""
    out = []
    for g in groups:
        out.append(g)
        if g["id"] == "people":
            out.append(EXTRA_GROUPS[0])
    return out + [EXTRA_GROUPS[1]]


def lenses(econ, spread, pct, owners, domain):
    """The economic and land lenses. `spread` copies one value per DS division onto the hexes."""
    districts = {d: econ.district(d) for d in econ.district_people}
    by = [districts[econ.district_of[c]] for c in econ.codes]
    note = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."

    def lens(id, name, icon, emoji, unit, fmt, higher, ramp, description, per_division, source, scale="linear",
             group="prosperity", fixed=None):
        values = spread(per_division)
        return {"id": id, "group": group, "name": name, "icon": icon, "emoji": emoji, "unit": unit, "format": fmt,
                "scale": scale, "higher_is": higher, "ramp": ramp, "source": source,
                "description": description + ("" if fixed else note), "domain": fixed or domain(values, scale == "log"),
                "values": values}

    gdp_pc = [d["gdp"] / econ.district_people[econ.district_of[c]] for c, d in zip(econ.codes, by)]
    farm = [d["jobs"]["agriculture"] / d["employed"] for d in by]
    out = [
        lens("income", "Income", "l-income", "💵", "median monthly household income, Rs.", "usd", "good", INCOME_RAMP,
             f"Median monthly household income in {HIES_YEAR} (DCS Household Income and Expenditure Survey, Table 01) "
             "in the district that covers most of the hex. HIES is not published by DS division.",
             [d["median_income"] for d in by], "hies"),
        lens("poverty", "Poverty", "l-poverty", "🥣", "share of people below the official poverty line", "pct", "bad",
             POVERTY_RAMP,
             f"Poverty headcount ratio in {POVERTY_SURVEY} (people in households below the official poverty line; "
             "Statistical Abstract Table 4.6, from HIES 2019 with the 2012/13 line adjusted by the NCPI) in the "
             "district that covers most of the hex.", [d["poverty"] for d in by], "abstract"),
        lens("unemployment", "Unemployment", "l-poverty", "📉", "unemployed ÷ labour force", "pct", "bad", POVERTY_RAMP,
             f"Unemployment rate in {LFS_YEAR} (Labour Force Survey, Table 5.3) in the district that covers most of "
             "the hex. DCS warns that district rates have wide margins of error.",
             [d["unemployment"] for d in by], "lfs"),
        lens("farm_work", "Farm work", "l-farmland", "🌾", "share of employed persons", "pct", "neutral",
             LAND_RAMPS["crop"],
             f"Employed persons in agriculture, forestry and fishing ÷ all employed persons in {LFS_YEAR} (Labour "
             "Force Survey, Table 13), in the district that covers most of the hex.", farm, "lfs", fixed=[0, 1]),
        lens("gdp_pc", "GDP per resident", "l-income", "🏭", f"{GDP_UNIT}, per resident", "usd", "good", INCOME_RAMP,
             f"Estimated district GDP in {econ.gdp_year} ÷ its residents (2024 census). CBSL publishes GDP by "
             "province only: each province's agriculture, industry and services are shared over its districts by "
             "their workers in each sector (LFS 2025), the rest by population. Output is counted where it is "
             "produced and workers where they live, so the split is a model, not a measurement.", gdp_pc, "cbsl_pgdp",
             scale="log"),
    ]
    lands = [("forest", "forest", "Tree cover", "l-forest", "🌳",
              ("Share of the hex's land samples in trees (Sentinel-2 10 m land cover 2025, 7 samples per hex). Tea, "
               "rubber and coconut estates are mostly classed as trees by this map, so this is not natural forest.")),
             ("farmland", "crop", "Cropland", "l-farmland", "🚜",
              "Share of the hex's land samples in cropland, mostly paddy (Sentinel-2 10 m land cover 2025, 7 samples "
              "per hex). Tea, rubber and coconut estates read as trees, not cropland."),
             ("developed", "developed", "Built-up", "l-developed", "🏙️",
              "Share of the hex's land samples in built-up land (Sentinel-2 10 m land cover 2025, 7 samples per hex).")]
    for id, key, name, icon, emoji, text in lands:
        values = [round(pct[key][i] / 100, 3) if owners[i] >= 0 else None for i in range(len(owners))]
        out.append({"id": id, "group": "land", "name": name, "icon": icon, "emoji": emoji, "unit": "share of land",
                    "format": "pct", "scale": "linear", "higher_is": "neutral", "ramp": LAND_RAMPS[key],
                    "source": "esri_cover", "description": text, "domain": [0, 1], "values": values})
    return out


# ------------------------------------------------------------------------------------------- counties.json
def counties_table(econ, props, persons, area_km2, county, cell_of, city_of):
    """counties.json for the 339 DS divisions, in world.json `counties` order, column-oriented (DATA_CONTRACTS.md)."""
    from .srilanka_census import local_authority_split, median_age, single_years

    ages, split = single_years(), local_authority_split()
    est = "an estimate shared from its district by population"
    fields = [
        ("geoid", "DS code", "text", None, "neutral", "cod_ab", "COD-AB P-code of the DS division."),
        ("name", "DS division", "text", None, "neutral", "cod_ab", "Divisional Secretariat division (COD-AB name)."),
        ("district", "District", "text", None, "neutral", "cod_ab", "Administrative district."),
        ("state", "Province", "text", None, "neutral", "cod_ab", "Province."),
        ("population", "Population", "int", "people", "neutral", "census2024", "Census 2024, Table A5."),
        ("land_km2", "Area", "km2", "km²", "neutral", "cod_ab", "Area of the COD-AB boundary (equal-area projection)."),
        ("density", "Density", "float", "people / km²", "neutral", "census2024", "Residents ÷ area."),
        ("median_age", "Median age", "years", "years", "neutral", "census2024", "From single years of age, census 2024."),
        ("urban_council", "In towns", "pct", "share in MC or UC areas", "neutral", "census2024",
         "Residents under a Municipal or Urban Council, census 2024."),
        ("gdp", "GDP", "usd", GDP_UNIT, "good", "cbsl_pgdp", f"{econ.gdp_year}: {est} (see Gold)."),
        ("gdp_per_capita", "GDP per resident", "usd", GDP_UNIT, "good", "cbsl_pgdp",
         f"The district's estimated GDP {econ.gdp_year} ÷ its residents."),
        ("income", "Income", "usd", "median monthly household income, Rs.", "good", "hies",
         f"HIES {HIES_YEAR}, the district's figure."),
        ("poverty", "Poverty", "pct", "poverty headcount ratio", "bad", "abstract", f"{POVERTY_SURVEY}, the district's figure."),
        ("unemployment", "Unemployment", "pct", "unemployed ÷ labour force", "bad", "lfs",
         f"LFS {LFS_YEAR}, the district's rate."),
        ("food", "Food workers", "int", "workers (estimate)", "neutral", "lfs", WORKERS_NOTE.strip()),
        ("production", "Production workers", "int", "workers (estimate)", "neutral", "lfs", WORKERS_NOTE.strip()),
        ("science", "Science workers", "int", "workers (estimate)", "neutral", "lfs", WORKERS_NOTE.strip()),
        ("culture", "Culture workers", "int", "workers (estimate)", "neutral", "lfs", WORKERS_NOTE.strip()),
        ("cbsa", "City", "text", None, "neutral", "census2024", "cities.json id of the council area most of its people live in, if any."),
        ("cell", "Hex", "int", None, "neutral", "cod_ab", "A land hex of the division, nearest its centre."),
    ]
    rows = []
    for i, p in enumerate(props):
        c = p["adm3_pcode"]
        d = econ.division(c)
        district = econ.district(econ.district_of[c])
        people = persons[c]
        rows.append([c, p["adm3_name"], p["adm2_name"], p["adm1_name"], people, round(area_km2[i], 2),
                     round(people / area_km2[i], 1), median_age(ages[c][0]),
                     round((split[c]["MC"] + split[c]["UC"]) / split[c]["total"], 4), d["gdp"],
                     round(district["gdp"] / econ.district_people[econ.district_of[c]]), d["median_income"],
                     d["poverty"], d["unemployment"], d["yields"]["food"], d["yields"]["production"],
                     d["yields"]["science"], d["yields"]["culture"], city_of.get(c), cell_of.get(i)])
    return {"vintage": f"Census {CENSUS_YEAR_TEXT}; CBSL provincial GDP {econ.gdp_year} (shared down); LFS {LFS_YEAR}; "
                       f"HIES {HIES_YEAR}",
            "fields": [{"key": k, "label": label, "format": fmt, "unit": unit, "higher_is": hi, "source": src,
                        "description": desc} for k, label, fmt, unit, hi, src, desc in fields],
            "columns": [f[0] for f in fields], "rows": rows}


CENSUS_YEAR_TEXT = "2024"
