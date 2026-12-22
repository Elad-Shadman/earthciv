"""Build the Romania edition (web/data/ro/) from public data.

M1: the hex world (județe, UATs, relief, water, land cover, rivers), the population of the nation, the counties
(județe) and the towns, the UAT explorer table and the first lenses. docs/ROMANIA.md gives every source and rule.
A figure that is not published is null ("no data"), never zero.

Joins are by code only, never by name: SIRUTA for UATs (ANCPI's natCode, Eurostat's LAU code), NUTS for counties.
Every UAT's county is read twice (Eurostat's LAU table and Wikidata's "located in" county) and the build stops if the
two disagree. The UATs' boundaries are ANCPI's (OGL-ROU-1.0), so no boundary carries a non-commercial condition.

    uv run --group build python -m pipeline.romania [--radius KM] [--force]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import re
import statistics
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, datetime

import numpy as np
import shapely
from PIL import Image
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

from . import romania_cityview as cityview
from . import romania_economy as economy
from . import romania_elections as elections
from . import romania_fua as fua
from . import romania_hazards as hazards
from . import romania_layers as layers
from . import romania_resources as resources
from . import romania_social as social_figures
from . import romania_tempo as tempo
from .build.lenses import DOMAIN_NOTE, percentile_domain
from .build.world import (
    COAST,
    COAST_DEPTH_M,
    COVER,
    FLAT,
    HILLS,
    LAKE,
    LAND,
    MOUNTAINS,
    OCEAN,
    PEAKS,
    URBAN_MIN_PCT,
    WATER_TABLE,
    clip_polyline,
    is_valley_floor,
)
from .core.fetch import download, manifest_path, read_manifest
from .core.hexgrid import HexGrid
from .core.paths import RAW, WEB
from .core.store import atomic_write_text

SOURCE_ID = "romania"
SOURCE_DIR = RAW / SOURCE_ID
OUT = WEB / "data" / "ro"

RADIUS = 5  # km: a hex of ~65 km², about one UAT (mean 75 km²)
MARGIN = 60  # km of sea or neighbouring land around the outermost UAT
# The map's top-left corner in projected km (edition.json projection), fixed so that the hexes stay where they are
# when the boundaries are redrawn: it was GISCO's outermost UAT less MARGIN. The build checks that the UATs keep at
# least half the margin on every side.
ORIGIN_KM = (-425.74274501980574, 313.03401134034857)
BBOX = (19.3, 43.0, 30.7, 48.9)  # lon/lat window for relief and land cover: the whole hex grid, margin included
LAEA = "+proj=laea +lat_0=46 +lon_0=25 +datum=WGS84 +units=m"
TO_MAP = Transformer.from_crs(4326, LAEA, always_xy=True)
FROM_MAP = Transformer.from_crs(LAEA, 4326, always_xy=True)
EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson"
INS = "Institutul Național de Statistică (INS)"
CENSUS_DAY = "2021-12-01"  # RPL2021 reference moment
CENSUS_TOTAL = 19_053_815  # RPL2021 resident population of Romania (INS, definitive results)
CENSUS_YEAR = 2021  # RPL2021, 1 December 2021: the year every population figure is from
GROWTH_START = 2021
NEIGHBOURS = ("HUN", "SRB", "BGR", "UKR", "MDA")
UAT_TYPES = {"Q640364": "municipiu", "Q16858213": "oraș", "Q659103": "comună"}
# Forest is one class in the Sentinel-2 map; Romania's forests change with height (oak and beech below, beech-fir
# mixes in the middle, spruce above), so a forest hex takes a type from its mean elevation.
FOREST_MIXED_M, FOREST_CONIFER_M = 800, 1200

# Relief. The U.S. thresholds are tuned to 25 km hexes, whose spread of heights is far larger than a 5 km hex's;
# with them the Carpathians came out as hills. Romanian geography divides the land into plains (under ~200-300 m),
# hills and plateaus, and mountains (from ~600-800 m), about a third each; these thresholds, on a hex's mean height
# and its spread, give 38% / 38% / 24% (the textbook 31% mountains also counts the depressions inside the range).
MOUNTAIN_MEAN_M, MOUNTAIN_STD_M = 600, 150
HILL_MEAN_M, HILL_STD_M = 200, 40
ALPINE_MEAN_M = 1700  # the high ranges above the tree line: Făgăraș, Retezat, Parâng, Bucegi
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": f"Mean height under {HILL_MEAN_M} m and spread under {HILL_STD_M} m."},
    {"id": HILLS, "name": "Hills", "rule": f"Mean height {HILL_MEAN_M} m or more, or spread {HILL_STD_M} m or more."},
    {"id": MOUNTAINS, "name": "Mountains",
     "rule": f"Mean height {MOUNTAIN_MEAN_M} m or more, or spread {MOUNTAIN_STD_M} m or more."},
    {"id": PEAKS, "name": "Peaks", "rule": f"Mean height {ALPINE_MEAN_M} m or more (alpine)."},
]


def classify_relief(mean: float, std: float) -> int:
    if mean >= ALPINE_MEAN_M:
        return PEAKS
    if mean >= MOUNTAIN_MEAN_M or std >= MOUNTAIN_STD_M:
        return MOUNTAINS
    if mean >= HILL_MEAN_M or std >= HILL_STD_M:
        return HILLS
    return FLAT


# Counties by NUTS 3 code: (vehicle-plate abbreviation, name). The name is Wikidata's county label once cedillas are
# read as commas (ş→ș, ţ→ț); the county cross-check in load_uats() reads it, and the codes must be Eurostat's.
JUDETE = {
    "RO111": ("BH", "Bihor"), "RO112": ("BN", "Bistrița-Năsăud"), "RO113": ("CJ", "Cluj"),
    "RO114": ("MM", "Maramureș"), "RO115": ("SM", "Satu Mare"), "RO116": ("SJ", "Sălaj"),
    "RO121": ("AB", "Alba"), "RO122": ("BV", "Brașov"), "RO123": ("CV", "Covasna"), "RO124": ("HR", "Harghita"),
    "RO125": ("MS", "Mureș"), "RO126": ("SB", "Sibiu"),
    "RO211": ("BC", "Bacău"), "RO212": ("BT", "Botoșani"), "RO213": ("IS", "Iași"), "RO214": ("NT", "Neamț"),
    "RO215": ("SV", "Suceava"), "RO216": ("VS", "Vaslui"),
    "RO221": ("BR", "Brăila"), "RO222": ("BZ", "Buzău"), "RO223": ("CT", "Constanța"), "RO224": ("GL", "Galați"),
    "RO225": ("TL", "Tulcea"), "RO226": ("VN", "Vrancea"),
    "RO311": ("AG", "Argeș"), "RO312": ("CL", "Călărași"), "RO313": ("DB", "Dâmbovița"), "RO314": ("GR", "Giurgiu"),
    "RO315": ("IL", "Ialomița"), "RO316": ("PH", "Prahova"), "RO317": ("TR", "Teleorman"),
    "RO321": ("B", "București"), "RO322": ("IF", "Ilfov"),
    "RO411": ("DJ", "Dolj"), "RO412": ("GJ", "Gorj"), "RO413": ("MH", "Mehedinți"), "RO414": ("OT", "Olt"),
    "RO415": ("VL", "Vâlcea"),
    "RO421": ("AR", "Arad"), "RO422": ("CS", "Caraș-Severin"), "RO423": ("HD", "Hunedoara"), "RO424": ("TM", "Timiș"),
}

INPUTS = {}


def source(key, title, publisher, homepage, license, vintage, used_for, description, files):
    INPUTS[key] = ({"id": key, "title": title, "publisher": publisher, "homepage": homepage, "license": license,
                    "description": description, "used_for": used_for, "vintage": vintage}, files)


def sparql(query: str) -> str:
    return "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": " ".join(query.split())})


WD_UAT = sparql("""SELECT ?item ?siruta ?label ?type ?county ?countyLabel ?coord WHERE {
  VALUES ?type { wd:Q659103 wd:Q16858213 wd:Q640364 }
  ?item wdt:P31 ?type; wdt:P843 ?siruta.
  OPTIONAL { ?item wdt:P131 ?county. ?county wdt:P31 wd:Q1776764. }
  OPTIONAL { ?item wdt:P625 ?coord }
  ?item rdfs:label ?label FILTER(lang(?label)="ro")
  OPTIONAL { ?county rdfs:label ?countyLabel FILTER(lang(?countyLabel)="ro") } }""")
CENSUS_TABLE = "https://www.recensamantromania.ro/wp-content/uploads/2023/05/Tabel-1.22.xlsx"
# ANCPI's UATs on data.gov.ro (dataset 0af972b1…), as the Internet Archive keeps them: data.gov.ro times out from abroad.
ANCPI_UAT = ("https://web.archive.org/web/20250416003041id_/https://data.gov.ro/dataset/"
             "0af972b1-bc90-446a-ace6-9d8d5a6625b8/resource/a02061b5-ee3a-4e3d-bcc9-727819b5ac1f/download/"
             "administrativunit3rdorder20160707.kmz")
ANCPI_LICENCE = "OGL-ROU-1.0 (Open Government Licence Romania: reuse, commercial too, with attribution)"
EUROSTAT_LAU = "https://ec.europa.eu/eurostat/documents/345175/501971/EU-27-LAU-2024-NUTS-2024.xlsx"
BUCHAREST = "179132"  # ANCPI draws its six sectors (natCode 179141 … 179196)
BUCHAREST_SECTORS = {"179141", "179150", "179169", "179178", "179187", "179196"}
SIMPLIFY_M = 10  # ANCPI's boundaries are survey-grade; 10 m is far below a hex and keeps the build light

source("ancpi_uat", "Unități Administrativ Teritoriale 07.07.2016 (UAT boundaries)",
       "Agenția Națională de Cadastru și Publicitate Imobiliară (ANCPI)",
       "https://data.gov.ro/dataset/0af972b1-bc90-446a-ace6-9d8d5a6625b8",
       ANCPI_LICENCE, "7 July 2016",
       ["UAT and county of every hex", "UAT area", "Coast and borders of the map"],
       "Boundaries of Romania's 3,181 UATs (municipii, orașe, comune; Bucharest as its six sectors, joined here), "
       "from the land registry, on data.gov.ro. Its natCode is the SIRUTA code, the join key to every INS table. "
       "data.gov.ro did not answer from outside Romania when the edition was built, so the file is read from the "
       "Internet Archive's copy (KML, despite the .kmz name). Simplified to 10 m for the build; areas are measured on an equal-area "
       "projection.", {"ancpi_uat_2016.kml": ANCPI_UAT})
source("eurostat_lau", "Local administrative units (LAU) 2024 and NUTS 2024", "Eurostat",
       "https://ec.europa.eu/eurostat/web/nuts/local-administrative-units",
       "Eurostat re-use policy (attribution; commercial use allowed)", "LAU 2024",
       ["County (județ) of every UAT", "Functional urban areas (city and commuting zone)", "Urban area of every UAT"],
       "Eurostat's table of every LAU with its NUTS 3 region, city and functional urban area (Urban Audit 2024). "
       "A table, not a map: the urban areas are drawn from ANCPI's UATs, and no GISCO boundary is used.",
       {"eurostat_lau_2024.xlsx": EUROSTAT_LAU})
source("wikidata_uat", "Wikidata: Romanian UATs", "Wikidata contributors",
       "https://www.wikidata.org/wiki/Property:P843", "CC0", "Query result at build time",
       ["UAT names with diacritics, types (municipiu, oraș, comună) and seats", "County cross-check"],
       "Every item with a SIRUTA code (P843) that is a commune, town or municipality of Romania; its Romanian label, "
       "county (P131) and coordinates (P625).", {"wd_uat.csv": WD_UAT})
source("ins_rpl2021", "RPL2021 table 1.22: resident population by county, municipality, town, commune and village",
       INS, "https://www.recensamantromania.ro/rezultate-rpl-2021/rezultate-definitive-caracteristici-demografice/",
       "INS open data (attribution)", "1 December 2021 (definitive results)",
       ["Population of UATs, towns, counties and Romania", "Every per-resident figure"],
       "The resident population at the 2021 census, from INS's own table. Its UAT rows (the villages indented under "
       "each UAT are skipped) are joined by SIRUTA code; the build stops unless every UAT has a figure, every county "
       "adds up to its row and Romania to the national total.", {"rpl2021_tabel_1_22.xlsx": CENSUS_TABLE})
source("ins_pop107d", "POP107D: population by domicile on 1 January, by county and locality", INS,
       tempo.source_url("POP107D"), "INS open data (attribution)", "1 January 2021, 2022 and 2026",
       ["Population change 2021–2026", "Residents ÷ domicile lens"],
       "People with their legal domicile (address in the identity card) in each UAT on 1 January. It counts people "
       "who live abroad or elsewhere in Romania, so it is higher than the resident population. Read from TEMPO-Online "
       "(matrix POP107D) one county at a time.", {})
source("etopo", "ETOPO1 Global Relief Model", "NOAA National Centers for Environmental Information (via ERDDAP)",
       "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "Public domain", "ETOPO1, 1 arc-minute",
       ["Elevation, relief and Black Sea depth"], "Elevations and depths from ETOPO1 at every arc-minute.", {
           "relief.csv": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv?altitude"
                         f"%5B({BBOX[1]}):1:({BBOX[3]})%5D%5B({BBOX[0]}):1:({BBOX[2]})%5D"})
source("esri_cover", "Sentinel-2 10m Land Use/Land Cover", "Impact Observatory, Microsoft and Esri",
       "https://livingatlas.arcgis.com/landcover/", "CC BY 4.0", "Latest annual map",
       ["Terrain colours and symbols", "Forest, farmland and built-up shares"],
       "The annual 10 m land-cover map, exported as one ~250 m image and grouped into the renderer's terrain classes. "
       f"Forest is one class there; a forest hex is drawn deciduous below {FOREST_MIXED_M} m mean elevation, mixed up "
       f"to {FOREST_CONIFER_M} m and conifer above (a rule of thumb for the Carpathians, not a measurement).", {
           "landcover.png": "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/"
                            f"exportImage?bbox={','.join(map(str, BBOX))}&bboxSR=4326&imageSR=4326&size=4000,2070"
                            "&format=png&f=image"})
source("natural_earth", "Natural Earth v5.1.2", "Natural Earth", "https://www.naturalearthdata.com/", "Public domain",
       "v5.1.2", ["Neighbouring land, lakes and rivers"],
       "Neighbouring countries, lakes and rivers (with the European supplement for smaller rivers).", {
           f"{layer}.json": f"{EARTH}/ne_10m_{layer}.geojson"
           for layer in ("admin_0_countries", "lakes", "rivers_lake_centerlines", "rivers_europe")})

economy.register_sources(source)
resources.register_inputs(source)
layers.register_inputs(source)
hazards.register_inputs(source)
cityview.register_sources(source)
elections.register_inputs(source)
social_figures.register_inputs(source)

# Esri land-cover colours (from the service's legend) -> world.json cover ids; 12 marks water, 0 no data.
# Trees map to 1 here and are split by elevation later.
PALETTE = {
    (26, 91, 171): 12, (53, 130, 33): 1, (135, 209, 158): 8, (255, 219, 92): 7, (237, 2, 42): 9,
    (237, 233, 228): 10, (242, 250, 255): 11, (239, 207, 168): 5,
}


def fold(text: str) -> str:
    """Comma-below letters for the old cedilla forms, so names compare across publishers."""
    return unicodedata.normalize("NFC", text).translate(str.maketrans("şŞţŢ", "șȘțȚ")).strip()


def features(name):
    return json.loads((SOURCE_DIR / name).read_text(encoding="utf8"))["features"]


def write(name, data):
    atomic_write_text(OUT / f"{name}.json", json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


def classify_points(geometries, xs, ys):
    result = np.full(len(xs), -1)
    point, geom = shapely.STRtree(geometries).query(shapely.points(xs, ys), predicate="intersects")
    result[point[::-1]] = geom[::-1]
    return result


def plurality(values):
    return Counter(values).most_common(1)[0][0]


class MapProjection:
    """lon/lat -> map km (origin top-left, y down), as the other editions."""

    def __init__(self, west, north):
        self.west, self.north = west, north

    def __call__(self, lon, lat):
        x, y = TO_MAP.transform(lon, lat)
        return (np.asarray(x) - self.west) / 1000, (self.north - np.asarray(y)) / 1000

    def unshift(self, x, y):
        return self.west + np.asarray(x) * 1000, self.north - np.asarray(y) * 1000


def project(geometry):
    return shapely.transform(geometry, lambda c: np.column_stack(TO_MAP.transform(c[:, 0], c[:, 1])))


def gpkg_geometry(blob: bytes):
    """A GeoPackage geometry blob: an 8-byte header, an optional envelope, then WKB."""
    envelope = (0, 32, 48, 48, 64)[(blob[3] >> 1) & 7]
    return shapely.from_wkb(blob[8 + envelope:])


# ---------------------------------------------------------------------------------------------------------------- UATs

def xlsx_sheet(path, name):
    """The rows of one sheet of an .xlsx, as {column letters: cell text} (stdlib only)."""
    main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with zipfile.ZipFile(path) as z:
        shared = ["".join(t.text or "" for t in si.iter(f"{main}t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{main}si")]
        rid = next(s.get(rel) for s in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{main}sheet")
                   if s.get("name") == name)
        target = next(r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")) if r.get("Id") == rid)
        with z.open("xl/" + target.removeprefix("/xl/")) as f:
            for _, row in ET.iterparse(f):
                if row.tag != f"{main}row":
                    continue
                cells = {}
                for c in row.findall(f"{main}c"):
                    v = c.find(f"{main}v")
                    cells[re.match(r"[A-Z]+", c.get("r")).group(0)] = (
                        None if v is None else shared[int(v.text)] if c.get("t") == "s" else v.text)
                yield cells
                row.clear()


def lau_table():
    """Eurostat's LAU 2024 table, Romania's rows: {siruta: {"nuts", "city", "fua", "fua_name"}}."""
    rows = xlsx_sheet(SOURCE_DIR / "eurostat_lau_2024.xlsx", "RO")
    header = next(rows)
    col = {v: k for k, v in header.items()}
    need = ("NUTS3", "LAU CODE", "CITY ID", "FUA ID", "FUA_NAME")
    if any(n not in col for n in need):
        raise ValueError(f"Eurostat LAU table: columns {header} lack one of {need}")
    out = {}
    for r in rows:
        code = (r.get(col["LAU CODE"]) or "").strip()
        if not code.isdigit():
            continue
        if code in out:
            raise ValueError(f"Eurostat LAU table: {code} twice")
        out[code] = {"nuts": r[col["NUTS3"]].strip(), "city": (r.get(col["CITY ID"]) or "").strip() or None,
                     "fua": (r.get(col["FUA ID"]) or "").strip() or None,
                     "fua_name": (r.get(col["FUA_NAME"]) or "").strip() or None}
    return out


def ancpi_uats():
    """{siruta: projected polygon} from ANCPI's KML, Bucharest's six sectors joined into one UAT."""
    kml = "{http://www.opengis.net/kml/2.2}"

    def ring(el):
        return [tuple(map(float, p.split(",")[:2])) for p in el.text.split()]

    out, sectors = {}, []
    for _, pm in ET.iterparse(SOURCE_DIR / "ancpi_uat_2016.kml"):
        if pm.tag != f"{kml}Placemark":
            continue
        data = {d.get("name"): (d.text or "").strip() for d in pm.iter(f"{kml}SimpleData")}
        polygons = [shapely.Polygon(ring(p.find(f"{kml}outerBoundaryIs/{kml}LinearRing/{kml}coordinates")),
                                    [ring(h) for h in p.findall(f"{kml}innerBoundaryIs/{kml}LinearRing/{kml}coordinates")])
                    for p in pm.iter(f"{kml}Polygon")]
        geom = shapely.simplify(project(shapely.MultiPolygon(polygons) if len(polygons) > 1 else polygons[0]),
                                SIMPLIFY_M).buffer(0)
        code = data["natCode"]
        if code in BUCHAREST_SECTORS:
            sectors.append(geom)
        elif code in out:
            raise ValueError(f"ANCPI: natCode {code} twice")
        else:
            out[code] = geom
        pm.clear()
    if len(sectors) != len(BUCHAREST_SECTORS):
        raise ValueError(f"ANCPI: {len(sectors)} of Bucharest's six sectors")
    out[BUCHAREST] = unary_union(sectors)
    return out


def load_uats():
    """The 3,181 UATs: props (siruta, name, type, county NUTS id, area, seat lon/lat) and projected shapes, sorted by
    SIRUTA. Stops unless ANCPI, Eurostat's LAU table and Wikidata list the same UATs, and Eurostat and Wikidata give
    every UAT the same county."""
    shapes_by = ancpi_uats()
    lau = lau_table()
    wd = {}
    with (SOURCE_DIR / "wd_uat.csv").open(encoding="utf8") as f:
        for r in csv.DictReader(f):
            if r["siruta"]:
                wd.setdefault(r["siruta"], r)
                if r["coord"] and not wd[r["siruta"]]["coord"]:
                    wd[r["siruta"]] = r
    if set(shapes_by) != set(lau):
        raise ValueError(f"ANCPI and Eurostat list different UATs: only ANCPI {sorted(set(shapes_by) - set(lau))[:20]}, "
                         f"only Eurostat {sorted(set(lau) - set(shapes_by))[:20]}")
    if {r["nuts"] for r in lau.values()} != set(JUDETE):
        raise ValueError("Eurostat's NUTS 3 codes differ from JUDETE")
    by_name = {name: code for code, (_, name) in JUDETE.items()}

    props, shapes, problems = [], [], []
    for siruta in sorted(shapes_by, key=int):
        geom = shapes_by[siruta]
        county = lau[siruta]["nuts"]
        w = wd.get(siruta)
        if w is None:
            problems.append(f"{siruta}: not in Wikidata")
            continue
        wd_county = by_name.get(fold(w["countyLabel"]).removeprefix("Județul ").strip())
        if fold(w["countyLabel"]) == "București" or w["label"] == "București":
            wd_county = "RO321"
        if county != wd_county:
            problems.append(f"{siruta} {w['label']}: Eurostat says {county}, Wikidata says {w['countyLabel']}")
            continue
        lon = lat = None
        if w["coord"].startswith("Point("):
            lon, lat = map(float, w["coord"][6:-1].split())
        props.append({"siruta": siruta, "name": fold(w["label"]), "type": UAT_TYPES[w["type"].rsplit("/", 1)[1]],
                      "nuts": county, "area_km2": geom.area / 1e6, "seat": (lon, lat)})
        shapes.append(geom)
    if problems:
        raise ValueError("UAT cross-checks failed:\n  " + "\n  ".join(problems[:40]))
    return props, shapes


def census_rows(path):
    """The rows of RPL2021 table 1.22 as lists of cell text (stdlib only: the first sheet of the .xlsx)."""
    main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        shared = ["".join(t.text or "" for t in si.iter(f"{main}t"))
                  for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{main}si")]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    for row in sheet.iter(f"{main}row"):
        cells = {}
        for c in row.findall(f"{main}c"):
            col = ord(re.match(r"[A-Z]", c.get("r")).group(0)) - 65
            v = c.find(f"{main}v")
            cells[col] = None if v is None else shared[int(v.text)] if c.get("t") == "s" else v.text
        yield [cells.get(i) for i in range(4)]


def census_population(props):
    """{siruta: residents at RPL2021} from INS's table 1.22, and a list of notes. A UAT row has a county and a SIRUTA
    code and a name that is not indented (indented rows are its villages); a county row has only a name. The build
    stops unless every UAT has a figure and every county and Romania add up exactly."""
    pop, county_rows, county_sums, national = {}, {}, defaultdict(int), None
    for county, siruta, name, people in census_rows(SOURCE_DIR / "rpl2021_tabel_1_22.xlsx"):
        if people is None or not people.isdigit():
            continue
        if county == "ROMÂNIA":
            national = int(people)
        elif county is None and siruta is None and name:
            county_rows[fold(name).upper()] = int(people)
        elif siruta and siruta.isdigit() and name and not name.startswith(" "):
            pop[siruta] = int(people)
            county_sums[fold(county).upper()] += int(people)
    problems = [f"{p['name']} ({p['siruta']}) has no row" for p in props if p["siruta"] not in pop]
    problems += [f"{c}: UATs add up to {county_sums[c]:,}, county row {n:,}" for c, n in county_rows.items()
                 if county_sums[c] != n]
    if len(county_rows) != 42 or len(pop) != len(props) or national != CENSUS_TOTAL \
            or sum(pop.values()) != CENSUS_TOTAL:
        problems.append(f"{len(county_rows)} counties, {len(pop)} UATs (expected {len(props)}), national row "
                        f"{national}, UAT sum {sum(pop.values()):,}, INS total {CENSUS_TOTAL:,}")
    if problems:
        raise ValueError("RPL2021 table 1.22 does not check out:\n  " + "\n  ".join(problems[:40]))
    return {p["siruta"]: pop[p["siruta"]] for p in props}, [f"RPL2021: {len(pop):,} UATs, {CENSUS_TOTAL:,} residents"]


def estimate_missing_census(props, uat_state, series):
    """A UAT with no census figure gets ≈ its 1 January 2022 domicile population × the resident ÷ domicile ratio of
    the rest of its county, so county and national totals are not lost to one gap. Returns the SIRUTA codes estimated;
    the figure is marked as an estimate wherever it is shown."""
    estimated = []
    for i, p in enumerate(props):
        s = series[p["siruta"]]
        if s["census"] is None and s.get(2022):
            peers = [series[q["siruta"]] for j, q in enumerate(props)
                     if uat_state[j] == uat_state[i] and series[q["siruta"]]["census"] and series[q["siruta"]].get(2022)]
            ratio = sum(x["census"] for x in peers) / sum(x[2022] for x in peers)
            s["census"] = round(s[2022] * ratio)
            s["estimated"] = True
            estimated.append(p["siruta"])
    return estimated


def domicile_population(years):
    """{siruta: {year: people by domicile on 1 January}} from TEMPO POP107D."""
    out = defaultdict(dict)
    for r in tempo.locality_table("POP107D", years=years):
        if r["value"] is not None:
            out[r["siruta"]][r["year"]] = round(r["value"])
    return out


# --------------------------------------------------------------------------------------------------------------- world

def sample_cover(lon, lat):
    with Image.open(SOURCE_DIR / "landcover.png") as image:
        pixels = np.asarray(image.convert("RGB"))
    encoded = np.zeros(pixels.shape[:2], dtype=np.int8)
    for rgb, cover in PALETTE.items():
        encoded[(pixels == rgb).all(axis=2)] = cover
    west, south, east, north = BBOX
    cols = np.floor((lon - west) * encoded.shape[1] / (east - west)).astype(int)
    rows = np.floor((north - lat) * encoded.shape[0] / (north - south)).astype(int)
    valid = (cols >= 0) & (cols < encoded.shape[1]) & (rows >= 0) & (rows < encoded.shape[0])
    samples = np.zeros(len(lon), dtype=np.int8)
    samples[valid] = encoded[rows[valid], cols[valid]]
    return samples


def sample_elevation(grid, xy):
    rows = np.loadtxt(SOURCE_DIR / "relief.csv", delimiter=",", skiprows=2)
    xs, ys = xy(rows[:, 1], rows[:, 0])
    samples = defaultdict(list)
    for x, y, alt in zip(xs, ys, rows[:, 2]):
        cell = grid.cell_at(x, y)
        if cell >= 0 and math.isfinite(alt):
            samples[cell].append(int(alt))
    return samples


def hex_offsets(radius, rings):
    """Sample offsets on a triangular lattice inside a pointy-top hex: 1, 7, 19… points for rings 0, 1, 2…"""
    step = radius * 0.85 / max(rings, 1)
    pts = []
    for q in range(-rings, rings + 1):
        for r in range(max(-rings, -q - rings), min(rings, -q + rings) + 1):
            pts.append((step * (q + r / 2), step * r * math.sqrt(3) / 2))
    return np.asarray(pts)


def figures(series, year):
    """The economic shape every area shares (DATA_CONTRACTS.md); only population and growth are known so far."""
    people = series.get("census")
    start, end = series.get(GROWTH_START), series.get(year)
    return {"population": people, "population_year": CENSUS_YEAR,
            "growth": round(end / start - 1, 4) if end and start else None,
            "growth_years": [GROWTH_START, year], "employed": None, "jobs": None, "median_income": None,
            "median_rent": None, "home_value": None, "unemployment": None, "unemployment_year": None,
            "rent_burden": None, "gdp": None, "gdp_year": None, "gdp_population": None,
            "yields": {k: None for k in ("food", "production", "gold", "science", "culture")}}


def build(radius):
    props, shapes = load_uats()
    print(f"{len(props)} UATs checked against NUTS 3 and Wikidata", flush=True)
    sirutas = [p["siruta"] for p in props]
    state_codes = list(JUDETE)
    uat_state = [state_codes.index(p["nuts"]) for p in props]
    state_shapes = [unary_union([s for s, j in zip(shapes, uat_state) if j == i]) for i in range(len(state_codes))]

    west, south, east, north = np.asarray(shapely.total_bounds(shapes)) / 1000
    left, top = ORIGIN_KM
    if west - left < MARGIN / 2 or top - north < MARGIN / 2:
        raise ValueError(f"the UATs reach within {MARGIN / 2} km of the map's fixed corner: move ORIGIN_KM")
    xy = MapProjection(left * 1000, top * 1000)
    width, height = east - left + MARGIN, top - south + MARGIN
    grid = HexGrid.covering(width, height, radius)
    cx, cy = np.asarray([grid.center(*grid.col_row(i)) for i in range(grid.size)]).T
    bearings = np.radians(np.arange(6) * 60 - 30)
    dx = np.r_[0, np.cos(bearings) * radius * 0.6]
    dy = np.r_[0, np.sin(bearings) * radius * 0.6]
    xs, ys = xy.unshift((cx[:, None] + dx).ravel(), (cy[:, None] + dy).ravel())

    print(f"Sampling {grid.size} hexes at {radius} km…", flush=True)
    sampled_states = classify_points(state_shapes, xs, ys)
    sampled_uats = classify_points(shapes, xs, ys)
    window = shapely.box(*BBOX)
    neighbours = [project(shape(f["geometry"]).intersection(window)) for f in features("admin_0_countries.json")
                  if f["properties"]["ADM0_A3"] in NEIGHBOURS]
    lakes = [project(shape(f["geometry"])) for f in features("lakes.json") if shape(f["geometry"]).intersects(window)]
    foreign = classify_points(neighbours, xs, ys) >= 0
    lake = classify_points(lakes, xs, ys) >= 0 if lakes else np.zeros(len(xs), bool)

    # Land cover on a denser lattice (19 points a hex) than ownership (7).
    off = hex_offsets(radius, 2)
    cxs, cys = xy.unshift((cx[:, None] + off[:, 0]).ravel(), (cy[:, None] + off[:, 1]).ravel())
    clon, clat = FROM_MAP.transform(cxs, cys)
    cover_samples = sample_cover(np.asarray(clon), np.asarray(clat)).reshape(grid.size, len(off))
    own_lon, own_lat = FROM_MAP.transform(xs, ys)
    water_samples = sample_cover(np.asarray(own_lon), np.asarray(own_lat)) == 12

    kinds = np.where(sampled_states >= 0, sampled_states, np.where(foreign, -2, -1))
    kinds[lake | (water_samples & (sampled_states >= 0))] = -3
    elevation = sample_elevation(grid, xy)
    metrics = defaultdict(list)
    owners, county = [], []
    pct = {k: [] for k in ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")}
    for i, points in enumerate(kinds.reshape(-1, 7)):
        votes = Counter(points.tolist())
        land = sum(n for k, n in votes.items() if k >= 0 or k == -2)
        owner = plurality([k for k in points if k >= 0 or k == -2]) if land >= 4 or points[0] >= 0 else -1
        owners.append(int(owner))
        uu = sampled_uats[i * 7:i * 7 + 7]
        valid = [int(j) for j in uu if j >= 0 and owner >= 0 and uat_state[j] == owner]
        county.append(plurality(valid) if valid else -1)
        samples = elevation[i]
        height_m = 0
        if owner != -1:
            values = [v for v in samples if v >= -100]
            height_m = statistics.mean(values) if values else 0
            relief = classify_relief(max(height_m, 0), statistics.pstdev(values) if values else 0)
            if relief in (HILLS, MOUNTAINS) and height_m < HILL_MEAN_M and is_valley_floor(values):
                relief -= 1
            metrics["elev"].append(round(height_m))
            metrics["elev_max"].append(max(0, max(values, default=0)))
            metrics["relief"].append(relief)
            metrics["water"].append(LAND)
        else:
            mean = statistics.mean(samples) if samples else None
            lakeish = votes[-3] > 0 and ((mean is not None and mean > 0) or votes[-3] > votes[-1]
                                         or (votes[-3] == votes[-1] and points[0] == -3))
            below = [v for v in samples if v < 0]
            metrics["elev"].append(-2000 if mean is None else round(statistics.mean(below)) if below and not lakeish
                                   else min(round(mean), 0))
            metrics["elev_max"].append(0)
            metrics["relief"].append(0)
            metrics["water"].append(LAKE if lakeish else OCEAN)
        cover = [int(v) for v in cover_samples[i] if 0 < v < 12] if owner >= 0 else []
        group = Counter(cover)
        shares = {k: (group[c] / len(cover) if cover else 0) for k, c in
                  (("forest", 1), ("crop", 7), ("grass", 5), ("wetland", 8), ("developed", 9))}
        for key in pct:
            pct[key].append(round(100 * shares.get(key, 0)))
        if not cover:
            metrics["cover"].append(0)
        elif pct["developed"][-1] >= URBAN_MIN_PCT:
            metrics["cover"].append(9)
        else:
            c = plurality(cover)
            if c == 1:
                c = 1 if height_m < FOREST_MIXED_M else 3 if height_m < FOREST_CONIFER_M else 2
            metrics["cover"].append(c)
    water = metrics["water"]
    for i in range(grid.size):
        if water[i] == OCEAN:
            near_land = any(water[j] == LAND for j in grid.neighbours(i))
            water[i] = COAST if near_land or metrics["elev"][i] > COAST_DEPTH_M else OCEAN

    rivers = []
    for name in ("rivers_lake_centerlines.json", "rivers_europe.json"):
        for f in features(name):
            geom = f["geometry"]
            parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
            for line in parts:
                if not any(BBOX[0] <= x <= BBOX[2] and BBOX[1] <= y <= BBOX[3] for x, y, *_ in line):
                    continue
                px, py = xy(*zip(*(p[:2] for p in line)))
                for piece in clip_polyline(list(zip(px.tolist(), py.tolist())), width, height):
                    rivers.append({"name": f["properties"].get("name"), "rank": f["properties"]["scalerank"],
                                   "pts": [round(v, 1) for point in piece for v in point]})

    # ------------------------------------------------------------------------------------------------- population
    census, census_notes = census_population(props)
    years = [GROWTH_START, 2022, LATEST_DOMICILE]
    domicile = domicile_population(years)
    missing = [s for s in sirutas if s not in domicile]
    if missing:
        raise ValueError(f"UATs missing from POP107D: {missing[:20]}")
    series = {s: {"census": census[s], **domicile[s]} for s in sirutas}
    estimated = estimate_missing_census(props, uat_state, series)
    for s in estimated:
        census_notes.append(f"estimated census figure for {s}: {series[s]['census']:,} (≈, from domicile)")

    def total(members):
        out = defaultdict(float)
        for s in members:
            for k, v in series[s].items():
                if k == "estimated":
                    continue
                if v is None:
                    out[k] = None if k == "census" else out[k]
                elif out.get(k, 0) is not None:
                    out[k] += v
        return {k: (round(v) if v is not None else None) for k, v in out.items()}

    year = LATEST_DOMICILE
    states = [{"abbr": JUDETE[c][0], "name": JUDETE[c][1], "code": c} for c in state_codes]
    counties = [{"geoid": p["siruta"], "name": p["name"], "state": JUDETE[p["nuts"]][0], "type": p["type"]}
                for p in props]
    state_members = [[s for s, j in zip(sirutas, uat_state) if j == i] for i in range(len(states))]
    state_series = [total(m) for m in state_members]
    national = total(sirutas)
    econ = economy.Economy(props, uat_state, state_codes)
    state_data = [{**s, "fips": s["code"], **figures(state_series[i], year),
                   **econ.state_fields(s["code"], state_members[i]), "ranks": {}}
                  for i, s in enumerate(states)]
    land_of = defaultdict(list)
    for cell, o in enumerate(owners):
        if o >= 0 and metrics["cover"][cell] > 0:
            land_of[o].append(cell)
    for i, s in enumerate(state_data):
        cells = land_of[i]
        s["land"] = {k: round(sum(pct[k][c] for c in cells) / len(cells) / 100, 3) for k in pct} if cells else None

    places = city_sites(props, shapes, series, year, grid, xy, owners, county, uat_state, states, econ)
    add_ranks(state_data, places)
    uat_cells = uat_hexes(grid, xy, shapes, county, props)
    hexes_of = defaultdict(set)
    for cell, i in enumerate(county):
        if i >= 0:
            hexes_of[i].add(cell)
    areas = fua.membership(lau_table(), sirutas)
    fua_of, fua_list = fua.urban_areas(areas, props, series, places, lambda i: hexes_of[i] or {uat_cells[i]}, econ,
                                       year, GROWTH_START, {c: JUDETE[c][0] for c in JUDETE})
    print(f"{len(fua_list)} functional urban areas, {sum(len(m) for *_, m in fua_list)} UATs, "
          f"{sum(p or 0 for _, p, _ in fua_list):,} people", flush=True)
    where = layers.write_layers(write, SOURCE_DIR, grid, xy, owners, states, county, counties, places)
    resource_doc = resources.resources_doc(SOURCE_DIR, where)
    resources.state_fields(state_data, resource_doc)
    write("resources", resource_doc)
    national_employees = defaultdict(float)
    for by in econ.emp_ind.values():
        for k, v in by.items():
            national_employees[k] += v
    write("districts", cityview.districts_doc(
        places, {k: round(national_employees.get(k, 0)) for k in economy.INDUSTRIES}, economy.INDUSTRIES))
    write("citizens", cityview.citizens_doc(places))
    cover_table = [{"id": 0, "key": "none", "name": "No cover sample"}] + [
        {"id": i, "key": key, "name": name, "color": color,
         "rule": (f"Built-up is at least {URBAN_MIN_PCT}% of the hex's land samples." if i == 9 else
                  f"Trees are the largest class; mean elevation below {FOREST_MIXED_M} m." if i == 1 else
                  f"Trees are the largest class; mean elevation {FOREST_MIXED_M}–{FOREST_CONIFER_M} m." if i == 3 else
                  f"Trees are the largest class; mean elevation above {FOREST_CONIFER_M} m." if i == 2 else
                  "The largest class among the hex's 19 Sentinel-2 land-cover samples.")}
        for i, key, name, color, _, _ in COVER if i not in (4, 6)
    ]
    water_table = [dict(t, rule=rule) for t, rule in zip(WATER_TABLE, (
        "UAT boundaries or Natural Earth land sampled seven times per hex.",
        "Black Sea averaging more than 200 m deep and not beside land.",
        "Sea beside land, or averaging up to 200 m deep.",
        "Inland water (lakes, the Danube Delta's open water) from Natural Earth and the land-cover map.",
    ))]
    write("world", dict(version=2, grid=grid.to_dict(), width=round(width, 1), height=round(height, 1), margin=MARGIN,
                        owner=owners, county=county, **metrics, pct=pct, states=states, counties=counties,
                        rivers=rivers, tables={"water": water_table, "relief": RELIEF_TABLE, "cover": cover_table}))
    write("states", state_data)
    write("cities", places)
    write("nation", {
        "country": "Romania", "year": year, "vintage": "RPL2021 census; INS population by domicile",
        "population_vintage": f"RPL2021 resident population (1 Dec 2021); growth by domicile 1 Jan {GROWTH_START}–{year}",
        "population_year": CENSUS_YEAR, "population_period": f"{CENSUS_YEAR} Census",
        "nation": {**figures(national, year), **econ.nation_fields(),
                   # The towns' jobs are employees (FOM104); their location quotients compare against Romania's
                   # employees, not the employed population, which counts 1.5 million people farming their own land.
                   "area_jobs": {k: round(national_employees.get(k, 0)) for k in economy.INDUSTRIES},
                   "area_employed": round(sum(national_employees.values())), "area_jobs_year": economy.EMPLOYEES_YEAR},
        "yields": econ.yield_meta, **econ.nation_meta()})
    city_of = {p["siruta"]: c["id"] for c in places for p in props if p["siruta"] == c["id"]}
    ages = cityview.uat_median_ages()
    vote, ties, vote_notes = elections.build(SOURCE_DIR, props)
    census_notes.extend(vote_notes)
    social = social_figures.Social()
    census_notes.extend(social.notes())
    life = social.per_uat(sirutas, {s: series[s]["census"] for s in sirutas})
    build_lenses(props, series, year, county, pct, owners, econ, uat_state, state_codes, grid, xy, ages, fua_list,
                 vote, social, life)
    write("counties", counties_table(props, series, year, county, uat_cells, city_of, pct, ages, fua_of, vote,
                                     social, life))

    land = sum(1 for o in owners if o >= 0)
    empty = [s["abbr"] for i, s in enumerate(states) if i not in set(owners)]
    no_hex = sum(1 for i in range(len(props)) if i not in set(county))
    print("\n".join(census_notes))
    print(f"Romania: {len(states)} counties, {len(props)} UATs ({no_hex} too small to own a hex), {len(places)} towns, "
          f"{grid.size} hexes ({grid.cols}×{grid.rows}), {land} land hexes (incl. neighbours: "
          f"{sum(1 for o in owners if o == -2)}); counties without a hex: {empty or 'none'}")
    return xy


LATEST_DOMICILE = 2026


def uat_hexes(grid, xy, shapes, county, props):
    """A land hex for each UAT: its own hex nearest its seat, else (a UAT too small to own one) the hex holding its
    seat or representative point (counties.json `cell`)."""
    mine = defaultdict(list)
    for cell, i in enumerate(county):
        if i >= 0:
            mine[i].append(cell)
    cells = {}
    for i, s in enumerate(shapes):
        lon, lat = props[i]["seat"]
        if lon is None or not s.covers(shapely.Point(*TO_MAP.transform(lon, lat))):
            pt = s.representative_point()
            lon, lat = FROM_MAP.transform(pt.x, pt.y)
        x, y = (float(v) for v in xy(lon, lat))
        own = mine[i]
        cells[i] = min(own, key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y))) if own else grid.cell_at(x, y)
    return cells


def city_sites(props, shapes, series, year, grid, xy, owners, county, uat_state, states, econ):
    """Towns: every municipiu and oraș, one UAT each (their functional urban areas are added by romania_fua). The banner sits at the
    UAT's seat (Wikidata coordinates) when that point is inside the UAT, else at the UAT's representative point."""
    taken, out = set(), []
    order = sorted((i for i, p in enumerate(props) if p["type"] != "comună"),
                   key=lambda i: -(series[props[i]["siruta"]]["census"] or 0))
    for i in order:
        p = props[i]
        lon, lat = p["seat"]
        if lon is None or not shapes[i].covers(shapely.Point(*TO_MAP.transform(lon, lat))):
            print(f"  seat of {p['name']} outside its UAT; using the UAT's centre")
            pt = shapes[i].representative_point()
            lon, lat = FROM_MAP.transform(pt.x, pt.y)
        x, y = (float(v) for v in xy(lon, lat))
        cell = grid.cell_at(x, y)
        if cell < 0 or owners[cell] != uat_state[i] or cell in taken:
            mine = [c for c in range(grid.size) if county[c] == i and c not in taken]
            if not mine:
                mine = [c for c in range(grid.size) if owners[c] == uat_state[i] and c not in taken
                        and math.dist(grid.center(*grid.col_row(c)), (x, y)) < 4 * grid.radius]
            cell = min(mine, key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y))) if mine else cell
        taken.add(cell)
        s = series[p["siruta"]]
        kind = "Municipality" if p["type"] == "municipiu" else "Town"
        out.append(dict(
            id=p["siruta"], name=p["name"], full=f"{p['name']} ({p['type']}), {states[uat_state[i]]['name']}",
            states=[states[uat_state[i]]["abbr"]], metro=p["type"] == "municipiu", capital=p["siruta"] == "179132",
            x=round(x, 1), y=round(y, 1), cell=int(cell), kind=kind, counties=[p["siruta"]],
            footprint=sorted({c for c in range(grid.size) if county[c] == i} | {int(cell)}),
            pop_series=None, **{**figures(s, year),
                                **econ.town_fields(p["siruta"], states[uat_state[i]]["code"])}))
    return sorted(out, key=lambda c: -(c["population"] or 0))


def add_ranks(states, places):
    def rank(items, value):
        have = sorted((i for i in items if value(i) is not None), key=lambda i: -value(i))
        return {id(i): r for r, i in enumerate(have, 1)}

    for s in states:
        s["ranks"] = {}
    for key in ("food", "production", "gold", "science", "culture"):
        ranked = rank(states, lambda s, key=key: s["yields"][key])
        for s in states:
            if id(s) in ranked:
                s["ranks"][key] = ranked[id(s)]
    for c in places:
        c["ranks"] = {}
    for key in ("population", "gdp", "gdp_per_capita", "growth", "food", "production", "gold", "science", "culture"):
        def value(c, key=key):
            if key == "gdp_per_capita":
                return c["gdp"] / c["gdp_population"] if c.get("gdp") and c.get("gdp_population") else None
            return c.get(key) if key in ("population", "gdp", "growth") else c["yields"].get(key)
        ranked = rank(places, value)
        for c in places:
            c["ranks"][key] = ranked.get(id(c))
    for i, c in enumerate(places):
        near = sorted((abs(math.log(o["population"]) - math.log(c["population"])), j)
                      for j, o in enumerate(places) if j != i and o["population"] and c["population"])
        c["peers"] = [places[j]["id"] for _, j in near[:5]]


# -------------------------------------------------------------------------------------------------------------- lenses

def build_lenses(props, series, year, county, pct, owners, econ, uat_state, state_codes, grid, xy, ages, fua_list,
                 vote, social, life):
    def spread(per_uat):
        return [per_uat[i] if i >= 0 else None for i in county]

    density = [round(series[p["siruta"]]["census"] / p["area_km2"], 1) if series[p["siruta"]]["census"] else None
               for p in props]
    growth = [round(series[p["siruta"]][year] / series[p["siruta"]][GROWTH_START] - 1, 4)
              if series[p["siruta"]].get(GROWTH_START) else None for p in props]
    resident_ratio = [round(series[p["siruta"]]["census"] / series[p["siruta"]][2022], 4)
                      if series[p["siruta"]]["census"] and series[p["siruta"]].get(2022) else None for p in props]
    area_pop = [None] * len(props)
    for _, people, members in fua_list:
        for i in members:
            area_pop[i] = people
    lenses = [
        {"id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
         "unit": "people / km²", "format": "int", "scale": "log", "higher_is": "neutral", "source": "wikidata_uat",
         "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
         "description": "Residents at the 2021 census (RPL2021) per km² of the UAT that covers most of the hex, "
                        "measured on ANCPI's boundary." + DOMAIN_NOTE,
         "values": spread(density)},
        {"id": "growth", "group": "people", "name": "Population change", "icon": "l-growth", "emoji": "📈",
         "unit": "%", "format": "pct", "scale": "linear", "higher_is": "neutral", "source": "ins_pop107d",
         "ramp": ["#23548b", "#508db3", "#efe1ae", "#c56d38", "#a92d2a"],
         "description": f"Change in the population by domicile from 1 January {GROWTH_START} to 1 January {year} "
                        "(INS POP107D) in the UAT that covers most of the hex. Domicile counts people at their "
                        "identity-card address, including those who have moved abroad, so it understates the fall in "
                        "the people who actually live there." + DOMAIN_NOTE,
         "values": spread(growth)},
        {"id": "residents_ratio", "group": "people", "name": "Living here", "icon": "l-foreign-born", "emoji": "🧳",
         "unit": "residents ÷ domicile", "format": "pct", "scale": "linear", "higher_is": "neutral",
         "source": "wikidata_uat", "ramp": ["#7a1f1f", "#c0533a", "#e9b16a", "#e8e2c4", "#7fb0c9", "#2b5f8a"],
         "description": "Residents at the 2021 census ÷ people with their domicile there on 1 January 2022 (INS "
                        "POP107D). Below 100%: people registered in the UAT live abroad or elsewhere in Romania; above "
                        "100%: more people live there than are registered (students, workers, suburbs). The two counts "
                        "are a month apart." + DOMAIN_NOTE,
         "values": spread(resident_ratio)},
        {"id": "age", "group": "people", "name": "Median age", "icon": "l-age", "emoji": "🎂",
         "unit": "years", "format": "float", "scale": "linear", "higher_is": "neutral", "source": "ins_pop107d_age",
         "ramp": ["#1d4b5e", "#3d8a8f", "#9cc9a0", "#f0e2a8", "#e0a066", "#b0563f"],
         "description": f"Median age of the people with their domicile in the UAT that covers most of the hex on 1 "
                        f"January {cityview.AGE_YEAR} (INS POP107D, five-year age groups; the median is interpolated "
                        "inside its group). Domicile includes people registered there who live abroad, so it leans "
                        "older than the residents." + DOMAIN_NOTE,
         "values": spread([ages.get(p["siruta"]) for p in props])},
        {"id": "urban_area", "group": "people", "name": "Urban areas", "icon": "l-people", "emoji": "🏙️",
         "unit": "residents", "format": "int", "scale": "log", "higher_is": "neutral", "source": "eurostat_lau",
         "ramp": ["#2d3a5c", "#4f6aa0", "#8fa8cf", "#e7c46a", "#e08a3c", "#b8432f"],
         "description": f"Residents at the 2021 census of the functional urban area ({fua.VINTAGE}) that the UAT "
                        "covering most of the hex belongs to: a city and the UATs from which at least 15% of the "
                        "employed commute to it. Blank outside the 32 areas." + DOMAIN_NOTE,
         "values": spread(area_pop)},
    ]
    lenses += [lens for lens in life_lenses(social, life, spread) if lens["group"] == "people"]
    unemp = [econ.unemp.get(p["siruta"], (None, None, None))[2] for p in props]
    employees = [round(1000 * econ.employees[p["siruta"]] / series[p["siruta"]]["census"])
                 if econ.employees.get(p["siruta"]) is not None and series[p["siruta"]]["census"] else None
                 for p in props]
    wage = [econ.wage.get(state_codes[j]) for j in uat_state]
    gdp_pc = [round(econ.gdp[state_codes[j]] / econ.gdp_people[state_codes[j]]) for j in uat_state]
    lenses += [
        {"id": "unemployment", "group": "prosperity", "name": "Unemployment", "icon": "l-poverty", "emoji": "📉",
         "unit": "% of labour resources", "format": "pct", "scale": "linear", "higher_is": "bad",
         "source": "ins_som101", "ramp": ["#1d3b2a", "#3f7a4a", "#a9c46a", "#f0d58a", "#e0894f", "#b23a2e"],
         "description": f"People registered as unemployed with ANOFM ÷ the labour resources of the UAT that covers "
                        f"most of the hex ({econ.unemp_period}, INS SOM101F). Registered unemployment misses people "
                        "who look for work without registering, and people working abroad count in the labour "
                        "resources of their domicile, which lowers rates in places many have left." + DOMAIN_NOTE,
         "values": spread(unemp)},
        {"id": "employees", "group": "prosperity", "name": "Jobs here", "icon": "l-income", "emoji": "🏭",
         "unit": "employees per 1,000 residents", "format": "int", "scale": "log", "higher_is": "neutral",
         "source": "ins_fom104", "ramp": ["#1b1035", "#3b2a6b", "#4f5fa8", "#5fa0c0", "#a6dcb0", "#f4f9c8"],
         "description": f"Average employees of the units in the UAT ({economy.EMPLOYEES_YEAR}, INS FOM104D) per 1,000 "
                        "residents at the 2021 census. High where people commute in to work (towns, industrial "
                        "platforms), low in dormitory suburbs and farming villages; the self-employed are not "
                        "counted, and a firm's staff may be counted at its registered office." + DOMAIN_NOTE,
         "values": spread(employees)},
        {"id": "wage", "group": "prosperity", "name": "Net wage", "icon": "l-income", "emoji": "💶",
         "unit": "lei a month", "format": "int", "scale": "linear", "higher_is": "good", "source": "ins_fom106h",
         "ramp": ["#2a1b2e", "#5a2d5f", "#8f4a7a", "#c77a7a", "#e9b98a", "#f9efc4"],
         "description": f"Average net monthly earnings of employees in the county ({economy.WAGE_YEAR}, INS FOM106H), "
                        "one value per county." + DOMAIN_NOTE,
         "values": [wage[i] if i >= 0 else None for i in county]},
        {"id": "gdp_per_capita", "group": "prosperity", "name": "GDP per person", "icon": "l-income", "emoji": "💰",
         "unit": "euros per resident", "format": "int", "scale": "log", "higher_is": "good", "source": "eurostat_gdp",
         "ramp": ["#2b1a0e", "#5e3a17", "#9a6424", "#d39a3a", "#f2cf6a", "#fff4c2"],
         "description": f"County GDP in {econ.gdp_year} (Eurostat, current prices) ÷ its average population that "
                        "year (Eurostat nama_10r_3popgdp, the one its own per-person figures use), one value per "
                        "county. Counted where the work is done, so Ilfov's and Bucharest's "
                        "commuters raise Bucharest's figure. " + economy.rate_note(econ.gdp_year, econ.rate)
                        + DOMAIN_NOTE,
         "values": [gdp_pc[i] if i >= 0 else None for i in county]},
    ]
    lenses += [lens for lens in life_lenses(social, life, spread) if lens["group"] == "life"]
    lenses += hazards.lenses(SOURCE_DIR, grid, xy, owners)
    lenses += election_lenses(vote, spread)
    for lens in lenses:
        if lens["format"] != "category":
            lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
    for key, id, name, emoji, ramp, words in (
            ("forest", "forest", "Forest", "🌲", ["#f3efd9", "#b9d39a", "#6aa35c", "#2f6b3a", "#173d24"], "trees"),
            ("crop", "farmland", "Farmland", "🌾", ["#f3efd9", "#e9d98c", "#cfae4a", "#9c7a26", "#5e4714"], "crops"),
            ("developed", "developed", "Built-up", "🏙️", ["#f3efd9", "#d8c3b0", "#a98d7b", "#6d5a52", "#3a2f2f"],
             "built area")):
        lenses.append({"id": id, "group": "land", "name": name, "icon": f"l-{id}", "emoji": emoji, "unit": "% of land",
                       "format": "pct", "scale": "linear", "domain": [0, 1], "higher_is": "neutral",
                       "source": "esri_cover", "ramp": ramp,
                       "description": f"Share of the hex's 19 Sentinel-2 land samples that are {words}." + (
                           " This is tree cover seen from space (37% of Romania's land on this map), which includes "
                           "orchards, wooded pastures and trees outside the forest fund; the legal forest fund is about "
                           "29% of the country (INS)." if id == "forest" else ""),
                       "values": [round(v / 100, 2) if o >= 0 else None for v, o in zip(pct[key], owners)]})
    write("lenses", {"vintage": f"RPL2021; INS POP107D {GROWTH_START}–{year}; Sentinel-2 land cover; USGS earthquakes",
                     "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"},
                                {"id": "life", "name": "Daily life"}, {"id": "vote", "name": "Elections"}, {"id": "hazards", "name": "Hazards"},
                                {"id": "land", "name": "Land"}],
                     "lenses": lenses})


def life_lenses(social, life, spread):
    """Births, natural change and migration (group people); tourism, homes, water and doctors (group life)."""
    per_res = " Per resident at the 2021 census (RPL2021), in the UAT that covers most of the hex."
    blank = " Blank where INS lists no figure for the UAT."
    flows = lambda years: f"the mean of {years[0]}–{years[-1]}"  # noqa: E731
    return [
        {"id": "birth_rate", "group": "people", "name": "Births", "icon": "l-age", "emoji": "👶",
         "unit": "births a year per 1,000 residents", "format": "float", "scale": "linear", "higher_is": "neutral",
         "source": "ins_pop201d", "ramp": ["#2a2140", "#53407a", "#8a6aa8", "#c99ac0", "#f3d3d6", "#fff4ea"],
         "description": f"Live births by the mother's domicile ({flows(social.birth_years)}, INS POP201D)."
                        + per_res + blank + DOMAIN_NOTE, "values": spread(life["birth_rate"])},
        {"id": "natural_change", "group": "people", "name": "Natural change", "icon": "l-growth", "emoji": "🍼",
         "unit": "births − deaths a year per 1,000 residents", "format": "float", "scale": "linear",
         "higher_is": "good", "source": "ins_pop206d", "ramp": ["#8e2a2a", "#c8643f", "#ebc189", "#d7e6c4", "#6fae8a",
                                                                "#2b6f5a"],
         "description": f"Live births minus deaths, both by domicile ({flows(social.birth_years)}, INS POP201D and "
                        "POP206D). Below zero almost everywhere: Romania has more deaths than births." + per_res + blank
                        + DOMAIN_NOTE, "values": spread(life["natural_change"])},
        {"id": "net_migration", "group": "people", "name": "Migration abroad", "icon": "l-foreign-born",
         "emoji": "✈️", "unit": "immigrants − emigrants a year per 1,000 residents", "format": "float",
         "scale": "linear", "higher_is": "neutral", "source": "ins_pop309e",
         "ramp": ["#7a1f3d", "#b75a6e", "#e8c2c0", "#d3e0ea", "#6f9cc4", "#24548a"],
         "description": f"Definitive immigrants minus definitive emigrants ({flows(social.migration_years)}, INS POP310E "
                        "and POP309E): people who moved their legal domicile to or from abroad. Most Romanians abroad "
                        "keep their domicile at home and are not in it, so this is the tip of emigration; the Living "
                        "here lens shows the rest." + per_res + blank + DOMAIN_NOTE,
         "values": spread(life["net_migration"])},
        {"id": "tourism", "group": "life", "name": "Tourism", "icon": "l-commute", "emoji": "🏨",
         "unit": "tourist nights per resident", "format": "float", "scale": "log", "higher_is": "neutral",
         "source": "ins_tur105h", "ramp": ["#14303a", "#1f5b6a", "#2f8f8f", "#7cc2a0", "#e6e39a", "#fff7d0"],
         "description": f"Nights tourists spent in registered accommodation in {social.nights_year} (INS TUR105H, the "
                        "twelve months added). Only places with ten beds or more report; a UAT without any is blank."
                        + per_res + DOMAIN_NOTE, "values": spread(life["tourism"])},
        {"id": "living_space", "group": "life", "name": "Living space", "icon": "l-home", "emoji": "🏠",
         "unit": "m² per resident", "format": "float", "scale": "linear", "higher_is": "good",
         "source": "ins_loc103b", "ramp": ["#3b1f2b", "#71394a", "#a7605a", "#d79a6c", "#efd18f", "#fbf2c8"],
         "description": f"Living floor area of all homes at the end of {social.floor_year} (INS LOC103B). Empty homes "
                        "count too, so places many have left look roomier than they live." + per_res + blank
                        + DOMAIN_NOTE, "values": spread(life["living_space"])},
        {"id": "water_use", "group": "life", "name": "Running water", "icon": "l-amenities", "emoji": "🚰",
         "unit": "litres a day per resident", "format": "int", "scale": "log", "higher_is": "neutral",
         "source": "ins_gos108a", "ramp": ["#2a1e14", "#5a4026", "#8a7a52", "#7fa8a6", "#4f8fc0", "#1f4f8f"],
         "description": f"Drinking water the public network delivered for household use in {social.water_year} "
                        "(INS GOS108A), per day. Blank where the UAT has no public water network: homes there rely "
                        "on wells. Low values mean a network few homes are on yet." + per_res + DOMAIN_NOTE,
         "values": spread(life["water_use"])},
        {"id": "doctors", "group": "life", "name": "Doctors", "icon": "l-uninsured", "emoji": "🩺",
         "unit": "doctors per 1,000 residents", "format": "float", "scale": "log", "higher_is": "good",
         "source": "ins_san104b", "ramp": ["#2b1a1a", "#5e2b2b", "#9a4038", "#d3734a", "#f2b27a", "#fde7c4"],
         "description": f"Doctors in public, mixed and private units at the end of {social.doctors_year} (INS "
                        "SAN104B), counted where the unit is: county hospitals make towns high, and a commune with "
                        "no practice is blank." + per_res + DOMAIN_NOTE, "values": spread(life["doctors"])},
    ]


def election_lenses(vote, spread):
    """The Elections group: mayors' parties (categorical), turnout and the European lists' shares."""
    cats = elections.MAYOR_PARTIES
    note = (f" Results of {elections.DATE} (AEP final reports, via Code for Romania's copy), in the UAT that covers "
            "most of the hex." + DOMAIN_NOTE)
    lists = (" The lists hold everyone with their domicile in the UAT, including people living abroad, so turnout is "
             "low where many have left (compare the Living here lens).")
    out = [{"id": "mayor_party", "group": "vote", "name": "Mayors", "icon": "l-vote", "emoji": "🏛️",
            "unit": "party", "format": "category", "scale": "linear", "domain": [0, len(cats) - 1],
            "higher_is": "neutral", "source": "aep_2024",
            "categories": [{"id": cid, "name": name, "color": color} for cid, name, color, _ in cats],
            "ramp": [c[2] for c in cats],
            "description": f"The party of the mayor elected on {elections.DATE} (Bucharest: the general mayor), as on "
                           "the ballot; mayors who changed party since, and later by-elections, are not shown. Two "
                           "communes where the leaders tied (Poșaga, Chețani) are blank: a repeat vote decided. "
                           "PSD–PNL alliance: the two parties ran jointly there.",
            "values": spread(vote["mayor_category"])},
           {"id": "turnout_local", "group": "vote", "name": "Turnout (local)", "icon": "l-vote", "emoji": "🗳️",
            "unit": "% of voters on the lists", "format": "pct", "scale": "linear", "higher_is": "neutral",
            "source": "aep_2024", "ramp": ["#2b1d3a", "#4b3a78", "#4f78a8", "#6fb3a8", "#d7e3a0"],
            "description": "Voters in the mayoral election ÷ voters on the precincts' lists." + lists + note,
            "values": spread(vote["turnout_local"])},
           {"id": "turnout_eu", "group": "vote", "name": "Turnout (EU)", "icon": "l-vote", "emoji": "🗳️",
            "unit": "% of voters on the lists", "format": "pct", "scale": "linear", "higher_is": "neutral",
            "source": "aep_2024", "ramp": ["#2b1d3a", "#4b3a78", "#4f78a8", "#6fb3a8", "#d7e3a0"],
            "description": "Voters in the European Parliament election ÷ voters on the precincts' lists. Anyone could "
                           "vote away from home on a supplementary list and is counted where they voted, so university "
                           "towns and resorts run high." + lists + note,
            "values": spread(vote["turnout_eu"])}]
    for lid, _, name, ramp in elections.EUP_LISTS:
        joint = (" PSD and PNL ran on one list." if lid == "eu_psd_pnl" else
                 " An independent candidate, elected with 3.08% nationally." if lid == "eu_stefanuta" else "")
        who = name.removesuffix(" (independent)")
        out.append({"id": lid, "group": "vote", "name": f"{name} (EU)", "icon": "l-vote", "emoji": "🗳️",
                    "unit": "% of valid votes", "format": "pct", "scale": "linear", "higher_is": "neutral",
                    "source": "aep_2024", "ramp": ramp,
                    "description": f"{who}'s share of the valid votes in the European Parliament election.{joint}"
                                   + note, "values": spread(vote[lid])})
    return out


LIFE_COLUMNS = ["birth_rate", "natural_change", "net_migration", "tourism", "living_space", "water_use", "doctors"]


def counties_table(props, series, year, county, cells, city_of, pct, ages, fua_of, vote, social, life):
    hexes = defaultdict(list)
    for c, i in enumerate(county):
        if i >= 0:
            hexes[i].append(c)

    def land_share(i, key):
        return round(sum(pct[key][c] for c in hexes[i]) / len(hexes[i]) / 100, 3) if hexes[i] else None

    fields = [
        ("geoid", "SIRUTA", "text", None, "neutral", "ancpi_uat", "SIRUTA code of the UAT."),
        ("name", "UAT", "text", None, "neutral", "wikidata_uat", "Name of the UAT."),
        ("state", "County", "text", None, "neutral", "eurostat_lau", "County (județ)."),
        ("type", "Type", "text", None, "neutral", "wikidata_uat", "Municipiu, oraș or comună."),
        ("population", "Population", "int", "people", "neutral", "wikidata_uat",
         "Residents at the 2021 census (INS, RPL2021 table 1.22)."),
        ("population_estimated", "Estimated", "text", None, "neutral", "wikidata_uat",
         "yes where the population is an estimate, not a census count."),
        ("land_km2", "Area", "km2", "km²", "neutral", "ancpi_uat", "Area of the UAT (ANCPI boundary)."),
        ("density", "Density", "float", "people / km²", "neutral", "wikidata_uat", "Residents ÷ area."),
        ("domicile", "Domicile", "int", "people", "neutral", "ins_pop107d",
         f"Population by domicile on 1 January {year}."),
        ("growth", "Change", "pct", "%", "neutral", "ins_pop107d",
         f"Population by domicile, 1 January {GROWTH_START} to {year}."),
        ("residents_ratio", "Living here", "pct", "residents ÷ domicile", "neutral", "wikidata_uat",
         "Census residents (Dec 2021) ÷ domicile population (Jan 2022)."),
        ("median_age", "Median age", "float", "years", "neutral", "ins_pop107d_age",
         f"Median age of the population by domicile on 1 January {cityview.AGE_YEAR} (interpolated in five-year groups)."),
        ("forest", "Forest", "pct", "% of land", "neutral", "esri_cover", "Mean forest share of the UAT's hexes."),
        ("crop", "Farmland", "pct", "% of land", "neutral", "esri_cover", "Mean cropland share of the UAT's hexes."),
        ("developed", "Built-up", "pct", "% of land", "neutral", "esri_cover", "Mean built-up share of the UAT's hexes."),
        ("urban_area", "Urban area", "text", None, "neutral", "eurostat_lau",
         f"The functional urban area the UAT belongs to ({fua.VINTAGE}): a city and the UATs that commute to it."),
        ("mayor", "Mayor", "text", None, "neutral", "aep_2024",
         f"Winner of the mayoral election of {elections.DATE} (Bucharest: the general mayor). Blank where two "
         "candidates tied and a repeat vote decided."),
        ("mayor_party", "Mayor's party", "text", None, "neutral", "aep_2024",
         "The party or alliance the winner ran for, as on the ballot."),
        ("turnout_local", "Turnout (local)", "pct", "% of voters on the lists", "neutral", "aep_2024",
         f"Voters ÷ voters on the lists, mayoral election of {elections.DATE}."),
        ("turnout_eu", "Turnout (EU)", "pct", "% of voters on the lists", "neutral", "aep_2024",
         f"Voters ÷ voters on the lists, European Parliament election of {elections.DATE}; people voting away from "
         "home on supplementary lists count where they voted."),
        *[(lid, f"{name} (EU)", "pct", "% of valid votes", "neutral", "aep_2024",
           f"Share of the valid votes in the European Parliament election of {elections.DATE}.")
          for lid, _, name, _ in elections.EUP_LISTS],
        ("birth_rate", "Births", "float", "per 1,000 a year", "neutral", "ins_pop201d",
         f"Live births a year ({social.birth_years[0]}–{social.birth_years[-1]} mean) per 1,000 residents."),
        ("natural_change", "Natural change", "float", "per 1,000 a year", "good", "ins_pop206d",
         f"Births − deaths a year ({social.birth_years[0]}–{social.birth_years[-1]} mean) per 1,000 residents."),
        ("net_migration", "Migration abroad", "float", "per 1,000 a year", "neutral", "ins_pop309e",
         f"Definitive immigrants − emigrants a year ({social.migration_years[0]}–{social.migration_years[-1]} mean) "
         "per 1,000 residents."),
        ("tourism", "Tourism", "float", "nights per resident", "neutral", "ins_tur105h",
         f"Tourist nights in registered accommodation in {social.nights_year} per resident."),
        ("living_space", "Living space", "float", "m² per resident", "good", "ins_loc103b",
         f"Living floor area at the end of {social.floor_year} per resident."),
        ("water_use", "Running water", "int", "litres a day per resident", "neutral", "ins_gos108a",
         f"Household drinking water from the public network in {social.water_year}, litres a day per resident."),
        ("doctors", "Doctors", "float", "per 1,000 residents", "good", "ins_san104b",
         f"Doctors at the end of {social.doctors_year} per 1,000 residents."),
        ("cbsa", "Town", "text", None, "neutral", "wikidata_uat", "cities.json id of the town, if the UAT is one."),
        ("cell", "Hex", "int", None, "neutral", "ancpi_uat", "A land hex of the UAT, nearest its seat."),
    ]
    rows = []
    for i, p in enumerate(props):
        s = series[p["siruta"]]
        people = s["census"]
        rows.append([p["siruta"], p["name"], JUDETE[p["nuts"]][0], p["type"], people,
                     "yes" if s.get("estimated") else None, round(p["area_km2"], 2),
                     round(people / p["area_km2"], 1) if people else None, s.get(year),
                     round(s[year] / s[GROWTH_START] - 1, 4) if s.get(GROWTH_START) else None,
                     round(people / s[2022], 4) if people and s.get(2022) else None, ages.get(p["siruta"]),
                     land_share(i, "forest"), land_share(i, "crop"), land_share(i, "developed"),
                     fua_of.get(p["siruta"]), vote["mayor"][i], vote["mayor_party"][i], vote["turnout_local"][i],
                     vote["turnout_eu"][i], *[vote[lid][i] for lid, *_ in elections.EUP_LISTS],
                     *[life[k][i] for k in LIFE_COLUMNS],
                     city_of.get(p["siruta"]), cells.get(i)])
    return {"vintage": f"RPL2021; INS POP107D {year}",
            "fields": [{"key": k, "label": label, "format": fmt, "unit": unit, "higher_is": hi, "source": src,
                        "description": desc} for k, label, fmt, unit, hi, src, desc in fields],
            "columns": [f[0] for f in fields], "rows": rows}


# ------------------------------------------------------------------------------------------------------------- driver

def download_inputs(force):
    headers = {"User-Agent": tempo.UA, "Accept": "text/csv"}
    for _, files in INPUTS.values():
        for name, url in files.items():
            download(SOURCE_ID, url, name, force=force, timeout=600, headers=headers,
                     expect_binary=name.endswith((".png", ".json", ".csv", ".gpkg", ".geojson", ".zip", ".shp", ".dbf", ".pbf")))


def record_provenance():
    """The Almanac catalog (sources.json) from the download log, as the other editions do."""
    catalog, manifest, changed = [], read_manifest(SOURCE_ID), False
    for info, files in INPUTS.values():
        provenance = []
        for name, url in files.items():
            entry = manifest.get(name)
            if not entry or entry.get("url") != url:
                path = SOURCE_DIR / name
                entry = manifest[name] = {
                    "url": url, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "bytes": path.stat().st_size,
                    "retrieved": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")}
                changed = True
            provenance.append({"file": name, "url": entry["url"], "retrieved": entry["retrieved"],
                               "sha256": entry["sha256"], "bytes": entry["bytes"]})
        catalog.append(dict(info, files=provenance))
    if changed:
        atomic_write_text(manifest_path(SOURCE_ID), json.dumps(manifest, indent=2, sort_keys=True))
    return catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="Refresh the cached publisher files")
    parser.add_argument("--radius", type=float, default=RADIUS, help="Hex radius in km")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    download_inputs(args.force)
    xy = build(args.radius)
    write("sources", record_provenance())
    print(f"projection: west_km={xy.west / 1000!r} north_km={xy.north / 1000!r}")


if __name__ == "__main__":
    main()
