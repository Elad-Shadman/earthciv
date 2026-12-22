"""Truth gates for the Romania edition (web/data/ro): facts a person would catch in two minutes, checked on every run.

These are not format checks. Each one states something true about Romania, checked by hand against its source, and
fails if the built map says otherwise: a county seat in the wrong county, a banner outside its county, a sea where
the Danube Delta is. Add a fact whenever a reviewer finds an error, so it cannot come back.
"""

from __future__ import annotations

import json
import math
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web" / "data" / "ro"

LAND, OCEAN, COAST, LAKE = range(4)
CENSUS_TOTAL = 19_053_815  # RPL2021, INS definitive results

# The capital of every county (reședința de județ), by vehicle-plate code. Ilfov's is Buftea, a town (oraș).
COUNTY_SEATS = {
    "AB": "Alba Iulia", "AR": "Arad", "AG": "Pitești", "BC": "Bacău", "BH": "Oradea", "BN": "Bistrița",
    "BT": "Botoșani", "BV": "Brașov", "BR": "Brăila", "BZ": "Buzău", "CS": "Reșița", "CL": "Călărași",
    "CJ": "Cluj-Napoca", "CT": "Constanța", "CV": "Sfântu Gheorghe", "DB": "Târgoviște", "DJ": "Craiova",
    "GL": "Galați", "GR": "Giurgiu", "GJ": "Târgu Jiu", "HR": "Miercurea Ciuc", "HD": "Deva", "IL": "Slobozia",
    "IS": "Iași", "IF": "Buftea", "MM": "Baia Mare", "MH": "Drobeta-Turnu Severin", "MS": "Târgu Mureș",
    "NT": "Piatra Neamț", "OT": "Slatina", "PH": "Ploiești", "SM": "Satu Mare", "SJ": "Zalău", "SB": "Sibiu",
    "SV": "Suceava", "TR": "Alexandria", "TM": "Timișoara", "TL": "Tulcea", "VS": "Vaslui", "VL": "Râmnicu Vâlcea",
    "VN": "Focșani", "B": "București",
}
# RPL2021 resident population (INS), the largest cities in order.
LARGEST = ["București", "Cluj-Napoca", "Iași", "Constanța", "Timișoara", "Brașov", "Craiova", "Galați"]
CENSUS = {"București": 1_716_961, "Cluj-Napoca": 286_598, "Iași": 271_692}
# Places on the map: (what, lon, lat, check)
PLACES = [
    ("Danube Delta, Sulina arm", 29.45, 45.15, ("county", "TL")),
    ("Black Sea off Constanța", 30.3, 44.1, ("water", (OCEAN, COAST))),
    ("Făgăraș Mountains, near Moldoveanu", 24.74, 45.60, ("relief_at_least", 3)),
    ("Retezat Mountains", 22.87, 45.36, ("relief_at_least", 3)),
    ("Ceahlău massif", 25.95, 46.98, ("relief_at_least", 2)),
    ("Apuseni, Vlădeasa", 22.8, 46.75, ("relief_at_least", 2)),
    ("Transylvanian Plateau at Cluj", 23.6, 46.77, ("relief_is", 1)),
    ("Bărăgan plain", 27.6, 44.6, ("relief_at_most", 1)),
    ("Hungarian plain west of Oradea", 21.4, 47.1, ("foreign", True)),
    ("Bulgaria south of the Danube at Ruse", 25.95, 43.75, ("foreign", True)),
    ("Moldova east of the Prut at Chișinău", 28.85, 47.0, ("foreign", True)),
]


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf8"))


class Grid:
    """world.json's pointy-top odd-r hex grid (pipeline/core/hexgrid.py)."""

    def __init__(self, g):
        self.r, self.cols, self.rows = g["radius"], g["cols"], g["rows"]

    def center(self, i):
        col, row = i % self.cols, i // self.cols
        return math.sqrt(3) * self.r * (col + 0.5 * (row & 1)), 1.5 * self.r * row

    def cell_at(self, x, y):
        row_guess = round(y / (1.5 * self.r))
        best = None
        for row in range(row_guess - 1, row_guess + 2):
            for col in range(round(x / (math.sqrt(3) * self.r)) - 1, round(x / (math.sqrt(3) * self.r)) + 2):
                if 0 <= row < self.rows and 0 <= col < self.cols:
                    i = row * self.cols + col
                    d = math.dist(self.center(i), (x, y))
                    if best is None or d < best[0]:
                        best = (d, i)
        return best[1] if best else -1


def to_map(lon, lat, proj):
    from pyproj import Transformer  # build group; skipped below when absent
    t = Transformer.from_crs(4326, f"+proj=laea +lat_0={proj['lat_0']} +lon_0={proj['lon_0']} +datum=WGS84 +units=m",
                             always_xy=True)
    x, y = t.transform(lon, lat)
    return x / 1000 - proj["west_km"], proj["north_km"] - y / 1000


@unittest.skipUnless((DATA / "world.json").exists(), "Romania edition not built")
class RomaniaTruthTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world, cls.cities, cls.states = load("world"), load("cities"), load("states")
        cls.nation, cls.edition, cls.uats = load("nation"), load("edition"), load("counties")
        cls.grid = Grid(cls.world["grid"])
        cls.abbr = [s["abbr"] for s in cls.world["states"]]
        cls.by_name = {}
        for c in cls.cities:
            cls.by_name.setdefault(c["name"], []).append(c)

    def test_counts(self):
        self.assertEqual(len(self.world["states"]), 42)
        self.assertEqual(len(self.world["counties"]), 3181)
        self.assertEqual(len({c["geoid"] for c in self.world["counties"]}), 3181, "SIRUTA codes are unique")
        types = [c["type"] for c in self.world["counties"]]
        self.assertEqual((types.count("municipiu"), types.count("oraș"), types.count("comună")), (103, 216, 2862))

    def test_every_county_seat_is_a_town_of_its_own_county(self):
        for abbr, name in COUNTY_SEATS.items():
            with self.subTest(county=abbr, seat=name):
                found = [c for c in self.cities if c["name"].replace("-", " ") == name.replace("-", " ")
                         and c["states"] == [abbr]]
                self.assertEqual(len(found), 1, f"{name} not found once in {abbr}")
                expected_metro = name != "Buftea"
                self.assertEqual(found[0]["metro"], expected_metro, f"{name}: municipiu flag")

    def test_banners_sit_in_their_own_county(self):
        """The Harvard-in-Maine gate: a town's banner hex and its true position are in its county."""
        for c in self.cities:
            with self.subTest(town=c["name"]):
                self.assertEqual(self.abbr[self.world["owner"][c["cell"]]], c["states"][0], "banner hex")
                # The true position is inside the town's own UAT (the build checks that on the boundaries). At 5 km
                # a town near a county line can sit in a hex its neighbour owns, but never far from its own county.
                mine = [i for i, o in enumerate(self.world["owner"]) if o >= 0 and self.abbr[o] == c["states"][0]]
                gap = min(math.dist(self.grid.center(i), (c["x"], c["y"])) for i in mine)
                self.assertLess(gap, 2 * self.grid.r, "true position is far from its county")

    def test_banner_cells_are_unique(self):
        cells = [c["cell"] for c in self.cities]
        self.assertEqual(len(cells), len(set(cells)))

    def test_largest_cities_in_order(self):
        ranked = [c["name"] for c in sorted(self.cities, key=lambda c: -c["population"])][:len(LARGEST)]
        self.assertEqual(ranked, LARGEST)
        for name, people in CENSUS.items():
            self.assertEqual(self.by_name[name][0]["population"], people, name)
        self.assertTrue(self.by_name["București"][0]["capital"])
        self.assertEqual(sum(c["capital"] for c in self.cities), 1)

    def test_census_matches_ins_table(self):
        """RPL2021 table 1.22 (INS): Romania's total exactly, counties that add up, and UATs that Wikidata's copy of
        the census had wrong (Cornu Luncii, Ștei, Constanța...) or missing (Grințieș), checked by hand in the table."""
        total = self.nation["nation"]["population"]
        self.assertEqual(total, CENSUS_TOTAL)
        self.assertEqual(total, sum(s["population"] for s in self.states), "counties add up to the nation")
        cols = self.uats["columns"]
        pop = {r[cols.index("geoid")]: r[cols.index("population")] for r in self.uats["rows"]}
        for siruta, people in {"147786": 6177, "26840": 5398, "122864": 1925, "60419": 263688, "100576": 20586,
                               "179249": 43588, "102035": 9480, "130534": 180540, "143450": 134309}.items():
            self.assertEqual(pop[siruta], people, siruta)
        states = {s["abbr"]: s["population"] for s in self.states}
        self.assertEqual(states["SV"], 642551)
        self.assertEqual(states["NT"], 454203)

    def test_town_quotients_compare_employees_with_employees(self):
        """A town's jobs are INS employees (FOM104D), so the panel, City View's Workforce tab and its Most specialised
        industries all compare them with Romania's employees (nation.json area_jobs), not its whole employed
        population: Bucharest's 114,150 IT jobs are one quotient everywhere."""
        town = next(c for c in self.cities if c["id"] == "179132")
        n = self.nation["nation"]
        self.assertEqual(town["employed_kind"], "employees")
        self.assertEqual(n["area_jobs_year"], town["employed_year"])
        lq = (town["jobs"]["information"] / town["employed"]) / (n["area_jobs"]["information"] / n["area_employed"])
        top = {t["naics"]: t for t in load("districts")["cities"]["179132"]["top"]}
        self.assertEqual(top["information"]["emp"], round(town["jobs"]["information"]))
        self.assertAlmostEqual(lq, top["information"]["lq"], places=2)

    def test_gdp_per_person_divides_by_the_gdp_year(self):
        """Counties and Romania divide GDP by Eurostat's average population of the GDP's year (nama_10r_3popgdp), so
        Ilfov is Eurostat's own €17,500 a person in 2024 (EUR_HAB), not ~€19,200 by the 2021 census. Towns have no
        per-person GDP: theirs is the county's split by where people work."""
        il = next(s for s in self.states if s["abbr"] == "IF")
        if il["gdp_year"] == 2024:
            self.assertEqual(round(il["gdp"] / il["gdp_population"], -2), 17500)
        for s in self.states:
            self.assertNotEqual(s["gdp_population"], s["population"], s["abbr"])
        n = self.nation["nation"]
        self.assertEqual(n["gdp_population"], sum(s["gdp_population"] for s in self.states))
        for c in self.cities:
            self.assertIsNone(c["gdp_population"], c["name"])
            self.assertIsNone(c["ranks"]["gdp_per_capita"], c["name"])

    def test_euro_figures_use_the_ecb_rate(self):
        """Eurostat converts lei to euros at the ECB's annual average: 4.9746 lei per euro in 2024 (ECB, ert_bil_eur_a).
        The build checks GDP in lei ÷ GDP in euros against it; the rate is shown with every euro figure."""
        n = self.nation
        self.assertEqual(n["exchange_rate"]["year"], n["nation"]["gdp_year"])
        if n["nation"]["gdp_year"] == 2024:
            self.assertEqual(n["exchange_rate"]["lei_per_eur"], 4.9746)
        gold = next(y for y in n["yields"] if y["key"] == "gold")
        self.assertIn(f"{n['exchange_rate']['lei_per_eur']:.4f} lei", gold["description"])

    def test_economy_matches_its_sources(self):
        """Romania's GDP in 2024 was €353.4 billion (Eurostat, nama_10r_3gdp, sum of NUTS 3); 7,700.2 thousand people
        were employed in 2025 (INS FOM103G); Bucharest has the highest GDP per resident and the highest net wage."""
        nat = self.nation["nation"]
        if nat["gdp_year"] == 2024:
            self.assertLess(abs(nat["gdp"] / 353.4e9 - 1), 0.001, nat["gdp"])
        self.assertEqual(nat["employed"], 7_700_200)
        best = max(self.states, key=lambda s: s["gdp"] / s["population"])
        self.assertEqual(best["abbr"], "B")
        self.assertEqual(max(self.states, key=lambda s: s["net_wage"] or 0)["abbr"], "B")
        self.assertEqual(sum(s["gdp"] for s in self.states), nat["gdp"])

    def test_power_plants_and_sites_are_in_their_counties(self):
        """Positions are checked against a second source; these would catch the JRC errors the build corrects."""
        res = load("resources")
        by_name = {i["name"]: i for i in res["items"]}
        expect = {"NPP Cernavoda": ("nuclear", "CT"), "HPP Portile de Fier I": ("hydro", "MH"),
                  "HPP Stejaru": ("hydro", "NT"),  # JRC puts it in Constanța county
                  "HPP Mariselu": ("hydro", "CJ"),  # JRC puts it in Bistrița-Năsăud county
                  "TPP Turceni": ("coal_plant", "GJ"), "TPP Rovinari": ("coal_plant", "GJ"),
                  "Salina Turda": ("salt", "CJ"), "Salina Praid": ("salt", "HR"), "Roșia Poieni": ("copper", "AB")}
        for name, (kind, county) in expect.items():
            with self.subTest(site=name):
                self.assertIn(name, by_name)
                self.assertEqual((by_name[name]["type"], by_name[name]["state"]), (kind, county))
        self.assertEqual([i["state"] for i in res["items"] if i["type"] == "nuclear"], ["CT"])
        energy = {s["abbr"]: s["energy"]["total"] for s in self.states}
        self.assertEqual(max(energy, key=energy.get), "GJ", "Gorj (Turceni, Rovinari) has the most mapped capacity")

    def test_airports_port_and_world_heritage(self):
        infra, wonders = load("infrastructure"), load("wonders")
        airports = infra["airports"]
        self.assertEqual((airports[0]["id"], airports[0]["state"]), ("OTP", "IF"), "Henri Coandă is in Ilfov")
        self.assertEqual(airports[0]["hub"], "L")
        where = {a["id"]: a["state"] for a in airports}
        self.assertEqual((where.get("CLJ"), where.get("TSR"), where.get("IAS")), ("CJ", "TM", "IS"))
        self.assertTrue(all(a["enplanements"] < a["passengers"] for a in airports if a["enplanements"]))
        self.assertEqual([(p["name"], p["state"]) for p in infra["ports"]], [("Port of Constanța", "CT")])
        self.assertGreater(len(infra["roads"]), 300)
        self.assertGreater(len(infra["rail"]), 300)
        w = {x["short"]: x["state"] for x in wonders["wonders"] if x["rule"] == "world_heritage"}
        self.assertEqual(len(w), 11, "UNESCO lists 11 Romanian properties (to 2024)")
        for short, county in {"Danube Delta": "TL", "Sighișoara": "MS", "Horezu Monastery": "VL",
                              "Brâncuși Ensemble": "GJ", "Roșia Montană": "AB", "Dacian Fortresses": "HD"}.items():
            with self.subTest(wonder=short):
                self.assertEqual(w.get(short), county)

    def test_osm_roads_parks_and_monuments(self):
        """Roads from OpenStreetMap: motorways (class 0) run from Bucharest towards Pitești (A1) and Constanța (A2);
        national roads reach every county. Wonders: the 13 national parks, and class-A monuments led by Bran Castle."""
        infra, wonders, world = load("infrastructure"), load("wonders"), load("world")
        owner = world["owner"]
        abbr = [s["abbr"] for s in world["states"]]
        motorway = {abbr[owner[c]] for a, b, cls in infra["roads"] if cls == 0 for c in (a, b)}
        for county in ("B", "IF", "AG", "CT", "CJ", "TM", "AR"):
            self.assertIn(county, motorway)
        reached = {abbr[owner[c]] for a, b, _ in infra["roads"] for c in (a, b)}
        self.assertEqual(reached, set(abbr), "every county has a national road")
        self.assertIn("OpenStreetMap", infra["vintage"]["roads"])
        rules = defaultdict(list)
        for x in wonders["wonders"]:
            rules[x["rule"]].append(x)
        parks = {x["short"]: x["state"] for x in rules["national_park"]}
        self.assertEqual(len(parks), 13)
        self.assertEqual((parks["Retezat"], parks["Piatra Craiului"], parks["Munții Rodnei"]), ("HD", "BV", "BN"))
        self.assertEqual(len(rules["landmark"]), 20)
        top = rules["landmark"][0]
        self.assertEqual((top["name"], top["state"]), ("Castelul Bran", "BV"))
        self.assertEqual(len({x["cell"] for x in wonders["wonders"] if x["rule"] == "landmark"}), 20)

    def test_daily_life(self):
        """INS locality tables per resident: deaths outnumber births in most UATs; Bucharest and the university towns
        have the most doctors; the seaside and mountain resorts the most tourist nights."""
        c = load("counties")
        col = {k: c["columns"].index(k) for k in c["columns"]}
        rows = {(r[col["name"]], r[col["state"]]): r for r in c["rows"]}
        get = lambda name, st, k: rows[(name, st)][col[k]]
        natural = [r[col["natural_change"]] for r in c["rows"] if r[col["natural_change"]] is not None]
        self.assertGreater(len(natural), 3100)
        self.assertGreater(sum(v < 0 for v in natural) / len(natural), 0.7)
        doctors = sorted(r[col["doctors"]] for r in c["rows"] if r[col["doctors"]] is not None)
        median = doctors[len(doctors) // 2]
        for town, st in (("București", "B"), ("Cluj-Napoca", "CJ"), ("Iași", "IS"), ("Târgu Mureș", "MS")):
            self.assertGreater(get(town, st, "doctors"), 5 * median, town)
        tourism = sorted((r[col["tourism"]], r[col["name"]]) for r in c["rows"] if r[col["tourism"]] is not None)
        top = {name for _, name in tourism[-15:]}
        self.assertTrue(top & {"Eforie", "Mangalia", "Băile Herculane", "Sinaia", "Predeal", "Băile Felix",
                               "Sânmartin", "Costinești"}, top)
        for k in ("living_space", "water_use", "birth_rate", "net_migration"):
            vals = [r[col[k]] for r in c["rows"] if r[col[k]] is not None]
            self.assertGreater(len(vals), 2000, k)
        space = [r[col["living_space"]] for r in c["rows"] if r[col["living_space"]] is not None]
        self.assertTrue(all(5 < v < 300 for v in space), (min(space), max(space)))  # Brebu Nou: holiday homes
        lenses = {x["id"]: x for x in load("lenses")["lenses"]}
        for k in ("birth_rate", "natural_change", "net_migration", "tourism", "living_space", "water_use", "doctors"):
            self.assertIn(k, lenses)

    def test_earthquakes_cluster_in_vrancea(self):
        """Vrancea, at the bend of the Carpathians, has most of Romania's earthquakes and the strongest (1940, M7.7);
        Cluj, on the Transylvanian Plateau, has almost none."""
        try:
            import pyproj  # noqa: F401
        except ImportError:
            self.skipTest("pyproj not installed (uv run --group build)")
        lenses = {x["id"]: x["values"] for x in load("lenses")["lenses"]}
        proj = self.edition["projection"]
        vrancea = self.grid.cell_at(*to_map(26.6, 45.75, proj))
        cluj = self.grid.cell_at(*to_map(23.6, 46.77, proj))
        self.assertGreater(lenses["quakes"][vrancea], 100)
        self.assertEqual(lenses["quake_max"][vrancea], 7.7)
        self.assertLess(lenses["quakes"][cluj], 5)
        top = max(range(len(lenses["quakes"])), key=lambda i: lenses["quakes"][i] or -1)
        self.assertEqual(self.abbr[self.world["owner"][top]], "VN", "the most active hex is in Vrancea county")

    def test_city_view_districts_and_ages(self):
        """University cities are knowledge cities, the seaside is a resort, Mioveni (the Dacia plant) is a factory
        town; only Bucharest is a capital. The median age by domicile is about 44 (INS: 43.4 for residents in 2021,
        domicile leans older)."""
        districts, citizens = load("districts"), load("citizens")

        def town(name):
            (c,) = self.by_name[name]
            return c["id"]

        for name in ("București", "Cluj-Napoca", "Iași"):
            row = districts["cities"][town(name)]
            self.assertIn("campus", [d["id"] for d in row["districts"]], name)
            self.assertEqual(row["badge"]["district"], "campus", name)
        for name in ("Constanța", "Mangalia"):
            self.assertEqual(districts["cities"][town(name)]["badge"]["district"], "entertainment_complex", name)
        self.assertEqual(districts["cities"][town("Mioveni")]["badge"]["district"], "industrial_zone")
        capitals = [k for k, v in districts["cities"].items() if v and v["badge"] and v["badge"]["label"] == "Capital city"]
        self.assertLessEqual(len(capitals), 1)
        nat = citizens["national"]["age"]
        self.assertTrue(43 <= nat["median"] <= 46, nat["median"])
        self.assertEqual(sum(nat["counts"].values()), nat["total"])
        self.assertTrue(21_000_000 < nat["total"] < 22_500_000, "domicile population, larger than the 19.05M residents")
        self.assertEqual(self.nation["population_year"], 2021)

    def test_median_age_and_employee_base(self):
        """Median age by domicile for every UAT: Bărbulești (Ialomița) is among the youngest, Bătrâna (Hunedoara) the
        oldest, Bucharest's suburbs younger than the city. The towns' location quotients compare against Romania's
        employees (FOM104I), not the employed population, which includes farmers working their own land."""
        c = load("counties")
        col = {k: c["columns"].index(k) for k in ("name", "state", "median_age")}
        age = {(r[col["name"]], r[col["state"]]): r[col["median_age"]] for r in c["rows"]}
        self.assertTrue(all(v is not None for v in age.values()))
        self.assertLess(age[("Bărbulești", "IL")], 25)
        self.assertGreater(age[("Bătrâna", "HD")], 55)
        self.assertLess(age[("Chiajna", "IF")], age[("București", "B")])
        self.assertIn("age", [x["id"] for x in load("lenses")["lenses"]])
        nat = self.nation["nation"]
        self.assertEqual(nat["area_employed"], sum(nat["area_jobs"].values()))
        self.assertLess(nat["area_employed"], nat["employed"])
        self.assertLess(nat["area_jobs"]["agriculture"], nat["jobs"]["agriculture"] / 3)

    def test_functional_urban_areas(self):
        """Eurostat's 32 functional urban areas (Urban Audit 2024), beside the towns: a town keeps its own population,
        its area sums its member UATs. Florești and Apahida commute to Cluj-Napoca and Voluntari to Bucharest; Turda
        is a town of its own, not in Cluj's area."""
        c = load("counties")
        col = {k: c["columns"].index(k) for k in ("geoid", "name", "state", "population", "urban_area")}
        rows = {(r[col["name"]], r[col["state"]]): r for r in c["rows"]}
        area = lambda name, st: rows[(name, st)][col["urban_area"]]
        self.assertEqual(area("Florești", "CJ"), "Cluj-Napoca")
        self.assertEqual(area("Apahida", "CJ"), "Cluj-Napoca")
        self.assertEqual(area("Voluntari", "IF"), "București")
        self.assertIsNone(area("Turda", "CJ"))
        towns = [t for t in self.cities if t.get("urban_area")]
        self.assertEqual(len(towns), 32)
        pop = {r[col["geoid"]]: r[col["population"]] for r in c["rows"]}
        for t in towns:
            u = t["urban_area"]
            with self.subTest(area=u["name"]):
                self.assertIn(t["id"], u["members"])
                self.assertEqual(u["uats"], len(u["members"]))
                self.assertEqual(u["population"], sum(pop[s] for s in u["members"]))
                self.assertGreater(u["population"], t["population"])
                self.assertEqual(sum(r[col["urban_area"]] == u["name"] for r in c["rows"]), u["uats"])
        cluj = next(t for t in towns if t["name"] == "Cluj-Napoca")
        self.assertEqual(cluj["population"], 286_598)  # the municipality's own census figure stays
        self.assertEqual((cluj["urban_area"]["uats"], cluj["urban_area"]["population"]), (50, 486_022))
        self.assertIn("urban_area", [x["id"] for x in load("lenses")["lenses"]])

    def test_boundaries_are_ancpis_and_open(self):
        """The UATs are ANCPI's (OGL-ROU-1.0), not GISCO's (non-commercial). Areas checked by hand against INS's land
        fund (AGR101B, 2014, km²): Mărașu holds most of Insula Mare a Brăilei (371.5; GISCO drew 198), Plopeni 4.73
        (GISCO 8.07), Corbii Mari 106.2 (GISCO 94.5). Gropeni is 79.5 at INS; GISCO drew 288, ANCPI 118."""
        c = load("counties")
        col = {k: c["columns"].index(k) for k in ("name", "state", "land_km2")}
        km2 = {(r[col["name"]], r[col["state"]]): r[col["land_km2"]] for r in c["rows"]}
        for (name, st), ins in {("Mărașu", "BR"): 371.52, ("Plopeni", "PH"): 4.73, ("Corbii Mari", "DB"): 106.17}.items():
            with self.subTest(uat=name):
                self.assertAlmostEqual(km2[(name, st)], ins, delta=ins * 0.02)
        self.assertLess(km2[("Gropeni", "BR")], 150)
        self.assertAlmostEqual(sum(km2.values()), 238_391, delta=238_391 * 0.001)  # INS: Romania's land fund
        sources = load("sources")
        self.assertIn("ancpi_uat", [s["id"] for s in sources])
        for s in sources:
            with self.subTest(source=s["id"]):
                self.assertFalse(s["id"].startswith("gisco"))
                self.assertNotIn("non-commercial", s["license"].lower())
        self.assertIn("ANCPI", load("edition")["map_credit"])

    def test_elections_2024(self):
        """9 June 2024 (AEP final reports; the build checks the European totals against the official result). Facts
        checked by hand: Emil Boc (PNL) in Cluj-Napoca, Dominic Fritz (USR alliance) in Timișoara, Nicușor Dan
        (independent) as Bucharest's general mayor, Soós Zoltán (independent) in Târgu Mureș; UDMR leads the European
        vote in Harghita; the two tied communes are blank."""
        c = load("counties")
        col = {k: c["columns"].index(k) for k in c["columns"]}
        rows = {(r[col["name"]], r[col["state"]]): r for r in c["rows"]}
        get = lambda name, st, k: rows[(name, st)][col[k]]
        self.assertEqual((get("Cluj-Napoca", "CJ", "mayor"), get("Cluj-Napoca", "CJ", "mayor_party")),
                         ("Boc Emil", "PARTIDUL NAȚIONAL LIBERAL"))
        self.assertIn("USR", get("Timișoara", "TM", "mayor_party"))
        self.assertEqual((get("București", "B", "mayor"), get("București", "B", "mayor_party")),
                         ("Dan Nicuşor-Daniel", "Independent"))
        self.assertEqual(get("Târgu Mureș", "MS", "mayor_party"), "Independent")
        self.assertIsNone(get("Poșaga", "AB", "mayor"))
        self.assertGreater(get("Miercurea Ciuc", "HR", "eu_udmr"), 0.5)
        blank = [r[col["name"]] for r in c["rows"] if r[col["turnout_local"]] is None]
        self.assertEqual(sorted(blank), ["Chețani", "Poșaga"])
        for r in c["rows"]:
            for k in ("turnout_local", "turnout_eu"):
                if r[col[k]] is not None:
                    self.assertTrue(0.1 < r[col[k]] < 1.8, (r[col["name"]], k, r[col[k]]))
        lenses = {x["id"]: x for x in load("lenses")["lenses"]}
        self.assertEqual(lenses["mayor_party"]["format"], "category")
        self.assertEqual(len(lenses["mayor_party"]["categories"]), len(lenses["mayor_party"]["ramp"]))

    def test_every_county_has_land(self):
        counts = {a: 0 for a in self.abbr}
        for o in self.world["owner"]:
            if o >= 0:
                counts[self.abbr[o]] += 1
        for abbr, n in counts.items():
            with self.subTest(county=abbr):
                self.assertGreaterEqual(n, 3 if abbr == "B" else 20)

    def test_land_cover_is_plausible(self):
        """Tree cover seen from space is 33-37% (Global Forest Watch; the legal forest fund is 29%), arable land ~39%."""
        land = [i for i, o in enumerate(self.world["owner"]) if o >= 0 and self.world["cover"][i] > 0]
        share = {k: sum(self.world["pct"][k][i] for i in land) / len(land) / 100 for k in ("forest", "crop")}
        self.assertTrue(0.28 <= share["forest"] <= 0.42, share)
        self.assertTrue(0.35 <= share["crop"] <= 0.50, share)

    def test_relief_is_about_a_third_each(self):
        """Romania is about a third plains, a third hills and plateaus and a third mountains (textbook: 33/36/31)."""
        land = [r for r, o in zip(self.world["relief"], self.world["owner"]) if o >= 0]
        share = {k: sum(1 for r in land if (r >= 2 if k == 2 else r == k)) / len(land) for k in (0, 1, 2)}
        self.assertTrue(0.30 <= share[0] <= 0.45, share)
        self.assertTrue(0.30 <= share[1] <= 0.45, share)
        self.assertTrue(0.20 <= share[2] <= 0.35, share)

    def test_places(self):
        try:
            import pyproj  # noqa: F401
        except ImportError:
            self.skipTest("pyproj not installed (uv run --group build)")
        proj = self.edition["projection"]
        for what, lon, lat, (kind, want) in PLACES:
            with self.subTest(place=what):
                cell = self.grid.cell_at(*to_map(lon, lat, proj))
                owner, water = self.world["owner"][cell], self.world["water"][cell]
                if kind == "county":
                    self.assertGreaterEqual(owner, 0)
                    self.assertEqual(self.abbr[owner], want)
                elif kind == "water":
                    self.assertIn(water, want)
                elif kind == "foreign":
                    self.assertEqual(owner, -2)
                elif kind == "relief_at_least":
                    self.assertGreaterEqual(self.world["relief"][cell], want)
                elif kind == "relief_is":
                    self.assertEqual(self.world["relief"][cell], want)
                elif kind == "relief_at_most":
                    self.assertLessEqual(self.world["relief"][cell], want)


if __name__ == "__main__":
    unittest.main()
