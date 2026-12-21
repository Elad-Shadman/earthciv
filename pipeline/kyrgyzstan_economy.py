"""Economy of the Kyrgyzstan edition: the five yields, gross regional product, wages and the exchange rate, by oblast
and the cities of Bishkek and Osh. Called from pipeline/kyrgyzstan.py; docs/KYRGYZSTAN.md gives every rule.

* GRP: the National Statistical Committee's gross regional product at current prices, in som (open data, category
  29). The oblasts and two cities add up to the national GDP. Rayons and towns have no published GRP.
* GRP per person: the Committee's own figure (category 28), which divides by the average population of the year.
* Wages: average monthly nominal wage of employees, in som (category 112).
* Exchange rate: the World Bank's official rate, som per U.S. dollar, annual average (PA.NUS.FCRF), so panels can
  give a dollar figure beside the som.
"""

from __future__ import annotations

import json

from . import kyrgyzstan_nsc as nsc
from .core.paths import RAW

DIR = RAW / "kyrgyzstan"
RATE_URL = "https://api.worldbank.org/v2/country/KGZ/indicator/PA.NUS.FCRF?format=json&date=2015:2026&per_page=100"
YIELD_KEYS = ("food", "production", "gold", "science", "culture")

nsc.TABLES.update({
    112: ("wage", "20251110140447", "Среднемесячная номинальная заработная плата работников", "som a month"),
    89: ("farm_output", "20260514190556", "Продукция сельского хозяйства, лесного хозяйства и рыболовства (в текущих ценах)",
         "million som"),
    104: ("investment", "20260510135731", "Инвестиции в основной капитал по территории", "million som"),
    393: ("graduates", "20260420063940", ("Выпуск студентов образовательных организаций высшего профессионального "
                                         "образования"), "thousand people"),
    2397: ("hotels", "20260213170921", "Услуги гостиниц и ресторанов по территории", "million som"),
})
# yield key -> (table key, multiplier from the published unit)
YIELD_TABLES = {"food": ("farm_output", 1e6), "production": ("investment", 1e6), "gold": ("grp", 1e6),
                "science": ("graduates", 1e3), "culture": ("hotels", 1e6)}
BY_OBLAST = (" By oblast and the cities of Bishkek and Osh; rayons and towns have no published figure. Bishkek's, "
             "Osh's, Chüy's and Osh oblast's figures are on their borders after the 2024 reform, which moved the two "
             "cities' borders out into the two oblasts; the map and its population are on the borders before it.")

YIELDS = [
    {"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f", "unit": "kgs",
     "description": "Gross output of agriculture, forestry and fishing at current prices, in som (National Statistical "
                    "Committee, {year}): crops and livestock, including what households grow for themselves."
                    + BY_OBLAST},
    {"key": "production", "icon": "y-production", "emoji": "⚙️", "label": "Production", "color": "#d9823b",
     "unit": "kgs", "description": "Investment in fixed capital, in som (National Statistical Committee, {year}): "
                                   "buildings, plants, roads, machinery. Kyrgyzstan publishes no industrial output by "
                                   "oblast in its open data, so Production counts what is built, not what is made."
                                   + BY_OBLAST},
    {"key": "gold", "icon": "y-gold", "emoji": "💰", "label": "Gold", "color": "#f2c94c", "unit": "kgs",
     "description": "Gross regional product at current prices, in som (National Statistical Committee, {year}), "
                    "counted where the work is done. The oblasts and two cities add up to the national GDP."
                    + BY_OBLAST + " {rate}"},
    {"key": "science", "icon": "y-science", "emoji": "🔬", "label": "Science", "color": "#4fa3e0",
     "unit": "graduates", "description": "Graduates of universities and other higher education in {year} (National "
                                         "Statistical Committee), counted where the university is: most are in "
                                         "Bishkek and Osh. The Committee gives no figure for Osh oblast." + BY_OBLAST},
    {"key": "culture", "icon": "y-culture", "emoji": "🎭", "label": "Culture", "color": "#b07ce0", "unit": "kgs",
     "description": "Sales of hotel and restaurant services, in som (National Statistical Committee, {year}): "
                    "the tourist trade of Issyk-Kul and the cities." + BY_OBLAST},
]


def register_sources(source):
    source("worldbank_rate", "Official exchange rate, som per U.S. dollar, period average (PA.NUS.FCRF)",
           "World Bank (World Development Indicators, from the IMF)",
           "https://data.worldbank.org/indicator/PA.NUS.FCRF?locations=KG", "CC BY 4.0", "2015 to latest",
           ["Dollar figures beside som"], "The National Bank's official rate, annual average.",
           {"wb_rate.json": RATE_URL})


def usd_rates() -> dict[int, float]:
    rows = json.loads((DIR / "wb_rate.json").read_text(encoding="utf8"))[1]
    return {int(r["date"]): r["value"] for r in rows if r["value"]}


def rate_note(year: int, rate: float | None) -> str:
    if not rate:
        return ""
    return f"In {year} one U.S. dollar averaged {rate:.2f} som (National Bank's official rate, via the World Bank)."


class Economy:
    def __init__(self):
        self.grp = nsc.table("grp")
        self.grp_pc = nsc.table("grp_per_capita")
        self.wage_table = nsc.table("wage")
        self.yield_tables = {k: (nsc.table(t), m) for k, (t, m) in YIELD_TABLES.items() if t != "grp"}
        self.gdp_year = max(self.grp["KG"])
        self.wage_year = max(self.wage_table["KG"])
        self.rates = usd_rates()
        self.rate = self.rates.get(self.gdp_year)
        parts = sum(v[self.gdp_year] for k, v in self.grp.items() if k != "KG")
        national = self.grp["KG"][self.gdp_year]
        if abs(parts - national) > 0.005 * national:
            raise ValueError(f"GRP {self.gdp_year}: oblasts add up to {parts:,.1f}, national row {national:,.1f}")
        self.yield_meta = [dict(y, description=y["description"].format(
            year=self.gdp_year, rate=rate_note(self.gdp_year, self.rate))) for y in YIELDS]

    def gdp(self, code):
        v = self.grp.get(code, {}).get(self.gdp_year)
        return round(v * 1e6) if v is not None else None

    def gdp_population(self, code):
        """GRP ÷ GRP per person: the average population the Committee divided by."""
        v, pc = self.grp.get(code, {}).get(self.gdp_year), self.grp_pc.get(code, {}).get(self.gdp_year)
        return round(v * 1e6 / (pc * 1e3)) if v and pc else None

    def state_fields(self, code):
        gdp = self.gdp(code)
        return {"jobs": None, "employed": None, "gdp": gdp, "gdp_year": self.gdp_year,
                "gdp_population": self.gdp_population(code), "unemployment": None, "unemployment_year": None,
                "wage": self.wage_table.get(code, {}).get(self.wage_year), "wage_year": self.wage_year,
                "yields": self.yields(code)}

    def yields(self, code):
        """Each yield in its unit for the GRP year; null where the Committee gives no figure."""
        out = {"gold": self.gdp(code)}
        for key, (table, scale) in self.yield_tables.items():
            v = table.get(code, {}).get(self.gdp_year)
            out[key] = round(v * scale) if v is not None else None
        return {k: out[k] for k in YIELD_KEYS}

    def nation_fields(self):
        return self.state_fields("KG")

    def town_fields(self):
        return {"jobs": None, "employed": None, "gdp": None, "gdp_year": None, "gdp_population": None,
                "unemployment": None, "unemployment_year": None, "yields": {k: None for k in YIELD_KEYS}}

    def nation_meta(self):
        return {"gdp_vintage": f"National Statistical Committee, gross regional product {self.gdp_year}",
                "exchange_rate": {"year": self.gdp_year, "som_per_usd": self.rate,
                                  "source": "World Bank PA.NUS.FCRF (National Bank of the Kyrgyz Republic)",
                                  "note": rate_note(self.gdp_year, self.rate)}}
