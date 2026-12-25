"""Build the Israel edition (web/data/il/) from the cached public data in data/raw/israel/.

The hex world (districts, local authorities, relief, water, land cover, rivers) is built here, its people in
pipeline/israel_people.py, wages, employment and GDP in pipeline/israel_economy.py, and roads, rail, ports, airports and
power stations in pipeline/israel_layers.py. docs/ISRAEL.md describes the edition.

Coverage follows Israel's Central Bureau of Statistics (CBS): Israel with East Jerusalem and the Golan, and the Israeli
localities in the West Bank as a region of their own. Gaza and the rest of the West Bank are neighbouring land without
data. Every input is declared in pipeline/israel_inputs.py and cached; nothing is downloaded here.

    uv run --group build python -m pipeline.israel
"""

from __future__ import annotations

import json
import math
import statistics
import struct
from collections import Counter, defaultdict

import duckdb
import numpy as np
import shapely
from PIL import Image
from pyproj import Transformer
from shapely.geometry import shape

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
    URBAN_MIN_PCT,
    WATER_TABLE,
    classify_relief,
    clip_polyline,
    is_valley_floor,
)
from .core.fetch import read_manifest
from .core.hexgrid import SQRT3, HexGrid
from .core.paths import WEB
from .core.store import atomic_write_text
from .israel_inputs import BBOX, INPUTS, SOURCE_DIR
from .israel_locale import write_names
from .israel_layers import Osm, Places, armistice_line, energy, infrastructure_doc, resources_doc
from .israel_people import documents
from .israel_tables import MERGED, areas_by_district, localities

OUT = WEB / "data" / "il"
RADIUS = 2  # km
MARGIN = 60  # km of sea or neighbouring land around the country
LAT_0, LON_0 = 31.4, 35.0
PROJ = f"+proj=laea +lat_0={LAT_0} +lon_0={LON_0} +datum=WGS84 +units=m"
TO_MAP = Transformer.from_crs(4326, PROJ, always_xy=True)
FROM_MAP = Transformer.from_crs(PROJ, 4326, always_xy=True)
ITM_TO_MAP = Transformer.from_crs(2039, PROJ, always_xy=True)  # Israeli Transverse Mercator, CBS's grid
CITY_MIN = 20_000  # residents: a locality this large gets a banner, wherever it is
# Residents from which a locality of the scattered region holds the hex it stands in, however little of it it covers.
# At 5,000 the map shows about 70% of the region's residents, at 20,000 only 48%.
SCATTERED_MIN = 5_000
# Except Qiryat Arba: its hex is also the centre of Hebron, whose residents CBS does not count. The hex stays without
# data, and Qiryat Arba counts in the region's total only.
NO_HEX = {3611}

# CBS district code -> (abbreviation, name, ISO 3166-2:IL). ISO has no code for the seventh, CBS's own category.
DISTRICTS = {
    "1": ("JER", "Jerusalem", "IL-JM"), "2": ("NOR", "Northern", "IL-Z"), "3": ("HAI", "Haifa", "IL-HA"),
    "4": ("CEN", "Central", "IL-M"), "5": ("TLV", "Tel Aviv", "IL-TA"), "6": ("SOU", "Southern", "IL-D"),
    "7": ("JSA", "Judea and Samaria Area", None),
}
CODES = sorted(DISTRICTS)
SCATTERED = CODES.index("7")  # localities inside land without data: a hex needs most of its samples in them
MOST = 4  # of the 7 samples of a hex
COUNCIL_LAND = range(5500, 5600)  # 5500 + a regional council's number: its land outside its localities
# Authorities without an English name in CBS's files: the regional councils in the West Bank, two in the Negev, and two
# industrial councils without residents (Hebrew names: Migdal Tefen, Ne'ot Hovav).
AUTHORITY_NAMES = {"1722": "Migdal Tefen", "1770": "Ne'ot Hovav", "5568": "Newe Midbar", "5569": "Al-Kasom",
                   "5572": "Shomron", "5573": "Mate Binyamin", "5574": "Megillot Yam HaMelah",
                   "5575": "Arvot HaYarden", "5576": "Gush Ezyon", "5578": "Har Hevron"}
NEIGHBOURS = ("EGY", "JOR", "LBN", "PSX", "SAU", "SYR", "ISR")  # ISR: slivers outside CBS's polygons are land

# Esri land-cover colours (from the service's legend) -> world.json cover ids. 12 marks water, 0 no data. "Rangeland"
# is one class for grass and scrub; here most of it is Negev steppe and Mediterranean scrub, so it is scrub & desert.
PALETTE = {
    (26, 91, 171): 12, (53, 130, 33): 2, (135, 209, 158): 8, (255, 219, 92): 7, (237, 2, 42): 9,
    (237, 233, 228): 10, (242, 250, 255): 11, (239, 207, 168): 4,
}
WATER = 12
USED_SOURCES = ("cbs_stat_areas", "cbs_localities", "cbs_authorities", "cbs_census", "cbs_abstract", "etopo2022",
                "esri_cover", "natural_earth", "osm", "cbs_lfs", "cbs_jobs", "nii_wages", "cbs_socioeconomic", "cbs_rents", "cbs_transport",
                "ports_yearbook", "ourairports", "electricity_authority", "iec_report", "noga_plan", "station_owners")
ABSTRACT_USED = {f"abstract/{n}.xlsx" for n in ("st01_01_areas", "st02_12_population", "st02_16_density", "st24_03_electricity",
                                              "st11_02_gdp", "st11_03_gdp_industry")}
PCT_COVER = {"forest": 2, "crop": 7, "pasture": 6, "grass": 5, "shrub": 4, "wetland": 8, "developed": 9}


def write(name, data):
    atomic_write_text(OUT / f"{name}.json", json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))


# ------------------------------------------------------------------------------------------------ boundaries
def _arc(a, b, c, step=math.radians(5)):
    """Points along the circle through a, b, c, from a (left out) to c."""
    (ax, ay), (bx, by), (cx, cy) = a, b, c
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [b, c]
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ox = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    oy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    start, mid, end = (math.atan2(y - oy, x - ox) for x, y in (a, b, c))
    turn = (end - start) % math.tau
    if (mid - start) % math.tau > turn:
        turn -= math.tau
    n, r = max(2, math.ceil(abs(turn) / step)), math.hypot(ax - ox, ay - oy)
    return [(ox + r * math.cos(start + turn * k / n), oy + r * math.sin(start + turn * k / n)) for k in range(1, n)] + [c]


def curved_polygons(wkb):
    """A MultiSurface whose rings may contain arcs, which shapely cannot read, with every arc drawn as short lines."""
    at = 0

    def take(fmt):
        nonlocal at
        values = struct.unpack_from("<" + fmt, wkb, at)
        at += struct.calcsize("<" + fmt)
        return values

    def points():
        (n,) = take("I")
        flat = take(f"{2 * n}d")
        return list(zip(flat[::2], flat[1::2]))

    def geometry():
        order, kind = take("BI")
        if order != 1:
            raise ValueError("big-endian WKB")
        if kind == 2:  # LineString
            return points()
        if kind == 8:  # CircularString
            p = points()
            return p[:1] + [q for k in range(0, len(p) - 2, 2) for q in _arc(*p[k:k + 3])]
        (n,) = take("I")
        if kind == 9:  # CompoundCurve
            parts = [geometry() for _ in range(n)]
            return parts[0] + [q for part in parts[1:] for q in part[1:]]
        if kind == 3:  # Polygon: bare rings
            rings = [points() for _ in range(n)]
        elif kind in (10, 11, 12):  # CurvePolygon, MultiCurve, MultiSurface
            rings = [geometry() for _ in range(n)]
        else:
            raise ValueError(f"WKB geometry type {kind}")
        return shapely.MultiPolygon(rings) if kind == 12 else shapely.Polygon(rings[0], rings[1:])

    result = geometry()
    if at != len(wkb):
        raise ValueError("WKB was not read to its end")
    return result


def statistical_areas():
    """[(locality code, English name, polygon in map metres)] of CBS's 3,187 statistical areas."""
    path = SOURCE_DIR / "boundaries" / "statistical_areas_2011.gdb.zip"
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial")
    rows = con.execute(
        "SELECT SEMEL_YISHUV, SHEM_YISHUV_ENGLISH, Shape_Area, Shape FROM st_read(?, keep_wkb = true) ORDER BY OBJECTID",
        [f"/vsizip/{path.as_posix()}/statisticalareas_2020_demography.gdb"]).fetchall()
    out = []
    for code, name, area, wkb in rows:
        wkb = bytes(wkb)
        geom = curved_polygons(wkb) if struct.unpack_from("<I", wkb, 1)[0] == 12 else shapely.from_wkb(wkb)
        if abs(geom.area - area) > max(1, area * 0.001):
            raise ValueError(f"locality {code}: polygon of {geom.area:.0f} m2, CBS says {area:.0f}")
        geom = shapely.transform(geom, lambda c: np.column_stack(ITM_TO_MAP.transform(c[:, 0], c[:, 1])))
        out.append((int(code), name, shapely.make_valid(geom)))
    return out


def assign(areas, towns):
    """(district index, authority code or None) of every statistical area.

    A locality has both in the localities file. A regional council's own land takes the district of most of its
    localities. Land without jurisdiction, and the nuclear research centre's polygon, which has no row in the file, take
    the district they share the longest border with, and no authority."""
    votes = defaultdict(Counter)
    for t in towns.values():
        votes[t["authority"]][t["district"]] += 1
    out = []
    for code, _, _ in areas:
        code = MERGED.get(code, code)
        if code in towns:
            out.append((CODES.index(towns[code]["district"]), towns[code]["authority"]))
        elif code in COUNCIL_LAND:
            out.append((CODES.index(votes[str(code)].most_common(1)[0][0]), str(code)))
        else:
            out.append(None)
    shapes = [g for _, _, g in areas]
    tree = shapely.STRtree(shapes)
    for i in [i for i, a in enumerate(out) if a is None]:
        border = Counter()
        near = shapes[i].buffer(20)
        for j in tree.query(near, predicate="intersects"):
            if j != i and out[j] is not None and out[j][1] is not None:
                border[out[j][0]] += near.intersection(shapes[j]).area
        if not border:
            raise ValueError(f"area {areas[i][0]} touches no district")
        out[i] = (border.most_common(1)[0][0], None)
    return out


# ------------------------------------------------------------------------------------------- relief and cover
class MapProjection:
    """lon/lat -> map km (origin top-left, y down), as the other editions."""

    def __init__(self, west, north):
        self.west, self.north = west, north

    def __call__(self, lon, lat):
        x, y = TO_MAP.transform(lon, lat)
        return (np.asarray(x) - self.west) / 1000, (self.north - np.asarray(y)) / 1000

    def unshift(self, x, y):
        return self.west + np.asarray(x) * 1000, self.north - np.asarray(y) * 1000


def cells_at(grid, x, y):
    """HexGrid.cell_at for arrays."""
    cx, cz = (SQRT3 / 3 * x - y / 3) / grid.radius, (2 / 3 * y) / grid.radius
    cy = -cx - cz
    rx, ry, rz = (np.floor(v + 0.5) for v in (cx, cy, cz))
    dx, dy, dz = abs(rx - cx), abs(ry - cy), abs(rz - cz)
    fix_x = (dx > dy) & (dx > dz)
    fix_z = ~fix_x & (dy <= dz)
    rx, rz = np.where(fix_x, -ry - rz, rx).astype(int), np.where(fix_z, -rx - ry, rz).astype(int)
    col = rx + (rz - (rz & 1)) // 2
    inside = (col >= 0) & (col < grid.cols) & (rz >= 0) & (rz < grid.rows)
    return np.where(inside, rz * grid.cols + col, -1)


def classify_points(geometries, xs, ys):
    """The first geometry each point is in, or -1."""
    result = np.full(len(xs), -1)
    # The tree holds the points: shapely prepares the shapes it queries with, which is many times faster here.
    geom, point = shapely.STRtree(shapely.points(xs, ys)).query(geometries, predicate="intersects")
    order = np.lexsort((-geom, point))
    result[point[order]] = geom[order]
    return result


def read_cover():
    """Cover ids of the land-cover image, rows north to south over BBOX."""
    with Image.open(SOURCE_DIR / "landcover" / "landcover_2025.png") as image:
        pixels = np.asarray(image.convert("RGB"))
    encoded = np.zeros(pixels.shape[:2], dtype=np.int8)
    for rgb, cover in PALETTE.items():
        encoded[(pixels == rgb).all(axis=2)] = cover
    return encoded


def cover_at(cover, lon, lat):
    west, south, east, north = BBOX
    cols = np.floor((lon - west) * cover.shape[1] / (east - west)).astype(int)
    rows = np.floor((north - lat) * cover.shape[0] / (north - south)).astype(int)
    valid = (cols >= 0) & (cols < cover.shape[1]) & (rows >= 0) & (rows < cover.shape[0])
    out = np.zeros(len(lon), dtype=np.int8)
    out[valid] = cover[rows[valid], cols[valid]]
    return out


def cover_counts(cover, grid, xy):
    """[cell][cover id] = pixels, from every pixel of the image (about 140 m)."""
    west, south, east, north = BBOX
    lon = west + (np.arange(cover.shape[1]) + 0.5) * (east - west) / cover.shape[1]
    counts = np.zeros((grid.size, WATER + 1), dtype=int)
    for r in range(0, cover.shape[0], 200):
        block = cover[r:r + 200]
        lat = north - (np.arange(r, r + len(block)) + 0.5) * (north - south) / cover.shape[0]
        lons, lats = np.meshgrid(lon, lat)
        cells = cells_at(grid, *xy(lons.ravel(), lats.ravel()))
        ok = cells >= 0
        np.add.at(counts, (cells[ok], block.ravel()[ok]), 1)
    return counts


def read_relief():
    """(lon[], lat[], metres[]) of every ETOPO 2022 point in the two OPeNDAP ASCII files."""
    lons, lats, zs = [], [], []
    for name in ("etopo15s_south", "etopo15s_north"):
        rows, lines = [], (SOURCE_DIR / "relief" / f"{name}.ascii").read_text(encoding="ascii").splitlines()
        for i, line in enumerate(lines):
            if line.startswith("["):
                rows.append(np.array(line.split(",")[1:], dtype=np.float32))
            elif line.startswith("z.lat["):
                lat = np.array(lines[i + 1].split(","), dtype=float)
            elif line.startswith("z.lon["):
                lon = np.array(lines[i + 1].split(","), dtype=float)
        x, y = np.meshgrid(lon, lat)
        lons.append(x.ravel())
        lats.append(y.ravel())
        zs.append(np.vstack(rows).ravel())
    return np.concatenate(lons), np.concatenate(lats), np.concatenate(zs)


def by_cell(cells, values):
    out = defaultdict(list)
    for cell, value in zip(cells.tolist(), values.tolist()):
        if cell >= 0:
            out[cell].append(value)
    return out


def features(layer):
    return json.loads((SOURCE_DIR / "ne" / f"{layer}.json").read_text(encoding="utf8"))["features"]


def project(geometry):
    return shapely.transform(geometry, lambda c: np.column_stack(TO_MAP.transform(c[:, 0], c[:, 1])))


# ----------------------------------------------------------------------------------------------------- build
def hex_kinds(kinds):
    """(owner, votes) of a hex from its seven samples: >= 0 a district, -1 sea, -2 land without data, -3 inland water.

    The centre is the first sample and wins a tie. A locality of the scattered region holds a hex only with most of its
    samples: a hex is not drawn as one because it touches a small place. build() adds the hexes of its larger ones."""
    votes = Counter(kinds)
    land = [k for k in kinds if k >= 0 or k == -2]
    if len(land) < MOST and kinds[0] not in land:
        return -1, votes
    owner = Counter(land).most_common(1)[0][0]
    if owner == SCATTERED and votes[owner] < MOST:
        owner = -2
    return owner, votes


def build():
    towns = localities()
    areas = statistical_areas()
    owned = assign(areas, towns)
    shapes = [g for _, _, g in areas]
    west, south, east, north = np.asarray(shapely.total_bounds(shapes)) / 1000
    xy = MapProjection((west - MARGIN) * 1000, (north + MARGIN) * 1000)
    width, height = east - west + 2 * MARGIN, north - south + 2 * MARGIN
    grid = HexGrid.covering(width, height, RADIUS)
    cx, cy = np.asarray([grid.center(*grid.col_row(i)) for i in range(grid.size)]).T
    bearings = np.radians(np.arange(6) * 60 - 30)
    xs, ys = xy.unshift((cx[:, None] + np.r_[0, np.cos(bearings) * RADIUS * 0.6]).ravel(),
                        (cy[:, None] + np.r_[0, np.sin(bearings) * RADIUS * 0.6]).ravel())
    lon, lat = (np.asarray(v) for v in FROM_MAP.transform(xs, ys))

    print(f"Sampling {grid.size} hexes at {RADIUS} km…", flush=True)
    window = shapely.box(BBOX[0] - 1, BBOX[1] - 1, BBOX[2] + 1, BBOX[3] + 1)  # whole countries would be slow to search
    foreign_shapes = [project(shape(f["geometry"]).intersection(window)) for f in features("admin_0_countries")
                      if f["properties"]["ADM0_A3"] in NEIGHBOURS]
    cover_image = read_cover()
    sampled = classify_points(shapes, xs, ys)
    kinds = np.where(sampled >= 0, np.asarray([d for d, _ in owned])[sampled],
                     np.where(classify_points(foreign_shapes, xs, ys) >= 0, -2, -1))
    kinds[(kinds != -1) & (cover_at(cover_image, lon, lat) == WATER)] = -3
    kinds = kinds.reshape(-1, 7)
    counts = cover_counts(cover_image, grid, xy)

    # Heights of land come from the points on land, whatever their height: the Dead Sea's shore is 430 m below the sea.
    rlon, rlat, rz = read_relief()
    rx, ry = TO_MAP.transform(rlon, rlat)
    on_land = ((classify_points(shapes, rx, ry) >= 0) | (classify_points(foreign_shapes, rx, ry) >= 0)) & (
        cover_at(cover_image, rlon, rlat) != WATER)
    rcell = cells_at(grid, *xy(rlon, rlat))
    everywhere, land_heights = by_cell(rcell, rz), by_cell(rcell[on_land], rz[on_land])

    owners, votes = map(list, zip(*(hex_kinds(row.tolist()) for row in kinds)))

    def position(town):
        x, y = ITM_TO_MAP.transform(*town["itm"])
        return (x - xy.west) / 1000, (xy.north - y) / 1000

    big = {code: t for code, t in towns.items() if (t["population"] or 0) >= CITY_MIN}
    anchored = {}  # cell -> authority
    for code, t in towns.items():
        if code in NO_HEX or t["district"] != CODES[SCATTERED] or (t["population"] or 0) < SCATTERED_MIN:
            continue
        cell = grid.cell_at(*position(t))
        if owners[cell] == -2:  # never a hex of another district
            owners[cell] = SCATTERED
            anchored[cell] = t["authority"]

    names = {str(code): name for code, name, _ in areas}
    names.update({t["authority"]: t["name"] for code, t in towns.items() if t["authority"] == str(code)}, **AUTHORITY_NAMES)
    used = sorted({a for _, a in owned if a}, key=int)
    division_state = {}
    for a in used:
        division_state[a] = Counter(d for d, b in owned if b == a).most_common(1)[0][0]
    county = []
    for i, owner in enumerate(owners):
        inside = [owned[j][1] for j in sampled[i * 7:i * 7 + 7] if owner >= 0 and j >= 0 and owned[j][0] == owner]
        inside = [a for a in inside if a]
        if i in anchored:
            inside = [anchored[i]]
        county.append(used.index(Counter(inside).most_common(1)[0][0]) if inside else -1)

    metrics = {k: [] for k in ("elev", "elev_max", "relief", "water", "cover")}
    pct = {k: [] for k in PCT_COVER}
    for i, owner in enumerate(owners):
        if owner != -1:
            heights = land_heights.get(i) or everywhere.get(i, [])
            mean = statistics.mean(heights) if heights else 0
            relief = classify_relief(mean, statistics.pstdev(heights) if heights else 0)
            if relief in (HILLS, MOUNTAINS) and is_valley_floor(heights):
                relief -= 1
            metrics["elev"].append(round(mean))
            metrics["elev_max"].append(max(0, round(max(heights, default=0))))
            metrics["relief"].append(relief)
            metrics["water"].append(LAND)
        else:
            lake = votes[i][-3] > votes[i][-1]
            below = [v for v in everywhere.get(i, []) if v < 0]
            # A lake's height is its surface, which here can be below the sea: it is not a depth, so it stays 0.
            metrics["elev"].append(0 if lake or not below else round(statistics.mean(below)))
            metrics["elev_max"].append(0)
            metrics["relief"].append(0)
            metrics["water"].append(LAKE if lake else OCEAN)
        land = counts[i][1:WATER]
        total = int(land.sum()) if owner >= 0 else 0
        share = [0] + [round(100 * int(n) / total) if total else 0 for n in land]
        metrics["cover"].append(0 if not total else 9 if share[9] >= URBAN_MIN_PCT else int(land.argmax()) + 1)
        for key, cover in PCT_COVER.items():
            pct[key].append(share[cover])
    water, elev = metrics["water"], metrics["elev"]
    queue = [i for i in range(grid.size) if water[i] == OCEAN]
    while queue:  # water that touches the sea is sea: a harbour or a river mouth is not a lake
        for j in grid.neighbours(queue.pop()):
            if water[j] == LAKE:
                water[j] = OCEAN
                below = [v for v in everywhere.get(j, []) if v < 0]
                elev[j] = round(statistics.mean(below)) if below else 0
                queue.append(j)
    for i in range(grid.size):
        if water[i] == OCEAN and (elev[i] > COAST_DEPTH_M or any(water[j] == LAND for j in grid.neighbours(i))):
            water[i] = COAST

    rivers = []
    for f in features("rivers_lake_centerlines"):
        geom = f["geometry"]
        if geom is None or f["properties"].get("featurecla") == "Lake Centerline":
            continue
        for line in [geom["coordinates"]] if geom["type"] == "LineString" else geom["coordinates"]:
            if any(BBOX[0] <= p[0] <= BBOX[2] and BBOX[1] <= p[1] <= BBOX[3] for p in line):
                px, py = xy(*zip(*(p[:2] for p in line)))
                rivers += [{"name": f["properties"].get("name"), "rank": int(f["properties"]["scalerank"]),
                            "pts": [round(v, 1) for point in piece for v in point]}
                           for piece in clip_polyline(list(zip(px.tolist(), py.tolist())), width, height)]

    states = [{"abbr": a, "name": n, "code": c} for a, n, c in (DISTRICTS[d] for d in CODES)]
    counties = [{"geoid": a, "name": names[a], "state": states[division_state[a]]["name"]} for a in used]
    water_table = [dict(t, rule=rule) for t, rule in zip(WATER_TABLE, (
        "CBS statistical areas or Natural Earth land, sampled seven times per hex.",
        "Sea averaging more than 200 m deep and not beside land.",
        "Sea beside land, or averaging up to 200 m deep.",
        "Inland water on the land-cover map: the Sea of Galilee, the Dead Sea and its evaporation ponds. No depth is given.",
    ))]
    cover_table = [{"id": 0, "key": "none", "name": "No cover sample"}] + [
        {"id": i, "key": key, "name": "Forest" if i == 2 else name, "color": color,
         "rule": f"Built-up area covers at least {URBAN_MIN_PCT}% of the hex's land." if i == 9 else
         "Largest class among the hex's land pixels on the Sentinel-2 land-cover map."
         + (" The map has one class, rangeland, for scrub and grass." if i == 4 else "")}
        for i, key, name, color, _, _ in COVER if i not in (1, 3, 5, 6)]
    osm = Osm()
    world = dict(version=2, grid=grid.to_dict(), width=round(width, 1), height=round(height, 1), margin=MARGIN,
                 owner=owners, county=county, **metrics, pct=pct, states=states, counties=counties,
                 rivers=rivers, lines=armistice_line(osm, xy), tables={"water": water_table, "relief": RELIEF_TABLE, "cover": cover_table})
    write("world", world)
    people = documents(world, grid, towns, big, CITY_MIN, position, DISTRICTS)

    def area_at(lon, lat):
        j = classify_points(shapes, *(np.asarray([v]) for v in TO_MAP.transform(lon, lat)))[0]
        return owned[j] if j >= 0 else None

    places = Places(world, grid, xy, people["cities"], area_at)
    write("infrastructure", infrastructure_doc(osm, grid, xy, owners, places))
    spots = [(position(t), t["name"]) for t in towns.values() if t["itm"] and t["name"]]
    resources = resources_doc(osm, places, lambda x, y: min(spots, key=lambda s: math.dist(s[0], (x, y)))[1])
    write("resources", resources)
    for row in people["states"]:
        row["energy"] = energy(resources, row["abbr"])
    for name, content in people.items():
        write(name, content)
    write("sources", sources())
    near = {i["name"].partition(" near ")[2] for i in resources["items"]}  # "Solar field near Hamadya"
    write_names(counties, [t for t in towns.values() if t["name"] in near])
    write_projection(xy)

    published = areas_by_district()
    area = Counter()
    for (d, _), g in zip(owned, shapes):
        area[d] += g.area / 1e6
    print("District                 hexes    km2  polygons km2  CBS km2")
    for d, s in enumerate(states):
        n = owners.count(d)
        print(f"{s['name']:24} {n:5} {n * 1.5 * SQRT3 * RADIUS ** 2:6.0f} {area[d]:13.0f}  {published.get(CODES[d], '-')}")
    print(f"{grid.size} hexes ({grid.cols}x{grid.rows}), {sum(o >= 0 for o in owners)} with data, {owners.count(-2)} "
          f"neighbouring land; {len(anchored)} West Bank hexes held by the size of their locality; "
          f"{len(counties)} local authorities, {len(set(range(len(counties))) - set(county))} without a hex; {len(big)} localities of {CITY_MIN:,}+")


def sources():
    """sources.json: every source the build reads, with the address, date and SHA-256 of each file."""
    manifest = read_manifest("israel")
    keys = ("url", "retrieved", "sha256", "bytes")
    return [dict(INPUTS[key][0], files=[{"file": name, **{k: manifest[name].get(k) for k in keys}}
                                        for name in INPUTS[key][1] if key != "cbs_abstract" or name in ABSTRACT_USED])
            for key in USED_SOURCES]


def write_projection(xy):
    """Record in the manifest where the map lies; the rest of edition.json is written by hand."""
    edition = json.loads((OUT / "edition.json").read_text(encoding="utf8"))
    edition["projection"] = {"kind": "laea", "ellipsoid": "WGS84", "lat_0": LAT_0, "lon_0": LON_0,
                             "west_km": xy.west / 1000, "north_km": xy.north / 1000}
    atomic_write_text(OUT / "edition.json", json.dumps(edition, ensure_ascii=False, indent=2) + "\n")


def main():
    missing = [name for _, files in INPUTS.values() for name in files if not (SOURCE_DIR / name).exists()]
    if missing:
        raise SystemExit(f"missing raw files (download them with python -m pipeline.israel_inputs): {missing[:5]}")
    build()


if __name__ == "__main__":
    main()
