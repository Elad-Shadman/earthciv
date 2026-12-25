"""Figures of single cities from the Central Bureau of Statistics (CBS) that the engine's common fields do not cover:
work, income, education and homes (docs/ISRAEL_INPUTS.md, "How the city figures are built").

They complete what the Labour Force Survey gives for large cities only, and are not mixed with it: "worked in the last
12 months" is not an employment rate, and people who receive unemployment benefit are not all the unemployed. So each is
a figure of its own, with its own year and source. A figure CBS does not give for a city is left out of the city's row.
"""

from __future__ import annotations

from .israel_tables import number, sheet

CENSUS, INDEX, AUTHORITIES, RENTS = "cbs_census", "cbs_socioeconomic", "cbs_authorities", "cbs_rents"
GROUPS = {"work": "Work and income", "education": "Education", "homes": "Homes"}
CENSUS_FILE = "population/census_2022_localities_he.xlsx"
CENSUS_NOTE = "Population Census 2022 (CBS)."
INDEX_NOTE = "Socio-economic index 2023 (CBS, published 21 December 2026)."
AUTHORITIES_NOTE = "Local authorities file 2024 (CBS)."

# key, group, label, format, period, better ("high", "low" or None), source, column, description. A census column is
# named by CBS's own code; the other files' columns are checked by their headings below.
FIGURES = [
    ("worked", "work", "Worked in the last 12 months", "pct", "2022", None, CENSUS, "WrkY_pcnt",
     f"People aged 15 or over who worked at any time in the 12 months before the census. Not the employment rate. {CENSUS_NOTE}"),
    ("self_employed", "work", "Self-employed", "pct", "2022", None, CENSUS, "SelfEmpl_pcnt",
     f"Of those who worked in the last 12 months. {CENSUS_NOTE}"),
    ("work_elsewhere", "work", "Work outside the city", "pct", "2022", None, CENSUS, "WrkOutLoc_pcnt",
     f"Of the workers whose place of work is known. {CENSUS_NOTE}"),
    ("employee_income", "work", "Median yearly income, employees", "money", "2022", "high", CENSUS, "employeesAnnual_medWage",
     f"Gross yearly income from work of residents who are mainly employees. Half earn less. {CENSUS_NOTE}"),
    ("self_employed_income", "work", "Median yearly income, self-employed", "money", "2022", "high", CENSUS,
     "SelfEmployedAnnual_medWage",
     f"Gross yearly income from work of residents who are mainly self-employed. Half earn less. Where few people are "
     f"self-employed, it rests on few people. {CENSUS_NOTE}"),
    ("income_per_person", "work", "Average monthly income per person", "money", "2023", "high", INDEX, "AA",
     "All income from work, capital and benefits ÷ all residents, children included. CBS gives no national figure. "
     f"{INDEX_NOTE}"),
    ("cluster", "work", "Socio-economic cluster (1–10)", "number", "2023", None, INDEX, "H",
     f"CBS groups local authorities by education, work and standard of living. 1 is the lowest, 10 the highest. {INDEX_NOTE}"),
    ("benefit", "work", "Receive unemployment benefit", "pct", "2024", "low", AUTHORITIES, "DB",
     "Monthly average, of residents aged 20–67. Not the unemployment rate: many unemployed people receive no benefit. "
     f"{AUTHORITIES_NOTE}"),
    ("matriculation", "education", "Earned a matriculation certificate", "pct", "2023/24", "high", AUTHORITIES, "FN",
     f"Of 12th-grade pupils. {AUTHORITIES_NOTE}"),
    ("degree", "education", "Hold an Israeli degree", "pct", "2024/25", "high", AUTHORITIES, "FP",
     f"Of residents aged 35–55. Degrees from abroad are not counted. {AUTHORITIES_NOTE}"),
    ("household", "homes", "People per household", "decimal", "2022", None, CENSUS, "size_avg", CENSUS_NOTE),
    ("own", "homes", "Own their home", "pct", "2022", None, CENSUS, "own_pcnt",
     f"Of households. The rest rent or have another arrangement. {CENSUS_NOTE}"),
    ("rent_home", "homes", "Rent their home", "pct", "2022", None, CENSUS, "rent_pcnt", f"Of households. {CENSUS_NOTE}"),
    ("rent", "homes", "Average monthly rent", "money", "July–September 2026", None, RENTS, "B",
     "All sizes of home on the open market. CBS gives it for cities of more than 100,000 residents. Price Statistics "
     "Monthly, table 4.9 (CBS)."),
]
ICONS = {"worked": "l-people", "self_employed": "l-people", "work_elsewhere": "i-transportation", "benefit": "unemployment",
         "matriculation": "i-education", "degree": "i-education", "household": "l-people", "own": "l-home",
         "rent_home": "l-homeownership", "rent": "l-homeownership"}  # the others are incomes
SCALE = {"cluster": 10}  # the end of the bar, where it is not set by the values
FORMATS = {"pct": lambda v: round(v / 100, 4), "money": round, "number": round, "decimal": lambda v: round(v, 1)}
NATION = "all"


def _text(value):
    return " ".join((value or "").split())


def _census():
    rows = sheet(CENSUS_FILE)
    header = next((r for r in rows if r.get("B") == "LocalityCode"), None)
    if not header:
        raise ValueError("the column codes of the Hebrew census file have moved")
    column = {code: letters for letters, code in header.items()}
    places = {NATION if r.get("A") == "כלל ארצי" else r.get("B"): r for r in rows if not r.get("C")}
    return places, column


def _index():
    rows = sheet("index/socioeconomic_2023_a2.xlsx")
    if not any(r.get("AA") == "AVERAGE MONTHLY INCOME PER CAPITA" for r in rows) or \
            not any(_text(r.get("H")).startswith("CLUSTER") for r in rows):
        raise ValueError("the columns of the socio-economic index have moved")
    return {r["B"]: r for r in rows if r.get("B", "").isdigit()}


def _authorities():
    rows = sheet("authorities/local_authorities_2024.xlsx", 1)
    for letters, words in {"DB": "אחוז מקבלי דמי אבטלה מבני 67-20 (ממוצע חודשי)", "FN": "אחוז זכאים לתעודת בגרות מבין",
                           "FP": "אחוז בעלי תארים מישראל מתוך אוכלוסיית בני 55-35"}.items():
        if not any(words in _text(r.get(letters)) for r in rows[:6]):
            raise ValueError(f"column {letters} of the local authorities file has moved")
    return {NATION if r.get("A") == "כלל ארצי" else r.get("B"): r for r in rows}


def _rents():
    rows = sheet("rents/rents_2026q3.xlsx")
    if not any(r.get("A") == "2026" for r in rows) or not any(r.get("A") == "VII-IX" and r.get("C") == "IV-VI" for r in rows):
        raise ValueError("table 4.9 no longer starts with the third quarter of 2026")
    start = next(i for i, r in enumerate(rows) if r.get("S") == "ערים גדולות")
    out = {NATION: next(r for r in rows if r.get("S") == "סך הכל")}
    for r in rows[start:]:  # "חיפה - 4000"; the rows between are numbers of rooms
        code = r.get("S", "").rpartition(" - ")[2]
        if " - " in r.get("S", "") and code.isdigit():
            out[code] = r
    return out


class CityFigures:
    def __init__(self):
        census, column = _census()
        self.tables = {CENSUS: census, INDEX: _index(), AUTHORITIES: _authorities(), RENTS: _rents()}
        self.column = column

    def of(self, code):
        """{key: value} of a city (its CBS code) or the nation; a figure that is not published is left out."""
        out = {}
        for key, _, _, fmt, _, _, source, column, _ in FIGURES:
            row = self.tables[source].get(str(code), {})
            value = number(row.get(self.column[column] if source == CENSUS else column))
            if value is not None:
                out[key] = FORMATS[fmt](value)
        return out

    def definitions(self):
        """nation.json `city_figures`: what each figure is, with the nation's value where CBS gives one."""
        nation = self.of(NATION)
        return {"groups": GROUPS, "figures": [
            {"key": key, "group": group, "label": label, "format": fmt, "period": period, "better": better,
             "icon": ICONS.get(key, "l-income"), "max": SCALE.get(key), "source": source, "description": text,
             "nation": nation.get(key)}
            for key, group, label, fmt, period, better, source, _, text in FIGURES]}
