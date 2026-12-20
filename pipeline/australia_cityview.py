"""City View data for the Australia edition: districts.json and citizens.json, from the 2021 Census.

* districts.json: industry districts of every city by the U.S. rule (pipeline/build/districts.py), on the Working
  Population Profile (table W09): employed people counted where they work, by ANZSIC 2006 subdivision, the closest
  Australian match to the jobs the U.S. edition counts at employers. No WPP pack exists for Significant Urban Areas, so
  each city sums the place-of-work SA2s that the ABS allocation file puts in it. Defence (ANZSIC 760, uniformed and
  civilian) is the Encampment, so the City View adds none from military.json.
* citizens.json: who lives (or works) there, in the U.S. rows: occupation (W13, ANZSCO sub-major groups, where people
  work, summed over the same SA2s), age (G04), how people got to work (G62), highest qualification of people aged 15+
  (G49 with G43) and birthplace (G01), all from the SUA DataPack except the occupation row.

Not here, by design: Indigenous status, ancestry, language and religion. They feed no row, figure or persona.
"""

from __future__ import annotations

from collections import defaultdict

from .australia_read import SOURCE_DIR, census_table, xlsx_table
from .build.citizens import FIGURES, MAX_HIGH, MAX_LOW, SPECIALIST_HIGH, SPECIALIST_LOW, largest_remainder, specialists
from .build.citizens import MIN_SHARE as SPECIALIST_MIN_SHARE
from .build.districts import BADGE_LQ, BADGE_SHARE, MAX_PER_CITY, MIN_JOBS, MIN_LQ, MIN_SHARE, SPECIALTY_JOBS, \
    SPECIALTY_LQ, SPECIALTY_SHARE, TOP_INDUSTRIES, badge_district, excess, lq, wet_cities

CENSUS = "2021 Census of Population and Housing"


def _d(id, name, color, codes, sub, badge, labels, description, caveat=None):
    return {"id": id, "name": name, "icon": "d-" + id.replace("_", "-"), "color": color, "naics": codes, "sub": sub,
            "badge": {"id": badge[0], "label": badge[1], "labels": labels}, "description": description,
            "caveat": caveat}


# The U.S. catalog (same ids, names, colours and nicknames) in ANZSIC 2006 subdivisions of the WPP table W09. The
# `naics` codes are the table's column stems (the ANZSIC division and subdivision).
CATALOG = [
    _d("campus", "Campus", "#4a7bd0",
       ["ProSTS_CSD_RS", "EdTrn_Tertiary_ed", "IMT_PubExc_InetMusP", "IMT_ISP_WSP_DP_svce"],
       {"ProSTS_CSD_RS": "Computer systems design", "EdTrn_Tertiary_ed": "Universities and TAFE",
        "IMT_PubExc_InetMusP": "Publishing (incl. software)", "IMT_ISP_WSP_DP_svce": "Internet and data services"},
       ("scientific", "Knowledge city"),
       {"ProSTS_CSD_RS": "Tech city", "EdTrn_Tertiary_ed": "College town", "IMT_PubExc_InetMusP": "Tech city",
        "IMT_ISP_WSP_DP_svce": "Tech city"},
       "Knowledge work: computer systems design, universities and other tertiary education, publishing (including "
       "software) and internet and data services. ANZSIC has no separate research-lab subdivision."),
    _d("commercial_hub", "Commercial hub", "#d0a23a", ["FinIns_Tot"],
       {"FinIns_Finance": "Banking and finance", "FinIns_Ins_and_super_funds": "Insurance and super funds",
        "FinIns_Aux_FinIns_Svs": "Financial markets and advice"},
       ("commercial", "Finance city"),
       {"FinIns_Finance": "Finance capital", "FinIns_Ins_and_super_funds": "Insurance city",
        "FinIns_Aux_FinIns_Svs": "Finance capital"},
       "Financial and insurance services: banks, superannuation funds, insurers, financial markets."),
    _d("industrial_zone", "Industrial zone", "#c2643a", ["Mnf_Tot", "Min_Tot"],
       {"Min_Coal_min": "Coal mining", "Min_Oil_gas_extrac": "Oil and gas", "Min_Metal_ore_min": "Metal ore mining",
        "Mnf_Pri_met_and_met_pr_mnf": "Metals (steel, aluminium, smelting)", "Mnf_Petroleum_coal_pdt_mnf": "Refining",
        "Mnf_Transpt_equip_mnf": "Transport equipment", "Mnf_Food_pdt_mnf": "Food processing",
        "Mnf_Bas_che_and_chem_pr_mnf": "Chemicals"},
       ("industrial", "Factory town"),
       {"Min_Coal_min": "Coal town", "Min_Oil_gas_extrac": "Oil and gas town", "Min_Metal_ore_min": "Mining town",
        "Mnf_Pri_met_and_met_pr_mnf": "Smelter town", "Mnf_Petroleum_coal_pdt_mnf": "Refinery town",
        "Mnf_Transpt_equip_mnf": "Shipyard town", "Mnf_Food_pdt_mnf": "Food town",
        "Mnf_Bas_che_and_chem_pr_mnf": "Chemical town"},
       "Manufacturing plus mining (coal, oil and gas, metal ores, quarrying and mining services)."),
    _d("harbor", "Harbor", "#2f8fb0", ["TPW_WaterTspt"], {"TPW_WaterTspt": "Water transport"},
       ("maritime", "Port city"), {"TPW_WaterTspt": "Port city"},
       "Water transport: shipping lines, ferries and port operators.",
       "Only for cities with a hex on or next to water or a mapped river."),
    _d("theater_square", "Theater square", "#a15bc4",
       ["ArtsR_Creative_PAA", "ArtsR_Heritage_ac", "IMT_MotionP_SR_Act", "IMT_Brdcast_ex_Inet"],
       {"ArtsR_Creative_PAA": "Creative and performing arts", "ArtsR_Heritage_ac": "Museums and heritage",
        "IMT_MotionP_SR_Act": "Film and recording", "IMT_Brdcast_ex_Inet": "Broadcasting"},
       ("cultural", "Arts city"),
       {"ArtsR_Creative_PAA": "Arts city", "ArtsR_Heritage_ac": "Arts city", "IMT_MotionP_SR_Act": "Film capital",
        "IMT_Brdcast_ex_Inet": "Media city"},
       "Culture and media: performing and creative arts, museums and heritage, film and music, broadcasting."),
    _d("entertainment_complex", "Entertainment complex", "#d0508a",
       ["ArtsR_Sports_rec_ac", "ArtsR_Gambling_ac", "AcFd_Accomm"],
       {"ArtsR_Gambling_ac": "Casinos and gambling", "ArtsR_Sports_rec_ac": "Sport and recreation",
        "AcFd_Accomm": "Hotels and resorts"},
       ("entertainment", "Resort city"),
       {"ArtsR_Gambling_ac": "Casino city", "ArtsR_Sports_rec_ac": "Resort city", "AcFd_Accomm": "Resort city"},
       "Leisure: sport and recreation, gambling, and accommodation (hotels, resorts, caravan parks)."),
    _d("aerodrome", "Aerodrome", "#6a8fb8", ["TPW_Air_space_tspt"], {"TPW_Air_space_tspt": "Air and space transport"},
       ("aviation", "Air hub"), {"TPW_Air_space_tspt": "Air hub"},
       "Aviation: airlines and air and space transport. Airport operators are in transport support services, not here."),
    _d("government_plaza", "Government plaza", "#8a9a5b", ["PubAS_PubAdm"], {"PubAS_PubAdm": "Public administration"},
       ("governmental", "Government town"), {"PubAS_PubAdm": "Government town"},
       "Public administration: Commonwealth, state and local government offices and regulators.",
       "ANZSIC does not split public administration by level of government, so councils count too."),
    _d("encampment", "Encampment", "#8a4a3a", ["PubAS_Defen"], {"PubAS_Defen": "Defence"},
       ("militaristic", "Military town"), {"PubAS_Defen": "Military town"},
       "Defence: members of the Australian Defence Force and civilian defence staff, where they work."),
    _d("aqueduct", "Aqueduct & dam", "#3aa0a0", ["EGWWS_Tot"],
       {"EGWWS_ElecSup": "Electricity supply", "EGWWS_WatSup_SDS": "Water, sewerage and drainage"},
       ("utility", "Utility town"), {"EGWWS_ElecSup": "Power town", "EGWWS_WatSup_SDS": "Waterworks town"},
       "Utilities: electricity generation and supply, gas, water, sewerage and waste services."),
]
BY_ID = {d["id"]: d for d in CATALOG}
CODES = list(dict.fromkeys(c for d in CATALOG for c in [*d["naics"], *d["sub"]]))
BROAD = {"FinIns_Tot", "Mnf_Tot", "Min_Tot", "EGWWS_Tot"}
TITLES = {code: name for d in CATALOG for code, name in d["sub"].items()} | {
    "FinIns_Tot": "Financial and insurance services", "Mnf_Tot": "Manufacturing", "Min_Tot": "Mining",
    "EGWWS_Tot": "Electricity, gas, water and waste services"}

RULE_TEXT = (
    f"A district appears when the jobs in its industries have a location quotient (the city's share of jobs in them "
    f"divided by Australia's share) of at least {MIN_LQ:g} and number at least {MIN_JOBS:,} or {MIN_SHARE:.0%} of the "
    f"city's jobs, or when one of its listed specialities has a location quotient of at least {SPECIALTY_LQ:g} with at "
    f"least {SPECIALTY_JOBS:,} jobs or {SPECIALTY_SHARE:.1%} of the city's jobs (never fewer than {MIN_JOBS:,}). "
    f"Districts are ranked by jobs above the national norm (jobs minus jobs divided by the quotient); up to "
    f"{MAX_PER_CITY} per city. A Harbor also needs a hex on or next to water or a mapped river. The city type is named "
    f"after the strongest district, or after a listed district with a quotient of at least {BADGE_LQ:g} and at least "
    f"{BADGE_SHARE:.0%} of the city's jobs when there is one, and labelled by its speciality when one passes; Canberra, "
    f"the national capital, is named for its Government plaza ('Capital city'). These are the U.S. edition's rules, applied to the 2021 Census Working Population "
    f"Profile: employed people counted where they work (table W09, ANZSIC 2006 subdivisions), summed over the SA2s "
    f"the ABS puts in each Significant Urban Area. Census night (10 August 2021) fell during the Sydney, Melbourne and "
    f"Canberra lockdowns; place of work is the usual workplace."
)


def sua_of_sa2():
    return {r["SA2_CODE_2021"]: r["SUA_CODE_2021"] for r in xlsx_table(SOURCE_DIR / "allocation/SUA_2021_AUST.xlsx", 0, 1)}


def wpp_by_sua(table):
    """{SUA code: {column: persons}} summing the place-of-work SA2 rows of a WPP table; and the national row."""
    rows = census_table("WPP", "SA2", table)
    member = sua_of_sa2()
    out = defaultdict(lambda: defaultdict(float))
    for sa2, rec in rows.items():
        sua = member.get(sa2)
        if sua is None:  # POW-only codes (no fixed place of work in the SA3): no city
            continue
        for k, v in rec.items():
            if k.endswith("_P"):
                out[sua][k[:-2]] += v
    nat = {k[:-2]: v for k, v in census_table("WPP", "AUS", table)["AUS"].items() if k.endswith("_P")}
    return out, nat


def _sum(row, codes):
    return sum(row.get(c, 0) for c in codes)


def evaluate(row, nat, wet):
    total, nat_total = row.get("Tot"), nat["Tot"]
    out = []
    if not total:
        return out
    for d in CATALOG:
        if d["id"] == "harbor" and not wet:
            continue
        emp = _sum(row, d["naics"])
        dlq = lq(emp, total, _sum(nat, d["naics"]), nat_total)
        share = emp / total
        broad = dlq is not None and dlq >= MIN_LQ and (emp >= MIN_JOBS or share >= MIN_SHARE)
        subs = []
        for code in d["sub"]:
            s = row.get(code, 0)
            if s < MIN_JOBS:
                continue
            slq = lq(s, total, nat.get(code), nat_total)
            if slq is not None and slq > 1:
                subs.append((code, slq, s, excess(s, slq)))
        special = [x for x in subs if x[1] >= SPECIALTY_LQ and (x[2] >= SPECIALTY_JOBS or x[2] >= SPECIALTY_SHARE * total)]
        best = max(special or subs, key=lambda x: x[3], default=None)
        if not (broad or special):
            continue
        strength = max(excess(emp, dlq) if broad else 0, best[3] if special else 0)
        out.append({"id": d["id"], "lq": round(dlq, 2) if dlq is not None else None, "emp": int(emp),
                    "share": round(share, 4), "avg_pay": None, "sub": best[0] if best else None,
                    "sub_lq": round(best[1], 2) if best else None, "sub_emp": int(best[2]) if best else None,
                    "sub_lower_bound": False if best else None, "via": "broad" if broad else "specialty",
                    "strength": round(strength), "suppressed": 0, "lower_bound": False})
    out.sort(key=lambda r: -r["strength"])
    return out[:MAX_PER_CITY]


def badge_for(best, capital):
    if not best:
        return None
    d = BY_ID[best["id"]]
    sub = best["sub"]
    use_sub = sub is not None and best["sub_lq"] is not None and best["sub_lq"] >= SPECIALTY_LQ
    label = d["badge"]["labels"].get(sub, d["badge"]["label"]) if use_sub else d["badge"]["label"]
    if capital and d["id"] == "government_plaza":
        label = "Capital city"
    text = (f"{d['sub'][sub]}: {best['sub_lq']:.1f}× Australia's share of jobs" if use_sub
            else f"{d['name']}: {best['lq']:.1f}× Australia's share of jobs")
    return {"id": d["badge"]["id"], "label": label, "district": d["id"], "text": text, "basis": "census"}


def districts_doc(w, places):
    by_sua, nat = wpp_by_sua("W09")
    wet = wet_cities(places, {"grid": w["grid"].to_dict(), "water": w["metrics"]["water"]}, {"rivers": w["rivers"]})
    cities = {}
    for c in places:
        row = by_sua.get(c["sua"])
        if not row or not row.get("Tot"):
            cities[c["id"]] = None
            continue
        total = row["Tot"]
        top = []
        for code in CODES:
            emp = row.get(code, 0)
            if code in BROAD or emp < MIN_JOBS:
                continue
            q = lq(emp, total, nat.get(code), nat["Tot"])
            if q is not None:
                top.append({"naics": code, "emp": int(emp), "lq": round(q, 2), "avg_pay": None, "oty_pct": None,
                            "suppressed": 0, "lower_bound": False})
        top.sort(key=lambda r: -r["lq"])
        dists = evaluate(row, nat, c["id"] in wet)
        best = badge_district(dists)
        if c.get("capital"):  # the national capital is named for its Government plaza when it has one
            best = next((d for d in dists if d["id"] == "government_plaza"), best)
        cities[c["id"]] = {"emp": int(total), "avg_pay": None, "counties": None, "top": top[:TOP_INDUSTRIES],
                           "districts": dists, "badge": badge_for(best, c.get("capital"))}
    return {
        "version": 1, "vintage": "2021 Census Working Population Profile (place of work)", "year": 2021,
        "sources": ["census_wpp", "abs_allocation"],
        "rule": {"min_lq": MIN_LQ, "min_jobs": MIN_JOBS, "min_share": MIN_SHARE, "specialty_lq": SPECIALTY_LQ,
                 "specialty_jobs": SPECIALTY_JOBS, "specialty_share": SPECIALTY_SHARE, "max_per_city": MAX_PER_CITY,
                 "harbor_needs_water": True, "badge_lq": BADGE_LQ, "badge_share": BADGE_SHARE, "text": RULE_TEXT,
                 "county_note": "Local Government Areas get no districts in the Australian edition.",
                 "military_encampments": False,
                 # What `emp` counts: employed people at their place of work (census), not jobs at employers.
                 "counts": "workplace"},
        "catalog": CATALOG,
        "industries": {c: {"title": TITLES[c], "national_emp": int(nat.get(c, 0))} for c in CODES},
        "national": {"emp": int(nat["Tot"]), "avg_pay": None},
        "cities": cities, "counties": {},
    }


# ------------------------------------------------------------------------------------------------ citizens
OCCUPATIONS = {  # W13 column stems (ANZSCO 2013 sub-major groups) -> the U.S. citizen categories
    "executive": ["Mng_Mng_nfd", "Mng_ChiefEx_GMng_legs_", "Mng_Spec_Mng", "Mng_Hosp_ret_svce_Mng",
                  "Pro_Busin_HR_mkting_Pro"],
    "engineer": ["Pro_DesEng_sci_tspt_Pro", "Pro_Inf_Com_Tec_ICT_Pro", "TecTW_Eng_ICT_STecs"],
    "scholar": ["Pro_Pro_nfd", "Pro_Arts_media_Pro", "Pro_Educ_Pro", "Pro_Leg_soc_welf_Pro"],
    "healer": ["Pro_Health_Pro", "CoPSW_HlthWlfSptWs"],
    "service": ["CoPSW_CoPSW_nfd", "CoPSW_Carers_aides", "CoPSW_Hosp_wks", "CoPSW_ProtecSvcWks",
                "CoPSW_SptsPsnlSvceWs", "Lab_Clnrs_lndryWs", "Lab_Food_prep_asts"],
    "clerk": ["ClAW_ClAW_nfd", "ClAW_OfMngs_ProgAdm", "ClAW_PsnlAs_secretaries", "ClAW_GnrlClerWs",
              "ClAW_InqClks_recepts", "ClAW_Num_clerks", "ClAW_Clerl_OfSuptWs", "ClAW_Oth_ClAW", "SWs_SWs_nfd",
              "SWs_Sales_reps_agnts", "SWs_SalesAs_SalesPsns", "SWs_SalesSptWks"],
    "farmer": ["Mng_Farmers_FMng", "TecTW_Sk_ani_hort_wks", "Lab_FarmFrstyGrdnWs"],
    "builder": ["TecTW_TecTW_nfd", "TecTW_Auto_eng_tds_wks", "TecTW_Const_tds_wks", "TecTW_EleTec_telco_tds_wks",
                "Lab_Const_and_Min_Lab"],
    "maker": ["TecTW_Food_tds_wks", "TecTW_Oth_TecTW", "MaOpD_MaOpD_nfd", "MaOpD_Ma_StatPlntOps", "MaOpD_MobPlntOps",
              "MaOpD_RoadRail_dvrs", "MaOpD_StorPsns", "Lab_Lab_nfd", "Lab_Factory_ProcWs", "Lab_Oth_Lab"],
}
SINGLE = [f"Age_yr_{n}_P" for n in range(80)]
AGES = {
    "child": SINGLE[:18], "young": SINGLE[18:35], "midlife": SINGLE[35:65],
    "elder": SINGLE[65:] + ["Age_yr_80_84_P", "Age_yr_85_89_P", "Age_yr_90_94_P", "Age_yr_95_99_P",
                            "Age_yr_100_yr_over_P"],
}
PT = ["One_method_Train_P", "One_method_Bus_P", "One_method_Ferry_P", "One_met_Tram_or_lt_rail_P",
      "Two_methods_Train_Tot_P", "Two_methods_Bus_Tot_P", "Three_meth_Tr_2_oth_meth_P", "Three_met_Bs_2_ot_met_ex_tr_P"]
MODES = {
    "drove_alone": ["One_method_Car_as_driver_P"], "carpool": ["One_method_Car_as_passenger_P"], "transit": PT,
    "walk": ["One_method_Walked_only_P"],
    "other": ["One_met_Taxi_or_Rideshare_P", "One_method_Truck_P", "One_method_Motorbike_scootr_P",
              "One_method_Bicycle_P", "One_method_Other_P", "Two_methds_Othr_two_methds_P",
              "Three_meth_Othr_three_meth_P"],
    "home": ["Worked_home_P"],
}


def _g(key, label, icon, lines):
    return {"key": key, "label": label, "icon": icon, "lines": lines}


GROUPS = {
    "workforce": [
        _g("executive", "Managers and business, HR and marketing professionals", "c-executive", "W13: ANZSCO 10, 11, 13, 14, 22"),
        _g("engineer", "Engineers, scientists, ICT professionals and technicians", "c-engineer", "W13: ANZSCO 23, 26, 31"),
        _g("scholar", "Teachers, lawyers, social workers, artists and media", "c-scholar", "W13: ANZSCO 20, 21, 24, 27"),
        _g("healer", "Health professionals and health and welfare support", "c-healer", "W13: ANZSCO 25, 41"),
        _g("service", "Carers, hospitality, protective and personal service, cleaners", "c-service",
           "W13: ANZSCO 40, 42-45, 81, 85"),
        _g("clerk", "Clerical, administrative and sales workers", "c-clerk", "W13: ANZSCO 5x, 6x"),
        _g("farmer", "Farmers, farm managers and farm, forestry and garden workers", "c-farmer", "W13: ANZSCO 12, 36, 84"),
        _g("builder", "Trades: construction, automotive, engineering and electrical, and labourers", "c-builder",
           "W13: ANZSCO 30, 32-34, 82"),
        _g("maker", "Machinery operators, drivers, factory and food trades", "c-maker",
           "W13: ANZSCO 35, 39, 7x, 80, 83, 89"),
    ],
    "age": [
        _g("child", "Children (under 18)", "c-child", "G04: 0 to 17"),
        _g("young", "Young adults (18-34)", "c-young", "G04: 18 to 34"),
        _g("midlife", "Middle-aged (35-64)", "c-midlife", "G04: 35 to 64"),
        _g("elder", "Elders (65+)", "c-elder", "G04: 65 and over"),
    ],
    "commute": [
        _g("drove_alone", "Drove a car", "c-car", "G62: car, as driver (one method)"),
        _g("carpool", "Car passenger", "c-carpool", "G62: car, as passenger (one method)"),
        _g("transit", "Public transport", "c-transit", "G62: train, bus, ferry, tram, alone or with other methods"),
        _g("walk", "Walked", "c-walk", "G62: walked only"),
        _g("other", "Bike, motorbike, taxi, truck and other", "c-bike", "G62: bicycle, motorbike, taxi, truck, other"),
        _g("home", "Worked at home", "c-home", "G62: worked at home"),
    ],
    "education": [
        _g("less_than_hs", "No post-school qualification", "c-edu0", "G43 people 15+ minus G49 total"),
        _g("some_college", "Certificate or diploma (TAFE, VET)", "c-edu2", "G49: certificates, advanced diplomas, diplomas"),
        _g("bachelors", "Bachelor degree", "c-edu3", "G49: bachelor degree"),
        _g("graduate", "Graduate diploma, certificate or postgraduate degree", "c-edu4", "G49: graduate and postgraduate"),
    ],
    "nativity": [
        _g("born_in_state", "Born in Australia", "c-local", "G01: born in Australia"),
        _g("foreign_born", "Born overseas", "c-immigrant", "G01: born elsewhere"),
    ],
}
ROWS = {
    "workforce": "Employed people 15+ by occupation, where they work (ANZSCO 2013 sub-major groups)",
    "age": "Residents by age",
    "commute": "Employed people 15+ by how they got to work on Census day, and those who worked at home",
    "education": "People 15+ by highest post-school qualification",
    "nativity": "Residents by birthplace (where it was stated)",
}
ROW_LABELS = {"education": {"sub": "people 15+, highest qualification", "noun": ["person aged 15+", "people aged 15+"]},
              "workforce": {"sub": "where they work, 2021"}}


def row_of(counts, name, median=None):
    keys = [g["key"] for g in GROUPS[name]]
    if not counts or any(counts.get(k) is None for k in keys):
        return None
    vals = {k: max(0, round(counts[k])) for k in keys}
    total = sum(vals.values())
    if total <= 0:
        return None
    out = {"total": total, "counts": vals, "shares": {k: round(v / total, 3) for k, v in vals.items()}}
    if name in FIGURES:
        out["figures"] = largest_remainder(vals, FIGURES[name])
    elif name in ("education", "nativity"):
        out["figures"] = largest_remainder(vals, 10)
    if name == "age":
        out["median"] = median
    if name == "education":
        out["bachelors_plus"] = round((vals["bachelors"] + vals["graduate"]) / total, 4)
    if name == "nativity":
        out["foreign_born"] = out["shares"]["foreign_born"]
    return out


def citizen_counts(geo, code, w13):
    g04 = census_table("GCP", geo, "G04").get(code)
    g62 = census_table("GCP", geo, "G62").get(code)
    g43 = census_table("GCP", geo, "G43").get(code)
    g49 = census_table("GCP", geo, "G49").get(code)
    g01 = census_table("GCP", geo, "G01").get(code)
    g02 = census_table("GCP", geo, "G02").get(code) or {}
    out = {}
    if w13:
        out["workforce"] = {k: sum(w13.get(c, 0) for c in cols) for k, cols in OCCUPATIONS.items()}
    if g04:
        out["age"] = {k: sum(g04.get(c, 0) for c in cols) for k, cols in AGES.items()}
    if g62:
        out["commute"] = {k: sum(g62.get(c, 0) for c in cols) for k, cols in MODES.items()}
    if g43 and g49:
        out["education"] = {
            "less_than_hs": g43["P_15_yrs_over_P"] - g49["P_Tot_Total"],
            "some_college": g49["P_AdvDip_and_Dip_Total"] + g49["P_Cert_Lev_Tot_Total"],
            "bachelors": g49["P_BachDeg_Total"],
            "graduate": g49["P_PGrad_Deg_Total"] + g49["P_GradDip_and_GradCert_Total"]}
    if g01:
        out["nativity"] = {"born_in_state": g01["Birthplace_Australia_P"], "foreign_born": g01["Birthplace_Elsewhere_P"]}
    return out, g02.get("Median_age_persons")


def full_row(counts, median, national):
    parts = {name: row_of(counts.get(name), name, median) for name in GROUPS}
    if all(v is None for v in parts.values()):
        return None
    parts["specialists"] = specialists(parts, national) if national is not None else []
    parts["reliable"] = True
    return parts


def citizens_doc(places):
    w13_sua, w13_nat = wpp_by_sua("W13")
    every = {c for cols in OCCUPATIONS.values() for c in cols}
    leftover = sorted(k for k in w13_nat if k not in every and not k.endswith("_Tot") and k not in ("Tot", "Inad_des", "NS"))
    if leftover:
        raise ValueError(f"W13 occupations not mapped: {leftover}")
    counts, median = citizen_counts("AUS", "AUS", w13_nat)
    national = full_row(counts, median, None)
    national.pop("reliable", None)
    national["specialists"] = []
    cities = {}
    for c in places:
        counts, median = citizen_counts("SUA", c["sua"], w13_sua.get(c["sua"]))
        cities[c["id"]] = full_row(counts, median, national)
    return {
        "version": 1, "vintage": CENSUS, "year": 2021, "sources": ["census_gcp", "census_wpp"],
        "figures": {**FIGURES, "education": 10, "nativity": 10}, "rows": dict(ROWS), "row_labels": ROW_LABELS,
        "groups": GROUPS,
        "rule": {
            "specialist_high": SPECIALIST_HIGH, "specialist_low": SPECIALIST_LOW, "min_share": SPECIALIST_MIN_SHARE,
            "max_high": MAX_HIGH, "max_low": MAX_LOW,
            "text": f"Figures are rounded with the largest-remainder method so each row adds up exactly. A specialist is "
                    f"a category whose share is at least {SPECIALIST_HIGH:g}× or at most {SPECIALIST_LOW:g}× Australia's "
                    f"share (categories under {SPECIALIST_MIN_SHARE:.0%} both here and nationally are skipped). The "
                    "2021 Census counts everyone; the ABS adjusts small cells slightly for confidentiality, so rows can "
                    "differ by a few people. Occupations are counted where people work (Working Population Profile), "
                    "everything else where they live. Census day, 10 August 2021, fell during lockdowns in Sydney, "
                    "Melbourne and Canberra, so far more people than usual worked at home or did not travel to work "
                    "(those who did not go to work are left out of the commute row). Education is the highest "
                    "post-school qualification of everyone aged 15 and over, so school leavers and students count as "
                    "having none."},
        "national": national, "cities": cities,
    }


def write_city_view(write, w, places, nation_row, econ):
    write("districts", districts_doc(w, places))
    write("citizens", citizens_doc(places))
