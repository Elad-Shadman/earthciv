"""Map layers of the Romania edition: infrastructure.json (roads, rail, airports, ports) and wonders.json (UNESCO World
Heritage). Called from pipeline/romania.py; docs/ROMANIA.md gives every rule. The worked example is
pipeline/malaysia_layers.py, whose file readers and site placing are reused.

* Roads and rail: OpenStreetMap (Geofabrik's Romania extract): motorways, trunk and primary roads; main and branch
  railways. Read with DuckDB's spatial extension, snapped to hex-centre links.
* Airports: Eurostat `avia_paoa`, passengers by reporting airport, the latest year; positions from OurAirports by ICAO
  code. Boardings are Eurostat's departing passengers, not an estimate.
* Ports: Eurostat `mar_mg_aa_pwhd`, goods handled in the EU's main maritime ports. Constanța is Romania's only one;
  Danube river ports (Galați, Brăila, Giurgiu…) are in no port-level open table and are left out.
* Wonders: every property on UNESCO's list for Romania (the list page is parsed: names and inscription years), at the
  property's Wikidata point, or at its first Romanian component when the property's own point is abroad or missing.
"""

from __future__ import annotations

import csv
import html
import math
import re
from collections import Counter, defaultdict

import numpy as np

from . import romania_tempo as tempo
from . import romania_wikidata as wd
from .malaysia_layers import OURAIRPORTS_URL, RAIL_TIERS, Places
from .romania_economy import eurostat

BBOX = (19.3, 43.0, 30.7, 48.9)  # as pipeline/romania.py
OSM_URL = "https://download.geofabrik.de/europe/romania-latest.osm.pbf"
OSM_FILE = "geofabrik_romania.osm.pbf"
OSM_MEMORY = "2GB"  # DuckDB's cap while reading the extract (the server has little RAM to spare)
# OSM highway classes drawn, and their class: 0 motorways (autostrăzi), 1 trunk and primary roads (national roads,
# expressways). Links, roads under construction and smaller roads are left out.
OSM_ROADS = {"motorway": 0, "trunk": 1, "primary": 1}
HUB_PAX = {"L": 5_000_000, "M": 1_000_000}  # passengers carried a year; below M an airport is a small hub
HUBS = {"L": "Large hub (5M+ passengers)", "M": "Medium hub (1M+)", "S": "Small hub", "N": "Nonhub airport"}
# Eurostat's reporting airports in Romania: RO_ + ICAO code. Listed so that a new one in the table is noticed.
AIRPORTS = ["LRAR", "LRBC", "LRBM", "LRBS", "LRBV", "LRCK", "LRCL", "LRCS", "LRCV", "LRIA", "LROD", "LROP", "LRSB",
            "LRSM", "LRSV", "LRTC", "LRTM", "LRTR"]
ROAD_CLASSES = [{"id": "main", "name": "Motorway"}, {"id": "major", "name": "National road"}]
PORTS = {"RO_0ROCND": ("constanta", "Port of Constanța", "coastal", 28.6417, 44.1667)}  # Eurostat code -> (id, name, type, lon, lat)
UNESCO_URL = "https://whc.unesco.org/en/statesparties/ro"
UNESCO_FILE = "unesco_ro.html"
UNESCO_SHORT = {  # UNESCO id -> the short name on the map
    "588": "Danube Delta", "596": "Fortified Churches", "597": "Horezu Monastery", "598": "Painted Churches",
    "902": "Sighișoara", "904": "Wooden Churches", "906": "Dacian Fortresses", "1133": "Primeval Beech Forests",
    "1473": "Brâncuși Ensemble", "1552": "Roșia Montană", "1718": "Roman Limes",
}
NATIONAL_PARKS = 13  # Romania's national parks (Law 5/2000 and later designations): the build stops on another count
LANDMARKS, LANDMARKS_PER_UAT = 20, 2  # class-A historical monuments drawn, and at most this many in one UAT
# Wikidata items that carry a class-A LMI code but are not the monument: left out, with the reason.
NOT_MONUMENTS = {"Q1549161": "the Archeparchy of Făgăraș and Alba Iulia, a church organisation that carries the LMI "
                             "code of its cathedral ensemble in Blaj"}
UNESCO_KIND = {"588": "natural", "1133": "natural"}  # the rest are cultural: landmark
# Positions for properties Wikidata has no Romanian point for: (lon, lat, what the point is). Checked by hand.
UNESCO_POINT = {}


def register_inputs(source):
    source("osm_geofabrik", "OpenStreetMap: Romania extract", "OpenStreetMap contributors, via Geofabrik",
           "https://download.geofabrik.de/europe/romania.html", "ODbL 1.0 (© OpenStreetMap contributors)",
           "Daily extract, as downloaded", ["Roads and rail on the map"],
           "The whole of Romania in OpenStreetMap. The map draws motorways, trunk and primary roads (highway=motorway, "
           "trunk, primary) and railways in use as main or branch lines (railway=rail, usage=main or branch, no "
           "service tag).", {OSM_FILE: OSM_URL})
    source("ourairports", "OurAirports", "OurAirports (David Megginson)", "https://ourairports.com/data/",
           "Public domain", "As retrieved", ["Airport positions by ICAO code"],
           "Airport reference points; the passenger figures come from Eurostat.", {"ourairports.csv": OURAIRPORTS_URL})
    source("eurostat_airports", "Air passenger transport by reporting airport (avia_paoa)", "Eurostat",
           "https://ec.europa.eu/eurostat/databrowser/view/avia_paoa/default/table", "Eurostat re-use policy (CC BY 4.0)",
           "Latest year", ["Airports and their hub classes"],
           "Passengers carried (arrivals plus departures) and departing passengers by reporting airport, annual, as "
           "transmitted by the Romanian Civil Aeronautical Authority. Eurostat covers airports with more than 15,000 "
           "passengers a year that reported; Brașov-Ghimbav (opened 2023) and Constanța have no recent figures.", {})
    source("eurostat_ports", "Gross weight of goods handled in main ports (mar_mg_aa_pwhd)", "Eurostat",
           "https://ec.europa.eu/eurostat/databrowser/view/mar_mg_aa_pwhd/default/table",
           "Eurostat re-use policy (CC BY 4.0)", "Latest year", ["Ports"],
           "Goods loaded and unloaded in the EU's main maritime ports, in thousand tonnes a year. Constanța is the "
           "only Romanian port in it; inland Danube ports are not covered.", {})
    source("unesco_whc", "UNESCO World Heritage List: Romania", "UNESCO World Heritage Centre", UNESCO_URL,
           "Public listing", "As retrieved", ["World Heritage wonders"],
           "Romania's inscribed properties and their inscription years, read from UNESCO's page for the country; "
           "positions from Wikidata (P757, the World Heritage id).", {UNESCO_FILE: UNESCO_URL})
    source("wikidata_unesco", "Wikidata: World Heritage items in Romania", "Wikidata contributors",
           "https://www.wikidata.org/wiki/Property:P757", "CC0", "Query result at build time",
           ["Positions of World Heritage wonders"],
           "Items in Romania with a World Heritage Site id (P757): the properties and their component parts, with "
           "coordinates.", {"wd_unesco.csv": wd.UNESCO})
    source("wikidata_parks", "Wikidata: national parks of Romania", "Wikidata contributors",
           "https://www.wikidata.org/wiki/Q46169", "CC0", "Query result at build time", ["National park wonders"],
           "Items that are a national park (Q46169) in Romania, with their coordinates.", {"wd_parks.csv": wd.PARKS})
    source("wikidata_lmi", "Wikidata: class-A historical monuments of Romania", "Wikidata contributors (LMI codes "
           "from the Ministry of Culture's List of Historical Monuments)", "https://www.wikidata.org/wiki/Property:P1770",
           "CC0", "Query result at build time", ["Landmark wonders"],
           "Items with a class-A code (national and universal value) of the List of Historical Monuments (LMI, P1770), "
           "with coordinates, their World Heritage id (P757) and the number of Wikimedia sites with a page on them.",
           {"wd_monuments.csv": wd.MONUMENTS})


# -------------------------------------------------------------------------------------- infrastructure.json
def osm_lines(source_dir):
    """{"roads": [(class, [(lon, lat), …])], "rail": [(tier, [(lon, lat), …])]} from the OSM extract, read with
    DuckDB's spatial extension (ST_ReadOSM): the ways and then only the nodes they use."""
    import duckdb

    pbf = str(source_dir / OSM_FILE)
    con = duckdb.connect()
    con.execute(f"INSTALL spatial; LOAD spatial; SET memory_limit='{OSM_MEMORY}'; SET threads=2")
    road_case = " ".join(f"WHEN '{k}' THEN {v}" for k, v in OSM_ROADS.items())
    con.execute(f"""CREATE TABLE ways AS
        SELECT id, 'roads' AS layer, CASE tags['highway'] {road_case} END AS tier, refs FROM ST_ReadOSM('{pbf}')
        WHERE kind = 'way' AND tags['highway'] IN ({', '.join(f"'{k}'" for k in OSM_ROADS)})
        UNION ALL
        SELECT id, 'rail', CASE tags['usage'] WHEN 'main' THEN 0 ELSE 1 END, refs FROM ST_ReadOSM('{pbf}')
        WHERE kind = 'way' AND tags['railway'] = 'rail' AND tags['usage'] IN ('main', 'branch')
          AND tags['service'] IS NULL""")
    con.execute("CREATE TABLE need AS SELECT DISTINCT unnest(refs) AS id FROM ways")
    con.execute(f"""CREATE TABLE nodes AS SELECT n.id, n.lon, n.lat FROM ST_ReadOSM('{pbf}') n JOIN need USING (id)
        WHERE n.kind = 'node'""")
    where = {r[0]: (r[1], r[2]) for r in con.execute("SELECT id, lon, lat FROM nodes").fetchall()}
    out = {"roads": [], "rail": []}
    for layer, tier, refs in con.execute("SELECT layer, tier, refs FROM ways ORDER BY id").fetchall():
        points = [where[n] for n in refs if n in where]
        if len(points) >= 2:
            out[layer].append((tier, points))
    return out


def osm_date(source_dir):
    import datetime
    return datetime.date.fromtimestamp((source_dir / OSM_FILE).stat().st_mtime).isoformat()


def road_rail_links(source_dir, grid, xy, owners):
    """{"roads": [[a, b, class]], "rail": [[a, b, tier]]}: OSM lines as links between land hex centres."""
    from .build.infrastructure import links_of, sample_cells

    def keep(x, y):
        cell = grid.cell_at(x, y)
        return cell >= 0 and owners[cell] >= 0

    out = {}
    for layer, lines in osm_lines(source_dir).items():
        edges = {}
        for tier, line in lines:
            lon, lat = zip(*line)
            px, py = xy(np.array(lon), np.array(lat))
            for run in sample_cells(grid, list(zip(px.tolist(), py.tolist())), keep):
                for a, b in links_of(grid, run):
                    if owners[a] >= 0 and owners[b] >= 0:
                        edges[(a, b)] = min(edges.get((a, b), tier), tier)
        out[layer] = [[a, b, tier] for (a, b), tier in sorted(edges.items())]
    return out


def _by_time(d, key):
    out = defaultdict(dict)
    for k, v in d["values"].items():
        k = dict(zip(d["ids"], k))
        if v is not None:
            out[k[key]][int(k["time"])] = v
    return out


def airport_rows(source_dir, where):
    """Airports with a passenger figure in the latest year Eurostat has for Otopeni, placed by ICAO code."""
    def series(measure):
        return _by_time(eurostat("avia_paoa", freq="A", unit="PAS", tra_meas=measure, schedule="TOTAL",
                                 tra_cov="TOTAL", rep_airp=[f"RO_{c}" for c in AIRPORTS]), "rep_airp")
    carried, departing = series("PAS_CRD"), series("PAS_CRD_DEP")
    year = max(carried["RO_LROP"])
    points = {}
    with (source_dir / "ourairports.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["iso_country"] == "RO" and r["ident"] in AIRPORTS:
                points[r["ident"]] = r
    rows, missing = [], []
    for icao in AIRPORTS:
        total = carried[f"RO_{icao}"].get(year)
        p = points.get(icao)
        if p is None:
            raise ValueError(f"no OurAirports position for {icao}")
        if not total:
            missing.append(p["name"])
            continue
        at = where.place(float(p["longitude_deg"]), float(p["latitude_deg"]), settle=False)
        if at is None:
            raise ValueError(f"{p['name']} has no land hex within reach")
        hub = "L" if total >= HUB_PAX["L"] else "M" if total >= HUB_PAX["M"] else "S"
        dep = departing[f"RO_{icao}"]
        rows.append(dict(id=p["iata_code"] or icao, name=p["name"], city=p["municipality"] or None, hub=hub,
                         enplanements=round(dep[year]) if dep.get(year) else None,
                         enplanements_prev=round(dep[year - 1]) if dep.get(year - 1) else None,
                         passengers=round(total), year=year, **at))
    rows.sort(key=lambda r: -r["passengers"])
    return rows, year, missing


def port_rows(where):
    d = _by_time(eurostat("mar_mg_aa_pwhd", freq="A", unit="THS_T", direct="TOTAL"), "rep_mar")
    ro = {k: v for k, v in d.items() if k.startswith("RO")}
    unknown = set(ro) - set(PORTS)
    if unknown:
        raise ValueError(f"new Romanian ports in mar_mg_aa_pwhd: {sorted(unknown)}; add them to PORTS")
    rows = []
    for code, (id, name, kind, lon, lat) in PORTS.items():
        year = max(ro[code])
        at = where.place(lon, lat)
        rows.append(dict(id=id, name=name, type=kind, rank=len(rows) + 1, tons=round(ro[code][year] * 1000), year=year,
                         placed_at="port point", **at))
    return rows


def infrastructure_doc(source_dir, grid, xy, owners, where):
    links = road_rail_links(source_dir, grid, xy, owners)
    airports, year, missing = airport_rows(source_dir, where)
    ports = port_rows(where)
    print(f"    infrastructure: {len(links['roads'])} road links, {len(links['rail'])} rail links, "
          f"{len(airports)} airports ({year}; no figure: {missing}), ports: {[(p['name'], p['tons']) for p in ports]}")
    rules = {
        "roads": "OpenStreetMap roads, sampled every 4 km and snapped to hex-centre links. Class 0: motorways "
                 "(highway=motorway, the autostrăzi open to traffic); class 1: trunk and primary roads (national roads "
                 "and expressways). Slip roads and roads under construction are left out.",
        "rail": "OpenStreetMap railways (railway=rail) used as main or branch lines, sampled every 4 km and snapped to "
                "hex-centre links; tier 0 is usage=main, tier 1 usage=branch. Sidings, yards and disused lines are "
                "left out.",
        "ports": f"Romania's ports in Eurostat's main-ports table (goods handled, {ports[0]['year']}): only Constanța. "
                 "The Danube ports (Galați, Brăila, Giurgiu and others) are in no open port-level table and are not "
                 "shown.",
        "airports": f"Every Romanian airport with a passenger figure for {year} in Eurostat (avia_paoa), placed by ICAO "
                    "code with OurAirports. Boardings are departing passengers as reported, not an estimate. Hub "
                    f"classes by passengers carried: large {HUB_PAX['L']:,}+, medium {HUB_PAX['M']:,}+, small the rest."
                    + (f" No {year} figure, so not shown: {', '.join(missing)}." if missing else ""),
    }
    return dict(version=1, vintage={"roads": f"OpenStreetMap, {osm_date(source_dir)}", "rail": f"OpenStreetMap, {osm_date(source_dir)}",
                                    "ports": f"Eurostat, goods handled {ports[0]['year']}",
                                    "airports": f"Eurostat, passengers {year}"},
                sources=["osm_geofabrik", "ourairports", "eurostat_airports", "eurostat_ports"],
                road_classes=ROAD_CLASSES, rail_tiers=RAIL_TIERS, rules=rules, hubs=HUBS, ports=ports,
                airports=airports, **links)


# ------------------------------------------------------------------------------------------- wonders.json
def unesco_list(source_dir):
    """[(UNESCO id, name, first inscription year)] from UNESCO's page for Romania."""
    s = (source_dir / UNESCO_FILE).read_text(encoding="utf8")
    seg = s[s.index("Properties inscribed"):]
    seg = seg[:seg.index("Tentative")]  # cultural and natural lists; the tentative list follows
    out = []
    for m in re.finditer(r'href="/en/list/(\d+)[^"]*"[^>]*>(.*?)</a>\s*\((\d{4})', seg, re.S):
        out.append((m.group(1), html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip(), int(m.group(3))))
    if not out:
        raise ValueError("no properties found on UNESCO's page: has its layout changed?")
    return out


def unesco_points(where):
    """{UNESCO id: (lon, lat, label)}: the property's own Romanian point, else its first Romanian component's."""
    own, parts = {}, defaultdict(list)
    for r in wd.rows("wd_unesco.csv"):
        if r["lon"] is None:
            continue
        whs = r["whs"].strip()  # "1552rev", "598bis", "1133ter-050": the property's number, then its revisions and parts
        base = re.match(r"\d+", whs).group()
        if "-" not in whs:
            own.setdefault(base, (r["lon"], r["lat"], r["label"] or r["qid"]))
        else:
            parts[base].append((whs, r["lon"], r["lat"], r["label"] or r["qid"]))
    out = {}
    for base in set(own) | set(parts):
        p = own.get(base)
        if p and where.place(p[0], p[1]) is not None and _in_romania(where, p[0], p[1]):
            out[base] = p
            continue
        for _, lon, lat, label in sorted(parts.get(base, [])):
            if _in_romania(where, lon, lat):
                out[base] = (lon, lat, label)
                break
    return out


def _in_romania(where, lon, lat):
    x, y = (float(v) for v in where.xy(lon, lat))
    cell = where.grid.cell_at(x, y)
    return cell >= 0 and where.owners[cell] >= 0


def national_parks():
    """[(qid, name, lon, lat)] of the national parks, one row per item, sorted by name."""
    seen = {}
    for r in wd.rows("wd_parks.csv"):
        if r["lon"] is None or not r["label"]:
            raise ValueError(f"national park {r['qid']} lacks a point or a label")
        seen.setdefault(r["qid"], (r["qid"], r["label"], r["lon"], r["lat"]))
    if len(seen) != NATIONAL_PARKS:
        raise ValueError(f"Wikidata lists {len(seen)} national parks in Romania, not {NATIONAL_PARKS}: "
                         f"{sorted(p[1] for p in seen.values())}")
    return sorted(seen.values(), key=lambda p: p[1])


def monuments():
    """[(qid, name, lon, lat, sites)] of class-A monuments that are not World Heritage, most pages first."""
    best = {}
    for r in wd.rows("wd_monuments.csv"):
        if r["whs"] or not r["label"] or r["lon"] is None or r["qid"] in NOT_MONUMENTS:
            continue
        row = (r["qid"], r["label"], r["lon"], r["lat"], int(r["links"]))
        best.setdefault(r["qid"], row)
    unesco = {r["qid"] for r in wd.rows("wd_monuments.csv") if r["whs"]}
    return sorted((v for k, v in best.items() if k not in unesco), key=lambda m: (-m[4], m[1]))


def wonders_doc(source_dir, where):
    listed = unesco_list(source_dir)
    points = unesco_points(where)
    out, at_part = [], []
    for k, (whs, name, year) in enumerate(sorted(listed, key=lambda w: w[1]), 1):
        p = UNESCO_POINT.get(whs) or points.get(whs)
        if p is None:
            raise ValueError(f"no Romanian point for UNESCO {whs} {name}: add one to UNESCO_POINT")
        at = where.place(p[0], p[1])
        if p[2] != name:
            at_part.append(f"{UNESCO_SHORT[whs]} at {p[2]}")
        out.append(dict(id=f"unesco-{whs}", name=name, short=UNESCO_SHORT[whs], kind=UNESCO_KIND.get(whs, "landmark"),
                        rule="world_heritage", rank=k, metrics={"inscribed": year}, **at, cells=None, curated=False))
    for k, (qid, name, lon, lat) in enumerate(national_parks(), 1):
        at = where.place(lon, lat)
        if at is None:
            raise ValueError(f"{name} has no land hex within reach")
        out.append(dict(id=f"park-{qid}", name=name, short=name.removeprefix("Parcul Național "), kind="natural",
                        rule="national_park", rank=k, metrics={}, **at, cells=None, curated=False))
    taken, per_uat, skipped = {w["cell"] for w in out}, Counter(), []
    landmarks = []
    for qid, name, lon, lat, sites in monuments():
        if len(landmarks) == LANDMARKS:
            break
        at = where.place(lon, lat)  # a monument on the shore moves to the nearest land hex
        if at is None:
            raise ValueError(f"{name} has no land hex within reach")
        if at["cell"] in taken or per_uat[at["county"]] >= LANDMARKS_PER_UAT:
            skipped.append(name)
            continue
        taken.add(at["cell"])
        per_uat[at["county"]] += 1
        landmarks.append(dict(id=f"lmi-{qid}", name=name, short=name, kind="landmark", rule="landmark",
                              rank=len(landmarks) + 1, metrics={"sites": sites}, **at, cells=None, curated=False))
    out += landmarks
    print(f"    wonders: {len(out)} ({Counter(w['rule'] for w in out)}); World Heritage drawn at a point of: "
          f"{at_part}; monuments skipped (hex taken or UAT full): {skipped}")
    latest = max(y for _, _, y in listed)
    return {
        "version": 1, "vintage": {"world_heritage": f"UNESCO World Heritage List, inscriptions to {latest}",
                                  "parks": "Wikidata, as queried", "landmarks": "LMI class A (Wikidata), as queried"},
        "sources": ["unesco_whc", "wikidata_unesco", "wikidata_parks", "wikidata_lmi"], "national": {},
        "rules": [{"id": "world_heritage", "kind": "landmark", "kinds": ["natural", "landmark"], "year": latest,
                   "listed": "UNESCO World Heritage Site",
                   "text": f"Every Romanian property on UNESCO's World Heritage List ({len(listed)}), one point each. A "
                           "property made of many sites (the painted churches, the fortified churches, the wooden "
                           "churches, the beech forests, the Roman frontier) is drawn at its own Wikidata point or at "
                           "one of its Romanian parts. Ordered by name, not ranked."},
                  {"id": "national_park", "kind": "natural", "kinds": ["natural"],
                   "text": f"Romania's {NATIONAL_PARKS} national parks, at their Wikidata point. Romania publishes no "
                           "visitor counts by park, so they are ordered by name, not ranked."},
                  {"id": "landmark", "kind": "landmark", "measure": "sites", "measure_name": "Wikipedia editions",
                   "text": f"The {LANDMARKS} class-A historical monuments (national and universal value, in the "
                           "Ministry of Culture's List of Historical Monuments) with pages in the most Wikipedia "
                           "editions and other Wikimedia sites: a measure of fame abroad, not of value. World "
                           f"Heritage sites are left out (drawn above), and so is a monument in a hex that already "
                           f"holds a wonder; at most {LANDMARKS_PER_UAT} per UAT."
                           + (f" Skipped by those limits: {', '.join(skipped)}." if skipped else "")}],
        "wonders": out}


def write_layers(write, source_dir, grid, xy, owners, states, county, counties, places):
    where = Places(grid, xy, owners, states, county, counties, places)
    write("infrastructure", infrastructure_doc(source_dir, grid, xy, owners, where))
    write("wonders", wonders_doc(source_dir, where))
    return where
