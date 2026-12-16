"""Everyday-life figures of the Romania edition, by UAT, from INS TEMPO-Online locality tables: births and deaths,
definitive migration, tourism, housing, drinking water and doctors. Called from pipeline/romania.py;
docs/ROMANIA.md gives the rules.

* Every table is read one county at a time (pipeline/romania_tempo.py) and joined on the SIRUTA code in the
  locality label. A UAT a table does not list, or lists with ':' (no data), stays null: never 0.
* Rates are per resident at the 2021 census (RPL2021), the one count of the people who actually live there; the
  domicile population counts people who have left and would flatter places with high emigration.
* Each table's year is the latest one INS has published for nearly every UAT (YEAR_MIN_SHARE); the build prints it.
* Flows that are small in one year (births, deaths, migrants) are summed over FLOW_YEARS years and shown per year.
"""

from __future__ import annotations

from collections import defaultdict

from . import romania_tempo as tempo

INS = "Institutul Național de Statistică (INS)"
FLOW_YEARS = 3  # births, deaths and migrants: the mean of the last three published years
YEAR_MIN_SHARE = 0.9  # a year counts as published when it has a value for 90 % of the UATs the table lists
CANDIDATE_YEARS = [2021, 2022, 2023, 2024, 2025]
DOCTOR_FORMS = ["Proprietate publica", "Proprietate mixta", "Proprietate privata"]
MONTHS = ["ianuarie", "februarie", "martie", "aprilie", "mai", "iunie", "iulie", "august", "septembrie", "octombrie",
          "noiembrie", "decembrie"]

TABLES = {  # source id -> (TEMPO code, title, what the map uses it for)
    "ins_pop201d": ("POP201D", "POP201D: live births by county and locality", "Births and natural change"),
    "ins_pop206d": ("POP206D", "POP206D: deaths by county and locality", "Natural change"),
    "ins_pop309e": ("POP309E", "POP309E: definitive emigrants by county and locality of departure", "Migration"),
    "ins_pop310e": ("POP310E", "POP310E: definitive immigrants by county and locality of destination", "Migration"),
    "ins_tur105h": ("TUR105H", "TUR105H: overnight stays in tourist accommodation, by locality and month",
                    "Tourism"),
    "ins_loc103b": ("LOC103B", "LOC103B: living floor area at the end of the year, by county and locality",
                    "Living space"),
    "ins_gos108a": ("GOS108A", "GOS108A: drinking water distributed to consumers, by county and locality",
                    "Drinking water"),
    "ins_san104b": ("SAN104B", "SAN104B: medical staff by category and ownership, by county and locality",
                    "Doctors"),
}
DESCRIPTIONS = {
    "ins_pop201d": "Live births by the mother's domicile, per locality and year.",
    "ins_pop206d": "Deaths by the deceased's domicile, per locality and year.",
    "ins_pop309e": "People who gave up their domicile in Romania to settle abroad (definitive emigration), by the "
                   "locality they left. Temporary emigration, by far the larger flow, is not in it.",
    "ins_pop310e": "People who settled in Romania from abroad and took a domicile here, by locality.",
    "ins_tur105h": "Nights spent by tourists in registered accommodation (hotels, guesthouses, campsites…) of ten "
                   "beds or more, monthly; the twelve months of a year are added. Localities with no such "
                   "accommodation are not listed.",
    "ins_loc103b": "Living floor area (arie desfășurată) of the housing stock at the end of the year, public and "
                   "private.",
    "ins_gos108a": "Drinking water the public networks delivered to consumers in the year, for household use. "
                   "Localities without a public water network are not listed.",
    "ins_san104b": "Doctors working in public, mixed and private units at the end of the year, by the locality of the "
                   "unit.",
}


def register_inputs(source):
    for key, (code, title, used) in TABLES.items():
        source(key, title, INS, tempo.source_url(code), "INS open data (attribution)", "Latest published year",
               [used], DESCRIPTIONS[key] + f" Read from TEMPO-Online (matrix {code}) one county at a time.", {})


def _by_year(rows):
    out = defaultdict(dict)
    for r in rows:
        if r["value"] is not None:
            out[r["year"]][r["siruta"]] = out[r["year"]].get(r["siruta"], 0) + r["value"]
    return out


def _published(code, by_year, listed):
    """Years with a value for at least YEAR_MIN_SHARE of the UATs the table lists, newest last."""
    years = [y for y in sorted(by_year) if len(by_year[y]) >= YEAR_MIN_SHARE * listed]
    if not years:
        raise ValueError(f"{code}: no year with values for {YEAR_MIN_SHARE:.0%} of its localities")
    return years


def _annual(code, pick=None):
    rows = tempo.locality_table(code, pick=pick, years=CANDIDATE_YEARS)
    by_year = _by_year(rows)
    listed = len({r["siruta"] for r in rows})
    return by_year, _published(code, by_year, listed)


def _flow(code):
    """{siruta: mean a year over the last FLOW_YEARS published years}; a UAT missing a year is null."""
    by_year, years = _annual(code)
    years = years[-FLOW_YEARS:]
    if len(years) < FLOW_YEARS:
        raise ValueError(f"{code}: only {years} published")
    sirutas = set.intersection(*(set(by_year[y]) for y in years))
    return {s: sum(by_year[y][s] for y in years) / len(years) for s in sirutas}, years


def _latest(code, pick=None):
    by_year, years = _annual(code, pick)
    return by_year[years[-1]], years[-1]


def _nights():
    """{siruta: nights} over the latest calendar year whose twelve months are all published."""
    latest = tempo.latest_period("TUR105H")  # "Luna octombrie 2026"
    _, month, year = latest.split()
    year = int(year) - (0 if month == "decembrie" else 1)
    rows = tempo.locality_table("TUR105H", periods=[f"Luna {m} {year}" for m in MONTHS])
    months = defaultdict(set)
    total = defaultdict(float)
    for r in rows:
        if r["value"] is not None:
            months[r["siruta"]].add(r["period"])
            total[r["siruta"]] += r["value"]
    # A locality listed with some months blank had no open accommodation then (seasonal): its year is what it has.
    return dict(total), year


class Social:
    """The figures, per SIRUTA, and the years they are for."""

    def __init__(self):
        self.births, self.birth_years = _flow("POP201D")
        self.deaths, self.death_years = _flow("POP206D")
        self.emigrants, self.migration_years = _flow("POP309E")
        self.immigrants, imm_years = _flow("POP310E")
        if imm_years != self.migration_years:
            raise ValueError(f"emigrant years {self.migration_years} and immigrant years {imm_years} differ")
        if self.death_years != self.birth_years:
            raise ValueError(f"birth years {self.birth_years} and death years {self.death_years} differ")
        self.nights, self.nights_year = _nights()
        self.floor, self.floor_year = _latest("LOC103B")
        self.water, self.water_year = _latest("GOS108A", pick={0: ["din care: pentru uz casnic"]})
        self.doctors, self.doctors_year = _latest("SAN104B", pick={0: ["Medici"], 1: DOCTOR_FORMS})

    def notes(self):
        return [f"births/deaths {self.birth_years}, migrants {self.migration_years}, nights {self.nights_year}, "
                f"floor area {self.floor_year}, water {self.water_year}, doctors {self.doctors_year}"]

    def per_uat(self, sirutas, residents):
        """Lens values in `sirutas` order. residents: {siruta: census residents or None}."""
        def rate(table, scale, digits=1):
            return [round(scale * table[s] / residents[s], digits) if s in table and residents.get(s) else None
                    for s in sirutas]

        natural = {s: self.births[s] - self.deaths[s] for s in self.births if s in self.deaths}
        net = {s: self.immigrants[s] - self.emigrants[s] for s in self.emigrants if s in self.immigrants}
        return {
            "birth_rate": rate(self.births, 1000),
            "natural_change": rate(natural, 1000),
            "net_migration": rate(net, 1000, 2),
            "tourism": rate(self.nights, 1, 2),
            "living_space": rate(self.floor, 1),
            "water_use": rate(self.water, 1e6 / 365, 0),  # thousand m³ a year -> litres a day
            "doctors": rate(self.doctors, 1000, 2),
        }
