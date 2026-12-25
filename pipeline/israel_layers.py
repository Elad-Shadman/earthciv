"""Map layers of the Israel edition: infrastructure.json, resources.json (power stations) and the 1949 armistice line.
Called from pipeline/israel.py. Contracts: docs/DATA_CONTRACTS.md.

* Roads, rail and the armistice line: OpenStreetMap, the Geofabrik extract. A hex link needs data at both ends, so
  roads through the West Bank break between the localities. The gaps stay: the rules in the file explain them.
* Ports: cargo from CBS's table 18, containers from the ports yearbook, at OpenStreetMap's harbours.
* Airports: OurAirports' airports with scheduled flights. Only Ben Gurion has an official passenger table.
* Power stations: OpenStreetMap's positions. The capacities of the large ones come from the reports of their owners and
  of the grid operator (REPORTED), those of the rest from OpenStreetMap.

No military site is mapped. OurAirports and OpenStreetMap hold air bases: only airports with scheduled flights are read.
"""

from __future__ import annotations

import csv
import math
import re

import duckdb
import numpy as np
import pdfplumber
import shapely

from .israel_inputs import SOURCE_DIR
from .israel_tables import number, sheet

OSM = SOURCE_DIR / "osm" / "israel-and-palestine-261223.osm.pbf"
OSM_DATE = "OpenStreetMap, 23 December 2026"
ROAD_CLASSES = [{"id": "motorway", "name": "Motorway"}, {"id": "major", "name": "Trunk or primary road"}]
RAIL_TIERS = [{"id": "main", "name": "Main line"}, {"id": "branch", "name": "Branch line"}]
ROAD_CLASS = {"motorway": 0, "trunk": 1, "primary": 1}
STEP_KM = 0.5  # a line is sampled this often: well under a hex, so none is skipped
SITE_RINGS = 2
HUBS = {"L": "Large hub", "M": "Medium hub", "S": "Small hub", "N": "Airport with scheduled flights"}

# Columns of CBS's table 18, left to right -> (id, name, OpenStreetMap element that marks the harbour)
PORTS = (
    ("shipyards", "Israel Shipyards Port, Haifa", "Chemicals Terminal / Israel Shipyards"),
    ("eilat", "Port of Eilat", "Port of Eilat"),
    ("south", "Southport, Ashdod", "Southern Seaport"),
    ("ashdod", "Port of Ashdod", "נמל אשדוד"),
    ("bay", "Bayport, Haifa", "Hamifratz Seaport / Bayport Terminal"),
    ("haifa", "Port of Haifa", "Haifa Port"),
)
TEU_COLUMNS = ("total", "south", "ashdod", "bay", "haifa")  # the yearbook's table 2.1, left to right
PORT_YEAR = 2025

MIN_MW = 10
FUELS = {  # OpenStreetMap's first plant:source -> (type, name, colour, icon, emoji)
    "coal": ("coal_plant", "Coal power station", "#92999d", "r-coal_plant", "🏭"),
    "gas": ("gas_plant", "Gas power station", "#d08b5b", "r-gas_plant", "🔥"),
    "diesel": ("oil_plant", "Oil power station", "#b58467", "r-gas_plant", "🛢️"),
    "hydro": ("pumped_storage", "Pumped-storage station", "#3fa7d6", "r-pumped_storage", "💧"),
    "wind": ("wind", "Wind farm", "#72c5b2", "r-wind", "🌬️"),
    "solar": ("solar", "Solar power station", "#e1a64f", "r-solar", "☀️"),
}
FUEL_GAPS = {"Ruach Beresheet Wind Energy Project": "wind", "Emek Habacha Wind Project": "wind",
             "Eitan Gas Turbine power plant": "gas"}  # no source tag, but the name says it
CLOSED = {"Reading Power Station"}  # IEC's report of 2025 has stopped its production and leaves it out of its table

IEC, NOGA = "Israel Electric Corporation, 31 December 2025", "Noga, licensed capacity"
OPC, SHIKUN = "OPC Energy, 31 December 2025", "Shikun & Binui Energy, 30 September 2026"
OWNER = "the owner's website"
JETS = "with {} MW of emergency jet turbines"
# OpenStreetMap's name -> [(name shown, fuel, MW, source, remark)]. A station with coal and gas units becomes two items.
# The other stations keep OpenStreetMap's capacity.
REPORTED = {
    '"Orot Rabin" Power Plant': [
        ("Orot Rabin, coal units", "coal", 2605, IEC, JETS.format(15)),
        ("Orot Rabin, gas units 70 and 80", "gas", 1280, IEC, "unit 80 opened on 7 January 2026")],
    "Rutenberg Power Plant": [
        ("Rutenberg, units converted to gas", "gas", 1740, IEC, JETS.format(40)),
        ("Rutenberg, coal unit", "coal", 550, IEC, "being converted to gas")],
    "Gezer power plant": [("Gezer", "gas", 1336, IEC, None)],
    "Haifa Power Plant": [("Haifa Power Station", "gas", 828, IEC, None)],
    "Tzafit power plant": [("Tzafit", "gas", 580, IEC, None)],
    "Hagit Power plant": [("Hagit", "gas", 734 + 660, "Israel Electric Corporation and Shikun & Binui Energy",
                           "734 MW of the corporation and 660 MW of Hagit East, sold in 2022")],
    "Eilat Power Plant": [("Eilat Power Station", "gas", 92, IEC, None)],
    "Atarot Power Station": [("Atarot Power Station", "diesel", 68, IEC, None)],
    "Eitan Gas Turbine power plant": [("Eitan", "gas", 40, IEC, None)],
    "Har Tuv Gas Turbine power plant": [("Har Tuv", "gas", 40, IEC, None)],
    "Eshkol Power Station": [("Eshkol", "gas", 1606, "Meshek Energy, licensed capacity, 2025",
                              "854 MW of it in old steam units")],
    "Ramat Hohav Power Plant": [("Ramat Hovav", "gas", 1194, SHIKUN, None)],
    "Etgal Ashdod power station": [("Etgal, Ashdod", "gas", 189, SHIKUN, None)],
    "Maale Gilboa Pumped Storage Power Plant": [("Ma'ale Gilboa Pumped Storage", "hydro", 300, SHIKUN, None)],
    "Alon Tavor power plant": [("Alon Tavor", "gas", 831.6, "MRC Alon Tavor Power, 31 December 2025",
                                "230 MW of it opened in October 2025")],
    "Dalia Tel Tzafit Power Plant": [("Dalia", "gas", 912, NOGA, None)],
    "Dorad Power Station": [("Dorad", "gas", 860, NOGA, None)],
    "IPM Be'er Tuvia Power Plant": [("IPM Be'er Tuvia", "gas", 451, NOGA, None)],
    "OPC Rotem Power Plant": [("OPC Rotem", "gas", 466, OPC, None)],
    "OPC Zomet power station": [("OPC Zomet", "gas", 396, OPC, None)],
    "Hadera Power Plant": [("OPC Hadera", "gas", 144, OPC, None)],
    "Kiryat Gat Sugat Industries Power Station": [("OPC Gat", "gas", 75, OPC, None)],
    "Dead Sea Works Power Station": [("Dead Sea Works", "gas", 230, OWNER, None)],
    "IPP Delek Sorek Power Station": [("Sorek", "gas", 140, OWNER, None)],
    "Ashkelon Delek Power Plant": [("Ashkelon desalination power station", "gas", 87, OWNER, None)],
    "Ramat Gabriel Power Station": [("Ramat Gabriel", "gas", 74, OWNER, None)],
    "Ramat Negev Power Station": [("Ramat Negev", "gas", 120, OWNER, None)],
    "Nesher Ramla Power Station": [("Nesher Ramla", "gas", 120, OWNER, None)],
}
# In the reports but without a position on OpenStreetMap: named in the file, not drawn.
NOT_ON_OSM = {"Caesarea jet turbines": 130, "Kinarot jet turbines": 80, "Ra'anana jet turbine": 11}
# (file, page, numbers that REPORTED takes from it): the build stops if a page does not have them.
PAGES = (
    ("iec_report_2025.pdf", 15, "2,590 15 550 1,700 40 220 360 34 58 68 592 744 734 748 80 640 130 11 9,474"),
    ("iec_report_2025.pdf", 14, "1,280"),
    ("noga_plan_2030.pdf", 165, "912 860 451"),
    ("opc_report_2025.pdf", 36, "466 144 396 75"),
    ("shikun_binui_energy_2026q3.pdf", 8, "1,194 660 189 300"),
    ("meshek_energy_2025.pdf", 10, "1,606 752 854"),
    ("mrc_alon_tavor_2025.pdf", 12, "381.63 110"),
    ("mrc_alon_tavor_2025.pdf", 13, "230"),
)


# ------------------------------------------------------------------------------------------------- OpenStreetMap
class Osm:
    """The features this module draws, with their coordinates as (lon, lat)."""

    def __init__(self):
        self.con = duckdb.connect()
        self.con.execute("INSTALL spatial; LOAD spatial")
        self.con.execute(f"""
            CREATE TABLE feature AS SELECT kind::VARCHAR kind, id, refs, ref_types, lon, lat, tags FROM st_readosm('{OSM.as_posix()}')
            WHERE tags IS NOT NULL AND (tags['highway'] IN ('motorway', 'trunk', 'primary') OR tags['railway'] = 'rail'
                OR tags['power'] = 'plant' OR tags['industrial'] = 'port'
                OR tags['name:en'] IN ('1949 Armistice Line', 'Chemicals Terminal / Israel Shipyards'))""")
        self.con.execute(f"""
            CREATE TABLE way AS
            SELECT 'way' kind, id, refs FROM feature WHERE kind = 'way' UNION ALL
            SELECT 'relation', r.id, w.refs FROM (SELECT id, unnest(refs) ref, unnest(ref_types)::VARCHAR part
                                             FROM feature WHERE kind = 'relation') r
            JOIN st_readosm('{OSM.as_posix()}') w ON w.kind = 'way' AND r.part = 'way' AND w.id = r.ref""")
        self.con.execute(f"""
            CREATE TABLE point AS SELECT w.kind, w.id, w.k, n.lon, n.lat
            FROM (SELECT kind, id, unnest(refs) ref, generate_subscripts(refs, 1) k FROM way) w
            JOIN st_readosm('{OSM.as_posix()}') n ON n.kind = 'node' AND n.id = w.ref
            UNION ALL SELECT 'relation', r.id, 0, n.lon, n.lat  -- a wind farm can be a relation of its turbines
            FROM (SELECT id, unnest(refs) ref, unnest(ref_types)::VARCHAR part FROM feature WHERE kind = 'relation') r
            JOIN st_readosm('{OSM.as_posix()}') n ON n.kind = 'node' AND r.part = 'node' AND n.id = r.ref""")

    def lines(self, where):
        """[(tags, [(lon, lat)])] of the ways that match."""
        return [(tags, list(zip(lon, lat))) for tags, lon, lat in self.con.execute(f"""
            SELECT any_value(tags), list(p.lon ORDER BY k), list(p.lat ORDER BY k)
            FROM feature f JOIN point p USING (kind, id) WHERE f.kind = 'way' AND ({where})
            GROUP BY id HAVING count(*) > 1 ORDER BY id""").fetchall()]

    def sites(self, where):
        """[(kind/id, tags, lon, lat)] of the elements that match, at the middle of their extent."""
        return self.con.execute(f"""
            SELECT f.kind || '/' || f.id, any_value(tags), coalesce((min(p.lon) + max(p.lon)) / 2, any_value(f.lon)),
                   coalesce((min(p.lat) + max(p.lat)) / 2, any_value(f.lat))
            FROM feature f LEFT JOIN point p USING (kind, id) WHERE {where} GROUP BY f.kind, f.id ORDER BY f.kind, f.id
            """).fetchall()


def title(tags):
    return tags.get("name:en") or tags.get("name")


def projected(line, xy):
    px, py = xy(*(np.asarray(v) for v in zip(*line)))
    return shapely.LineString(np.column_stack([px, py]))


def armistice_line(osm, xy):
    """world.json `lines`: the 1949 armistice line around the West Bank, joined and thinned to about 100 m."""
    merged = shapely.line_merge(shapely.union_all([projected(line, xy) for _, line in osm.lines(
        "tags['name:en'] = '1949 Armistice Line'")]))
    return [{"name": "1949 armistice line (Green Line)", "pts": [round(v, 2) for p in part.coords for v in p]}
            for part in sorted(shapely.get_parts(shapely.simplify(merged, 0.1)), key=lambda g: -g.length)]


# ----------------------------------------------------------------------------------------------- infrastructure.json
class Places:
    """Where a site stands: its point, the hex with data it belongs to, and that hex's authority, city and district."""

    def __init__(self, world, grid, xy, cities, area_at):
        """`area_at(lon, lat)`: (district index, authority) of the CBS area a point is in, or None."""
        self.world, self.grid, self.xy, self.area_at = world, grid, xy, area_at
        self.cities = {c["id"] for c in cities}
        self.land = [i for i, o in enumerate(world["owner"]) if o >= 0]
        self.centres = np.asarray([grid.center(*grid.col_row(i)) for i in self.land])

    def place(self, lon, lat):
        """None for a site on neighbouring land. One on water, or in a district but in a border hex that is mostly
        neighbouring land (Ramon Airport), belongs to the nearest hex with data. x and y stay the true position; the
        district and authority are those of the point, not of its hex (Atarot is in Jerusalem)."""
        x, y = (float(v) for v in self.xy(lon, lat))
        cell, area = self.grid.cell_at(x, y), self.area_at(lon, lat)
        if cell < 0 or self.world["owner"][cell] == -2 and (area is None or self.world["states"][area[0]]["abbr"] == "JSA"):
            return None
        if self.world["owner"][cell] < 0:
            away = np.hypot(*(self.centres - (x, y)).T)
            if away.min() > SITE_RINGS * math.sqrt(3) * self.grid.radius:
                return None
            cell = self.land[int(away.argmin())]
        k = self.world["county"][cell]
        county = self.world["counties"][k]["geoid"] if k >= 0 else None
        district = self.world["owner"][cell]
        if area is not None:
            district, county = area[0], area[1] or county
        city = f"il-{county}"
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell, "county": county,
                "cbsa": city if city in self.cities else None,
                "state": self.world["states"][district]["abbr"]}


def links(lines, grid, xy, owners):
    """[[a, b, class]] between neighbouring hexes with data along [(class, line)], the best class per pair."""
    from .build.infrastructure import links_of, sample_cells

    def keep(x, y):
        cell = grid.cell_at(x, y)
        return cell >= 0 and owners[cell] >= 0

    edges = {}
    for tier, line in lines:
        points = shapely.segmentize(projected(line, xy), STEP_KM).coords
        for run in sample_cells(grid, list(points), keep):
            for pair in links_of(grid, run):
                if min(owners[c] for c in pair) >= 0:
                    edges[pair] = min(edges.get(pair, tier), tier)
    return [[a, b, tier] for (a, b), tier in sorted(edges.items())]


def pdf_lines(path, page):
    with pdfplumber.open(SOURCE_DIR / path) as doc:
        return doc.pages[page].extract_text().split("\n")


def port_cargo(year):
    """{port id: thousand tonnes loaded and unloaded} in CBS's table 18."""
    row = next(line for line in pdf_lines("transport/rt0126_t18_ports.pdf", 0) if re.search(rf"\d {year}$", line))
    *ports, total = (float(v.replace(",", "")) for v in row.split()[-8:-1])
    if abs(sum(ports) - total) > 2:
        raise ValueError(f"ports sum to {sum(ports)}, CBS says {total}")
    return dict(zip((p[0] for p in PORTS), ports))


def port_containers(year):
    """{port id: thousand TEU} in the yearbook's table 2.1, whose columns the PDF gives one after another."""
    columns, run = [], []
    for line in [*pdf_lines("ports/ports_yearbook_2025.pdf", 42), ""]:
        digits = line.replace(" ", "").replace(",", "")
        if digits.isdigit():
            run.append(int(digits))
        else:
            columns += [run] if len(run) > 3 else []
            run = []
    *columns, years = columns
    if years[-1] != year or len(columns) != len(TEU_COLUMNS):
        raise ValueError("the yearbook's container table has changed")
    teu = {name: column[-1] for name, column in zip(TEU_COLUMNS, columns)}
    if abs(sum(teu.values()) - 2 * teu["total"]) > 2:
        raise ValueError(f"containers do not add up: {teu}")
    return teu


def ben_gurion():
    """{year: (departing, arriving, total)} passengers, from CBS's table 28."""
    out = {}
    for line in pdf_lines("transport/rt0126_t28_ben_gurion.pdf", 0):
        found = re.fullmatch(r"([\d,.]+) ([\d,.]+) ([\d,.]+) (?:\(\d\) )?(20\d\d)", line.strip())
        if found:
            leave, arrive, total = (round(float(v.replace(",", "")) * 1000) for v in found.groups()[:3])
            if abs(leave + arrive - total) > 200:
                raise ValueError(f"Ben Gurion {found[4]}: {leave} + {arrive} is not {total}")
            out[int(found[4])] = (leave, arrive, total)
    return out


def infrastructure_doc(osm, grid, xy, owners, places):
    marks = {title(tags): (lon, lat) for _, tags, lon, lat in osm.sites(
        "tags['industrial'] = 'port' OR tags['name:en'] = 'Chemicals Terminal / Israel Shipyards'")}
    cargo, teu = port_cargo(PORT_YEAR), port_containers(PORT_YEAR)
    ports = [{"id": key, "name": name, "type": "coastal", "tons": round(cargo[key] * 1000),
              "teu": teu[key] * 1000 if key in teu else None, "year": PORT_YEAR, **places.place(*marks[mark])}
             for key, name, mark in PORTS]
    ports.sort(key=lambda p: -p["tons"])
    ports = [dict(p, rank=i) for i, p in enumerate(ports, 1)]

    passengers = ben_gurion()
    year = max(passengers)
    airports = []
    with (SOURCE_DIR / "airports" / "ourairports.csv").open(encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            if r["iso_country"] != "IL" or r["scheduled_service"] != "yes":
                continue
            known = r["iata_code"] == "TLV"
            airports.append({
                "id": r["iata_code"], "name": r["name"], "city": r["municipality"], "hub": "L" if known else "N",
                "enplanements": passengers[year][0] if known else None,
                "enplanements_prev": passengers[year - 1][0] if known else None,
                "passengers": passengers[year][2] if known else None, "year": year if known else None,
                **places.place(float(r["longitude_deg"]), float(r["latitude_deg"]))})
    airports.sort(key=lambda a: (-(a["enplanements"] or 0), a["id"]))

    gaps = (" A link joins two neighbouring hexes with data. Most of the West Bank is land without data here, so the lines "
            "break between the Israeli localities there. The gaps are in the map, not in the {}, and are not bridged.")
    return {
        "version": 1,
        "vintage": {"roads": OSM_DATE, "rail": OSM_DATE, "ports": f"CBS transport statistics, {PORT_YEAR} cargo",
                    "airports": f"CBS transport statistics, {year} passengers; OurAirports"},
        "sources": ["osm", "cbs_transport", "ports_yearbook", "ourairports"],
        "rules": {
            "roads": "OpenStreetMap's motorways, trunk roads and primary roads." + gaps.format("roads"),
            "rail": "OpenStreetMap's railway lines in use, without yards, sidings, industrial spurs and light rail."
                    + gaps.format("railways"),
            "ports": f"The six ports of CBS's cargo table: tonnes loaded and unloaded in {PORT_YEAR}. Containers are from "
                     "the Shipping and Ports Authority, which counts them at four of the six.",
            "airports": "Airports with scheduled flights. Boardings are Ben Gurion's departing international passengers "
                        f"in {year}. No official yearly table was found for the other airports, so they show none. "
                        "Military airfields are not mapped.",
        },
        "road_classes": ROAD_CLASSES, "rail_tiers": RAIL_TIERS, "hubs": HUBS, "ports": ports, "airports": airports,
        "roads": links([(ROAD_CLASS[t["highway"]], line) for t, line in osm.lines(
            "tags['highway'] IN ('motorway', 'trunk', 'primary')")], grid, xy, owners),
        "rail": links([(0 if t.get("usage") == "main" else 1, line) for t, line in osm.lines(
            "tags['railway'] = 'rail' AND tags['service'] IS NULL "
            "AND coalesce(tags['usage'], '') NOT IN ('industrial', 'military', 'tourism')")], grid, xy, owners),
    }


# ---------------------------------------------------------------------------------------------------- resources.json
def megawatts(text):
    found = re.match(r"([\d.,]+)\s*([kMG])W", text or "")
    return float(found[1].replace(",", "")) * {"k": 0.001, "M": 1, "G": 1000}[found[2]] if found else None


def installed_mw():
    """The country's installed capacity at the end of 2025 (Statistical Abstract, table 24.3)."""
    rows = [list(r.values()) for r in sheet("abstract/st24_03_electricity.xlsx")]
    head = next(r for r in rows if r and r[0] == "Unit")
    row = next(r for r in rows if r and r[0] == "Installed generating")
    return number(row[row.index("MW") + 1 + head[1:].index("*2025")])


def check_pages():
    for file, page, numbers in PAGES:
        found = set(re.findall(r"\d[\d,.]*\d|\d", " ".join(pdf_lines(f"power/{file}", page - 1))))
        if missing := set(numbers.split()) - found:
            raise ValueError(f"{file}, page {page}: no {sorted(missing)}")


def power_stations(osm):
    """([(name, fuel, MW, detail, lon, lat, source)], names of the stations whose capacity no source gives)."""
    check_pages()
    out, unknown, seen = [], [], set()
    for _, tags, lon, lat in osm.sites("tags['power'] = 'plant'"):
        name = title(tags)
        if name in CLOSED:
            continue
        if name in REPORTED:
            seen.add(name)
            out += [(shown, fuel, mw, remark, lon, lat, source) for shown, fuel, mw, source, remark in REPORTED[name]]
            continue
        fuel = (tags.get("plant:source") or FUEL_GAPS.get(name) or "").split(";")[0]
        mw = megawatts(tags.get("plant:output:electricity"))
        if mw is None:
            if fuel not in ("solar", "hydro", "") and tags.get("name:en"):
                unknown.append((name, lon, lat))
            continue
        out.append((name, fuel, mw, None, lon, lat, "OpenStreetMap"))
    if seen != set(REPORTED):
        raise ValueError(f"not on OpenStreetMap: {sorted(set(REPORTED) - seen)}")
    return out, unknown


def resources_doc(osm, places, near):
    """`near(x, y)` names the locality closest to a point, for the solar fields without a name."""
    stations, unknown = power_stations(osm)
    note = (f"Stations of {MIN_MW} MW or more. The large ones use the reports of the companies that run them and of the grid "
            "operator; the smaller ones use the owners' websites or OpenStreetMap. Each station names its source.")
    items, used, outside = [], {}, []
    for name, fuel, mw, extra, lon, lat, source in sorted(stations, key=lambda s: -s[2]):
        if mw < MIN_MW:
            continue
        spot = places.place(lon, lat)
        if spot is None:
            outside.append(name or f"{lon:.2f}, {lat:.2f}")
            continue
        key, label, colour, icon, emoji = FUELS[fuel]
        used[key] = {"id": key, "name": label, "category": "energy", "emoji": emoji, "icon": icon, "color": colour,
                     "unit": "MW", "description": note, "source": "osm"}
        spot.pop("county")
        items.append({"type": key, "name": name or f"Solar field near {near(spot['x'], spot['y'])}",
                      "value": round(mw, 1), "detail": "; ".join(filter(None, [extra, f"capacity: {source}"])), **spot})
    types = [used[f[0]] for f in FUELS.values() if f[0] in used]
    national, by_state = {}, {}
    for t in types:
        for where, rows in [(national, items)] + [(by_state.setdefault(s["abbr"], {}), [
                i for i in items if i["state"] == s["abbr"]]) for s in places.world["states"]]:
            mine = [i["value"] for i in rows if i["type"] == t["id"]]
            if mine or where is national:
                where[t["id"]] = {"count": len(mine), "value": round(sum(mine), 1), "unit": "MW"}
    mapped, installed = sum(i["value"] for i in items), installed_mw()
    missing = sorted([n for n, lon, lat in unknown if n and places.place(lon, lat)] + list(NOT_ON_OSM))
    reported = sum(i["value"] for i in items if not i["detail"].endswith("OpenStreetMap"))
    print(f"{len(items)} power stations, {mapped:.0f} of {installed:.0f} MW, {reported:.0f} from reports; on land without data: {outside}; "
          f"not drawn: {missing}")
    return {"types": types, "items": items, "summary": {
        "note": f"{note} The mapped stations add up to {mapped:,.0f} MW of the {installed:,.0f} MW installed at the end of "
                "2025 (Statistical Abstract, table 24.3). Most of the rest is rooftop and small solar.",
        "national": national, "states": {k: v for k, v in by_state.items() if v}},
        "unplaced": missing, "capacity_total_mw": round(installed, 1)}


def energy(resources, abbr):
    """A district's `energy` in states.json: the mapped stations only."""
    rows = {t["id"]: [i["value"] for i in resources["items"] if i["type"] == t["id"] and i["state"] == abbr]
            for t in resources["types"]}
    by_type = {k: round(sum(v), 1) for k, v in rows.items()}
    return {"unit": "MW", "total": round(sum(by_type.values()), 1), "by_type": by_type,
            "sites": {k: len(v) for k, v in rows.items()},
            "note": f"Only the mapped stations of {MIN_MW} MW or more, not the district's whole capacity."}
