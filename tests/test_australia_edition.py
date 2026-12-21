"""The Australia edition's data (web/data/au/), built by pipeline/australia.py from data/raw/australia/.

Checks the map (every state and territory on it, Tasmania and the north included, the 25 km grid), the totals against
the national figures the raw files publish, the year labels, null-not-zero, the City View files, the map layers and
the rules for Indigenous status and religion (context only, as Malaysia's ethnicity and religion: docs/AUSTRALIA.md).

Tests that import the pipeline's helpers run only where the build dependency group is installed
(`uv run --group build python -m unittest discover -s tests`); the default environment is standard library only.
"""

import json
import math
import re
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web" / "data" / "au"
STATES = ["NSW", "VIC", "QLD", "SA", "WA", "TAS", "NT", "ACT"]
CONTEXT = ("context", "religion")
needs_build = unittest.skipUnless(all(find_spec(m) for m in ("numpy", "shapely", "pyproj", "PIL")),
                                  "needs the build dependency group")


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def walk(value, path=""):
    """Every (path, value) leaf of a JSON value."""
    if isinstance(value, dict):
        for k, v in value.items():
            yield from walk(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield path, value


class WorldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load("world")
        cls.owner = cls.world["owner"]
        cls.grid = cls.world["grid"]

    def test_grid_is_25_km_and_arrays_fit_it(self):
        self.assertEqual(self.grid["radius"], 25)
        n = self.grid["cols"] * self.grid["rows"]
        for key in ("owner", "county", "elev", "water", "relief", "cover"):
            self.assertEqual(len(self.world[key]), n, key)
        for key, values in self.world["pct"].items():
            self.assertEqual(len(values), n, key)

    def test_every_state_and_territory_has_land(self):
        self.assertEqual([s["abbr"] for s in self.world["states"]], STATES)
        counts = {s["abbr"]: sum(1 for o in self.owner if o == i) for i, s in enumerate(self.world["states"])}
        self.assertGreaterEqual(counts["TAS"], 30, "Tasmania is on the map")
        self.assertGreaterEqual(counts["ACT"], 1)
        self.assertGreater(counts["WA"], counts["QLD"] > counts["NT"] > counts["SA"] > counts["NSW"] > counts["VIC"])
        land = sum(counts.values())
        # Australia is 7.69 million km2; a 25 km hex is 1,624 km2, so about 4,700 land hexes
        self.assertTrue(4400 <= land <= 5100, land)

    def test_land_hexes_are_in_proportion_to_state_areas(self):
        states = {s["abbr"]: s for s in load("states")}
        hex_km2 = 1.5 * math.sqrt(3) * 25 ** 2
        for i, s in enumerate(self.world["states"]):
            if s["abbr"] == "ACT":
                continue
            hexes = sum(1 for o in self.owner if o == i)
            ratio = hexes * hex_km2 / states[s["abbr"]]["land_km2"]
            self.assertTrue(0.8 <= ratio <= 1.2, f"{s['abbr']}: hexes cover {ratio:.2f}× its area")

    def test_tasmania_and_cape_york_are_inside_the_grid(self):
        cols = self.grid["cols"]
        tas = self.world["states"].index(next(s for s in self.world["states"] if s["abbr"] == "TAS"))
        qld = [s["abbr"] for s in self.world["states"]].index("QLD")
        rows_tas = [i // cols for i, o in enumerate(self.owner) if o == tas]
        rows_qld = [i // cols for i, o in enumerate(self.owner) if o == qld]
        self.assertLess(max(rows_tas), self.grid["rows"] - 3, "sea south of Tasmania")
        self.assertGreater(min(rows_qld), 2, "sea north of Cape York")

    def test_hexes_name_an_lga_of_their_own_state(self):
        counties = self.world["counties"]
        for i, (o, k) in enumerate(zip(self.owner, self.world["county"])):
            if o >= 0:
                self.assertGreaterEqual(k, 0, f"land hex {i} has no LGA")
                self.assertEqual(counties[k]["state"], self.world["states"][o]["abbr"])
        self.assertTrue(540 <= len(counties) <= 550)

    def test_neighbours_are_foreign_land_not_australia(self):
        self.assertIn(-2, self.owner)
        self.assertIn(-1, self.owner)


class TotalsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nation = load("nation")
        cls.n = cls.nation["nation"]
        cls.states = load("states")
        cls.cities = load("cities")

    def test_population_is_about_27_million_and_states_add_up(self):
        self.assertTrue(27_000_000 <= self.n["population"] <= 28_500_000)
        self.assertEqual(self.nation["year"], 2025)
        gap = self.n["population"] - sum(s["population"] for s in self.states)
        self.assertTrue(0 < gap < 10_000, "only the Other Territories are off the map")

    def test_gsp_adds_up_to_australia_in_aud(self):
        self.assertEqual(sum(s["gdp"] for s in self.states), self.n["gdp"])
        self.assertTrue(2.5e12 < self.n["gdp"] < 3.5e12)
        yields = {y["key"]: y for y in self.nation["yields"]}
        self.assertEqual(yields["gold"]["unit"], "aud")
        for s in self.states:
            self.assertEqual(s["gdp_year"], self.n["gdp_year"])
            self.assertTrue(2000 < s["gdp"] / s["gdp_population"] < 3000 * 100)

    def test_census_counts_match_the_2021_census(self):
        self.assertTrue(25_000_000 < self.n["census_population"] < 26_000_000)
        self.assertTrue(11_500_000 < self.n["employed"] < 12_500_000)
        self.assertEqual(sum(self.n["jobs"].values()) <= self.n["employed"], True)

    def test_cities_have_no_gdp_and_say_so_with_null(self):
        for c in self.cities:
            self.assertIsNone(c["gdp"])
            self.assertIsNone(c["yields"]["gold"])
            self.assertIsNone(c["unemployment"], "no survey publishes SUAs")
            self.assertIsNotNone(c["unemployment_census"])

    def test_cities_are_significant_urban_areas_of_10000_or_more(self):
        self.assertTrue(95 <= len(self.cities) <= 110, len(self.cities))
        self.assertTrue(all(c["population"] >= 10_000 for c in self.cities))
        names = [c["name"] for c in self.cities[:5]]
        self.assertEqual(sorted(names), sorted(["Sydney", "Melbourne", "Brisbane", "Perth", "Adelaide"]))
        capital = [c for c in self.cities if c["capital"]]
        self.assertEqual([c["name"] for c in capital], ["Canberra"])
        self.assertEqual(len({c["cell"] for c in self.cities}), len(self.cities), "every city has its own hex")
        self.assertNotIn("counties", self.cities[0], "a city does not nest in LGAs, so nothing sums over them")

    def test_growth_window_and_unemployment_years(self):
        self.assertEqual(self.n["growth_years"], [2021, 2025])
        by_year = self.n["unemployment_by_year"]
        for s in self.states:
            self.assertEqual(s["unemployment_year"], 2025)
            self.assertIn(str(s["unemployment_year"]), by_year)

    def test_ranks_and_peers(self):
        for c in self.cities:
            self.assertEqual(len(c["peers"]), 5)
            self.assertIsNone(c["ranks"]["gdp"])
        self.assertEqual(sorted(s["ranks"]["gold"] for s in self.states), list(range(1, 9)))


class NullNotZeroTest(unittest.TestCase):
    def test_no_nan_and_nulls_where_unknown(self):
        for name in ("cities", "states", "nation", "counties", "lenses"):
            text = (DATA / f"{name}.json").read_text(encoding="utf-8")
            self.assertNotIn("NaN", text, name)
        rows = load("counties")
        cols = rows["columns"]
        home = cols.index("home_value")
        self.assertTrue(any(r[home] is None for r in rows["rows"]), "LGAs without house sales stay null")
        self.assertFalse(any(r[home] == 0 for r in rows["rows"]))

    def test_counties_columns_match_fields(self):
        doc = load("counties")
        self.assertEqual([f["key"] for f in doc["fields"]], doc["columns"])
        self.assertEqual(len(doc["rows"]), len(load("world")["counties"]))


class ContextOnlyTest(unittest.TestCase):
    """Indigenous status and religion: Malaysia's five rules (docs/MALAYSIA.md, "Race and religion")."""

    @classmethod
    def setUpClass(cls):
        cls.lenses = load("lenses")["lenses"]
        cls.ctx = [x for x in cls.lenses if x["group"] in CONTEXT]

    def test_shares_on_one_neutral_scale(self):
        self.assertEqual(len(self.ctx), 8)
        self.assertEqual(len({tuple(x["ramp"]) for x in self.ctx}), 1)
        for x in self.ctx:
            self.assertEqual(x["format"], "pct")
            self.assertEqual(x["domain"], [0, 1])
            self.assertEqual(x["higher_is"], "neutral")
            self.assertIn("not a head count", x["note"])
            self.assertTrue(all(v is None or 0 <= v <= 1 for v in x["values"]))

    def test_no_largest_group_and_no_category_lens(self):
        for x in self.lenses:
            self.assertNotEqual(x["format"], "category")
            self.assertNotIn("largest", x["name"].lower())

    def test_religion_shares_add_to_one(self):
        rel = [x for x in self.ctx if x["group"] == "religion"]
        for i in range(0, len(rel[0]["values"]), 97):
            vals = [x["values"][i] for x in rel]
            if all(v is not None for v in vals):
                # the ABS perturbs small cells, so a small LGA's parts can miss its total by a few people
                self.assertAlmostEqual(sum(vals), 1, delta=0.03)

    def test_nothing_else_reads_them(self):
        for name in ("cities", "states", "nation", "counties", "citizens", "districts", "wonders"):
            text = (DATA / f"{name}.json").read_text(encoding="utf-8").lower()
            for word in ("indigenous", "religion", "aboriginal", "christian", "islam"):
                self.assertNotIn(word, text, f"{name}.json mentions {word}")
        for module in ("australia_economy.py", "australia_cityview.py"):
            src = (ROOT / "pipeline" / module).read_text(encoding="utf-8")
            self.assertNotIn("G07", src)
            self.assertNotIn("G14", src)


class CityViewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cities = {c["id"]: c for c in load("cities")}
        cls.districts = load("districts")
        cls.citizens = load("citizens")

    def test_every_city_has_both_files(self):
        self.assertEqual(set(self.districts["cities"]), set(self.cities))
        self.assertEqual(set(self.citizens["cities"]), set(self.cities))

    def test_districts_declare_what_they_count(self):
        rule = self.districts["rule"]
        self.assertEqual(rule["counts"], "workplace")
        self.assertFalse(rule["military_encampments"])
        ids = [d["id"] for d in self.districts["catalog"]]
        self.assertEqual(ids, ["campus", "commercial_hub", "industrial_zone", "harbor", "theater_square",
                               "entertainment_complex", "aerodrome", "government_plaza", "encampment", "aqueduct"])
        engine = (ROOT / "web" / "js" / "ext" / "advisors" / "core" / "data.js").read_text(encoding="utf-8")
        self.assertIn('d.rule?.counts === "workplace"', engine)

    def test_canberra_is_the_capital_city(self):
        badge = self.districts["cities"]["au-8001"]["badge"]
        self.assertEqual(badge["label"], "Capital city")

    def test_mining_and_port_towns(self):
        labels = {self.cities[k]["name"]: (v or {}).get("badge", {}) and v["badge"]["label"]
                  for k, v in self.districts["cities"].items() if v and v["badge"]}
        self.assertEqual(labels.get("Mackay"), "Coal town")
        self.assertEqual(labels.get("Townsville"), "Military town")

    def test_citizen_rows_add_up(self):
        for cid, row in list(self.citizens["cities"].items())[:30]:
            for name in ("workforce", "age", "commute", "education", "nativity"):
                r = row[name]
                self.assertEqual(sum(r["counts"].values()), r["total"], f"{cid} {name}")
                if "figures" in r:
                    self.assertEqual(sum(r["figures"].values()), self.citizens["figures"][name])
        nat = self.citizens["national"]
        self.assertTrue(11_000_000 < nat["workforce"]["total"] < 12_500_000)
        self.assertTrue(0.25 < nat["nativity"]["foreign_born"] < 0.35)


class LayersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load("world")
        cls.owner = cls.world["owner"]

    def on_land(self, items):
        for it in items:
            self.assertGreaterEqual(self.owner[it["cell"]], 0, it.get("name"))

    def test_resources_on_land_with_mw_or_null(self):
        res = load("resources")
        self.on_land(res["items"])
        mw = {t["id"] for t in res["types"] if t["unit"] == "MW"}
        for it in res["items"]:
            if it["type"] in mw:
                self.assertTrue(it["value"] is None or it["value"] > 0)
            else:
                self.assertIsNone(it["value"])
        types = {it["type"] for it in res["items"]}
        self.assertLessEqual({"coal_plant", "wind", "solar", "hydro", "iron", "coal_mine", "gold"}, types)

    def test_infrastructure(self):
        infra = load("infrastructure")
        self.on_land(infra["airports"] + infra["ports"])
        codes = [a["id"] for a in infra["airports"][:4]]
        self.assertEqual(sorted(codes), ["BNE", "MEL", "PER", "SYD"])
        self.assertEqual(infra["ports"][0]["name"], "Port Hedland")
        for p in infra["ports"]:
            self.assertEqual(p["lower_bound"], not ("exports" in p and "imports" in p))
        for a, b, _ in infra["roads"][:200]:
            self.assertLess(a, b)

    def test_wonders_follow_published_rules(self):
        doc = load("wonders")
        rules = {r["id"] for r in doc["rules"]}
        self.assertEqual(rules, {"world_heritage", "national_park", "research_university", "landmark"})
        self.on_land(doc["wonders"])
        names = {w["name"] for w in doc["wonders"]}
        for must in ("Great Barrier Reef", "Sydney Opera House", "Kakadu National Park"):
            self.assertIn(must, names)
        self.assertTrue(any(w["name"].startswith("Uluṟu") for w in doc["wonders"]))
        unis = [w for w in doc["wonders"] if w["rule"] == "research_university"]
        self.assertEqual(len(unis), 20)
        self.assertEqual(unis[0]["name"], "University of Melbourne")
        per_city = {}
        for u in unis:
            if u["cbsa"]:
                per_city[u["cbsa"]] = per_city.get(u["cbsa"], 0) + 1
        self.assertLessEqual(max(per_city.values()), 2)

    def test_disasters_name_their_own_system(self):
        dis = load("disasters")["fema"]
        self.assertEqual(dis["agency"], "DRFA")
        self.assertNotIn("noaa", load("disasters"))
        counties = {c["geoid"] for c in self.world["counties"]}
        self.assertEqual({r[0] for r in dis["counties"]["rows"]}, counties)

    def test_military_has_census_counts_and_no_personnel_by_base(self):
        mil = load("military")
        self.assertNotIn("personnel", mil["national"])
        self.assertEqual(mil["labels"]["age"], "15+")
        self.on_land(mil["installations"])
        self.assertTrue(all(i["tier"] == "base" and i["area_km2"] is None for i in mil["installations"]))
        self.assertIn("au-3017", mil["cities"], "Townsville")


class ManifestTest(unittest.TestCase):
    def test_manifest_and_index(self):
        m = load("edition")
        self.assertEqual(m["emblem"], "🇦🇺")
        self.assertEqual(m["currency"]["code"], "AUD")
        idx = json.loads((ROOT / "web" / "data" / "editions.json").read_text(encoding="utf-8"))
        self.assertIn({"id": "au", "name": "Australia", "emblem": "🇦🇺"}, idx["editions"])
        for name in m["files"]:
            self.assertTrue((DATA / f"{name}.json").is_file(), name)
        self.assertNotIn("trade", m["files"], "no open regional freight flows: no trade.json")

    def test_text_pack_is_australian_and_has_no_em_dash(self):
        text = (DATA / "text.json").read_text(encoding="utf-8")
        self.assertNotIn("—", text)
        pack = json.loads(text)
        words = " ".join(str(v) for _, v in walk(pack))
        for word in ("Statistics Canada", "FEMA", "county", "counties", "Census Bureau"):
            self.assertNotIn(word, words)
        self.assertIn("ABS", pack["almanac.about"])

    def test_sources_cite_files_with_hashes(self):
        sources = load("sources")
        ids = {s["id"] for s in sources}
        self.assertLessEqual({"abs_erp", "census_gcp", "abs_state_accounts", "dewr_salm", "nema_drfa"}, ids)
        for s in sources:
            for f in s["files"]:
                self.assertRegex(f["sha256"] or "", r"^[0-9a-f]{64}$", f["file"])


@needs_build
class PipelineHelpersTest(unittest.TestCase):
    def test_hazard_types_take_the_strongest_first(self):
        from pipeline.australia_layers import hazard_type
        self.assertEqual(hazard_type("Cyclone, Flood"), "hurricane")
        self.assertEqual(hazard_type("Bushfire, Storm"), "fire")
        self.assertEqual(hazard_type("Flood, Storm"), "flood")
        self.assertEqual(hazard_type("Earthquake"), "other")

    def test_power_station_types(self):
        from pipeline.australia_resources import plant_type
        self.assertEqual(plant_type({"primary_fuel_type": "Fossil", "primary_fuel_type_descriptor": "Coal - Brown Coal"}),
                         "coal_plant")
        self.assertEqual(plant_type({"primary_fuel_type": "Water", "technology_type": "Turbine - Hydropower - Pumped Storage"}),
                         "pumped_storage")
        self.assertIsNone(plant_type({"primary_fuel_type": None}))

    def test_numbers_from_abs_files(self):
        from pipeline.australia_read import col_index, number
        self.assertEqual(number('"1,671"'.strip('"')), 1671.0)
        self.assertIsNone(number("-"))
        self.assertIsNone(number("np"))
        self.assertEqual(col_index("AB12"), 27)

    def test_every_w13_occupation_has_a_citizen_category(self):
        from pipeline.australia_cityview import OCCUPATIONS
        cols = [c for cs in OCCUPATIONS.values() for c in cs]
        self.assertEqual(len(cols), len(set(cols)))


if __name__ == "__main__":
    unittest.main()
