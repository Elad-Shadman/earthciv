"""Census readers for the Sri Lanka edition: every DS-division table of the Census of Population and Housing 2024 the
build uses, the 2012 census by DS division (Statistical Abstract Table 2.7) and the local-authority split of each DS
division's people (municipal council, urban council, pradeshiya sabha).

Every table is joined to the COD-AB v03 DS P-codes through data/raw/srilanka/extracted/ds_crosswalk.csv (census names
within each district) or, for the GN-level and single-year workbooks, through its `dcs2024_code` column (DCS district
and DS codes). Kalmunai and Kalmunai North Sub share one COD-AB polygon (LK5221): their rows are summed. A value that
is not published stays None; nothing is filled with zero. docs/SRILANKA.md lists each table and how it is used.

Ethnicity and religion (Tables A6 and A7) are read here only for the context lenses in pipeline/srilanka.py
(`ethnicity()` and `religion()`): no other function reads those workbooks, and no other module calls these two.
"""

from __future__ import annotations

import csv
import difflib
import re
from collections import defaultdict
from functools import cache

from .core.paths import RAW
from .srilanka_extract import district_pcode, norm, read_xlsx

SOURCE_DIR = RAW / "srilanka"
EXTRACTED = SOURCE_DIR / "extracted"
CENSUS_YEAR = 2024
PREVIOUS_CENSUS = 2012




def read_csv(name):
    with (EXTRACTED / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def number(text):
    """A census cell as a number; blanks, '-' and '..' (not published) as None."""
    text = (text or "").strip().replace(",", "")
    if text in ("", "-", "..", "–"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


# ------------------------------------------------------------------------------------------------- the joins
@cache
def crosswalk():
    """[row] of ds_crosswalk.csv (340 census rows on 339 polygons)."""
    return read_csv("ds_crosswalk.csv")


@cache
def census_names():
    """{(adm2_pcode, census 2024 name): adm3_pcode}."""
    return {(r["adm2_pcode"], r["census2024_name"]): r["adm3_pcode"] for r in crosswalk()}


@cache
def dcs_codes():
    """{DCS district*100 + DS code (int): adm3_pcode} for the GN-level and single-year workbooks."""
    return {int(r["dcs2024_code"]): r["adm3_pcode"] for r in crosswalk() if r["dcs2024_code"]}


def _match(district, name):
    """The adm3 P-code of a DS name printed in a census table of `district` (exact census name, else the closest
    census name of the district, which must be a clear spelling variant)."""
    names = census_names()
    if (district, name) in names:
        return names[(district, name)]
    pool = [n for d, n in names if d == district]
    best = max(pool, key=lambda n: difflib.SequenceMatcher(None, norm(n), norm(name)).ratio())
    score = difflib.SequenceMatcher(None, norm(best), norm(name)).ratio()
    if score < 0.75:
        raise ValueError(f"census table DS name {name!r} ({district}) matches no division (best {best!r}, {score:.2f})")
    return names[(district, best)]


def ds_table(rel, columns, name_column=None):
    """{adm3_pcode: {key: number}} from a census 2024 DS workbook. `columns` is {key: [column letters]} (several
    letters are summed; a sum with a missing part is None). District header rows ('X District') set the district;
    the national row is skipped. Rows of one polygon (Kalmunai) are added together."""
    rows = next(read_xlsx(SOURCE_DIR / rel))[1]
    first = next(iter(columns.values()))[0]
    out, district = {}, None
    for row in rows:
        label = None
        for col in ([name_column] if name_column else ["A", "B"]):
            text = (row.get(col) or "").strip()
            if text:
                label, label_col = text, col
                break
        if not label or number(row.get(first)) is None:
            continue
        english = re.sub(r"\s+", " ", re.split(r"\n|\|", label)[-1]).strip()
        if english.lower().endswith("district"):
            district = district_pcode(english[: -len("district")])
            continue
        if "sri lanka" in english.lower() or district is None:
            continue
        pcode = _match(district, english)
        values = {}
        for key, letters in columns.items():
            parts = [number(row.get(c)) for c in letters]
            values[key] = None if any(p is None for p in parts) else sum(parts)
        if pcode in out:
            values = {k: None if v is None or out[pcode][k] is None else v + out[pcode][k] for k, v in values.items()}
        out[pcode] = values
    if len(out) != 339:
        raise ValueError(f"{rel}: {len(out)} DS polygons, expected 339")
    return out


# -------------------------------------------------------------------------------------------- population 2024
@cache
def ds_population():
    """{adm3_pcode: Table A5 row (persons, male, female, age bands as ints)}: the census day population."""
    out = {}
    for r in read_csv("census2024_ds_population.csv"):
        out[r["adm3_pcode"]] = {k: int(r[k]) for k in ("persons", "male", "female", "age_0_14", "age_15_59",
                                                       "age_60_64", "age_65_plus")}
    return out


@cache
def single_years():
    """{adm3_pcode: (both sexes by age 0..95 (95 = '95 & over'), female total)} from the single-year workbook."""
    rows = next(read_xlsx(SOURCE_DIR / "census2024/single_year_age_by_district_ds_sex.xlsx"))[1]
    header = next(r for r in rows if (r.get("E") or "").strip() == "All ages")
    ages = {}  # column letter (Both Sexes) -> age
    for col, text in header.items():
        text = (text or "").strip()
        if text == "Under 1":
            ages[col] = 0
        elif text.isdigit():
            ages[col] = int(text)
        elif text.startswith("95"):
            ages[col] = 95
    out = {}
    codes = dcs_codes()
    for r in rows:
        a, c = (r.get("A") or "").strip(), (r.get("C") or "").strip()
        if not (a.isdigit() and c.isdigit()):
            continue
        pcode = codes[int(a) * 100 + int(c)]
        counts = [0] * 96
        for col, age in ages.items():
            counts[age] += int(float(r.get(col) or 0))
        female = int(float(r["G"]))
        if pcode in out:  # Kalmunai and Kalmunai North Sub
            counts = [x + y for x, y in zip(counts, out[pcode][0])]
            female += out[pcode][1]
        out[pcode] = (counts, female)
    if len(out) != 339:
        raise ValueError(f"single-year ages: {len(out)} DS polygons")
    return out


def median_age(counts):
    """Median age from single years (each year spans [age, age + 1); 95 & over is taken as 95-100)."""
    total = sum(counts)
    seen = 0
    for age, n in enumerate(counts):
        if n and seen + n >= total / 2:
            return round(age + (total / 2 - seen) / n * (5 if age == 95 else 1), 1)
        seen += n
    return None


@cache
def local_authority_split():
    """{adm3_pcode: {"MC": persons, "UC": persons, "PS": persons, "total": persons}}: people of each DS division by
    the kind of local authority they live under (GN-level workbook, summed over the GN divisions)."""
    rows = next(read_xlsx(SOURCE_DIR / "census2024/GN_population_by_local_government_area.xlsx"))[1]
    codes = dcs_codes()
    out = defaultdict(lambda: {"MC": 0, "UC": 0, "PS": 0, "total": 0})
    national = None
    for r in rows:
        a, c, e = ((r.get(k) or "").strip() for k in "ACE")
        if a == "Sri Lanka":
            national = {k: int(float(r[col])) for k, col in (("total", "G"), ("MC", "H"), ("UC", "I"), ("PS", "J"))}
        if not (a.isdigit() and c.isdigit() and e):
            continue  # district and DS subtotal rows
        row = out[codes[int(a) * 100 + int(c)]]
        for key, col in (("total", "G"), ("MC", "H"), ("UC", "I"), ("PS", "J")):
            row[key] += int(float(r.get(col) or 0))
    for key in ("total", "MC", "UC", "PS"):
        got = sum(v[key] for v in out.values())
        if got != national[key]:
            raise ValueError(f"local-authority split: GN rows add to {got} {key}, the workbook prints {national[key]}")
    return dict(out)


# ------------------------------------------------------------------------------------------------ census 2012
def _district(words):
    """The P-code of the district named by the last words of a printed row ('Killinochchi' is Kilinochchi)."""
    from .srilanka_extract import admin

    names = {n: p for p, (n, _) in admin()["adm2"].items()}
    for k in range(1, 4):
        tail = " ".join(words[-k:])
        pcode = district_pcode(tail)
        if pcode:
            return pcode
        best = max(names, key=lambda n: difflib.SequenceMatcher(None, norm(n), norm(tail)).ratio())
        if difflib.SequenceMatcher(None, norm(best), norm(tail)).ratio() >= 0.9:
            return names[best]
    raise ValueError(f"no district in {' '.join(words)!r}")


@cache
def population_2012():
    """({adm2_pcode: persons}, national persons) on census day 2012, from the district rows of Abstract Table 2.7.
    Districts, not DS divisions: several DS divisions were split or redrawn after 2012 (Nuwara Eliya, Galle, Jaffna,
    Batticaloa), so a DS division's 2012 count is not on its 2024 boundary. District boundaries did not change."""
    from .srilanka_extract import pdf_lines

    lines = pdf_lines("abstract/2.7_ds_population_2012.pdf", range(1, 7))
    numbers = re.compile(r"(\d[\d,.]*)\s+(\d[\d,.]*)\s+(\d[\d,.]*)\s*$")
    out = {}
    for line in lines:
        m = numbers.search(line)
        text = line[:m.start()].strip() if m else ""
        if not m or not text.endswith("District"):
            continue
        persons, male, female = (int(re.sub(r"[,.]", "", g)) for g in m.groups())  # 'Colombo District 2.324,349'
        if persons != male + female:
            raise ValueError(f"Table 2.7: {line!r} does not add up")
        out[_district(text[: -len("District")].split())] = persons
    if len(out) != 25:
        raise ValueError(f"Table 2.7: {len(out)} districts")
    return out, sum(out.values())
