"""Resources of the Kyrgyzstan edition: resources.json and the `energy` field of states.json. Called from
pipeline/kyrgyzstan.py; docs/KYRGYZSTAN.md gives every rule.

* Power plants: the WRI Global Power Plant Database (v1.3), plants of 25 MW or more, each point checked against
  Wikidata's power stations (kept when Wikidata has one within CONFIRM_KM, else left out and named). A Wikidata power
  station of 25 MW or more that WRI does not list (Kambarata-2, opened 2010) is added from Wikidata with its stated
  capacity. Nine tenths of the country's electricity is hydro, most of it from the Naryn cascade.
* Mines: Wikidata items in Kyrgyzstan with coordinates. Not an inventory.
"""

from __future__ import annotations

import csv
import math
import re
import unicodedata
from collections import Counter, defaultdict

from . import kyrgyzstan_wikidata as wd
from .malaysia_layers import Places
from .malaysia_resources import WRI_URL, summarize

MIN_PLANT_MW = 25  # as the other editions
CONFIRM_KM = 10
FUELS = {"Hydro": "hydro", "Coal": "coal_plant", "Gas": "gas_plant", "Oil": "oil_plant", "Solar": "solar",
         "Wind": "wind"}
TYPES = {  # id -> (name, colour, icon, emoji, category, unit)
    "hydro": ("Hydro power plant", "#3fa7d6", "r-hydro", "💧", "energy", "MW"),
    "coal_plant": ("Coal power plant", "#5a5a5a", "r-coal_plant", "🏭", "energy", "MW"),
    "gas_plant": ("Gas power plant", "#f08a24", "r-gas_plant", "⚡", "energy", "MW"),
    "oil_plant": ("Oil power plant", "#b58467", "r-gas_plant", "🛢️", "energy", "MW"),
    "solar": ("Solar park", "#ffc93c", "r-solar", "☀️", "energy", "MW"),
    "wind": ("Wind farm", "#9fd8cb", "r-wind", "🌬️", "energy", "MW"),
    "gold": ("Gold mine", "#d4af37", "r-gold", "🥇", "mineral", None),
    "coal_mine": ("Coal mine", "#4a4038", "r-coal_mine", "⛏️", "mineral", None),
    "mercury": ("Mercury and antimony mine", "#a9a9b8", "r-lead_zinc", "⚗️", "mineral", None),
    "copper": ("Copper mine", "#b87333", "r-copper", "🥉", "mineral", None),
    "uranium": ("Uranium mine", "#6fcf3f", "r-uranium", "⚛️", "mineral", None),
    "mine": ("Mine", "#7d8a99", "r-lead_zinc", "🪨", "mineral", None),
}
PLANT_NOTE = ("Power plants of at least 25 MW: the WRI Global Power Plant Database (v1.3, 2021), each point checked "
              "against Wikidata, plus the Wikidata power stations of 25 MW or more that WRI does not list. Small hydro "
              "stations and the newest solar parks are not shown.")
MINE_NOTE = ("Named mines that Wikidata places in Kyrgyzstan with coordinates, some of them closed. Not an inventory: "
             "the state register of deposits and licences is not open data.")
MINE_KIND = [(r"coal|уголь|угол|lignite", "coal_mine"), (r"gold|золот", "gold"), (r"mercury|ртут|antimon|сурьм", "mercury"),
             (r"copper|мед", "copper"), (r"uranium|уран", "uranium")]
NOT_A_MINE = r"quarry|карьер|limestone|известняк"  # quarries: Wikidata's few are not a fair sample of them


def register_inputs(source):
    source("wri_plants", "Global Power Plant Database", "World Resources Institute",
           "https://datasets.wri.org/datasets/global-power-plant-database", "CC BY 4.0", "v1.3.0 (2021)",
           ["Power plants", "Energy capacity of oblasts"],
           "Power plants with their capacity, fuel and position. Kyrgyzstan's rows: the Naryn cascade hydro stations, "
           "At-Bashy, and the combined heat and power plants of Bishkek and Osh.", {"wri_plants.csv": WRI_URL})
    source("wikidata_power", "Wikidata: power stations in Kyrgyzstan", "Wikidata contributors",
           "https://www.wikidata.org/", "CC0", "Query result at build time",
           ["Check of power plant positions", "Plants WRI does not list"],
           "Every item in Kyrgyzstan with coordinates that is a power station of any kind, with its capacity (P2109).",
           {"wd_power.csv": wd.POWER})
    source("wikidata_mines", "Wikidata: mines in Kyrgyzstan", "Wikidata contributors", "https://www.wikidata.org/",
           "CC0", "Query result at build time", ["Mines"],
           "Items in Kyrgyzstan with coordinates that are mines, with what they produce when stated.",
           {"wd_mines.csv": wd.MINES})


def fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def km(lon0, lat0, lon1, lat1):
    x = math.radians(lon1 - lon0) * math.cos(math.radians((lat0 + lat1) / 2))
    return 6371 * math.hypot(x, math.radians(lat1 - lat0))


def short_name(name):
    """'Toktogul Hydroelectric Power Plant Kyrgyzstan' -> 'Toktogul'; WRI's 'Al-Bashy' is At-Bashy."""
    name = re.sub(r"\s+(Hydroelectric|CHP|Power|Plant|Project|Kyrgyzstan)\b.*$", "", name).strip()
    return {"Al-Bashy": "At-Bashy", "Kurpsay": "Kurpsai", "Shamaldy-Say": "Shamaldy-Sai"}.get(name, name)


def wd_stations():
    """{qid: (label, lon, lat, mw or None)} of Wikidata's power stations."""
    out = {}
    for r in wd.rows("wd_power.csv"):
        if r["lon"] is None:
            continue
        mw = float(r["mw"]) if r.get("mw") else None
        old = out.get(r["qid"])
        if old is None or (mw and not old[3]):
            out[r["qid"]] = (r["label"], r["lon"], r["lat"], mw)
    return out


def plants(source_dir):
    """[(name, type, mw, lon, lat, source)] and the names left out for an unconfirmed point."""
    stations = wd_stations()
    out, dropped, matched = [], [], set()
    with (source_dir / "wri_plants.csv").open(encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            if r["country"] != "KGZ" or float(r["capacity_mw"]) < MIN_PLANT_MW:
                continue
            lon, lat = float(r["longitude"]), float(r["latitude"])
            near = [q for q, s in stations.items() if km(lon, lat, s[1], s[2]) <= CONFIRM_KM]
            if not near:
                dropped.append(short_name(r["name"]))
                continue
            matched.update(near)
            out.append((short_name(r["name"]), FUELS.get(r["primary_fuel"], "gas_plant"), round(float(r["capacity_mw"])),
                        lon, lat, "wri_plants"))
    for q, (label, lon, lat, mw) in stations.items():
        if q in matched or not mw or mw < MIN_PLANT_MW or not label:
            continue
        if any(km(lon, lat, p[3], p[4]) <= CONFIRM_KM for p in out):
            continue  # a second item for a plant already drawn
        name = re.sub(r"\s+(Hydroelectric|Hydro|Power|Station|Plant|HPP|ГЭС)\b.*$", "", label).strip()
        out.append((name, "hydro" if re.search(r"hydro|гэс", fold(label)) else "gas_plant", round(mw), lon, lat,
                    "wikidata_power"))
    return out, dropped


def mine_sites():
    out, items = [], {}
    for r in wd.rows("wd_mines.csv"):
        if r["label"] and r["lon"] is not None:
            item = items.setdefault(r["qid"], dict(r, products=[]))
            if r.get("productLabel") and r["productLabel"] not in item["products"]:
                item["products"].append(r["productLabel"])
    for r in items.values():
        product = ", ".join(r["products"])
        what = fold(" ".join(filter(None, [r.get("typeLabel"), product, r["label"]])))
        if re.search(NOT_A_MINE, what):
            continue
        kind = next((k for pattern, k in MINE_KIND if re.search(pattern, what)), "mine")
        out.append((kind, r["label"], r["lon"], r["lat"], " · ".join(filter(None, [r.get("typeLabel"), product]))))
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

    found, dropped = plants(source_dir)
    note = PLANT_NOTE + (f" Left out because Wikidata has no power station near WRI's point: {', '.join(dropped)}."
                         if dropped else "")
    for name, kind, mw, lon, lat, src in sorted(found, key=lambda p: -p[2]):
        add(kind, name, lon, lat, mw, TYPES[kind][0] + (" · from Wikidata" if src == "wikidata_power" else ""),
            "wri_plants", note)
    for kind, name, lon, lat, detail in mine_sites():
        add(kind, name, lon, lat, None, detail, "wikidata_mines", MINE_NOTE)
    print(f"    {len(items)} resource sites {dict(Counter(i['type'] for i in items))}; plants left out: {dropped}; "
          f"off the map: {skipped}")
    order = list(TYPES)
    ordered = dict(sorted(types.items(), key=lambda kv: order.index(kv[0])))
    return {"types": list(ordered.values()), "items": items, "summary": summarize(
        items, ordered, "Totals of the mapped sites only: power plants of 25 MW or more (WRI 2021 and Wikidata) and "
                        "the mines Wikidata places; not an oblast's or Kyrgyzstan's full capacity or output.")}


def state_fields(state_data, resources):
    """`energy` of each oblast (states.json), from the mapped plants, as the other editions."""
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
                         "note": "Only the mapped plants of 25 MW or more, not the oblast's total generating capacity."}
