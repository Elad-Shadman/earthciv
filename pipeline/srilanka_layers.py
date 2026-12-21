"""Map layers for the Sri Lanka edition: infrastructure.json, wonders.json and disasters.json.
Called from pipeline/srilanka.py (`write_layers`). Contracts: docs/DATA_CONTRACTS.md; the worked examples are
pipeline/malaysia_layers.py and pipeline/canada_disasters.py.

* Roads: OpenStreetMap motorways (the expressways), trunk and primary roads (the A roads), HOT export 2026-11-03.
* Rail: OpenStreetMap railway lines (railway=rail), the same export.
* Ports: the Sri Lanka Ports Authority's Annual Report 2024 (cargo handled and ship arrivals per port), at Wikidata's
  harbour points.
* Airports: every OurAirports airport in Sri Lanka with scheduled service, with Wikidata's annual passengers where it
  has a yearly figure (Bandaranaike, Mattala); the others have no published traffic and show none.
* Wonders: UNESCO's eight World Heritage properties; the Central Cultural Fund sites and the national parks with the
  most visitors in 2023 (SLTDA Annual Statistical Report 2023, Tables 18(b) and 21(a)); the universities with the most
  undergraduates in 2024 (UGC, Table 3-02). Every rule is in the file.
* Disasters: DesInventar Sri Lanka (Disaster Management Centre), records 1974-2020 of natural hazards.

Not built, and why (docs/SRILANKA.md, the text pack): trade.json (no open freight flows between provinces) and
military.json (no published personnel or land areas to check a base list against).

Ethnicity and religion are not read here; no wonder rule names a community or a faith.
"""

from __future__ import annotations

import csv
import json
import math
import re
import zipfile
from collections import Counter, defaultdict

import numpy as np
import shapely
from shapely.geometry import shape

SITE_RINGS = 2
ROAD_CLASSES = [{"id": "expressway", "name": "Expressway"}, {"id": "major", "name": "A road (trunk or primary)"}]
RAIL_TIERS = [{"id": "main", "name": "Railway line"}, {"id": "secondary", "name": "Other line"}]
ROAD_CLASS = {"motorway": 0, "motorway_link": 0, "trunk": 1, "trunk_link": 1, "primary": 1, "primary_link": 1}
HUBS = {"L": "Large hub", "M": "Medium hub", "S": "Small hub", "N": "Airport with scheduled flights"}
HUB_PAX = {"L": 5_000_000, "M": 1_000_000, "S": 100_000}

# Ports: SLPA report row -> (id, name, Wikidata harbour label)
PORTS = [
    ("Port of Colombo", "colombo", "Port of Colombo", "Colombo Harbour"),
    ("Port of Hambantota", "hambantota", "Port of Hambantota", "Ruhunu Magampura International Port"),
    ("Port of Trincomalee", "trincomalee", "Port of Trincomalee", "Trincomalee Harbor"),
    ("Port of Galle", "galle", "Port of Galle", "Galle Harbor"),
    ("KKS, Myliddy, PP & Karainagar", "kankesanthurai", "Kankesanthurai and the northern ports", "Kankesanturai"),
]

# Wonders. UNESCO properties come from the open-data file (positions included). A property with several components
# (Central Highlands) is drawn at its first-listed component.
CULTURAL_SITES = [  # SLTDA Table 18(b) site -> (name shown, OSM cultural place used for the point, UNESCO property it is in)
    ("Sigiriya Museum and Sigiriya Rock", "Sigiriya", None, 202),
    ("Polonnaruwa Gal viharaya,Museum & Kingdom", "Polonnaruwa", None, 201),
    ("Jethawanaya", "Jetavanaramaya, Anuradhapura", None, 200),
    ("Abhayagiriya", "Abhayagiri, Anuradhapura", None, 200),
    ("Galle Museum", "Galle Museum", None, 451),
    ("Kandy Museum", "Kandy Museum", None, 450),
    ("Dambulla Museum", "Dambulla Museum", None, 561),
    ("Jaffna Fort", "Jaffna Fort", "Jaffna Fort", None),
    ("Namal Uyana", "Namal Uyana", "Jathika Namal Uyana", None),
    ("Ritigala forest Monastery", "Ritigala", "Ritigala Ancient Buddhist Monastery", None),
    ("Buduruwagala", "Buduruwagala", "Buduruwagala Rock Carvings", None),
    ("Ibbankatuwa Ancient Bural Ground", "Ibbankatuwa burial ground", "Ibbankatuwa Megalithic Burial Site", None),
    ("Trincomelee", "Trincomalee (Central Cultural Fund site)", None, None),
    ("Katharagama Museum", "Kataragama Museum", None, None),
    ("Ampara lahugala", "Lahugala (Ampara)", None, None),
    ("Rathugala", "Rathugala", None, None),
    ("Ramba Viharaya", "Ramba Viharaya", None, None),
]
CULTURAL_TOP = 5
# SLTDA Table 21(a) row -> (name shown, WDPA name_eng of the national park); rows that are not national parks in the
# WDPA (the Elephant Transit Home "Eth", Mirissa whale watching, Bar Reef, Kalawewa, Girithale) are not ranked.
PARKS = {
    "Yala": ("Yala National Park", "Yala NP"), "Horton Plains": ("Horton Plains National Park", "Horton Plains"),
    "Udawalawa": ("Udawalawe National Park", "Uda Walawe"), "Wasgomuwa": ("Wasgamuwa National Park", "Wasgamuwa"),
    "Minneriya": ("Minneriya National Park", "Minneriya"), "Bundala": ("Bundala National Park", "Bundala NP"),
    "Horagolla": ("Horagolla National Park", "Horagolla"), "Kaudulla": ("Kaudulla National Park", "Kaudulla"),
    "Galoya": ("Gal Oya National Park", "Gal Oya"), "Kumana": ("Kumana National Park", "Kumana NP"),
    "Angammedilla": ("Angammedilla National Park", None),
    "Galways Land": ("Galway's Land National Park", "Galway's Land"), "Wilpattu": ("Wilpattu National Park", "Wilpattu"),
    "Maduruoya": ("Maduru Oya National Park", "Maduru Oya"), "Lahugala": ("Lahugala Kitulana National Park", "Lahugala"),
    "Pigeon Island": ("Pigeon Island National Park", "Paravi Dupatha National Park"),
    "Hikkaduwa": ("Hikkaduwa National Park", "Hikkaduwa NP"),
}
PARK_TOP = 8
IN_WORLD_HERITAGE = {"Horton Plains": 1203}  # a component of the Central Highlands property
UNIVERSITY_TOP = 8
PER_CITY = 2
# UGC Table 3-02 name -> Wikidata label (for the campus point)
UNIVERSITIES = {
    "University of Colombo": "University of Colombo", "University of Peradeniya": "University of Peradeniya",
    "University of Sri Jayewardenepura": "University of Sri Jayewardenepura", "University of Kelaniya": "University of Kelaniya",
    "University of Moratuwa": "University of Moratuwa", "University of Jaffna": "University of Jaffna",
    "University of Ruhuna": "University of Ruhuna", "Eastern University": "Eastern University, Sri Lanka",
    "South Eastern University": "South Eastern University of Sri Lanka",
    "Sabaragamuwa University": "Sabaragamuwa University of Sri Lanka", "Wayamba University": "Wayamba University of Sri Lanka",
}


def _csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _geojson_zip(path):
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read(next(n for n in z.namelist() if n.endswith(".geojson"))))["features"]


def _point(text):
    lon, lat = map(float, re.findall(r"-?\d+\.?\d*", text)[:2])
    return lon, lat


def _wikidata(source_dir, name):
    out = {}
    for b in json.loads((source_dir / "wikidata" / f"{name}.json").read_text(encoding="utf8"))["results"]["bindings"]:
        if "coord" in b:
            out.setdefault(b["itemLabel"]["value"], _point(b["coord"]["value"]))
    return out


class Places:
    """Where a site stands: its point, the land hex it belongs to, and that hex's DS division, city and province."""

    def __init__(self, grid, xy, owners, states, county, counties, places):
        self.grid, self.xy, self.owners, self.states, self.county, self.counties = grid, xy, owners, states, county, counties
        land = [i for i, o in enumerate(owners) if o >= 0]
        self.land = np.array(land)
        self.centres = np.array([grid.center(*grid.col_row(i)) for i in land])
        self.city_of = {}
        for c in places:
            for cell in c.get("footprint") or []:
                self.city_of.setdefault(cell, c["id"])

    def place(self, lon, lat, rings=SITE_RINGS, settle=True):
        x, y = (float(v) for v in self.xy(lon, lat))
        cell = self.grid.cell_at(x, y)
        if cell < 0 or self.owners[cell] < 0:
            d = np.hypot(self.centres[:, 0] - x, self.centres[:, 1] - y)
            k = int(d.argmin())
            if d[k] > rings * math.sqrt(3) * self.grid.radius:
                return None
            cell = int(self.land[k])
            if settle:
                x, y = self.centres[k]
        k = self.county[cell]
        return {"x": round(float(x), 1), "y": round(float(y), 1), "cell": cell,
                "county": self.counties[k]["geoid"] if k >= 0 else None, "cbsa": self.city_of.get(cell),
                "state": self.states[self.owners[cell]]["abbr"]}


# -------------------------------------------------------------------------------------- infrastructure.json
def links(lines, grid, xy, owners):
    """{(a, b): class} hex links along projected lines [(class, [(lon, lat)])], the best class per pair."""
    from .build.infrastructure import links_of, sample_cells

    def keep(x, y):
        cell = grid.cell_at(x, y)
        return cell >= 0 and owners[cell] >= 0

    edges = {}
    for tier, line in lines:
        lon, lat = zip(*line)
        px, py = xy(np.array(lon), np.array(lat))
        for run in sample_cells(grid, list(zip(px.tolist(), py.tolist())), keep):
            for a, b in links_of(grid, run):
                if owners[a] >= 0 and owners[b] >= 0:
                    edges[(a, b)] = min(edges.get((a, b), tier), tier)
    return [[a, b, t] for (a, b), t in sorted(edges.items())]


def _lines(geometry):
    if geometry["type"] == "LineString":
        return [geometry["coordinates"]]
    if geometry["type"] == "MultiLineString":
        return geometry["coordinates"]
    return []


def road_lines(source_dir):
    data = json.loads((source_dir / "extracted" / "osm_main_roads.geojson").read_text(encoding="utf8"))
    out = []
    for f in data["features"]:
        tier = ROAD_CLASS.get(f["properties"]["highway"])
        if tier is not None:
            out += [(tier, [tuple(p[:2]) for p in line]) for line in _lines(f["geometry"]) if len(line) > 1]
    return out


def rail_lines(source_dir):
    out = []
    for f in _geojson_zip(source_dir / "osm" / "hotosm_lka_railways_osm_geojson.zip"):
        p = f["properties"]
        kind = p.get("railway")
        if kind not in ("rail", "narrow_gauge") or (p.get("service") or "") in ("yard", "siding", "spur", "crossover"):
            continue
        tier = 0 if kind == "rail" and not p.get("service") else 1
        out += [(tier, [tuple(q[:2]) for q in line]) for line in _lines(f["geometry"]) if len(line) > 1]
    return out


def port_rows(source_dir, where):
    stats = defaultdict(dict)
    for r in _csv(source_dir / "extracted" / "slpa2024_port_statistics.csv"):
        if r["year"] == "2024":
            stats[(r["measure"], r["terminal"], r["item"])] = float(r["value"])
    total = stats[("cargo_all_ports", "", "Total Cargo Throughput (MT Mn)")] * 1e6
    tons = {"Port of Trincomalee": stats[("cargo_handled_trincomalee", "", "Total")] * 1000,
            "Port of Hambantota": stats[("cargo_handled_hambantota", "", "Total")] * 1000,
            "Port of Galle": stats[("cargo_handled_galle", "", "Total")] * 1000}
    tons["Port of Colombo"] = total - sum(tons.values())  # SLPA prints the all-ports total, not Colombo's own
    points = _wikidata(source_dir, "ports")
    rows = []
    for row, id, name, label in PORTS:
        at = where.place(*points[label])
        rows.append(dict(id=id, name=name, type="coastal", tons=round(tons[row]) if row in tons else None,
                         vessels=int(stats[("ship_arrivals", "", row)]),
                         teu=int(stats[("container_throughput", "Port of Colombo", "Total")]) if id == "colombo" else None,
                         year=2024, **at))
    rows.sort(key=lambda p: -(p["tons"] or 0))
    for k, p in enumerate(rows, 1):
        p["rank"] = k if p["tons"] is not None else None
    return rows


def airport_rows(source_dir, where):
    """OurAirports airports in Sri Lanka with scheduled service; passengers where Wikidata has a yearly figure."""
    bindings = json.loads((source_dir / "wikidata" / "airport_passengers.json").read_text(encoding="utf8"))["results"]["bindings"]
    by = defaultdict(lambda: defaultdict(set))  # iata -> year -> {(month, pax)}
    for b in bindings:
        if "pax" in b and "date" in b and "iata" in b:
            date = b["date"]["value"]
            by[b["iata"]["value"]][int(date[:4])].add((int(date[5:7]), int(float(b["pax"]["value"]))))
    annual = {}
    for iata, years in by.items():
        found = {}
        for year, values in years.items():
            months = {m for m, _ in values}
            jan = [v for m, v in values if m == 1]
            # a year's figure is dated 1 January; where monthly figures exist too, it is the largest January value
            # (the yearly total), and only when it is at least the sum of the months published
            monthly = sum(max(v for m2, v in values if m2 == m) for m in months if m != 1)
            if jan and (len(months) == 1 or max(jan) > monthly):
                found[year] = max(jan)
        if found:
            annual[iata] = found
    rows = []
    for r in _csv(source_dir / "ourairports.csv"):
        if r["iso_country"] != "LK" or r["scheduled_service"] != "yes" or not r["iata_code"]:
            continue
        at = where.place(float(r["longitude_deg"]), float(r["latitude_deg"]), settle=False)
        if at is None:
            continue
        years = annual.get(r["iata_code"], {})
        year = max(years) if years else None
        pax = years.get(year)
        prev = years.get(year - 1) if year else None
        hub = next((h for h in "LMS" if pax and pax >= HUB_PAX[h]), "N")
        rows.append(dict(id=r["iata_code"], name=r["name"], city=r["municipality"] or None, hub=hub,
                         enplanements=round(pax / 2) if pax else None,
                         enplanements_prev=round(prev / 2) if prev else None, cargo_t=None, passengers=pax,
                         year=year, **at))
    rows.sort(key=lambda a: -(a["enplanements"] or 0))
    return rows


def infrastructure_doc(source_dir, grid, xy, owners, where):
    roads = links(road_lines(source_dir), grid, xy, owners)
    rail = links(rail_lines(source_dir), grid, xy, owners)
    ports, airports = port_rows(source_dir, where), airport_rows(source_dir, where)
    print(f"    infrastructure: {len(roads)} road links, {len(rail)} rail links, {len(ports)} ports, {len(airports)} airports")
    return dict(
        version=1,
        vintage={"roads": "OpenStreetMap (HOT export 2026-11-03)", "rail": "OpenStreetMap (HOT export 2026-11-03)",
                 "ports": "SLPA Annual Report 2024", "airports": "OurAirports; passengers from Wikidata"},
        sources=["hot_osm", "slpa", "ourairports", "wikidata"],
        rules={
            "roads": "OpenStreetMap roads tagged motorway (Sri Lanka's expressways: class 0) and trunk or primary (the "
                     "A roads: class 1), sampled along the line and snapped to hex-centre links.",
            "rail": "OpenStreetMap railway lines (railway=rail) except yards and sidings, snapped to hex-centre links; "
                    "branch and service lines are tier 1.",
            "ports": "The five port groups of the Sri Lanka Ports Authority's Annual Report 2024, ranked by cargo "
                     "handled in 2024 (metric tonnes). SLPA prints Trincomalee, Hambantota and Galle, and the total of "
                     "all ports (120.2 million tonnes); Colombo is that total less the other three, so it includes "
                     "the small northern ports, whose cargo is not printed (they show ship arrivals only). Points are "
                     "Wikidata's harbour points.",
            "airports": "Every airport in Sri Lanka that OurAirports marks as having scheduled flights. Passengers are "
                        "Wikidata's yearly figures (arrivals plus departures; boardings are half of them, an "
                        "estimate): Bandaranaike International has 2025, Mattala only 2019. The Airport and Aviation "
                        "Services annual report could not be fetched, so the other airports show no traffic.",
        },
        road_classes=ROAD_CLASSES, rail_tiers=RAIL_TIERS, hubs=HUBS, ports=ports, airports=airports, roads=roads,
        rail=rail)


# ------------------------------------------------------------------------------------------- wonders.json
def wonders_doc(source_dir, where, grid, owners):
    out, taken = [], set()

    def add(rule, rank, id, name, short, kind, lonlat, metrics, curated=False, cells=None):
        at = where.place(*lonlat)
        if at is None:
            raise ValueError(f"{name} has no land hex within reach")
        out.append(dict(id=id, name=name, short=short, kind=kind, rule=rule, rank=rank, metrics=metrics, **at,
                        cells=cells, curated=curated))
        taken.add(at["cell"])
        return at

    unesco = json.loads((source_dir / "wonders" / "unesco_whc_sri_lanka.json").read_text(encoding="utf8"))
    for k, s in enumerate(sorted(unesco, key=lambda s: s["name_en"]), 1):
        lon, lat = s["coordinates"]["geometry"]["coordinates"][0]
        add("world_heritage", k, f"unesco-{s['id_no']}", s["name_en"], short_name(s["name_en"]),
            "natural" if s["category"] == "Natural" else "landmark", (lon, lat),
            {"inscribed": int(s["date_inscribed"]), "area_ha": s.get("area_hectares")})

    osm = defaultdict(list)
    for f in _geojson_zip(source_dir / "osm" / "hotosm_lka_cultural_places_osm_geojson.zip"):
        if f["geometry"]:
            osm[f["properties"].get("name")].append(shape(f["geometry"]).centroid)
    visits = {r["site"]: r for r in _csv(source_dir / "extracted" / "sltda2023_t18b_cultural_sites.csv")}
    if set(visits) != {s for s, *_ in CULTURAL_SITES}:
        raise ValueError(f"SLTDA Table 18(b) sites changed: {sorted(set(visits) ^ {s for s, *_ in CULTURAL_SITES})}")
    ranked = sorted((s for s in CULTURAL_SITES if s[3] is None), key=lambda s: -int(visits[s[0]]["total_visitors"]))
    in_whs = [s[1] for s in CULTURAL_SITES if s[3] is not None]
    placed = 0
    skipped = []
    for site, name, osm_name, _ in ranked:
        if placed == CULTURAL_TOP:
            break
        if not osm_name or not osm.get(osm_name):
            skipped.append(name)
            continue
        p = osm[osm_name][0]
        r = visits[site]
        placed += 1
        add("landmark", placed, "ccf-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-"), name, name, "landmark",
            (p.x, p.y), {"visitors": int(r["total_visitors"]), "foreign_visitors": int(r["foreign_visitors"]),
                         "local_visitors": int(r["local_visitors"]), "year": 2023})

    wdpa = defaultdict(list)
    for f in json.loads((source_dir / "parks" / "wdpa_lka.geojson").read_text(encoding="utf8"))["features"]:
        p = f["properties"]
        if f["geometry"] and p["name_eng"] in {w for _, w in PARKS.values()} and p.get("desig_eng") in (
                "National Park", "Sanctuary"):  # Galway's Land and Horagolla are still filed as sanctuaries
            wdpa[p["name_eng"]].append(shape(f["geometry"]))
    park_rows = {r["park"]: r for r in _csv(source_dir / "extracted" / "sltda2023_t21a_wildlife_parks.csv")}
    candidates = sorted((p for p in park_rows if p in PARKS and p not in IN_WORLD_HERITAGE),
                        key=lambda p: -int(park_rows[p]["total_visitors"]))
    missing_parks = [PARKS[p][0] for p in candidates if not wdpa.get(PARKS[p][1])]
    candidates = [p for p in candidates if wdpa.get(PARKS[p][1])]  # Angammedilla has no WDPA polygon
    for k, park in enumerate(candidates[:PARK_TOP], 1):
        name, wdpa_name = PARKS[park]
        geom = shapely.union_all(wdpa[wdpa_name])
        cells = park_cells(geom, grid, owners, where)
        centre = geom.representative_point()
        r = park_rows[park]
        add("national_park", k, "park-" + re.sub(r"[^a-z]+", "-", park.lower()).strip("-"), name,
            name.replace(" National Park", ""), "natural", (centre.x, centre.y),
            {"visits": int(r["total_visitors"]), "foreign_visitors": int(r["foreign_visitors"]),
             "local_visitors": int(r["local_visitors"]), "year": 2023,
             "area_km2": round(geom.area * 111.32 ** 2 * math.cos(math.radians(centre.y)), 1)},
            cells=cells or None)

    enrol = {r["institution"]: int(r["undergraduates"]) for r in
             _csv(source_dir / "extracted" / "ugc2024_t3_02_undergraduate_enrolment.csv")
             if r["year"] == "2024" and r["undergraduates"]}
    points = _wikidata(source_dir, "universities")
    per_city, dropped, k = Counter(), [], 0
    for name in sorted((n for n in enrol if n in UNIVERSITIES), key=lambda n: -enrol[n]):
        if k == UNIVERSITY_TOP:
            break
        lonlat = points.get(UNIVERSITIES[name])
        at = where.place(*lonlat) if lonlat else None
        if at is None:
            continue
        if at["cbsa"] and per_city[at["cbsa"]] >= PER_CITY:
            dropped.append(name)
            continue
        per_city[at["cbsa"]] += 1
        k += 1
        add("research_university", k, "univ-lk-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-"), name,
            name.replace("University of ", "").replace(" University", ""), "university", lonlat,
            {"undergraduates": enrol[name], "year": 2024})
    print(f"    wonders: {len(out)} ({Counter(w['rule'] for w in out)}); cultural sites without a point: {skipped}; "
          f"universities dropped by the city cap: {dropped}")
    note = f" {', '.join(dropped)} stands in a city that already holds {PER_CITY} and is left out." if dropped else ""
    rank = {r: i for i, r in enumerate(("world_heritage", "landmark", "national_park", "research_university"))}
    return {
        "version": 1,
        "vintage": {"world_heritage": "UNESCO World Heritage List (open data, as retrieved)",
                    "cultural_sites": "SLTDA Annual Statistical Report 2023, Table 18(b) (Central Cultural Fund)",
                    "parks": "SLTDA Annual Statistical Report 2023, Table 21(a) (Department of Wildlife Conservation)",
                    "universities": "UGC Sri Lanka University Statistics 2024, Table 3-02"},
        "sources": ["unesco", "sltda", "wdpa", "ugc", "hot_osm", "wikidata"],
        "national": {"park_visits": sum(int(r["total_visitors"]) for r in park_rows.values()), "park_visits_year": 2023},
        "rules": [
            {"id": "world_heritage", "kind": "landmark", "kinds": ["natural", "landmark"], "listed": "UNESCO World Heritage Site",
             "text": "Every Sri Lankan property on UNESCO's World Heritage List (eight: six cultural, two natural). "
                     "The Central Highlands, a property of three parts, is drawn at its first-listed part, Horton "
                     "Plains. Ordered by name, not ranked."},
            {"id": "landmark", "kind": "landmark", "kinds": ["landmark"], "year": 2023, "measure": "visitors",
             "measure_name": "visitors",
             "text": f"The {CULTURAL_TOP} Central Cultural Fund ticketed sites with the most visitors in 2023 (SLTDA "
                     "Annual Statistical Report 2023, Table 18(b), local and foreign visitors), other than the sites "
                     f"inside a World Heritage property ({', '.join(in_whs)}), which that property stands for."},
            {"id": "national_park", "kind": "natural", "kinds": ["natural"], "year": 2023, "measure": "visits",
             "measure_name": "visitors",
             "text": f"The {PARK_TOP} national parks with the most visitors in 2023 (SLTDA, Table 21(a), from the "
                     "Department of Wildlife Conservation). Horton Plains is part of the Central Highlands World "
                     "Heritage property and is shown as that property. Hexes are the park's protected land (UNEP-WCMC "
                     "and IUCN, Protected Planet)."},
            {"id": "research_university", "kind": "university", "year": 2024, "measure": "undergraduates",
             "measure_name": "undergraduates",
             "text": f"The {UNIVERSITY_TOP} state universities with the most undergraduates in 2024 (UGC, Table 3-02; "
                     f"the Open University is not in the table), at most {PER_CITY} per city.{note}"},
        ],
        "wonders": sorted(out, key=lambda w: (rank[w["rule"]], w["rank"]))}


def short_name(name):
    for prefix in ("Sacred City of ", "Ancient City of ", "Old Town of "):
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name.replace(" and its Fortifications", "").replace(" of Sri Lanka", "").replace(" Forest Reserve", "")


def park_cells(geom, grid, owners, where):
    """Land hexes whose centre lies inside the park (lon/lat geometry)."""
    lon, lat = where.xy.lonlat(where.centres[:, 0], where.centres[:, 1])
    inside = shapely.contains_xy(geom, np.asarray(lon), np.asarray(lat))
    return sorted(int(c) for c in where.land[inside])


# ----------------------------------------------------------------------------------------- disasters.json
FIRST_YEAR, LAST_YEAR = 1974, 2020
TYPES = [  # DesInventar event names -> groups (as Canada's CDD groups); epidemics, animal attacks, accidents and
    # structural failures are left out, as are house fires ("FIRE"): they are not natural hazards
    ("flood", "Floods & heavy rain", ("FLOOD", "FLASH FLOOD", "URBAN FLOOD", "HEAVY RAINS")),
    ("hurricane", "Cyclones & storm surges", ("CYCLONE", "CYCLONE & FLOOD", "STORM", "SURGE")),
    ("severe_storm", "Strong winds, gales & lightning", ("STRONG WIND", "GALE", "LIGHTNING", "HAILSTORM", "TORNADO",
                                                         "TREE FALLEN")),
    ("landslide", "Landslides & rock falls", ("LANDSLIDE", "CUTTING FAILURE", "EARTH SLIP", "ROCK FALL",
                                              "LAND SUBSIDENCE", "Subsidence")),
    ("fire", "Forest fires", ("FOREST FIRE",)),
    ("other", "Drought, tsunami & coastal hazards", ("DROUGHT", "TSUNAMI", "TIDAL WAVE", "COASTLINE", "coastal erosion",
                                                     "SEDIMENTATION", "FROST")),
]
GROUP = {e: k for k, _, events in TYPES for e in events}


def disasters_doc(source_dir, states, props):
    rows = _csv(source_dir / "extracted" / "desinventar_by_district_year_event.csv")
    province_of = {p["adm2_pcode"]: p["adm1_pcode"] for p in props}
    abbr = {s["code"].replace("-", ""): s["abbr"] for s in states}
    keys = [k for k, _, _ in TYPES]
    by_province = defaultdict(lambda: {"events": 0, "deaths": 0, "count": Counter()})
    by_year = defaultdict(lambda: {"events": 0, "deaths": 0})
    national = {"events": 0, "deaths": 0, "affected": 0, "houses_destroyed": 0, "by_type": Counter()}
    for r in rows:
        year, group = int(r["year"]), GROUP.get(r["event"])
        if group is None or not FIRST_YEAR <= year <= LAST_YEAR or not r["adm2_pcode"]:
            continue
        n, deaths = int(r["records"]), int(r["deaths"])
        p = by_province[abbr[province_of[r["adm2_pcode"]]]]
        p["events"] += n
        p["deaths"] += deaths
        p["count"][group] += n
        by_year[year]["events"] += n
        by_year[year]["deaths"] += deaths
        national["events"] += n
        national["deaths"] += deaths
        national["affected"] += int(r["affected"])
        national["houses_destroyed"] += int(r["houses_destroyed"])
        national["by_type"][group] += n
    worst = sorted(((y, v["deaths"]) for y, v in by_year.items()), key=lambda t: -t[1])[:5]
    print(f"    disasters: {national['events']} records {FIRST_YEAR}-{LAST_YEAR}, {national['deaths']} deaths")
    return dict(
        version=1,
        vintage={"desinventar": f"DesInventar Sri Lanka, records {FIRST_YEAR}-{LAST_YEAR}"},
        sources=["desinventar"],
        cdd=dict(
            years=[FIRST_YEAR, LAST_YEAR], last_event=str(LAST_YEAR), unit="no costs recorded",
            rule=f"Records (fichas) of natural hazards in the DesInventar Sri Lanka database of the Disaster Management "
                 f"Centre, {FIRST_YEAR}-{LAST_YEAR}: one record per hazard event and place, so a cyclone that struck "
                 "ten divisions is ten records. Epidemics, animal attacks, house fires, accidents and structural "
                 "failures are left out. Recording was densest from 1974 to 2010 and thin after 2010: fewer records "
                 "in later years are a gap in recording, not fewer disasters. The database records no costs.",
            types=[dict(id=k, name=name, event_types=list(events)) for k, name, events in TYPES],
            provinces={a: dict(events=v["events"], deaths=v["deaths"], count={k: v["count"][k] for k in keys},
                               cost_cad={k: None for k in keys}) for a, v in sorted(by_province.items())},
            national=dict(events=national["events"], cost_cad=None, deaths=national["deaths"],
                          affected=national["affected"], houses_destroyed=national["houses_destroyed"],
                          by_type={k: national["by_type"][k] for k in keys},
                          by_year=[dict(year=y, events=by_year[y]["events"], deaths=by_year[y]["deaths"], cost_cad=None)
                                   for y in range(FIRST_YEAR, LAST_YEAR + 1)],
                          deadliest_years=[dict(year=y, deaths=d) for y, d in worst], costliest=[]),
            recent=[],
        ))


def division_records(source_dir, props):
    """{adm3: natural-hazard records 1974-2020} (DesInventar records with a DS division), for the Hazards lens."""
    out = Counter()
    for r in _csv(source_dir / "extracted" / "desinventar_by_year_event_place.csv"):
        if r["adm3_pcode"] and GROUP.get(r["event"]) and FIRST_YEAR <= int(r["year"]) <= LAST_YEAR:
            out[r["adm3_pcode"]] += int(r["records"])
    return {p["adm3_pcode"]: out.get(p["adm3_pcode"], 0) for p in props}


# --------------------------------------------------------------------------------------------- build hook
def write_layers(write, source_dir, grid, xy, owners, states, county, counties, places, props):
    where = Places(grid, xy, owners, states, county, counties, places)
    write("infrastructure", infrastructure_doc(source_dir, grid, xy, owners, where))
    write("wonders", wonders_doc(source_dir, where, grid, owners))
    write("disasters", disasters_doc(source_dir, states, props))
