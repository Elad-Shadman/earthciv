"""The National Statistical Committee's figures, as the Kyrgyzstan edition reads them.

stat.gov.kg does not answer clients outside Kyrgyzstan's networks, so every file is read from the Internet Archive's
copy, pinned to one capture: the publisher's own figures, with the capture date as their retrieval date.

* Open-data tables (`/ru/opendata/category/<id>/json`): one row per oblast (and Bishkek and Osh), each a series of
  yearly values.
* The Demographic Yearbook 2020–2024 (an .xlsx of 97 sheets): population, births, deaths and marriages by rayon and
  town. Its population table I.1.7 (start of 2021, 2022, 2023) is on the borders before the 2024 administrative reform,
  the borders of the map; table I.1.7.1 (2024, 2025) is on the new borders and is not used for rayons.

Rows are named, not coded. `OBLAST_NAMES`, `UNIT_NAMES` and `TOWN_NAMES` map every name the build reads to a SOATE code
(or, for a town inside a rayon, to that rayon's code), and the build stops on a name it does not know.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
import zipfile

from .core.paths import RAW

DIR = RAW / "kyrgyzstan"
NSC = "National Statistical Committee of the Kyrgyz Republic (via the Internet Archive)"
HOME = "https://stat.gov.kg/ru/opendata/"
TERMS = "Official statistics; no open licence stated on the portal: used with the Committee named as the source"
# What the map uses each open-data table for (sources.json `used_for`).
USES = {"population": "Check of the yearbook's oblast totals", "grp": "Gold yield; GDP of oblasts and the nation",
        "grp_per_capita": "GRP per person lens", "farm_output": "Food yield", "investment": "Production yield",
        "wage": "Wage lens", "graduates": "Science yield", "hotels": "Culture yield"}
YEARBOOK_FILE = "nsc/demographic_yearbook_2020_2024.xlsx"
YEARBOOK_URL = ("https://web.archive.org/web/20261002150336id_/"
                "https://stat.gov.kg/media/publicationarchive/6d7735c0-cf42-4f6e-94fa-399cf69645fc.xlsx")
YEARBOOK_PAGE = "https://stat.gov.kg/ru/publications/demograficheskij-ezhegodnik-kyrgyzskoj-respubliki/"

OBLAST_NAMES = {
    "кыргызская республика": "KG", "всего": "KG",
    "баткенская область": "KG05000000000", "джалал-абадская область": "KG03000000000",
    "иссык-кульская область": "KG02000000000", "нарынская область": "KG04000000000",
    "ошская область": "KG06000000000", "таласская область": "KG07000000000", "чуйская область": "KG08000000000",
    "г.бишкек": "KG11000000000", "город бишкек": "KG11000000000", "г.ош": "KG21000000000", "город ош": "KG21000000000",
}
# The map's level-2 units (OCHA's rayons and cities of oblast significance) by their yearbook name.
UNIT_NAMES = {
    "баткенский район": "KG05214000000", "кадамжайский район": "KG05258000000", "лейлекский район": "KG05236000000",
    "г.баткен": "KG05410000010", "г.сулюкта": "KG05420000010", "г.кызыл-кия": "KG05430000010",
    "ала-букинский район": "KG03204000000", "базар-коргонский район": "KG03207000000", "аксыйский район": "KG03211000000",
    "ноокенский район": "KG03215000000", "сузакский район": "KG03220000000", "тогуз-тороуский район": "KG03223000000",
    "токтогульский район": "KG03225000000", "чаткальский район": "KG03230000000", "г.джалал-абад": "KG03410000010",
    "г.таш-кумыр": "KG03420000010", "г.майлуу-суу": "KG03430000010", "г.кара-куль": "KG03440000010",
    "ак-суйский район": "KG02205000000", "жети-огузский район": "KG02210000000", "иссык-кульский район": "KG02215000000",
    "тонский район": "KG02220000000", "тюпский район": "KG02225000000", "г.каракол": "KG02410000010",
    "г.балыкчы": "KG02420000010",
    "ак-талинский район": "KG04210000000", "ат-башынский район": "KG04220000000", "жумгальский район": "KG04230000000",
    "кочкорский район": "KG04235000000", "нарынский район": "KG04245000000", "г.нарын": "KG04400000010",
    "алайский район": "KG06207000000", "араванский район": "KG06211000000", "кара-сууский район": "KG06226000000",
    "ноокатский район": "KG06242000000", "кара-кулжинский район": "KG06246000000", "узгенский район": "KG06255000000",
    "чон-алайский район": "KG06259000000",
    "айтматовский район": "KG07215000000",  # Kara-Buura until 2021; OCHA keeps the old name
    "бакай-атинский район": "KG07220000000", "манасский район": "KG07225000000", "таласский район": "KG07232000000",
    "г.талас": "KG07400000010",
    "аламудунский район": "KG08203000000", "ысык-атинский район": "KG08206000000", "жайылский район": "KG08209000000",
    "кеминский район": "KG08213000000", "московский район": "KG08217000000", "панфиловский район": "KG08219000000",
    "сокулукский район": "KG08222000000", "чуйский район": "KG08223000000", "г.токмок": "KG08400000010",
    "г.бишкек": "KG11000000000", "г.ош": "KG21000000000",
    "г.кок-жангак": "KG03220400010",  # a unit of its own on OCHA's map; counted inside Suzak rayon in the tables
}
# A unit the tables count inside another: its figures are taken out of the other's.
COUNTED_INSIDE = {"KG03220400010": "KG03220000000"}  # Kök-Jangak inside Suzak
# Towns (cities) that are not units of the map, by yearbook name -> the unit they lie in.
TOWN_NAMES = {
    "г.айдаркен": "KG05258000000", "г.кадамжай": "KG05258000000", "г.раззаков": "KG05236000000",
    "г.кербен": "KG03211000000", "г.базар-коргон": "KG03207000000", "г.кочкор-ата": "KG03215000000",
    "г.токтогул": "KG03225000000", "г.чолпон-ата": "KG02215000000", "г.кара-суу": "KG06226000000",
    "г.ноокат": "KG06242000000", "г.узген": "KG06255000000", "г.кара-балта": "KG08209000000",
    "г.кемин": "KG08213000000", "г.орловка": "KG08213000000", "г.каинды": "KG08219000000",
    "г.шопоков": "KG08222000000", "г.кант": "KG08206000000",
}
# Urban-type settlements (пгт): parts of a unit above, not read on their own.
SETTLEMENTS = {"пгт.восточный", "пгт.кетмен-тебе", "пгт.кек-таш", "пгт.кызыл-джар", "пгт.шамалды-сай",
               "пгт.пристань-пржевальск", "пгт.орто-токой", "пгт.бордунский", "пгт.чон-арык"}

# Open-data tables read, by category id: (key, capture timestamp, title, unit). Titles are the publisher's.
TABLES = {
    39: ("population", "20250413122015", "Численность постоянного населения на начало года", "thousand people"),
    29: ("grp", "20260216152951", "Валовой региональный продукт (в текущих ценах)", "million som"),
    28: ("grp_per_capita", "20260811164341", "Валовой региональный продукт на душу населения", "thousand som"),
}


def url(cid: int, stamp: str) -> str:
    return f"https://web.archive.org/web/{stamp}id_/https://stat.gov.kg/ru/opendata/category/{cid}/json"


def register_inputs(source):
    for cid, (key, stamp, title, unit) in sorted(TABLES.items()):
        source(f"nsc_{key}", f"{title} (open data, category {cid})", NSC, f"{HOME}category/{cid}/", TERMS,
               f"Archived {stamp[:4]}-{stamp[4:6]}-{stamp[6:8]}", [USES[key]], f"{title}, in {unit}, by oblast and the "
               "cities of Bishkek and Osh, as published on the Committee's open-data portal.",
               {f"nsc/{key}.json": url(cid, stamp)})
    source("nsc_yearbook", "Demographic Yearbook of the Kyrgyz Republic 2020–2024", NSC, YEARBOOK_PAGE, TERMS,
           "Published 3 October 2025; archived 2026-10-02",
           ["Population of rayons, towns, oblasts and the nation", ("Births, deaths and marriages "
            "by rayon")],
           "Resident population at the start of 2021, 2022 and 2023 by oblast, rayon, town and urban-type settlement "
           "(table I.1.7, on the borders before the 2024 administrative reform), and births, deaths and "
           "marriages per 1,000 by rayon and town (tables II.2.12, II.2.13, III.3.4).",
           {YEARBOOK_FILE: YEARBOOK_URL})


LATIN = str.maketrans("aceopxkmtyABCEHKMOPTXY", "асеорхкмтуАВСЕНКМОРТХУ")


def fold(name) -> str:
    """'г. Джалал -Абад' -> 'г.джалал-абад', 'Oшская область' (a Latin O) -> 'ошская область'."""
    s = str(name).replace("\xa0", " ").translate(LATIN).lower()
    s = re.sub(r"\s*-\s*", "-", s)
    s = re.sub(r"^(г|пгт)\.\s*", r"\1.", s.strip())
    return re.sub(r"\s+", " ", s).rstrip("0123456789* ").strip()


def table(key: str) -> dict:
    """{SOATE or 'KG': {year: value}} of one open-data table. Stops on a territory name it cannot map."""
    rows = json.loads((DIR / "nsc" / f"{key}.json").read_text(encoding="utf8"))["data"]
    out, unknown = {}, []
    for r in rows:
        code = OBLAST_NAMES.get(fold(r["title_ru"]))
        if code is None:
            unknown.append(r["title_ru"])
            continue
        out[code] = {int(v["key"]): v["value"] for v in r["values"] if v["value"] is not None}
    if unknown:
        raise ValueError(f"NSC table {key}: territories not in OBLAST_NAMES: {unknown}")
    return out


# ---------------------------------------------------------------------------------------------------------- yearbook

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"


def sheet_rows(sheet: str) -> list[list]:
    """The rows of one sheet of the yearbook as lists of cell values (str or float, None for empty), standard library
    only. Sheets are looked up by their name with spaces stripped (the workbook has ' I.1.7')."""
    with zipfile.ZipFile(DIR / YEARBOOK_FILE) as z:
        book = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        target = next((rels[s.get(_REL)] for s in book.iter(f"{_NS}sheet") if s.get("name").strip() == sheet), None)
        if target is None:
            raise ValueError(f"yearbook has no sheet {sheet!r}")
        shared = ["".join(t.text or "" for t in si.iter(f"{_NS}t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{_NS}si")]
        root = ET.fromstring(z.read("xl/" + target.lstrip("/").removeprefix("xl/")))
    rows = []
    for row in root.iter(f"{_NS}row"):
        cells = {}
        for c in row.findall(f"{_NS}c"):
            letters = re.match(r"[A-Z]+", c.get("r")).group(0)
            col = 0
            for ch in letters:
                col = col * 26 + ord(ch) - 64
            v = c.find(f"{_NS}v")
            if v is None:
                inline = c.find(f"{_NS}is")
                cells[col - 1] = "".join(t.text or "" for t in inline.iter(f"{_NS}t")) if inline is not None else None
            elif c.get("t") == "s":
                cells[col - 1] = shared[int(v.text)]
            elif c.get("t") == "str":
                cells[col - 1] = v.text
            else:
                cells[col - 1] = float(v.text)
        rows.append([cells.get(i) for i in range(max(cells, default=-1) + 1)])
    return rows


def number(v):
    return v if isinstance(v, float) else None


def classify(name):
    """('oblast'|'unit'|'town'|'settlement'|None, code) for a row name."""
    key = fold(name)
    if key in UNIT_NAMES:
        return "unit", UNIT_NAMES[key]
    if key in OBLAST_NAMES:
        return "oblast", OBLAST_NAMES[key]
    if key in TOWN_NAMES:
        return "town", key
    if key in SETTLEMENTS:
        return "settlement", key
    return None, key


def yearbook_population():
    """Population at the start of 2021–2023 (table I.1.7, thousand → people): {"oblast": {code: {year: n}},
    "unit": {...}, "town": {name key: {year: n}}}. The table prints two blocks side by side (2021 and 2022 left, 2023
    right, its name repeated); Kök-Jangak is taken out of Suzak. Stops on an unknown name or a missing unit."""
    out = {"oblast": {}, "unit": {}, "town": {}}
    unknown = []
    for r in sheet_rows("I.1.7"):
        if not r or not isinstance(r[0], str):
            continue
        kind, code = classify(r[0])
        if kind is None:
            if not re.match(r"(вернуться|таблица|\(оценка|районам|в том числе)", fold(r[0])) and any(
                    number(v) for v in r[1:]):
                unknown.append(r[0])
            continue
        if kind == "settlement":
            continue
        cols = r + [None] * 12
        series = {2021: number(cols[1]), 2022: number(cols[4]), 2023: number(cols[8])}
        out[kind][code] = {y: round(v * 1000) for y, v in series.items() if v is not None}
    if unknown:
        raise ValueError(f"yearbook I.1.7: rows not in the name tables: {unknown}")
    for inner, outer in COUNTED_INSIDE.items():
        out["unit"][outer] = {y: v - out["unit"][inner].get(y, 0) for y, v in out["unit"][outer].items()}
    missing = set(UNIT_NAMES.values()) - set(out["unit"])
    if missing or set(TOWN_NAMES) - set(out["town"]):
        raise ValueError(f"yearbook I.1.7 lacks units {sorted(missing)} or towns "
                         f"{sorted(set(TOWN_NAMES) - set(out['town']))}")
    return out


def yearbook_rates(sheet: str, year: int):
    """{unit code: value} and {town key: value} of a per-rayon rate table, in the column of `year` (the header row of
    years names the columns). A unit the table does not list is absent, never 0."""
    rows = sheet_rows(sheet)
    header = next(r for r in rows if sum(1 for v in r if isinstance(v, float) and 2000 < v < 2100) >= 3)
    col = next(i for i, v in enumerate(header) if isinstance(v, float) and int(v) == year)
    units, towns = {}, {}
    for r in rows:
        if not r or not isinstance(r[0], str):
            continue
        kind, code = classify(r[0])
        value = number(r[col]) if len(r) > col else None
        if value is None:
            continue
        if kind == "unit":
            units[code] = value
        elif kind == "town":
            towns[code] = value
    for inner, outer in COUNTED_INSIDE.items():
        units.setdefault(inner, units.get(outer))
    return units, towns
