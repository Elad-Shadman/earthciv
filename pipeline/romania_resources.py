"""Resources of the Romania edition: resources.json and the `energy` field of states.json. Called from
pipeline/romania.py; docs/ROMANIA.md gives every rule. The worked example is pipeline/malaysia_resources.py.

* Power plants: the JRC Open Power Plants Database (European Commission, v1.0, 2019), units summed into plants of
  25 MW or more. Its positions are not always right (it puts the Stejaru hydro station at Bicaz in Constanța county), so
  each plant's point is checked against two other sources, the WRI Global Power Plant Database and Wikidata's power
  stations: a point is kept when one of them has a power station within CONFIRM_KM. Otherwise the plant moves to the
  WRI point of the same name if Wikidata confirms that one; if nothing confirms it, it is left out and the build says so.
* Oil and gas fields and mines: Wikidata items in Romania with coordinates. Not an inventory: few have open points.
"""

from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict

from . import romania_wikidata as wd
from .malaysia_layers import Places
from .malaysia_resources import WRI_URL, summarize

JRC_FILE = "jrc/jrc_ppdb.zip"
JRC_URL = "https://zenodo.org/api/records/3574566/files/JRC-PPDB-OPEN.ver1.0.zip/content"
MIN_PLANT_MW = 25  # as the other editions
CONFIRM_KM = 10  # a plant's point stands when WRI or Wikidata has a power station this close

FUELS = {  # JRC type_g -> resource type
    "Nuclear": "nuclear", "Fossil Gas": "gas_plant", "Fossil Brown coal/Lignite": "coal_plant",
    "Fossil Hard coal": "coal_plant", "Fossil Coal-derived gas": "coal_plant", "Fossil Oil": "oil_plant",
    "Hydro Water Reservoir": "hydro", "Hydro Run-of-river and poundage": "hydro",
    "Hydro Pumped Storage": "hydro", "Wind Onshore": "wind", "Solar": "solar", "Biomass": "biomass",
}
TYPES = {  # id -> (name, colour, icon, emoji, category, unit)
    "nuclear": ("Nuclear power plant", "#e8d44d", "r-nuclear", "☢️", "energy", "MW"),
    "hydro": ("Hydro power plant", "#3fa7d6", "r-hydro", "💧", "energy", "MW"),
    "coal_plant": ("Coal power plant", "#5a5a5a", "r-coal_plant", "🏭", "energy", "MW"),
    "gas_plant": ("Gas power plant", "#f08a24", "r-gas_plant", "⚡", "energy", "MW"),
    "oil_plant": ("Oil power plant", "#b58467", "r-gas_plant", "🛢️", "energy", "MW"),
    "wind": ("Wind farm", "#9fd8cb", "r-wind", "🌬️", "energy", "MW"),
    "solar": ("Solar park", "#ffc93c", "r-solar", "☀️", "energy", "MW"),
    "biomass": ("Biomass power plant", "#8fab63", "r-gas_plant", "🌿", "energy", "MW"),
    "oil": ("Oil field", "#3a2f2a", "r-oil", "🛢️", "energy", None),
    "gas": ("Gas field", "#8fb3c9", "r-gas", "🔥", "energy", None),
    "coal_mine": ("Coal mine", "#4a4038", "r-coal_mine", "⛏️", "mineral", None),
    "salt": ("Salt mine", "#d9d4c7", "r-lead_zinc", "🧂", "mineral", None),
    "gold": ("Gold mine", "#d4af37", "r-gold", "🥇", "mineral", None),
    "copper": ("Copper mine", "#b87333", "r-copper", "🥉", "mineral", None),
    "uranium": ("Uranium mine", "#6fcf3f", "r-uranium", "⚛️", "mineral", None),
    "iron": ("Iron mine", "#8a4b2a", "r-iron", "⛓️", "mineral", None),
    "mine": ("Mine", "#7d8a99", "r-lead_zinc", "🪨", "mineral", None),
}
PLANT_NOTE = ("Plants of at least 25 MW in the JRC Open Power Plants Database (European Commission, v1.0, status of "
              "2019), units summed; positions checked against WRI and Wikidata. Plants closed since 2019 are still "
              "shown, and most of Romania's wind and solar parks are not in the database.")
FIELD_NOTE = ("Named oil and gas fields that Wikidata places in Romania with coordinates. Not an inventory: most of "
              "Romania's fields have no open coordinates.")
MINE_NOTE = ("Named mines that Wikidata places in Romania with coordinates, many of them closed or now museums. Not "
             "an inventory: Romania publishes no open list of mines with positions.")
# What a mine digs, from its Wikidata class or product label (Romanian or English) -> type.
MINE_KIND = [(r"\bsare\b|salt|clorur|halit", "salt"), (r"carbune|coal|lignit|huil", "coal_mine"),
             (r"cupru|copper", "copper"), (r"\baur\b|gold", "gold"), (r"uraniu|uranium", "uranium"),
             (r"\bfier\b|iron", "iron")]
NOT_A_MINE = r"cariera|quarry"  # quarries are left out: Wikidata's few are not a fair sample of them


def register_inputs(source):
    source("jrc_plants", "JRC Open Power Plants Database (JRC-PPDB-OPEN)", "European Commission, Joint Research Centre",
           "https://data.jrc.ec.europa.eu/dataset/9810feeb-f062-49cd-8e76-8d8cfd488a05", "CC BY 4.0", "v1.0 (2019)",
           ["Power plants", "Energy capacity of counties"],
           "Power generating units in the EU with their capacity, technology and position (ENTSO-E transparency "
           "data completed by the JRC). Units of a plant are summed; plants of 25 MW or more are shown.",
           {JRC_FILE: JRC_URL})
    source("wri_plants", "Global Power Plant Database", "World Resources Institute",
           "https://datasets.wri.org/datasets/global-power-plant-database", "CC BY 4.0", "v1.3.0",
           ["Check of power plant positions"],
           "Used only to check the JRC positions: a JRC plant with no WRI or Wikidata power station near it is moved "
           "to WRI's point of the same name, or left out.", {"wri_plants.csv": WRI_URL})
    source("wikidata_power", "Wikidata: power stations in Romania", "Wikidata contributors",
           "https://www.wikidata.org/", "CC0", "Query result at build time", ["Check of power plant positions"],
           "Every item in Romania with coordinates that is a power station of any kind.", {"wd_power.csv": wd.POWER})
    source("wikidata_mines", "Wikidata: mines, oil fields and gas fields in Romania", "Wikidata contributors",
           "https://www.wikidata.org/", "CC0", "Query result at build time", ["Mines", "Oil and gas fields"],
           "Items in Romania with coordinates that are mines (with what they produce, when stated) or oil and gas "
           "fields.", {"wd_mines.csv": wd.MINES, "wd_fields.csv": wd.FIELDS})


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def name_key(name):
    """The distinctive part of a plant name: 'HPP Stejaru' and 'Stejaru hydro power station' -> 'stejaru'."""
    words = re.sub(r"\b(tpp|hpp|npp|wpp|cet|cte|che|uhe|sc|sa|ccgt|cccc|power|station|plant|thermal|hydro|wind|farm|"
                   r"park|centrala|termocentrala|hidrocentrala|electrica|i|ii|iii|petrom)\b", " ", fold(name))
    words = [w for w in re.findall(r"[a-z]+", words) if len(w) > 2]
    return words[0] if words else fold(name)


def km(lon0, lat0, lon1, lat1):
    x = math.radians(lon1 - lon0) * math.cos(math.radians((lat0 + lat1) / 2))
    return 6371 * math.hypot(x, math.radians(lat1 - lat0))


def jrc_plants(source_dir):
    """[(name, type, mw, lon, lat, years)] for Romanian plants of MIN_PLANT_MW or more, units summed by plant."""
    z = zipfile.ZipFile(source_dir / JRC_FILE)
    rows = [r for r in csv.DictReader(io.TextIOWrapper(z.open("JRC_OPEN_UNITS.csv"), encoding="utf-8"))
            if r["country"] == "Romania" and r["status_g"] == "COMMISSIONED"]
    plants = defaultdict(list)
    for r in rows:
        if r["type_g"] not in FUELS:
            raise ValueError(f"unknown JRC technology {r['type_g']!r} ({r['name_p']})")
        plants[" ".join(r["name_p"].split())].append(r)
    out = []
    for name, units in plants.items():
        mw = sum(float(u["capacity_g"] or 0) for u in units)
        if mw < MIN_PLANT_MW:
            continue
        by_type = Counter()
        for u in units:
            by_type[FUELS[u["type_g"]]] += float(u["capacity_g"] or 0)
        lon = sum(float(u["lon"]) for u in units) / len(units)
        lat = sum(float(u["lat"]) for u in units) / len(units)
        years = sorted({u["year_commissioned"] for u in units if u["year_commissioned"] and u["year_commissioned"] > "1900"})
        out.append((name, by_type.most_common(1)[0][0], round(mw), lon, lat, years))
    return out


def checked_plants(source_dir):
    """JRC plants whose points another source confirms (moved or dropped otherwise), and the log of what changed."""
    wri = [(r["name"], float(r["longitude"]), float(r["latitude"]))
           for r in csv.DictReader((source_dir / "wri_plants.csv").open(encoding="utf-8-sig")) if r["country"] == "ROU"]
    wiki = [(r["lon"], r["lat"]) for r in wd.rows("wd_power.csv") if r["lon"] is not None]

    def near(lon, lat, points):
        return any(km(lon, lat, p[-2], p[-1]) <= CONFIRM_KM for p in points)

    out, moved, dropped = [], [], []
    for name, kind, mw, lon, lat, years in jrc_plants(source_dir):
        if near(lon, lat, wri) or near(lon, lat, wiki):
            out.append((name, kind, mw, lon, lat, years))
            continue
        same = [(n, x, y) for n, x, y in wri if name_key(n) == name_key(name) and near(x, y, wiki)]
        if same:
            _, x, y = same[0]
            moved.append(f"{name} ({km(lon, lat, x, y):.0f} km)")
            out.append((name, kind, mw, x, y, years))
        else:
            dropped.append(f"{name} ({mw} MW)")
    return out, moved, dropped


def rough(lon, lat):
    """A point given to a tenth of a degree or worse (Ditrău mine at 25.0, 46.0 is 90 km off): not a position."""
    return all(abs(v * 10 - round(v * 10)) < 1e-9 for v in (lon, lat))


def mine_sites():
    out, rejected, items = [], [], {}
    for r in wd.rows("wd_mines.csv"):  # one row per product: gather them
        if r["label"] and r["lon"] is not None:
            item = items.setdefault(r["qid"], dict(r, products=[]))
            if r.get("productLabel") and r["productLabel"] not in item["products"]:
                item["products"].append(r["productLabel"])
    for r in items.values():
        r["productLabel"] = ", ".join(r["products"])
        what = fold(" ".join(filter(None, [r.get("typeLabel"), r["productLabel"], r["label"]])))
        if re.search(NOT_A_MINE, what) or r["label"].startswith("Exploatare de sare"):
            continue  # a quarry, or a generic label ("salt working") that names no place
        if rough(r["lon"], r["lat"]):
            rejected.append(r["label"])
            continue
        kind = next((k for pattern, k in MINE_KIND if re.search(pattern, what)), "mine")
        detail = " · ".join(filter(None, [r.get("typeLabel"), r.get("productLabel")]))
        out.append((kind, r["label"], r["lon"], r["lat"], detail))
    if rejected:
        print(f"    mines left out for a rounded point: {rejected}")
    return out


def field_sites():
    out, seen = [], set()
    for r in wd.rows("wd_fields.csv"):
        if not r["label"] or r["lon"] is None or r["qid"] in seen or rough(r["lon"], r["lat"]):
            continue
        seen.add(r["qid"])
        kind = "gas" if re.search(r"gas|gaz", fold(r.get("typeLabel") or "")) else "oil"  # "câmp de gaze naturale"
        out.append((kind, r["label"], r["lon"], r["lat"], r.get("typeLabel") or ""))
    return out


def resources_doc(source_dir, where: Places):
    types, items, skipped = {}, [], []

    def add(kind, name, lon, lat, value, detail, source_id, note):
        at = where.place(lon, lat)
        if at is None:
            skipped.append(name)
            return
        t = TYPES[kind]
        types.setdefault(kind, {"id": kind, "name": t[0], "category": t[4], "emoji": t[3], "icon": t[2], "color": t[1],
                                "unit": t[5], "description": note, "source": source_id})
        items.append({"type": kind, "name": name, "x": at["x"], "y": at["y"], "cell": at["cell"], "value": value,
                      "detail": detail, "state": at["state"], "cbsa": at["cbsa"]})

    plants, moved, dropped = checked_plants(source_dir)
    note = PLANT_NOTE + (f" Left out because neither WRI nor Wikidata confirms the JRC position: {', '.join(dropped)}."
                         if dropped else "")
    for name, kind, mw, lon, lat, years in sorted(plants, key=lambda p: -p[2]):
        since = f"since {years[0]}" if years else ""
        add(kind, name, lon, lat, mw, " · ".join(filter(None, [TYPES[kind][0], since])), "jrc_plants", note)
    for kind, name, lon, lat, detail in field_sites():
        add(kind, name, lon, lat, None, detail, "wikidata_mines", FIELD_NOTE)
    for kind, name, lon, lat, detail in mine_sites():
        add(kind, name, lon, lat, None, detail, "wikidata_mines", MINE_NOTE)
    print(f"    {len(items)} resource sites {dict(Counter(i['type'] for i in items))}; plants moved to a confirmed "
          f"point: {moved}; left out, no source confirms the point: {dropped}; off the map: {skipped}")
    order = list(TYPES)
    ordered = dict(sorted(types.items(), key=lambda kv: order.index(kv[0])))
    return {"types": list(ordered.values()), "items": items, "summary": summarize(
        items, ordered, "Totals of the mapped sites only: power plants of 25 MW or more in the JRC database (2019) and "
                        "the mines and fields Wikidata places; not a county's or Romania's full capacity or output.")}


def state_fields(state_data, resources):
    """`energy` of each county (states.json), from the mapped plants, as the other editions."""
    capacity, sites = defaultdict(Counter), defaultdict(Counter)
    mw_types = [t["id"] for t in resources["types"] if t["unit"] == "MW"]
    for it in resources["items"]:
        if it["type"] in mw_types:
            capacity[it["state"]][it["type"]] += it["value"]
            sites[it["state"]][it["type"]] += 1
    for row in state_data:
        by_type = {t: capacity[row["abbr"]][t] for t in mw_types}
        row["energy"] = {"unit": "MW", "total": sum(by_type.values()), "by_type": by_type,
                         "sites": {t: sites[row["abbr"]][t] for t in mw_types},
                         "note": "Only the mapped plants of 25 MW or more (JRC, 2019), not the county's total "
                                 "generating capacity."}
