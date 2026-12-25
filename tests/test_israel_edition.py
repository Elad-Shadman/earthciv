"""The Israel edition (web/data/il/, built by pipeline/israel.py): its coverage, its water and low ground, its people."""

import json
import math
import re
import unittest
from collections import Counter
from pathlib import Path

from pipeline.core.hexgrid import SQRT3, HexGrid
from pipeline.core.projections import frame

DATA = Path(__file__).resolve().parents[1] / "web" / "data" / "il"
# Statistical Abstract of Israel 2026, table 1.1: land area in km2, lakes left out.
LAND_KM2 = {"Jerusalem": 653, "Northern": 4473, "Haifa": 866, "Central": 1294, "Tel Aviv": 172, "Southern": 14185}
LAND, LAKE = 0, 3
# Statistical Abstract of Israel 2026, table 2.12: residents at the end of 2025.
PEOPLE = {"Jerusalem": 1_359_500, "Northern": 1_599_500, "Haifa": 1_170_200, "Central": 2_435_600,
          "Tel Aviv": 1_551_500, "Southern": 1_561_200, "Judea and Samaria Area": 525_300}
NATION = 10_202_800
AREA = "Judea and Samaria Area"


class IsraelMapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = json.loads((DATA / "world.json").read_text(encoding="utf-8"))
        manifest = json.loads((DATA / "edition.json").read_text(encoding="utf-8"))
        cls.grid, cls.frame = HexGrid(**cls.world["grid"]), frame(manifest["projection"])
        cls.names = [s["name"] for s in cls.world["states"]]

    def cell(self, lon, lat):
        return self.grid.cell_at(*self.frame.to_map(lon, lat))

    def region(self, lon, lat):
        owner = self.world["owner"][self.cell(lon, lat)]
        return self.names[owner] if owner >= 0 else owner

    def test_districts_have_their_published_area(self):
        hexes = Counter(self.world["owner"])
        for name, km2 in LAND_KM2.items():
            with self.subTest(district=name):
                area = hexes[self.names.index(name)] * 1.5 * SQRT3 * self.grid.radius ** 2
                self.assertAlmostEqual(area / km2, 1, delta=0.05)

    def test_coverage_is_the_statistics_bureaus(self):
        self.assertEqual(self.region(35.235, 31.778), "Jerusalem")  # East Jerusalem
        self.assertEqual(self.region(35.76, 32.99), "Northern")  # Qazrin, in the Golan
        self.assertEqual(self.region(35.06, 31.93), "Judea and Samaria Area")  # Modi'in Illit
        for place, lon, lat in (("Nablus", 35.26, 32.22), ("Hebron", 35.10, 31.53), ("Jenin", 35.30, 32.46),
                                ("Ramallah", 35.20, 31.90),
                                ("Gaza", 34.46, 31.51), ("Amman", 35.93, 31.95)):
            with self.subTest(place=place):
                self.assertEqual(self.region(lon, lat), -2)

    def test_the_dead_sea_is_a_lake_with_dry_shores_below_sea_level(self):
        water, elev = self.world["water"], self.world["elev"]
        for name, lon, lat in (("Dead Sea", 35.48, 31.55), ("Sea of Galilee", 35.59, 32.82)):
            with self.subTest(lake=name):
                self.assertEqual(water[self.cell(lon, lat)], LAKE)
                self.assertEqual(elev[self.cell(lon, lat)], 0, "a surface below the sea is not a depth")
        valley = self.cell(35.50, 31.85)  # the Jordan valley floor east of Jericho
        self.assertEqual(water[valley], LAND)
        self.assertLess(elev[valley], -200)
        lowest = min(e for e, o in zip(elev, self.world["owner"]) if o >= 0)
        self.assertTrue(-440 < lowest < -380, lowest)  # the Dead Sea's shore, the lowest land on Earth

    def test_lakes_do_not_touch_the_sea(self):
        water = self.world["water"]
        for i, kind in enumerate(water):
            if kind == LAKE:
                self.assertFalse([j for j in self.grid.neighbours(i) if water[j] in (1, 2)], i)

    def test_every_division_has_a_name(self):
        self.assertEqual([c["geoid"] for c in self.world["counties"] if not (c["name"] or "").strip()], [])


class IsraelPeopleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name in ("world", "cities", "states", "nation", "counties", "lenses"):
            setattr(cls, name, json.loads((DATA / f"{name}.json").read_text(encoding="utf-8")))
        cls.rows = [dict(zip(cls.counties["columns"], r)) for r in cls.counties["rows"]]

    def test_the_regions_add_up_to_the_national_total(self):
        self.assertEqual({s["name"]: s["population"] for s in self.states}, PEOPLE)
        self.assertEqual(self.nation["nation"]["population"], NATION)
        self.assertEqual(sum(s["population"] for s in self.states), NATION)

    def test_local_authorities_add_up_to_their_district_but_for_the_places_left_blank(self):
        people = Counter()
        for r in self.rows:
            people[r["state"]] += r["population"] or 0
        for name, total in PEOPLE.items():
            with self.subTest(district=name):  # the Bedouin tribes, mostly in the south, have no figure of their own
                self.assertLessEqual(people[name], total + 50)
                self.assertGreater(people[name] / total, 0.94 if name == "Southern" else 0.995)

    def test_density_is_the_published_one_and_blank_in_the_west_bank(self):
        for s in self.states:
            with self.subTest(region=s["name"]):
                if s["name"] == AREA:
                    self.assertIsNone(s["density"])
                else:
                    self.assertAlmostEqual(s["population"] / s["land_km2"] / s["density"], 1, delta=0.01)
        self.assertEqual({r["density"] for r in self.rows if r["state"] == AREA}, {None})
        density = next(x for x in self.lenses["lenses"] if x["id"] == "density")["values"]
        west_bank = [s["name"] for s in self.states].index(AREA)
        self.assertEqual({v for v, o in zip(density, self.world["owner"]) if o == west_bank}, {None})

    def test_every_locality_of_20000_has_a_banner_on_its_own_land(self):
        self.assertEqual(len(self.cities), 100)
        self.assertGreaterEqual(min(c["population"] for c in self.cities), 20_000)
        self.assertEqual(len({c["cell"] for c in self.cities}), 100)
        abbr = [s["abbr"] for s in self.states]
        row = {r["cbsa"]: r for r in self.rows if r["cbsa"]}
        for c in self.cities:
            with self.subTest(city=c["name"]):
                self.assertEqual(abbr[self.world["owner"][c["cell"]]], c["states"][0])
                self.assertEqual(row[c["id"]]["population"], c["population"])

    def test_gdp_is_national_only(self):
        nation = self.nation["nation"]
        self.assertEqual((round(nation["gdp"] / 1e6), nation["gdp_year"]), (2_128_300, 2025))  # table 11.2
        self.assertAlmostEqual(nation["gdp"] / nation["gdp_population"], 210_217, delta=1)
        self.assertAlmostEqual(sum(nation["gdp_by_industry"].values()) / nation["gdp_basic"], 1, delta=1e-5)
        self.assertEqual(nation["yields"]["gold"], nation["gdp"])
        for item in [*self.states, *self.cities]:
            self.assertEqual((item["gdp"], item["yields"]["gold"]), (None, None), item["name"])

    def test_the_employed_of_the_regions_add_up_to_the_nation(self):
        nation = self.nation["nation"]
        self.assertEqual(nation["employed"], 4_374_942)  # Labour Force Survey 2024, tables 2.5 and 2.8
        self.assertAlmostEqual(sum(s["employed"] for s in self.states), nation["employed"], delta=3)
        for row in [nation, *self.states]:
            with self.subTest(region=row.get("name", "nation")):
                self.assertEqual(set(row["jobs"]), set(self.nation["industries"]))
                self.assertAlmostEqual(sum(v or 0 for v in row["jobs"].values()) / row["employed"], 1, delta=0.006)
        for industry, total in nation["jobs"].items():
            parts = [s["jobs"][industry] for s in self.states]
            with self.subTest(industry=industry):
                self.assertEqual([s["name"] for s, v in zip(self.states, parts) if v is None],
                                 [AREA] if industry == "utilities" else [])  # marked ".." there
                self.assertAlmostEqual(sum(v or 0 for v in parts) / total, 1, delta=0.022)

    def test_published_rates_and_wages(self):
        nation, region = self.nation["nation"], {s["name"]: s for s in self.states}
        self.assertEqual((nation["unemployment"], nation["median_wage"]), (0.0297, 10_582))
        self.assertEqual((region["Jerusalem"]["unemployment"], region["Jerusalem"]["median_wage"]), (0.0432, 8_777))
        self.assertEqual(region[AREA]["median_wage"], 10_215)
        city = {c["name"]: c for c in self.cities}
        self.assertEqual((city["Haifa"]["unemployment"], city["Haifa"]["median_wage"]), (0.0317, 10_742))
        self.assertEqual(sum(c["employed"] is not None for c in self.cities), 41)
        for c in self.cities:
            self.assertGreater(c["median_wage"], 5_000, c["name"])
            self.assertIsNone(c["jobs"], c["name"])  # the survey gives no industries below the district
            self.assertIsNone(c["median_income"], c["name"])  # a wage is not a household income
        row = {r["name"]: r for r in self.rows}
        self.assertEqual(row["Haifa"]["labour_area"], "Own figure")
        self.assertEqual([row["Qazrin"][k] for k in ("employment", "unemployment", "labour_area")], [None] * 3)
        self.assertEqual({r["name"] for r in self.rows if r["wage"] is None},
                         {"Yesud HaMa'ala", "Ma'ale Efrayim", "Migdal Tefen", "Ne'ot Hovav"})

    def test_employee_jobs_of_the_20_cities(self):
        """Jobs counted where the work is (CBS series 54.2) stay apart from the employed residents."""
        city = {c["name"]: c for c in self.cities if c["workplace_jobs"]}
        nation = self.nation["workplace_jobs"]
        self.assertEqual(len(city), 20)
        self.assertEqual({n: city[n]["workplace_jobs"]["total"] for n in ("Tel Aviv - Yafo", "Jerusalem", "Haifa")},
                         {"Tel Aviv - Yafo": 448_590, "Jerusalem": 411_549, "Haifa": 194_764})
        self.assertEqual(nation["total"], 4_306_546)  # the regions, each rounded
        withheld = {}
        for name, c in [*city.items(), ("nation", {"workplace_jobs": nation, "employed": None, "yields": {}})]:
            jobs = c["workplace_jobs"]
            with self.subTest(place=name):
                self.assertEqual((jobs["year"], set(jobs["industries"])), (2024, set(nation["labels"])))
                self.assertNotEqual(jobs["total"], c["employed"])
                self.assertFalse([v for v in c["yields"].values() if v is not None])
                gap = jobs["total"] - sum(v or 0 for v in jobs["industries"].values())
                withheld[name] = {k for k, v in jobs["industries"].items() if v is None}
                self.assertLess(abs(gap), jobs["total"] * 0.1 if withheld[name] else 20)
        self.assertEqual({k: v for k, v in withheld.items() if v}, {
            "Bet Shemesh": {"public_admin"}, "Bene Beraq": {"agriculture"}, "Bat Yam": {"agriculture", "public_admin"},
            **{n: {"public_admin"} for n in ("Herzliyya", "Modi'in-Makkabbim-Re'ut", "Ra'annana")}})

    def test_city_figures_are_the_published_ones_and_fill_no_common_field(self):
        spec = {f["key"]: f for f in self.nation["city_figures"]["figures"]}
        city = {c["name"]: c for c in self.cities}
        self.assertEqual(city["Haifa"]["city_figures"], {
            "worked": 0.65, "self_employed": 0.118, "work_elsewhere": 0.287, "employee_income": 105_100,
            "self_employed_income": 73_600, "income_per_person": 8_903, "cluster": 5, "benefit": 0.0509,
            "matriculation": 0.7646, "degree": 0.3599, "household": 2.4, "own": 0.557, "rent_home": 0.38, "rent": 3_438})
        self.assertEqual({k for k, f in spec.items() if f["nation"] is None}, {"income_per_person", "cluster"})
        self.assertEqual((spec["worked"]["nation"], spec["employee_income"]["nation"], spec["rent"]["nation"]), (0.662, 104_300, 5_132))
        sources = {s["id"] for s in json.loads((DATA / "sources.json").read_text(encoding="utf-8"))}
        for key, f in spec.items():
            with self.subTest(figure=key):
                have = [c["city_figures"][key] for c in self.cities if key in c["city_figures"]]
                self.assertEqual(len(have), 18 if key == "rent" else 100)
                self.assertGreater(min(have), 0)
                self.assertLess(max(have), 1 if f["format"] == "pct" else 11 if key in ("cluster", "household") else 300_000)
                self.assertIn(f["source"], sources)
                self.assertTrue(f["period"] and f["description"] and f["group"] in self.nation["city_figures"]["groups"])
        self.assertEqual(sum(c["employed"] is None for c in self.cities), 59)  # the survey's gaps stay gaps
        self.assertEqual({c["median_rent"] for c in self.cities}, {None})  # an average is not a median

    def test_city_figures_are_in_hebrew(self):
        strings = json.loads((DATA / "locale" / "he.json").read_text(encoding="utf-8"))["strings"]
        spec = self.nation["city_figures"]
        texts = [*spec["groups"].values(), *(f[k] for f in spec["figures"] for k in ("label", "description"))]
        self.assertEqual([t for t in texts if t not in strings], [])

    def test_unknown_figures_are_null_and_not_zero(self):
        for r in self.rows:
            for key in ("population", "land_km2", "density", "children", "elders", "wage", "employment", "unemployment"):
                self.assertNotEqual(r[key], 0, (r["name"], key))

    def test_lenses_have_a_value_or_null_for_every_hex(self):
        for lens in self.lenses["lenses"]:
            with self.subTest(lens=lens["id"]):
                self.assertEqual(len(lens["values"]), len(self.world["owner"]))
                self.assertFalse([1 for v, o in zip(lens["values"], self.world["owner"]) if o < 0 and v is not None])


class IsraelLayersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world, cls.infra, cls.resources, cls.states = (
            json.loads((DATA / f"{n}.json").read_text(encoding="utf-8")) for n in ("world", "infrastructure", "resources", "states"))
        cls.grid = HexGrid(**cls.world["grid"])

    def test_links_join_neighbouring_hexes_with_data(self):
        for kind in ("roads", "rail"):
            self.assertGreater(len(self.infra[kind]), 100)
            for a, b, _ in self.infra[kind]:
                self.assertIn(b, self.grid.neighbours(a))
                self.assertGreaterEqual(min(self.world["owner"][a], self.world["owner"][b]), 0, "a link over land without data")
            self.assertIn("not bridged", self.infra["rules"][kind])

    def test_ports_have_their_published_cargo(self):
        # CBS, Transport Statistics Quarterly 1/2026, table 18; Shipping and Ports Yearbook 2025, table 2.1 (thousands)
        self.assertEqual({p["id"]: p["tons"] / 1000 for p in self.infra["ports"]}, {
            "ashdod": 21_949, "haifa": 17_415, "south": 7_153, "bay": 5_887, "shipyards": 3_631, "eilat": 528})
        self.assertEqual({p["id"]: p["teu"] and p["teu"] / 1000 for p in self.infra["ports"]}, {
            "ashdod": 1_248, "haifa": 676, "south": 885, "bay": 636, "shipyards": None, "eilat": None})

    def test_only_civil_airports_and_unknown_traffic_is_null(self):
        airports = {a["id"]: a for a in self.infra["airports"]}
        self.assertEqual(set(airports), {"TLV", "ETM", "HFA"})
        self.assertEqual((airports["TLV"]["enplanements"], airports["TLV"]["passengers"]), (6_944_500, 13_852_100))
        self.assertIsNone(airports["ETM"]["enplanements"])
        self.assertIsNone(airports["HFA"]["enplanements"])

    def test_no_military_layer(self):
        self.assertFalse((DATA / "military.json").exists())
        names = [s["name"] for s in [*self.infra["airports"], *self.infra["ports"], *self.resources["items"]]]
        self.assertFalse([n for n in names if "air base" in n.lower() or "airbase" in n.lower()])

    def test_power_stations(self):
        items = {i["name"]: i for i in self.resources["items"]}
        self.assertNotIn("Gaza Power Station", items)
        self.assertEqual(items["Atarot Power Station"]["state"], "JER")
        self.assertTrue(all(i["value"] >= 10 and self.world["owner"][i["cell"]] >= 0 for i in items.values()))
        mapped = sum(i["value"] for i in items.values())
        self.assertLess(mapped, self.resources["capacity_total_mw"])
        self.assertAlmostEqual(self.resources["capacity_total_mw"], 26_114.2)
        self.assertAlmostEqual(sum(s["energy"]["total"] for s in self.states), mapped, places=0)
        self.assertNotIn("Reading Power Station", items)  # production has stopped
        # Israel Electric Corporation, 31 December 2025: 9,474 MW, 221 of it at three sites without a position
        iec = sum(i["value"] for i in items.values() if "Israel Electric Corporation" in i["detail"])
        self.assertAlmostEqual(iec - 660 - 640, 9_474 - 221)  # Hagit East is sold; unit 80 opened in January 2026
        coal = sum(i["value"] for i in items.values() if i["type"] == "coal_plant")
        self.assertAlmostEqual(coal, 2_590 + 550 + 15)
        # Electricity Authority: 8,553 MW in private gas stations on 30 June 2025, before Alon Tavor's new units
        private = 660 - 230 + sum(i["value"] for i in items.values()
                                  if i["type"] == "gas_plant" and "Israel Electric Corporation" not in i["detail"])
        self.assertAlmostEqual(private / 8_553, 1, delta=0.03)

    def test_the_hebrew_pack_has_every_place_and_every_text_about_coverage(self):
        pack = json.loads((DATA / "locale" / "he.json").read_text(encoding="utf-8"))
        known = {**pack["names"], **pack["strings"]}
        hebrew = re.compile("[\u05d0-\u05ea]")
        places = [r["name"] for f in ("cities", "states") for r in json.loads((DATA / f"{f}.json").read_text(encoding="utf-8"))]
        self.assertEqual([n for n in places if not hebrew.search(known.get(n, ""))], [])
        about = re.findall(r"<p>(.*?)</p>", json.loads((DATA / "text.json").read_text(encoding="utf-8"))["almanac.about"])
        self.assertGreater(len(about), 3)
        self.assertEqual([p[:60] for p in about if not hebrew.search(known.get(p, ""))], [])

    def test_the_armistice_line(self):
        lines = self.world["lines"]
        self.assertEqual({ln["name"] for ln in lines}, {"1949 armistice line (Green Line)"})
        km = sum(math.dist(ln["pts"][k - 2:k], ln["pts"][k:k + 2]) for ln in lines for k in range(2, len(ln["pts"]), 2))
        self.assertTrue(300 < km < 400, km)


if __name__ == "__main__":
    unittest.main()
