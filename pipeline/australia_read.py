"""Readers for the Australia edition's raw files (data/raw/australia/, described in docs/AUSTRALIA_INPUTS.md).

Standard library only (the `build` group has no openpyxl): workbooks are streamed with `zipfile` + `iterparse`, Census
DataPacks are read member by member, and ABS Data API CSVs with `csv`. Every reader returns plain dicts and lists; a
figure that is blank, "-", "np" or not a number comes back as None, never 0.
"""

from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from functools import lru_cache

from .core.paths import RAW

SOURCE_DIR = RAW / "australia"
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def number(text):
    """'1,671' -> 1671.0; '', '-', 'np', '..', 'n.a.' -> None."""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return float(text)
    t = str(text).strip().replace(",", "").replace("$", "")
    try:
        return float(t)
    except ValueError:
        return None


def col_index(ref):
    """'AB12' -> 27 (0-based column)."""
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


# ------------------------------------------------------------------------------------------------ workbooks
def _shared_strings(z):
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out = []
    with z.open("xl/sharedStrings.xml") as f:
        for _, el in ET.iterparse(f):
            if el.tag == NS + "si":
                out.append("".join(t.text or "" for t in el.iter(NS + "t")))
                el.clear()
    return out


def sheet_names(path):
    """[(name, member path)] in workbook order."""
    with zipfile.ZipFile(path) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels}
        out = []
        for s in wb.find(NS + "sheets"):
            t = target[s.get(REL + "id")].lstrip("/")
            out.append((s.get("name"), t if t.startswith("xl/") else "xl/" + t))
        return out


def xlsx_rows(path, sheet):
    """Yield each row of one sheet as a list of cell values (str for text, float for numbers, None for blanks), with
    the row number (1-based). `sheet` is a name or a 0-based index. Streams, so 368k-row sheets are fine."""
    names = sheet_names(path)
    member = names[sheet][1] if isinstance(sheet, int) else dict(names)[sheet]
    with zipfile.ZipFile(path) as z:
        strings = _shared_strings(z)
        with z.open(member) as f:
            for _, el in ET.iterparse(f):
                if el.tag != NS + "row":
                    continue
                row = []
                for c in el.findall(NS + "c"):
                    i = col_index(c.get("r"))
                    while len(row) < i:
                        row.append(None)
                    t = c.get("t")
                    v = c.find(NS + "v")
                    if t == "s":
                        val = strings[int(v.text)] if v is not None else None
                    elif t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(NS + "t"))
                    elif t in ("str", "e"):
                        val = v.text if v is not None else None
                    elif v is not None and v.text is not None:
                        try:
                            val = float(v.text)
                        except ValueError:
                            val = v.text
                    else:
                        val = None
                    row.append(val)
                yield int(el.get("r")), row
                el.clear()


def xlsx_table(path, sheet, header_row):
    """[{header: value}] for the rows after `header_row` (1-based), headers stripped."""
    header, out = None, []
    for r, row in xlsx_rows(path, sheet):
        if r == header_row:
            header = [str(h).strip() if h is not None else "" for h in row]
        elif header is not None and r > header_row and any(v not in (None, "") for v in row):
            out.append({h: (row[i] if i < len(row) else None) for i, h in enumerate(header) if h})
    return out


def abs_time_series(path, sheet="Data1"):
    """An ABS time-series workbook: ({series id: {"description", "unit", "type"}}, {series id: {period: value}}).
    Row 1 descriptions, row 2 units, row 3 series types, row 10 series ids, data from row 11 with column A the period
    as an Excel serial date."""
    rows = dict(xlsx_rows(path, sheet))
    ids = rows[10]
    meta, data = {}, defaultdict(dict)
    for i, sid in enumerate(ids):
        if i == 0 or not sid:
            continue
        meta[sid] = {"description": rows[1][i], "unit": rows[2][i], "type": rows[3][i]}
    for r in sorted(k for k in rows if k >= 11):
        row = rows[r]
        if not row or row[0] is None:
            continue
        period = int(row[0])
        for i, sid in enumerate(ids):
            if i and sid and i < len(row) and isinstance(row[i], float):
                data[sid][period] = row[i]
    return meta, dict(data)


def excel_year(serial):
    """Excel serial date -> calendar year (46174 = 2026-06-01 -> 2026)."""
    import datetime
    return (datetime.date(1899, 12, 30) + datetime.timedelta(days=int(serial))).year


# ------------------------------------------------------------------------------------------------ census
@lru_cache(maxsize=None)
def _members(path):
    with zipfile.ZipFile(path) as z:
        return z.namelist()


def census_pack(profile, geo):
    return SOURCE_DIR / "census" / f"2021_{profile}_{geo}_for_AUS_short-header.zip"


@lru_cache(maxsize=None)
def census_table(profile, geo, table):
    """{geography code: {column: float}} of one Census DataPack table (G01, G54A, W09B, T01...), all its parts
    merged when `table` names the whole table (e.g. "G54" reads G54A..G54D). LGA codes lose their "LGA" prefix, POW
    codes theirs. Values that are not numbers are left out."""
    path = census_pack(profile, geo)
    pat = re.compile(rf"2021Census_{table}[A-Z]?_AUST?_[A-Z0-9_]+\.csv$" if len(table) == 3 else
                     rf"2021Census_{table}_AUST?_[A-Z0-9_]+\.csv$")
    names = [n for n in _members(path) if pat.search(n.split("/")[-1])]
    if not names:
        raise KeyError(f"no {table} in {path.name}")
    out = defaultdict(dict)
    with zipfile.ZipFile(path) as z:
        for name in names:
            with io.TextIOWrapper(z.open(name), encoding="utf-8-sig") as f:
                reader = csv.reader(f)
                header = next(reader)
                for row in reader:
                    code = re.sub(r"^(LGA|POW_)", "", row[0].strip())
                    rec = out[code]
                    for h, v in zip(header[1:], row[1:]):
                        try:
                            rec[h.strip()] = float(v)
                        except ValueError:
                            pass
    return dict(out)


@lru_cache(maxsize=None)
def census_long_names(profile):
    """{short header: {"long", "heading"}} from the DataPack metadata workbook (sheet 'Cell Descriptors Information')."""
    path = census_pack(profile, "AUS")
    meta = next(n for n in _members(path) if re.search(rf"Metadata_2021_{profile}_DataPack", n))
    with zipfile.ZipFile(path) as z:
        data = z.read(meta)
    tmp = SOURCE_DIR / f".meta_{profile}.xlsx"
    if not tmp.exists() or tmp.stat().st_size != len(data):
        tmp.write_bytes(data)
    out = {}
    header = None
    sheet = next(n for n, _ in sheet_names(tmp) if "Descriptor" in n)
    for _, row in xlsx_rows(tmp, sheet):
        cells = [str(c).strip() if c is not None else "" for c in row]
        if header is None:
            if "Short" in cells and "Long" in cells:
                header = cells
            continue
        rec = dict(zip(header, cells))
        if rec.get("Short"):
            out.setdefault(rec["Short"], {"long": rec.get("Long", ""), "heading": rec.get("Column heading description in profile", "")})
    return out


# ------------------------------------------------------------------------------------------------ ABS Data API
def sdmx_rows(rel):
    """Rows of an ABS Data API CSV as dicts (codes; labelled files also carry label columns)."""
    with (SOURCE_DIR / rel).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read_csv(rel, skip=0, encoding="utf-8-sig"):
    with (SOURCE_DIR / rel).open(encoding=encoding, newline="") as f:
        for _ in range(skip):
            f.readline()
        return list(csv.reader(f))
