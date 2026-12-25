"""The people of the Israel edition: districts, local authorities, cities and the lenses.

All figures are the Central Bureau of Statistics' (CBS). Districts and the nation use the Statistical Abstract's rounded
totals (table 2.12), because the localities file leaves some places blank: its localities add up to about 90,000 fewer.
Local authorities and cities use the localities file. A blank is unknown, never 0. The economic
fields come from israel_economy.py.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict

from .build.lenses import DOMAIN_NOTE, percentile_domain
from . import israel_economy as economy
from .israel_local import CityFigures
from .israel_tables import DISTRICT_ROWS, areas_by_district, authorities, census_population, district_people

YEAR, CENSUS_YEAR, SHARES_YEAR = 2025, 2022, 2024
GROWTH_YEARS = [CENSUS_YEAR, YEAR]
# An authority's growth compares the localities counted in both years; they must hold this share of its residents.
GROWTH_COVERAGE = 0.95
RANKED = ("population", "gdp", "gdp_per_capita", "growth", *economy.YIELDS)
PEERS = 5
LOCALITIES, ABSTRACT, AUTHORITIES = "cbs_localities", "cbs_abstract", "cbs_authorities"
STATUS = {"עירייה": "Municipality", "מועצה מקומית": "Local council", "מועצה אזורית": "Regional council"}


def change(now, before):
    return round(now / before - 1, 4) if now is not None and before else None


def figures(people, growth, **economic):
    """The economic shape every city, district and the nation share; what no source gives is null."""
    return {"population": people, "growth": growth, "growth_years": GROWTH_YEARS, "employed": None, "jobs": None,
            "median_income": None, "median_rent": None, "home_value": None, "unemployment": None, "rent_burden": None,
            "gdp": None, "gdp_year": None, "median_wage": None, "yields": dict.fromkeys(economy.YIELDS), **economic}


def authority_rows(world, towns, scattered, home_cell, work):
    """One row per local authority, in world.json's order."""
    census, published = census_population(), authorities()
    people, both, before = Counter(), Counter(), Counter()
    for code, t in towns.items():
        if t["population"] is None:
            continue
        people[t["authority"]] += t["population"]
        if code in census:
            both[t["authority"]] += t["population"]
            before[t["authority"]] += census[code]
    rows = []
    for i, c in enumerate(world["counties"]):
        code, facts = c["geoid"], published.get(c["geoid"], {})
        n = people.get(code)  # None: an industrial council, where CBS counts nobody
        area = None if c["state"] == scattered else facts.get("km2")
        rows.append({
            "geoid": code, "name": c["name"], "state": c["state"], "status": STATUS.get(facts.get("status")),
            "population": n, "land_km2": area, "density": round(n / area, 1) if n and area else None,
            "growth": change(both[code], before[code]) if n and both[code] >= GROWTH_COVERAGE * n else None,
            "children": facts.get("children"), "elders": facts.get("elders"),
            "cbsa": f"il-{code}" if int(code) in towns and (n or 0) >= world["city_min"] else None,
            "cell": home_cell.get(i), **work.authority(code)})
    return rows


COUNTY_FIELDS = [
    ("geoid", "Code", "text", None, LOCALITIES, "CBS code of the local authority."),
    ("name", "Local authority", "text", None, LOCALITIES, "Municipality, local council or regional council."),
    ("state", "District", "text", None, LOCALITIES, "CBS district, or the Judea and Samaria Area."),
    ("status", "Status", "text", None, AUTHORITIES, f"Municipal status, {SHARES_YEAR}."),
    ("population", "Population", "int", "people", LOCALITIES,
     f"Residents at the end of {YEAR}: its localities added up. Places CBS leaves blank are not in it."),
    ("land_km2", "Area", "km2", "km²", AUTHORITIES,
     f"Area of jurisdiction, {SHARES_YEAR}. CBS gives none in the Judea and Samaria Area."),
    ("density", "Density", "float", "people / km²", LOCALITIES,
     f"Residents at the end of {YEAR} ÷ area of jurisdiction in {SHARES_YEAR}. Not computed in the Judea and Samaria "
     "Area, which CBS leaves out of its densities."),
    ("growth", "Change", "pct", "%", LOCALITIES,
     f"Change from the census of April {CENSUS_YEAR} to the end of {YEAR}, in the localities counted in both."),
    ("children", "Under 18", "pct", "share of residents", AUTHORITIES, f"Residents aged 0-17, end of {SHARES_YEAR}."),
    ("elders", "Aged 65+", "pct", "share of residents", AUTHORITIES, f"Residents aged 65 or over, end of {SHARES_YEAR}."),
    *economy.COUNTY_FIELDS,
    ("cbsa", "City", "text", None, LOCALITIES, "Its cities.json id, if it is a locality with a banner."),
    ("cell", "Hex", "int", None, "cbs_stat_areas", "The middle hex of the local authority, or the hex a smaller one stands in."),
]


def counties_doc(rows):
    return {"vintage": f"CBS, end of {YEAR}; ages, areas, work and wages {SHARES_YEAR}",
            "fields": [{"key": k, "label": label, "format": fmt, "unit": unit, "higher_is": "neutral", "source": source,
                        "description": text} for k, label, fmt, unit, source, text in COUNTY_FIELDS],
            "columns": [f[0] for f in COUNTY_FIELDS], "rows": [[r[f[0]] for f in COUNTY_FIELDS] for r in rows]}


def lenses_doc(rows, county):
    def lens(id, name, icon, emoji, unit, fmt, ramp, source, text, scale="linear", note=None,
             group="people"):
        values = [rows[i][id] if i >= 0 else None for i in county]
        out = {"id": id, "group": group, "name": name, "icon": icon, "emoji": emoji, "unit": unit, "format": fmt,
               "scale": scale, "higher_is": "neutral", "source": source, "ramp": ramp, "description": text + DOMAIN_NOTE,
               "domain": percentile_domain(values, scale == "log"), "values": values}
        return dict(out, note=note) if note else out

    where = "the local authority that covers most of the hex"
    return {"vintage": f"CBS, end of {YEAR}; ages, work and wages {SHARES_YEAR}",
            "groups": [{"id": "people", "name": "People"}, {"id": "economy", "name": "Work & wages"}],
            "lenses": [
        lens("density", "Population", "l-people", "👥", "people / km²", "int",
             ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"], LOCALITIES,
             f"Residents at the end of {YEAR} per km² of jurisdiction ({SHARES_YEAR}) of {where}.", "log",
             "No figure in the Judea and Samaria Area: CBS leaves it out of its densities."),
        lens("growth", "Population change", "l-growth", "📈", "%", "pct",
             ["#23548b", "#508db3", "#efe1ae", "#c56d38", "#a92d2a"], LOCALITIES,
             f"Change from the census of April {CENSUS_YEAR} to the end of {YEAR} in {where}, over the localities counted "
             f"in both. Blank where those hold less than {GROWTH_COVERAGE:.0%} of its residents."),
        lens("children", "Under 18", "l-age", "🧒", "share of residents", "pct",
             ["#1c1330", "#3f2a63", "#6f4a94", "#a678b8", "#d9b3d3", "#faeef3"], AUTHORITIES,
             f"Residents aged 0-17 ÷ all residents, end of {SHARES_YEAR}, in {where}."),
        lens("elders", "Aged 65+", "l-age", "👵", "share of residents", "pct",
             ["#13212e", "#27465e", "#466f8a", "#7aa0b5", "#b9d0dc", "#eef5f8"], AUTHORITIES,
             f"Residents aged 65 or over ÷ all residents, end of {SHARES_YEAR}, in {where}."),
        *economy.lenses(lens, where)]}


def city_rows(world, grid, big, position, codes, districts, work, local):
    """cities.json, biggest first. A banner stands on the city's own hex, or on the nearest free one of its authority or
    district where that hex is water or land without data."""
    census, published = census_population(), authorities()
    index = {c["geoid"]: i for i, c in enumerate(world["counties"])}
    owner, county, taken, out = world["owner"], world["county"], set(), []
    for code, t in sorted(big.items(), key=lambda item: -item[1]["population"]):
        x, y = position(t)
        cell, home, district = grid.cell_at(x, y), index[str(code)], codes.index(t["district"])
        if cell < 0 or owner[cell] != district or cell in taken:
            free = [c for c in range(grid.size) if owner[c] == district and c not in taken]
            free = [c for c in free if county[c] == home] or free
            cell = min(free, key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y)))
        taken.add(cell)
        abbr, region = districts[t["district"]][:2]
        status = STATUS[published[str(code)]["status"]]
        place = region if region.endswith("Area") else f"{region} District"
        out.append(dict(
            id=f"il-{code}", name=t["name"], full=f"{t['name']} {status.lower()}, {place}", states=[abbr],
            metro=status == "Municipality", capital=t["name"] == "Jerusalem", x=round(x, 1), y=round(y, 1), cell=cell,
            footprint=sorted({c for c, k in enumerate(county) if k == home} | {cell}), counties=[str(code)],
            pop_series=None, **figures(t["population"], change(t["population"], census.get(code)), **work.city(code)),
            city_figures=local.of(code)))
    for key in RANKED:
        have = sorted((c for c in out if c.get(key) is not None), key=lambda c: (-c[key], -c["population"]))
        places = {c["id"]: r for r, c in enumerate(have, 1)}
        for c in out:
            c.setdefault("ranks", {})[key] = places.get(c["id"])
    for c in out:
        near = sorted((o for o in out if o is not c), key=lambda o: abs(math.log(o["population"] / c["population"])))
        c["peers"] = [o["id"] for o in near[:PEERS]]
    return out


def state_rows(world, codes, work):
    people, km2 = district_people(), areas_by_district()
    out = []
    rows = {code: row for row, code in DISTRICT_ROWS.items()}
    for code, s in zip(codes, world["states"]):
        now = people[code]
        cells = [i for i, o in enumerate(world["owner"]) if o == codes.index(code) and world["cover"][i]]
        land = {k: round(sum(v[i] for i in cells) / len(cells) / 100, 3) for k, v in world["pct"].items()}
        # The land-cover map has no class of its own for these two.
        out.append(dict(s, **figures(now["now"], change(now["now"], now["census"]), **work.district(code, rows[code])), density=now["density"],
                        land_km2=km2.get(code), ranks={}, land=dict(land, pasture=None, grass=None)))
    return out


def nation_doc(work, local):
    n = district_people()["all"]
    return {"country": "Israel", "year": YEAR, "vintage": f"CBS, end of {YEAR}",
            "population_vintage": f"CBS Statistical Abstract 2026, table 2.12 (end of {YEAR})",
            "nation": dict(figures(n["now"], change(n["now"], n["census"]), **work.nation()), density=n["density"]),
            **economy.nation_texts(), "city_figures": local.definitions()}


def middle_cells(grid, county):
    """{authority index: the hex of it nearest the middle of its hexes}."""
    mine = defaultdict(list)
    for cell, i in enumerate(county):
        if i >= 0:
            mine[i].append(grid.center(*grid.col_row(cell)) + (cell,))
    out = {}
    for i, points in mine.items():
        middle = [sum(p[k] for p in points) / len(points) for k in (0, 1)]
        out[i] = min(points, key=lambda p: math.dist(p[:2], middle))[2]
    return out


def documents(world, grid, towns, big, city_min, position, districts):
    """{file name: content} of the five files about people. `position` gives a locality's map km."""
    codes = sorted(districts)
    world = dict(world, city_min=city_min)
    home = middle_cells(grid, world["county"])
    for i, c in enumerate(world["counties"]):  # a town too small to hold a hex is found by the one it stands in
        town = towns.get(int(c["geoid"]))
        if i not in home and town and town["itm"]:
            cell = grid.cell_at(*position(town))
            if cell >= 0 and world["owner"][cell] >= 0:
                home[i] = cell
    work, local = economy.Economy(towns), CityFigures()
    rows = authority_rows(world, towns, districts["7"][1], home, work)
    return {"states": state_rows(world, codes, work), "counties": counties_doc(rows), "nation": nation_doc(work, local),
            "cities": city_rows(world, grid, big, position, codes, districts, work, local),
            "lenses": lenses_doc(rows, world["county"])}
