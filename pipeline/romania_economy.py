"""Economy of the Romania edition: yields, jobs, GDP, wages and unemployment (docs/ROMANIA.md, "Economy").

What is exact and what is an estimate:

* **Counties (județe) and the nation** are published figures. Workers by industry are INS's civil employed population
  by CAEN Rev.3 section (FOM103G, the labour-force balance); GDP and gross value added by industry are Eurostat's
  regional accounts (NUTS 3); the net wage is INS FOM106H; unemployment is INS's registered unemployed ÷ labour
  resources (SOM101E/F), summed over the county's UATs.
* **Towns** (municipii and orașe) get exact registered unemployment (INS publishes it by UAT) and an exact count of
  employees at units in the town (FOM104D). Workers by industry and GDP are **estimates (≈)**: the county's employees
  in each CAEN section (FOM104I) and the county's GDP, times the town's share of the county's employees. So a town
  shows its county's industry mix, not its own. INS publishes no industry breakdown below the county; the census
  (RPL2021) does, and will replace these estimates when its UAT file is in the pipeline.
"""

from __future__ import annotations

import json
import urllib.request
from collections import defaultdict

from . import romania_tempo as tempo
from .core.paths import RAW

EUROSTAT = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
CACHE = RAW / "romania" / "eurostat"
JOBS_YEAR = 2025  # FOM103G, civil employed by CAEN Rev.3
EMPLOYEES_YEAR = 2024  # FOM104D (by UAT) and FOM104I (by county and CAEN): the latest year both cover
WAGE_YEAR = 2025

# CAEN Rev.3 sections (NACE Rev. 2.1) -> the engine's industry keys. Rev.3 renamed sections: IT is K (was J), finance
# L (was K), real estate M, professional N, administrative O, public administration P, education Q, health R, arts S.
SECTIONS = {
    "A": "agriculture", "B": "mining", "C": "manufacturing", "D": "utilities", "E": "utilities", "F": "construction",
    "G": "retail", "H": "transportation", "I": "accommodation", "J": "information", "K": "information",
    "L": "finance", "M": "real_estate", "N": "professional", "O": "admin", "P": "public_admin", "Q": "education",
    "R": "health", "S": "arts", "T": "other",
}
INDUSTRIES = {
    "agriculture": "Agriculture, forestry & fishing (A)", "mining": "Mining & quarrying (B)",
    "manufacturing": "Manufacturing (C)", "utilities": "Energy, water & waste (D, E)", "construction": "Construction (F)",
    "retail": "Wholesale & retail trade (G)", "transportation": "Transport & storage (H)",
    "accommodation": "Hotels & restaurants (I)",
    "information": "Publishing, broadcasting, telecoms & IT (J, K)", "finance": "Finance & insurance (L)",
    "real_estate": "Real estate (M)", "professional": "Professional, scientific & technical (N)",
    "admin": "Administrative & support services (O)", "public_admin": "Public administration & defence (P)",
    "education": "Education (Q)", "health": "Health & social work (R)", "arts": "Arts, culture, sport & recreation (S)",
    "other": "Other services (T)",
}
YIELD_INDUSTRIES = {"food": ["agriculture"], "production": ["manufacturing", "construction", "mining"],
                    "science": ["professional", "information"], "culture": ["arts"]}
# Eurostat gross value added, NACE Rev.2 A*10 (the finest NUTS 3 breakdown), -> GDP industry keys.
GVA_NACE = {"A": "agriculture", "C": "manufacturing", "B-E": "industry", "F": "construction", "G-I": "trade",
            "J": "information", "K": "finance", "L": "real_estate", "M_N": "professional", "O-Q": "public",
            "R-U": "other"}
GDP_INDUSTRIES = {
    "agriculture": "Agriculture, forestry & fishing", "manufacturing": "Manufacturing",
    "industry": "Mining, energy & water", "construction": "Construction",
    "trade": "Trade, transport, hotels & restaurants", "information": "Information & communication",
    "finance": "Finance & insurance", "real_estate": "Real estate", "professional": "Professional & support services",
    "public": "Public administration, education & health", "other": "Arts, recreation & other services",
}
WORKERS_NOTE = (f"Counties and Romania: INS civil employed population by CAEN Rev.3 section, {JOBS_YEAR} (FOM103G). "
                f"Towns: ≈ the county's employees in each section ({EMPLOYEES_YEAR}, FOM104I) shared out by INS counts "
                "by locality where they exist (teachers for education, medical staff for health, staff of libraries, "
                "theatres and museums for culture), and the rest of the town's employees (FOM104D) in the county's mix "
                "of the other sections. An estimate, not a count.")
# Sections a town's share of the county comes from a count by locality, not from its share of all employees.
STAFF = {"education": "SCL104D (teachers)", "health": "SAN104B (doctors, dentists, pharmacists, nurses)",
         "arts": "ART121A, ART122A, ART123A (staff of libraries, theatres and concert halls, museums)"}
YIELDS = [
    {"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f", "unit": "workers",
     "industries": YIELD_INDUSTRIES["food"],
     "description": "Workers in agriculture, forestry and fishing (CAEN A). Counties count the civil employed "
                    "population, which includes about a million and a half people farming their own land; towns "
                    "count employees only. " + WORKERS_NOTE},
    {"key": "production", "icon": "y-production", "emoji": "⚙️", "label": "Production", "color": "#d9823b",
     "unit": "workers", "industries": YIELD_INDUSTRIES["production"],
     "description": "Workers in manufacturing, construction and mining (CAEN C, F, B). " + WORKERS_NOTE},
    {"key": "gold", "icon": "y-gold", "emoji": "💰", "label": "Gold", "color": "#f2c94c", "unit": "eur",
     "industries": [],
     "description": "GDP at current prices in euros (Eurostat regional accounts, NUTS 3), counted where the work is "
                    "done. Towns: ≈ the county's GDP × the town's share of the county's employees. {rate}"},
    {"key": "science", "icon": "y-science", "emoji": "🔬", "label": "Science", "color": "#4fa3e0", "unit": "workers",
     "industries": YIELD_INDUSTRIES["science"],
     "description": "Workers in IT, telecoms, publishing and broadcasting (CAEN Rev.3 J, K) and in professional, "
                    "scientific and technical activities (N). " + WORKERS_NOTE},
    {"key": "culture", "icon": "y-culture", "emoji": "🎭", "label": "Culture", "color": "#b07ce0", "unit": "workers",
     "industries": YIELD_INDUSTRIES["culture"],
     "description": "Workers in arts, culture, sport and recreation (CAEN Rev.3 S). " + WORKERS_NOTE},
]


def register_sources(source):
    source("ins_fom103g", "FOM103G: civil employed population by CAEN Rev.3 section and county",
           "Institutul Național de Statistică (INS)", tempo.source_url("FOM103G"), "INS open data (attribution)",
           str(JOBS_YEAR), ["Workers by industry of counties and Romania", "Food, Production, Science, Culture"],
           "The labour-force balance: everyone in work, employees and self-employed, including people farming their "
           "own land, by the section of the economy.", {})
    source("ins_fom104", "FOM104D and FOM104I: average number of employees by UAT, and by county and CAEN Rev.3",
           "Institutul Național de Statistică (INS)", tempo.source_url("FOM104D"), "INS open data (attribution)",
           str(EMPLOYEES_YEAR), ["Employees of towns", "Town estimates of workers by industry and GDP"],
           "Employees (not the self-employed) of the units in each UAT, and of each county by CAEN section.", {})
    source("ins_staff", "Teachers, medical staff and cultural staff by locality (SCL104D, SAN104B, ART121A–ART123A)",
           "Institutul Național de Statistică (INS)", tempo.source_url("SCL104D"), "INS open data (attribution)",
           str(EMPLOYEES_YEAR), ["Town estimates of education, health and culture workers", "City View districts"],
           "Teaching staff of all levels (universities included), doctors, dentists, pharmacists and nurses of all "
           "ownership forms, and the staff of libraries, theatres and concert halls and museums, by UAT. They share "
           "each county's employees in education, health and culture among its towns.", {})
    source("ins_fom106h", "FOM106H: average net monthly earnings by CAEN Rev.3 and county",
           "Institutul Național de Statistică (INS)", tempo.source_url("FOM106H"), "INS open data (attribution)",
           str(WAGE_YEAR), ["Net wage lens and county panels"], "Average net monthly earnings of employees, in lei.", {})
    source("ins_som101", "SOM101E and SOM101F: registered unemployed and their share of labour resources, by UAT",
           "Institutul Național de Statistică (INS), from ANOFM", tempo.source_url("SOM101F"),
           "INS open data (attribution)", "Latest month", ["Unemployment of UATs, towns, counties and Romania"],
           "People registered as unemployed with ANOFM at the end of the month, and their share of the labour "
           "resources (people of working age). Registered unemployment is lower than the ILO survey rate, which "
           "counts people who look for work without registering.", {})
    source("eurostat_gdp", "GDP, gross value added and average population by NUTS 3 region (nama_10r_3gdp, "
           "nama_10r_3gva, nama_10r_3popgdp)", "Eurostat",
           "https://ec.europa.eu/eurostat/databrowser/view/nama_10r_3gdp/default/table",
           "Eurostat re-use policy (CC BY 4.0)", "Latest year", ["Gold (GDP) of counties, towns and Romania",
                                                                 "GDP by industry"],
           "Regional accounts transmitted by INS: GDP at current market prices and gross value added at basic prices "
           "by NACE Rev.2 A*10 industries, in million euros. INS reports in lei; Eurostat converts at the ECB's annual "
           "average exchange rate (ert_bil_eur_a), and the build checks that GDP in lei ÷ GDP in euros equals that "
           "rate. GDP per person divides by the average population of the GDP's year (nama_10r_3popgdp), the one "
           "Eurostat's own EUR_HAB figures use; towns have no per-person GDP, since theirs is an estimate by where "
           "people work.", {})


# ------------------------------------------------------------------------------------------------------------ Eurostat

def eurostat(dataset: str, **filters) -> dict:
    """{(dim values in order...): value} and the dimension order, from Eurostat's JSON-stat API (cached)."""
    query = "&".join(f"{k}={v}" for k, vs in sorted(filters.items()) for v in ([vs] if isinstance(vs, str) else vs))
    import hashlib
    path = CACHE / f"{dataset}_{hashlib.sha1(query.encode()).hexdigest()[:12]}.json"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"{EUROSTAT}{dataset}?{query}&format=JSON&lang=en"
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": tempo.UA}), timeout=300) as r:
            path.write_bytes(r.read())
    d = json.loads(path.read_text(encoding="utf8"))
    ids, sizes = d["id"], d["size"]
    index = {k: {v: i for v, i in d["dimension"][k]["category"]["index"].items()} for k in ids}
    labels = {k: {i: v for v, i in index[k].items()} for k in ids}
    out = {}
    for flat, value in d["value"].items():
        n, key = int(flat), []
        for k, size in zip(reversed(ids), reversed(sizes)):
            key.append(labels[k][n % size])
            n //= size
        out[tuple(reversed(key))] = value
    return {"ids": ids, "values": out, "updated": d.get("updated")}


def eur_rate(year: int) -> float:
    """Lei per euro, the ECB's annual average for `year` (Eurostat ert_bil_eur_a), the rate Eurostat's euro figures use.
    Checked against the national GDP in both currencies, so a wrong conversion stops the build."""
    r = eurostat("ert_bil_eur_a", currency="RON", statinfo="AVG")
    rate = {int(dict(zip(r["ids"], k))["time"]): v for k, v in r["values"].items()}[year]
    codes = sorted(tempo.COUNTY_LABELS)
    both = [eurostat("nama_10r_3gdp", unit=u, geo=codes) for u in ("MIO_EUR", "MIO_NAC")]
    eur, ron = (sum(v for k, v in d["values"].items() if int(dict(zip(d["ids"], k))["time"]) == year) for d in both)
    if abs(ron / eur / rate - 1) > 0.001:
        raise ValueError(f"GDP {year}: {ron:,.0f} M lei ÷ {eur:,.0f} M EUR = {ron / eur:.4f}, ECB average {rate}")
    return rate


def rate_note(year: int, rate: float) -> str:
    return (f"Lei are converted at the ECB's {year} average rate, 1 € = {rate:.4f} lei, the one Eurostat uses "
            f"(1 lei ≈ {1 / rate:.4f} €).")


def county_gdp():
    """{nuts: GDP in euros} for the latest year every county has, that year, and {nuts: {gdp industry: euros}}."""
    gdp = eurostat("nama_10r_3gdp", unit="MIO_EUR", geoLevel="nuts3")
    ids = gdp["ids"]
    rows = defaultdict(dict)
    for key, v in gdp["values"].items():
        k = dict(zip(ids, key))
        if k["geo"] in tempo.COUNTY_LABELS:
            rows[int(k["time"])][k["geo"]] = v * 1e6
    year = max(y for y, r in rows.items() if len(r) == 42)
    gva = eurostat("nama_10r_3gva", unit="CP_MEUR", geo=sorted(tempo.COUNTY_LABELS))
    by = defaultdict(lambda: defaultdict(float))
    gva_year = None
    for key, v in gva["values"].items():
        k = dict(zip(gva["ids"], key))
        if k["geo"] in tempo.COUNTY_LABELS and k["nace_r2"] in GVA_NACE:
            by[int(k["time"])][(k["geo"], k["nace_r2"])] = v * 1e6
    gva_year = max(y for y, r in by.items() if len({g for g, _ in r}) == 42 and len(r) == 42 * len(GVA_NACE))
    industries = {}
    for nuts in rows[year]:
        cell = by[gva_year]
        b_e, c = cell[(nuts, "B-E")], cell[(nuts, "C")]
        industries[nuts] = {GVA_NACE[n]: round(cell[(nuts, n)]) for n in GVA_NACE if n not in ("B-E",)}
        industries[nuts]["industry"] = round(b_e - c)  # B-E without manufacturing: mining, energy, water
    pop = eurostat("nama_10r_3popgdp", unit="THS", geo=sorted(tempo.COUNTY_LABELS))
    people = {dict(zip(pop["ids"], k))["geo"]: round(v * 1000) for k, v in pop["values"].items()
              if int(dict(zip(pop["ids"], k))["time"]) == year}
    if set(people) != set(rows[year]):
        raise ValueError(f"nama_10r_3popgdp {year}: {len(people)} counties, GDP has {len(rows[year])}")
    return rows[year], year, industries, gva_year, gdp["updated"], people


# ---------------------------------------------------------------------------------------------------------------- INS

def section_of(label: str) -> str | None:
    head = label.strip().split(" ", 1)[0]
    return head if head in SECTIONS else None


def county_jobs():
    """{nuts: {industry: workers}} from FOM103G (thousands of people, rounded to 100)."""
    m = tempo.meta("FOM103G")
    sections = [o["label"].strip() for o in m["dimensionsMap"][0]["options"] if section_of(o["label"])]
    if sorted({section_of(s) for s in sections}) != sorted(SECTIONS):
        raise ValueError(f"FOM103G sections changed: {sections}")
    rows = tempo.county_table("FOM103G", pick={0: sections + ["TOTAL ECONOMIE"]}, years=[JOBS_YEAR])
    jobs, totals = defaultdict(lambda: defaultdict(float)), {}
    for r in rows:
        if r["value"] is None:
            continue
        if r["dims"][0] == "TOTAL ECONOMIE":
            totals[r["nuts"]] = r["value"] * 1000
        else:
            jobs[r["nuts"]][SECTIONS[section_of(r["dims"][0])]] += r["value"] * 1000
    for nuts, t in totals.items():  # INS rounds to 100 people; sections add up to the total within rounding
        if abs(sum(jobs[nuts].values()) - t) > 100 * len(SECTIONS):
            raise ValueError(f"FOM103G {nuts}: sections {sum(jobs[nuts].values())} vs total {t}")
    return {k: {i: round(v) for i, v in d.items()} for k, d in jobs.items()}


def county_employees_by_industry():
    m = tempo.meta("FOM104I")
    sections = [o["label"].strip() for o in m["dimensionsMap"][0]["options"] if section_of(o["label"])]
    rows = tempo.county_table("FOM104I", pick={0: sections}, years=[EMPLOYEES_YEAR])
    out = defaultdict(lambda: defaultdict(float))
    for r in rows:
        if r["value"] is not None:
            out[r["nuts"]][SECTIONS[section_of(r["dims"][0])]] += r["value"]
    return out


def uat_staff():
    """{section: {siruta: people}} in EMPLOYEES_YEAR from INS tables by locality; a locality INS leaves out has none."""
    out = defaultdict(lambda: defaultdict(float))
    for r in tempo.locality_table("SCL104D", years=[EMPLOYEES_YEAR]):
        out["education"][r["siruta"]] += r["value"] or 0
    cats = ["Medici", "Stomatologi", "Farmacisti", "Personal sanitar mediu"]  # not "din total medici: …", a subset
    forms = ["Proprietate publica", "Proprietate mixta", "Proprietate privata"]
    for r in tempo.locality_table("SAN104B", pick={0: cats, 1: forms}, years=[EMPLOYEES_YEAR]):
        out["health"][r["siruta"]] += r["value"] or 0
    for code in ("ART121A", "ART122A", "ART123A"):
        for r in tempo.locality_table(code, years=[EMPLOYEES_YEAR]):
            out["arts"][r["siruta"]] += r["value"] or 0
    return out


def uat_employees():
    return {r["siruta"]: r["value"] for r in tempo.locality_table("FOM104D", years=[EMPLOYEES_YEAR])}


def county_wages():
    rows = tempo.county_table("FOM106H", years=[WAGE_YEAR])
    return {r["nuts"]: r["value"] for r in rows}


MONTHS = {"ianuarie": "January", "februarie": "February", "martie": "March", "aprilie": "April", "mai": "May",
          "iunie": "June", "iulie": "July", "august": "August", "septembrie": "September", "octombrie": "October",
          "noiembrie": "November", "decembrie": "December"}


def english_month(period):
    """TEMPO's "Luna septembrie 2026" → "September 2026" (the interface is English)."""
    words = period.split()
    month = next((MONTHS[w.lower()] for w in words if w.lower() in MONTHS), None)
    if not month:
        raise ValueError(f"unknown TEMPO month period {period!r}")
    return f"{month} {words[-1]}"


def uat_unemployment():
    """{siruta: (unemployed, labour resources or None)} for the latest month, and that month's label."""
    period = tempo.latest_period("SOM101F")
    rate = {r["siruta"]: r["value"] for r in tempo.locality_table("SOM101F", periods=[period])}
    count = {r["siruta"]: r["value"] for r in tempo.locality_table("SOM101E", periods=[period])}
    out = {}
    for s, n in count.items():
        r = rate.get(s)
        out[s] = (n, n / (r / 100) if n and r else None, (r / 100) if r is not None else None)
    return out, period


class Economy:
    def __init__(self, props, uat_state, state_codes):
        self.props, self.uat_state, self.state_codes = props, uat_state, state_codes
        self.jobs = county_jobs()
        self.emp_ind = county_employees_by_industry()
        self.employees = uat_employees()
        self.staff = uat_staff()
        self.gdp, self.gdp_year, self.gva, self.gva_year, self.gdp_updated, self.gdp_people = county_gdp()
        self.wage = county_wages()
        self.rate = eur_rate(self.gdp_year)
        self.yield_meta = [dict(y, description=y["description"].format(rate=rate_note(self.gdp_year, self.rate)).strip())
                       for y in YIELDS]
        self.unemp, period = uat_unemployment()
        self.unemp_period = english_month(period)
        self.unemp_year = int(self.unemp_period.split()[-1])
        self.county_employees = defaultdict(float)
        self.county_staff = defaultdict(lambda: defaultdict(float))
        for p, j in zip(props, uat_state):
            self.county_employees[state_codes[j]] += self.employees.get(p["siruta"]) or 0
            for k, by in self.staff.items():
                self.county_staff[k][state_codes[j]] += by.get(p["siruta"], 0)

    @staticmethod
    def yields(jobs, gdp):
        return {"food": jobs and sum(jobs.get(i, 0) for i in YIELD_INDUSTRIES["food"]),
                "production": jobs and sum(jobs.get(i, 0) for i in YIELD_INDUSTRIES["production"]),
                "gold": gdp, "science": jobs and sum(jobs.get(i, 0) for i in YIELD_INDUSTRIES["science"]),
                "culture": jobs and sum(jobs.get(i, 0) for i in YIELD_INDUSTRIES["culture"])}

    def unemployment(self, sirutas):
        have = [self.unemp[s] for s in sirutas if s in self.unemp and self.unemp[s][1]]
        if not have:
            return None
        return round(sum(n for n, _, _ in have) / sum(lr for _, lr, _ in have), 4)

    def state_fields(self, nuts, sirutas):
        jobs = {k: self.jobs[nuts].get(k, 0) for k in INDUSTRIES}
        gdp = round(self.gdp[nuts])
        return {"jobs": jobs, "employed": sum(jobs.values()), "employed_year": JOBS_YEAR,
                "gdp": gdp, "gdp_year": self.gdp_year, "gdp_population": self.gdp_people[nuts],
                "gdp_by_industry": self.gva[nuts], "gdp_industry_year": self.gva_year,
                "gdp_basic": sum(self.gva[nuts].values()),
                "unemployment": self.unemployment(sirutas), "unemployment_year": self.unemp_year,
                "net_wage": self.wage.get(nuts), "net_wage_year": WAGE_YEAR,
                "yields": self.yields(jobs, gdp)}

    def nation_fields(self):
        jobs = defaultdict(int)
        for d in self.jobs.values():
            for k, v in d.items():
                jobs[k] += v
        jobs = {k: jobs.get(k, 0) for k in INDUSTRIES}
        gdp = round(sum(self.gdp.values()))
        by = defaultdict(int)
        for d in self.gva.values():
            for k, v in d.items():
                by[k] += v
        return {"jobs": jobs, "employed": sum(jobs.values()), "employed_year": JOBS_YEAR, "gdp": gdp,
                "gdp_year": self.gdp_year, "gdp_population": sum(self.gdp_people.values()), "gdp_by_industry": dict(by),
                "gdp_industry_year": self.gva_year, "gdp_basic": sum(by.values()),
                "unemployment": self.unemployment([p["siruta"] for p in self.props]),
                "unemployment_year": self.unemp_year, "yields": self.yields(jobs, gdp)}

    def town_fields(self, siruta, nuts):
        employees = self.employees.get(siruta)
        share = employees / self.county_employees[nuts] if employees and self.county_employees[nuts] else None
        jobs = self.town_jobs(siruta, nuts, employees) if share else None
        gdp = round(self.gdp[nuts] * share) if share else None
        return {"jobs": jobs, "employed": round(employees) if employees else None, "employed_year": EMPLOYEES_YEAR,
                "employed_kind": "employees",
                "gdp": gdp, "gdp_year": self.gdp_year if gdp else None, "gdp_population": None,
                "gdp_estimated": ["all"] if gdp else None, "jobs_estimated": bool(jobs),
                "unemployment": self.unemployment([siruta]), "unemployment_year": self.unemp_year,
                "yields": self.yields(jobs, gdp) if jobs else {k: None for k in
                                                               ("food", "production", "gold", "science", "culture")}}

    def town_jobs(self, siruta, nuts, employees):
        """≈ employees by section: the staff sections by the town's share of the county's staff counts, the rest of
        its employees in the county's mix of the other sections (so the sections add up to its employees)."""
        county = self.emp_ind[nuts]
        jobs = {}
        for k in STAFF:
            total = self.county_staff[k][nuts]
            jobs[k] = county.get(k, 0) * self.staff[k].get(siruta, 0) / total if total else 0
        rest = [k for k in INDUSTRIES if k not in STAFF]
        rest_county = sum(county.get(k, 0) for k in rest)
        left = max(employees - sum(jobs.values()), 0)
        for k in rest:
            jobs[k] = left * county.get(k, 0) / rest_county if rest_county else 0
        return {k: round(jobs[k]) for k in INDUSTRIES}

    def nation_meta(self):
        return {"gdp_vintage": f"Eurostat regional accounts, {self.gdp_year} (updated {self.gdp_updated[:10]})",
                "unemployment_vintage": f"INS SOM101, registered unemployment, {self.unemp_period}",
                "employed_year": JOBS_YEAR, "employed_vintage": f"INS FOM103G, civil employed population {JOBS_YEAR}",
                "gdp_industries": GDP_INDUSTRIES, "industries": INDUSTRIES,
                "exchange_rate": {"year": self.gdp_year, "lei_per_eur": self.rate,
                                  "source": "ECB annual average (Eurostat ert_bil_eur_a)",
                                  "note": rate_note(self.gdp_year, self.rate)}}
