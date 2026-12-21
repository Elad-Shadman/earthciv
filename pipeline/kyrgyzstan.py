"""Build the Kyrgyzstan edition (web/data/kg/) from public data.

The hex world (oblasts, rayons, relief, water, land cover, rivers), the population and economy of the nation, its
oblasts, rayons and towns, the rayon table and the lenses. docs/KYRGYZSTAN.md gives every source and rule. A figure
that is not published is null ("no data"), never zero.

Joins are by SOATE code (the state classifier of administrative-territorial units, СОАТЕ), never by name, wherever a
source carries the code: OCHA's boundaries do (`adm*_srcid`). The National Statistical Committee's open-data tables
label their rows by name only; each name is mapped to its code in `kyrgyzstan_nsc.py`, and the build stops on a row
it cannot map or a unit it cannot find.

    uv run --group build python -m pipeline.kyrgyzstan [--radius KM] [--force]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
import unicodedata
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, datetime

import numpy as np
import shapely
from PIL import Image
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

from . import kyrgyzstan_economy as economy
from . import kyrgyzstan_hazards as hazards
from . import kyrgyzstan_layers as layers
from . import kyrgyzstan_nsc as nsc
from . import kyrgyzstan_resources as resources
from .build.lenses import DOMAIN_NOTE, percentile_domain
from .build.world import (
    COVER,
    FLAT,
    HILLS,
    LAKE,
    LAND,
    MOUNTAINS,
    PEAKS,
    URBAN_MIN_PCT,
    clip_polyline,
)
from .core.fetch import download, manifest_path, read_manifest
from .core.hexgrid import HexGrid
from .core.paths import RAW, WEB
from .core.store import atomic_write_text
from .malaysia_economy import add_ranks

SOURCE_ID = "kyrgyzstan"
SOURCE_DIR = RAW / SOURCE_ID
OUT = WEB / "data" / "kg"

RADIUS = 5  # km: a hex of ~65 km²; a rayon averages ~4,900 km², so even the smallest (Aravan, 621 km²) owns several
MARGIN = 60  # km of neighbouring land around the outermost rayon
BBOX = (68.2, 38.4, 81.4, 44.0)  # lon/lat window for relief and land cover: the whole hex grid, margin included
LAEA = "+proj=laea +lat_0=41.5 +lon_0=74.75 +datum=WGS84 +units=m"
TO_MAP = Transformer.from_crs(4326, LAEA, always_xy=True)
FROM_MAP = Transformer.from_crs(LAEA, 4326, always_xy=True)
EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson"
# HDX gives each upload of the file a new resource id; this is the upload of 18 December 2026 (its shapes match the
# 17 December one to within 0.01 m² a unit).
HDX_COD_AB = ("https://data.humdata.org/dataset/693aca77-1252-4404-9045-785e43bb6846/resource/"
              "2a94d38a-f613-4f34-bb32-5ff2421fce17/download/kgz_admin_boundaries.geojson.zip")
NEIGHBOURS = ("KAZ", "UZB", "TJK", "CHN")
CAPITAL = "KG11000000000"  # Bishkek

# First-level units by SOATE code: (short code on the map, English name). The two cities of republican significance
# are first-level units like the oblasts. OCHA's English names are kept except where they differ from the usual
# spelling; the build checks every code against the boundary file.
OBLASTS = {
    "KG02000000000": ("IK", "Issyk-Kul"), "KG03000000000": ("JA", "Jalal-Abad"), "KG04000000000": ("NA", "Naryn"),
    "KG05000000000": ("BA", "Batken"), "KG06000000000": ("OS", "Osh"), "KG07000000000": ("TA", "Talas"),
    "KG08000000000": ("CH", "Chüy"), "KG11000000000": ("BI", "Bishkek"), "KG21000000000": ("OC", "Osh city"),
}
# Corrections to OCHA's English rayon names, by SOATE code (its Russian name is right in each case).
RAYON_NAMES = {"KG04220000000": "At-Bashy", "KG08217000000": "Moskva", "KG08203000000": "Alamüdün",
               "KG08209000000": "Jayyl", "KG08223000000": "Chüy"}

# Relief. Nine tenths of Kyrgyzstan is above 1,000 m, so a threshold on mean height alone would make the whole country
# mountains. What reads as flat in this country is the valley floors and the high plateaus (syrts): little spread of
# height inside the hex, whatever its altitude. So the classes are set by the spread, with the highest land made peaks.
HILL_STD_M, MOUNTAIN_STD_M = 60, 180
PEAK_MEAN_M, PEAK_MAX_M = 3600, 4600  # mean height of the hex, or its highest sample
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": f"Spread of height inside the hex under {HILL_STD_M} m: valley floors and "
                                         "the high plateaus (syrts), at any altitude."},
    {"id": HILLS, "name": "Hills", "rule": f"Spread {HILL_STD_M} m or more: foothills (adyrs) and rolling uplands."},
    {"id": MOUNTAINS, "name": "Mountains", "rule": f"Spread {MOUNTAIN_STD_M} m or more."},
    {"id": PEAKS, "name": "Peaks", "rule": f"Mean height {PEAK_MEAN_M:,} m or more, or a sample at {PEAK_MAX_M:,} m or "
                                           "more with a mountain's spread: the glaciated ranges."},
]


def classify_relief(mean: float, std: float, top: float) -> int:
    if mean >= PEAK_MEAN_M or (top >= PEAK_MAX_M and std >= MOUNTAIN_STD_M):
        return PEAKS
    if std >= MOUNTAIN_STD_M:
        return MOUNTAINS
    if std >= HILL_STD_M:
        return HILLS
    return FLAT


# Kyrgyzstan's forests are walnut-fruit and juniper woods low down and Schrenk's spruce on the north-facing slopes
# above, so a forest hex takes its type from its mean height (a rule of thumb, not a measurement).
FOREST_MIXED_M, FOREST_CONIFER_M = 1700, 2100

INPUTS = {}


def source(key, title, publisher, homepage, license, vintage, used_for, description, files):
    INPUTS[key] = ({"id": key, "title": title, "publisher": publisher, "homepage": homepage, "license": license,
                    "description": description, "used_for": used_for, "vintage": vintage}, files)


source("ocha_cod_ab", "Kyrgyzstan: subnational administrative boundaries (COD-AB)",
       "Ministry of Emergency Situations of the Kyrgyz Republic, via OCHA (HDX)",
       "https://data.humdata.org/dataset/cod-ab-kgz", "CC BY-IGO",
       "Valid from 19 November 2018; reviewed January 2024; file of 18 December 2026",
       ["Oblast and rayon of every hex", "Rayon areas"],
       "Boundaries of the 7 oblasts and the cities of Bishkek and Osh (level 1) and of the 40 rayons and 15 cities of "
       "oblast significance (level 2). Each unit carries its SOATE code (`srcid`), the join key of the build.",
       {"cod_ab.geojson.zip": HDX_COD_AB})
source("etopo", "ETOPO1 Global Relief Model", "NOAA National Centers for Environmental Information (via ERDDAP)",
       "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "Public domain", "ETOPO1, 1 arc-minute",
       ["Elevation and relief"], "Elevations from ETOPO1 at every arc-minute (about 1.4 × 1.9 km here).", {
           "relief.csv": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv?altitude"
                         f"%5B({BBOX[1]}):1:({BBOX[3]})%5D%5B({BBOX[0]}):1:({BBOX[2]})%5D"})
source("esri_cover", "Sentinel-2 10m Land Use/Land Cover", "Impact Observatory, Microsoft and Esri",
       "https://livingatlas.arcgis.com/landcover/", "CC BY 4.0", "Latest annual map",
       ["Terrain colours and symbols", "Forest, farmland, rangeland and built-up shares"],
       "The annual 10 m land-cover map, exported as one ~260 m image and grouped into the renderer's terrain classes. "
       f"Forest is one class there; a forest hex is drawn deciduous below {FOREST_MIXED_M:,} m mean elevation, mixed "
       f"up to {FOREST_CONIFER_M:,} m and conifer above (a rule of thumb for the Tian Shan, not a measurement).", {
           "landcover.png": "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/"
                            f"exportImage?bbox={','.join(map(str, BBOX))}&bboxSR=4326&imageSR=4326&size=4000,1700"
                            "&format=png&f=image"})
source("natural_earth", "Natural Earth v5.1.2", "Natural Earth", "https://www.naturalearthdata.com/", "Public domain",
       "v5.1.2", ["Neighbouring land, lakes and rivers"], "Neighbouring countries, lakes and rivers.", {
           f"{layer}.json": f"{EARTH}/ne_10m_{layer}.geojson"
           for layer in ("admin_0_countries", "lakes", "rivers_lake_centerlines")})

nsc.register_inputs(source)
economy.register_sources(source)
resources.register_inputs(source)
layers.register_inputs(source)
hazards.register_inputs(source)

# Esri land-cover colours (from the service's legend) -> world.json cover ids; 12 marks water, 0 no data.
# Trees map to 1 here and are split by elevation later; rangeland (the Tian Shan's pastures) is grassland.
PALETTE = {
    (26, 91, 171): 12, (53, 130, 33): 1, (135, 209, 158): 8, (255, 219, 92): 7, (237, 2, 42): 9,
    (237, 233, 228): 10, (242, 250, 255): 11, (239, 207, 168): 5,
}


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


# -------------------------------------------------------------------------------------------------------------- units

def cod_ab(level):
    with zipfile.ZipFile(SOURCE_DIR / "cod_ab.geojson.zip") as z:
        return json.loads(z.read(f"kgz_admin{level}.geojson"))["features"]


def load_units():
    """The rayons and cities of oblast significance: props (soate, name, name_ru, oblast SOATE, kind, area) and
    projected shapes, sorted by SOATE. Stops unless the oblasts match OBLASTS and every unit lies in its oblast both by
    code (the SOATE prefix) and by polygon."""
    level1 = {f["properties"]["adm1_srcid"]: f for f in cod_ab(1)}
    if set(level1) != set(OBLASTS):
        raise ValueError(f"COD-AB oblasts differ from OBLASTS: {sorted(set(level1) ^ set(OBLASTS))}")
    oblast_shapes = {code: shape(f["geometry"]).buffer(0) for code, f in level1.items()}
    props, shapes, problems = [], [], []
    for f in sorted(cod_ab(2), key=lambda f: f["properties"]["adm2_srcid"]):
        p = f["properties"]
        code, parent = p["adm2_srcid"], p["adm1_srcid"]
        geom = shape(f["geometry"]).buffer(0)
        inside = [c for c, s in oblast_shapes.items() if s.covers(geom.representative_point())]
        if code[:4] != parent[:4] or inside != [parent]:
            problems.append(f"{code} {p['adm2_name']}: code says {parent}, polygon in {inside}")
            continue
        city = p["adm2_name"].endswith("(city)") or code[4] == "4" or code in (CAPITAL, "KG21000000000")
        name = RAYON_NAMES.get(code) or p["adm2_name"].removesuffix(" (city)")
        if parent in ("KG11000000000", "KG21000000000"):
            name = OBLASTS[parent][1].removesuffix(" city")
        props.append({"soate": code, "name": name, "name_ru": p["adm2_name1"], "name_ky": p["adm2_name2"],
                      "oblast": parent, "kind": "city" if city else "rayon", "area_km2": round(p["area_sqkm"], 2)})
        shapes.append(project(geom))
    if problems:
        raise ValueError("Rayon cross-checks failed:\n  " + "\n  ".join(problems))
    return props, shapes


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


WATER_TABLE = [
    {"id": LAND, "name": "Land", "rule": "At least 4 of the hex's 7 sample points fall on a rayon or on a "
                                         "neighbouring country (Natural Earth). Land inside Natural Earth's Kyrgyzstan "
                                         "that OCHA leaves out of it (the enclaves, and slivers where the two borders "
                                         "differ) counts as a neighbour's."},
    {"id": LAKE, "name": "Lake", "color": "#3a80b0",
     "rule": "Most of the hex's 7 sample points on a Natural Earth lake or on water in the land-cover map: Issyk-Kul, "
             "Song-Köl, Chatyr-Köl and the Toktogul reservoir."},
]


def build_world(radius, props, shapes):
    """The hex grid and every per-hex array of world.json. Returns (grid, xy, owners, county, metrics, pct, rivers,
    width, height)."""
    unit_state = [list(OBLASTS).index(p["oblast"]) for p in props]
    state_shapes = [unary_union([s for s, j in zip(shapes, unit_state) if j == i]) for i in range(len(OBLASTS))]
    west, south, east, north = np.asarray(shapely.total_bounds(shapes)) / 1000
    xy = MapProjection((west - MARGIN) * 1000, (north + MARGIN) * 1000)
    width, height = east - west + 2 * MARGIN, north - south + 2 * MARGIN
    grid = HexGrid.covering(width, height, radius)
    cx, cy = np.asarray([grid.center(*grid.col_row(i)) for i in range(grid.size)]).T
    bearings = np.radians(np.arange(6) * 60 - 30)
    dx = np.r_[0, np.cos(bearings) * radius * 0.6]
    dy = np.r_[0, np.sin(bearings) * radius * 0.6]
    xs, ys = xy.unshift((cx[:, None] + dx).ravel(), (cy[:, None] + dy).ravel())

    print(f"Sampling {grid.size} hexes at {radius} km…", flush=True)
    sampled_states = classify_points(state_shapes, xs, ys)
    sampled_units = classify_points(shapes, xs, ys)
    window = shapely.box(*BBOX)
    countries = features("admin_0_countries.json")
    neighbours = [project(shape(f["geometry"]).intersection(window)) for f in countries
                  if f["properties"]["ADM0_A3"] in NEIGHBOURS]
    lakes = [project(shape(f["geometry"])) for f in features("lakes.json") if shape(f["geometry"]).intersects(window)]
    # OCHA cuts the Uzbek and Tajik enclaves out of Kyrgyzstan, but Natural Earth's outline counts some of them
    # (Shakhimardan) as Kyrgyzstan. A sample inside Natural Earth's Kyrgyzstan but outside every OCHA oblast is
    # therefore a neighbour's land: in an enclave, or in a sliver where the two outlines differ. Without this, such a
    # sample is off every outline (-1), and a hex with most of its samples there was drawn as a lake (Shakhimardan, and
    # ridges on the Chinese and Tajik borders).
    natural_earth_kg = [project(shape(f["geometry"]).intersection(window)) for f in countries
                        if f["properties"]["ADM0_A3"] == "KGZ"]
    foreign = (classify_points(neighbours, xs, ys) >= 0) | (
        (sampled_states < 0) & (classify_points(natural_earth_kg, xs, ys) >= 0))
    lake = classify_points(lakes, xs, ys) >= 0 if lakes else np.zeros(len(xs), bool)

    off = hex_offsets(radius, 2)  # land cover on 19 points a hex, ownership on 7
    cxs, cys = xy.unshift((cx[:, None] + off[:, 0]).ravel(), (cy[:, None] + off[:, 1]).ravel())
    clon, clat = FROM_MAP.transform(cxs, cys)
    cover_samples = sample_cover(np.asarray(clon), np.asarray(clat)).reshape(grid.size, len(off))
    own_lon, own_lat = FROM_MAP.transform(xs, ys)
    water_samples = sample_cover(np.asarray(own_lon), np.asarray(own_lat)) == 12

    # A sample on water is lake (-3) whether the lake is inside Kyrgyzstan or not; -1 is off every outline.
    kinds = np.where(sampled_states >= 0, sampled_states, np.where(foreign, -2, -1))
    kinds[lake | (water_samples & (kinds != -1))] = -3
    elevation = sample_elevation(grid, xy)
    metrics = defaultdict(list)
    owners, county = [], []
    pct = {k: [] for k in ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed", "barren", "ice")}
    for i, points in enumerate(kinds.reshape(-1, 7)):
        votes = Counter(points.tolist())
        land = [k for k in points if k >= 0 or k == -2]
        if votes[-3] >= 4:
            owner = -1
        elif len(land) >= 4 or points[0] >= 0:
            owner = plurality(land) if land else -1
        else:
            owner = -1
        owners.append(int(owner))
        uu = sampled_units[i * 7:i * 7 + 7]
        valid = [int(j) for j in uu if j >= 0 and owner >= 0 and unit_state[j] == owner]
        county.append(plurality(valid) if valid else -1)
        values = elevation[i]
        mean = statistics.mean(values) if values else 0
        if owner != -1:
            relief = classify_relief(mean, statistics.pstdev(values) if len(values) > 1 else 0, max(values, default=0))
            metrics["elev"].append(round(mean))
            metrics["elev_max"].append(max(0, max(values, default=0)))
            metrics["relief"].append(relief)
            metrics["water"].append(LAND)
        else:
            # A lake's surface: the lowest samples are its shore and water (ETOPO1 carries no lake depths here).
            metrics["elev"].append(round(min(values)) if values else 0)
            metrics["elev_max"].append(0)
            metrics["relief"].append(0)
            metrics["water"].append(LAKE)
        cover = [int(v) for v in cover_samples[i] if 0 < v < 12] if owner >= 0 else []
        group = Counter(cover)
        shares = {k: (group[c] / len(cover) if cover else 0) for k, c in
                  (("forest", 1), ("crop", 7), ("grass", 5), ("wetland", 8), ("developed", 9), ("barren", 10),
                   ("ice", 11))}
        for key, values in pct.items():
            values.append(round(100 * shares.get(key, 0)))
        if not cover:
            metrics["cover"].append(0)
        elif pct["developed"][-1] >= URBAN_MIN_PCT:
            metrics["cover"].append(9)
        else:
            c = plurality(cover)
            if c == 1:
                c = 1 if mean < FOREST_MIXED_M else 3 if mean < FOREST_CONIFER_M else 2
            metrics["cover"].append(c)

    # A first-level unit smaller than a hex (Osh city, 40 km²) takes the hex at its centre, so it can be found.
    for i, s in enumerate(state_shapes):
        if i not in owners:
            pt = s.representative_point()
            lon, lat = FROM_MAP.transform(pt.x, pt.y)
            cell = grid.cell_at(*(float(v) for v in xy(lon, lat)))
            owners[cell] = i
            members = [j for j, st in enumerate(unit_state) if st == i]
            county[cell] = members[0]
            print(f"  {OBLASTS[list(OBLASTS)[i]][1]} owned no hex; given hex {cell} at its centre")

    rivers = []
    for f in features("rivers_lake_centerlines.json"):
        geom = f["geometry"]
        parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
        for line in parts:
            if not any(BBOX[0] <= x <= BBOX[2] and BBOX[1] <= y <= BBOX[3] for x, y, *_ in line):
                continue
            px, py = xy(*zip(*(p[:2] for p in line)))
            for piece in clip_polyline(list(zip(px.tolist(), py.tolist())), width, height):
                rivers.append({"name": f["properties"].get("name"), "rank": f["properties"]["scalerank"],
                               "pts": [round(v, 1) for point in piece for v in point]})
    return grid, xy, owners, county, metrics, pct, rivers, width, height


def cover_table():
    rules = {9: f"Built-up is at least {URBAN_MIN_PCT}% of the hex's land samples.",
             1: f"Trees are the largest class; mean elevation below {FOREST_MIXED_M:,} m.",
             3: f"Trees are the largest class; mean elevation {FOREST_MIXED_M:,}–{FOREST_CONIFER_M:,} m.",
             2: f"Trees are the largest class; mean elevation above {FOREST_CONIFER_M:,} m.",
             5: "Rangeland (grass and low shrubs: the mountain pastures, jailoo) is the largest class."}
    return [{"id": 0, "key": "none", "name": "No cover sample"}] + [
        {"id": i, "key": key, "name": name, "color": color,
         "rule": rules.get(i, "The largest class among the hex's 19 Sentinel-2 land-cover samples.")}
        for i, key, name, color, _, _ in COVER if i not in (4, 6)]


# ---------------------------------------------------------------------------------------------------------- population

GROWTH_START, YEAR = 2021, 2023  # yearbook table I.1.7: the last start of year on the map's (pre-2024) borders
GROWTH_CAP = 0.25  # a town whose borders changed between the two years (Kerben, Kadamjai) shows no growth

# Every town of the yearbook, by its yearbook name: (English name, Russian name of its OpenStreetMap place node). The
# 15 cities that are units of the map and the 17 towns inside rayons. OSM names Jalal-Abad's node «Манас».
TOWNS = {
    "г.бишкек": ("Bishkek", "Бишкек"), "г.ош": ("Osh", "Ош"), "г.джалал-абад": ("Jalal-Abad", "Манас"),
    "г.каракол": ("Karakol", "Каракол"), "г.токмок": ("Tokmok", "Токмак"), "г.балыкчы": ("Balykchy", "Балыкчы"),
    "г.кызыл-кия": ("Kyzyl-Kiya", "Кызыл-Кия"), "г.нарын": ("Naryn", "Нарын"), "г.талас": ("Talas", "Талас"),
    "г.таш-кумыр": ("Tash-Kömür", "Таш-Кумыр"), "г.баткен": ("Batken", "Баткен"),
    "г.майлуу-суу": ("Mailuu-Suu", "Майлуу-Суу"), "г.сулюкта": ("Sulukta", "Сулюкта"),
    "г.кара-куль": ("Kara-Köl", "Кара-Куль"), "г.кок-жангак": ("Kök-Jangak", "Кок-Джангак"),
    "г.кара-балта": ("Kara-Balta", "Кара-Балта"), "г.узген": ("Özgön", "Узген"), "г.кара-суу": ("Kara-Suu", "Кара-Суу"),
    "г.кербен": ("Kerben", "Кербен"), "г.базар-коргон": ("Bazar-Korgon", "Базар-Курган"),
    "г.раззаков": ("Razzakov", "Раззаков"), "г.кант": ("Kant", "Кант"), "г.ноокат": ("Nookat", "Ноокат"),
    "г.токтогул": ("Toktogul", "Токтогул"), "г.кочкор-ата": ("Kochkor-Ata", "Кочкор-Ата"),
    "г.чолпон-ата": ("Cholpon-Ata", "Чолпон-Ата"), "г.кадамжай": ("Kadamjai", "Кадамжай"),
    "г.айдаркен": ("Aidarken", "Айдаркен"), "г.кемин": ("Kemin", "Кемин"), "г.шопоков": ("Shopokov", "Шопоков"),
    "г.каинды": ("Kaindy", "Каинды"), "г.орловка": ("Orlovka", "Орловка"),
}
TOWN_SLACK_M = 3000  # an OSM node may sit this far outside its unit
# Units whose OCHA polygon does not hold the town: Kara-Köl's 1.2 km² polygon lies 39 km east of the town, by
# Ketmen-Töbö (a settlement the city administers). Its banner stays at the town; the node need only be in the oblast.
NODE_ELSEWHERE = {"KG03440000010"}
RATE_SHEETS = {"birth_rate": "II.2.12", "death_rate": "II.2.13", "marriage_rate": "III.3.4"}


def growth(series):
    start, end = series.get(GROWTH_START), series.get(YEAR)
    if not start or not end:
        return None
    g = end / start - 1
    return round(g, 4) if abs(g) <= GROWTH_CAP else None


def figures(series):
    """The shape every area shares (DATA_CONTRACTS.md); the economy fields are added by the caller."""
    return {"population": series.get(YEAR), "population_year": YEAR, "growth": growth(series),
            "growth_years": [GROWTH_START, YEAR], "employed": None, "jobs": None, "median_income": None,
            "median_rent": None, "home_value": None, "unemployment": None, "unemployment_year": None,
            "rent_burden": None}


def osm_towns():
    """{folded Russian name: (lon, lat)} of OSM's city and town nodes."""
    import duckdb

    con = duckdb.connect()
    con.execute(f"INSTALL spatial; LOAD spatial; SET memory_limit='{layers.OSM_MEMORY}'; SET threads=2")
    rows = con.execute(f"""SELECT coalesce(tags['name:ru'], tags['name']), lon, lat
        FROM ST_ReadOSM('{SOURCE_DIR / layers.OSM_FILE}') WHERE kind = 'node' AND tags['place'] IN ('city', 'town')
        """).fetchall()
    return {nsc.fold(name): (lon, lat) for name, lon, lat in rows if name}


def town_id(code, name):
    """cities.json id: lower-case ASCII, as share pages route by it (/share/kg/city/<id>/). A town that is a unit of
    the map takes its SOATE code (kg-11000000000 for Bishkek), a town inside a rayon its name (kg-ozgon)."""
    if code:
        return f"kg-{code.removeprefix('KG')}"
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return "kg-" + re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")


def town_sites(props, shapes, pop, grid, xy, owners, county, unit_state, states, econ):
    """cities.json: the 32 towns, biggest first. A town that is a unit of the map (a city of oblast significance,
    Bishkek, Osh, Kök-Jangak) takes that unit's figures and hexes; a town inside a rayon takes its own population and
    the one hex at its point. The banner sits at the OSM node, which must lie in (or within 3 km of) the unit, except
    for the units in NODE_ELSEWHERE."""
    index = {p["soate"]: i for i, p in enumerate(props)}
    nodes = osm_towns()
    entries = []
    for key, (en, ru) in TOWNS.items():
        if key in nsc.UNIT_NAMES:
            code = nsc.UNIT_NAMES[key]
            entries.append((en, ru, index[code], code, pop["unit"][code]))
        else:
            entries.append((en, ru, index[nsc.TOWN_NAMES[key]], None, pop["town"][key]))
    taken, out = set(), []
    for en, ru, i, code, series in sorted(entries, key=lambda e: -(e[4].get(YEAR) or 0)):
        point = nodes.get(nsc.fold(ru))
        if point is None:
            raise ValueError(f"no OSM city or town node named {ru!r} ({en})")
        here = shapely.Point(*TO_MAP.transform(*point))
        if code in NODE_ELSEWHERE:
            oblast = unary_union([s for s, j in zip(shapes, unit_state) if j == unit_state[i]])
            if not oblast.covers(here):
                raise ValueError(f"OSM node of {en} lies outside its oblast")
        elif not shapes[i].buffer(TOWN_SLACK_M).covers(here):
            raise ValueError(f"OSM node of {en} lies outside {props[i]['name']}")
        x, y = (float(v) for v in xy(*point))
        cell = grid.cell_at(x, y)
        if cell < 0 or owners[cell] != unit_state[i] or cell in taken:
            near = [c for c in range(grid.size) if county[c] == i and c not in taken] or [
                c for c in range(grid.size) if owners[c] == unit_state[i] and c not in taken
                and math.dist(grid.center(*grid.col_row(c)), (x, y)) < 4 * grid.radius]
            cell = min(near, key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y))) if near else cell
        taken.add(cell)
        state = states[unit_state[i]]
        first_level = code in OBLASTS
        econ_fields = econ.state_fields(code) if first_level else econ.town_fields()
        econ_fields.pop("wage", None)
        econ_fields.pop("wage_year", None)
        where = state["name"] if code else f"{props[i]['name']} rayon, {state['name']}"
        out.append(dict(
            id=town_id(code, en), name=en, full=f"{en}, {where}", name_ru=ru,
            states=[state["abbr"]], metro=code is not None, capital=code == CAPITAL, x=round(x, 1), y=round(y, 1),
            cell=int(cell), kind="City" if code else "Town", counties=[code] if code else None,
            footprint=sorted(({c for c in range(grid.size) if county[c] == i} if code else set()) | {int(cell)}),
            pop_series=None, **{**figures(series), **econ_fields}))
    return sorted(out, key=lambda c: -(c["population"] or 0))


# -------------------------------------------------------------------------------------------------------------- build

def build(radius):
    props, shapes = load_units()
    codes = [p["soate"] for p in props]
    state_codes = list(OBLASTS)
    unit_state = [state_codes.index(p["oblast"]) for p in props]
    print(f"{len(props)} rayons and cities checked against their oblasts", flush=True)
    grid, xy, owners, county, metrics, pct, rivers, width, height = build_world(radius, props, shapes)

    pop = nsc.yearbook_population()
    series = {c: pop["unit"][c] for c in codes}

    def total(members):
        return {y: sum(series[c][y] for c in members) for y in (GROWTH_START, 2022, YEAR)}

    states = [{"abbr": OBLASTS[c][0], "name": OBLASTS[c][1], "code": c} for c in state_codes]
    counties = [{"geoid": p["soate"], "name": p["name"], "state": OBLASTS[p["oblast"]][0], "type": p["kind"]}
                for p in props]
    members = [[c for c, j in zip(codes, unit_state) if j == i] for i in range(len(states))]
    state_series = [total(m) for m in members]
    national = total(codes)
    # The units must add up to the yearbook's oblasts and nation, and agree with the open-data table (same borders).
    open_pop = nsc.table("population")
    for code, s in zip([*state_codes, "KG"], [*state_series, national]):
        book = (pop["oblast"].get(code) or pop["unit"].get(code))[YEAR]
        listed = open_pop[code][YEAR] if code != "KG" else sum(v[YEAR] for k, v in open_pop.items() if k != "KG")
        if s[YEAR] != book or abs(listed * 1000 - book) > 0.005 * book:
            raise ValueError(f"population {YEAR} of {code}: units {s[YEAR]:,}, yearbook {book:,}, open data {listed}")

    econ = economy.Economy()
    state_data = [{**s, "fips": s["code"], **figures(state_series[i]), **econ.state_fields(s["code"]), "ranks": {}}
                  for i, s in enumerate(states)]
    land_of = defaultdict(list)
    for cell, o in enumerate(owners):
        if o >= 0 and metrics["cover"][cell] > 0:
            land_of[o].append(cell)
    for i, s in enumerate(state_data):
        cells = land_of[i]
        s["land"] = {k: round(sum(pct[k][c] for c in cells) / len(cells) / 100, 3) for k in pct} if cells else None

    places = town_sites(props, shapes, pop, grid, xy, owners, county, unit_state, states, econ)
    add_ranks(state_data, places)
    unit_cells = unit_hexes(grid, xy, shapes, county)
    where = layers.write_layers(write, SOURCE_DIR, grid, xy, owners, states, county, counties, places)
    resource_doc = resources.resources_doc(SOURCE_DIR, where)
    resources.state_fields(state_data, resource_doc)
    write("resources", resource_doc)
    write("world", dict(version=2, grid=grid.to_dict(), width=round(width, 1), height=round(height, 1), margin=MARGIN,
                        owner=owners, county=county, **metrics, pct=pct, states=states, counties=counties,
                        rivers=rivers, tables={"water": WATER_TABLE, "relief": RELIEF_TABLE, "cover": cover_table()}))
    write("states", state_data)
    write("cities", places)
    write("nation", {
        "country": "Kyrgyzstan", "year": YEAR,
        "vintage": f"National Statistical Committee: population at the start of {YEAR}; GRP {econ.gdp_year}",
        "population_vintage": f"Resident population at the start of {YEAR} (Demographic Yearbook 2020–2024, on the "
                              f"borders before the 2024 reform); growth from the start of {GROWTH_START}",
        "population_year": YEAR, "population_period": f"1 January {YEAR}",
        "nation": {**figures(national), **econ.nation_fields()},
        "yields": econ.yield_meta, "industries": {}, **econ.nation_meta()})

    rates = {key: nsc.yearbook_rates(sheet, YEAR)[0] for key, sheet in RATE_SHEETS.items()}
    build_lenses(props, series, county, pct, owners, econ, unit_state, state_codes, grid, xy, rates)
    city_of = {c["counties"][0]: c["id"] for c in places if c["kind"] == "City"}  # SOATE code -> cities.json id
    write("counties", counties_table(props, series, county, unit_cells, city_of, pct, rates))

    land = sum(1 for o in owners if o >= 0)
    empty = [s["abbr"] for i, s in enumerate(states) if i not in set(owners)]
    no_hex = [props[i]["name"] for i in range(len(props)) if i not in set(county)]
    relief = Counter(r for r, o in zip(metrics["relief"], owners) if o >= 0)
    print(f"Kyrgyzstan: {len(states)} oblasts, {len(props)} rayons and cities (without a hex: {no_hex or 'none'}), "
          f"{len(places)} towns, {grid.size} hexes ({grid.cols}×{grid.rows}), {land} land hexes; oblasts without a "
          f"hex: {empty or 'none'}; relief {dict(sorted(relief.items()))}; population {national[YEAR]:,}")
    return xy


def unit_hexes(grid, xy, shapes, county):
    """A land hex for each unit: its own hex nearest its representative point, else the hex holding that point."""
    mine = defaultdict(list)
    for cell, i in enumerate(county):
        if i >= 0:
            mine[i].append(cell)
    cells = {}
    for i, s in enumerate(shapes):
        pt = s.representative_point()
        x, y = (float(v) for v in xy(*FROM_MAP.transform(pt.x, pt.y)))
        own = mine[i]
        cells[i] = min(own, key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y))) if own else grid.cell_at(x, y)
    return cells


def build_lenses(props, series, county, pct, owners, econ, unit_state, state_codes, grid, xy, rates):
    def spread(per_unit):
        return [per_unit[i] if i >= 0 else None for i in county]

    codes = [p["soate"] for p in props]
    density = [round(series[c][YEAR] / p["area_km2"], 1) for c, p in zip(codes, props)]
    blank = " Blank where the yearbook lists no figure for the unit."
    in_unit = " in the rayon or city that covers most of the hex."
    lenses = [
        {"id": "density", "group": "people", "name": "Population", "icon": "l-people", "emoji": "👥",
         "unit": "people / km²", "format": "int", "scale": "log", "higher_is": "neutral", "source": "nsc_yearbook",
         "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
         "description": f"Residents at the start of {YEAR} (National Statistical Committee, Demographic Yearbook) per "
                        "km² of the rayon or city that covers most of the hex, measured on OCHA's boundary. Most of a "
                        "mountain rayon is pasture and rock, so its people live far denser than this in the valleys."
                        + DOMAIN_NOTE,
         "values": spread(density)},
        {"id": "growth", "group": "people", "name": "Population change", "icon": "l-growth", "emoji": "📈",
         "unit": "%", "format": "pct", "scale": "linear", "higher_is": "neutral", "source": "nsc_yearbook",
         "ramp": ["#23548b", "#508db3", "#efe1ae", "#c56d38", "#a92d2a"],
         "description": f"Change in the resident population from the start of {GROWTH_START} to the start of {YEAR}"
                        + in_unit + DOMAIN_NOTE,
         "values": spread([growth(series[c]) for c in codes])},
        {"id": "birth_rate", "group": "people", "name": "Births", "icon": "l-age", "emoji": "👶",
         "unit": "births per 1,000 residents", "format": "float", "scale": "linear", "higher_is": "neutral",
         "source": "nsc_yearbook", "ramp": ["#2b3a55", "#4f6d8f", "#9fb7c9", "#f0d9a8", "#e09a5a", "#b55a32"],
         "description": f"Live births in {YEAR} per 1,000 residents" + in_unit + blank + DOMAIN_NOTE,
         "values": spread([rates["birth_rate"].get(c) for c in codes])},
        {"id": "death_rate", "group": "people", "name": "Deaths", "icon": "l-age", "emoji": "🕯️",
         "unit": "deaths per 1,000 residents", "format": "float", "scale": "linear", "higher_is": "neutral",
         "source": "nsc_yearbook", "ramp": ["#1d3b2a", "#4f7a5a", "#b5c99a", "#f0d58a", "#d98a4f", "#9c3a2e"],
         "description": f"Deaths in {YEAR} per 1,000 residents" + in_unit + " A young population dies less, so this "
                        "follows age as much as health." + blank + DOMAIN_NOTE,
         "values": spread([rates["death_rate"].get(c) for c in codes])},
        {"id": "marriage_rate", "group": "people", "name": "Marriages", "icon": "l-people", "emoji": "💍",
         "unit": "marriages per 1,000 residents", "format": "float", "scale": "linear", "higher_is": "neutral",
         "source": "nsc_yearbook", "ramp": ["#2a1b3e", "#5a3a7a", "#9a6aaa", "#e0a8c0", "#f4d6c8", "#fbf2e4"],
         "description": f"Marriages registered in {YEAR} per 1,000 residents" + in_unit + blank + DOMAIN_NOTE,
         "values": spread([rates["marriage_rate"].get(c) for c in codes])},
    ]
    wage = [econ.wage_table.get(state_codes[j], {}).get(econ.wage_year) for j in unit_state]
    gdp_pc = [round(econ.gdp(state_codes[j]) / econ.gdp_population(state_codes[j]))
              if econ.gdp_population(state_codes[j]) else None for j in unit_state]
    lenses += [
        {"id": "wage", "group": "prosperity", "name": "Wage", "icon": "l-income", "emoji": "💵",
         "unit": "som a month", "format": "int", "scale": "linear", "higher_is": "good", "source": "nsc_wage",
         "ramp": ["#2a1b2e", "#5a2d5f", "#8f4a7a", "#c77a7a", "#e9b98a", "#f9efc4"],
         "description": f"Average monthly nominal wage of employees in the oblast ({econ.wage_year}, National "
                        "Statistical Committee), one value per oblast. Employees only: the many self-employed "
                        "farmers and traders are not in it." + DOMAIN_NOTE,
         "values": spread(wage)},
        {"id": "gdp_per_capita", "group": "prosperity", "name": "GRP per person", "icon": "l-income", "emoji": "💰",
         "unit": "som per resident", "format": "int", "scale": "log", "higher_is": "good", "source": "nsc_grp",
         "ramp": ["#2b1a0e", "#5e3a17", "#9a6424", "#d39a3a", "#f2cf6a", "#fff4c2"],
         "description": f"Gross regional product in {econ.gdp_year} ÷ the oblast's average population that year (the "
                        "Committee's own per-person figure), one value per oblast. Counted where the work is done: "
                        "Kumtor's gold lifts Issyk-Kul. " + economy.rate_note(econ.gdp_year, econ.rate) + DOMAIN_NOTE,
         "values": spread(gdp_pc)},
    ]
    lenses += hazards.lenses(SOURCE_DIR, grid, xy, owners)
    for lens in lenses:
        if lens["format"] != "category":
            lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
    for key, lid, name, emoji, ramp, words in (
            ("grass", "pasture", "Pasture", "🐎", ["#f3efd9", "#d9e3a0", "#a9c46a", "#6f9a42", "#3d6324"],
             "rangeland: the grass and low shrub of the mountain pastures (jailoo)"),
            ("crop", "farmland", "Farmland", "🌾", ["#f3efd9", "#e9d98c", "#cfae4a", "#9c7a26", "#5e4714"], "crops"),
            ("forest", "forest", "Forest", "🌲", ["#f3efd9", "#b9d39a", "#6aa35c", "#2f6b3a", "#173d24"], "trees"),
            ("developed", "developed", "Built-up", "🏙️", ["#f3efd9", "#d8c3b0", "#a98d7b", "#6d5a52", "#3a2f2f"],
             "built area"),
            ("barren", "barren", "Bare ground", "🪨", ["#f3efd9", "#e3d6c2", "#c4ad8c", "#94785a", "#5e4a36"],
             "bare rock, scree and sand"),
            ("ice", "ice", "Snow and ice", "🏔️", ["#f3efd9", "#dfe9f0", "#b6cfe0", "#7fa8c8", "#4a77a0"],
             "snow and glacier ice at the time of the satellite pictures")):
        lenses.append({"id": lid, "group": "land", "name": name, "icon": f"l-{lid}", "emoji": emoji,
                       "unit": "% of land", "format": "pct", "scale": "linear", "domain": [0, 1],
                       "higher_is": "neutral", "source": "esri_cover", "ramp": ramp,
                       "description": f"Share of the hex's 19 Sentinel-2 land samples that are {words}.",
                       "values": [round(v / 100, 2) if o >= 0 else None for v, o in zip(pct[key], owners)]})
    write("lenses", {"vintage": f"Demographic Yearbook {YEAR}; GRP {econ.gdp_year}; Sentinel-2 land cover; USGS "
                                "earthquakes",
                     "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"},
                                {"id": "hazards", "name": "Hazards"}, {"id": "land", "name": "Land"}],
                     "lenses": lenses})


def counties_table(props, series, county, cells, city_of, pct, rates):
    hexes = defaultdict(list)
    for c, i in enumerate(county):
        if i >= 0:
            hexes[i].append(c)

    def land_share(i, key):
        return round(sum(pct[key][c] for c in hexes[i]) / len(hexes[i]) / 100, 3) if hexes[i] else None

    per_year = f"per 1,000 residents in {YEAR} (Demographic Yearbook)."
    fields = [
        ("geoid", "SOATE", "text", None, "neutral", "ocha_cod_ab", "SOATE code of the rayon or city."),
        ("name", "Rayon or city", "text", None, "neutral", "ocha_cod_ab", "English name."),
        ("name_ru", "Russian name", "text", None, "neutral", "ocha_cod_ab", "Name in Russian, as OCHA gives it."),
        ("state", "Oblast", "text", None, "neutral", "ocha_cod_ab", "Oblast, or the city of Bishkek or Osh."),
        ("type", "Type", "text", None, "neutral", "ocha_cod_ab",
         "rayon, or city (of oblast or republican significance)."),
        ("population", "Population", "int", "people", "neutral", "nsc_yearbook",
         f"Resident population at the start of {YEAR}."),
        ("land_km2", "Area", "km2", "km²", "neutral", "ocha_cod_ab", "Area of the unit (OCHA)."),
        ("density", "Density", "float", "people / km²", "neutral", "nsc_yearbook", "Residents ÷ area."),
        ("population_start", f"Population {GROWTH_START}", "int", "people", "neutral", "nsc_yearbook",
         f"Resident population at the start of {GROWTH_START}."),
        ("growth", "Change", "pct", "%", "neutral", "nsc_yearbook",
         f"Population change, start of {GROWTH_START} to start of {YEAR}."),
        ("birth_rate", "Births", "float", "per 1,000", "neutral", "nsc_yearbook", "Live births " + per_year),
        ("death_rate", "Deaths", "float", "per 1,000", "neutral", "nsc_yearbook", "Deaths " + per_year),
        ("marriage_rate", "Marriages", "float", "per 1,000", "neutral", "nsc_yearbook", "Marriages " + per_year),
        ("pasture", "Pasture", "pct", "% of land", "neutral", "esri_cover", "Mean rangeland share of the unit's hexes."),
        ("crop", "Farmland", "pct", "% of land", "neutral", "esri_cover", "Mean cropland share of the unit's hexes."),
        ("forest", "Forest", "pct", "% of land", "neutral", "esri_cover", "Mean forest share of the unit's hexes."),
        ("barren", "Bare ground", "pct", "% of land", "neutral", "esri_cover",
         "Mean bare-ground share of the unit's hexes."),
        ("ice", "Snow and ice", "pct", "% of land", "neutral", "esri_cover",
         "Mean snow-and-ice share of the unit's hexes."),
        ("cbsa", "Town", "text", None, "neutral", "ocha_cod_ab", "cities.json id of the city, if the unit is one."),
        ("cell", "Hex", "int", None, "neutral", "ocha_cod_ab", "A land hex of the unit."),
    ]
    rows = []
    for i, p in enumerate(props):
        s = series[p["soate"]]
        rows.append([p["soate"], p["name"], p["name_ru"], OBLASTS[p["oblast"]][0], p["kind"], s[YEAR], p["area_km2"],
                     round(s[YEAR] / p["area_km2"], 1), s.get(GROWTH_START), growth(s),
                     *[rates[k].get(p["soate"]) for k in RATE_SHEETS],
                     land_share(i, "grass"), land_share(i, "crop"), land_share(i, "forest"), land_share(i, "barren"),
                     land_share(i, "ice"), city_of.get(p["soate"]), cells.get(i)])
    return {"vintage": f"Demographic Yearbook {YEAR}",
            "fields": [{"key": k, "label": label, "format": fmt, "unit": unit, "higher_is": hi, "source": src,
                        "description": desc} for k, label, fmt, unit, hi, src, desc in fields],
            "columns": [f[0] for f in fields], "rows": rows}


# ------------------------------------------------------------------------------------------------------------- driver

def download_inputs(force):
    headers = {"User-Agent": "kgciv-build (EarthCiv Kyrgyzstan edition)", "Accept": "text/csv, */*;q=0.5"}
    for _, files in INPUTS.values():
        for name, url in files.items():
            download(SOURCE_ID, url, name, force=force, timeout=900, headers=headers,
                     expect_binary=name.endswith((".png", ".json", ".csv", ".zip", ".pbf")))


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
    print(f"projection: west_km={float(xy.west) / 1000!r} north_km={float(xy.north) / 1000!r}")


if __name__ == "__main__":
    main()
