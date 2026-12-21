"""Australia edition: resources.json (power stations, mines, oil and gas sites) and the states' `energy` and `land`.

Only sites that carry their own position are placed. Sources (pipeline/australia_inputs.py):
* Geoscience Australia, Major Power Stations: every operational station, typed by its primary fuel and technology,
  valued by its generating capacity (MW; GA's 0 or blank capacity is unknown, so null).
* Geoscience Australia, Australian Operating Mines Map 2025: every mine with status "Operating mine", typed by GA's
  commodity group. GA gives no production, so mines carry no value.
* Wikidata: the handful of oil fields, gas fields and LNG terminals it locates in Australia. Not an inventory (no open
  national list with positions was fetched; docs/AUSTRALIA_NEEDS.md).
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict

from .australia_read import SOURCE_DIR, xlsx_table

OFFSHORE_RINGS = 12  # an offshore field (the North West Shelf lies 100-300 km out) goes to the nearest coast hex

TYPES = [
    ("coal_plant", "Coal power station", "energy", "🏭", "r-coal_plant", "#92999d", "MW", "ga_power_stations",
     "Operational black- and brown-coal stations (GA Major Power Stations), valued by generating capacity."),
    ("gas_plant", "Gas power station", "energy", "⚡", "r-gas_plant", "#e29e57", "MW", "ga_power_stations",
     "Operational natural-gas, coal-seam-gas and coal-mine-gas stations."),
    ("oil_plant", "Diesel and oil power station", "energy", "🛢️", "r-gas_plant", "#b58467", "MW", "ga_power_stations",
     "Operational distillate, diesel and kerosene stations, mostly in remote grids and as peaking plant."),
    ("hydro", "Hydro power station", "energy", "💧", "r-hydro", "#3fa7d6", "MW", "ga_power_stations",
     "Operational dam and run-of-river hydro stations."),
    ("pumped_storage", "Pumped-storage hydro", "energy", "🔋", "r-pumped_storage", "#5b8fd6", "MW", "ga_power_stations",
     "Operational pumped-storage stations (Tumut 3, Wivenhoe, Shoalhaven)."),
    ("wind", "Wind farm", "energy", "🌬️", "r-wind", "#72c5b2", "MW", "ga_power_stations",
     "Operational wind farms (one wind-and-solar hybrid counted here)."),
    ("solar", "Solar farm", "energy", "☀️", "r-solar", "#e1a64f", "MW", "ga_power_stations",
     "Operational solar photovoltaic farms. Rooftop solar is not a mapped site."),
    ("biomass", "Bioenergy power station", "energy", "🌿", "r-gas_plant", "#8fab63", "MW", "ga_power_stations",
     "Operational bagasse (sugar-mill), landfill-gas and waste stations."),
    ("oil", "Oil field", "energy", "🛢️", "r-oil", "#a8856a", None, "wikidata_energy",
     "Oil fields Wikidata locates in Australia. Not an inventory."),
    ("gas", "Gas field", "energy", "🔥", "r-gas", "#b8a09c", None, "wikidata_energy",
     "Gas fields Wikidata locates in Australia. Not an inventory: most of the North West Shelf, Browse and Bass "
     "Strait fields are missing."),
    ("lng", "LNG plant", "energy", "🚢", "r-gas", "#c79b8a", None, "wikidata_energy",
     "Liquefied natural gas plants and terminals Wikidata locates in Australia."),
    ("iron", "Iron ore mine", "mineral", "⛓️", "r-iron", "#8a4b2a", None, "ga_operating_mines", "GA commodity group: iron ore."),
    ("coal_mine", "Coal mine", "mineral", "⛏️", "r-coal_mine", "#4a4038", None, "ga_operating_mines", "GA commodity group: coal."),
    ("gold", "Gold mine", "mineral", "🥇", "r-gold", "#d4af37", None, "ga_operating_mines",
     "GA commodity group: precious metals (gold, silver)."),
    ("copper", "Copper mine", "mineral", "🥉", "r-copper", "#b87333", None, "ga_operating_mines",
     "GA commodity groups: base metals led by copper (with zinc, lead, molybdenum, silver, gold, uranium)."),
    ("lead_zinc", "Zinc-lead mine", "mineral", "🪨", "r-lead_zinc", "#7d8a99", None, "ga_operating_mines",
     "GA commodity group: base metals led by zinc and lead."),
    ("nickel", "Nickel mine", "mineral", "🪙", "r-silver", "#8fa89a", None, "ga_operating_mines",
     "GA commodity group: battery and alloy metals led by nickel (with cobalt, copper, platinum-group metals)."),
    ("lithium", "Lithium mine", "mineral", "🔋", "r-rare_earths", "#9fd3c0", None, "ga_operating_mines",
     "GA commodity group: battery and alloy metals, lithium and tantalum."),
    ("bauxite", "Bauxite mine", "mineral", "🧱", "r-iron", "#c2603a", None, "ga_operating_mines", "GA commodity group: bauxite."),
    ("mineral_sands", "Mineral sands mine", "mineral", "🏖️", "r-rare_earths", "#d9c79a", None, "ga_operating_mines",
     "GA commodity groups: heavy mineral sands (titanium, zircon, some with rare earths)."),
    ("critical", "Critical-minerals mine", "mineral", "🧲", "r-rare_earths", "#b05fc7", None, "ga_operating_mines",
     "GA commodity groups: rare earths, manganese, tin and tungsten, vanadium, graphite, magnesium."),
    ("uranium", "Uranium mine", "mineral", "⚛️", "r-uranium", "#6fcf3f", None, "ga_operating_mines", "GA commodity group: uranium."),
    ("industrial", "Industrial-minerals mine", "mineral", "🪨", "r-lead_zinc", "#c7c0a9", None, "ga_operating_mines",
     "GA commodity groups: high-purity silica and alumina, fertiliser minerals (phosphate, potash)."),
]
MINE_TYPES = {
    "Iron ore": "iron", "Coal": "coal_mine", "Precious metals - Au, Ag": "gold",
    "Base metals - Cu (Zn, Pb, Mo, Ag, Au)": "copper", "Base metals - Cu, Au, U, Ag": "copper",
    "Base metals - Zn, Pb (Cu, Ag)": "lead_zinc", "Battery/alloy metals - Ni (Co, Cu, PGE, Sc)": "nickel",
    "Battery/alloy metals - Li, Ta": "lithium", "Bauxite": "bauxite", "Heavy mineral sands - Ti, Zr": "mineral_sands",
    "Heavy mineral sands - Ti, Zr, REE": "mineral_sands", "Rare earth elements": "critical", "Manganese": "critical",
    "Tin, Tungsten": "critical", "Battery/alloy metals - V (Mo, Ti)": "critical", "Graphite": "critical",
    "Magnesium": "critical", "Uranium": "uranium", "High-purity elements - Al, Si": "industrial",
    "Fertiliser elements - P,K": "industrial",
}
LAND_SHARES = ("forest", "crop", "pasture", "grass", "shrub", "wetland", "developed")


def plant_type(p):
    fuel, desc, tech = p.get("primary_fuel_type"), p.get("primary_fuel_type_descriptor") or "", p.get("technology_type") or ""
    if fuel == "Fossil":
        return "coal_plant" if desc.startswith("Coal") else "gas_plant" if desc.startswith("Natural Gas") else \
            "oil_plant" if desc.startswith("Oil") else None
    if fuel == "Water":
        return "pumped_storage" if "Pumped" in tech else "hydro"
    return {"Wind": "wind", "Wind/solar": "wind", "Solar": "solar", "Biomass Or Waste": "biomass"}.get(fuel)


def resources_doc(w, states, counties, places):
    from .australia_layers import Places
    where = Places(w, states, counties, places)
    items, dropped = [], Counter()
    for f in json.loads((SOURCE_DIR / "resources/ga_major_power_stations.geojson").read_text())["features"]:
        p = f["properties"]
        kind = plant_type(p)
        if p.get("status") != "Operational" or kind is None:
            dropped[p.get("status") if kind else "no fuel"] += 1
            continue
        at = where.place(p["longitude"], p["latitude"], state=p.get("state"))
        if at is None:
            dropped["off the map"] += 1
            continue
        mw = p.get("generation_capacity_mw")
        detail = ", ".join(x for x in (p.get("technology_type"), p.get("primary_fuel_type_descriptor"), p.get("owner")) if x)
        items.append(dict(type=kind, name=p["feature_name"], value=float(mw) if mw else None, detail=detail or None, **at))
    mines = xlsx_table(SOURCE_DIR / "resources/ga_operating_mines_2025.xlsx", "Australian Operating Mines 2025", 13)
    for r in mines:
        if (r.get("Status") or "").strip().lower() != "operating mine":
            dropped["mine not operating"] += 1
            continue
        kind = MINE_TYPES.get((r.get("Commodity Group") or "").strip())
        if kind is None:
            raise ValueError(f"unknown GA commodity group {r.get('Commodity Group')!r}")
        at = where.place(float(r["Longitude"]), float(r["Latitude"]), state=r.get("State"))
        if at is None:
            dropped["off the map"] += 1
            continue
        items.append(dict(type=kind, name=r["Name"], value=None, detail=r["Commodity Group"].strip(), **at))
    for b in json.loads((SOURCE_DIR / "resources/wikidata_energy_sites.json").read_text())["results"]["bindings"]:
        if "point" not in b or "name" not in b:
            continue
        lon, lat = (float(v) for v in b["point"]["value"][6:-1].split())
        kind = {"oil_field": "oil", "gas_field": "gas", "lng_terminal": "lng"}[b["kind"]["value"]]
        at = where.place(lon, lat, rings=OFFSHORE_RINGS)
        if at is None:
            dropped["off the map"] += 1
            continue
        detail = "Offshore; shown on the nearest coast hex" if at.pop("moved", False) else None
        items.append(dict(type=kind, name=b["name"]["value"], value=None, detail=detail, **at))
    for it in items:
        it.pop("moved", None)
    types = [{"id": t[0], "name": t[1], "category": t[2], "emoji": t[3], "icon": t[4], "color": t[5], "unit": t[6],
              "source": t[7], "description": t[8]} for t in TYPES]
    national = {t["id"]: {"count": 0, "value": 0 if t["unit"] else None, "unit": t["unit"]} for t in types}
    by_state = defaultdict(dict)
    for it in items:
        n = national[it["type"]]
        n["count"] += 1
        if n["unit"] and it["value"] is not None:
            n["value"] += it["value"]
        s = by_state[it["state"]].setdefault(it["type"], {"count": 0, "value": 0 if n["unit"] else None, "unit": n["unit"]})
        s["count"] += 1
        if n["unit"] and it["value"] is not None:
            s["value"] += it["value"]
    for d in [national, *by_state.values()]:
        for v in d.values():
            if v["value"] is not None:
                v["value"] = round(v["value"], 1)
    print(f"    resources: {Counter(i['type'] for i in items)}; left out {dict(dropped)}")
    return {"types": types, "items": items, "summary": {
        "note": "Totals of the mapped sites only: Geoscience Australia's operational major power stations (capacity "
                "where GA gives one), its operating mines (no production figures) and the few oil and gas sites "
                "Wikidata locates. Not the national generating capacity or output.",
        "national": national, "states": dict(by_state)}}


def state_fields(state_data, states, owners, pct, cover, resources):
    """Add `energy` and `land` to each state row, as the U.S. and Canadian builders do."""
    capacity, sites = defaultdict(Counter), defaultdict(Counter)
    mw_types = [t["id"] for t in resources["types"] if t["unit"] == "MW"]
    for it in resources["items"]:
        if it["type"] in mw_types:
            capacity[it["state"]][it["type"]] += it["value"] or 0
            sites[it["state"]][it["type"]] += 1
    cells = defaultdict(list)
    for cell, o in enumerate(owners):
        if o >= 0:
            cells[o].append(cell)
    for i, row in enumerate(state_data):
        by_type = {t: round(capacity[row["abbr"]][t], 1) for t in mw_types}
        row["energy"] = {"unit": "MW", "total": round(sum(by_type.values()), 1), "by_type": by_type,
                         "sites": {t: sites[row["abbr"]][t] for t in mw_types},
                         "note": "Only the operational major power stations Geoscience Australia maps (stations with "
                                 "no capacity recorded count as 0 MW here), not the state's total generating capacity."}
        sampled = [c for c in cells[i] if cover[c]]
        row["land"] = ({k: None if k in ("pasture", "shrub") else round(sum(pct[k][c] for c in sampled) / len(sampled) / 100, 3)
                        for k in LAND_SHARES} if sampled else None)
