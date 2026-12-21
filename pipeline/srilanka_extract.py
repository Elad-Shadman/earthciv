"""Turn the Sri Lanka raw files that are not tables yet into clean CSV / GeoJSON in data/raw/srilanka/extracted/.

Runs offline on the cached files of pipeline/srilanka_inputs.py. Each extractor is small and names the PDF page and
table it reads, so a figure can be checked against the publication by eye; where a table prints a total, the
extractor checks that its rows add up to it (and raises if they do not). docs/SRILANKA_INPUTS.md lists every output,
its columns and the rows that were checked by hand.

Geography: every district row carries the OCHA COD-AB P-code (adm2_pcode LK11..LK92) and every province row its
adm1_pcode (LK1..LK9); DS division rows carry adm3_pcode (LK1103...) through ds_crosswalk.csv.

    uv run --group build python -m pipeline.srilanka_extract [name ...]
"""

from __future__ import annotations

import collections
import csv
import difflib
import io
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

from .core.paths import RAW
from .core.store import atomic_write_text

SOURCE_DIR = RAW / "srilanka"
OUT = SOURCE_DIR / "extracted"
MAIN_ROADS = ("motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary")

# English spellings as printed in DCS, CBSL and LFS tables -> the COD-AB district name. Only spellings, no figures.
DISTRICT_ALIASES = {"nuwaraeliya": "Nuwara Eliya", "moneragala": "Monaragala", "rathnapura": "Ratnapura",
                    "vavunia": "Vavuniya"}
PROVINCE_RE = re.compile(r"^(North[ -]Western|North[ -]Central|Western|Central|Southern|Northern|Eastern|Uva|"
                         r"Sabaragamuwa)\b")
NUMBER = re.compile(r"^-?\d[\d,]*(\.\d+)?$")
MISSING = {"..", "-", "\u2013", "\u2014", "...", "n.a.", "na", "NA"}


# ------------------------------------------------------------------------------------------------------- helpers
def write_csv(name, header, rows):
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    atomic_write_text(OUT / name, buf.getvalue())
    return len(rows)


def write_json(name, obj):
    atomic_write_text(OUT / name, json.dumps(obj, ensure_ascii=False, separators=(",", ":")))


def num(token):
    """A printed number as int or float; '..', '-' and blanks (not published) as None."""
    token = token.strip().rstrip("*")
    if token in MISSING or token == "":
        return None
    value = token.replace(",", "")
    return float(value) if "." in value else int(value)


def is_num(token):
    return bool(NUMBER.match(token)) or token in MISSING


def check_total(label, rows, total, tolerance=0):
    """Raise unless sum(rows) is within `tolerance` of the printed `total` (rows with None are skipped)."""
    got = sum(v for v in rows if v is not None)
    if abs(got - total) > tolerance:
        raise ValueError(f"{label}: rows add up to {got}, the table prints {total}")


def norm(name):
    return re.sub(r"[^a-z]", "", name.lower())


def pdf_lines(rel, pages, nospace=False, min_size=None, crop=None):
    """Text lines of the given 1-based PDF pages. nospace drops stray space glyphs (the DCS 2025-26 mid-year table
    prints them inside numbers); min_size drops superscript footnote digits; crop=(x0, x1) keeps one column band."""
    import pdfplumber

    out = []
    with pdfplumber.open(SOURCE_DIR / rel) as pdf:
        for n in pages:
            page = pdf.pages[n - 1]
            if crop:
                page = page.crop((crop[0] * page.width, 0, crop[1] * page.width, page.height))
            if nospace or min_size:
                page = page.filter(lambda o: o.get("object_type") != "char" or not (
                    (nospace and o["text"].isspace()) or (min_size and o["size"] < min_size and o["text"].isdigit())))
            out.extend((page.extract_text() or "").splitlines())
    return out


_ADMIN = None


def admin():
    """COD-AB admin tables: {'adm1': {pcode: name}, 'adm2': {pcode: (name, adm1)}, 'adm3': [(pcode, name, adm2)]}."""
    global _ADMIN
    if _ADMIN is None:
        sheets = dict(read_xlsx(SOURCE_DIR / "cod_ab" / "lka_admin_boundaries.xlsx",
                                only=("lka_admin1", "lka_admin2", "lka_admin3")))
        _ADMIN = {"adm1": {r["E"]: r["A"] for r in sheets["lka_admin1"][1:]},
                  "adm2": {r["E"]: (r["A"], r["J"]) for r in sheets["lka_admin2"][1:]},
                  "adm3": [(r["E"], r["A"], r["J"]) for r in sheets["lka_admin3"][1:]]}
    return _ADMIN


def district_pcode(name):
    by_name = {norm(n): p for p, (n, _) in admin()["adm2"].items()}
    key = norm(name)
    return by_name.get(key) or by_name.get(norm(DISTRICT_ALIASES.get(key, "")))


def province_pcode(name):
    by_name = {norm(n): p for p, n in admin()["adm1"].items()}
    return by_name[norm(name)]


_DISTRICT_RE = None


def district_rows(lines, ncols, min_cols=None):
    """Rows of a district table: for each line holding an English district name followed by number tokens, yield
    (adm2_pcode, printed name, [ncols values]). Lines are trilingual; the English name is matched anywhere."""
    global _DISTRICT_RE
    if _DISTRICT_RE is None:
        names = [n for n, _ in admin()["adm2"].values()] + ["Nuwara-eliya", "NuwaraEliya", "Moneragala", "Rathnapura",
                                                              "Vavunia"]
        alt = "|".join(sorted((re.escape(n).replace(r"\ ", r"[ -]?") for n in names), key=len, reverse=True))
        _DISTRICT_RE = re.compile(rf"(?<![A-Za-z])({alt})(?:\s*\(\d\))?(?![A-Za-z])", re.I)
    seen = set()
    for line in lines:
        m = _DISTRICT_RE.search(line)
        if not m:
            continue
        tokens = line[m.end():].split()
        values = []
        for tok in tokens:
            if not is_num(tok):
                break
            values.append(tok)
        if len(values) < (min_cols or ncols):
            continue
        pcode = district_pcode(m.group(1))
        if pcode in seen:
            continue
        seen.add(pcode)
        yield pcode, m.group(1), [num(v) for v in values[:ncols]]


def total_row(lines, label, ncols):
    """The numbers after `label` (e.g. 'Sri Lanka', 'Total') on the first line where it is followed by ncols numbers."""
    for line in lines:
        i = line.find(label)
        if i < 0:
            continue
        tokens = line[i + len(label):].split()[:ncols]
        if len(tokens) == ncols and all(is_num(t) for t in tokens):
            return [num(t) for t in tokens]
    raise ValueError(f"no {label!r} row")


def all_25(rows, label):
    if len({r[0] for r in rows}) != 25:
        raise ValueError(f"{label}: {len(rows)} districts, expected 25")
    return rows


def adm2(pcode):
    name, parent = admin()["adm2"][pcode]
    return [pcode, name, parent]


# ---------------------------------------------------------------------------------------------------------- xlsx
def read_xlsx(path, only=None):
    """Yield (sheet name, [row dicts keyed by column letter]) from an .xlsx with the standard library only."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with zipfile.ZipFile(path) as z:
        strings = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.parse(z.open("xl/sharedStrings.xml")).getroot().iter(f"{ns}si"):
                strings.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        rels = {r.get("Id"): r.get("Target") for r in ET.parse(z.open("xl/_rels/workbook.xml.rels")).getroot()}
        for sheet in ET.parse(z.open("xl/workbook.xml")).getroot().iter(f"{ns}sheet"):
            if only and sheet.get("name") not in only:
                continue
            target = rels[sheet.get(rid)].lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            rows = []
            for row in ET.parse(z.open(target)).getroot().iter(f"{ns}row"):
                cells = {}
                for c in row.iter(f"{ns}c"):
                    col = re.match(r"[A-Z]+", c.get("r")).group()
                    v = c.find(f"{ns}v")
                    if c.get("t") == "s" and v is not None:
                        cells[col] = strings[int(v.text)]
                    elif c.get("t") == "inlineStr":
                        cells[col] = "".join(t.text or "" for t in c.iter(f"{ns}t"))
                    else:
                        cells[col] = v.text if v is not None else None
                rows.append(cells)
            yield sheet.get("name"), rows


# ------------------------------------------------------------------------------------------- OSM main roads
def main_roads():
    """OSM motorways, trunk, primary and secondary roads as GeoJSON lines (from the HOT GeoParquet export)."""
    import duckdb
    import shapely

    con = duckdb.connect()
    rows = con.execute(
        "SELECT id, name, name_en, highway, adm1_pcode, adm2_pcode, geom::BLOB FROM read_parquet(?) "
        f"WHERE highway IN ({', '.join('?' * len(MAIN_ROADS))}) ORDER BY id",
        [str(SOURCE_DIR / "osm" / "roads.parquet"), *MAIN_ROADS]).fetchall()
    features = []
    for osm_id, name, name_en, highway, adm1, adm2_, wkb in rows:
        geometry = shapely.set_precision(shapely.from_wkb(wkb), 1e-5)  # ~1 m; the hexes are 3 km
        features.append({"type": "Feature", "properties": {"osm_id": osm_id, "name": name, "name_en": name_en,
                                                           "highway": highway, "adm1_pcode": adm1, "adm2_pcode": adm2_},
                         "geometry": json.loads(shapely.to_geojson(geometry))})
    write_json("osm_main_roads.geojson", {"type": "FeatureCollection", "features": features})
    return len(features)


# ---------------------------------------------------------------------------------- DS divisions (census 2024)
# Census names that a string ratio alone would pair wrongly or not at all; keyed by (adm2_pcode, census name).
DS_OVERRIDES = {("LK21", "Kandy Four Gravets & Gangawata Korale"): "LK2130",
                ("LK53", "Trincomalee Town and Gravets"): "LK5315",
                ("LK51", "Koralai Pattu (Valachchenai)"): "LK5109"}
# The census splits Kalmunai into two DS divisions; COD-AB v03 has one Kalmunai polygon, which takes both.
DS_MERGED = {("LK52", "Kalmunai North Sub"): "LK5221"}


def match_names(source, target):
    """Pair two lists of names one to one: exact normalised matches first, then the best remaining string ratio
    (names compared with and without their bracketed part). Returns {source name: (target name, method, score)}."""
    out, left = {}, list(target)
    for s in source:
        hits = [t for t in left if norm(t) == norm(s)]
        if hits:
            out[s] = (hits[0], "exact", 1.0)
            left.remove(hits[0])
    pairs = []
    for s in source:
        if s in out:
            continue
        for t in left:
            score = max(difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()
                        for a in (s, re.sub(r"\(.*?\)", "", s)) for b in (t, re.sub(r"\(.*?\)", "", t)))
            pairs.append((score, s, t))
    for score, s, t in sorted(pairs, reverse=True):
        if s not in out and t in left:
            out[s] = (t, "fuzzy", round(score, 3))
            left.remove(t)
    return out


def census_ds_rows(rel):
    """(adm2_pcode, English DS name, row) for every DS division row of a census 2024 DS workbook (A5/A6/A7 shape:
    district header rows 'X District', then its DS rows; trilingual names, English on the last line)."""
    rows = next(read_xlsx(SOURCE_DIR / rel))[1]
    district = None
    for row in rows:
        label = (row.get("B") or "").strip()
        if not label or not row.get("C"):
            continue
        english = label.split("\n")[-1].strip()
        if english.endswith("District"):
            district = district_pcode(english[: -len("District")])
            continue
        if "Sri Lanka" in english or district is None:
            continue
        yield district, re.sub(r"\s+", " ", english), row


def ds_crosswalk():
    """Census 2024 DS division names (A5) -> COD-AB adm3 P-codes, matched within each district."""
    census = collections.defaultdict(list)
    for district, name, _ in census_ds_rows("census2024/PopulationA_A5.xlsx"):
        census[district].append(name)
    cod = collections.defaultdict(dict)
    for pcode, name, district in admin()["adm3"]:
        cod[district][name] = pcode
    out = []
    for district in sorted(cod):
        names = [n for n in census[district] if (district, n) not in DS_OVERRIDES and (district, n) not in DS_MERGED]
        pinned = {DS_OVERRIDES[(district, n)] for n in census[district] if (district, n) in DS_OVERRIDES}
        targets = [n for n, p in cod[district].items() if p not in pinned]
        matched = match_names(names, targets)
        for name in census[district]:
            if (district, name) in DS_OVERRIDES:
                pcode = DS_OVERRIDES[(district, name)]
                cod_name = next(n for n, p in cod[district].items() if p == pcode)
                method, score = "override", ""
            elif (district, name) in DS_MERGED:
                pcode = DS_MERGED[(district, name)]
                cod_name = next(n for n, p in cod[district].items() if p == pcode)
                method, score = "merged (shares this COD-AB polygon)", ""
            elif name in matched:
                cod_name, method, score = matched[name]
                pcode = cod[district][cod_name]
            else:
                pcode, cod_name, method, score = "", "", "unmatched", ""
            out.append([*adm2(district), pcode, cod_name, name, method, score])
        used = {r[3] for r in out}
        for name, pcode in cod[district].items():
            if pcode not in used:
                out.append([*adm2(district), pcode, name, "", "no census row", ""])  # none at present
    # the DCS 2024 district + DS code (single-year-of-age workbook), which the GN-level workbooks also use; it
    # equals the COD-AB P-code digits for most divisions but not all, so it is matched by name within the district
    dcs = collections.defaultdict(dict)
    for row in next(read_xlsx(SOURCE_DIR / "census2024/single_year_age_by_district_ds_sex.xlsx"))[1]:
        a, c = (row.get("A") or "").strip(), (row.get("C") or "").strip()
        if a.isdigit() and c.isdigit():
            dcs[district_pcode((row.get("B") or "").strip())][(row.get("D") or "").strip()] = f"{int(a)}{int(c):02d}"
    for r in out:
        r.append("")
    for district in dcs:
        rows = [r for r in out if r[0] == district and r[5]]
        paired = match_names([r[5] for r in rows], list(dcs[district]))
        for r in rows:
            r[8] = dcs[district][paired[r[5]][0]]
    unmatched = [r for r in out if r[6] == "unmatched"]
    if unmatched:
        raise ValueError(f"unmatched census DS names: {unmatched}")
    return write_csv("ds_crosswalk.csv", ["adm2_pcode", "district", "adm1_pcode", "adm3_pcode", "cod_ab_name",
                                          "census2024_name", "method", "score", "dcs2024_code"], out)


def census_ds_population():
    """Census 2024 Table A5: population by sex and broad age group for every DS division, with its P-code."""
    xwalk = {(r["adm2_pcode"], r["census2024_name"]): r["adm3_pcode"] for r in read_csv("ds_crosswalk.csv")}
    merged = {}
    for district, name, row in census_ds_rows("census2024/PopulationA_A5.xlsx"):
        values = [int(float(row[c])) for c in "CDEFGHI"]
        if values[0] != values[1] + values[2] or values[0] != sum(values[3:]):
            raise ValueError(f"A5 {name}: total does not equal its parts")
        pcode = xwalk[(district, name)]
        if pcode in merged:  # Kalmunai + Kalmunai North Sub -> one COD-AB polygon
            prev = merged[pcode]
            merged[pcode] = [pcode, f"{prev[1]} + {name}", *prev[2:5], *[a + b for a, b in zip(prev[5:], values)]]
        else:
            merged[pcode] = [pcode, name, *adm2(district), *values]
    out = list(merged.values())
    national = next(r for r in next(read_xlsx(SOURCE_DIR / "census2024/PopulationA_A5.xlsx"))[1]
                    if "Sri Lanka" in (r.get("B") or ""))
    check_total("A5 persons", [r[5] for r in out], int(national["C"]))
    return write_csv("census2024_ds_population.csv",
                     ["adm3_pcode", "census2024_name", "adm2_pcode", "district", "adm1_pcode", "persons", "male",
                      "female", "age_0_14", "age_15_59", "age_60_64", "age_65_plus"], out)


def read_csv(name):
    with open(OUT / name, encoding="utf8") as f:
        return list(csv.DictReader(f))


# --------------------------------------------------------------------------------------- mid-year population
def midyear_population():
    """Mid-year population by district and sex, 2014-2024 (3 pages, 4/4/3 years each) and 2025-2026, in thousands."""
    out = []
    for rel, pages, nospace, base in (("population/midyear_district_sex_2014-2024.pdf", (1, 2, 3), False, "2012"),
                                      ("population/midyear_district_sex_2025-2026.pdf", (1,), True, "2024")):
        for page in pages:
            lines = pdf_lines(rel, [page], nospace=nospace)
            years = [y for line in lines[:6] for y in re.findall(r"\b(20\d\d)(\*?)", line)
                     if not line.startswith("Mid-year")]
            ncols = 3 * len(years)
            national = total_row(lines, "Sri Lanka" if not nospace else "SriLanka", ncols)
            rows = all_25(list(district_rows(lines, ncols)), f"{rel} p{page}")
            for i, (year, star) in enumerate(years):
                check_total(f"{year} total", [r[2][3 * i] for r in rows], national[3 * i], tolerance=6)
                out.append(["LK", "Sri Lanka", "", int(year), *national[3 * i: 3 * i + 3], bool(star), base])
                for pcode, _, values in rows:
                    out.append([*adm2(pcode)[:2], adm2(pcode)[2], int(year), *values[3 * i: 3 * i + 3], bool(star),
                                base])
    return write_csv("midyear_population_district.csv",
                     ["pcode", "name", "adm1_pcode", "year", "total_thousands", "male_thousands", "female_thousands",
                      "provisional", "census_base"], out)


# ------------------------------------------------------------------------------------- Labour Force Survey 2025
LFS = "labour/LFS2025.pdf"


def lfs_industry_share_district():
    """LFS 2025 Table 4.2 (PDF p37): % of employed by major industry group, per district."""
    lines = pdf_lines(LFS, [37])
    rows = all_25([r for r in district_rows(lines, 4) if r[2][0] == 100.0], "4.2")
    for _, name, v in rows:
        if abs(sum(v[1:]) - 100) > 0.25:
            raise ValueError(f"4.2 {name}: shares add to {sum(v[1:])}")
    national = total_row(lines, "Total", 4)
    return write_csv("lfs2025_t4_2_industry_share_district.csv",
                     ["adm2_pcode", "district", "adm1_pcode", "total_pct", "agriculture_pct", "industry_pct",
                      "services_pct"], [["LK", "Sri Lanka", "", *national]] + [[*adm2(p), *v] for p, _, v in rows])


def lfs_unemployment_district():
    """LFS 2025 Table 5.3 (PDF p44): unemployment rate (%) by district. The table prints two districts per line."""
    lines = pdf_lines(LFS, [44])
    start = next(i for i, l in enumerate(lines) if "Table 5.3" in l)
    rates = {}
    for line in lines[start:]:
        for m in re.finditer(r"([A-Z][a-z]+(?: Eliya)?) (\d+\.\d)(?=\s|$)", line):
            pcode = district_pcode(m.group(1))
            if pcode and pcode not in rates:
                rates[pcode] = float(m.group(2))
    if len(rates) != 25:
        raise ValueError(f"5.3: {len(rates)} districts")
    national = re.search(r"Total (\d+\.\d) Mullaitivu", "\n".join(lines))
    return write_csv("lfs2025_t5_3_unemployment_district.csv", ["adm2_pcode", "district", "adm1_pcode",
                                                                "unemployment_rate_pct"],
                     [["LK", "Sri Lanka", "", float(national.group(1))]] + [[*adm2(p), rates[p]] for p in sorted(rates)])


def province_rows(lines, ncols):
    out = {}
    for line in lines:
        m = PROVINCE_RE.match(line)
        if not m:
            continue
        tokens = line[m.end():].split()
        if len(tokens) >= ncols and all(is_num(t) for t in tokens[:ncols]):
            out.setdefault(province_pcode(m.group(1).replace("-", " ")), [num(t) for t in tokens[:ncols]])
    if len(out) != 9:
        raise ValueError(f"{len(out)} provinces")
    return out


def adm1(pcode):
    return [pcode, admin()["adm1"][pcode]]


def lfs_province_status():
    """LFS 2025 Table 5.6 (PDF p47): unemployment rate and % distribution of employment status by province."""
    lines = pdf_lines(LFS, [47])
    i = next(i for i, l in enumerate(lines) if l.startswith("Total 3.9 100.0") or re.match(r"Total \d+\.\d 100\.0", l))
    rows = province_rows(lines[i:], 6)
    return write_csv("lfs2025_t5_6_province_status.csv",
                     ["adm1_pcode", "province", "unemployment_rate_pct", "employed_total_pct", "paid_employee_pct",
                      "employer_pct", "own_account_worker_pct", "contributing_family_worker_pct"],
                     [["LK", "Sri Lanka", *total_row(lines[i:], "Total", 6)]] +
                     [[*adm1(p), *v] for p, v in sorted(rows.items())])


def lfs_employment_district():
    """LFS 2025 Tables 13, 13A, 13B (PDF p95-96): employed persons by major industry group per district, by sex."""
    out = []
    page95 = pdf_lines(LFS, [95])
    page96 = pdf_lines(LFS, [96])
    split = next(i for i, l in enumerate(page96) if l.startswith("Table 13B"))
    for sex, lines in (("both", page95), ("male", page96[:split]), ("female", page96[split:])):
        national = total_row(lines, "Total", 8)
        rows = all_25(list(district_rows(lines, 8)), f"13 {sex}")
        for col in (0, 2, 4, 6):
            check_total(f"13 {sex} col {col}", [r[2][col] for r in rows], national[col], tolerance=25)
        for p, _, v in rows:
            check_total(f"13 {sex} {p}", [v[2], v[4], v[6]], v[0], tolerance=3)
        out.append(["LK", "Sri Lanka", "", sex, *national[0::2]])
        out += [[*adm2(p), sex, *v[0::2]] for p, _, v in rows]
    return write_csv("lfs2025_t13_employment_district.csv",
                     ["adm2_pcode", "district", "adm1_pcode", "sex", "employed", "agriculture", "industry",
                      "services"], out)


ISCO = {"1": "Managers, senior officials and legislators", "2": "Professionals",
        "3": "Technicians and associate professionals", "4": "Clerks and clerical support workers",
        "5": "Services and sales workers", "6": "Skilled agricultural, forestry and fishery workers",
        "7": "Craft and related trades workers", "8": "Plant and machine operators and assemblers",
        "9": "Elementary occupations", "0": "Armed forces occupations and unidentified occupations"}
ISIC = {"1": "A Agriculture, forestry and fishing", "2": "B Mining and quarrying", "3": "C Manufacturing",
        "6": "D,E,F Construction, electricity, gas, steam, air conditioning, water supply, sewerage, waste",
        "7": "G Wholesale and retail trade, repair of motor vehicles and motorcycles",
        "8": "H Transportation and storage", "9": "I Accommodation and food service activities",
        "10": "J Information and communication", "11": "K Financial and insurance activities",
        "13": "M Professional, scientific and technical activities",
        "14": "N Administrative and support service activities",
        "15": "O Public administration and defence, compulsory social security", "16": "P Education",
        "17": "Q Human health and social work activities", "19": "S Other service activities",
        "20": "T Activities of households as employers, own-use production",
        "other": "Other: L Real estate, R Arts, entertainment and recreation, U Extraterritorial organisations"}


def lfs_province_matrix(page, codes, label, name):
    lines = pdf_lines(LFS, [page])
    header = next(l for l in lines if l.split()[:3] == list(codes)[:3])
    if header.split() != list(codes):
        raise ValueError(f"{label}: header {header!r}")
    n = len(codes) + 1
    rows = province_rows(lines, n)
    national = total_row(lines, "Total", n)
    for i in range(n):
        check_total(f"{label} col {i}", [v[i] for v in rows.values()], national[i], tolerance=12)
    out = []
    for p, v in [("LK", national)] + sorted(rows.items()):
        check_total(f"{label} {p}", v[1:], v[0], tolerance=12)
        for code, value in zip(codes, v[1:]):
            out.append([p, "Sri Lanka" if p == "LK" else admin()["adm1"][p], code, label_of(code, label), value])
    return write_csv(name, ["adm1_pcode", "province", "code", "group", "employed"], out)


def label_of(code, label):
    return (ISCO if label == "14" else ISIC)[code]


def lfs_occupation_province():
    """LFS 2025 Table 14 (PDF p97): employed persons by ISCO-08 major group per province."""
    return lfs_province_matrix(97, ("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"), "14",
                               "lfs2025_t14_occupation_province.csv")


def lfs_industry_province():
    """LFS 2025 Table 15 (PDF p98): employed persons by ISIC Rev. 4 group per province."""
    return lfs_province_matrix(98, ("1", "2", "3", "6", "7", "8", "9", "10", "11", "13", "14", "15", "16", "17", "19",
                                    "20", "other"), "15", "lfs2025_t15_industry_province.csv")


# ------------------------------------------------------------------------------------------- HIES 2019 income
def hies_income():
    """HIES 2019 final results Table 01 (PDF p3): mean and median monthly household income (Rs.) by district,
    province and sector, with the 95% interval and CV."""
    lines = pdf_lines("income/HIES2019_final_results.pdf", [3])
    out = [["LK", "Sri Lanka", "country", *total_row(lines, "Sri Lanka", 5)]]
    for sector in ("Urban", "Rural", "Estate"):
        out.append(["", sector, "sector", *total_row(lines, sector + " ", 5)])
    for line in lines:
        m = re.search(r"(?:^|\s)(Western|Central|Southern|Northern|Eastern|North-Western|North-Central|Uva|"
                      r"Sabaragamuwa) ([\d,]+ [\d,]+ [\d,]+ [\d.]+ [\d,]+)", line)
        if m and not any(r[1] == admin()["adm1"][province_pcode(m.group(1).replace("-", " "))] for r in out):
            p = province_pcode(m.group(1).replace("-", " "))
            out.append([p, admin()["adm1"][p], "province", *[num(t) for t in m.group(2).split()]])
    districts = all_25(list(district_rows(lines, 5)), "HIES 01")
    out += [[p, adm2(p)[1], "district", *v] for p, _, v in districts]
    if sum(r[2] == "province" for r in out) != 9:
        raise ValueError("HIES 01: provinces")
    return write_csv("hies2019_t01_household_income.csv",
                     ["pcode", "name", "level", "mean_income_rs", "ci95_low_rs", "ci95_high_rs", "cv_pct",
                      "median_income_rs"], out)


# --------------------------------------------------------------------------------------------- abstract tables
def abstract_poverty():
    """Statistical Abstract 2025 Table 4.6: poverty headcount ratio (%) by district and survey. 1995-96 to 2009-10
    exclude the Northern and Eastern provinces (printed '-'); 2019 uses the 2012/13 line adjusted by the NCPI."""
    lines = pdf_lines("abstract/4.6_poverty_headcount_district.pdf", [1])
    surveys = ["1995-96", "2002", "2006-07", "2009-10", "2012-13", "2016", "2019"]
    rows = all_25(list(district_rows(lines, 7)), "4.6")
    out = [[*adm2(p), s, v] for p, _, values in rows for s, v in zip(surveys, values)]
    return write_csv("abstract_4_6_poverty_headcount_district.csv",
                     ["adm2_pcode", "district", "adm1_pcode", "survey", "poverty_headcount_pct"], out)


def abstract_plantations():
    """Statistical Abstract 2025 Table 5.2: tea, rubber and coconut extent (ha) by district, Census of Agriculture
    2002 and Economic Census 2013/14 (printed 2014). '..' (not available or nil) is null."""
    lines = pdf_lines("abstract/5.2_tea_rubber_coconut_district.pdf", [1])
    rows = all_25(list(district_rows(lines, 6)), "5.2")
    return write_csv("abstract_5_2_tea_rubber_coconut_district.csv",
                     ["adm2_pcode", "district", "adm1_pcode", "tea_ha_2002", "tea_ha_2014", "rubber_ha_2002",
                      "rubber_ha_2014", "coconut_ha_2002", "coconut_ha_2014"], [[*adm2(p), *v] for p, _, v in rows])


def abstract_paddy_extent():
    """Statistical Abstract 2025 Table 5.4 (8 pages, one season per page): paddy extent sown and harvested (ha) by
    irrigation scheme (major, minor, rainfed) and district, Maha 2020/21 to Yala 2024."""
    out = []
    rel = "abstract/5.4_paddy_extent_district.pdf"
    for page in range(1, 9):
        lines = pdf_lines(rel, [page])
        season = next(m for l in lines if "Table" not in l
                      for m in [re.search(r"(Maha|Yala) (\d{4}(?:/\d{4})?)\s*$", l.strip())] if m)
        national = total_row(lines, "Sri Lanka", 8)
        rows = all_25(list(district_rows(lines, 8)), f"5.4 p{page}")
        for col in range(8):
            check_total(f"5.4 {season.group(0)} col {col}", [r[2][col] for r in rows], national[col], tolerance=3)
        for p, name, v in [("LK", "Sri Lanka", national)] + [(p, adm2(p)[1], v) for p, _, v in rows]:
            out.append([p, name, season.group(1), season.group(2), *v])
    return write_csv("abstract_5_4_paddy_extent_district.csv",
                     ["pcode", "name", "season", "year", "sown_major_ha", "sown_minor_ha", "sown_rainfed_ha",
                      "sown_total_ha", "harvested_major_ha", "harvested_minor_ha", "harvested_rainfed_ha",
                      "harvested_total_ha"], out)


def abstract_paddy_production():
    """Statistical Abstract 2025 Table 5.20 (2 pages, two seasons each): paddy production ('000 t) and average yield
    per net hectare (kg) by district, Maha 2022/23 to Yala 2024. '..' = no cultivation (Jaffna in Yala)."""
    out = []
    rel = "abstract/5.20_paddy_production_district.pdf"
    for page in (1, 2):
        lines = pdf_lines(rel, [page])
        head = next(l for l in lines if re.search(r"Maha \d{4}/\d{4}.*Yala \d{4}", l))
        seasons = re.findall(r"(Maha|Yala) (\d{4}(?:/\d{4})?)", head)
        national = total_row(lines, "Sri Lanka", 4)
        rows = all_25(list(district_rows(lines, 4)), f"5.20 p{page}")
        for i, (season, year) in enumerate(seasons):
            check_total(f"5.20 {season} {year}", [r[2][2 * i] for r in rows], national[2 * i], tolerance=6)
            for p, name, v in [("LK", "Sri Lanka", national)] + [(p, adm2(p)[1], v) for p, _, v in rows]:
                out.append([p, name, season, year, v[2 * i], v[2 * i + 1]])
    return write_csv("abstract_5_20_paddy_production_district.csv",
                     ["pcode", "name", "season", "year", "production_thousand_t", "avg_yield_kg_per_net_ha"], out)


def abstract_councils_population():
    """Statistical Abstract 2024 Table 2.4 (2 pages): census 2012 population of every Municipal Council (MC) and
    Urban Council (UC), by sex, with the district subtotal it is printed under. Rows must add to the subtotals."""
    lines = pdf_lines("abstract/2.4_mc_uc_population_2012.pdf", [1, 2])
    out, district, subtotal, members = [], None, None, []

    def close():
        if district:
            check_total(f"2.4 {district}", [m[0] for m in members], subtotal[0])

    for i, line in enumerate(lines):
        d = re.search(r"([A-Z][A-Za-z ]+?) District ([\d,]+) ([\d,]+) ([\d,]+)$", line)
        if d:
            close()
            district, subtotal, members = district_pcode(d.group(1)), [num(t) for t in d.groups()[1:]], []
            continue
        m = re.search(r"((?:[A-Z][\w.'-]*\s?)+?)\s?(MC|UC) ([\d,]+) ([\d,]+) ([\d,]+)$", line)
        if m:
            name, kind = m.group(1).strip(), m.group(2)
        else:
            m = re.search(r"([\d,]+) ([\d,]+) ([\d,]+)$", line)
            if not m or district is None:
                continue
            # a wrapped row: the English name ends the line above, the council type is on the line below
            name = re.search(r"((?:[A-Z][\w.'-]*[ -]?)+)$", lines[i - 1]).group(1).strip()
            kind = re.search(r"\b(MC|UC)\b", lines[i + 1]).group(1)
        values = [num(t) for t in m.groups()[-3:]]
        if values[0] != values[1] + values[2]:
            raise ValueError(f"2.4 {name}: total is not male + female")
        members.append(values)
        out.append([*adm2(district), name, kind, *values])
    close()
    return write_csv("abstract_2_4_council_population_2012.csv",
                     ["adm2_pcode", "district", "adm1_pcode", "council", "type", "population_2012", "male", "female"],
                     out)


def abstract_councils():
    """Statistical Abstract 2024 Tables 15.1 (each Municipal Council) and 15.2 (Urban Councils summed by district),
    2023 provisional: area (km2), registered voters (estimated), members and employees."""
    import pdfplumber

    out = []
    with pdfplumber.open(SOURCE_DIR / "abstract/15.1_municipal_councils.pdf") as pdf:
        words = pdf.pages[0].extract_words()
    area_x = next(w["x0"] for w in words if w["text"] == "Area") - 5
    council_x = next(w["x0"] for w in words if w["text"] == "Council") - 3
    lines = collections.defaultdict(list)
    for w in words:
        lines[round(w["top"])].append(w)
    numbers, names = [], []
    for top, ws in sorted(lines.items()):
        nums = [w["text"] for w in sorted(ws, key=lambda w: w["x0"]) if w["x0"] >= area_x and NUMBER.match(w["text"])]
        if len(nums) == 7:
            numbers.append((top, [num(t) for t in nums]))
        for w in ws:  # English names sit in the band between the Tamil column and the area column
            text = w["text"]
            if text.endswith("Akkaraipattu"):  # glued to the Tamil name in the PDF text layer
                text = "Akkaraipattu"
            elif not council_x <= w["x0"] < area_x:
                continue
            names.append((w["top"], w["x0"], text))
    total = next(v for t, v in numbers if any(w["text"] == "Total" for w in lines[t]))
    rows = {t: [] for t, v in numbers if v is not total}
    for top, x, text in sorted(names):
        if text in ("Total", "Council", "Area", "Municipal", "Km", "Sq.") or not rows:
            continue
        nearest = min(rows, key=lambda t: abs(t - top))
        if abs(nearest - top) <= 12:
            rows[nearest].append(text)
    rows = [[" ".join(rows[t]).replace(" - ", "-").replace("- ", "-"), *v] for t, v in numbers if v is not total]
    for col in range(7):
        check_total(f"15.1 col {col}", [r[col + 1] for r in rows], total[col], tolerance=1 if col == 0 else 0)
    # each MC's district: from Table 2.4's council list (names matched by spelling), else the district of that name
    mc2012 = {r["council"]: r["adm2_pcode"] for r in read_csv("abstract_2_4_council_population_2012.csv")
              if r["type"] == "MC"}
    paired = match_names([r[0] for r in rows], list(mc2012))
    for r in rows:
        hit = paired.get(r[0])
        pcode = mc2012[hit[0]] if hit and hit[2] >= 0.6 else district_pcode(r[0])
        if not pcode:
            raise ValueError(f"15.1: no district for {r[0]}")
        out.append(["MC", pcode, r[0], "", *r[1:]])
    lines = pdf_lines("abstract/15.2_urban_councils.pdf", [1])
    total = total_row(lines, "Total", 8)
    rows = list(district_rows(lines, 8))
    for col in range(8):
        check_total(f"15.2 col {col}", [r[2][col] for r in rows], total[col])
    out += [["UC", p, adm2(p)[1], v[1], v[0], *v[2:]] for p, _, v in rows]
    return write_csv("abstract_15_councils_2023.csv",
                     ["type", "adm2_pcode", "name", "number_of_councils", "area_km2", "registered_voters", "members",
                      "employees_admin_clerical", "employees_technical", "employees_other", "employees_total"], out)


# ----------------------------------------------------------------------------------------- tourism (SLTDA 2023)
SLTDA = "tourism/SLTDA_Annual_Statistical_Report_2023.pdf"


def sltda_cultural_sites():
    """SLTDA Annual Statistical Report 2023 Table 18(b) (PDF p89): foreign and local visitors and ticket income (Rs.)
    at Central Cultural Fund sites, 2023. Two-line site names are joined."""
    lines = pdf_lines(SLTDA, [89])
    rows = []
    for line in lines[lines.index(next(l for l in lines if l.startswith("Visitor Visitor"))) + 1:]:
        tokens = line.split()
        if line.startswith(("Total", "Source")):
            if line.startswith("Total"):
                total = [num(t) for t in tokens[1:7]]
            break
        if len(tokens) > 6 and all(NUMBER.match(t) for t in tokens[-6:]):
            rows.append([" ".join(tokens[:-6]), *[num(t) for t in tokens[-6:]]])
        elif rows:
            rows[-1][0] += " " + line.strip()
    for col in range(6):
        check_total(f"18b col {col}", [r[col + 1] for r in rows], total[col], tolerance=2)  # the print is off by 2 Rs
    for r in rows:
        if r[1] + r[2] != r[3]:
            raise ValueError(f"18b {r[0]}: visitors do not add up")
    return write_csv("sltda2023_t18b_cultural_sites.csv",
                     ["site", "foreign_visitors", "local_visitors", "total_visitors", "local_income_rs",
                      "foreign_income_rs", "total_income_rs"], rows)


def sltda_wildlife_parks():
    """SLTDA Annual Statistical Report 2023 Table 21(a) (PDF p95): local and foreign visitors and income (Rs.) per
    Department of Wildlife Conservation park, 2023."""
    lines = pdf_lines(SLTDA, [95])
    rows, total = [], None
    for line in lines:
        tokens = line.split()
        if len(tokens) > 6 and all(NUMBER.match(t) for t in tokens[-6:]):
            row = [" ".join(tokens[:-6]), *[num(t) for t in tokens[-6:]]]
            if row[0] == "TOTAL":
                total = row[1:]
            else:
                rows.append(row)
    for col in range(6):
        check_total(f"21a col {col}", [r[col + 1] for r in rows], total[col], tolerance=2)
    return write_csv("sltda2023_t21a_wildlife_parks.csv",
                     ["park", "local_visitors", "local_income_rs", "foreign_visitors", "foreign_income_rs",
                      "total_visitors", "total_income_rs"], rows)


# ----------------------------------------------------------------------------------------------- ports (SLPA)
def slpa_ports():
    """SLPA Annual Report 2024 operational highlights (PDF p10-12): ship arrivals per port, Colombo container
    throughput (TEU) by terminal, cargo (thousand tonnes) per port; 2023 and 2024, as long rows."""
    out = []
    section = terminal = None
    sections = {"Ship Arrivals (All Ports)": ("ship_arrivals", "vessels"),
                "Container Throughput": ("container_throughput", "TEU"),
                "Cargo Throughput (All Ports)": ("cargo_all_ports", "million tonnes"),
                "Cargo Discharged in Port of Colombo": ("cargo_discharged_colombo_slpa", "thousand tonnes"),
                "Cargo Loaded in Port of Colombo": ("cargo_loaded_colombo_slpa", "thousand tonnes"),
                "Total Cargo Handled in Port of Colombo": ("cargo_handled_colombo_slpa", "thousand tonnes"),
                "Cargo Handled in Port of Trincomalee": ("cargo_handled_trincomalee", "thousand tonnes"),
                "Cargo Handled in Port of Galle": ("cargo_handled_galle", "thousand tonnes"),
                "Port of Hambantota (In Thousand": ("cargo_handled_hambantota", "thousand tonnes"),
                "Total Number of Employees": ("employees", "persons")}
    terminals = ("Sri Lanka Ports Authority (SLPA)", "South Asia Gateway Terminals (SAGT)",
                 "Colombo International Container Terminal (CICT)", "Port of Colombo")
    lines = pdf_lines("ports/SLPA_annual_report_2024.pdf", [10, 11, 12])
    for i, line in enumerate(lines):
        key = next((k for k in sections if line.startswith(k)), None)
        if key:
            section, terminal = sections[key], None
            continue
        if section is None or line.startswith("Description"):
            continue
        if section[0] == "container_throughput" and line.strip() in terminals:
            terminal = line.strip()
            continue
        m = re.match(r"^(.*?)\s*(-?[\d,.]+) (-?[\d,.]+)(?: (- ?[\d.]+|-?[\d.]+|-))?$", line)
        if not m:
            continue
        label = m.group(1).strip() or ("Total" if lines[i - 1].strip() == "Total" else "")
        if not label:
            continue
        for year, value in (("2023", m.group(2)), ("2024", m.group(3))):
            out.append([section[0], terminal or "", label, section[1], year, num(value)])
    return write_csv("slpa2024_port_statistics.csv", ["measure", "terminal", "item", "unit", "year", "value"], out)


# ---------------------------------------------------------------------------------------------- universities
UGC3 = "universities/ugc_2024_chapter3_students.pdf"


def ugc_enrolment():
    """UGC University Statistics 2024 Table 03-02 (PDF p29-31): undergraduate enrolment (excluding the backlog and
    the Open University) per university or higher-education institute, 2022-2024. The university labels sit in the
    left column beside their three year rows, so rows are tied to labels by position."""
    import pdfplumber

    out = []
    with pdfplumber.open(SOURCE_DIR / UGC3) as pdf:
        for n in (29, 30, 31):
            page = pdf.pages[n - 1]
            words = [w for w in page.extract_words() if w["upright"]]
            years = sorted((w for w in words if w["text"] in ("2022", "2023", "2024") and 150 < w["x0"] < 175),
                           key=lambda w: w["top"])
            labels = [w for w in words if w["x0"] < 150 and w["top"] > 95 and w["text"] not in ("Total",)]
            for k in range(0, len(years), 3):
                block = years[k:k + 3]
                if [w["text"] for w in block] != ["2022", "2023", "2024"]:
                    raise ValueError(f"UGC p{n}: rows {[w['text'] for w in block]}")
                top, bottom = block[0]["top"] - 6, block[-1]["bottom"] + 4
                name = " ".join(w["text"] for w in reading_order([w for w in labels if top <= w["top"] <= bottom]))
                name = re.sub(r"\s*\(\d\)", "", name).strip()
                if not name:
                    name = "Total" if any(w["text"] == "Total" and top <= w["top"] <= bottom
                                          for w in page.extract_words()) else ""
                for w in block:
                    row = sorted((x for x in page.extract_words() if abs(x["top"] - w["top"]) < 3 and x["x0"] > w["x1"]),
                                 key=lambda x: x["x0"])
                    values = [int(x["text"]) for x in row if x["text"].isdigit()]
                    out.append([name, int(w["text"]), values[-1] if values else None])
    total = {r[1]: r[2] for r in out if r[0] == "Total"}
    unis = [r for r in out if r[0] not in ("Total", "")]
    for year in (2022, 2023, 2024):
        check_total(f"3-02 {year}", [r[2] for r in unis if r[1] == year], total[year])
    return write_csv("ugc2024_t3_02_undergraduate_enrolment.csv", ["institution", "year", "undergraduates"], unis)


def reading_order(words, tolerance=5):
    """Words sorted into lines (tops within `tolerance` points share a line), each line left to right."""
    lines = []
    for w in sorted(words, key=lambda w: w["top"]):
        if lines and w["top"] - lines[-1][0]["top"] <= tolerance:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [w for line in lines for w in sorted(line, key=lambda w: w["x0"])]


def ugc_staff():
    """UGC University Statistics 2024 Table 05-03(a) (PDF p13 of chapter 5): academic staff at 31 December 2024 by
    highest qualification per university (total and PhD/doctorate count)."""
    lines = pdf_lines("universities/ugc_2024_chapter5_staff.pdf", [13])
    rows, pending = [], None
    for line in lines[next(i for i, l in enumerate(lines) if l.startswith("No. %")) + 1:]:
        tokens = line.split()
        if not tokens or line.startswith("Note"):
            break
        if all(NUMBER.match(t) for t in tokens):
            name, values = pending, tokens
        else:
            k = next((j for j, t in enumerate(tokens) if NUMBER.match(t)), None)
            if k is None:
                pending = re.sub(r"\(\d\)$", "", line.strip())
                continue
            name, values = re.sub(r"\(\d\)$", "", " ".join(tokens[:k])), tokens[k:]
        rows.append([name, int(values[-1]), int(values[-3]), float(values[-2])])
    total = next(r for r in rows if r[0] == "Total")
    rows = [r for r in rows if r[0] != "Total"]
    check_total("5-03a total", [r[1] for r in rows], total[1])
    check_total("5-03a phd", [r[2] for r in rows], total[2])
    return write_csv("ugc2024_t5_03a_academic_staff.csv",
                     ["institution", "academic_staff", "phd_or_doctorate", "phd_pct"], rows)


# ---------------------------------------------------------------------------------------------- power (CEB)
CEB = "power/CEB_sales_generation_data_book_2024.pdf"


def ceb_stations():
    """CEB Sales and Generation Data Book 2024: every grid power station with capacity (MW) and commissioning year
    or date. PDF p68 lists CEB hydro, wind, thermal and coal stations (one row per unit or stage); p69-72 list the
    private plants in two columns (read as two half pages) by type. Each type's rows must add to its printed total."""
    out = []
    section = None
    totals = {}
    for line in pdf_lines(CEB, [68]):
        if line.startswith(("CEB HYDRO", "CEB THERMAL", "CEB COAL")):
            section = {"CEB HYDRO": "CEB hydro", "CEB THERMAL": "CEB thermal oil", "CEB COAL": "CEB coal"}[
                line.split(" POWER")[0]]
            continue
        m = re.match(r"^Total (Hydro|Thermal|Coal) - CEB ([\d.]+)", line)
        if m:
            totals[f"CEB {m.group(1).lower()}" + (" oil" if m.group(1) == "Thermal" else "")] = float(m.group(2))
            continue
        m = re.match(r"^Wind Power- mannar.*?\) ([\d.]+) (\d{4}.*)$", line)
        if m:
            out.append(["CEB wind", "Mannar wind power station (3.45x30)", "", float(m.group(1)), m.group(2), "CEB"])
            continue
        m = re.match(r"^(.+?) ([\d.]+) ((?:19|20)\d\d)$", line)
        if m and section:
            known = re.match(r"^(UTHURU JANANI|DPP KPS|[A-Z/]+(?: \d)?(?: \([^)]*\))?(?: [AB])?) (.+)$", m.group(1))
            code, name = (known.group(1), known.group(2)) if known else ("", m.group(1))
            out.append([section, name, code, float(m.group(2)), m.group(3), "CEB"])
    for key, total in totals.items():
        check_total(f"CEB {key}", [r[3] for r in out if r[0] == key], total, tolerance=0.05)

    headers = {"MINI HYDRO": "Private mini hydro", "WIND POWER": "Private wind", "DENDRO POWER": "Private dendro",
               "BIOMASS": "Private biomass", "MUNICIPAL WASTE": "Private municipal waste",
               "SOLAR POWER": "Private solar"}
    row = re.compile(r"^(.+?) \*? ?([\d]+\.\d{3}) ([A-Za-z]{3,4}\.? ?\.?\s?\d{4}.*)$")
    printed = {}
    # Each page has two columns and one or two horizontal blocks (each opened by a 'CAPACITY DATE OF' header).
    # Rows at the top of a block, before any type heading, continue the type that the column to their left (or,
    # for the left column, the previous page) ended with.
    carry = "Private mini hydro"
    for page in (69, 70, 71, 72):
        left_end = {}
        for side, half in (("left", (0, 0.5)), ("right", (0.5, 1))):
            block, section = 0, None
            for line in pdf_lines(CEB, [page], crop=half):
                line = line.strip()
                if line.startswith("CAPACITY DATE OF"):
                    block += 1
                    section = carry if side == "left" and block == 1 else left_end.get(block) if side == "right" \
                        else None
                    continue
                head = next((v for k, v in headers.items() if line.startswith(k)), None)
                if head:
                    section = head
                    continue
                if line.startswith("PRIVATE POWER PRODUCERS - THERMAL"):
                    section = None
                m = re.match(r"^Total (Mini Hydro|Wind|Dendro|Blomass|Biomass|Municipal waste|Solar) ([\d.]+)", line)
                if m:
                    printed[{"Blomass": "Biomass"}.get(m.group(1), m.group(1))] = float(m.group(2))
                    continue
                m = row.match(line)
                if m and section:
                    out.append([section, m.group(1).strip(" *"), "", float(m.group(2)), m.group(3), "Private"])
                    if side == "left":
                        left_end[block] = section
            if side == "right":
                carry = section or carry
    # Biomass rows whose name wraps around the capacity (ETHIMALE MADUGAMA / CO- GENERATION POWER PROJECT)
    for line in pdf_lines(CEB, [71], crop=(0.5, 1)):
        m = re.match(r"^([\d]+\.\d{3}) ([A-Z]{3}\. \d{4})$", line.strip())
        if m:
            out.append(["Private biomass", "Ethimale Madugama co-generation power project", "", float(m.group(1)),
                        m.group(2), "Private"])
    for line in pdf_lines(CEB, [72]):
        m = re.match(r"^(WEST COAST POWER \(PVT\) LTD|SOBADHANAVI) ([\d.]+) (.+)$", line)
        if m:
            out.append(["Private thermal", m.group(1), "", float(m.group(2)), m.group(3), "Private"])
        m = re.match(r"^Total PPP Thermal ([\d.]+)", line)
        if m:
            printed["Thermal"] = float(m.group(1))
    for key, total in printed.items():
        label = "Private " + key.lower()
        check_total(label, [r[3] for r in out if r[0] == label], total, tolerance=0.05)
    return write_csv("ceb2024_power_stations.csv",
                     ["type", "station", "ceb_code", "capacity_mw", "commissioned", "owner"], out)


# ---------------------------------------------------------------------------------------------- minerals (USGS)
USGS = "minerals/myb3-2024-sri-lanka.pdf"


def usgs_production():
    """USGS Minerals Yearbook 2024, Sri Lanka, production table (PDF p5): output by commodity 2020-2024 (metric tons
    unless the commodity names carats). 'e' marks estimates; superscript footnote marks are dropped by font size."""
    lines = pdf_lines(USGS, [5], min_size=8)
    out, pending = [], ""
    for line in lines[next(i for i, l in enumerate(lines) if l.startswith("Commodity")) + 1:]:
        if line.startswith(("eEstimated", "e Estimated", "Estimated")) or line.startswith("Table includes"):
            break
        tokens = line.split()
        values = tokens[-5:]
        if len(tokens) > 5 and all(re.match(r"^[\d,]+e?$", t) for t in values):
            name = (pending + " " + " ".join(tokens[:-5])).strip().replace("P O content", "P2O5 content")
            pending = ""
            out.append([name, *[[int(v.rstrip("e").replace(",", "")), v.endswith("e")] for v in values]])
        elif out and re.match(r"^[a-z(]", line):
            out[-1][0] += " " + line.strip()
        else:
            pending = line.strip()
    rows = [[r[0], "carats" if "carats" in r[0] else "metric tons", year, v[0], v[1]]
            for r in out for year, v in zip(range(2020, 2025), r[1:])]
    return write_csv("usgs2024_mineral_production.csv", ["commodity", "unit", "year", "quantity", "estimated"], rows)


def usgs_facilities():
    """USGS Minerals Yearbook 2024, Sri Lanka, facilities table (PDF p6-8): commodity, company (owners), facility,
    location and capacity. Rows wrap over several lines, so the columns are cut at the header's x positions and a
    row starts on each line with a value in the Unit column. 'Do.'/'do.' (ditto) repeat the row above."""
    import pdfplumber

    records = []
    with pdfplumber.open(SOURCE_DIR / USGS) as pdf:
        # left edges of the Company, Facility name, Location, Capacity (right-aligned numbers) and Unit columns, in
        # points, measured from where the rows' words start on p6-8 (the headers are centred, so not usable)
        cuts = [119, 264, 369, 475, 545]
        for n in (6, 7, 8):
            page = pdf.pages[n - 1]
            first = 100 if n == 6 else 30  # below the table heading on p6; p7-8 continue from the top
            words = [w for w in page.extract_words() if first < w["top"] < page.height - 55]
            lines = []  # words whose tops are within 3 points share a line (superscript 'e' and 'C1' sit higher)
            for w in sorted(words, key=lambda w: w["top"]):
                if lines and w["top"] - lines[-1][0]["top"] <= 3:
                    lines[-1].append(w)
                else:
                    lines.append([w])
            for ws in lines:
                ws = sorted(ws, key=lambda w: w["x0"])
                if "Ditto." in " ".join(w["text"] for w in ws):
                    break  # the notes under the table
                cells = ["", "", "", "", "", ""]
                for w in ws:
                    col = sum(w["x0"] >= c - 2 for c in cuts)
                    cells[col] = (cells[col] + " " + w["text"]).strip()
                indent = ws[0]["x0"] > 45 if cells[0] else None
                if cells[5]:
                    records.append(cells + [indent])
                elif cells[0] and not any(cells[1:5]) and cells[0][0].isupper():
                    records.append(cells + [indent])  # a commodity group heading, e.g. "Clays", "Titanium"
                elif records:
                    for k in range(5):
                        if cells[k]:
                            records[-1][k] = (records[-1][k] + " " + cells[k]).strip()
    out, group, prev = [], "", None
    for rec in records:
        if not rec[5]:
            group = rec[0]
            continue
        if rec[6] is False and not rec[0].startswith(("Do.", "do.")):
            group = ""  # a new top-level commodity ends the group
        row = [c.replace("- ", "-") for c in rec[:6]]
        if prev:
            for k in range(4):
                if row[k] in ("Do.", "do.") or row[k].startswith(("Do. ", "do. ")):
                    row[k] = prev[k] + row[k][3:]
            if row[5] == "do.":
                row[5] = prev[5]
        if group and not row[0].startswith(group):
            row[0] = f"{group}: {row[0]}"
        prev = row
        m = re.match(r"^([\d,]+)\s?(e?)(C\d)?$", row[4])
        out.append([row[0], row[1], row[2], row[3], int(m.group(1).replace(",", "")) if m else None,
                    bool(m and m.group(2)), (m.group(3) or "") if m else "", row[5] if m else "", rec[4]])
    return write_csv("usgs2024_mineral_facilities.csv",
                     ["commodity", "company", "facility", "location", "capacity", "capacity_estimated",
                      "shared_capacity_group", "unit", "capacity_as_printed"], out)


# ------------------------------------------------------------------------------------------ DesInventar disasters
DI = "disasters/DI_export_lka.zip"
DI_SUMS = ("muertos", "heridos", "desaparece", "afectados", "vivdest", "vivafec", "damnificados", "evacuados",
           "reubicados")
DI_NAMES = ("deaths", "injured", "missing", "affected", "houses_destroyed", "houses_damaged", "victims", "evacuated",
            "relocated")


def desinventar():
    """DesInventar Sri Lanka: the fichas (one record per event and place) summed by year, event type and DS division
    (level2) or district (level1, for records without a DS), streamed from the zipped 1.2 GB XML without unpacking
    it. Also the DesInventar geography (lev0/lev1/lev2 codes and names) matched to COD-AB P-codes."""
    totals = collections.defaultdict(lambda: [0] * (len(DI_SUMS) + 1))
    levels = {"lev0": {}, "lev1": {}, "lev2": {}}
    events = {}
    n = 0
    with zipfile.ZipFile(SOURCE_DIR / DI) as z, z.open("DI_export_lka.xml") as f:
        depth, section = 0, None
        for ev, el in ET.iterparse(f, events=("start", "end")):
            if ev == "start":
                depth += 1
                if depth == 2:
                    section = el.tag
                continue
            depth -= 1
            if depth == 2 and el.tag == "TR":
                d = {c.tag: (c.text or "").strip() for c in el}
                if section == "fichas":
                    n += 1
                    key = (d.get("fechano") or "", d.get("evento") or "", d.get("level0") or "", d.get("level1") or "",
                           d.get("level2") or "")
                    row = totals[key]
                    row[0] += 1
                    for i, field in enumerate(DI_SUMS):
                        try:
                            row[i + 1] += max(0, int(float(d.get(field) or 0)))
                        except ValueError:
                            pass
                elif section in levels:
                    code = d[f"{section}_cod"]
                    levels[section][code] = (d.get(f"{section}_name_en") or d.get(f"{section}_name"),
                                             d.get(f"{section}_lev{int(section[-1]) - 1}") if section != "lev0" else "")
                elif section == "eventos":
                    events[d["nombre"]] = d.get("nombre_en") or d["nombre"]
                el.clear()
            elif depth == 1:
                el.clear()
    geo = di_crosswalk(levels)
    rows = []
    for (year, event, l0, l1, l2), v in sorted(totals.items()):
        g2, g1 = geo.get(l2, ("", "")), geo.get(l1, ("", ""))
        rows.append([year, events.get(event, event), l0, l1, l2, g1[0] or g2[0], g2[1], *v])
    write_csv("desinventar_by_year_event_place.csv",
              ["year", "event", "di_level0", "di_level1", "di_level2", "adm2_pcode", "adm3_pcode", "records",
               *DI_NAMES], rows)
    check_total("DesInventar records", [r[7] for r in rows], n)
    by_district = collections.defaultdict(lambda: [0] * (len(DI_SUMS) + 1))
    for r in rows:
        if r[5]:
            acc = by_district[(r[5], r[0], r[1])]
            for i, v in enumerate(r[7:]):
                acc[i] += v
    write_csv("desinventar_by_district_year_event.csv", ["adm2_pcode", "year", "event", "records", *DI_NAMES],
              [[*k, *v] for k, v in sorted(by_district.items())])
    return len(rows)


# DesInventar DS names that a string ratio pairs wrongly or not at all: name -> (COD-AB adm3 P-code or "", why)
DI_OVERRIDES = {"Hanwella": ("LK1115", "Hanwella is the former name of Seethawaka"),
                "Kandy Four Gravets & Gangawata": ("LK2130", "COD-AB Gangawata Korale covers Kandy Four Gravets"),
                "Kothmale": ("", "split into Kothmale East LK2303 and West LK2321; use the district"),
                "Kalmunai Tamil": ("LK5221", "Kalmunai North Sub; COD-AB has one Kalmunai polygon"),
                "Verugal/ Echchalampattai": ("LK5333", "Verugal (Eachchilampattu)"),
                "Welioya": ("LK4418", "DesInventar files it under Anuradhapura; COD-AB places it in Mullaitivu"),
                "Katupotha": ("", "no COD-AB division of this name; use the district")}


def di_crosswalk(levels):
    """DesInventar lev1 (district) and lev2 (DS) codes -> COD-AB adm2 and adm3 P-codes; written to CSV."""
    out, geo = [], {}
    for code, (name, _) in levels["lev1"].items():
        p = district_pcode(name)
        geo[code] = (p or "", "")
        out.append(["district", code, name, p or "", admin()["adm2"][p][0] if p else "", "exact" if p else "unmatched",
                    ""])
    cod = collections.defaultdict(dict)
    for pcode, name, district in admin()["adm3"]:
        cod[district][name] = pcode
    by_parent = collections.defaultdict(list)
    for code, (name, parent) in levels["lev2"].items():
        by_parent[parent].append((code, name))
    pcode_name = {p: n for p, n, _ in admin()["adm3"]}
    for parent, items in by_parent.items():
        district = geo.get(parent, ("", ""))[0]
        matched = match_names([n for _, n in items if n not in DI_OVERRIDES], list(cod.get(district, {})))
        for code, name in items:
            if name in DI_OVERRIDES:
                p3, note = DI_OVERRIDES[name]
                geo[code] = (district, p3)
                out.append(["ds", code, name, p3, pcode_name.get(p3, ""), f"override: {note}", ""])
                continue
            cod_name, method, score = matched.get(name, ("", "unmatched", ""))
            if method == "fuzzy" and score < 0.6:
                cod_name, method = "", f"unmatched (best {cod_name!r} {score})"
            p3 = cod[district].get(cod_name, "") if cod_name else ""
            geo[code] = (district, p3)
            out.append(["ds", code, name, p3, cod_name, method, score])
    write_csv("desinventar_geography.csv", ["level", "di_code", "di_name", "pcode", "cod_ab_name", "method", "score"],
              out)
    return geo


EXTRACTORS = [ds_crosswalk, census_ds_population, midyear_population, lfs_industry_share_district,
              lfs_unemployment_district, lfs_province_status, lfs_employment_district, lfs_occupation_province,
              lfs_industry_province, hies_income, abstract_poverty, abstract_plantations, abstract_paddy_extent,
              abstract_paddy_production, abstract_councils_population, abstract_councils, sltda_cultural_sites,
              sltda_wildlife_parks, slpa_ports, ugc_enrolment, ugc_staff, ceb_stations, usgs_production,
              usgs_facilities, desinventar, main_roads]


def main():
    wanted = set(sys.argv[1:])
    OUT.mkdir(parents=True, exist_ok=True)
    for extract in EXTRACTORS:
        if wanted and extract.__name__ not in wanted:
            continue
        print(f"{extract.__name__}: {extract()} rows", flush=True)


if __name__ == "__main__":
    main()
