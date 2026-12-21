"""Cities of the Sri Lanka edition: the municipal councils (MC) and urban councils (UC), the local authorities that are
legally urban, with the councils of the Colombo conurbation drawn as one city.

docs/SRILANKA.md, "Cities", gives the rules; in short:

* The councils are the 64 of the Statistical Abstract's Table 2.4 (census 2012 population by MC and UC) plus
  Polonnaruwa, a municipal council in Table 15.1 (2023) that Table 2.4 does not list.
* The 2024 census gives MC and UC population only as a split of each GN division's people (no council names). The
  split is summed per DS division, and each DS division's MC people go to the nearest municipal council of the same
  district, and its UC people to the nearest urban council (distance from the council's town point to the division's
  boundary). A council's 2024 population is the sum of what it receives: an attribution, not a published count.
* A council is an MC in 2024 when Table 15.1 lists it, or when the DS division its town lies in has more MC than UC
  people in 2024 (Kalutara, Vavuniya, Puttalam and Trincomalee became municipal councils after 2023).
* Each council sits at the OpenStreetMap place point of its name in its district (HOT export).
* Colombo: the councils of COLOMBO_MEMBERS are one city, the conurbation of the commercial capital and Sri
  Jayawardenepura Kotte, the administrative capital.

Ethnicity and religion are not read here.
"""

from __future__ import annotations

import csv
import difflib
import json
import math
import re
import zipfile
from collections import defaultdict

import shapely

from .core.paths import RAW
from .srilanka_census import local_authority_split, norm

SOURCE_DIR = RAW / "srilanka"
EXTRACTED = SOURCE_DIR / "extracted"
# Table 2.4 prints some names cut short or in an older spelling; the label is the council's usual DCS/15.1 spelling.
# Spellings only: no figure comes from this table.
LABELS = {
    "Dehiwala-Mt. Laviniya": "Dehiwala-Mount Lavinia", "Sri Jayawar. Kotte": "Sri Jayawardenepura Kotte",
    "Negambo": "Negombo", "Kanttankudy": "Kattankudy", "Boralasgamuwa": "Boralesgamuwa",
    "Katunayaka Seeduwa": "Katunayake-Seeduwa", "Wattala Mabola": "Wattala-Mabola", "Nuwara-Eliya": "Nuwara Eliya",
    "Thalawakele-Lindula": "Talawakele-Lindula", "Seethawakapura": "Seethawakapura (Avissawella)",
}
# Where the council's town is called something else in OpenStreetMap.
PLACE_NAMES = {"Seethawakapura": ["Avissawella"], "Sri Jayawar. Kotte": ["Sri Jayewardenepura Kotte", "Kotte"],
               "Katunayaka Seeduwa": ["Katunayake", "Seeduwa"], "Wattala Mabola": ["Wattala"],
               "Thalawakele-Lindula": ["Talawakele", "Thalawakele"], "Hatton-Dikoya": ["Hatton"],
               "Dehiwala-Mt. Laviniya": ["Dehiwala-Mount Lavinia", "Dehiwala", "Mount Lavinia"],
               "Kanttankudy": ["Kattankudy", "Kattankudi"], "Boralasgamuwa": ["Boralesgamuwa"], "Negambo": ["Negombo"],
               "Chavakachcheri": ["Chavakachcheri", "Chavakacheri"], "Valvettiturai": ["Valvettithurai", "Valvettiturai"]}
# The Colombo conurbation (docs/SRILANKA.md): the contiguous councils around Colombo MC in Colombo District, and the
# two Gampaha councils across the Kelani river that adjoin it. Negombo, Ja-Ela, Katunayake-Seeduwa (Gampaha) and
# Seethawakapura (Avissawella, 40 km inland) keep their own banners. Names as in Table 2.4.
COLOMBO_MEMBERS = ["Colombo", "Dehiwala-Mt. Laviniya", "Sri Jayawar. Kotte", "Moratuwa", "Kaduwela", "Kolonnawa",
                   "Maharagama", "Kesbewa", "Boralasgamuwa", "Peliyagoda", "Wattala Mabola"]
# Table 15.1 (2023) names of councils that Table 2.4 spells differently.
TABLE_15_NAMES = {"Sri Jayawardanapura": "Sri Jayawar. Kotte"}
GROWTH_CAP = 0.3  # a council whose 2012-2024 change exceeds this is shown with no growth (boundary or attribution)
PLACE_RANK = {"city": 0, "town": 1, "suburb": 2, "neighbourhood": 3, "village": 4, "hamlet": 5, None: 6}


def read_csv(name):
    with (EXTRACTED / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def slug(name):
    return re.sub(r"[^a-z]+", "-", name.lower()).strip("-")


def councils():
    """[{name (as Table 2.4), label, district, type_2012, population_2012}] plus Polonnaruwa from Table 15.1."""
    out = [{"name": r["council"], "label": LABELS.get(r["council"], r["council"]), "district": r["adm2_pcode"],
            "type_2012": r["type"], "population_2012": int(r["population_2012"])}
           for r in read_csv("abstract_2_4_council_population_2012.csv")]
    for r in read_csv("abstract_15_councils_2023.csv"):
        if r["type"] == "MC" and not any(same_council(c, r["adm2_pcode"], r["name"]) for c in out):
            out.append({"name": r["name"], "label": r["name"], "district": r["adm2_pcode"], "type_2012": None,
                        "population_2012": None})
    return out


def same_council(c, district, name):
    if c["district"] != district:
        return False
    if TABLE_15_NAMES.get(name) == c["name"]:
        return True
    a, b = norm(c["label"]), norm(name)
    return a == b or a.startswith(b) or b.startswith(a) or difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def osm_places():
    with zipfile.ZipFile(SOURCE_DIR / "osm" / "hotosm_lka_populated_places_osm_geojson.zip") as z:
        name = next(n for n in z.namelist() if n.endswith(".geojson"))
        data = json.loads(z.read(name))
    out = []
    for f in data["features"]:
        p = f["properties"]
        if f["geometry"] and f["geometry"]["type"] == "Point" and (p.get("name_en") or p.get("name")):
            out.append({"names": [n for n in (p.get("name_en"), p.get("name")) if n], "place": p.get("place"),
                        "adm2": p.get("adm2_pcode"), "lon": f["geometry"]["coordinates"][0],
                        "lat": f["geometry"]["coordinates"][1]})
    return out


def locate(council, places, props=()):
    """(lon, lat) of the council's town: the OSM place of its name in its district, the most important kind first;
    where OpenStreetMap has no such place (Horana, Panadura, Kattankudy), the centre of the DS division of the same
    name (COD-AB `center_lon`, `center_lat`)."""
    wanted = PLACE_NAMES.get(council["name"], []) + [council["label"], council["name"]]
    wanted += [part for w in wanted for part in re.split(r"[-\s]+", w) if len(part) > 4]
    best = None
    for rank_name, w in enumerate(wanted):
        for p in places:
            if p["adm2"] != council["district"]:
                continue
            for n in p["names"]:
                score = 1.0 if norm(n) == norm(w) else difflib.SequenceMatcher(None, norm(n), norm(w)).ratio()
                if score < 0.85:
                    continue
                key = (rank_name, -round(score, 2), PLACE_RANK.get(p["place"], 6))
                if best is None or key < best[0]:
                    best = (key, p)
        if best:
            break
    if not best:
        for p in props:
            if p["adm2_pcode"] == council["district"] and any(norm(p["adm3_name"]) == norm(w) for w in wanted):
                return float(p["center_lon"]), float(p["center_lat"])
        raise ValueError(f"no OpenStreetMap place for the council {council['name']} ({council['district']})")
    return best[1]["lon"], best[1]["lat"]


def city_sites(props, shapes, persons, grid, xy, owners, county, econ, figures, states, province_codes, to_map):
    """cities.json rows, biggest first. `shapes` are the DS polygons in projected metres and `to_map` the lon/lat
    to projected metres transformer (srilanka.TO_MAP)."""

    split = local_authority_split()
    codes = [p["adm3_pcode"] for p in props]
    index = {c: i for i, c in enumerate(codes)}
    places = osm_places()
    mc_2023 = [r for r in read_csv("abstract_15_councils_2023.csv") if r["type"] == "MC"]
    cs = councils()
    tree = shapely.STRtree(shapes)
    for c in cs:
        c["lon"], c["lat"] = locate(c, places, props)
        c["point"] = shapely.Point(*to_map.transform(c["lon"], c["lat"]))
        hit = tree.query(c["point"], predicate="intersects")
        home = codes[int(hit[0])] if len(hit) else codes[int(tree.nearest(c["point"]))]
        c["home"] = home
        listed = any(same_council(c, r["adm2_pcode"], r["name"]) for r in mc_2023)
        c["type"] = "MC" if listed or split[home]["MC"] > split[home]["UC"] else "UC"
    # attribution of each DS division's MC and UC people
    parts = defaultdict(dict)
    stray = []
    for code, p in zip(codes, props):
        for kind in ("MC", "UC"):
            n = split[code][kind]
            if not n:
                continue
            pool = [c for c in cs if c["district"] == p["adm2_pcode"] and c["type"] == kind]
            if not pool:
                pool = [c for c in cs if c["district"] == p["adm2_pcode"]] or cs
                stray.append((p["adm3_name"], kind, n))
            shape_ = shapes[index[code]]
            inside = [c for c in pool if shape_.distance(c["point"]) == 0]
            if len(inside) > 1:  # two councils in one division (Point Pedro and Valvettiturai): by their 2012 sizes
                weights = [c["population_2012"] or 1 for c in inside]
                shares = [(c, n * w / sum(weights)) for c, w in zip(inside, weights)]
            else:
                shares = [(min(pool, key=lambda c: shape_.distance(c["point"])), n)]
            for best, m in shares:
                key = best["name"], best["district"]
                parts[key][code] = parts[key].get(code, 0) + m
    if stray:
        print(f"    council people with no council of their kind in the district: {stray}")
    taken = set()
    by_area = defaultdict(list)
    for cell, k in enumerate(county):
        if k >= 0:
            by_area[k].append(cell)

    def banner(lon, lat, home):
        x, y = (float(v) for v in xy(lon, lat))
        cell = grid.cell_at(x, y)
        if cell < 0 or owners[cell] < 0 or cell in taken:
            pool = [c for c in by_area[index[home]] if c not in taken] or [
                c for c in range(grid.size) if owners[c] >= 0 and c not in taken]
            cell = min(pool, key=lambda c: math.dist(grid.center(*grid.col_row(c)), (x, y)))
        taken.add(cell)
        return x, y, cell

    def city(id, name, full, members, kind, capital=False):
        area = defaultdict(int)
        for m in members:
            for code, n in parts[m["name"], m["district"]].items():
                area[code] += n
        people = round(sum(area.values()))
        start = [m["population_2012"] for m in members]
        before = sum(start) if all(v is not None for v in start) else None
        x, y, cell = banner(members[0]["lon"], members[0]["lat"], members[0]["home"])
        row = figures(people, before)
        if row["growth"] is not None and abs(row["growth"]) > GROWTH_CAP:
            row["growth"] = None
        majority = sorted(code for code, n in area.items() if n >= 0.5 * persons[code])
        footprint = sorted({c for code in majority for c in by_area[index[code]]} | {cell})
        provinces = sorted({props[index[code]]["adm1_pcode"] for code in area})
        return dict(id=id, name=name, full=full, states=[states[province_codes.index(p)]["abbr"] for p in provinces],
                    metro=kind == "MC", capital=capital, council_type=kind, x=round(x, 1), y=round(y, 1),
                    cell=int(cell), footprint=footprint, counties=sorted(area),
                    council_parts={code: round(n) for code, n in sorted(area.items())},
                    members=[m["label"] for m in members] if len(members) > 1 else None,
                    population_2012=before, pop_series=None, **{**row, **econ.parts_fields(dict(area))})

    colombo = [next(c for c in cs if c["name"] == n) for n in COLOMBO_MEMBERS]
    out = [city("lk-colombo", "Colombo", f"Colombo conurbation · {len(colombo)} municipal and urban councils",
                colombo, "MC", capital=True)]
    for c in sorted((c for c in cs if c not in colombo), key=lambda c: -sum(parts[c["name"], c["district"]].values())):
        if not parts[c["name"], c["district"]]:
            print(f"    {c['label']}: no 2024 council population attributed, left out")
            continue
        kind = "Municipal Council" if c["type"] == "MC" else "Urban Council"
        district = props[index[c["home"]]]["adm2_name"]
        out.append(city(f"lk-{slug(c['label'])}", c["label"], f"{c['label']} {kind}, {district} District", [c],
                        c["type"]))
    return sorted(out, key=lambda c: -c["population"])


def city_of_division(places):
    """{adm3: id of the city that holds most of the division's people} (only where a city holds at least half)."""
    from .srilanka_census import ds_population

    pop = ds_population()
    out = {}
    for c in places:
        for code, n in c["council_parts"].items():
            if n >= 0.5 * pop[code]["persons"]:
                out[code] = c["id"]
    return out
