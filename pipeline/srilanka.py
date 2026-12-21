"""Build the Sri Lanka edition (web/data/lk/) from the cached public data in data/raw/srilanka/.

The hex world (provinces, DS divisions, relief, water, land cover, rivers), the population of Sri Lanka, its 9
provinces, 339 Divisional Secretariat (DS) divisions and its municipal and urban councils, and the lenses. The economy,
resources, map layers and City View come from srilanka_economy.py, srilanka_resources.py, srilanka_layers.py and
srilanka_cityview.py; the census tables from srilanka_census.py and the cities from srilanka_cities.py.
docs/SRILANKA.md gives every source and rule. A figure that is not published is null ("no data"), never zero.

Every input is declared in pipeline/srilanka_inputs.py (Phase A) and cached; this build never downloads: it runs with
`core.fetch.OFFLINE = True`.

    uv run --group build python -m pipeline.srilanka [--radius KM]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import zipfile
from collections import Counter, defaultdict
from datetime import UTC, datetime

import numpy as np
import shapely
from PIL import Image
from pyproj import Transformer
from shapely.geometry import mapping, shape

from . import srilanka_census as census
from . import srilanka_cities as cities_mod
from . import srilanka_cityview as cityview
from . import srilanka_economy as economy
from . import srilanka_layers, srilanka_resources
from .build.lenses import DOMAIN_NOTE, percentile_domain
from .build.world import (
    COAST,
    COAST_DEPTH_M,
    COVER,
    HILLS,
    LAKE,
    LAND,
    MOUNTAINS,
    OCEAN,
    RELIEF_TABLE,
    WATER_TABLE,
    classify_relief,
    clip_polyline,
    is_valley_floor,
)
from .core import fetch
from .core.fetch import manifest_path, read_manifest
from .core.hexgrid import HexGrid
from .core.paths import ROOT, WEB
from .core.store import atomic_write_text
from .srilanka_inputs import BBOX, INPUTS, SOURCE_DIR, SOURCE_ID

OUT = WEB / "data" / "lk"
INTERIM = ROOT / "data" / "interim" / "srilanka"
# km; docs/SRILANKA.md, "Map": Sri Lanka is ~65,600 km2, so 3 km hexes give about 2,800 land hexes
RADIUS = 3
MARGIN = 60  # km of sea or neighbouring land around the island (Point Calimere and Rameswaram are inside)
# Lambert azimuthal equal-area centred on the island.
PROJ = "+proj=laea +lat_0=7.9 +lon_0=80.7 +datum=WGS84 +units=m"
TO_MAP = Transformer.from_crs(4326, PROJ, always_xy=True)
FROM_MAP = Transformer.from_crs(PROJ, 4326, always_xy=True)
SIMPLIFY_DEG = 0.0009  # ~100 m: the boundary polygons are simplified before sampling (3 km hexes)
NEIGHBOURS = ("IND",)
CENSUS_YEAR = census.CENSUS_YEAR
GROWTH_START = census.PREVIOUS_CENSUS

# COD-AB adm1 P-code -> (abbreviation, name, ISO 3166-2:LK). The abbreviations are the provinces' own short forms
# (as on vehicle number plates).
PROVINCES = {
    "LK1": ("WP", "Western", "LK-1"), "LK2": ("CP", "Central", "LK-2"), "LK3": ("SP", "Southern", "LK-3"),
    "LK4": ("NP", "Northern", "LK-4"), "LK5": ("EP", "Eastern", "LK-5"), "LK6": ("NW", "North Western", "LK-6"),
    "LK7": ("NC", "North Central", "LK-7"), "LK8": ("UP", "Uva", "LK-8"), "LK9": ("SG", "Sabaragamuwa", "LK-9"),
}

# Esri land-cover colours (from the service's legend) -> world.json cover ids. 12 marks water, 0 no data.
PALETTE = {
    (26, 91, 171): 12, (53, 130, 33): 2, (135, 209, 158): 8, (255, 219, 92): 7, (237, 2, 42): 9,
    (237, 233, 228): 10, (242, 250, 255): 11, (239, 207, 168): 5,
}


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

    def lonlat(self, x, y):
        return FROM_MAP.transform(*self.unshift(x, y))


def project(geometry):
    return shapely.transform(geometry, lambda c: np.column_stack(TO_MAP.transform(c[:, 0], c[:, 1])))


def features(rel):
    return json.loads((SOURCE_DIR / rel).read_text(encoding="utf8"))["features"]


# ------------------------------------------------------------------------------------------------ boundaries
def divisions():
    """The 339 DS divisions (COD-AB v03 admin 3), sorted by P-code: (properties, lon/lat geometry simplified to
    ~100 m). The simplified polygons are cached in data/interim/srilanka/ (rebuilt when the zip changes)."""
    src = SOURCE_DIR / "cod_ab" / "lka_admin_boundaries.geojson.zip"
    stamp = f"{src.stat().st_size}-{int(src.stat().st_mtime)}-{SIMPLIFY_DEG}"
    cache = INTERIM / "adm3_simplified.json"
    if cache.exists():
        data = json.loads(cache.read_text(encoding="utf8"))
        if data.get("stamp") == stamp:
            return [(f["properties"], shape(f["geometry"])) for f in data["features"]]
    print("Simplifying the DS division polygons (once)…", flush=True)
    with zipfile.ZipFile(src) as z:
        raw = json.loads(z.read("lka_admin3.geojson"))
    out = []
    for f in sorted(raw["features"], key=lambda f: f["properties"]["adm3_pcode"]):
        p = {k: f["properties"][k] for k in ("adm3_pcode", "adm3_name", "adm2_pcode", "adm2_name", "adm1_pcode",
                                             "adm1_name", "area_sqkm", "center_lat", "center_lon")}
        geom = shape(f["geometry"]).buffer(0).simplify(SIMPLIFY_DEG, preserve_topology=True)
        out.append((p, geom))
    INTERIM.mkdir(parents=True, exist_ok=True)
    atomic_write_text(cache, json.dumps({"stamp": stamp, "features": [
        {"type": "Feature", "properties": p, "geometry": mapping(g)} for p, g in out]}))
    return out


# ------------------------------------------------------------------------------------------- relief and cover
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


def read_relief15s():
    """(lat[], lon[], z[lat, lon]) from the ETOPO 2022 15 arc-second OPeNDAP ASCII (rows south to north)."""
    rows, lat, lon = [], None, None
    lines = (SOURCE_DIR / "relief15s.ascii").read_text(encoding="ascii").splitlines()
    for i, line in enumerate(lines):
        if line.startswith("["):
            rows.append(np.array(line.split(",")[1:], dtype=np.float32))
        elif line.startswith("z.lat["):
            lat = np.array(lines[i + 1].split(","), dtype=float)
        elif line.startswith("z.lon["):
            lon = np.array(lines[i + 1].split(","), dtype=float)
    return lat, lon, np.vstack(rows)


def sample_elevation(grid, xy):
    """{cell: [metres]} from ETOPO 2022 at 15 arc-seconds (~460 m, about 40 samples per 3 km hex)."""
    lat, lon, z = read_relief15s()
    lons, lats = np.meshgrid(lon, lat)
    xs, ys = xy(lons.ravel(), lats.ravel())
    samples = defaultdict(list)
    for x, y, alt in zip(xs, ys, z.ravel()):
        cell = grid.cell_at(float(x), float(y))
        if cell >= 0 and math.isfinite(alt):
            samples[cell].append(int(round(float(alt))))
    return samples


# ------------------------------------------------------------------------------------------------- figures
def figures(people, start, gdp_people=None):
    """The economic shape every area shares (DATA_CONTRACTS.md), with population and growth; the economy fields are
    filled by srilanka_economy. `start` is the 2012 census population on the same boundary (None if unknown)."""
    growth = round(people / start - 1, 4) if people and start else None
    return {"population": people, "growth": growth, "growth_years": [GROWTH_START, CENSUS_YEAR],
            "employed": None, "jobs": None, "median_income": None, "median_rent": None, "home_value": None,
            "unemployment": None, "unemployment_year": None, "rent_burden": None, "gdp": None, "gdp_year": None,
            "gdp_population": None, "yields": {k: None for k in ("food", "production", "gold", "science", "culture")}}


# ----------------------------------------------------------------------------------------------------- build
def build(radius):
    ds = divisions()
    props = [p for p, _ in ds]
    shapes = [project(g) for _, g in ds]
    codes = [p["adm3_pcode"] for p in props]
    province_codes = sorted(PROVINCES)
    ds_state = [province_codes.index(p["adm1_pcode"]) for p in props]
    west, south, east, north = np.asarray(shapely.total_bounds(shapes)) / 1000
    xy = MapProjection((west - MARGIN) * 1000, (north + MARGIN) * 1000)
    width, height = east - west + 2 * MARGIN, north - south + 2 * MARGIN
    grid = HexGrid.covering(width, height, radius)
    cx, cy = np.asarray([grid.center(*grid.col_row(i)) for i in range(grid.size)]).T
    bearings = np.radians(np.arange(6) * 60 - 30)
    dx = np.r_[0, np.cos(bearings) * radius * 0.6]
    dy = np.r_[0, np.sin(bearings) * radius * 0.6]
    xs, ys = xy.unshift((cx[:, None] + dx).ravel(), (cy[:, None] + dy).ravel())
    lon, lat = FROM_MAP.transform(xs, ys)
    lon, lat = np.asarray(lon), np.asarray(lat)

    print(f"Sampling {grid.size} hexes at {radius} km…", flush=True)
    sampled_ds = classify_points(shapes, xs, ys)
    sampled_states = np.where(sampled_ds >= 0, np.asarray(ds_state)[np.maximum(sampled_ds, 0)], -1)
    neighbours = [project(shape(f["geometry"])) for f in features("ne/admin_0_countries.json")
                  if f["properties"]["ADM0_A3"] in NEIGHBOURS]
    window = shapely.box(*BBOX)
    lakes = [project(shape(f["geometry"])) for f in features("ne/lakes.json") if shape(f["geometry"]).intersects(window)]
    foreign = classify_points(neighbours, xs, ys) >= 0
    lake = classify_points(lakes, xs, ys) >= 0 if lakes else np.zeros(len(xs), bool)
    cover_samples = sample_cover(lon, lat)
    kinds = np.where(sampled_states >= 0, sampled_states, np.where(foreign, -2, -1))
    kinds[lake | ((cover_samples == 12) & (sampled_states >= 0))] = -3
    elevation = sample_elevation(grid, xy)
    metrics = defaultdict(list)
    owners, county = [], []
    pct = {k: [] for k in ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")}
    for i, points in enumerate(kinds.reshape(-1, 7)):
        votes = Counter(points.tolist())
        land = sum(n for k, n in votes.items() if k >= 0 or k == -2)
        owner = plurality([k for k in points if k >= 0 or k == -2]) if land >= 4 or points[0] >= 0 else -1
        owners.append(int(owner))
        dd = sampled_ds[i * 7:i * 7 + 7]
        valid = [int(j) for j in dd if j >= 0 and owner >= 0 and ds_state[j] == owner]
        county.append(plurality(valid) if valid else -1)
        samples = elevation.get(i, [])
        if owner != -1:
            values = [v for v in samples if v >= -100]
            height_m = statistics.mean(values) if values else 0
            relief = classify_relief(max(height_m, 0), statistics.pstdev(values) if values else 0)
            if relief in (HILLS, MOUNTAINS) and is_valley_floor(values):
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
            metrics["elev"].append(-4000 if mean is None else round(statistics.mean(below)) if below and not lakeish
                                   else min(round(mean), 0))
            metrics["elev_max"].append(0)
            metrics["relief"].append(0)
            metrics["water"].append(LAKE if lakeish else OCEAN)
        sampled = cover_samples[i * 7:i * 7 + 7]
        cover = [int(v) for v in sampled if 0 < v < 12] if owner >= 0 else []
        group = Counter(cover)
        metrics["cover"].append(plurality(cover) if cover else 0)
        for key, amount in zip(pct, [group[2], group[7], 0, group[5], group[4], group[8], group[9]]):
            pct[key].append(round(100 * amount / len(cover)) if cover else 0)
    water = metrics["water"]
    for i in range(grid.size):
        if water[i] == OCEAN:
            near_land = any(water[j] == LAND for j in grid.neighbours(i))
            water[i] = COAST if near_land or metrics["elev"][i] > COAST_DEPTH_M else OCEAN

    rivers = []
    for f in features("ne/rivers_lake_centerlines.json"):
        geom = f["geometry"]
        if geom is None:
            continue
        parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
        for line in parts:
            if not any(BBOX[0] <= x <= BBOX[2] and BBOX[1] <= y <= BBOX[3] for x, y, *_ in line):
                continue
            px, py = xy(*zip(*(p[:2] for p in line)))
            for piece in clip_polyline(list(zip(px.tolist(), py.tolist())), width, height):
                rivers.append({"name": f["properties"].get("name"), "rank": f["properties"]["scalerank"],
                               "pts": [round(v, 1) for point in piece for v in point]})

    # --- people
    pop = census.ds_population()
    if set(pop) != set(codes):
        raise ValueError(f"census and boundary DS divisions differ: {sorted(set(pop) ^ set(codes))}")
    persons = {c: pop[c]["persons"] for c in codes}
    district_2012, nation_2012 = census.population_2012()
    district_people = defaultdict(int)
    for p in props:
        district_people[p["adm2_pcode"]] += persons[p["adm3_pcode"]]
    states = [{"abbr": PROVINCES[c][0], "name": PROVINCES[c][1], "code": PROVINCES[c][2]} for c in province_codes]
    counties = [{"geoid": p["adm3_pcode"], "name": p["adm3_name"], "state": PROVINCES[p["adm1_pcode"]][1],
                 "district": p["adm2_name"]} for p in props]
    state_people = [sum(persons[c] for c, s in zip(codes, ds_state) if s == i) for i in range(len(states))]
    state_2012 = [sum(v for d, v in district_2012.items() if d[:3] == pc) for pc in province_codes]
    national = sum(persons.values())
    econ = economy.Economy(props, persons)
    state_data = [{**s, **figures(state_people[i], state_2012[i]), **econ.state_fields(province_codes[i]), "ranks": {}}
                  for i, s in enumerate(states)]

    area_km2 = [s.area / 1e6 for s in shapes]
    places = cities_mod.city_sites(props, shapes, persons, grid, xy, owners, county, econ, figures, states,
                                   province_codes, TO_MAP)
    economy.add_ranks(state_data, places)
    cover_table = [{"id": 0, "key": "none", "name": "No cover sample"}] + [
        {"id": i, "key": key, "name": name if i != 2 else "Tropical forest", "color": color,
         "rule": "Dominant among Sentinel-2 land-cover samples."}
        for i, key, name, color, _, _ in COVER if i not in (1, 3, 6)]
    water_table = [dict(t, rule=rule) for t, rule in zip(WATER_TABLE, (
        "DS division boundaries (COD-AB) or Natural Earth land sampled seven times per hex.",
        "Sea averaging more than 200 m deep and not beside land.",
        "Sea beside land, or averaging up to 200 m deep.",
        "Inland water (tanks, reservoirs and lagoons) from Natural Earth and the land-cover map; a lake hex's depth "
        "is shown as 0 m or below.",
    ))]

    resources = srilanka_resources.resources_doc(SOURCE_DIR, grid, xy, owners, states, county, props, places)
    srilanka_resources.state_fields(state_data, states, owners, pct, metrics["cover"], resources)
    write("resources", resources)
    srilanka_layers.write_layers(write, SOURCE_DIR, grid, xy, owners, states, county, counties, places, props)
    write("world", dict(version=2, grid=grid.to_dict(), width=round(width, 1), height=round(height, 1), margin=MARGIN,
                        owner=owners, county=county, **metrics, pct=pct, states=states, counties=counties,
                        rivers=rivers, tables={"water": water_table, "relief": RELIEF_TABLE, "cover": cover_table}))
    write("states", state_data)
    write("cities", places)
    nation_fields = econ.nation_fields(state_data)
    write("nation", {
        "country": "Sri Lanka", "year": CENSUS_YEAR, "vintage": f"Census of Population and Housing {CENSUS_YEAR}",
        "population_vintage": f"DCS Census of Population and Housing {CENSUS_YEAR} (final results)",
        "nation": {**figures(national, nation_2012), **nation_fields},
        "yields": economy.YIELDS, **econ.nation_meta()})
    write("districts", cityview.districts_doc(places, nation_fields["jobs"], economy.industry_labels()))
    write("citizens", cityview.citizens_doc(places, props))
    build_lenses(props, persons, area_km2, county, econ, pct, owners, district_2012, district_people)
    write("counties", economy.counties_table(
        econ, props, persons, area_km2, county, district_cells(grid, xy, shapes, county),
        cities_mod.city_of_division(places)))
    cells_of = defaultdict(list)
    for cell, o in enumerate(owners):
        if o >= 0:
            cells_of[o].append(cell)
    land = sum(len(v) for v in cells_of.values())
    empty = [states[o]["abbr"] for o in range(len(states)) if not cells_of[o]]
    no_hex = [p["adm3_name"] for k, p in enumerate(props) if k not in set(county)]
    print(f"Sri Lanka: {len(states)} provinces, {len(counties)} DS divisions ({len(no_hex)} without a hex: "
          f"{', '.join(no_hex)}), {len(places)} cities, {grid.size} hexes ({grid.cols}x{grid.rows}), {land} land "
          f"hexes; provinces without a hex: {empty or 'none'}; population {national:,}")


# ---------------------------------------------------------------------------------------------------- lenses
# Ethnicity and religion: shares only, never head counts; one neutral colour scale on a fixed 0-100% domain for every
# group, so no group is stretched or coloured apart; groups in the census's published order; no "largest group" lens,
# no rankings. Informational only: nothing else in the edition reads these values (docs/SRILANKA.md, "Ethnicity and
# religion"). The figures are read by srilanka_census.ethnicity() and .religion(), called only from here.
SHARE_RAMP = ["#141c2b", "#24365a", "#3b5a8a", "#6a8fb8", "#a9c4dc", "#e8f0f7"]
ETHNIC_GROUPS = [  # Census 2024 Table A6 columns, in the published order (D..M)
    ("ethnic_sinhalese", "Sinhalese", "D"),
    ("ethnic_sl_tamil", "Sri Lanka Tamil", "E"),
    ("ethnic_indian_tamil", "Indian Tamil / Malaiyaha Tamil", "F"),
    ("ethnic_moor", "Sri Lanka Moor / Muslim", "G"),
    ("ethnic_other", "Other groups", "HIJKLM"),  # Burgher, Malay, Sri Lanka Chetty, Bharatha, Veddha, other
]
RELIGIONS = [  # Census 2024 Table A7 columns, in the published order (D..I)
    ("religion_buddhist", "Buddhist", "D"),
    ("religion_hindu", "Hindu", "E"),
    ("religion_islam", "Islam", "F"),
    ("religion_roman_catholic", "Roman Catholic", "G"),
    ("religion_other_christian", "Other Christian", "H"),
    ("religion_other", "Other", "I"),
]
LENS_GROUPS = [{"id": "people", "name": "People"}, {"id": "life", "name": "Daily life"},
               {"id": "ethnicity", "name": "Ethnicity"}, {"id": "religion", "name": "Religion"},
               {"id": "hazards", "name": "Hazards"}]


def shares_by_division(rel, groups):
    """{adm3: {lens id: share}} of one census table; each group's count ÷ the table's total (column C)."""
    columns = {"total": ["C"], **{gid: list(cols) for gid, _, cols in groups}}
    table = census.ds_table(rel, columns, name_column="B")
    out = {}
    for code, row in table.items():
        parts = sum(row[gid] for gid, _, _ in groups)
        if abs(parts - row["total"]) > 0.5:
            raise ValueError(f"{rel} {code}: groups add to {parts}, total {row['total']}")
        out[code] = {gid: row[gid] / row["total"] for gid, _, _ in groups}
    return out


def build_lenses(props, persons, area_km2, county, econ, pct, owners, district_2012, district_people):
    codes = [p["adm3_pcode"] for p in props]

    def spread(per_division):
        return [per_division[i] if i >= 0 else None for i in county]

    def share_lens(id, group, name, icon, emoji, unit, description, note, per_division, source):
        return {"id": id, "group": group, "name": name, "icon": icon, "emoji": emoji, "unit": unit, "format": "pct",
                "scale": "linear", "domain": [0, 1], "ramp": SHARE_RAMP, "higher_is": "neutral", "source": source,
                "description": description, "note": note, "values": spread([round(v, 4) for v in per_division])}

    def lens(id, group, name, icon, emoji, unit, fmt, scale, higher, ramp, description, per_division, source,
             domain=None, note=None):
        values = spread(per_division)
        out = {"id": id, "group": group, "name": name, "icon": icon, "emoji": emoji, "unit": unit, "format": fmt,
               "scale": scale, "higher_is": higher, "source": source, "ramp": ramp,
               "description": description + ("" if domain else DOMAIN_NOTE),
               "domain": domain or percentile_domain(values, scale == "log"), "values": values}
        if note:
            out["note"] = note
        return out

    pop = census.ds_population()
    ages = census.single_years()
    split = census.local_authority_split()
    growth = {d: round(n / district_2012[d] - 1, 4) for d, n in district_people.items()}
    lenses = [
        lens("density", "people", "Population", "l-people", "👥", "people / km²", "int", "log", "neutral",
             ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
             f"Residents on census day {CENSUS_YEAR} (Census of Population and Housing, Table A5) per km² of the DS "
             "division that covers most of the hex, measured on the COD-AB boundary.",
             [round(persons[c] / a, 1) for c, a in zip(codes, area_km2)], "census2024"),
        lens("growth", "people", "Population change", "l-growth", "📈", "%", "pct", "linear", "neutral",
             ["#23548b", "#508db3", "#efe1ae", "#c56d38", "#a92d2a"],
             f"Population change from the {GROWTH_START} census to the {CENSUS_YEAR} census in the district (not the "
             "DS division) that covers most of the hex: several DS divisions were split or redrawn between the two "
             "censuses, while district boundaries did not change. 2012 from the Statistical Abstract, Table 2.7.",
             [growth[p["adm2_pcode"]] for p in props], "abstract"),
        lens("median_age", "people", "Median age", "l-age", "🎂", "years", "years", "linear", "neutral",
             ["#0f2b3a", "#1f5a6e", "#3f8f8f", "#8fc0a0", "#e2e2a8", "#fff7d8"],
             f"Median age of residents in {CENSUS_YEAR} from the census's single years of age, in the DS division "
             "that covers most of the hex.", [census.median_age(ages[c][0]) for c in codes], "census2024"),
        lens("elders", "people", "Aged 65+", "l-age", "👵", "share of residents", "pct", "linear", "neutral",
             ["#13212e", "#27465e", "#466f8a", "#7aa0b5", "#b9d0dc", "#eef5f8"],
             f"Residents aged 65 and over ÷ all residents ({CENSUS_YEAR} census, Table A5) in the DS division that "
             "covers most of the hex.", [pop[c]["age_65_plus"] / pop[c]["persons"] for c in codes], "census2024"),
        lens("urban_council", "people", "Living in towns", "l-developed", "🏙️",
             "share of residents in a Municipal or Urban Council area", "pct", "linear", "neutral",
             ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
             f"Residents of the DS division who live under a Municipal Council or an Urban Council (rather than a "
             f"Pradeshiya Sabha) ÷ all its residents ({CENSUS_YEAR} census, GN-level population by local government "
             "area). These are the legally urban areas; built-up land outside them is not counted.",
             [(split[c]["MC"] + split[c]["UC"]) / split[c]["total"] for c in codes], "census2024", domain=[0, 1]),
    ]
    # Daily life: housing and amenities of households (census 2024, Housing tables A13-A15, by DS division)
    water = census.ds_table("census2024/HousingA_A14.xlsx", {"total": ["B"], "pipe": ["H", "I", "J", "K"]})
    light = census.ds_table("census2024/HousingA_A15.xlsx", {"total": ["B"], "grid": ["C"]})
    fuel = census.ds_table("census2024/HousingA_A13.xlsx", {"total": ["B"], "firewood": ["C"], "gas": ["E"]})
    life_ramp = ["#0b1f2a", "#1d4f63", "#2f8a8a", "#8cc7a1", "#e6e29a", "#fff6d0"]
    lenses += [
        lens("piped_water", "life", "Piped water", "l-water", "🚰", "share of households", "pct", "linear", "good",
             life_ramp,
             f"Households whose main source of drinking water is piped (National Water Supply and Drainage Board, "
             f"local authority, community or private schemes) ÷ all households ({CENSUS_YEAR} census, Table A14), "
             "in the DS division that covers most of the hex. Protected wells, a safe source too, are not counted "
             "here.", [water[c]["pipe"] / water[c]["total"] for c in codes], "census2024", domain=[0, 1]),
        lens("grid_power", "life", "Grid electricity", "l-power", "💡", "share of households", "pct", "linear", "good",
             life_ramp,
             f"Households lit mainly by electricity from the national grid or a rural scheme ÷ all households "
             f"({CENSUS_YEAR} census, Table A15), in the DS division that covers most of the hex.",
             [light[c]["grid"] / light[c]["total"] for c in codes], "census2024", domain=[0, 1]),
        lens("firewood", "life", "Cooking with firewood", "l-forest", "🔥", "share of households", "pct", "linear",
             "neutral", ["#1a0f07", "#4a2a12", "#7d4a1e", "#b5782f", "#e0b25c", "#f7e7b8"],
             f"Households whose main cooking fuel is firewood ÷ all households ({CENSUS_YEAR} census, Table A13; "
             "LP gas is the other main fuel), in the DS division that covers most of the hex.",
             [fuel[c]["firewood"] / fuel[c]["total"] for c in codes], "census2024", domain=[0, 1]),
    ]
    records = srilanka_layers.division_records(SOURCE_DIR, props)
    lenses.append(lens(
        "disasters", "hazards", "Disaster records", "l-disasters", "🌪️", "records, 1974-2020", "int", "linear",
        "neutral", ["#1c0f0a", "#4a1f12", "#7f3218", "#b8521f", "#e48a3c", "#f8d27a"],
        f"DesInventar records (fichas) of natural hazards placed in the DS division that covers most of the hex, "
        f"{srilanka_layers.FIRST_YEAR}-{srilanka_layers.LAST_YEAR}: floods, heavy rain, cyclones, strong winds, "
        "lightning, landslides, forest fires, drought and the 2004 tsunami (epidemics, animal attacks, house fires and "
        "accidents are left out). One record is one hazard in one place; records the database files only by district "
        "are not counted here.", [records[c] for c in codes], "desinventar",
        note="A count of records, not of damage; recording is thin after 2010."))
    ethnic = shares_by_division("census2024/PopulationA_A6.xlsx", ETHNIC_GROUPS)
    for gid, name, _ in ETHNIC_GROUPS:
        extra = (" The census counts Burghers, Malays, Sri Lanka Chetties, Bharathas, Veddhas and other groups "
                 "separately; each is a small share of residents almost everywhere, so they are shown together here."
                 if gid == "ethnic_other" else "")
        lenses.append(share_lens(
            gid, "ethnicity", name, "l-people", "👥", "share of residents",
            f"Residents recorded as {name} ÷ all residents of the DS division that covers most of the hex "
            f"({CENSUS_YEAR} Census of Population and Housing, Table A6, by the census's ethnic groups).{extra} Every "
            "ethnicity lens uses the same colour scale, 0 to 100%.",
            f"Share of residents ({CENSUS_YEAR} census), not a head count.", [ethnic[c][gid] for c in codes],
            "census2024"))
    faith = shares_by_division("census2024/PopulationA_A7.xlsx", RELIGIONS)
    for gid, name, _ in RELIGIONS:
        lenses.append(share_lens(
            gid, "religion", name, "l-faith", "🕯️", "share of residents",
            f"Residents recorded under {name if gid != 'religion_other' else 'another religion or none'} ÷ all "
            f"residents of the DS division that covers most of the hex ({CENSUS_YEAR} Census of Population and "
            "Housing, Table A7). Every religion lens uses the same colour scale, 0 to 100%.",
            f"Share of residents ({CENSUS_YEAR} census), not a head count; one figure per DS division.",
            [faith[c][gid] for c in codes], "census2024"))
    lenses += economy.lenses(econ, spread, pct, owners, percentile_domain)
    write("lenses", {"vintage": f"Census {CENSUS_YEAR}; LFS {economy.LFS_YEAR}; HIES {economy.HIES_YEAR}; "
                                f"CBSL provincial GDP {econ.gdp_year}",
                     "groups": economy.merge_groups(LENS_GROUPS), "lenses": lenses})


def district_cells(grid, xy, shapes, county):
    """A land hex for each DS division: the one nearest its representative point (counties.json `cell`)."""
    mine = defaultdict(list)
    for cell, i in enumerate(county):
        if i >= 0:
            mine[i].append(cell)
    cells = {}
    for i, s in enumerate(shapes):
        if mine[i]:
            pt = s.representative_point()
            x, y = (float(v) for v in xy(*FROM_MAP.transform(pt.x, pt.y)))
            cells[i] = min(mine[i], key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y)))
    return cells


# ---------------------------------------------------------------------------------------------- provenance
def record_provenance():
    """sources.json from the download log (data/raw/srilanka/manifest.json), as pipeline/malaysia.py does; only the
    sources the build reads are listed, and the derived tables in extracted/ are named in each description."""
    catalog, manifest = [], read_manifest(SOURCE_ID)
    for key, (info, files) in INPUTS.items():
        if key not in USED_SOURCES:
            continue
        provenance = []
        for name, url in files.items():
            entry = manifest.get(name)
            path = SOURCE_DIR / name
            if not entry:
                entry = {"url": url, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                         "bytes": path.stat().st_size,
                         "retrieved": datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(timespec="seconds")}
            provenance.append({"file": name, "url": entry.get("url", url), "retrieved": entry.get("retrieved"),
                               "sha256": entry.get("sha256"), "bytes": entry.get("bytes")})
        catalog.append(dict(info, **SOURCE_NOTES.get(key, {}), files=provenance))
    return catalog


USED_SOURCES = {"cod_ab", "etopo2022", "esri_cover", "natural_earth", "hot_osm", "ourairports",
                "wri_plants", "census2024", "abstract", "midyear_population", "cbsl_pgdp", "lfs", "hies",
                "sltda", "slpa", "ugc", "ceb", "usgs_minerals", "unesco", "wdpa", "desinventar", "wikidata"}
# Extra wording for sources.json where the build uses a file in a way its Phase A description does not say.
SOURCE_NOTES = {
    "wdpa": {"license": "WDPA terms (non-commercial use with credit: UNEP-WCMC and IUCN, Protected Planet); only "
                        "derived park hexes are published, not the polygons"},
    "census2024": {"license": "Government of Sri Lanka publication (no open licence stated; used with credit to the "
                              "Department of Census and Statistics)"},
}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--radius", type=float, default=RADIUS, help="Hex radius in km")
    args = parser.parse_args()
    fetch.OFFLINE = True  # every input is cached by pipeline/srilanka_inputs.py; nothing is downloaded here
    missing = [n for _, files in INPUTS.values() for n in files if not (SOURCE_DIR / n).exists()]
    if missing:
        raise SystemExit(f"missing raw files (download them with python -m pipeline.srilanka_inputs): {missing[:5]}")
    if not manifest_path(SOURCE_ID).exists():
        raise SystemExit("data/raw/srilanka/manifest.json is missing")
    OUT.mkdir(parents=True, exist_ok=True)
    build(args.radius)
    write("sources", record_provenance())


if __name__ == "__main__":
    main()
