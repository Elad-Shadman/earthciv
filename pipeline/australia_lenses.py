"""Australia edition: one row of figures per Local Government Area (2025 boundaries), the lenses drawn from them and
counties.json. Called from pipeline/australia.py.

Every LGA figure is the LGA's own: ERP 2025 (population, growth, density), the 2021 Census (on 2021 boundaries, joined
by code; Merri-bek is 2021's Moreland, and East Arnhem and Groote Archipelago both take the old East Arnhem's rates,
their counts split by their own ERP for 2021), DEWR SALM (unemployment), ABS Data by Region (house prices), NEMA DRFA
(disaster activations). A hex shows the LGA that holds most of its seven samples.

Indigenous status and religion: context only, under the five rules Malaysia applies to ethnicity and religion
(docs/MALAYSIA.md, "Race and religion"; docs/AUSTRALIA.md repeats them): shares, never head counts; one neutral colour
scale on a fixed 0-100% domain; no "largest group" lens and no rankings; no wonder chosen by community or faith; and
nothing else (yields, cities, City View, advisors, counties.json) reads them.
"""

from __future__ import annotations

from collections import defaultdict

from .australia_economy import CENSUS_YEAR, SALM_YEAR, regional_latest
from .australia_read import census_table
from .build.lenses import COUNTY_LENSES, DOMAIN_NOTE, LAND_LENSES, percentile_domain

GROWTH_START = 2021
SHARE_RAMP = ["#141c2b", "#24365a", "#3b5a8a", "#6a8fb8", "#a9c4dc", "#e8f0f7"]  # Malaysia's neutral share scale
RELIGIONS = [  # G14 columns, in the ABS's published order (Buddhism, Christianity, Hinduism, Islam, Judaism, other, none)
    ("religion_buddhism", "Buddhism", ["Buddhism_P"]),
    ("religion_christianity", "Christianity", ["Christianity_Tot_P"]),
    ("religion_hinduism", "Hinduism", ["Hinduism_P"]),
    ("religion_islam", "Islam", ["Islam_P"]),
    ("religion_judaism", "Judaism", ["Judaism_P"]),
    ("religion_other", "Other religions", ["Other_Religions_Tot_P"]),
    ("religion_none", "No religion or secular beliefs", ["SB_OSB_NRA_Tot_P"]),
]
GROUPS = [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"},
          {"id": "knowledge", "name": "Knowledge"}, {"id": "life", "name": "Daily life"},
          {"id": "context", "name": "Indigenous Australians"}, {"id": "religion", "name": "Religion"},
          {"id": "hazards", "name": "Hazards"}, {"id": "land", "name": "Land"}]


def faith_words(key, name):
    return "no religion or a secular or other spiritual belief" if key == "religion_none" else name


def lga_table(w, counties, pop, year, econ):
    """[{figures}] per LGA in world.json `counties` order (the counties.json and lens values)."""
    from .australia import LGA_2021_OF, SPLIT_2021
    houses = regional_latest(["HOUSES_3", "INCOME_2"])
    g07 = census_table("GCP", "LGA", "G07")
    g14 = census_table("GCP", "LGA", "G14")
    g01 = census_table("GCP", "LGA", "G01")
    rows = []
    for f, c in zip(w["lgas"], counties):
        code = c["geoid"]
        c21 = LGA_2021_OF.get(code, code)
        series = pop[code]
        area = f["properties"]["AREA_ALBERS_SQKM"]
        fields = econ.lga_fields(c21, code)
        start = series.get(GROWTH_START)
        row = {"geoid": code, "name": c["name"], "state": c["state"], "code_2021": c21,
               "population": series[year], "land_km2": round(area, 2) if area else None,
               "density": round(series[year] / area, 1) if area else None,
               "growth": round(series[year] / start - 1, 4) if start and abs(series[year] / start - 1) <= 0.25 else None,
               **fields}
        if c21 in SPLIT_2021:  # counts of the old LGA shared by the new LGAs' own 2021 ERP; rates stay as they are
            parts = SPLIT_2021[c21]
            share = series[2021] / sum(pop[p][2021] for p in parts)
            for k in ("census_population", "employed"):
                if row.get(k) is not None:
                    row[k] = round(row[k] * share)
            if row.get("jobs"):
                row["jobs"] = {k: round(v * share) for k, v in row["jobs"].items()}
                row["yields"] = {k: (round(v * share) if v is not None and k != "gold" else v)
                                 for k, v in row["yields"].items()}
            row["split_from"] = c21
        h = houses["HOUSES_3"].get(c21)
        row["home_value"] = h[1] if h else None
        row["home_value_year"] = h[0] if h else None
        inc = houses["INCOME_2"].get(c21)
        row["employee_income"] = inc[1] if inc else None
        row["employee_income_year"] = inc[0] if inc else None
        i7 = g07.get(c21) or {}
        known = (i7.get("Tot_Indigenous_P") or 0) + (i7.get("Tot_Non_Indigenous_P") or 0)
        row["indigenous"] = round(i7["Tot_Indigenous_P"] / known, 4) if known else None
        r14 = g14.get(c21) or {}
        stated = (r14.get("Tot_P") or 0) - (r14.get("Religious_affiliation_ns_P") or 0)
        for key, _, cols in RELIGIONS:
            row[key] = round(sum(r14.get(x, 0) for x in cols) / stated, 4) if stated > 0 else None
        r01 = g01.get(c21) or {}
        lang = (r01.get("Lang_used_home_Eng_only_P") or 0) + (r01.get("Lang_used_home_Oth_Lang_P") or 0)
        row["other_language"] = round(r01["Lang_used_home_Oth_Lang_P"] / lang, 4) if lang else None
        rows.append(row)
    return rows


def write_lenses(write, w, counties, rows, year, layer_docs):
    county, owners, pct, cover = w["county"], w["owners"], w["pct"], w["metrics"]["cover"]

    def spread(key):
        return [rows[i].get(key) if i >= 0 else None for i in county]

    def lens(id, group, name, icon, emoji, unit, fmt, higher, ramp, description, values, source, scale="linear",
             note=None, domain=None):
        out = {"id": id, "group": group, "name": name, "icon": icon, "emoji": emoji, "unit": unit, "format": fmt,
               "scale": scale, "higher_is": higher, "ramp": ramp, "source": source, "description": description,
               "values": values}
        if note:
            out["note"] = note
        if domain is None:
            out["domain"] = percentile_domain(values, scale == "log")
            out["description"] += DOMAIN_NOTE
        else:
            out["domain"] = domain
        return out

    def us(id):  # the U.S. lens's name, icon and colours
        meta = COUNTY_LENSES[id][1]
        return {k: meta[k] for k in ("name", "icon", "emoji", "ramp", "higher_is", "scale", "format", "group")}

    lga = "in the Local Government Area that covers most of the hex"
    census = f"{CENSUS_YEAR} Census"
    lenses = [
        lens("density", "people", "Population", "l-people", "👥", "people / km²", "int", "neutral",
             ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
             f"Residents on 30 June {year} (ABS Estimated Resident Population) per km² {lga}.", spread("density"),
             "abs_erp", "log"),
        lens("growth", "people", "Population change", "l-growth", "📈", "%", "pct", "neutral",
             ["#23548b", "#508db3", "#efe1ae", "#c56d38", "#a92d2a"],
             f"Population change from 30 June {GROWTH_START} to 30 June {year} (ABS ERP, 2025 LGA boundaries) {lga}. A "
             "change beyond ±25% would be left blank, as in the U.S. edition.", spread("growth"), "abs_erp"),
    ]
    m = us("income")
    lenses.append(lens("income", m["group"], m["name"], m["icon"], m["emoji"],
                       "median household income, A$ a year (weekly × 52)", "usd", "good", m["ramp"],
                       f"Median total household income {lga}: the {census} weekly median (table G02) times 52. Census "
                       "income is what people reported for a usual week in August 2021.",
                       spread("median_income"), "census_gcp"))
    lenses.append(lens("employee_income", "prosperity", "Employee income", "l-income", "🧾",
                       "median employee income, A$ a year", "usd", "good", m["ramp"],
                       f"Median employee income {lga}, from personal income tax returns (ATO data in ABS Data by "
                       f"Region, measure INCOME_2), financial year ending {max(r['employee_income_year'] or 0 for r in rows)}.",
                       spread("employee_income"), "abs_regional"))
    lenses.append(lens("unemployment", "prosperity", "Unemployment", "l-poverty", "📉", "unemployed ÷ labour force",
                       "pct", "bad", ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
                       f"Smoothed unemployment rate (four-quarter average to June {SALM_YEAR}) {lga}, from the "
                       "Department of Employment and Workplace Relations' Small Area Labour Markets. Blank where DEWR "
                       "publishes no estimate (LGAs with a very small labour force).",
                       spread("unemployment"), "dewr_salm"))
    m = us("home")
    lenses.append(lens("home", m["group"], m["name"], m["icon"], m["emoji"],
                       "median price of established house sales, A$", "usd", m["higher_is"], m["ramp"],
                       f"Median price of established house transfers {lga} (ABS Data by Region, measure HOUSES_3, "
                       "the latest year each LGA has). Sales of houses only, not units, and not a valuation of every home.",
                       spread("home_value"), "abs_regional", "log"))
    lenses.append(lens("rent", "prosperity", "Rent", "l-income", "🏠", "median weekly rent, A$", "usd", "neutral",
                       ["#0d1b2a", "#1b3a5a", "#2f6690", "#3a7ca5", "#81c3d7", "#d9f0f7"],
                       f"Median weekly rent paid by renting households {lga} ({census}, table G02).",
                       spread("median_rent"), "census_gcp"))
    for key, uid, unit, text in (
            ("median_age", "age", "years", f"Median age of residents {lga} ({census}, table G02)."),
            ("foreign_born", "foreign_born", "share of residents born overseas",
             f"Residents born overseas ÷ residents whose birthplace was stated {lga} ({census}, table G01)."),
            ("bachelors", "bachelors", "share of people 15+ with a bachelor degree or higher",
             f"People aged 15 and over whose highest non-school qualification is a bachelor degree, graduate diploma or "
             f"certificate, or postgraduate degree ÷ everyone aged 15+ {lga} ({census}, tables G49 and G43). The U.S. "
             "lens counts adults 25+; the ABS table starts at 15."),
            ("homeownership", "homeownership", "households that own their home",
             f"Households owning their home outright or with a mortgage ÷ households whose tenure was stated {lga} "
             f"({census}, table G37).")):
        m = us(uid)
        lenses.append(lens(uid, m["group"], m["name"], m["icon"], m["emoji"], unit, m["format"], m["higher_is"],
                           m["ramp"], text, spread(key), "census_gcp", m["scale"]))
    lenses.append(lens("other_language", "people", "Other languages", "l-foreign-born", "🗣️",
                       "share of residents speaking a language other than English at home", "pct", "neutral",
                       ["#10202b", "#1d3f55", "#2e6680", "#4f93a8", "#8cc5cf", "#dff2f2"],
                       f"Residents who use a language other than English at home ÷ residents who answered {lga} "
                       f"({census}, table G01).", spread("other_language"), "census_gcp"))
    lenses.append(lens("veterans", "people", "Veterans", "l-veterans", "🎖️",
                       "share of residents 15+ who previously served in the ADF", "pct", "neutral",
                       ["#0f1a12", "#22402a", "#3b6b45", "#629a67", "#a3cc98", "#e6f5d8"],
                       f"Residents aged 15 and over who previously served in the Australian Defence Force (Regular or "
                       f"Reserves) ÷ those who answered the question {lga} ({census}, table G22, the first census to ask).",
                       spread("veterans_pct"), "census_gcp"))
    # Context only: one neutral scale, fixed 0-100%, shares not head counts, no largest group (module docstring).
    lenses.append(lens("indigenous", "context", "Aboriginal and Torres Strait Islander", "l-people", "👥",
                       "share of residents", "pct", "neutral", SHARE_RAMP,
                       f"Residents who identified as Aboriginal, Torres Strait Islander or both ÷ residents whose "
                       f"Indigenous status was stated {lga} ({census}, table G07). Shown as context only: it feeds no "
                       "score, ranking, yield or city figure.",
                       spread("indigenous"), "census_gcp",
                       note=f"Share of residents ({census}), not a head count; context only.", domain=[0, 1]))
    for key, name, _ in RELIGIONS:
        lenses.append(lens(key, "religion", name, "l-faith", "🕯️", "share of residents", "pct", "neutral", SHARE_RAMP,
                           f"Residents who gave {faith_words(key, name)} as their religion ÷ residents who answered "
                           f"the (optional) question {lga} "
                           f"({census}, table G14). Every religion lens uses the same colour scale, 0 to 100%.",
                           spread(key), "census_gcp",
                           note=f"Share of residents who answered ({census}), not a head count; one figure per LGA.",
                           domain=[0, 1]))
    drfa = (layer_docs or {}).get("disasters")
    if drfa:
        counts = drfa["lga_counts"]
        lenses.append(lens("disasters", "hazards", "Disasters", "l-disasters", "🌪️", "disaster activations",
                           "int", "bad", ["#140b1f", "#3b1d4a", "#73306a", "#b34a6b", "#e4806a", "#f9c38a"],
                           f"Distinct disaster events for which the Disaster Recovery Funding Arrangements were activated "
                           f"for the LGA, {drfa['window'][0][:4]} to {drfa['window'][1][:4]} (NEMA's activation history), "
                           f"{lga}.", [counts.get(rows[i]["geoid"], 0) if i >= 0 else None for i in county], "nema_drfa",
                           note="An activation is an administrative act that unlocks recovery funding, not a measure of "
                                "damage."))
    for lid, (keys, meta) in LAND_LENSES.items():
        values = [round(sum(pct[k][i] for k in keys) / 100, 2) if owners[i] >= 0 and cover[i] else None
                  for i in range(len(owners))]
        text = {"forest": "Share of the hex's land samples in trees (Sentinel-2 10 m land cover, about 100 samples "
                          "per hex): forest and woodland, including plantations.",
                "farmland": "Share of the hex's land samples in crops (Sentinel-2 10 m land cover). Grazing land is "
                            "rangeland in this map, not farmland, so the sheep and cattle country reads low.",
                "developed": "Share of the hex's land samples in built-up land (Sentinel-2 10 m land cover)."}[lid]
        lenses.append(dict(id=lid, group="land", **{**meta, "description": text}, unit="share of land", format="pct",
                           scale="linear", higher_is="neutral", source="esri_cover", values=values, domain=[0, 1]))
    groups = [g for g in GROUPS if any(x["group"] == g["id"] for x in lenses)]
    write("lenses", {"vintage": f"ABS ERP {year}; {census}; DEWR SALM June quarter {SALM_YEAR}", "groups": groups,
                     "lenses": lenses})


COUNTY_FIELDS = [
    ("geoid", "LGA code", "text", None, "neutral", "abs_boundaries", "5-digit LGA code (2025 boundaries); the first digit is the state."),
    ("name", "Local Government Area", "text", None, "neutral", "abs_boundaries", "LGA name (ASGS 2025)."),
    ("state", "State", "text", None, "neutral", "abs_boundaries", "State or territory."),
    ("population", "Population", "int", "people", "neutral", "abs_erp", "Estimated Resident Population, 30 June {year}."),
    ("land_km2", "Area", "km2", "km²", "neutral", "abs_boundaries", "Area of the LGA (ABS, Albers equal-area)."),
    ("density", "Density", "float", "people / km²", "neutral", "abs_erp", "Residents ÷ area."),
    ("growth", "Growth", "pct", "population change since 2021", "neutral", "abs_erp",
     "Change in ERP from 30 June 2021 to 30 June {year}."),
    ("income", "Income", "usd", "median household income, A$ a year (weekly × 52)", "good", "census_gcp",
     "2021 Census median total household income (weekly, table G02) × 52."),
    ("employee_income", "Employee income", "usd", "median employee income, A$", "good", "abs_regional",
     "Median employee income from tax returns (ABS Data by Region, INCOME_2), latest financial year."),
    ("home_value", "House price", "usd", "median established house price, A$", "neutral", "abs_regional",
     "Median price of established house transfers (ABS Data by Region, HOUSES_3), latest year."),
    ("rent", "Rent", "usd", "median weekly rent, A$", "neutral", "census_gcp", "2021 Census median weekly rent (G02)."),
    ("median_age", "Median age", "years", "years", "neutral", "census_gcp", "2021 Census median age (G02)."),
    ("foreign_born", "Born overseas", "pct", "share of residents", "neutral", "census_gcp",
     "Born overseas ÷ birthplace stated (2021 Census, G01)."),
    ("bachelors", "Degrees", "pct", "people 15+ with a bachelor degree or higher", "good", "census_gcp",
     "2021 Census, G49 ÷ G43 people aged 15+."),
    ("homeownership", "Homeowners", "pct", "households that own their home", "neutral", "census_gcp",
     "Owned outright or with a mortgage ÷ tenure stated (2021 Census, G37)."),
    ("unemployment", "Unemployment", "pct", "unemployed ÷ labour force", "bad", "dewr_salm",
     "DEWR Small Area Labour Markets, smoothed, June quarter {salm}."),
    ("unemployment_census", "Unemployment (2021 Census)", "pct", "unemployed ÷ labour force", "bad", "census_gcp",
     "2021 Census (G43)."),
    ("food", "Food workers", "int", "workers", "neutral", "census_gcp", "2021 Census residents working in agriculture, forestry and fishing (G54)."),
    ("production", "Production workers", "int", "workers", "neutral", "census_gcp",
     "2021 Census residents working in mining, manufacturing and construction (G54)."),
    ("science", "Science workers", "int", "workers", "neutral", "census_gcp",
     "2021 Census residents working in professional, scientific and technical services or information media and "
     "telecommunications (G54)."),
    ("culture", "Culture workers", "int", "workers", "neutral", "census_gcp", "2021 Census residents working in arts and recreation (G54)."),
    ("forest", "Tree cover", "pct", "share of land", "neutral", "esri_cover", "Mean share of tree samples over the LGA's hexes."),
    ("crop", "Cropland", "pct", "share of land", "neutral", "esri_cover", "Mean share of crop samples over the LGA's hexes."),
    ("developed", "Built-up", "pct", "share of land", "neutral", "esri_cover", "Mean share of built-up samples over the LGA's hexes."),
    ("cbsa", "City", "text", None, "neutral", "abs_boundaries",
     "The city (Significant Urban Area) holding the most of the LGA's area, when the LGA lies mostly in it."),
    ("cell", "Map hex", "int", None, "neutral", "abs_boundaries", "A land hex of the LGA, nearest its centre (or the nearest land hex)."),
    ("disasters", "Disasters", "int", "DRFA activations", "bad", "nema_drfa",
     "Distinct events with Disaster Recovery Funding Arrangements activated for the LGA since September 2017."),
    ("veterans", "Veterans", "int", "people", "neutral", "census_gcp", "Residents 15+ who previously served in the ADF (2021 Census, G22)."),
    ("veterans_pct", "Veterans share", "pct", "share of residents 15+", "neutral", "census_gcp", "Of those who answered."),
    ("armed_forces", "Serving in the ADF", "int", "people", "neutral", "census_gcp",
     "Residents serving in the ADF, Regular or Reserves (2021 Census, G22)."),
    ("armed_forces_pct", "ADF share", "pct", "share of residents 15+", "neutral", "census_gcp", "Of those who answered."),
]


def write_counties(write, w, counties, rows, places, year, disasters=None):
    import math

    from .australia_economy import SALM_YEAR as salm

    grid, xy, owners, county, pct, cover = w["grid"], w["xy"], w["owners"], w["county"], w["pct"], w["metrics"]["cover"]
    cells_of = defaultdict(list)
    for cell, k in enumerate(county):
        if k >= 0 and owners[cell] >= 0:
            cells_of[k].append(cell)
    city_of = w.get("lga_city", {})
    land = [i for i, o in enumerate(owners) if o >= 0]
    out = []
    for k, (c, r) in enumerate(zip(counties, rows)):
        mine = cells_of.get(k, [])
        pt = w["lga_ll"][k].representative_point()
        x, y = (float(v) for v in xy(pt.x, pt.y))
        if mine:
            cell = min(mine, key=lambda i: math.dist(grid.center(*grid.col_row(i)), (x, y)))
        else:
            cell = min(land, key=lambda i: math.dist(grid.center(*grid.col_row(i)), (x, y)))
        sampled = [i for i in mine if cover[i]]

        def share(key):
            return round(sum(pct[key][i] for i in sampled) / len(sampled) / 100, 3) if sampled else None

        y_ = r.get("yields") or {}
        values = {**r, "income": r.get("median_income"), "rent": r.get("median_rent"),
                  "food": y_.get("food"), "production": y_.get("production"), "science": y_.get("science"),
                  "culture": y_.get("culture"), "forest": share("forest"), "crop": share("crop"),
                  "developed": share("developed"), "cbsa": city_of.get(c["geoid"]), "cell": int(cell),
                  "disasters": (disasters or {}).get(c["geoid"], 0) if disasters is not None else None}
        out.append([values.get(f[0]) for f in COUNTY_FIELDS])
    fields = [dict(key=key, label=label, format=fmt, unit=unit, higher_is=hi, source=src,
                   description=text.replace("{year}", str(year)).replace("{salm}", str(salm)))
              for key, label, fmt, unit, hi, src, text in COUNTY_FIELDS]
    write("counties", {"vintage": f"ABS ERP 30 June {year}; 2021 Census; DEWR SALM June quarter {salm}",
                       "fields": fields, "columns": [f["key"] for f in fields], "rows": out})
