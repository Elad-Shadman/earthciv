"""Australia edition map layers: infrastructure.json, wonders.json, military.json and disasters.json.
Called from pipeline/australia.py (`write_layers`). Contracts: docs/DATA_CONTRACTS.md; worked examples:
pipeline/canada.py, pipeline/canada_military.py and pipeline/malaysia_layers.py. Rules repeated in docs/AUSTRALIA.md.

Left out for lack of open data (docs/AUSTRALIA_NEEDS.md): trade.json (no open domestic freight flows between regions;
the ABS merchandise trade files are state-to-country), personnel by base, and port throughput beyond BITRE's top ten.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date

import numpy as np
import shapely
from shapely.geometry import shape

from .australia_read import SOURCE_DIR, xlsx_rows, xlsx_table
from .malaysia_layers import dbf_rows, shp_lines

SITE_RINGS = 2
ROAD_CLASSES = [{"id": "national", "name": "National highway"}, {"id": "major", "name": "Major road"}]
RAIL_TIERS = [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Secondary line"}]
HUBS = {"L": "Large hub", "M": "Medium hub", "S": "Small hub", "N": "Nonhub airport"}
HUB_SHARE = {"L": 0.01, "M": 0.0025, "S": 0.0005}  # the FAA's shares of national boardings, as Canada applies them
PAX_YEAR = 2025
MIN_BOARDINGS = 10_000
STATE_ABBR = {"New South Wales": "NSW", "Victoria": "VIC", "Queensland": "QLD", "South Australia": "SA",
              "Western Australia": "WA", "Tasmania": "TAS", "Northern Territory": "NT",
              "Australian Capital Territory": "ACT"}


# ----------------------------------------------------------------------------------------------- placing
class Places:
    """Where a site stands: its true point, the land hex it belongs to, and that hex's LGA, city and state."""

    def __init__(self, w, states, counties, places):
        self.grid, self.xy, self.owners, self.county = w["grid"], w["xy"], w["owners"], w["county"]
        self.states, self.counties = states, counties
        self.land = np.array([i for i, o in enumerate(self.owners) if o >= 0])
        self.centres = np.array([self.grid.center(*self.grid.col_row(int(i))) for i in self.land])
        self.city_of = {}
        for c in places:  # biggest first
            for cell in c.get("footprint") or []:
                self.city_of.setdefault(cell, c["id"])
        self.index = {s["abbr"]: i for i, s in enumerate(states)}

    def place(self, lon, lat, rings=SITE_RINGS, state=None):
        """{x, y, cell, county, cbsa, state, moved} or None when no land hex lies within `rings` hexes. A site on a
        land hex (of its own state, when `state` is given) stays; one at sea or across a border moves to the nearest
        such hex and stands at its centre."""
        x, y = (float(v) for v in self.xy(lon, lat))
        cell = self.grid.cell_at(x, y)
        want = self.index.get(state) if state else None
        ok = cell >= 0 and self.owners[cell] >= 0 and (want is None or self.owners[cell] == want)
        moved = False
        if not ok:
            pool = self.land if want is None else self.land[[self.owners[c] == want for c in self.land]]
            cent = self.centres if want is None else self.centres[[self.owners[c] == want for c in self.land]]
            d = np.hypot(cent[:, 0] - x, cent[:, 1] - y)
            k = int(d.argmin())
            if d[k] > rings * math.sqrt(3) * self.grid.radius:
                if want is not None:
                    return self.place(lon, lat, rings, None)
                return None
            cell = int(pool[k])
            x, y = (float(v) for v in cent[k])
            moved = True
        k = self.county[cell]
        return {"x": round(x, 1), "y": round(y, 1), "cell": int(cell),
                "county": self.counties[k]["geoid"] if k >= 0 else None, "cbsa": self.city_of.get(cell),
                "state": self.states[self.owners[cell]]["abbr"], "moved": moved}


def point_of(binding):
    lon, lat = (float(v) for v in binding["point"]["value"][6:-1].split())
    return lon, lat


def bindings(rel):
    return json.loads((SOURCE_DIR / rel).read_text(encoding="utf8"))["results"]["bindings"]


def zipped_xlsx(zip_rel, member):
    with zipfile.ZipFile(SOURCE_DIR / zip_rel) as z:
        data = z.read(member)
    tmp = SOURCE_DIR / ".tmp_table.xlsx"
    tmp.write_bytes(data)
    return dict(xlsx_rows(tmp, 0))


# ------------------------------------------------------------------------------------------ infrastructure
def road_rail_links(w):
    from .build.infrastructure import links_of, sample_cells
    grid, xy, owners = w["grid"], w["xy"], w["owners"]

    def keep(x, y):
        cell = grid.cell_at(x, y)
        return cell >= 0 and owners[cell] >= 0

    out = {}
    for layer, filename, main, last in (("roads", "roads", 5, 8), ("rail", "railroads", 5, 99)):
        edges = {}
        for row, shp in zip(dbf_rows(SOURCE_DIR / f"natural_earth/ne_{filename}.dbf"),
                            shp_lines(SOURCE_DIR / f"natural_earth/ne_{filename}.shp")):
            rank = int(row["scalerank"] or 0)
            if shp is None or rank > last:
                continue
            x0, y0, x1, y1 = shp[0]
            if x1 < 112 or x0 > 154.5 or y1 < -44.5 or y0 > -9:
                continue
            tier = int(rank > main)
            for line in shp[1]:
                lon, lat = zip(*line)
                px, py = xy(np.array(lon), np.array(lat))
                for run in sample_cells(grid, list(zip(px.tolist(), py.tolist())), keep):
                    for a, b in links_of(grid, run):
                        if owners[a] >= 0 and owners[b] >= 0:
                            edges[(a, b)] = min(edges.get((a, b), tier), tier)
        out[layer] = [[a, b, t] for (a, b), t in sorted(edges.items())]
    return out


# BITRE airport names that are not the OurAirports municipality of the airport -> IATA code (positions still come
# from OurAirports; the code only picks the row).
AIRPORT_IATA = {
    "GOLD COAST": "OOL", "SUNSHINE COAST": "MCY", "AYERS ROCK": "AYQ", "NEWCASTLE": "NTL", "WHITSUNDAY COAST": "PPP",
    "BALLINA": "BNK", "HAMILTON ISLAND": "HTI", "PORT LINCOLN": "PLO", "KING ISLAND": "KNS", "MOUNT ISA": "ISA",
    "CANBERRA": "CBR", "SYDNEY": "SYD", "MELBOURNE": "MEL", "BRISBANE": "BNE", "PERTH": "PER", "ADELAIDE": "ADL",
    "DARWIN": "DRW", "HOBART": "HBA", "CAIRNS": "CNS", "TOWNSVILLE": "TSV", "LAUNCESTON": "LST", "AVALON": "AVV",
    "MACKAY": "MKY", "ROCKHAMPTON": "ROK", "KARRATHA": "KTA", "PORT HEDLAND": "PHE", "ALICE SPRINGS": "ASP",
    "ALBURY": "ABX", "WAGGA WAGGA": "WGA", "DUBBO": "DBO", "MILDURA": "MQL", "BROOME": "BME", "NEWMAN": "ZNE",
    "KALGOORLIE": "KGI", "PARABURDOO": "PBO", "EMERALD": "EMD", "GLADSTONE": "GLT", "BUNDABERG": "BDB",
    "HERVEY BAY": "HVB", "PROSERPINE": "PPP", "COFFS HARBOUR": "CFS", "PORT MACQUARIE": "PQQ", "TAMWORTH": "TMW",
    "ARMIDALE": "ARM", "DEVONPORT": "DPO", "BURNIE": "BWT", "GERALDTON": "GET", "ESPERANCE": "EPR", "ALBANY": "ALH",
    "LEARMONTH": "LEA", "KUNUNURRA": "KNX", "WEIPA": "WEI", "HORN ISLAND": "HID", "LONGREACH": "LRE",
    "ROMA": "RMA", "MORANBAH": "MOV", "BARCALDINE": "BCI", "CHARLEVILLE": "CTL", "TOOWOOMBA": "TWB",
    "TOOWOOMBA WELLCAMP": "WTB", "ORANGE": "OAG", "MOREE": "MRZ", "LISMORE": "LSY", "GRAFTON": "GFN",
    "BROKEN HILL": "BHQ", "MOUNT GAMBIER": "MGB", "WHYALLA": "WYA", "KANGAROO ISLAND": "KGC",
    "COOBER PEDY": "CPD", "OLYMPIC DAM": "OLP", "MERIMBULA": "MIM", "MORUYA": "MYA", "BALLINA BYRON": "BNK",
    "CHRISTMAS ISLAND": "XCH", "NORFOLK ISLAND": "NLK", "LORD HOWE ISLAND": "LDH", "COCOS ISLANDS": "CCK",
    "GOVE": "GOV", "NHULUNBUY": "GOV", "GROOTE EYLANDT": "GTE", "TINDAL": "KTR", "KATHERINE": "KTR",
    "TENNANT CREEK": "TCA", "BARROW ISLAND": "BWB", "CARNARVON": "CVQ", "EXMOUTH": "LEA", "DERBY": "DRB",
    "CURTIN": "DCN", "FITZROY CROSSING": "FIZ", "HALLS CREEK": "HCQ", "LEINSTER": "LER", "MEEKATHARRA": "MKR",
    "MOUNT MAGNET": "MMG", "WILUNA": "WUN", "BOULIA": "BQL", "BIRDSVILLE": "BVI", "THARGOMINDAH": "XTG",
    "WINDORAH": "WNR", "QUILPIE": "ULP", "CUNNAMULLA": "CMA", "ST GEORGE": "SGO", "MILES": "WLE",
    "THANGOOL": "THG", "BILOELA": "THG", "COOKTOWN": "CTN", "NORMANTON": "NTN", "BURKETOWN": "BUC",
    "DOOMADGEE": "DMD", "MORNINGTON ISLAND": "ONG", "KARUMBA": "KRB", "AURUKUN": "AUU", "LOCKHART RIVER": "IRG",
    "BAMAGA": "ABM", "NORTHERN PENINSULA": "ABM", "COEN": "CUQ", "PALM ISLAND": "PMK", "MOUNT HOTHAM": "MHU",
    "PORTLAND": "PTJ", "WARRNAMBOOL": "WMB", "FLINDERS ISLAND": "FLS", "STRAHAN": "SRN", "COBAR": "CAZ",
    "BOURKE": "BRK", "WALGETT": "WGE", "NARRABRI": "NAA", "PARKES": "PKE", "BATHURST": "BHS", "COOMA": "OOM",
    "TAREE": "TRO", "INVERELL": "IVR", "GRIFFITH": "GFF", "NARRANDERA": "NRA", "DEVONPORT TAS": "DPO",
    "BENDIGO": "BXG", "KINGSCOTE": "KGC", "MCARTHUR RIVER": "MCV", "ONSLOW": "ONS", "THURSDAY ISLAND": "TIS",
}


def airport_rows(where):
    """BITRE calendar-year passengers (regular public transport): boardings = domestic + international outbound."""
    pax = defaultdict(dict)
    for r, row in xlsx_rows(SOURCE_DIR / "infrastructure/bitre_airport_traffic_cy_1985-2025.xlsx", "Airport Passengers"):
        if r < 8 or len(row) < 13 or not isinstance(row[2], float):
            continue
        name, year = str(row[1]).strip(), int(row[2])
        pax[name][year] = {"out": row[11], "total": row[12], "dom": row[6], "intl": row[9]}
    national = pax["TOTAL AUSTRALIA"][PAX_YEAR]["out"]
    ours = {}
    with (SOURCE_DIR / "infrastructure/ourairports.csv").open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["iso_country"] == "AU":
                ours.setdefault(r["iata_code"] or r["ident"], r)
    by_town = defaultdict(list)
    for r in ours.values():
        if r["type"] in ("large_airport", "medium_airport", "small_airport") and r["iata_code"]:
            by_town[r["municipality"].upper()].append(r)
    rows, unmatched, off_map = [], [], []
    for name, years in pax.items():
        this = years.get(PAX_YEAR)
        if name == "TOTAL AUSTRALIA" or not this or not this["out"] or this["out"] < MIN_BOARDINGS:
            continue
        code = AIRPORT_IATA.get(name)
        rec = ours.get(code) if code else None
        if rec is None:
            cands = sorted(by_town.get(name, []), key=lambda r: ("large medium small".split().index(r["type"].split("_")[0]),
                                                                   r["scheduled_service"] != "yes"))
            rec = cands[0] if cands else None
        if rec is None:
            unmatched.append(name)
            continue
        at = where.place(float(rec["longitude_deg"]), float(rec["latitude_deg"]))
        if at is None:
            off_map.append(name.title())
            continue
        at.pop("moved")
        share = this["out"] / national
        hub = next((h for h in "LMS" if share >= HUB_SHARE[h]), "N")
        prev = years.get(PAX_YEAR - 1)
        rows.append(dict(id=rec["iata_code"], name=rec["name"], city=rec["municipality"] or None, hub=hub,
                         enplanements=round(this["out"]), enplanements_prev=round(prev["out"]) if prev else None,
                         passengers=round(this["total"]), international=round(this["intl"] or 0) or None,
                         cargo_t=None, year=PAX_YEAR, bitre_name=name, **at))
    rows.sort(key=lambda a: -a["enplanements"])
    return rows, unmatched, off_map


PORT_POINTS = {  # BITRE port -> (Wikidata port label, or "ne:" Natural Earth port / "place:" populated place)
    "Port Hedland": "Port of Port Hedland", "Port Walcott": "Port Walcott", "Dampier": "Karratha Gas Plant",
    "Newcastle": "Port of Newcastle", "Hay Point": "Hay Point", "Gladstone": "Port of Gladstone",
    "Abbot Point": "Abbot Point", "Weipa": "ne:Weipa", "Sydney": "Port Botany", "Melbourne": "Port of Melbourne",
    "Brisbane": "Port of Brisbane", "Fremantle": "Fremantle Harbour", "Geelong": "Port of Geelong",
    "Darwin": "Port Darwin", "Adelaide": "Port of Adelaide", "Port Kembla": "Port Kembla",
}
NOT_PORTS = {"Other Ports WA", "Various Offshore Facilities WA"}


def port_rows(where):
    """BITRE Australian Sea Freight 2023-24, Table 1.4: the ten ports exporting the most and the ten importing the most
    (international freight, million tonnes), latest year."""
    rows = zipped_xlsx("infrastructure/asf-2023-24-chapter-1.zip", "Chapter 1/Table 1.4.xlsx")
    flows = defaultdict(dict)
    head, kind, year = None, None, None
    for r in sorted(rows):
        row = rows[r]
        if len(row) > 2 and isinstance(row[2], str) and row[1] in (None, "Financial\nyear") and r < 40:
            head = [str(v).strip() if v else None for v in row]
            continue
        if len(row) > 1 and row[1] in ("Exports", "Imports"):
            kind = row[1].lower()
            continue
        if head and kind and len(row) > 1 and isinstance(row[1], str) and re.match(r"\d{4}[–-]\d{2}$", row[1]):
            fy = row[1]
            for name, v in zip(head[2:], row[2:]):
                if name and name != "All ports a" and isinstance(v, float):
                    flows[(kind, fy)][name] = v
            year = fy if year is None or fy > year else year
    latest = {k: v for k, v in flows.items() if k[1] == year}
    wiki = {b["name"]["value"]: point_of(b) for b in bindings("infrastructure/wikidata_ports.json")
            if "name" in b and "point" in b}
    ne_ports = {f["properties"]["name"]: f["geometry"]["coordinates"][:2]
                for f in json.loads((SOURCE_DIR / "natural_earth/ports.json").read_text())["features"]}
    ne_places = {f["properties"]["NAME"]: f["geometry"]["coordinates"][:2]
                 for f in json.loads((SOURCE_DIR / "natural_earth/populated_places.json").read_text())["features"]
                 if f["properties"].get("ADM0_A3") == "AUS"}
    names = sorted({n for d in latest.values() for n in d} - NOT_PORTS)
    out = []
    end_year = int(year[:4]) + 1
    for name in names:
        ref = PORT_POINTS[name]
        lonlat = ne_ports.get(ref[3:]) if ref.startswith("ne:") else ne_places.get(ref[6:]) if ref.startswith("place:") \
            else wiki.get(ref)
        if lonlat is None:
            raise ValueError(f"no position for port {name} ({ref})")
        at = where.place(*lonlat)
        if at is None:
            continue
        at.pop("moved")
        exp, imp = latest.get(("exports", year), {}).get(name), latest.get(("imports", year), {}).get(name)
        row = dict(id=re.sub(r"[^a-z]+", "-", name.lower()), name=f"Port of {name}" if not name.startswith("Port") else name,
                   type="coastal", tons=round(((exp or 0) + (imp or 0)) * 1e6), year=end_year, financial_year=year,
                   lower_bound=exp is None or imp is None,
                   placed_at="Wikidata port" if not ref.startswith(("ne:", "place:")) else
                   ("Natural Earth port" if ref.startswith("ne:") else "town (Natural Earth)"), **at)
        if exp is not None:
            row["exports"] = round(exp * 1e6)
        if imp is not None:
            row["imports"] = round(imp * 1e6)
        out.append(row)
    out.sort(key=lambda p: -p["tons"])
    for i, p in enumerate(out, 1):
        p["rank"] = i
    return out, year


def infrastructure_doc(w, where):
    links = road_rail_links(w)
    airports, unmatched, off_map = airport_rows(where)
    ports, fy = port_rows(where)
    print(f"    infrastructure: {len(links['roads'])} road links, {len(links['rail'])} rail links, {len(airports)} "
          f"airports (unmatched {unmatched}, off the map {off_map}), {len(ports)} ports")
    rules = {
        "roads": "Natural Earth 1:10m roads at scale rank 8 or less, sampled every 4 km and snapped to hex-centre links. "
                 "Class 0 (national highways): scale rank 5 or less, which holds the National Highway routes and the "
                 "capital-city motorways; class 1: scale rank 6 to 8. Natural Earth is map art, not a survey.",
        "rail": "Natural Earth 1:10m railroads, sampled every 4 km and snapped to hex-centre links; tier 0 (main line) is "
                "scale rank 5 or less, as in the U.S. edition; lower ranks are secondary lines.",
        "ports": f"BITRE Australian Sea Freight {fy} (Table 1.4): the ten ports with the most international exports by "
                 f"weight and the ten with the most imports over the last ten years, with their {fy} tonnes (both lists "
                 "together, offshore facilities left out). A port in only one list shows only that direction, so its "
                 "total is a lower bound (marked). Coastal (domestic) freight is not included. Sydney includes Port "
                 "Botany; Fremantle includes Kwinana; Weipa includes Amrun. Positions are Wikidata's port points, Natural "
                 "Earth's for Weipa, and for Dampier the Karratha Gas Plant terminal inside the port.",
        "airports": f"Every airport with {MIN_BOARDINGS:,}+ passengers boarding regular public transport flights in "
                    f"{PAX_YEAR} (BITRE airport traffic, domestic and international outbound revenue passengers), placed "
                    "with OurAirports. Hub classes apply the FAA's shares of national boardings (large 1%+, medium "
                    "0.25%+, small 0.05%+). BITRE leaves out Avalon (commercial in confidence)."
                    + (f" Off the map: {', '.join(off_map)}." if off_map else ""),
    }
    return dict(version=1, vintage={"roads": "Natural Earth v5.1.2 (1:10m)", "rail": "Natural Earth v5.1.2 (1:10m)",
                                    "ports": f"BITRE Australian Sea Freight, {fy}",
                                    "airports": f"BITRE airport traffic, calendar year {PAX_YEAR}"},
                sources=["natural_earth", "bitre_sea_freight", "wikidata_ports", "bitre_airports", "ourairports"],
                road_classes=ROAD_CLASSES, rail_tiers=RAIL_TIERS, rules=rules, hubs=HUBS, ports=ports,
                airports=airports, **links)


# ------------------------------------------------------------------------------------------------ wonders
OFF_MAP_WHS = {"577rev", "629rev", "186"}  # Heard and McDonald Islands, Macquarie Island, Lord Howe Island Group
PARKS = 15
UNIVERSITIES = 20
LANDMARKS = 10
PER_CITY = {"research_university": 2, "landmark": 1}  # the U.S. rules' metro caps
LANDMARK_SINCE = 2015
UNI_ALIASES = {"Royal Melbourne Institute of Technology": "RMIT University",
               "The University of Adelaide": "Adelaide University"}  # merged into Adelaide University (2026)


def short_name(name):
    s = re.sub(r"\s+(National Park|Region|Area)$", "", name)
    return s.replace("Australian ", "") if len(s) > 26 else s


def wonders_doc(w, where):
    out = []
    per_city = defaultdict(Counter)

    def add(rule, rank, id, name, short, kind, at, metrics, cells=None, extra=None):
        at = dict(at)
        at.pop("moved", None)
        out.append(dict(id=id, name=name, short=short, kind=kind, rule=rule, rank=rank, metrics=metrics, **at,
                        cells=cells, curated=False, **(extra or {})))

    # 1. World Heritage (UNESCO's list, via Wikidata)
    whs = {}
    for b in bindings("wonders/wikidata_world_heritage.json"):
        wid = b["whc_id"]["value"]
        base = re.match(r"\d+", wid).group()
        if base in whs and "inscribed" not in b:
            continue
        whs[base] = b
    heritage_points, off = [], []
    for base, b in sorted(whs.items(), key=lambda kv: kv[1]["name"]["value"]):
        if b["whc_id"]["value"] in OFF_MAP_WHS:
            off.append(b["name"]["value"])
            continue
        lon, lat = point_of(b)
        at = where.place(lon, lat, rings=4)
        if at is None:
            off.append(b["name"]["value"])
            continue
        crit = b.get("criteria", {}).get("value", "")
        natural = any(c in crit for c in ("(vii)", "(viii)", "(ix)", "(x)"))
        year = int(b["inscribed"]["value"][:4]) if "inscribed" in b else None
        heritage_points.append(shapely.Point(lon, lat))
        add("world_heritage", 0, f"whs-{base}", b["name"]["value"], short_name(b["name"]["value"]),
            "natural" if natural else "landmark", at,
            {"inscribed": year, "whc_id": b["whc_id"]["value"], "criteria": crit.replace("|", " ") or None},
            extra={"placed_note": "Its listed point is at sea; shown on the nearest land hex."} if at["moved"] else None)
    for k, wd in enumerate([x for x in out if x["rule"] == "world_heritage"], 1):
        wd["rank"] = k

    # 2. National parks by area (CAPAD), skipping parks that hold a World Heritage wonder's point
    parks = defaultdict(list)
    for f in json.loads((SOURCE_DIR / "parks/capad2024_national_parks.geojson").read_text())["features"]:
        p = f["properties"]
        parks[(p["NAME"], p["STATE"])].append(f)
    sized = []
    for (name, st), fs in parks.items():
        geom = shapely.union_all([shape(f["geometry"]).buffer(0) for f in fs if f["geometry"]])
        if any(geom.contains(pt) for pt in heritage_points):
            continue
        sized.append((sum(f["properties"]["GIS_AREA"] or 0 for f in fs) / 100, name, st, geom, fs[0]["properties"]["TYPE"]))
    sized.sort(key=lambda t: -t[0])
    cx, cy = w["centres"]
    for k, (km2, name, st, geom, kind) in enumerate(sized[:PARKS], 1):
        pt = geom.representative_point()
        at = where.place(pt.x, pt.y, state=st)
        proj = shapely.transform(geom, lambda c: np.column_stack(w["xy"](c[:, 0], c[:, 1])))
        cells = [int(i) for i in np.flatnonzero(shapely.contains_xy(proj, cx, cy)) if w["owners"][i] >= 0] or None
        full = name if "National Park" in name else f"{name} National Park"
        add("national_park", k, f"np-{re.sub(r'[^a-z]+', '-', name.lower()).strip('-')}-{st.lower()}", full,
            short_name(name), "natural", at, {"area_km2": round(km2), "year": 2024, "unit_type": kind}, cells)

    # 3. Research universities by HERDC research income (Department of Education), at most 2 per city
    herdc = xlsx_table(SOURCE_DIR / "wonders/herdc_research_income_1992-2024.xlsx", "1. Summary by Category", 3)
    hyear = int(max(r["Year"] for r in herdc if isinstance(r.get("Year"), float)))
    ranked = sorted((r for r in herdc if r.get("Year") == float(hyear) and r.get("Total")), key=lambda r: -r["Total"])
    unis = {}
    for b in bindings("wonders/wikidata_universities.json"):
        if "name" in b and "point" in b:
            unis.setdefault(b["name"]["value"], point_of(b))
    dropped, nopoint, k = [], [], 0
    for r in ranked:
        if k >= UNIVERSITIES:
            break
        full = r["Higher Education Provider"].strip()
        key = UNI_ALIASES.get(full, re.sub(r"^The ", "", full))
        if key not in unis:
            nopoint.append(full)
            continue
        at = where.place(*unis[key])
        city = at["cbsa"]
        if city and per_city["research_university"][city] >= PER_CITY["research_university"]:
            dropped.append(full)
            continue
        per_city["research_university"][city] += 1
        k += 1
        add("research_university", k, f"uni-{int(r['HEP Code'])}", re.sub(r"^The ", "", full),
            re.sub(r"^(The )?University of ", "", re.sub(r" University$", "", full)), "university", at,
            {"research_income": round(r["Total"]), "year": hyear, "cohort": r.get("Cohort"),
             **({"position_of": key} if key != re.sub(r"^The ", "", full) else {})})

    # 4. Landmarks: the places with the most visitors a year in Wikidata (a statement from LANDMARK_SINCE on), one per
    # city, leaving out places already wonders
    taken = {x["name"].split(" (")[0] for x in out} | {"Uluṟu-Kata Tjuṯa National Park", "Kakadu National Park"}
    latest = {}
    for b in bindings("wonders/wikidata_visitors.json"):
        if "point" not in b or "year" not in b or "name" not in b:
            continue
        y = int(b["year"]["value"][:4])
        name = b["name"]["value"]
        if y < LANDMARK_SINCE or name in taken or "national park" in b.get("types", {}).get("value", ""):
            continue
        if name not in latest or latest[name][0] < y:
            latest[name] = (y, int(float(b["visitors"]["value"])), point_of(b), b.get("types", {}).get("value", ""))
    k = 0
    for name, (y, visitors, (lon, lat), types) in sorted(latest.items(), key=lambda kv: -kv[1][1]):
        if k >= LANDMARKS:
            break
        at = where.place(lon, lat)
        city = at and at["cbsa"]
        if at is None or (city and per_city["landmark"][city] >= PER_CITY["landmark"]):
            continue
        per_city["landmark"][city] += 1
        k += 1
        add("landmark", k, "lm-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-"), name, short_name(name),
            "landmark", at, {"visitors": visitors, "year": y, "types": types.split("|")[0] or None})
    print(f"    wonders: {Counter(x['rule'] for x in out)}; universities without a position {nopoint}, "
          f"capped {dropped}; heritage off the map {off}")
    order = {r: i for i, r in enumerate(("world_heritage", "national_park", "research_university", "landmark"))}
    return {
        "version": 1,
        "vintage": {"world_heritage": "UNESCO World Heritage List (via Wikidata), inscriptions to 2025",
                    "parks": "CAPAD 2024 (30 June 2024)", "universities": f"HERDC research income, {hyear}",
                    "landmarks": "Wikidata visitor statements, as retrieved"},
        "sources": ["wikidata_world_heritage", "capad_terrestrial", "herdc_income", "wikidata_universities",
                    "wikidata_visitors"],
        "national": {"world_heritage": len([x for x in out if x["rule"] == "world_heritage"]) + len(off),
                     "national_parks": len(parks), "research_income_year": hyear},
        "rules": [
            {"id": "world_heritage", "kind": "landmark", "kinds": ["natural", "landmark"], "year": 2025,
             "listed": "UNESCO World Heritage Site",
             "text": f"Every Australian property on UNESCO's World Heritage List, as Wikidata records it (whc.unesco.org "
                     f"refuses automated requests), ordered by name, not ranked. Serial properties (the Gondwana "
                     f"Rainforests, the Convict Sites, the Fossil Mammal Sites) stand at one listed point. Off the map: "
                     f"{', '.join(off)}. Natural or mixed properties are drawn as natural, cultural ones as landmarks."},
            {"id": "national_park", "kind": "natural", "kinds": ["natural"], "year": 2024, "measure": "area_km2",
             "measure_name": "area (km²)", "among": "national parks",
             "text": f"The {PARKS} largest national parks by area in the Collaborative Australian Protected Areas "
                     "Database (CAPAD 2024), leaving out parks that hold a World Heritage wonder (Kakadu, Uluru-Kata "
                     "Tjuta and others are wonders already). Australia publishes no national count of park visits (each "
                     "state counts its own, irregularly), so parks are ranked by size, not by visitors as in the U.S."},
            {"id": "research_university", "kind": "university", "year": hyear, "measure": "research_income",
             "measure_name": "research income (A$)",
             "text": f"The {UNIVERSITIES} universities with the most research income in {hyear} (Department of "
                     f"Education, Higher Education Research Data Collection), at most {PER_CITY['research_university']} "
                     f"per city, as in the U.S. edition. Left out by the city cap: {', '.join(dropped) or 'none'}. "
                     "Campus points come from Wikidata; the University of Adelaide is shown at the point of Adelaide "
                     "University, into which it merged in 2026."},
            {"id": "landmark", "kind": "landmark", "measure": "visitors", "measure_name": "visitors a year",
             "among": "places with a visitor count in Wikidata",
             "text": f"The {LANDMARKS} most-visited places among those Wikidata gives a yearly visitor count from "
                     f"{LANDMARK_SINCE} on (galleries, museums, a water park), each with its latest count, at most one "
                     "per city. Not a complete list: Australia publishes no national attendance table."},
        ],
        "wonders": sorted(out, key=lambda x: (order[x["rule"]], x["rank"]))}


# ------------------------------------------------------------------------------------------------ military
EXCLUDE_TYPES = ("ship", "shipwreck", "submarine", "destroyer", "corvette", "minesweeper", "frigate", "cruiser",
                 "gunboat", "patrol vessel", "museum", "Taoist")
BASE_TYPES = ("airbase", "naval base", "naval shore establishment", "submarine base", "naval airbase",
              "military base", "barracks")


def defence_sites(where):
    """Current defence establishments among Wikidata's sites: RAAF bases, HMAS shore establishments and barracks."""
    out, skipped = {}, Counter()
    for b in bindings("military/wikidata_defence_sites.json"):
        if "name" not in b or "point" not in b:
            continue
        name, types = b["name"]["value"], b.get("types", {}).get("value", "")
        ops = b.get("operators", {}).get("value", "")
        if "dissolved" in b:
            skipped["dissolved"] += 1
            continue
        if any(t in types for t in EXCLUDE_TYPES) or re.search(r"Railway|Police|Single Men|Arch|Casemate|Battery|"
                                                                r"Fortification|heritage structures|HMS ", name):
            skipped["not a base"] += 1
            continue
        if name.startswith("RAAF Base "):
            comp = "air_force"
        elif name.startswith("HMAS ") or name.startswith("Naval Base") or "naval" in types:
            comp = "navy"
        elif name.endswith("Barracks") or re.search(r"Army Base|Training Area", name):
            comp = "army"
        else:
            skipped["unclear"] += 1
            continue
        if not any(t in types for t in BASE_TYPES) and "Training Area" not in name:
            skipped["no base type"] += 1
            continue
        if "United States" in ops and "Royal Australian" not in ops:
            skipped["foreign"] += 1
            continue
        lon, lat = point_of(b)
        at = where.place(lon, lat)
        if at is None:
            skipped["off the map"] += 1
            continue
        at.pop("moved")
        sid = "mil-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-")
        if sid in out:
            continue
        out[sid] = dict(id=sid, name=name, component=comp, joint=False, status="act", tier="base", curated=False,
                        area_km2=None, cells=None, wikidata=b["item"]["value"].rsplit("/", 1)[-1], **at,
                        state_filed=at["state"])
    print(f"    military: {len(out)} bases {Counter(x['component'] for x in out.values())}; skipped {dict(skipped)}")
    return list(out.values())


def military_doc(where, states, places, econ):
    bases = defence_sites(where)
    bases.sort(key=lambda x: (x["state"], x["name"]))

    def census(geo, code):
        p = econ.census.profile(geo, code) or {}
        pop15 = p.get("population_15")
        serving, vets = p.get("armed_forces"), p.get("veterans")
        return {"population_15": pop15, "serving": serving, "serving_regular": p.get("armed_forces_regular"),
                "veterans": vets, "serving_share": p.get("armed_forces_pct"), "veterans_share": p.get("veterans_pct")}

    state_rows = {s["abbr"]: {"census": census("STE", s["code"])} for s in states}
    nat = census("AUS", "AUS")
    cities, place_rows = {}, {}
    for c in places:
        cz = census("SUA", c["sua"])
        place_rows[c["id"]] = cz
        foot = set(c["footprint"])
        mine = [b for b in bases if b["cell"] in foot]
        share, n = cz["serving_share"] or 0, cz["serving"] or 0
        if mine and (share >= 0.01 or (n >= 2000 and share >= 0.003)):
            navy = sum(1 for b in mine if b["component"] == "navy")
            cities[c["id"]] = {"tier": "fortress" if share >= 0.03 else "garrison", "armed_forces": n, "share": share,
                               "naval": navy > len(mine) - navy, "installations": [b["id"] for b in mine][:8],
                               "installation_count": len(mine)}
    print(f"    encampments: {[(next(p['name'] for p in places if p['id'] == k), v['tier']) for k, v in cities.items()]}")
    return {
        "version": 1, "vintage": {"installations": "Wikidata, as retrieved", "census": "2021 Census"},
        "sources": ["wikidata_military", "census_gcp"],
        "rule": "A city gets an Encampment when (a) a defence base on this map lies on one of its hexes, and (b) "
                "residents serving in the Australian Defence Force (Regular or Reserves; 2021 Census, table G22, where "
                "they live) are at least 1% of residents aged 15 and over who answered, or at least 2,000 and at least "
                "0.3%. Tier: 'fortress' at 3% or more, otherwise 'garrison'. 'naval' when its Navy bases outnumber "
                "the others.",
        "rules": {
            "tier": "Defence publishes no land area or headcount by base, so every base has the same tier ('base'); "
                    "none is 'major'.",
            "installations": "Current defence establishments among Wikidata's items in Australia operated by the ADF "
                             "or typed as military bases: RAAF bases, HMAS shore establishments and naval bases, and "
                             "Army barracks and training areas. Ships, wrecks, museums, heritage-only sites, items "
                             "with an end date and US facilities are left out. Not an official list.",
            "encampment": "See rule.",
        },
        "labels": {
            "age": "15+", "bases": "Defence bases", "lands": "training areas drawn", "source": "census_gcp",
            "census_date": "August 2021", "forces": "the Australian Defence Force (Regular or Reserves)",
            "table": "table G22", "places": "every city",
            "callout": "Defence publishes no headcount or land area by base, so every base is drawn the same size.",
            "bases_note": "Defence bases as Wikidata lists them (RAAF bases, HMAS establishments, Army barracks and "
                          "training areas): every circle is the same size",
            "serving_note": "serving means the Regular forces or the Reserves. Defence publishes no personnel by base "
                            "or spending by state.",
            "directory": "the bases as Wikidata lists them, retrieved in 2026", "region_col": "State"},
        "flagships": [],
        "caveats": "Base points are Wikidata's and the list is not official: it can hold an establishment that has "
                   "closed where Wikidata records no end date, and miss one it does not type as a base. Defence "
                   "publishes no personnel or land area by base. Serving members and veterans are 2021 Census counts of residents aged 15 and over "
                   "by where they live (the first census to ask), not by where they serve.",
        "components": [{"id": "army", "name": "Australian Army"}, {"id": "navy", "name": "Royal Australian Navy"},
                       {"id": "air_force", "name": "Royal Australian Air Force"}],
        "installations": bases, "ranges": [], "states": state_rows,
        "national": {"census": nat, "bases": len(bases), "ranges": 0},
        "cities": cities, "places": place_rows,
    }


# ------------------------------------------------------------------------------------------------ disasters
DIS_TYPES = [
    ("hurricane", "Tropical cyclones", ["Cyclone"]),
    ("flood", "Floods", ["Flood"]),
    ("fire", "Bushfires", ["Bushfire"]),
    ("severe_storm", "Storms and tornadoes", ["Storm", "Tornado", "Storm surge"]),
    ("other", "Other", []),
]
RECENT_DAYS = 365


def hazard_type(text):
    parts = [p.strip() for p in (text or "").split(",")]
    for tid, _, names in DIS_TYPES:  # the first matching type in this order wins (cyclone before flood before fire)
        if any(p in names for p in parts):
            return tid
    return "other"


def disasters_doc(states, counties):
    rows = list(csv.DictReader((SOURCE_DIR / "disasters/drfa_activation_history_2026-08-11.csv").open(encoding="utf-8-sig")))
    as_of = "2026-08-11"
    geoids = {c["geoid"] for c in counties}
    remap = {"71300": "71500"}  # the old East Arnhem code: its activations count for today's East Arnhem
    events = {}
    lga_events = defaultdict(dict)
    for r in rows:
        agrn = r["agrn"]
        t = hazard_type(r["hazard_type"])
        st = STATE_ABBR.get(r["STATE"].strip(), r["STATE"].strip())
        ev = events.setdefault(agrn, {"agrn": agrn, "title": re.sub(r"^AGRN \d+ - [A-Z]+ - ", "", r["event_name"]).strip(),
                                       "type": t, "hazard": r["hazard_type"], "date": r["disaster_start_date"],
                                       "state": st, "lgas": set(), "areas": 0})
        ev["areas"] += 1
        if r["Location_Type"] == "LGA":
            code = remap.get(r["Location_code"], r["Location_code"])
            if code in geoids:
                ev["lgas"].add(code)
                lga_events[code][agrn] = (t, r["disaster_start_date"])
    dates = sorted(e["date"] for e in events.values() if e["date"])
    window = [dates[0], as_of]
    types = [{"id": tid, "name": name, "incident_types": names} for tid, name, names in DIS_TYPES]
    cols = ["geoid", "total"] + [t["id"] for t in types] + ["last_date"]
    out_rows = []
    counts = {}
    for c in counties:
        ev = lga_events.get(c["geoid"], {})
        by = Counter(t for t, _ in ev.values())
        counts[c["geoid"]] = len(ev)
        out_rows.append([c["geoid"], len(ev), *[by[t["id"]] for t in types],
                         max((d for _, d in ev.values()), default=None)])
    by_state = {}
    for s in states:
        mine = [e for e in events.values() if e["state"] == s["abbr"]]
        by_state[s["abbr"]] = {"total": len(mine), "statewide": 0,
                               "by_type": {t["id"]: sum(1 for e in mine if e["type"] == t["id"]) for t in types}}
    cutoff = date.fromisoformat(as_of).toordinal() - RECENT_DAYS
    recent = [{"disaster": int(e["agrn"]) if e["agrn"].isdigit() else e["agrn"], "type": e["type"],
               "incident_type": e["hazard"], "title": e["title"], "date": e["date"], "state": e["state"],
               "counties": sorted(e["lgas"]), "statewide": False, "areas": e["areas"]}
              for e in events.values() if e["date"] and date.fromisoformat(e["date"]).toordinal() >= cutoff]
    recent.sort(key=lambda e: e["date"], reverse=True)
    print(f"    disasters: {len(events)} DRFA events since {window[0]}, {sum(1 for v in counts.values() if v)} LGAs with one")
    return {
        "version": 1, "sources": ["nema_drfa"],
        "vintage": {"fema": f"NEMA DRFA activation history as of {as_of}"},
        "fema": {
            "label": "DRFA activations", "agency": "DRFA", "id_prefix": "AGRN ",
            "callout": "An activation is an administrative act that unlocks Commonwealth and state recovery funding, "
                       "not a measure of damage.",
            "heading": "disaster events with recovery funding activated", "noun": "activation", "nouns": "activations",
            "areas_title": "Places the activation named: LGAs and, for some events, suburbs",
            "window": window, "as_of": as_of,
            "rule": "Distinct disaster events (AGRN numbers) for which the Disaster Recovery Funding Arrangements were "
                    "activated for the Local Government Area, from NEMA's activation history (it holds events from "
                    f"September 2017 on, to {as_of}). Each event counts once per LGA, under its main hazard (cyclone "
                    "before flood, flood before bushfire, then storm). Activations for suburbs alone (SAL) count for the "
                    "event and the state, not for an LGA.",
            "types": types, "counties": {"columns": cols, "rows": out_rows}, "states": by_state,
            "recent_days": RECENT_DAYS, "recent": recent},
        "lga_counts": counts, "window": window,
    }


# ------------------------------------------------------------------------------------------------ build hook
def write_layers(write, w, states, counties, places, state_data, nation_row, lga_rows, econ=None):
    where = Places(w, states, counties, places)
    write("infrastructure", infrastructure_doc(w, where))
    write("wonders", wonders_doc(w, where))
    if econ is not None:
        write("military", military_doc(where, states, places, econ))
    dis = disasters_doc(states, counties)
    write("disasters", {k: v for k, v in dis.items() if k not in ("lga_counts", "window")})
    return {"disasters": dis}
