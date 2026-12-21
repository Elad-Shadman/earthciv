"""Australia edition: the economy (Gold = GSP, workers by industry, unemployment, income, housing) and its readers.

pipeline/australia.py calls in here. This module never imports pipeline.australia (it runs as `python -m
pipeline.australia`, so that would load it twice); what it needs is passed in. docs/AUSTRALIA.md repeats every rule.

* Gold = Gross State Product in current Australian dollars, financial year 2025-26 (ABS 5220.0 State Accounts, Table 1),
  for the 8 states and territories; Australia = their sum (equal to GDP). `gdp_population` is GSP divided by the ABS's
  own GSP per capita, so per-person GSP is the ABS figure. The ABS publishes no GDP below the state, so cities and LGAs
  have none (null).
* Food, Production, Science, Culture = 2021 Census workers by ANZSIC industry division where they live (GCP G54),
  for Australia, states, cities (SUA) and LGAs: counts, not estimates.
* Unemployment: states and Australia = ABS Labour Force annual average of the original monthly series for calendar 2025;
  LGAs = DEWR SALM smoothed rate, June quarter 2026; cities = none from a survey (SUAs do not nest in LGAs), so their
  2021 Census rate is kept as `unemployment_census` (every area carries one).
* Income = 2021 Census median total household income (weekly, G02) times 52, labelled as the 2020-21 census figure
  (`income_year` 2021); rent = median weekly rent (G02), as published.
"""

from __future__ import annotations

import math
from collections import defaultdict

from .australia_read import SOURCE_DIR, abs_time_series, census_table, excel_year, number, read_csv, sdmx_rows
from .build.cities import PEERS

CENSUS_YEAR = 2021
LF_YEAR = 2025  # calendar year averaged from the monthly Labour Force (original series)
SALM_PERIOD = "Jun-26"  # the last quarter of the SALM file
SALM_YEAR = 2026
WEEKS = 52
ABS = "Australian Bureau of Statistics (ABS)"

# key (the U.S./Canadian industry keys, so the icons resolve) -> (label, G54 persons column, State Accounts division)
INDUSTRIES = {
    "agriculture": ("Agriculture, forestry & fishing", "P_Ag_For_Fshg_Tot", "Agriculture, forestry and fishing (A)"),
    "mining": ("Mining", "P_Mining_Tot", "Mining (B)"),
    "manufacturing": ("Manufacturing", "P_Manufact_Tot", "Manufacturing (C)"),
    "utilities": ("Electricity, gas, water & waste services", "P_El_Gas_Wt_Waste_Tot",
                  "Electricity, gas, water and waste services (D)"),
    "construction": ("Construction", "P_Constru_Tot", "Construction (E)"),
    "wholesale": ("Wholesale trade", "P_WhlesaleTde_Tot", "Wholesale trade (F)"),
    "retail": ("Retail trade", "P_RetTde_Tot", "Retail trade (G)"),
    "accommodation": ("Accommodation & food services", "P_Accom_food_Tot", "Accommodation and food services (H)"),
    "transportation": ("Transport, postal & warehousing", "P_Trans_post_wrehsg_Tot",
                       "Transport, postal and warehousing (I)"),
    "information": ("Information media & telecommunications", "P_Info_media_teleco_Tot",
                    "Information, media and telecommunications (J)"),
    "finance": ("Financial & insurance services", "P_Fin_Insur_Tot", "Financial and insurance services (K)"),
    "real_estate": ("Rental, hiring & real estate services", "P_RtnHir_REst_Tot",
                    "Rental, hiring and real estate services (L)"),
    "professional": ("Professional, scientific & technical services", "P_Pro_scien_tec_Tot",
                     "Professional, scientific and technical services (M)"),
    "admin": ("Administrative & support services", "P_Admin_supp_Tot", "Administrative and support services (N)"),
    "public_admin": ("Public administration & safety", "P_Public_admin_sfty_Tot", "Public administration and safety (O)"),
    "education": ("Education & training", "P_Educ_trng_Tot", "Education and training (P)"),
    "health": ("Health care & social assistance", "P_HlthCare_SocAs_Tot", "Health care and social assistance (Q)"),
    "arts": ("Arts & recreation services", "P_Art_recn_Tot", "Arts and recreation services (R)"),
    "other": ("Other services", "P_Oth_scs_Tot", "Other services (S)"),
}
GDP_EXTRA = {"dwellings": "Ownership of dwellings"}  # State Accounts' imputed rent of owner-occupiers: its own line
YIELD_INDUSTRIES = {"food": ["agriculture"], "production": ["manufacturing", "construction", "mining"],
                    "science": ["professional", "information"], "culture": ["arts"]}
STATES = ["1", "2", "3", "4", "5", "6", "7", "8"]
STATE_NAMES = {"1": "New South Wales", "2": "Victoria", "3": "Queensland", "4": "South Australia",
               "5": "Western Australia", "6": "Tasmania", "7": "Northern Territory", "8": "Australian Capital Territory"}
LF_REGIONS = {"AUS": "AUS", **{s: s for s in STATES}}

WORKERS_NOTE = ("2021 Census, employed people aged 15+ by industry of employment (ANZSIC 2006 divisions, table G54), "
                "counted where they live.")
YIELDS = [
    {"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f", "unit": "workers",
     "industries": YIELD_INDUSTRIES["food"],
     "description": "Workers in agriculture, forestry and fishing. " + WORKERS_NOTE},
    {"key": "production", "icon": "y-production", "emoji": "⚙️", "label": "Production", "color": "#d9823b",
     "unit": "workers", "industries": YIELD_INDUSTRIES["production"],
     "description": "Workers in manufacturing, construction and mining. " + WORKERS_NOTE},
    {"key": "gold", "icon": "y-gold", "emoji": "💰", "label": "Gold", "color": "#f2c94c", "unit": "aud",
     "industries": [],
     "description": "Gross State Product in current Australian dollars, financial year 2025-26 (ABS State Accounts). "
                    "Australia's figure is the sum of the states and territories, which equals GDP. The ABS publishes "
                    "no GDP for cities or Local Government Areas, so they have none."},
    {"key": "science", "icon": "y-science", "emoji": "🔬", "label": "Science", "color": "#4fa3e0", "unit": "workers",
     "industries": YIELD_INDUSTRIES["science"],
     "description": "Workers in professional, scientific and technical services and in information media and "
                    "telecommunications. " + WORKERS_NOTE},
    {"key": "culture", "icon": "y-culture", "emoji": "🎭", "label": "Culture", "color": "#b07ce0", "unit": "workers",
     "industries": YIELD_INDUSTRIES["culture"],
     "description": "Workers in arts and recreation services (museums, performing arts, sport, gambling). "
                    + WORKERS_NOTE},
]


def register_sources(source):
    """Nothing to add: every input is declared in pipeline/australia_inputs.py."""


# ------------------------------------------------------------------------------------------------ readers
def state_accounts():
    """({state code or 'AUS': GSP $}, {code: GSP per capita $}, {code: {industry key: GVA $}}, financial year end)."""
    meta, data = abs_time_series(SOURCE_DIR / "state_accounts/5220001_Annual_Gross_State_Product_All_States.xlsx")
    by_name = {v: k for k, v in STATE_NAMES.items()}
    gsp, per = {}, {}
    year = None
    for sid, m in meta.items():
        d = (m["description"] or "").strip()
        name = d.split(" ;")[0].strip()
        if name not in by_name or "Percentage" in d or sid not in data:
            continue
        last = max(data[sid])
        year = year or excel_year(last)
        if d.endswith("Gross state product: Current prices ;"):
            gsp[by_name[name]] = data[sid][last] * 1e6
        elif d.endswith("Gross state product per capita: Current prices ;"):
            per[by_name[name]] = data[sid][last]
    files = dict(zip(STATES + ["AUS"], ["5220002_Annual_NSW", "5220003_Annual_VIC", "5220004_Annual_QLD",
                                        "5220005_Annual_SA", "5220006_Annual_WA", "5220007_Annual_TAS",
                                        "5220008_Annual_NT", "5220009_Annual_ACT", "5220010_Annual_AUS"]))
    gva = {}
    division = {v[2]: k for k, v in INDUSTRIES.items()}
    division["Ownership of dwellings"] = "dwellings"
    for code, name in files.items():
        out = {}
        path = SOURCE_DIR / f"state_accounts/{name}.xlsx"
        from .australia_read import sheet_names
        for sheet in [n for n, _ in sheet_names(path) if n.startswith("Data")]:
            meta, data = abs_time_series(path, sheet)
            for sid, m in meta.items():
                d = (m["description"] or "").strip()
                if d.endswith("Industry gross value added: Current prices ;") and sid in data:
                    key = division.get(d.split(" ;")[0].strip())
                    if key:
                        last = max(data[sid])
                        if excel_year(last) == year:
                            out[key] = data[sid][last] * 1e6
                    elif d.startswith("Total all industries ;"):
                        out["_total"] = data[sid][max(data[sid])] * 1e6
        gva[code] = out
    gsp["AUS"] = sum(gsp[s] for s in STATES)
    return gsp, per, gva, year


def labour_force():
    """{(region, year): {"rate", "lf", "unemployed"}} annual averages of the original monthly series (persons 15+), for
    calendar years, and for the SALM window (July 2025 to June 2026) under the key year SALM_YEAR."""
    acc = defaultdict(lambda: defaultdict(list))
    for r in sdmx_rows("labour/lf_states.csv"):
        if r["TSEST"] != "10" or r["SEX"] != "3":
            continue
        y, m = (int(v) for v in r["TIME_PERIOD"].split("-"))
        v = number(r["OBS_VALUE"])
        if v is None:
            continue
        acc[(r["REGION"], y)][r["MEASURE"]].append(v)
        if (y == SALM_YEAR and m <= 6) or (y == SALM_YEAR - 1 and m >= 7):
            acc[(r["REGION"], "salm")][r["MEASURE"]].append(v)
    out = {}
    for (region, y), m in acc.items():
        if len(m.get("M9", [])) != 12 or len(m.get("M6", [])) != 12:
            continue  # only complete years
        lf, un = sum(m["M9"]) / 12 * 1000, sum(m["M6"]) / 12 * 1000
        out[(region, SALM_YEAR if y == "salm" else y)] = {"rate": round(un / lf, 4), "lf": round(lf), "unemployed": round(un)}
    return out


def salm():
    """{LGA 2025 code: {"rate", "unemployed", "lf"}} for SALM_PERIOD; '-' (unavailable) is left out."""
    rows = read_csv("labour/salm_lga_asgs2025_jun2026.csv", skip=2)
    header = [h.strip() for h in rows[0]]
    col = header.index(SALM_PERIOD)
    out = defaultdict(dict)
    keys = {"Smoothed unemployment rate (%)": "rate", "Smoothed unemployment (persons)": "unemployed",
            "Smoothed labour force (persons)": "lf"}
    for r in rows[1:]:
        if len(r) <= col or r[0].strip() not in keys:
            continue
        v = number(r[col])
        if v is not None:
            out[r[2].strip()][keys[r[0].strip()]] = v
    return {k: {"rate": round(v["rate"] / 100, 4), "unemployed": v.get("unemployed"), "lf": v.get("lf")}
            for k, v in out.items() if "rate" in v}


def regional_latest(measures, file="regional/regional_lga2021.csv", geo="LGA_2021"):
    """{measure: {code: (year, value)}} with each code's latest year, from an ABS Data by Region file."""
    out = {m: {} for m in measures}
    import csv
    with (SOURCE_DIR / file).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            m = r["MEASURE"]
            if m not in out:
                continue
            v = number(r["OBS_VALUE"])
            if v is None:
                continue
            code = r[geo]
            y = int(r["TIME_PERIOD"][:4])
            if code not in out[m] or out[m][code][0] < y:
                out[m][code] = (y, v)
    return out


# ------------------------------------------------------------------------------------------------ census rows
class Census:
    """2021 Census figures of any area: geography `geo` (AUS, STE, SUA, LGA) and its code as in the DataPack."""

    def __init__(self):
        self.t = {}

    def get(self, table, geo, code):
        key = (table, geo)
        if key not in self.t:
            self.t[key] = census_table("GCP", geo, table)
        return self.t[key].get(code)

    def profile(self, geo, code):
        """The census part of an area's figures, or None when the DataPack has no row for it."""
        g01, g02 = self.get("G01", geo, code), self.get("G02", geo, code)
        if g01 is None:
            return None
        g43, g54 = self.get("G43", geo, code) or {}, self.get("G54", geo, code) or {}
        g37, g49 = self.get("G37", geo, code) or {}, self.get("G49", geo, code) or {}
        g22 = self.get("G22", geo, code) or {}
        jobs = {k: int(g54[col]) for k, (_, col, _) in INDUSTRIES.items() if col in g54}
        employed = g54.get("P_Tot_Tot")
        lf = g43.get("lfs_Tot_LF_P")
        unemployed = g43.get("lfs_Unmplyed_lookng_for_wrk_P")
        born_au, born_os = g01.get("Birthplace_Australia_P"), g01.get("Birthplace_Elsewhere_P")
        fifteen = g43.get("P_15_yrs_over_P")
        degree = sum(g49.get(c, 0) for c in ("P_PGrad_Deg_Total", "P_GradDip_and_GradCert_Total", "P_BachDeg_Total"))
        tenure_total = (g37.get("Total_Total") or 0) - (g37.get("Ten_type_NS_Total") or 0)
        owners = (g37.get("O_OR_Total") or 0) + (g37.get("O_MTG_Total") or 0)
        income_week = (g02 or {}).get("Median_tot_hhd_inc_weekly")
        served = g22.get("P_Tot_Tot", 0) - g22.get("P_NS_Tot", 0)
        return {
            "census_population": int(g01["Tot_P_P"]),
            "jobs": jobs, "employed": int(employed) if employed else None,
            "unemployment_census": round(unemployed / lf, 4) if lf else None,
            "census_lf": int(lf) if lf else None,
            "median_income": round(income_week * WEEKS) if income_week else None,
            "median_income_weekly": income_week,
            "median_rent": (g02 or {}).get("Median_rent_weekly") or None,
            "median_age": (g02 or {}).get("Median_age_persons"),
            "median_mortgage": (g02 or {}).get("Median_mortgage_repay_monthly") or None,
            "foreign_born": round(born_os / (born_au + born_os), 4) if born_au and born_os is not None else None,
            "bachelors": round(degree / fifteen, 4) if fifteen and g49 else None,
            "homeownership": round(owners / tenure_total, 4) if tenure_total > 0 else None,
            "veterans": int(g22["P_Prev_ADF_Ncs_Tot"]) if "P_Prev_ADF_Ncs_Tot" in g22 else None,
            "veterans_pct": round(g22["P_Prev_ADF_Ncs_Tot"] / served, 4) if served > 0 else None,
            "armed_forces": int(g22["P_Current_ADF_Regular_Tot"] + g22["P_Current_ADF_Reserves_Tot"])
            if "P_Current_ADF_Regular_Tot" in g22 else None,
            "armed_forces_regular": int(g22["P_Current_ADF_Regular_Tot"]) if "P_Current_ADF_Regular_Tot" in g22 else None,
            "armed_forces_pct": round((g22["P_Current_ADF_Regular_Tot"] + g22["P_Current_ADF_Reserves_Tot"]) / served, 4)
            if served > 0 else None,
            "population_15": int(fifteen) if fifteen else None,
        }


def yields_of(jobs, gdp):
    if not jobs:
        return {"food": None, "production": None, "gold": gdp, "science": None, "culture": None}
    return {k: sum(jobs.get(i, 0) for i in YIELD_INDUSTRIES[k]) for k in ("food", "production", "science", "culture")} \
        | {"gold": gdp}


class Economy:
    def __init__(self):
        self.census = Census()
        self.gsp, self.gsp_per, self.gva, self.gdp_fy = state_accounts()
        self.lf = labour_force()
        self.salm = salm()

    def area(self, geo, code, gdp=None, gdp_population=None, gdp_by_industry=None):
        """Economic fields of one area (census row `geo`/`code`)."""
        p = self.census.profile(geo, code) or {}
        jobs = p.get("jobs") or None
        out = {
            "census_population": p.get("census_population"), "employed": p.get("employed"), "jobs": jobs,
            "median_income": p.get("median_income"), "median_rent": p.get("median_rent"), "home_value": None,
            "rent_burden": None, "unemployment": None, "unemployment_year": None,
            "unemployment_census": p.get("unemployment_census"),
            "gdp": gdp, "gdp_year": self.gdp_fy if gdp is not None else None,
            "gdp_population": gdp_population if gdp is not None else None,
            "median_age": p.get("median_age"), "bachelors": p.get("bachelors"),
            "foreign_born": p.get("foreign_born"), "homeownership": p.get("homeownership"),
            "veterans": p.get("veterans"), "veterans_pct": p.get("veterans_pct"),
            "armed_forces": p.get("armed_forces"), "armed_forces_pct": p.get("armed_forces_pct"),
        }
        if gdp_by_industry:
            out["gdp_by_industry"] = gdp_by_industry
            out["gdp_basic"] = round(sum(gdp_by_industry.values()))
            out["gdp_industry_year"] = self.gdp_fy
        out["yields"] = yields_of(jobs, gdp)
        return out

    def state_fields(self, code):
        gdp = round(self.gsp[code])
        by = {k: round(v) for k, v in self.gva[code].items() if not k.startswith("_")}
        out = self.area("STE", code, gdp, round(self.gsp[code] / self.gsp_per[code]), by)
        lf = self.lf.get((code, LF_YEAR))
        out["unemployment"] = lf["rate"] if lf else None
        out["unemployment_year"] = LF_YEAR if lf else None
        return out

    def nation_fields(self):
        by = {k: round(v) for k, v in self.gva["AUS"].items() if not k.startswith("_")}
        pop = sum(self.gsp[s] / self.gsp_per[s] for s in STATES)
        out = self.area("AUS", "AUS", round(self.gsp["AUS"]), round(pop), by)
        lf = self.lf[("AUS", LF_YEAR)]
        out["unemployment"] = lf["rate"]
        out["unemployment_year"] = LF_YEAR
        out["unemployment_by_year"] = {str(y): self.lf[("AUS", y)]["rate"] for y in (2021, LF_YEAR, SALM_YEAR)
                                       if ("AUS", y) in self.lf}
        out["unemployment_census"] = out.get("unemployment_census")
        return out

    def city_fields(self, sua):
        return self.area("SUA", sua)

    def lga_fields(self, code21, code25):
        out = self.area("LGA", code21) if code21 else self.area("LGA", "__none__")
        s = self.salm.get(code25)
        out["unemployment"] = s["rate"] if s else None
        out["unemployment_year"] = SALM_YEAR if s else None
        return out

    def nation_meta(self):
        fy = f"{self.gdp_fy - 1}-{str(self.gdp_fy)[2:]}"
        return {
            "gdp_vintage": f"ABS Australian National Accounts: State Accounts, {fy} (current prices, A$)",
            "gdp_financial_year": fy,
            "unemployment_vintage": (f"ABS Labour Force, {LF_YEAR} annual average (original series); LGAs: DEWR SALM "
                                     f"smoothed, June quarter {SALM_YEAR}"),
            "census_vintage": "2021 Census of Population and Housing", "census_year": CENSUS_YEAR,
            "income_year": CENSUS_YEAR, "income_vintage": "2021 Census (median weekly household income × 52)",
            "gdp_industries": {**{k: v[0] for k, v in INDUSTRIES.items()}, **GDP_EXTRA},
            "industries": {k: v[0] for k, v in INDUSTRIES.items()},
        }


def add_ranks(states, places):
    """States: yield ranks. Cities: ranks of population, GDP, GDP per person, growth and the yields, and peers."""
    def rank(items, value):
        have = sorted((i for i in items if value(i) is not None), key=lambda i: -value(i))
        return {id(i): r for r, i in enumerate(have, 1)}

    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["gdp_population"] if c.get("gdp") is not None and c.get("gdp_population") else None
        return c.get(key) if key in ("population", "gdp", "growth") else (c.get("yields") or {}).get(key)

    for s in states:
        s["ranks"] = {}
        for key in ("food", "production", "gold", "science", "culture"):
            pass
    for key in ("food", "production", "gold", "science", "culture"):
        ranked = rank(states, lambda s, key=key: (s.get("yields") or {}).get(key))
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
