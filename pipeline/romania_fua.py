"""Functional urban areas (FUA) of the Romania edition: a city and the communes whose people commute to it, as
Eurostat's Urban Audit 2024 draws them (GISCO URAU, on the 2021 census and commuting data). Called from
pipeline/romania.py; docs/ROMANIA.md gives the rules.

* A UAT belongs to an FUA when at least half of its GISCO LAU polygon lies inside the FUA's polygon. Both are drawn
  from the same LAUs, so every UAT is either almost wholly inside (≥ 90 %) or almost wholly outside (< 10 %); the
  build stops if one falls between, since that would mean the boundaries no longer match.
* The FUA's town is the most populous town (municipiu or oraș) of its city (Urban Audit category C).
* Towns keep their own figures; the area is added beside them (cities.json `urban_area`), as a column of the UAT
  table and as a lens.
"""

from __future__ import annotations

import json
import re

import shapely
from shapely.geometry import shape

URAU = "https://gisco-services.ec.europa.eu/distribution/v2/urau/geojson"
FILES = {"urau_fua_2024.geojson": f"{URAU}/URAU_RG_100K_2024_4326_FUA.geojson",
         "urau_city_2024.geojson": f"{URAU}/URAU_RG_100K_2024_4326_CITIES.geojson"}
INSIDE, OUTSIDE = 0.9, 0.1  # share of a UAT's area: anything between stops the build
VINTAGE = "Urban Audit 2024"
# GISCO's terms for its administrative units (https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units): no
# commercial use, and its notice in the map's legend and on the opening page, translated for other languages. The map
# shows it (edition.json map_credit) on every view, in Romanian or English.
GISCO_TERMS = ("© EuroGeographics for the administrative boundaries. GISCO's terms: non-commercial use only, with this "
               "notice on the map and its opening page")


def register_inputs(source):
    source("gisco_urau", "Urban Audit 2024: cities and functional urban areas", "Eurostat GISCO",
           "https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/urban-audit",
           GISCO_TERMS, VINTAGE,
           ["Functional urban areas (city and commuting zone)", "Urban area of every UAT"],
           "Boundaries of Romania's 32 functional urban areas (FUA: a city and the UATs from which at least 15 % of "
           "the employed commute to it, per the EU-OECD definition) and of their cities, built by Eurostat from LAUs "
           "with the 2021 census and commuting data. A UAT is a member when at least half of its LAU polygon lies "
           "inside the FUA.", FILES)


def _units(source_dir, name, project):
    with (source_dir / name).open(encoding="utf8") as f:
        feats = json.load(f)["features"]
    out = []
    for feat in feats:
        p = feat["properties"]
        if p["CNTR_CODE"] != "RO":
            continue
        geom = project(shape(feat["geometry"]).buffer(0))
        out.append((p["URAU_CODE"], re.sub(r"\s*\(greater city\)$", "", p["URAU_NAME"]).removeprefix("FUA "),
                    p.get("FUA_CODE"), geom))
    return out


def membership(source_dir, sirutas, shapes, project):
    """{FUA code: (name, [member indices], [city member indices])}, member lists in props order."""
    fuas = _units(source_dir, "urau_fua_2024.geojson", project)
    cities = _units(source_dir, "urau_city_2024.geojson", project)
    if not fuas:
        raise ValueError("no Romanian FUA in the Urban Audit file")
    out = {code: (name, [], []) for code, name, _, _ in fuas}
    tree = shapely.STRtree([g for *_, g in fuas + cities])
    units = fuas + cities
    unclear = []
    for i, s in enumerate(shapes):
        area = s.area
        for j in tree.query(s):
            code, _, fua_code, g = units[j]
            share = s.intersection(g).area / area
            if OUTSIDE <= share < INSIDE:
                unclear.append(f"{sirutas[i]} {round(share * 100)}% in {code}")
            if share >= 0.5:
                if code in out:
                    out[code][1].append(i)
                else:
                    out[fua_code][2].append(i)
    if unclear:
        raise ValueError(f"UATs neither inside nor outside an Urban Audit area: {unclear[:20]}")
    for code, (name, members, core) in out.items():
        if not core or not set(core) <= set(members):
            raise ValueError(f"{code} {name}: its city is not inside its FUA")
    return out


def urban_areas(fuas, props, series, places, footprint_of, econ, year, growth_start, abbr):
    """Adds `urban_area` to each FUA's town in `places`; returns {siruta: FUA name} for the UAT table and
    [(name, population, members)] for the lens."""
    by_id = {c["id"]: c for c in places}
    member_of, areas = {}, []
    for code, (name, members, core) in sorted(fuas.items()):
        towns = [i for i in core if props[i]["siruta"] in by_id]
        if not towns:
            raise ValueError(f"{code} {name}: no town of its city is on the map")
        town = by_id[props[max(towns, key=lambda i: series[props[i]["siruta"]]["census"] or 0)]["siruta"]]
        sirutas = [props[i]["siruta"] for i in members]
        census = [series[s]["census"] for s in sirutas]
        start = [series[s].get(growth_start) for s in sirutas]
        end = [series[s].get(year) for s in sirutas]
        employees = [econ.employees.get(s) for s in sirutas]
        population = sum(census) if None not in census else None
        estimated = [s for s in sirutas if series[s].get("estimated")]
        town["urban_area"] = {
            "id": code, "name": name, "vintage": VINTAGE, "source": "gisco_urau",
            "uats": len(members), "members": sirutas,
            "states": sorted({abbr[props[i]["nuts"]] for i in members}),
            "population": population, "population_year": town.get("population_year"),
            "population_estimated": bool(estimated) or None,
            "town_share": round(town["population"] / population, 3) if population and town["population"] else None,
            "growth": round(sum(end) / sum(start) - 1, 4) if None not in start + end else None,
            "growth_years": [growth_start, year],
            # Employees by workplace (FOM104D); a UAT INS does not list has none to add.
            "employed": round(sum(e for e in employees if e is not None)) if any(e is not None for e in employees)
            else None,
            "employed_uats": sum(e is not None for e in employees),
            "employed_year": town.get("employed_year"),
            "unemployment": econ.unemployment(sirutas), "unemployment_year": econ.unemp_year,
            "footprint": sorted({c for i in members for c in footprint_of(i)}),
        }
        for s in sirutas:
            member_of[s] = name
        areas.append((name, population, members))
    return member_of, areas
