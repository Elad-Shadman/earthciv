"""Build the Australia edition (web/data/au/) from public data cached in data/raw/australia/.

The hex world (states and territories, Local Government Areas, relief, water, land cover, rivers), the population of
the nation, the states, the LGAs and the cities (Significant Urban Areas), the lenses and counties.json. The economy,
City View, resources and map layers come from australia_economy.py, australia_cityview.py, australia_resources.py and
australia_layers.py; the inputs are declared in australia_inputs.py and described in docs/AUSTRALIA_INPUTS.md;
docs/AUSTRALIA.md gives every source and rule. A figure that is not published is null ("no data"), never zero.

    uv run --group build python -m pipeline.australia [--radius KM] [--offline]
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import unicodedata
from collections import Counter, defaultdict

import numpy as np
import shapely
from PIL import Image
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import unary_union

from . import australia_economy as economy
from .australia_inputs import BBOX, INPUTS, SOURCE_ID
from .australia_read import SOURCE_DIR, xlsx_rows
from .build.cities import free_cell, nearest_land
from .build.lenses import COUNTY_LENSES, DOMAIN_NOTE, percentile_domain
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
    hex_lattice,
    is_valley_floor,
)
from .core import fetch
from .core.fetch import download, manifest_path, read_manifest
from .core.hexgrid import HexGrid
from .core.paths import WEB
from .core.store import atomic_write_text

OUT = WEB / "data" / "au"
RADIUS = 25  # km, as the U.S. lower 48 (docs/PORTS_PLAN.md: Australia is lower-48-sized)
MARGIN = 200  # km of sea or neighbouring land around the mainland and Tasmania, as the U.S.
COVER_STEP = 4  # km between land-cover samples inside a hex (~100 per hex; the image's pixels are ~1.5 km)
# The mainland, Tasmania and the near islands (Boigu to South East Cape, Steep Point to Cape Byron). Lord Howe Island
# (part of Unincorporated NSW, 600 km out) and Macquarie Island (Tasmania) fall outside it, as Alaska and Hawaii do.
MAIN = (112.0, -44.5, 154.5, -9.0)
GROWTH_START = 2021  # the other editions' growth window starts in 2021
CITY_FLOOR = 10_000  # an SUA is 10,000+ people by definition; the 2025 ERP decides
NEAR_KM = 5  # a Natural Earth settlement within this distance of an SUA names its banner position
NEIGHBOURS = ("PNG", "IDN", "TLS", "NZL", "SLB")
TO_MAP = Transformer.from_crs(4326, 3577, always_xy=True)  # GDA94 / Australian Albers
FROM_MAP = Transformer.from_crs(3577, 4326, always_xy=True)
CAPITAL_SUA = "8001"  # Canberra - Queanbeyan
# ABS state codes -> (ISO 3166-2:AU code, name)
STATES = {
    "1": ("NSW", "New South Wales"), "2": ("VIC", "Victoria"), "3": ("QLD", "Queensland"),
    "4": ("SA", "South Australia"), "5": ("WA", "Western Australia"), "6": ("TAS", "Tasmania"),
    "7": ("NT", "Northern Territory"), "8": ("ACT", "Australian Capital Territory"),
}
# LGA 2025 codes that differ from the 2021 Census's: Moreland was renamed Merri-bek; East Arnhem (71300) was split
# into East Arnhem (71500) and Groote Archipelago (71700). docs/AUSTRALIA_INPUTS.md, "Choices".
LGA_2021_OF = {"24700": "25250", "71500": "71300", "71700": "71300"}
SPLIT_2021 = {"71300": ("71500", "71700")}
OFF_MAP = ["Other Territories (Jervis Bay, Christmas Island, Cocos (Keeling) Islands, Norfolk Island)",
           "Lord Howe Island", "Macquarie Island"]

# Esri land-cover colours -> world.json cover ids. 12 marks water, 0 no data (open sea, clouds).
PALETTE = {
    (26, 91, 171): 12, (53, 130, 33): 2, (135, 209, 158): 8, (255, 219, 92): 7, (237, 2, 42): 9,
    (237, 233, 228): 10, (242, 250, 255): 11, (239, 207, 168): 4,
}
COVER_NAMES = {2: "Forest & woodland", 4: "Rangeland (grass & scrub)"}


def write(name, data):
    atomic_write_text(OUT / f"{name}.json", json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


def features(rel):
    return json.loads((SOURCE_DIR / rel).read_text(encoding="utf8"))["features"]


def classify_points(geometries, xs, ys):
    result = np.full(len(xs), -1)
    if not len(geometries):
        return result
    point, geom = shapely.STRtree(geometries).query(shapely.points(xs, ys), predicate="intersects")
    result[point[::-1]] = geom[::-1]
    return result


def plurality(values):
    return Counter(values).most_common(1)[0][0]


def name_key(name):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", name or "").lower())


class MapProjection:
    """lon/lat -> map km (origin top-left, y down) in GDA94 / Australian Albers."""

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
    for x, y, alt in zip(xs.tolist(), ys.tolist(), rows[:, 2].tolist()):
        cell = grid.cell_at(x, y)
        if cell >= 0 and math.isfinite(alt):
            samples[cell].append(int(alt))
    return samples


# ------------------------------------------------------------------------------------------------ population
def erp_lga():
    """({LGA 2025 code or 'STE:n' or 'AUS': {year: persons}}, latest year) from ERP_LGA2025."""
    import csv
    series = defaultdict(dict)
    with (SOURCE_DIR / "erp/erp_lga2025.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            key = {"LGA2025": r["REGION"], "STE": "STE:" + r["REGION"], "AUS": "AUS"}[r["REGION_TYPE"]]
            series[key][int(r["TIME_PERIOD"])] = int(float(r["OBS_VALUE"]))
    return dict(series), max(max(s) for s in series.values())


def erp_sua():
    """{SUA code: {year: persons}} from data cube 32180DS0004, Table 2 (header on row 5)."""
    years, out = None, {}
    for r, row in xlsx_rows(SOURCE_DIR / "erp/32180DS0004_2001-25.xlsx", "Table 2"):
        if r == 5:
            years = [int(v) if isinstance(v, float) else None for v in row]
        elif r > 6 and row and isinstance(row[0], float):
            code = str(int(row[0]))
            out[code] = {years[i]: int(v) for i, v in enumerate(row) if i >= 2 and years[i] and isinstance(v, float)}
    return out


def growth(series, year):
    a, b = series.get(GROWTH_START), series.get(year)
    if not a or not b:
        return None
    g = b / a - 1
    return round(g, 4) if abs(g) <= 0.25 else None


# ------------------------------------------------------------------------------------------------ the world
def build_world(radius):
    ste = {f["properties"]["state_code_2021"]: f for f in features("boundaries/ste_2021.geojson") if f["geometry"]}
    window = shapely.box(*MAIN)
    codes = sorted(STATES)
    state_ll = [shape(ste[c]["geometry"]).buffer(0).intersection(window) for c in codes]
    # Jervis Bay Territory (code 9) sits inside the NSW coast: its land is sampled as New South Wales (it is off the
    # map as a territory, like Christmas Island, but leaving a hole in the coast would draw sea there).
    jbt = shape(ste["9"]["geometry"]).buffer(0).intersection(shapely.box(150.5, -35.3, 150.9, -35.0))
    state_ll[codes.index("1")] = state_ll[codes.index("1")].union(jbt)
    state_shapes = [project(s) for s in state_ll]
    lgas = [f for f in features("boundaries/lga_2025.geojson")
            if f["geometry"] and f["properties"]["STATE_CODE_2021"] in STATES]
    lga_ll = [shape(f["geometry"]).buffer(0) for f in lgas]
    lga_shapes = [project(s) for s in lga_ll]
    west, south, east, north = np.asarray(shapely.total_bounds(state_shapes)) / 1000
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
    sampled_lgas = classify_points(lga_shapes, xs, ys)
    neighbours = [project(shape(f["geometry"])) for f in features("natural_earth/admin_0_countries.json")
                  if f["properties"]["ADM0_A3"] in NEIGHBOURS]
    bbox = shapely.box(*BBOX)
    lakes = []
    for name in ("natural_earth/lakes.json", "natural_earth/lakes_australia.json"):
        for f in features(name):
            g = shape(f["geometry"])
            # Permanent lakes and reservoirs only: the salt lakes (Natural Earth "Alkaline Lake", "Lake
            # (Intermittent)") are dry most years and stay land, drawn by the land-cover map.
            if f["properties"].get("featurecla") in ("Lake", "Reservoir") and g.intersects(bbox):
                lakes.append(project(g))
    foreign = classify_points(neighbours, xs, ys) >= 0
    lake = classify_points(lakes, xs, ys) >= 0
    kinds = np.where(sampled_states >= 0, sampled_states, np.where(foreign, -2, -1))
    kinds[lake & (sampled_states >= 0)] = -3
    elevation = sample_elevation(grid, xy)

    # Land cover: a 4 km lattice inside every hex.
    lattice = np.asarray(hex_lattice(radius, COVER_STEP))
    lx, ly = xy.unshift((cx[:, None] + lattice[:, 0]).ravel(), (cy[:, None] + lattice[:, 1]).ravel())
    llon, llat = FROM_MAP.transform(lx, ly)
    cover_all = sample_cover(np.asarray(llon), np.asarray(llat)).reshape(grid.size, len(lattice))

    metrics = defaultdict(list)
    owners, county = [], []
    pct = {k: [] for k in ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")}
    lga_state = [codes.index(f["properties"]["STATE_CODE_2021"]) for f in lgas]
    for i, points in enumerate(kinds.reshape(-1, 7)):
        votes = Counter(points.tolist())
        land = sum(n for k, n in votes.items() if k >= 0 or k == -2)
        owner = plurality([k for k in points if k >= 0 or k == -2]) if land >= 4 or points[0] >= 0 else -1
        owners.append(int(owner))
        dd = sampled_lgas[i * 7:i * 7 + 7]
        valid = [int(j) for j in dd if j >= 0 and owner >= 0 and lga_state[j] == owner]
        if not valid and owner >= 0:  # a coastal hex whose samples miss the generalised LGA edge: nearest LGA
            valid = [int(j) for j in dd if j >= 0] or []
        county.append(plurality(valid) if valid else -1)
        samples = elevation[i]
        if owner != -1:
            values = [v for v in samples if v >= -100] or list(samples)
            height_m = statistics.mean(values) if values else 0
            relief = classify_relief(max(height_m, 0), statistics.pstdev(values) if len(values) > 1 else 0)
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
        cover = [int(v) for v in cover_all[i] if 0 < v < 12] if owner >= 0 else []
        group = Counter(cover)
        dev = group[9] / len(cover) if cover else 0
        if cover and dev >= 0.3:
            metrics["cover"].append(9)
        else:
            metrics["cover"].append(plurality([v for v in cover if v != 9] or cover) if cover else 0)
        for key, amount in zip(pct, [group[2], group[7], 0, group[4], 0, group[8], group[9]]):
            pct[key].append(round(100 * amount / len(cover)) if cover else 0)
    water = metrics["water"]
    for i in range(grid.size):
        if water[i] == OCEAN:
            near_land = any(water[j] == LAND for j in grid.neighbours(i))
            water[i] = COAST if near_land or metrics["elev"][i] > COAST_DEPTH_M else OCEAN

    rivers = []
    for name in ("natural_earth/rivers_lake_centerlines.json", "natural_earth/rivers_australia.json"):
        for f in features(name):
            geom = f["geometry"]
            if not geom:
                continue
            parts = [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]
            for line in parts:
                if not any(BBOX[0] <= x <= BBOX[2] and BBOX[1] <= y <= BBOX[3] for x, y, *_ in line):
                    continue
                px, py = xy(*zip(*(p[:2] for p in line)))
                for piece in clip_polyline(list(zip(px.tolist(), py.tolist())), width, height):
                    rank = f["properties"].get("scalerank")
                    rivers.append({"name": f["properties"].get("name"), "rank": int(rank) if rank is not None else 9,
                                   "pts": [round(v, 1) for point in piece for v in point]})
    return dict(grid=grid, xy=xy, width=width, height=height, owners=owners, county=county, metrics=metrics, pct=pct,
                rivers=rivers, codes=codes, lgas=lgas, lga_shapes=lga_shapes, lga_ll=lga_ll, centres=(cx, cy),
                samples=(xs, ys), state_shapes=state_shapes)


def tables():
    cover_table = [{"id": 0, "key": "none", "name": "No cover sample"}] + [
        {"id": i, "key": key, "name": COVER_NAMES.get(i, name), "color": color,
         "rule": "Dominant among the hex's Sentinel-2 land-cover samples (a 4 km lattice); urban when built-up land is "
                 "30% or more."}
        for i, key, name, color, _, _ in COVER if i not in (1, 3, 5, 6)
    ]
    water_table = [dict(t, rule=rule) for t, rule in zip(WATER_TABLE, (
        "ABS state and territory boundaries or Natural Earth land, sampled seven times per hex.",
        "Sea averaging more than 200 m deep and not beside land.",
        "Sea beside land, or averaging up to 200 m deep.",
        "Permanent lakes and reservoirs from Natural Earth (Lake Argyle, Lake Gordon and Pedder, Hume); the salt lakes "
        "are dry most years and stay land.",
    ))]
    return {"water": water_table, "relief": RELIEF_TABLE, "cover": cover_table}


# ------------------------------------------------------------------------------------------------ cities
def city_sites(w, econ, sua_pop, year):
    """Cities: every Significant Urban Area with CITY_FLOOR+ residents in the latest ERP, its banner at a Natural Earth
    settlement named in its title (within NEAR_KM), else the largest one inside it, else a point inside it."""
    grid, xy, owners = w["grid"], w["xy"], w["owners"]
    suas = {f["properties"]["sua_code_2021"]: f for f in features("boundaries/sua_2021.geojson") if f["geometry"]}
    places = [(f["properties"], f["geometry"]["coordinates"]) for f in features("natural_earth/populated_places.json")
              if f["properties"].get("ADM0_A3") == "AUS"]
    xs, ys = w["samples"]
    cx, cy = w["centres"]
    lga_codes = [f["properties"]["LGA_CODE_2025"] for f in w["lgas"]]
    lga_tree = shapely.STRtree(w["lga_shapes"])
    mostly = w.setdefault("lga_city", {})
    out = []
    for code, f in suas.items():
        if code.endswith("000") or code not in sua_pop:
            continue
        series = sua_pop[code]
        if (series.get(year) or 0) < CITY_FLOOR:
            continue
        full = f["properties"]["sua_name_2021"]
        parts = [p.strip() for p in full.split(" - ")]
        area_ll = shape(f["geometry"]).buffer(0)
        area = project(area_ll)
        near = area.buffer(NEAR_KM * 1000)
        named = [(p, c) for p, c in places if name_key(p["NAME"]) in {name_key(x) for x in parts}
                 and near.contains(project(shapely.Point(c)))]
        inside = [(p, c) for p, c in places if area.contains(project(shapely.Point(c)))]
        pick = (named or inside)
        if pick:
            p, c = max(pick, key=lambda t: t[0].get("POP_MAX") or 0)
            x, y = (float(v) for v in xy(*c[:2]))
        else:
            pt = area_ll.representative_point()
            x, y = (float(v) for v in xy(pt.x, pt.y))
        state = STATES[code[0]][0]
        hits = shapely.contains_xy(area, xs, ys).reshape(-1, 7)
        footprint = [int(i) for i in np.flatnonzero(hits[:, 0] | (hits.sum(axis=1) >= 4)) if owners[i] >= 0]
        # LGAs the city overlaps (`lgas`, for reference only: a city does not nest in LGAs, so it has no `counties`
        # list and nothing is summed over them): 10%+ of the city or of the LGA.
        members = []
        for j in lga_tree.query(area, predicate="intersects"):
            share = area.intersection(w["lga_shapes"][j]).area
            if share >= 0.1 * area.area or share >= 0.1 * w["lga_shapes"][j].area:
                members.append(lga_codes[j])
            if share >= 0.5 * w["lga_shapes"][j].area:  # counties.json `cbsa`: the LGA lies mostly in this city
                mostly[lga_codes[j]] = f"au-{code}"
        fields = econ.city_fields(code)
        out.append(dict(
            id=f"au-{code}", name=parts[0], full=f"{full} · Significant Urban Area", states=[state],
            metro=series[year] >= 100_000, capital=code == CAPITAL_SUA, x=round(x, 1), y=round(y, 1),
            cell=grid.cell_at(x, y), footprint=footprint, population=series[year], growth=growth(series, year),
            growth_years=[GROWTH_START, year], land_km2=round(area.area / 1e6, 1),
            density=round(series[year] / (area.area / 1e6), 1),
            pop_series={str(y): series.get(y) for y in range(GROWTH_START, year + 1)},
            lgas=sorted(members), sua=code, **fields))
    out.sort(key=lambda c: (-c["population"], c["id"]))
    # Banner cells as in the U.S. and Canadian editions: on the city's own land, one city per cell where possible
    # (bigger cities choose first, up to 2 rings away). The city keeps its true position.
    index = {STATES[c][0]: i for i, c in enumerate(w["codes"])}
    taken, moved, shared = set(), [], []
    for c in out:
        state = index[c["states"][0]]
        cell = c["cell"]
        if cell < 0 or owners[cell] < 0:
            cell = nearest_land(grid, owners, max(cell, 0), c["x"], c["y"], state)
        if cell in taken:
            alt = free_cell(grid, owners, taken, cell, c["x"], c["y"], state)
            if alt is None:
                shared.append(c["name"])
            else:
                cell = alt
                moved.append(c["name"])
        taken.add(cell)
        c["cell"] = int(cell)
        c["footprint"] = sorted(set(c["footprint"]) | {int(cell)})
    print(f"    {len(out)} cities; {len(moved)} nudged to a free hex, {len(shared)} share a hex {shared}")
    return out


# ------------------------------------------------------------------------------------------------ provenance
def download_inputs(force=False):
    from .australia_inputs import download_inputs as fetch_all
    fetch_all(force)


def record_provenance(used=None):
    """sources.json from the download manifest, as pipeline/malaysia.py does."""
    catalog, manifest = [], read_manifest(SOURCE_ID)
    for key, (info, files) in INPUTS.items():
        if used is not None and key not in used:
            continue
        provenance = []
        for name, url in files.items():
            entry = manifest.get(name) or {}
            provenance.append({"file": name, "url": entry.get("url", url), "retrieved": entry.get("retrieved"),
                               "sha256": entry.get("sha256"), "bytes": entry.get("bytes")})
        catalog.append(dict(info, files=provenance))
    return catalog


def build(radius):
    from . import australia_cityview as cityview
    from . import australia_layers as layers
    from . import australia_lenses as lenses
    from . import australia_resources as resources

    OUT.mkdir(parents=True, exist_ok=True)
    w = build_world(radius)
    grid, owners, county = w["grid"], w["owners"], w["county"]
    pop, year = erp_lga()
    sua_pop = erp_sua()
    econ = economy.Economy()
    codes = w["codes"]
    states = [{"abbr": STATES[c][0], "name": STATES[c][1], "code": c} for c in codes]
    counties = [{"geoid": f["properties"]["LGA_CODE_2025"], "name": f["properties"]["LGA_NAME_2025"],
                 "state": STATES[f["properties"]["STATE_CODE_2021"]][0]} for f in w["lgas"]]
    missing = [c["geoid"] for c in counties if c["geoid"] not in pop]
    if missing:
        raise ValueError(f"no ERP for LGAs {missing}")

    # States: ERP state rows (they include each state's non-spatial LGAs); Australia: the AUS row (incl. Other
    # Territories). Shares of census counts divide by census_population.
    state_data = []
    for s in states:
        series = pop["STE:" + s["code"]]
        row = {**s, "population": series[year], "growth": growth(series, year), "growth_years": [GROWTH_START, year],
               "pop_series": {str(y): series.get(y) for y in range(GROWTH_START, year + 1)},
               **econ.state_fields(s["code"])}
        row["land_km2"] = round(sum(shape_area for shape_area in [
            sum(f["properties"]["AREA_ALBERS_SQKM"] or 0 for f in w["lgas"] if f["properties"]["STATE_CODE_2021"] == s["code"])]), 1)
        row["density"] = round(row["population"] / row["land_km2"], 2)
        state_data.append(row)
    nat_series = pop["AUS"]
    nation_row = {"population": nat_series[year], "growth": growth(nat_series, year), "growth_years": [GROWTH_START, year],
                  "pop_series": {str(y): nat_series.get(y) for y in range(GROWTH_START, year + 1)},
                  **econ.nation_fields()}
    nation_row["land_km2"] = round(sum(s["land_km2"] for s in state_data), 1)
    nation_row["density"] = round(nation_row["population"] / nation_row["land_km2"], 2)

    places = city_sites(w, econ, sua_pop, year)
    economy.add_ranks(state_data, places)

    res = resources.resources_doc(w, states, counties, places)
    resources.state_fields(state_data, states, owners, w["pct"], w["metrics"]["cover"], res)
    write("resources", res)
    lga_rows = lenses.lga_table(w, counties, pop, year, econ)
    layer_docs = layers.write_layers(write, w, states, counties, places, state_data, nation_row, lga_rows, econ)
    lenses.write_lenses(write, w, counties, lga_rows, year, layer_docs)
    lenses.write_counties(write, w, counties, lga_rows, places, year,
                          (layer_docs.get("disasters") or {}).get("lga_counts"))
    cityview.write_city_view(write, w, places, nation_row, econ)

    metrics = w["metrics"]
    write("world", dict(version=2, grid=grid.to_dict(), width=round(w["width"], 1), height=round(w["height"], 1),
                        margin=MARGIN, owner=owners, county=county, **metrics, pct=w["pct"],
                        states=[{"abbr": s["abbr"], "name": s["name"], "code": s["code"]} for s in states],
                        counties=counties, rivers=w["rivers"], tables=tables()))
    write("states", state_data)
    write("cities", places)
    write("nation", {
        "country": "Australia", "year": year, "vintage": f"ABS ERP 30 June {year}; 2021 Census",
        "population_vintage": f"ABS Estimated Resident Population, 30 June {year} (Regional population, 2024-25)",
        "nation": nation_row, "yields": economy.YIELDS, **econ.nation_meta()})
    # The Almanac cites only what this build reads (the Time Series Profile and merchandise trade files are fetched
    # but not used yet: docs/AUSTRALIA_NEEDS.md).
    INPUTS["dewr_salm"][0]["used_for"] = ["Unemployment rate of LGAs (lens and Explorer)"]
    INPUTS["nema_drfa"][0]["vintage"] = "Events from September 2017 to 11 August 2026"
    INPUTS["census_wpp"][0]["used_for"] = ["City View districts (jobs at place of work by ANZSIC subdivision)",
                                           "City View occupation row (ANZSCO sub-major groups, where people work)"]
    write("sources", record_provenance(used=set(INPUTS) - {"census_tsp", "abs_merch_trade"}))
    land = sum(1 for o in owners if o >= 0)
    per_state = Counter(states[o]["abbr"] for o in owners if o >= 0)
    print(f"Australia: {len(states)} states and territories, {len(counties)} LGAs, {len(places)} cities, "
          f"{grid.size} hexes ({grid.cols}×{grid.rows}), {land} land hexes {dict(per_state)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--radius", type=float, default=RADIUS, help="Hex radius in km")
    parser.add_argument("--offline", action="store_true", help="Use only cached files (the cloud build)")
    parser.add_argument("--force", action="store_true", help="Refresh the cached publisher files")
    args = parser.parse_args()
    fetch.OFFLINE = args.offline
    if not args.offline:
        download_inputs(args.force)
    build(args.radius)


if __name__ == "__main__":
    main()
