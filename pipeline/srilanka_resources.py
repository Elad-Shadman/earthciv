"""Resources and land for the Sri Lanka edition: resources.json, and the `energy` and `land` fields of states.json.
Called from pipeline/srilanka.py (`resources_doc`, `state_fields`).

Contracts: docs/DATA_CONTRACTS.md (resources.json, states.json `land` / `energy`); the worked example is
pipeline/malaysia_resources.py. Every site is a published row placed at a published point:

* Power stations: capacities from the Ceylon Electricity Board's Sales and Generation Data Book 2024 (CEB units
  grouped into stations by their CEB code), every station of MIN_PLANT_MW or more; the position is the point WRI's
  Global Power Plant Database or Wikidata gives for the same station (STATIONS names the record). A station with no
  such point is counted in the summary note, not drawn.
* Mines, quarries and salterns: the USGS Minerals Yearbook 2024 facilities table, placed at the OpenStreetMap place
  (or Wikidata mine) its location names (MINES).
* Plantation and paddy districts: tea, rubber and coconut hectares by district (DCS, Economic Census 2013/14, printed
  as 2014) and paddy harvested in Maha 2023/24 (DCS), one site per district above a floor, on a hex of the district
  near its centre.
"""

from __future__ import annotations

import csv
import json
import math
import re
import zipfile
from collections import Counter, defaultdict

import numpy as np

MIN_PLANT_MW = 10  # Sri Lanka's grid is ~5 GW: Malaysia's 25 MW floor would leave out most wind farms and hydro
SHORE_KM = 9

# CEB data book station (grouped by CEB code for CEB plants, or the private plant's name) -> where its point comes
# from: ("wri", name in wri_plants.csv) or ("wikidata", label in wikidata/power_stations.json). Checked by name only;
# WRI's Old Laxapana point (9.92 N, in the sea off Jaffna) is a typo, so Wikidata's is used.
STATIONS = {
    "LAX": ("Old Laxapana", ("wikidata", "Old Laxapana Power Station")),
    "N/LAX": ("New Laxapana", ("wikidata", "New Laxapana Power Station")),
    "WPS": ("Wimalasurendra", ("wri", "Wimalasurendra")),
    "CAN": ("Canyon", ("wri", "Canyon")),
    "POL": ("Polpitiya", ("wikidata", "Polpitiya Power Station")),
    "BRD": ("Broadlands", ("wri", "Broadlands")),
    "SW": ("Samanalawewa", ("wri", "Samanala")),
    "KOT": ("Kotmale", ("wri", "Kotmale")),
    "UKHP": ("Upper Kotmale", ("wri", "Upper Kotmale")),
    "VIC": ("Victoria", ("wri", "Victoria")),
    "RAD": ("Randenigala", ("wri", "Randenigala")),
    "RAT": ("Rantambe", ("wri", "Rantembe")),
    "UKU": ("Ukuwela", ("wri", "Ukuwela")),
    "BOW": ("Bowatenna", ("wri", "Bowatenna")),
    "KK": ("Kukule Ganga", ("wikidata", "Kukule Ganga Power Station")),
    "UMA": ("Uma Oya", ("wikidata", "Uma Oya Hydropower Complex")),
    "LVPP": ("Lakvijaya (Norochcholai)", ("wri", "Lakvijaya")),
    "KEL": ("Kelanitissa", ("wri", "CEB Kelantitissa")),
    "SPPS": ("Sapugaskanda", ("wri", "Sapugaskanda")),
    "BMPP": ("Barge-mounted power plant, Colombo Port", ("wikidata", "Colombo Port Power Station")),
    "UTHURU JANANI": ("Uthuru Janani", ("wri", "Uthuru Janani")),
    "MANNAR WIND": ("Mannar wind farm (Thambapavani)", ("wikidata", "Thambapavani Wind Farm")),
    "WEST COAST POWER (PVT) LTD": ("Yugadanavi (West Coast Power)", ("wikidata", "Yugadanavi Power Station")),
    "SOBADHANAVI": ("Sobadhanavi", ("wikidata", "Sobadhanavi Power Station")),
    "MORAGAHAKANDA PHASE I": ("Moragahakanda", ("wri", "Moragahakanda")),
    "MAMPURY I": ("Mampuri I", ("wri", "Mampuri-I")),
    "MAMPURY II": ("Mampuri II", ("wri", "Mampuri-II")),
    "MAMPURY III": ("Mampuri III", ("wri", "Mampuri-III")),
    "SEGUWANTHIVU": ("Seguwantivu", ("wri", "Seguwantivu")),
    "VIDATAMUNAI": ("Vidatamunai", ("wri", "Vidatamunai")),
    "NIRMALAPURA": ("Nirmalapura", ("wri", "Nirmalapura")),
    "MADURANKULIYA": ("Madurankuliya", ("wri", "Madurankuliya")),
    "UPPUDALUWA": ("Uppudaluwa", ("wri", "Uppudaluwa")),
    "PULOPPALAI": ("Pooneryn Pollupalai", ("wri", "Pollupalai")),
    "VALLIMUNAI": ("Vallimunai", ("wri", "Vallimunai")),
    "SAGA (BARUTHANKANDA)": ("Saga solar (Baruthankanda)", ("wri", "Sagasolar")),
    "SOLAR ONE CEYLON POWER": ("Solar One Ceylon", ("wikidata", "Solar One Ceylon Power Station")),
}
# CEB codes printed per unit, grouped into one station (Kelanitissa's four plants share one site; Sapugaskanda A and B)
CEB_GROUPS = {"KCCP": "KEL", "KCCPS 2": "KEL", "KPS (GT 7)": "KEL", "KPS (Small GT)": "KEL",
              "SPPS (Diesel) A": "SPPS", "SPPS (Diesel) B": "SPPS"}
FUELS = {  # CEB data book type -> (type id, name, colour, icon, emoji)
    "CEB hydro": ("hydro", "Hydro power station", "#3fa7d6", "r-hydro", "💧"),
    "Private mini hydro": ("hydro", "Hydro power station", "#3fa7d6", "r-hydro", "💧"),
    "CEB coal": ("coal_plant", "Coal power station", "#92999d", "r-coal_plant", "🏭"),
    "CEB thermal oil": ("oil_plant", "Oil power station", "#b58467", "r-gas_plant", "🛢️"),
    "Private thermal": ("oil_plant", "Oil power station", "#b58467", "r-gas_plant", "🛢️"),
    "CEB wind": ("wind", "Wind farm", "#72c5b2", "r-wind", "🌬️"),
    "Private wind": ("wind", "Wind farm", "#72c5b2", "r-wind", "🌬️"),
    "Private solar": ("solar", "Solar power station", "#e1a64f", "r-solar", "☀️"),
    "Private dendro": ("biomass", "Biomass power station", "#8fab63", "r-gas_plant", "🌿"),
    "Private biomass": ("biomass", "Biomass power station", "#8fab63", "r-gas_plant", "🌿"),
    "Private municipal waste": ("biomass", "Biomass power station", "#8fab63", "r-gas_plant", "🌿"),
}
PLANT_NOTE = ("Installed capacity of {floor} MW or more as the Ceylon Electricity Board's Sales and Generation Data Book "
              "2024 lists it (CEB stations and private power producers), at the point WRI's Global Power Plant "
              "Database or Wikidata gives for the same station. Stations with no published point are not drawn.")

# USGS 2024 facilities -> (site name, type, place to look up in OSM ("osm", name, adm2) or Wikidata mines label).
MINES = [
    ("Bogala Mine", "graphite", "Bogala graphite mine", ("wikidata", "Bogala Graphite Mine")),
    ("Kahatagaha Mine", "graphite", "Kahatagaha graphite mine", ("wikidata", "Kahatagaha Graphite Mines")),
    ("Ragedara Mine", "graphite", "Ragedara graphite mine (Melsiripura)", ("osm", "Mælsiripura", "LK61")),
    ("Karasnagala Mine", "graphite", "Karasnagala graphite mine", ("osm", "Karasnagala", "LK12")),
    ("Mine in Balagoda", "gems", "Balangoda gem fields", ("osm", "Balangoda", "LK91")),
    ("Mine in Ratnapura", "gems", "Ratnapura gem fields", ("osm", "Ratnapura", "LK91")),
    ("Mines in Elahera", "gems", "Elahera gem fields", ("osm", "Elahera", "LK72")),
    ("Mine in Kamburupitiya", "gems", "Kamburupitiya gem fields", ("osm", "Kamburupitiya", "LK32")),
    ("Mine in Moneragala", "gems", "Monaragala gem fields", ("osm", "Monaragala", "LK82")),
    ("Mine in Okkampitiya", "gems", "Okkampitiya gem fields", ("osm", "Okkampitiya", "LK82")),
    ("Quarry in Eppawala", "phosphate", "Eppawala phosphate deposit", ("osm", "Eppawala", "LK71")),
    ("Mine in Pulmoddai", "mineral_sands", "Pulmoddai mineral sands", ("osm", "Pulmoddai", "LK53")),
    ("Maha Lewaya saltern", "salt", "Maha Lewaya saltern (Hambantota)", ("osm", "Hambantota", "LK33")),
    ("Puttalam saltern", "salt", "Puttalam saltern", ("osm", "Puttalam", "LK62")),
    ("Bata-Atha salterns", "salt", "Bata-Atha salterns (Ranna)", ("osm", "Ranna", "LK33")),
    ("Mine in Meetiyagoda", "kaolin", "Meetiyagoda kaolin mine", ("osm", "Meetiyagoda", "LK31")),
]
MINE_TYPES = {
    "graphite": ("Graphite mine", "#5b5f66", "r-coal", "✏️", "t"),
    "gems": ("Gem mining area", "#c04f8a", "r-gold", "💎", None),
    "phosphate": ("Phosphate deposit", "#b9a36a", "r-mine", "⛏️", "t"),
    "mineral_sands": ("Mineral sands (ilmenite, rutile, zircon)", "#a68c6d", "r-mine", "⛏️", "t"),
    "salt": ("Saltern", "#e8e8e8", "r-salt", "🧂", "t"),
    "kaolin": ("Kaolin mine", "#d8d0c0", "r-mine", "⛏️", "t"),
}
MINE_NOTE = ("A mine, quarry or saltern in the USGS Minerals Yearbook 2024 (The Mineral Industry of Sri Lanka, Table 2), "
             "at the town its location names (OpenStreetMap) or the mine's Wikidata point. Value: annual capacity in "
             "metric tons as USGS gives it ({e} = estimated). The six gem areas share one capacity of 14.5 million "
             "carats (the National Gem and Jewellery Authority's licensed mines), so they carry no value each.")

# District crops: (type id, name, colour, emoji, column or "paddy", floor in hectares)
CROPS = [
    ("tea", "Tea estates", "#5f8f3a", "🍵", "tea_ha_2014", 10_000),
    ("rubber", "Rubber plantations", "#8f7a5a", "🌳", "rubber_ha_2014", 10_000),
    ("coconut", "Coconut plantations", "#7bb26a", "🥥", "coconut_ha_2014", 20_000),
    ("paddy", "Paddy fields", "#c8c25a", "🌾", "paddy", 40_000),
]
CROP_NOTE = {
    "tea_ha_2014": "Hectares of tea in the district in the Economic Census 2013/14 (DCS, Statistical Abstract 2025 "
                   "Table 5.2, printed as 2014); districts with at least {floor:,} ha.",
    "rubber_ha_2014": "Hectares of rubber in the district in the Economic Census 2013/14 (DCS, Statistical Abstract 2025 "
                      "Table 5.2); districts with at least {floor:,} ha.",
    "coconut_ha_2014": "Hectares of coconut in the district in the Economic Census 2013/14 (DCS, Statistical Abstract "
                       "2025 Table 5.2); districts with at least {floor:,} ha.",
    "paddy": "Hectares of paddy harvested in the district in the Maha season 2023/24 (DCS, Statistical Abstract 2025 "
             "Table 5.4), with the season's production (Table 5.20); districts with at least {floor:,} ha.",
}


def _csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _point(text):
    lon, lat = map(float, re.findall(r"-?\d+\.?\d*", text)[:2])
    return lon, lat


class Positions:
    """Published points by name: WRI plants (Sri Lanka), Wikidata power stations and mines, OSM places."""

    def __init__(self, source_dir):
        self.wri = {r["name"]: (float(r["longitude"]), float(r["latitude"])) for r in _csv(source_dir / "wri_plants.csv")
                    if r["country"] == "LKA"}
        self.wikidata = {}
        for name in ("power_stations", "mines"):
            for b in json.loads((source_dir / "wikidata" / f"{name}.json").read_text(encoding="utf8"))["results"]["bindings"]:
                if "coord" in b:
                    self.wikidata.setdefault(b["itemLabel"]["value"], _point(b["coord"]["value"]))
        with zipfile.ZipFile(source_dir / "osm" / "hotosm_lka_populated_places_osm_geojson.zip") as z:
            data = json.loads(z.read("populated_places.geojson"))
        self.osm = defaultdict(list)
        for f in data["features"]:
            p = f["properties"]
            if f["geometry"] and f["geometry"]["type"] == "Point":
                for n in {p.get("name"), p.get("name_en")} - {None}:
                    self.osm[n, p.get("adm2_pcode")].append((p.get("place"), tuple(f["geometry"]["coordinates"])))

    def find(self, ref):
        kind = ref[0]
        if kind == "wri":
            return self.wri.get(ref[1])
        if kind == "wikidata":
            return self.wikidata.get(ref[1])
        hits = self.osm.get((ref[1], ref[2]))
        if not hits:
            return None
        rank = {"city": 0, "town": 1, "village": 2, "hamlet": 3}
        return min(hits, key=lambda h: rank.get(h[0], 9))[1]


def power_stations(source_dir):
    """[(type, station key, capacity MW, commissioned, CEB type)] from the CEB 2024 data book, CEB units grouped."""
    rows = _csv(source_dir / "extracted" / "ceb2024_power_stations.csv")
    stations = {}
    for r in rows:
        if r["type"] == "CEB wind":
            key = "MANNAR WIND"
        elif r["type"].startswith("CEB"):
            key = CEB_GROUPS.get(r["ceb_code"], r["ceb_code"])
            if key == "DPP KPS":  # two different small plants share this code
                key = r["station"].split(" - ")[0].strip()
        else:
            key = r["station"].strip()
        s = stations.setdefault(key, {"mw": 0.0, "type": r["type"], "years": []})
        s["mw"] += float(r["capacity_mw"])
        year = re.findall(r"(?:19|20)\d\d", r["commissioned"] or "")
        if year:
            s["years"].append(int(year[0]))
    return stations


class Land:
    """Nearest land hex of a point, from the hexes' centres (km, map frame)."""

    def __init__(self, grid, owners):
        self.cells = np.array([i for i, o in enumerate(owners) if o >= 0])
        self.centres = np.array([grid.center(*grid.col_row(int(i))) for i in self.cells])
        self.grid, self.owners = grid, owners

    def place(self, x, y):
        cell = self.grid.cell_at(x, y)
        if cell >= 0 and self.owners[cell] >= 0:
            return cell, round(x, 1), round(y, 1), False
        d = np.hypot(self.centres[:, 0] - x, self.centres[:, 1] - y)
        k = int(d.argmin())
        cell = int(self.cells[k])
        return cell, *(round(float(v), 1) for v in self.grid.center(*self.grid.col_row(cell))), d[k] > SHORE_KM


def summarize(items, types, note):
    def blank(t):
        return {"count": 0, "value": 0.0 if t["unit"] else None, "unit": t["unit"]}

    national = {key: blank(t) for key, t in types.items()}
    states = {}
    for it in items:
        t = types[it["type"]]
        for row in (national[it["type"]], states.setdefault(it["state"], {}).setdefault(it["type"], blank(t))):
            row["count"] += 1
            if row["value"] is not None and it["value"] is not None:
                row["value"] += it["value"]
    for rows in [national, *states.values()]:
        for row in rows.values():
            if isinstance(row["value"], float):
                row["value"] = round(row["value"], 1)
    return {"note": note, "national": national, "states": dict(sorted(states.items()))}


def resources_doc(source_dir, grid, xy, owners, states, county, props, places):
    land = Land(grid, owners)
    where = Positions(source_dir)
    types, items, unplaced = {}, [], []

    def add_type(key, name, colour, icon, emoji, description, source_id, category, unit=None):
        types.setdefault(key, {"id": key, "name": name, "category": category, "emoji": emoji, "icon": icon,
                               "color": colour, "unit": unit, "description": description, "source": source_id})

    def add(key, name, lonlat, value, detail):
        cell, x, y, away = land.place(*(float(v) for v in xy(*lonlat)))
        if away:
            detail += "; shown on the nearest land hex"
        items.append({"type": key, "name": name, "x": x, "y": y, "cell": cell, "value": value, "detail": detail,
                      "state": states[owners[cell]]["abbr"], "cbsa": None})

    total_mw, drawn_mw = 0.0, 0.0
    for key, s in sorted(power_stations(source_dir).items(), key=lambda kv: -kv[1]["mw"]):
        total_mw += s["mw"]
        if s["mw"] < MIN_PLANT_MW:
            continue
        tid, tname, colour, icon, emoji = FUELS[s["type"]]
        name, ref = STATIONS.get(key, (key.title(), None))
        lonlat = where.find(ref) if ref else None
        if lonlat is None:
            unplaced.append(f"{name} ({s['mw']:g} MW)")
            continue
        add_type(tid, tname, colour, icon, emoji, PLANT_NOTE.format(floor=MIN_PLANT_MW), "ceb", "energy", "MW")
        owner = "CEB" if s["type"].startswith("CEB") else "private power producer"
        since = f"since {min(s['years'])}" if s["years"] else ""
        add(tid, name, lonlat, round(s["mw"], 1), " · ".join(filter(None, [s["type"].replace("CEB ", "").replace(
            "Private ", "").capitalize(), owner, since])))
        drawn_mw += s["mw"]

    facilities = _csv(source_dir / "extracted" / "usgs2024_mineral_facilities.csv")
    by_facility = defaultdict(list)
    for r in facilities:
        by_facility[r["facility"]].append(r)
    for facility, kind, name, ref in MINES:
        rows = by_facility.get(facility)
        if not rows:
            raise ValueError(f"USGS facility {facility!r} is not in the table")
        lonlat = where.find(ref)
        if lonlat is None:
            unplaced.append(name)
            continue
        tname, colour, icon, emoji, unit = MINE_TYPES[kind]
        add_type(kind, tname, colour, icon, emoji, MINE_NOTE, "usgs_minerals", "mineral", unit)
        if kind == "gems":
            value = None
        else:
            caps = [float(r["capacity"]) for r in rows if r["capacity"] and r["unit"] == "t"]
            value = max(caps) if caps else None
        commodities = sorted({r["commodity"].split(":")[-1].split(",")[0].strip() for r in rows})
        est = any(r["capacity_estimated"] == "True" for r in rows)
        add(kind, name, lonlat, value, f"{', '.join(commodities)}; USGS 2024" + (" (capacity estimated)" if est else ""))

    plant = {r["adm2_pcode"]: r for r in _csv(source_dir / "extracted" / "abstract_5_2_tea_rubber_coconut_district.csv")}
    paddy = {r["pcode"]: float(r["harvested_total_ha"]) for r in _csv(
        source_dir / "extracted" / "abstract_5_4_paddy_extent_district.csv")
        if r["season"] == "Maha" and r["year"] == "2023/2024" and r["harvested_total_ha"]}
    rice = {r["pcode"]: r["production_thousand_t"] for r in _csv(
        source_dir / "extracted" / "abstract_5_20_paddy_production_district.csv")
        if r["season"] == "Maha" and r["year"] == "2023/2024"}
    district_cells = defaultdict(list)
    for cell, k in enumerate(county):
        if k >= 0 and owners[cell] >= 0:
            district_cells[props[k]["adm2_pcode"]].append(cell)
    names = {p["adm2_pcode"]: p["adm2_name"] for p in props}
    for d, cells in sorted(district_cells.items()):
        centre = np.mean([grid.center(*grid.col_row(c)) for c in cells], axis=0)
        ordered = sorted(cells, key=lambda c: math.dist(grid.center(*grid.col_row(c)), centre))
        used = 0
        for key, tname, colour, emoji, column, floor in CROPS:
            ha = paddy.get(d) if column == "paddy" else (float(plant[d][column]) if plant[d][column] else None)
            if ha is None or ha < floor:
                continue
            cell = ordered[min(used, len(ordered) - 1)]
            used += 1
            add_type(key, tname, colour, f"r-{key}", emoji, CROP_NOTE[column].format(floor=floor), "abstract", "agri",
                     "ha")
            x, y = grid.center(*grid.col_row(cell))
            detail = (f"Maha 2023/24: {ha:,.0f} ha harvested, {float(rice[d]):,.1f} thousand t"
                      if column == "paddy" else f"{ha:,.0f} ha (Economic Census 2013/14)")
            items.append({"type": key, "name": f"{names[d]} District", "x": round(x, 1), "y": round(y, 1),
                          "cell": cell, "value": round(ha), "detail": detail,
                          "state": states[owners[cell]]["abbr"], "cbsa": None})

    owner_of = {}
    for c in places:  # biggest first
        for cell in c.get("footprint") or []:
            owner_of.setdefault(cell, c["id"])
    for it in items:
        it["cbsa"] = owner_of.get(it["cell"])
    rank = {"energy": 0, "mineral": 1, "agri": 2}
    ordered = dict(sorted(types.items(), key=lambda kv: rank[kv[1]["category"]]))
    print(f"    {len(items)} resource sites ({Counter(i['type'] for i in items)}); {drawn_mw:.0f} of {total_mw:.0f} MW "
          f"drawn; not placed: {unplaced}")
    return {"types": list(ordered.values()), "items": items, "summary": summarize(
        items, ordered,
        f"Power stations of {MIN_PLANT_MW} MW or more in the CEB data book 2024 that have a published point "
        f"({drawn_mw:,.0f} of the book's {total_mw:,.0f} MW; not drawn for want of a point: {', '.join(unplaced)}), "
        "mines, quarries and salterns from the USGS Minerals Yearbook 2024, and districts with large tea, rubber, "
        "coconut or paddy areas (DCS). Totals are of the mapped sites only."),
        "unplaced": unplaced, "capacity_total_mw": round(total_mw, 1)}


LAND_SHARES = ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")


def state_fields(state_data, states, owners, pct, cover, resources):
    """Add `energy` and `land` to each province row (states.json), as the other builders do."""
    capacity, sites = defaultdict(Counter), defaultdict(Counter)
    mw_types = [t["id"] for t in resources["types"] if t["unit"] == "MW"]
    for it in resources["items"]:
        if it["type"] in mw_types:
            capacity[it["state"]][it["type"]] += it["value"]
            sites[it["state"]][it["type"]] += 1
    cells = defaultdict(list)
    for cell, o in enumerate(owners):
        if o >= 0:
            cells[o].append(cell)
    for i, row in enumerate(state_data):
        by_type = {t: round(capacity[row["abbr"]][t], 1) for t in mw_types}
        row["energy"] = {"unit": "MW", "total": round(sum(by_type.values()), 1), "by_type": by_type,
                         "sites": {t: sites[row["abbr"]][t] for t in mw_types},
                         "note": f"Only the mapped stations of {MIN_PLANT_MW} MW or more (CEB data book 2024), not "
                                 "the province's total generating capacity."}
        sampled = [c for c in cells[i] if cover[c]]
        row["land"] = ({k: None if k == "pasture" else round(sum(pct[k][c] for c in sampled) / len(sampled) / 100, 3)
                        for k in LAND_SHARES} if sampled else None)
