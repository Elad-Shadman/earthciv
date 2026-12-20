"""The Sri Lanka edition's data (web/data/lk/), built by pipeline/srilanka.py.

Ethnicity and religion are shown under the five rules of docs/SRILANKA.md ("Ethnicity and religion"), the same as the
Malaysian edition's: shares only, one neutral colour scale on a fixed 0-100% domain for every group, no "largest group"
lens, a stated denominator, and nothing else in the edition reading them.

Tests that import pipeline modules run only where the build dependency group is installed
(`uv run --group build python -m unittest discover -s tests`); the default environment is standard library only.
"""

import json
import re
import unittest
from importlib.util import find_spec
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web" / "data" / "lk"
SENSITIVE = ("ethnicity", "religion")
CENSUS_TOTAL = 21_781_800  # Census of Population and Housing 2024, final results (Table A5)
needs_build = unittest.skipUnless(all(find_spec(m) for m in ("numpy", "shapely", "pyproj", "PIL")),
                                  "needs the build dependency group")


def load(name):
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


class WorldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load("world")
        cls.land = [i for i, o in enumerate(cls.world["owner"]) if o >= 0]

    def test_every_province_has_land(self):
        self.assertEqual([s["name"] for s in self.world["states"]],
                         ["Western", "Central", "Southern", "Northern", "Eastern", "North Western", "North Central",
                          "Uva", "Sabaragamuwa"])
        self.assertEqual({self.world["owner"][i] for i in self.land}, set(range(9)))

    def test_about_three_km_hexes_and_the_land_hex_count(self):
        self.assertEqual(self.world["grid"]["radius"], 3)
        self.assertTrue(2000 <= len(self.land) <= 3500, len(self.land))
        self.assertIn(-2, self.world["owner"], "southern India is drawn as neighbouring land")

    def test_hexes_cover_jaffna_mannar_and_the_east_coast(self):
        counties = self.world["counties"]
        held = {counties[k]["geoid"] for k in self.world["county"] if k >= 0}
        names = {counties[k]["name"] for k in self.world["county"] if k >= 0}
        for district in ("LK41", "LK42", "LK45", "LK51", "LK52", "LK53"):  # Jaffna, Mannar, Kilinochchi, the east
            with self.subTest(district=district):
                self.assertGreaterEqual(sum(1 for g in held if g.startswith(district)), 3)
        self.assertIn("Mannar Town", names, "Mannar island has hexes")
        self.assertTrue({"Vadamaradchi North (Point Pedro)", "Karainagar", "Delft"} <= names,
                        "the Jaffna peninsula and its islands have hexes")

    def test_divisions_are_the_339_ds_divisions(self):
        self.assertEqual(len(self.world["counties"]), 339)
        self.assertTrue(all(re.fullmatch(r"LK\d{4}", c["geoid"]) for c in self.world["counties"]))
        self.assertGreaterEqual(len({k for k in self.world["county"] if k >= 0}), 320)


class TotalsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nation, cls.states, cls.cities = load("nation"), load("states"), load("cities")
        cls.counties = load("counties")
        cls.rows = [dict(zip(cls.counties["columns"], r)) for r in cls.counties["rows"]]

    def test_population_is_the_2024_census(self):
        n = self.nation["nation"]
        self.assertEqual(n["population"], CENSUS_TOTAL)
        self.assertEqual(sum(s["population"] for s in self.states), CENSUS_TOTAL)
        self.assertEqual(sum(r["population"] for r in self.rows), CENSUS_TOTAL)
        self.assertEqual(self.nation["year"], 2024)
        self.assertEqual(n["growth_years"], [2012, 2024])

    def test_provincial_gdp_adds_up_to_the_nation_in_rupees(self):
        n = self.nation["nation"]
        self.assertEqual(sum(s["gdp"] for s in self.states), n["gdp"])
        self.assertLess(abs(n["gdp"] - n["gdp_cbsl"]), 10, "the provinces are CBSL's national figure")
        self.assertTrue(25e12 < n["gdp"] < 40e12, "2024 GDP at current prices is about Rs. 30 trillion")
        for s in self.states:
            self.assertEqual(s["gdp_year"], 2024)
            self.assertLessEqual(s["gdp_basic"], s["gdp"], "taxes less subsidies are not in the sectors")

    def test_division_gdp_adds_up_to_its_province(self):
        by_state = {}
        for r in self.rows:
            by_state[r["state"]] = by_state.get(r["state"], 0) + r["gdp"]
        for s in self.states:
            self.assertAlmostEqual(by_state[s["name"]] / s["gdp"], 1, delta=1e-6)

    def test_workers_add_up(self):
        n = self.nation["nation"]
        self.assertAlmostEqual(n["employed"], 8_079_040, delta=50, msg="LFS 2025 Table 13")
        self.assertEqual(n["employed"], sum(n["jobs"].values()))
        self.assertTrue(set(n["jobs"]) <= set(self.nation["industries"]))
        self.assertEqual(self.nation["employed_year"], 2025)

    def test_null_is_never_zero(self):
        for r in self.rows:
            for key in ("income", "unemployment", "gdp"):
                self.assertNotEqual(r[key], 0, f"{r['name']} {key}")


class CitiesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cities, cls.world = load("cities"), load("world")

    def test_colombo_is_the_capital_and_the_largest(self):
        self.assertEqual(self.cities[0]["id"], "lk-colombo")
        self.assertEqual([c["id"] for c in self.cities if c["capital"]], ["lk-colombo"])
        self.assertEqual(len(self.cities[0]["members"]), 11)

    def test_councils(self):
        ids = {c["id"] for c in self.cities}
        for town in ("lk-kandy", "lk-galle", "lk-jaffna", "lk-batticaloa", "lk-trincomalee", "lk-anuradhapura",
                     "lk-negombo", "lk-polonnaruwa", "lk-mannar", "lk-vavuniya"):
            self.assertIn(town, ids)
        self.assertTrue(all(c["council_type"] in ("MC", "UC") for c in self.cities))
        total = sum(c["population"] for c in self.cities)
        self.assertAlmostEqual(total, 2_574_112 + 1_245_091, delta=len(self.cities),
                               msg="every municipal and urban council resident is in a town")

    def test_footprints_do_not_overlap_and_banners_are_on_land(self):
        seen = {}
        for c in self.cities:
            self.assertGreaterEqual(self.world["owner"][c["cell"]], 0, c["id"])
            for cell in c["footprint"]:
                if cell == c["cell"]:
                    continue
                self.assertNotIn(cell, seen, f"{cell} in {seen.get(cell)} and {c['id']}")
                seen[cell] = c["id"]


# ---------------------------------------------------------------------------------------- the five rules
class EthnicityAndReligionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        lenses = load("lenses")
        cls.groups = {g["id"] for g in lenses["groups"]}
        cls.all = lenses["lenses"]
        cls.by_group = {g: [lens for lens in cls.all if lens["group"] == g] for g in SENSITIVE}
        cls.world = load("world")

    def test_both_groups_are_built_in_the_census_order(self):
        self.assertLessEqual(set(SENSITIVE), self.groups)
        self.assertEqual([lens["id"] for lens in self.by_group["ethnicity"]],
                         ["ethnic_sinhalese", "ethnic_sl_tamil", "ethnic_indian_tamil", "ethnic_moor", "ethnic_other"])
        self.assertEqual([lens["id"] for lens in self.by_group["religion"]],
                         ["religion_buddhist", "religion_hindu", "religion_islam", "religion_roman_catholic",
                          "religion_other_christian", "religion_other"])

    def test_rule_1_shares_with_a_stated_denominator(self):
        for lens in self.by_group["ethnicity"] + self.by_group["religion"]:
            with self.subTest(lens=lens["id"]):
                self.assertEqual(lens["format"], "pct")
                self.assertEqual(lens["unit"], "share of residents")
                self.assertIn("not a head count", lens["note"])
                self.assertIn("2024", lens["note"])
                values = [v for v in lens["values"] if v is not None]
                self.assertTrue(values and all(0 <= v <= 1 for v in values))

    def test_rule_1_each_division_adds_to_one(self):
        land = [i for i, o in enumerate(self.world["owner"]) if o >= 0 and self.world["county"][i] >= 0]
        for group in SENSITIVE:
            for i in land:
                self.assertAlmostEqual(sum(lens["values"][i] for lens in self.by_group[group]), 1, delta=0.001)

    def test_rule_2_one_neutral_scale_on_a_fixed_domain(self):
        lenses = self.by_group["ethnicity"] + self.by_group["religion"]
        self.assertEqual(len({tuple(lens["ramp"]) for lens in lenses}), 1, "every group shares one colour scale")
        for lens in lenses:
            self.assertEqual(lens["domain"], [0, 1])
            self.assertEqual(lens["higher_is"], "neutral")
            self.assertEqual(lens["scale"], "linear")

    def test_rule_3_no_largest_group_lens(self):
        for lens in self.all:
            self.assertNotEqual(lens["format"], "category", f"{lens['id']}: no dominant-group map")
        ids = {lens["id"] for lens in self.all}
        self.assertFalse({"faith_tradition", "largest_group", "ethnic_majority"} & ids)

    def test_rule_4_no_wonder_rule_names_a_community_or_a_faith(self):
        wonders = load("wonders")
        words = ("sinhal", "tamil", "moor", "muslim", "buddh", "hindu", "christian", "catholic", "islam", "faith",
                 "religio", "ethnic")
        for rule in wonders["rules"]:
            for word in words:
                self.assertNotIn(word, rule["text"].lower(), f"{rule['id']} names {word}")
        for w in wonders["wonders"]:
            self.assertNotIn("religio", json.dumps(w["metrics"]).lower())
        self.assertEqual({r["id"] for r in wonders["rules"]},
                         {"world_heritage", "landmark", "national_park", "research_university"})

    def test_rule_5_nothing_else_reads_them(self):
        words = ("ethnic", "religio", "sinhalese", "tamil", "moor", "muslim", "buddhist", "hindu", "christian",
                 "catholic", "islam")
        for name in ("cities", "states", "nation", "counties", "citizens", "districts", "resources", "disasters"):
            text = json.dumps(load(name), ensure_ascii=False).lower()
            for word in words:
                self.assertNotIn(word, text, f"{name}.json mentions {word}")

    def test_rule_5_no_other_module_reads_the_tables(self):
        for module in ("srilanka_economy", "srilanka_cities", "srilanka_cityview", "srilanka_resources",
                       "srilanka_layers"):
            code = (ROOT / "pipeline" / f"{module}.py").read_text(encoding="utf-8").split('"""', 2)[2].lower()
            for word in ("populationa_a6", "populationa_a7", "a6.xlsx", "a7.xlsx", "ethnic", "religio",
                         "shares_by_division"):
                self.assertNotIn(word, code, f"{module} reads {word}")
        census = (ROOT / "pipeline" / "srilanka_census.py").read_text(encoding="utf-8")
        self.assertNotIn("PopulationA_A6", census.split('"""', 2)[2], "the census module only offers a generic reader")


class LayersTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world = load("world")
        cls.abbrs = [s["abbr"] for s in cls.world["states"]]

    def test_manifest_lists_every_file_and_not_the_ones_left_out(self):
        files = load("edition")["files"]
        for name in ("infrastructure", "wonders", "disasters", "districts", "citizens", "resources", "counties"):
            self.assertIn(name, files)
        for name in ("trade", "military"):
            self.assertNotIn(name, files)
            self.assertFalse((DATA / f"{name}.json").exists())

    def test_resources_sit_on_land_of_their_province(self):
        res = load("resources")
        types = {t["id"]: t for t in res["types"]}
        for it in res["items"]:
            owner = self.world["owner"][it["cell"]]
            self.assertGreaterEqual(owner, 0, it["name"])
            self.assertEqual(self.abbrs[owner], it["state"], it["name"])
            if types[it["type"]]["unit"] == "MW":
                self.assertGreaterEqual(it["value"], 10)
        states = load("states")
        mw = sum(i["value"] for i in res["items"] if types[i["type"]]["unit"] == "MW")
        self.assertAlmostEqual(sum(s["energy"]["total"] for s in states), mw, delta=1)
        self.assertIn("Lakvijaya (Norochcholai)", {i["name"] for i in res["items"]})

    def test_wonders(self):
        wonders = load("wonders")
        by_rule = {}
        for w in wonders["wonders"]:
            by_rule.setdefault(w["rule"], []).append(w)
            self.assertGreaterEqual(self.world["owner"][w["cell"]], 0, w["name"])
        self.assertEqual(len(by_rule["world_heritage"]), 8)
        for rule in wonders["rules"]:
            if "measure" in rule:
                values = [w["metrics"][rule["measure"]] for w in by_rule[rule["id"]]]
                self.assertEqual(values, sorted(values, reverse=True), rule["id"])

    def test_infrastructure(self):
        from pipeline.core.hexgrid import HexGrid

        infra = load("infrastructure")
        grid = HexGrid(**{k: self.world["grid"][k] for k in ("radius", "cols", "rows")})
        for layer in ("roads", "rail"):
            self.assertGreater(len(infra[layer]), 100, layer)
            for a, b, _ in infra[layer]:
                self.assertLess(a, b)
                self.assertIn(b, grid.neighbours(a))
        ports = [p["id"] for p in infra["ports"]]
        self.assertEqual(ports[0], "colombo")
        self.assertEqual(infra["airports"][0]["id"], "CMB")

    def test_disasters_are_records_without_costs(self):
        cdd = load("disasters")["cdd"]
        self.assertEqual(cdd["years"], [1974, 2020])
        self.assertIsNone(cdd["national"]["cost_cad"], "DesInventar records no costs: null, never 0")
        self.assertEqual(sum(p["events"] for p in cdd["provinces"].values()), cdd["national"]["events"])
        self.assertEqual(set(cdd["provinces"]), set(self.abbrs))


@needs_build
class FunctionsTest(unittest.TestCase):
    def test_median_age_interpolates_within_single_years(self):
        from pipeline.srilanka_census import median_age

        self.assertEqual(median_age([10] * 10 + [0] * 86), 5.0)
        self.assertEqual(median_age([0, 4, 0, 4] + [0] * 92), 2.0)

    def test_text_pack_names_sri_lankan_agencies(self):
        text = json.dumps(load("text"), ensure_ascii=False)
        for word in ("Department of Census and Statistics", "Central Bank", "Divisional Secretariat",
                     "Municipal", "Urban Council"):
            self.assertIn(word, text)
        self.assertNotIn("\u2014", text, "no em dashes in the pack's prose")


if __name__ == "__main__":
    unittest.main()
