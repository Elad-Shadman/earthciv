"""Functional urban areas (FUA) of the Romania edition: a city and the communes whose people commute to it, as
Eurostat's Urban Audit 2024 defines them (on the 2021 census and commuting data). Called from pipeline/romania.py;
docs/ROMANIA.md gives the rules.

* A UAT belongs to an FUA when Eurostat's LAU table gives it that FUA's code, and to its city when it gives it the
  city's code. The table is statistics, not a map, so no GISCO boundary (and none of GISCO's terms) is involved:
  the area on the map is drawn from ANCPI's UATs.
* The FUA's town is the most populous town (municipiu or oraș) of its city (Urban Audit category C).
* Towns keep their own figures; the area is added beside them (cities.json `urban_area`), as a column of the UAT
  table and as a lens.
"""

from __future__ import annotations

VINTAGE = "Urban Audit 2024"


def membership(lau, sirutas):
    """{FUA code: (name, [member indices], [city member indices])}, member lists in props order. `lau` is
    romania.lau_table(): {siruta: {"city", "fua", "fua_name", ...}}."""
    out = {}
    for i, s in enumerate(sirutas):
        row = lau[s]
        if row["fua"]:
            name, members, core = out.setdefault(row["fua"], (row["fua_name"], [], []))
            if row["fua_name"] != name:
                raise ValueError(f"{row['fua']}: two names, {name} and {row['fua_name']}")
            members.append(i)
            if row["city"]:
                core.append(i)
        elif row["city"]:
            raise ValueError(f"{s}: in city {row['city']} but in no functional urban area")
    if not out:
        raise ValueError("no Romanian FUA in Eurostat's LAU table")
    for code, (name, members, core) in out.items():
        if not core:
            raise ValueError(f"{code} {name}: no UAT of its city")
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
            "id": code, "name": name, "vintage": VINTAGE, "source": "eurostat_lau",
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
