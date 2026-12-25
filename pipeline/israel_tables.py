"""The spreadsheets of the Israel edition, read with the standard library (docs/ISRAEL_INPUTS.md describes them)."""

from __future__ import annotations

import re
import zipfile
from xml.etree import ElementTree

from .israel_inputs import SOURCE_DIR

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def sheet(rel, number=0):
    """[{column letters: text}] of one worksheet, in file order; empty cells are left out."""
    with zipfile.ZipFile(SOURCE_DIR / rel) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for item in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{NS}si"):
                shared.append("".join(t.text or "" for t in item.iter(f"{NS}t")))
        names = [n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
        names.sort(key=lambda n: int(re.findall(r"\d+", n)[-1]))
        rows = []
        for row in ElementTree.fromstring(z.read(names[number])).iter(f"{NS}row"):
            cells = {}
            for c in row.iter(f"{NS}c"):
                value = c.find(f"{NS}v")
                if value is not None and value.text is not None:
                    text = shared[int(value.text)] if c.get("t") == "s" else value.text
                    cells[re.match(r"[A-Z]+", c.get("r"))[0]] = text.strip()
            rows.append(cells)
    return rows


def localities():
    """{CBS code: name, Hebrew name, district, authority code, population (None where CBS leaves it blank), ITM position}
    of the 2025 localities file."""
    header, *rows = sheet("population/localities_2025.xlsx")
    column = {name: letters for letters, name in header.items()}
    out = {}
    for row in rows:
        def get(name, row=row):
            return row.get(column[name]) or None
        if not get("סמל יישוב"):
            continue
        people, itm = get("סך הכל אוכלוסייה 2025"), (get("קואורדינטות") or "").split(".")[0]
        out[int(get("סמל יישוב"))] = {
            "name": get("שם יישוב באנגלית") or get("תעתיק"), "hebrew": get("שם יישוב"), "district": get("סמל מחוז"),
            "authority": get("סמל רשות מקומית"), "population": int(float(people)) if people else None,
            "itm": (int(itm[:6]), int(itm[6:])) if len(itm) == 12 else None}
    return out


def areas_by_district():
    """{district code: km2, lakes included} from Statistical Abstract table 1.1, which leaves out the West Bank."""
    names = {"JERUSALEM": "1", "NORTHERN": "2", "HAIFA": "3", "CENTRAL": "4", "TEL AVIV": "5", "SOUTHERN": "6"}
    out = {}
    for number in range(3):
        try:
            rows = sheet("abstract/st01_01_areas.xlsx", number)
        except IndexError:
            break
        for row in rows:
            texts = list(row.values())
            found = re.match(r"([A-Z ]+?)\s+DISTRICT\b", " ".join(texts[0].split())) if texts else None
            if found and found[1] in names and len(texts) > 1:
                out[names[found[1]]] = int(float(texts[1]))
    return out


# Localities of the 2011 polygons and the 2022 census that the 2025 file lists under a newer one: Sha'are Tiqwa and Ez
# Efrayim are now Sha'ar Shomron.
MERGED = {3720: 3826, 3778: 3826}
DISTRICT_ROWS = {"GRAND TOTAL": "all", "Jerusalem District": "1", "Northern District": "2", "Haifa District": "3",
                 "Central District": "4", "Tel Aviv District": "5", "Southern District": "6",
                 "Judea and Samaria Area": "7"}


def number(text):
    try:
        return float(text)
    except (TypeError, ValueError):  # "..", "-" or an empty cell
        return None


def district_people():
    """{district code, or "all": residents at the end of 2025 (`now`) and in the 2022 census, and `density`}, from tables
    2.12 and 2.16. CBS prints thousands with one decimal, and no density for the West Bank."""
    def first(rel):
        rows = {}
        for row in sheet(rel):
            key = DISTRICT_ROWS.get(re.sub(r"\(\d+\)", "", row.get("A", "")).strip())
            if key and number(row.get("B")) is not None:
                rows.setdefault(key, row)  # the whole population comes first, then the population groups
        return rows
    people, density = first("abstract/st02_12_population.xlsx"), first("abstract/st02_16_density.xlsx")
    return {key: {"now": round(number(row["B"]) * 1000), "census": round(number(row["C"]) * 1000),
                  "density": number(density.get(key, {}).get("B"))} for key, row in people.items()}


def census_population():
    """{locality code: residents in the 2022 census, rounded by CBS to tens}."""
    out = {}
    for row in sheet("population/census_2022_localities.xlsx")[4:]:
        people = number(row.get("E"))
        if row.get("B", "").isdigit() and not row.get("C") and people is not None:
            code = MERGED.get(int(row["B"]), int(row["B"]))
            out[code] = out.get(code, 0) + round(people)
    return out


def authorities():
    """{authority code: municipal status, km2, share under 18 and share of 65 or over} at the end of 2024."""
    header, *rows = sheet("authorities/local_authorities_2024.xlsx", 1)[3:]
    ages = rows[0]
    if (header.get("K", "")[:3], ages.get("AE"), ages.get("AF")) != ("שטח", "בני 65 ומעלה", "בני 17-0"):
        raise ValueError("the columns of the local authorities file have moved")
    out = {}
    for row in rows:
        if row.get("B", "").isdigit():
            km2, elders, children = (number(row.get(c)) for c in ("K", "AE", "AF"))
            out[row["B"]] = {"status": row["D"], "km2": km2 and round(km2, 2),
                             "elders": elders and round(elders / 100, 4), "children": children and round(children / 100, 4)}
    return out
