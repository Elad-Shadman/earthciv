"""Map layers of the Kyrgyzstan edition: infrastructure.json (roads, rail, airports) and wonders.json (World Heritage,
protected areas, monuments, peaks and lakes). Called from pipeline/kyrgyzstan.py; docs/KYRGYZSTAN.md gives every rule.

* Roads and rail: OpenStreetMap (Geofabrik's Kyrgyzstan extract), read with DuckDB's spatial extension and snapped to
  hex-centre links. Kyrgyzstan has no motorways: class 0 is `highway=trunk` (the international roads, such as
  Bishkek–Osh), class 1 `primary`. Rail: `railway=rail` without a `service` tag (no sidings or yards).
* Airports: OurAirports' scheduled-service airports in Kyrgyzstan, with passengers from Wikidata (P3872) where it has
  a figure; the rest show without one.
* Wonders: every World Heritage property with a part in Kyrgyzstan (Wikidata P757), the national parks and strict
  reserves (Wikidata), the monuments and the peaks and lakes with pages on the most Wikimedia sites.
"""

from __future__ import annotations

import csv
import datetime
import re
from collections import Counter, defaultdict

import numpy as np

from . import kyrgyzstan_wikidata as wd
from .malaysia_layers import OURAIRPORTS_URL, RAIL_TIERS, Places

OSM_URL = "https://download.geofabrik.de/asia/kyrgyzstan-latest.osm.pbf"
OSM_FILE = "geofabrik_kyrgyzstan.osm.pbf"
OSM_MEMORY = "2GB"
OSM_ROADS = {"trunk": 0, "primary": 1}
ROAD_CLASSES = [{"id": "main", "name": "International road"}, {"id": "major", "name": "National road"}]
HUB_PAX = {"L": 5_000_000, "M": 1_000_000}
HUBS = {"L": "Large hub (5M+ passengers)", "M": "Medium hub (1M+)", "S": "Small hub", "N": "Airport without a figure"}
# World Heritage properties by UNESCO id: the short name on the map and its kind.
UNESCO = {"1230": ("Sulaiman-Too", "landmark"), "1442": ("Silk Roads: Chuy valley cities", "landmark"),
          "1490": ("Western Tien-Shan", "natural")}
LANDMARKS, PEAKS, LAKES = 10, 4, 5  # how many of each, by Wikimedia pages

AIRPORT_PAX = wd.sparql("""SELECT ?iata ?pax ?year WHERE {
  ?a wdt:P17 wd:Q813; wdt:P238 ?iata; p:P3872 ?s. ?s ps:P3872 ?pax; pq:P585 ?year. }""")
MONUMENTS = wd.sparql(f"""SELECT DISTINCT ?item ?itemLabel ?coord ?links ?whs WHERE {{
  VALUES ?class {{ wd:Q839954 wd:Q190107 wd:Q162875 wd:Q48356 wd:Q57821 wd:Q1131911 wd:Q12518 wd:Q4989906 }}
  ?item wdt:P17 {wd.KG}; wdt:P625 ?coord; wdt:P31/wdt:P279* ?class; wikibase:sitelinks ?links.
  FILTER(?links >= 5) OPTIONAL {{ ?item wdt:P757 ?whs }} {wd.LABELS} }}""")
NATURE = wd.sparql(f"""SELECT DISTINCT ?item ?itemLabel ?coord ?links ?kind ?elev WHERE {{
  VALUES ?kind {{ wd:Q8502 wd:Q23397 }}
  ?item wdt:P17 {wd.KG}; wdt:P625 ?coord; wdt:P31 ?kind; wikibase:sitelinks ?links.
  FILTER(?links >= 10) OPTIONAL {{ ?item wdt:P2044 ?elev }} {wd.LABELS} }}""")


def register_inputs(source):
    source("osm_geofabrik", "OpenStreetMap: Kyrgyzstan extract", "OpenStreetMap contributors, via Geofabrik",
           "https://download.geofabrik.de/asia/kyrgyzstan.html", "ODbL 1.0 (© OpenStreetMap contributors)",
           "Daily extract, as downloaded", ["Roads and rail on the map", "Town positions"],
           "The whole of Kyrgyzstan in OpenStreetMap. The map draws trunk and primary roads and railways "
           "(railway=rail with no service tag).", {OSM_FILE: OSM_URL})
    source("ourairports", "OurAirports", "OurAirports (David Megginson)", "https://ourairports.com/data/",
           "Public domain", "As retrieved", ["Airports"],
           "Airport reference points; scheduled-service airports in Kyrgyzstan are shown.",
           {"ourairports.csv": OURAIRPORTS_URL})
    source("wikidata_airports", "Wikidata: airport passengers", "Wikidata contributors", "https://www.wikidata.org/",
           "CC0", "Query result at build time", ["Airport passengers"],
           "Patronage statements (P3872) of Kyrgyz airports with their year.", {"wd_airport_pax.csv": AIRPORT_PAX})
    source("wikidata_unesco", "Wikidata: World Heritage items in Kyrgyzstan", "Wikidata contributors",
           "https://www.wikidata.org/wiki/Property:P757", "CC0", "Query result at build time", ["World Heritage wonders"],
           "Items in Kyrgyzstan with a World Heritage Site id (P757): the properties and their component parts.",
           {"wd_unesco.csv": wd.UNESCO})
    source("wikidata_parks", "Wikidata: national parks and nature reserves of Kyrgyzstan", "Wikidata contributors",
           "https://www.wikidata.org/wiki/Q46169", "CC0", "Query result at build time", ["Protected-area wonders"],
           "Items in Kyrgyzstan that are a national park or a strict nature reserve (zapovednik), with their points.",
           {"wd_parks.csv": wd.PARKS})
    source("wikidata_monuments", "Wikidata: monuments, peaks and lakes of Kyrgyzstan", "Wikidata contributors",
           "https://www.wikidata.org/", "CC0", "Query result at build time", ["Landmark and natural wonders"],
           "Archaeological sites, caravanserais, mausoleums, minarets, towers and petroglyphs, and the mountains and "
           "lakes of Kyrgyzstan, with the number of Wikimedia sites that have a page on each.",
           {"wd_monuments.csv": MONUMENTS, "wd_nature.csv": NATURE})


# -------------------------------------------------------------------------------------- infrastructure.json
def osm_lines(source_dir):
    """{"roads": [(class, [(lon, lat), …])], "rail": [(tier, [(lon, lat), …])]} from the OSM extract."""
    import duckdb

    pbf = str(source_dir / OSM_FILE)
    con = duckdb.connect()
    con.execute(f"INSTALL spatial; LOAD spatial; SET memory_limit='{OSM_MEMORY}'; SET threads=2")
    road_case = " ".join(f"WHEN '{k}' THEN {v}" for k, v in OSM_ROADS.items())
    con.execute(f"""CREATE TABLE ways AS
        SELECT id, 'roads' AS layer, CASE tags['highway'] {road_case} END AS tier, refs FROM ST_ReadOSM('{pbf}')
        WHERE kind = 'way' AND tags['highway'] IN ({', '.join(f"'{k}'" for k in OSM_ROADS)})
        UNION ALL
        SELECT id, 'rail', CASE WHEN tags['usage'] = 'main' THEN 0 ELSE 1 END, refs FROM ST_ReadOSM('{pbf}')
        WHERE kind = 'way' AND tags['railway'] = 'rail' AND tags['service'] IS NULL""")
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
    return datetime.date.fromtimestamp((source_dir / OSM_FILE).stat().st_mtime).isoformat()


def road_rail_links(source_dir, grid, xy, owners):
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


def airport_rows(source_dir, where):
    pax = defaultdict(dict)
    with (source_dir / "wd_airport_pax.csv").open(encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            year = int(r["year"][:4])
            pax[r["iata"]][year] = max(pax[r["iata"]].get(year, 0), round(float(r["pax"])))
    rows, off_map = [], []
    with (source_dir / "ourairports.csv").open(encoding="utf-8-sig", newline="") as f:
        for p in csv.DictReader(f):
            if p["iso_country"] != "KG" or p["scheduled_service"] != "yes" or p["type"] == "closed":
                continue
            at = where.place(float(p["longitude_deg"]), float(p["latitude_deg"]), settle=False)
            if at is None:
                off_map.append(p["name"])
                continue
            series = pax.get(p["iata_code"], {})
            year = max(series) if series else None
            total = series.get(year)
            hub = None if total is None else "L" if total >= HUB_PAX["L"] else "M" if total >= HUB_PAX["M"] else "S"
            rows.append(dict(id=p["iata_code"] or p["ident"], name=p["name"], city=p["municipality"] or None,
                             hub=hub or "N", enplanements=round(total / 2) if total else None,
                             enplanements_prev=round(series[year - 1] / 2) if total and series.get(year - 1) else None,
                             passengers=total, year=year, **at))
    rows.sort(key=lambda r: (-(r["passengers"] or 0), r["name"]))
    return rows, off_map


def infrastructure_doc(source_dir, grid, xy, owners, where):
    links = road_rail_links(source_dir, grid, xy, owners)
    airports, off_map = airport_rows(source_dir, where)
    with_pax = [a for a in airports if a["passengers"]]
    print(f"    infrastructure: {len(links['roads'])} road links, {len(links['rail'])} rail links, {len(airports)} "
          f"airports ({len(with_pax)} with passengers; off the map: {off_map})")
    years = sorted({a["year"] for a in with_pax})
    rules = {
        "roads": "OpenStreetMap roads, sampled every 4 km and snapped to hex-centre links. Kyrgyzstan has no "
                 "motorways: class 0 is trunk roads (highway=trunk: the international roads, such as Bishkek–Osh and "
                 "Bishkek–Torugart), class 1 primary roads (the national roads). Smaller roads are left out.",
        "rail": "OpenStreetMap railways (railway=rail) without a service tag, sampled every 4 km and snapped to "
                "hex-centre links. Kyrgyzstan's lines are short and do not join: the Chüy valley line from Kara-Balta "
                "through Bishkek to Balykchy, and branches into the Fergana valley from Uzbekistan.",
        "ports": "Kyrgyzstan is landlocked: no ports.",
        "airports": "Airports with scheduled service in OurAirports. Passengers (arrivals plus departures) from "
                    "Wikidata's statements where it has one, in the latest year it gives; boardings are shown as half "
                    f"of them, an estimate. Hub classes: large {HUB_PAX['L']:,}+, medium {HUB_PAX['M']:,}+, small the "
                    "rest; airports without a figure are drawn without a class.",
    }
    return dict(version=1, vintage={"roads": f"OpenStreetMap, {osm_date(source_dir)}",
                                    "rail": f"OpenStreetMap, {osm_date(source_dir)}", "ports": "None (landlocked)",
                                    "airports": "Passengers (Wikidata), " + ("–".join(map(str, years[::max(1, len(years) - 1)])) or "no figures")},
                sources=["osm_geofabrik", "ourairports", "wikidata_airports"], road_classes=ROAD_CLASSES,
                rail_tiers=RAIL_TIERS, rules=rules, hubs=HUBS, ports=[], airports=airports, **links)


# ------------------------------------------------------------------------------------------- wonders.json
def unesco_points(where):
    """{UNESCO id: (lon, lat, label)}: the property's own point when it lies in Kyrgyzstan, else its first part's."""
    own, parts = {}, defaultdict(list)
    for r in wd.rows("wd_unesco.csv"):
        if r["lon"] is None:
            continue
        whs = r["whs"].strip()
        base = re.match(r"\d+", whs).group()
        (parts[base].append((whs, r["lon"], r["lat"], r["label"] or r["qid"])) if "-" in whs
         else own.setdefault(base, (r["lon"], r["lat"], r["label"] or r["qid"])))
    out = {}
    for base in set(own) | set(parts):
        candidates = ([own[base]] if base in own else []) + [p[1:] for p in sorted(parts.get(base, []))]
        for lon, lat, label in candidates:
            if in_country(where, lon, lat):
                out[base] = (lon, lat, label)
                break
    return out


def in_country(where, lon, lat):
    x, y = (float(v) for v in where.xy(lon, lat))
    cell = where.grid.cell_at(x, y)
    return cell >= 0 and where.owners[cell] >= 0


def by_links(name, limit, keep=lambda r: True):
    best = {}
    for r in wd.rows(name):
        if r["label"] and r["lon"] is not None and keep(r):
            best.setdefault(r["qid"], r)
    return sorted(best.values(), key=lambda r: (-int(r["links"]), r["label"]))[:limit]


def wonders_doc(source_dir, where):
    out, taken = [], set()

    def add(rule, rank, id, name, short, kind, lon, lat, metrics, rings=2):
        at = where.place(lon, lat, rings=rings)
        if at is None:
            raise ValueError(f"{name} has no land hex within reach")
        taken.add(at["cell"])
        out.append(dict(id=id, name=name, short=short, kind=kind, rule=rule, rank=rank, metrics=metrics, **at,
                        cells=None, curated=False))

    points = unesco_points(where)
    missing = set(UNESCO) - set(points)
    if missing:
        raise ValueError(f"no Kyrgyz point for World Heritage {sorted(missing)}")
    for k, whs in enumerate(sorted(UNESCO, key=lambda w: UNESCO[w][0]), 1):
        lon, lat, label = points[whs]
        add("world_heritage", k, f"unesco-{whs}", UNESCO[whs][0], UNESCO[whs][0], UNESCO[whs][1], lon, lat,
            {"part": label})
    parks = by_links("wd_parks.csv", 99)
    for k, r in enumerate(sorted(parks, key=lambda r: r["label"]), 1):
        add("protected", k, f"park-{r['qid']}", r["label"], re.sub(r"\s+(National Park|Nature Reserve|State Reserve|"
            r"Reserve|Zapovednik)$", "", r["label"]), "natural", r["lon"], r["lat"], {"sites": int(r["links"])},
            rings=12)  # a reserve's point may be on its lake (Issyk-Kul's is mid-lake): drawn at the nearest shore
    unesco_items = {r["qid"] for r in wd.rows("wd_unesco.csv")}
    monuments = [r for r in by_links("wd_monuments.csv", 99, lambda r: not r["whs"] and r["qid"] not in unesco_items)]
    landmarks = 0
    for r in monuments:
        if landmarks == LANDMARKS:
            break
        at = where.place(r["lon"], r["lat"])
        if at is None or at["cell"] in taken:
            continue
        landmarks += 1
        add("landmark", landmarks, f"wd-{r['qid']}", r["label"], r["label"], "landmark", r["lon"], r["lat"],
            {"sites": int(r["links"])})
    for kind_q, rule, limit in (("Q8502", "peak", PEAKS), ("Q23397", "lake", LAKES)):
        chosen = [r for r in by_links("wd_nature.csv", 99, lambda r, q=kind_q: r["kind"].endswith(q))
                  if in_country(where, r["lon"], r["lat"]) or rule == "lake"][:limit]
        for k, r in enumerate(chosen, 1):
            metrics = {"sites": int(r["links"])}
            if r.get("elev"):
                metrics["elevation_m"] = round(float(r["elev"]))
            add(rule, k, f"wd-{r['qid']}", r["label"], r["label"], "natural", r["lon"], r["lat"], metrics,
                rings=12 if rule == "lake" else 2)
    print(f"    wonders: {len(out)} {dict(Counter(w['rule'] for w in out))}")
    return {
        "version": 1, "vintage": {"world_heritage": "UNESCO World Heritage List (Wikidata P757), as queried",
                                  "parks": "Wikidata, as queried", "landmarks": "Wikidata, as queried"},
        "sources": ["wikidata_unesco", "wikidata_parks", "wikidata_monuments"], "national": {},
        "rules": [{"id": "world_heritage", "kind": "landmark", "kinds": ["natural", "landmark"],
                   "listed": "UNESCO World Heritage Site",
                   "text": f"Every World Heritage property with a part in Kyrgyzstan ({len(UNESCO)}): Sulaiman-Too in "
                           "Osh, the Chüy valley cities of the Silk Roads (Suyab, Balasagun with the Burana tower, "
                           "Nevaket) and the Western Tien-Shan. A property of many parts is drawn at its own point or "
                           "at its first Kyrgyz part. Ordered by name, not ranked."},
                  {"id": "protected", "kind": "natural", "kinds": ["natural"],
                   "text": f"The national parks and strict nature reserves (zapovedniks) Wikidata lists in Kyrgyzstan "
                           f"({len(parks)}), at their Wikidata point. No visitor counts are published, so they are "
                           "ordered by name."},
                  {"id": "landmark", "kind": "landmark", "measure": "sites", "measure_name": "Wikipedia editions",
                   "text": f"The {LANDMARKS} archaeological sites, caravanserais, mausoleums, minarets, towers and "
                           "petroglyph fields with pages on the most Wikimedia sites: a measure of fame abroad, not of "
                           "value. World Heritage parts and hexes that already hold a wonder are left out."},
                  {"id": "peak", "kind": "natural", "kinds": ["natural"], "measure": "sites",
                   "measure_name": "Wikipedia editions",
                   "text": f"The {PEAKS} mountains of Kyrgyzstan with pages on the most Wikimedia sites."},
                  {"id": "lake", "kind": "natural", "kinds": ["natural"], "measure": "sites",
                   "measure_name": "Wikipedia editions",
                   "text": f"The {LAKES} lakes of Kyrgyzstan with pages on the most Wikimedia sites; a lake is drawn "
                           "at the nearest land hex to its point."}],
        "wonders": out}


def write_layers(write, source_dir, grid, xy, owners, states, county, counties, places):
    where = Places(grid, xy, owners, states, county, counties, places)
    write("infrastructure", infrastructure_doc(source_dir, grid, xy, owners, where))
    write("wonders", wonders_doc(source_dir, where))
    return where
