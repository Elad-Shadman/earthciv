# Australia edition: raw inputs (Phase A)

Everything the Australia (`au`) build may read lives in `data/raw/australia/` (97 files, 545 MB), fetched on
2026-11-28 by

```sh
uv run --group build python -m pipeline.australia_inputs            # download what is missing, then verify
uv run --group build python -m pipeline.australia_inputs --verify   # only check the cached files
```

`pipeline/australia_inputs.py` declares each input with Malaysia's `source(...)` pattern (`INPUTS[key] = (info,
{file: url})`), so a Phase B module can `from .australia_inputs import INPUTS, SOURCE_ID, BBOX` to build
`sources.json` exactly as `pipeline/malaysia.py` `record_provenance()` does. `manifest.json` in the raw folder gives
each file's URL, sha256, size and retrieval time. Every query API call (ABS Data API, Wikidata SPARQL, ArcGIS REST,
ERDDAP, Esri ImageServer) carries its whole query in the URL. With `core.fetch.OFFLINE = True` nothing is
downloaded: every file below is already cached.

This page is the only description of the data a Phase B agent has. Paths below are relative to
`data/raw/australia/`. Reading notes:

- **xlsx**: there is no openpyxl in the `build` group. Read sheets with `zipfile` + `xml.etree` (shared strings in
  `xl/sharedStrings.xml`, sheet order and names in `xl/workbook.xml` + `xl/_rels/workbook.xml.rels`), or add a pinned
  `openpyxl` to the `build` group (PyPI is reachable from the cloud). The two MB-level allocation workbooks have
  ~368,000 rows: parse them with `iterparse`, not a full DOM.
- **Census DataPacks** are zips of CSVs with a `Metadata/` folder; open members with
  `io.TextIOWrapper(z.open(name), encoding="utf-8-sig")`. Column names are the "short header" names; the full
  name of every column is in `Metadata/Metadata_2021_<GCP|WPP|TSP>_DataPack_R1_R2.xlsx`, sheet "Cell Descriptors
  Information" (columns Short, Long, DataPackfile).
- **Census figures are randomly adjusted by the ABS** (perturbation) so small cells do not add up exactly: totals
  from different tables can differ by a few people. Use each table's own total as its denominator.
- **ABS Data API CSVs** with `format=csvfilewithlabels` have each code column followed by its label column
  (`MEASURE,Measure,REGION_TYPE,Region Type,REGION,Region,...,TIME_PERIOD,Time Period,OBS_VALUE,...`). The two large
  Data by Region files use `format=csv` (codes only) and come with the code list XML.
- Licences: ABS, DEWR, Department of Education, BITRE, GA, DCCEEW material is CC BY 4.0 (Commonwealth of
  Australia); NEMA's DRFA file is CC BY 2.5 AU; Wikidata CC0; Natural Earth, ETOPO, OurAirports public domain; Esri
  land cover CC BY 4.0.

## Choices: divisions, cities, regions

- **Regions = the 9 ABS states and territories** (`STE_CODE_2021` 1 NSW, 2 Vic., 3 Qld, 4 SA, 5 WA, 6 Tas., 7 NT,
  8 ACT, 9 Other Territories). Code 9 (Jervis Bay, Christmas Island, Cocos (Keeling) Islands, Norfolk Island) is
  `off_map` (Jervis Bay sits inside the map window but is tiny; treat it like the others). Code Z "Outside
  Australia" has no geometry.
- **Divisions = Local Government Areas on 2025 boundaries (LGA 2025, 547 spatial LGAs).** Reasons: LGAs are the
  country's real second-level government (the U.S. county analogue), ~550 is the size the plan asks for, and every
  current series is published on them: ERP 2001-2025 (`ERP_LGA2025`, data cubes), SALM unemployment (LGA 2025),
  DRFA disaster activations. SA2 (2,473 units) would be ~2.5 units per 25 km hex in the cities and is not a
  government. The 2021 Census DataPacks and Data by Region use **LGA 2021** (566 rows incl. non-spatial). LGA 2021
  and LGA 2025 share codes and almost all boundaries; the only code changes are:
  - `25250` Moreland (2021) = `24700` Merri-bek (2025), renamed, same area.
  - `71300` East Arnhem (2021) was split into `71500` East Arnhem and `71700` Groote Archipelago (2025).
  - 19 others were renamed only (e.g. `17420` "The Hills Shire" -> "The Hills"); same code.
  Join 2021-boundary figures to 2025 LGAs by code; for the East Arnhem split (and to check boundary tweaks) use
  the Mesh Block route: `allocation/LGA_2021_AUST.xlsx` and `allocation/LGA_2025_AUST.xlsx` both map every 2021
  Mesh Block (`MB_CODE_2021`) to an LGA, and `allocation/mesh_block_counts_2021.xlsx` gives each Mesh Block's 2021
  Census persons and dwellings, so a person-weighted LGA2021 -> LGA2025 correspondence can be computed.
- **Non-spatial LGA codes** (every state has them, no geometry): `x9499` "No usual address (State)", `x9799`
  "Migratory - Offshore - Shipping (State)", plus `ZZZZZ` "Outside Australia". They appear in Census tables and in
  the boundary files with `geometry: null`. Count them in state and national totals, never place them on hexes.
- **Cities = Significant Urban Areas (SUA 2021).** An SUA is a contiguous urban area (one or more Urban Centres) of
  10,000+ people, built from whole SA2s; the capital-city SUAs approximate the built-up metro (e.g. `1031` Sydney,
  `8001` Canberra - Queanbeyan, which crosses the ACT/NSW border, `1001` Albury - Wodonga). There are 101 real SUAs
  plus 9 "Not in any Significant Urban Area (State)" rows (codes `1000`, `2000`, ... `9000`, skip them); 102 rows
  had 10,000+ people at the 2021 Census including a few just over the line, so a 10,000+ rule on ERP 2025 gives
  about 100 cities. SUAs have their own Census pack (GCP SUA), their own ERP series (data cube DS0004 Table 2) and
  nest SA2s exactly (`allocation/SUA_2021_AUST.xlsx`), which carries place-of-work jobs (WPP SA2) onto cities. A
  city does not nest in LGAs: give each city the LGAs it overlaps for display only, and take its figures from the
  SUA sources. GCCSA (Greater Capital City Statistical Areas: `1GSYD`, `2GMEL`, `3GBRI`, `4GADE`, `5GPER`, `6GHOB`,
  `7GDAR`, `8ACTE`, plus `xRxxx` rest-of-state areas) are much larger than the built-up area (Greater Sydney
  includes the Blue Mountains) and are kept as context and for State Accounts-style "capital vs rest" splits.

## Map window, relief and land cover

`BBOX = (106.0, -46.5, 160.5, -5.5)` (west, south, east, north, degrees). It is the EPSG:3577 (GDA94 / Australian
Albers) rectangle around all states and territories (Boigu Island to South East Cape, Steep Point to Cape Byron)
plus 200 km, back-projected to lon/lat (106.35-160.31 E, 46.21-6.14 S) and rounded outwards. It includes southern
PNG, Timor-Leste, the Lesser Sunda Islands, Lord Howe Island and the western edge of the Tasman Sea; New Zealand is
outside (Natural Earth still has it).

### `relief.csv` (ETOPO1 via ERDDAP, public domain)

`etopo180.csv?altitude[(-46.5):2:(-5.5)][(106.0):2:(160.5)]`: every 2nd arc-minute (~3.7 km; ~40 samples per 25 km
hex). Two header lines, then `latitude,longitude,altitude` (degrees north, degrees east, metres; negative =
depth), 2,013,916 rows, south to north then west to east. Read it exactly as `pipeline/malaysia.py`
`sample_elevation` does (`np.loadtxt(..., delimiter=",", skiprows=2)`).

```
latitude,longitude,altitude
degrees_north,degrees_east,m
-46.5,106.0,-3532
-36.46666666666667,148.26666666666665,2081
```

### `landcover.png` (Esri / Impact Observatory Sentinel-2 10 m LULC, CC BY 4.0)

ImageServer `exportImage` over `BBOX`, `bboxSR=4326&imageSR=4326&size=4000,3009&format=png`: 4000 x 3009 RGB,
~1.5 km pixels (the service's maximum width is 4,000; Malaysia used ~0.55 km). Plate carree: pixel column =
`(lon - 106.0) * 4000 / 54.5`, row = `(-5.5 - lat) * 3009 / 41.0`, exactly as Malaysia's `sample_cover`. Colours
seen: `(0,0,0)` no data (open sea), `(239,207,168)` rangeland (most of the interior), `(53,130,33)` trees,
`(255,219,92)` crops, `(26,91,171)` water, `(237,2,42)` built area, `(237,233,228)` bare ground,
`(135,209,158)` flooded vegetation, `(200,200,200)` clouds (a few pixels), `(242,250,255)` snow/ice (none seen).
Malaysia's `PALETTE` covers all but clouds (treat clouds as no data). Default service time = latest annual map.

## Boundaries (`boundaries/`, ABS ASGS Edition 3, CC BY 4.0)

GeoJSON FeatureCollections in WGS84 (`outSR=4326`), queried from `geo.abs.gov.au` ASGS MapServer layer 0 with
`maxAllowableOffset=0.002` (~200 m generalisation, fine for 25 km hexes) and 5-decimal coordinates. All attributes
are kept. None was truncated (all counts below the 2,000-record limit).

| File | Features | Key fields (case as in the file) | Notes |
| --- | --- | --- | --- |
| `ste_2021.geojson` | 10 | `state_code_2021` ("1".."9", "Z"), `state_name_2021`, `area_albers_sqkm` | "Z" Outside Australia: null geometry |
| `lga_2021.geojson` | 566 | `lga_code_2021` (5 digits, first digit = state), `lga_name_2021`, `state_code_2021`, `area_albers_sqkm` | 19 null geometries (non-spatial codes) |
| `lga_2025.geojson` | 567 | `LGA_CODE_2025`, `LGA_NAME_2025`, `STATE_CODE_2021`, `STATE_NAME_2021`, `AREA_ALBERS_SQKM` | upper-case field names (newer service); 19 null geometries |
| `sua_2021.geojson` | 112 | `sua_code_2021` (4 digits, first = state; "Not in any SUA" = x000), `sua_name_2021`, `area_albers_sqkm` | 1 null geometry |
| `gccsa_2021.geojson` | 35 | `gccsa_code_2021` (`1GSYD`, `1RNSW`, ...), `gccsa_name_2021`, `state_code_2021` | 19 null geometries (non-spatial) |

Sample (lga_2025): `{"LGA_CODE_2025": "10050", "LGA_NAME_2025": "Albury", "STATE_CODE_2021": "1", "AREA_ALBERS_SQKM": 305.6386}`.

## Allocation files (`allocation/`, ABS, CC BY 4.0)

| File | Rows | Columns |
| --- | --- | --- |
| `LGA_2021_AUST.xlsx` | one per 2021 Mesh Block (~368k) | `MB_CODE_2021, LGA_CODE_2021, LGA_NAME_2021, STATE_CODE_2021, STATE_NAME_2021, AUS_CODE_2021, AUS_NAME_2021, AREA_ALBERS_SQKM, ASGS_LOCI_URI_2021` |
| `LGA_2025_AUST.xlsx` | one per 2021 Mesh Block | `MB_CODE_2021, LGA_CODE_2025, LGA_NAME_2025, STATE_CODE_2021, ...` |
| `SUA_2021_AUST.xlsx` | one per SA2 (2,473) | `SA2_CODE_2021, SA2_NAME_2021, SUA_CODE_2021, SUA_NAME_2021, AUS_CODE_2021, AUS_NAME_2021, AREA_ALBERS_SQKM, ASGS_LOCI_URI_2021` |
| `SA2_2021_AUST.xlsx` | one per SA2 | `SA2_CODE_2021, SA2_NAME_2021, CHANGE_FLAG_2021, CHANGE_LABEL_2021, SA3_CODE_2021, SA3_NAME_2021, SA4_CODE_2021, SA4_NAME_2021, GCCSA_CODE_2021, GCCSA_NAME_2021, STATE_CODE_2021, STATE_NAME_2021, ...` |
| `mesh_block_counts_2021.xlsx` | one sheet per state/territory ("Table 1".. ), header on row 6 | `MB_CODE_2021, MB_CATEGORY_NAME_2021, AREA_ALBERS_SQKM, Dwelling, Person, State` |

```
SUA_2021_AUST: 101021008 | Karabar | 8001 | Canberra - Queanbeyan | AUS | Australia | 6.98
LGA_2025_AUST: 10000260000 | 10050 | Albury | 1 | New South Wales | AUS | Australia | 0.014
```

## Census 2021 DataPacks (`census/`, ABS, CC BY 4.0, Census night 10 August 2021, place of usual residence)

| File | Geography column (value format) | Rows |
| --- | --- | --- |
| `2021_GCP_AUS_for_AUS_short-header.zip` | `AUS_CODE_2021` ("AUS") | 1 |
| `2021_GCP_STE_for_AUS_short-header.zip` | `STE_CODE_2021` ("1".."9") | 9 |
| `2021_GCP_GCCSA_for_AUS_short-header.zip` | `GCCSA_CODE_2021` ("1GSYD", "1RNSW", non-spatial "19499"...) | 34 |
| `2021_GCP_SUA_for_AUS_short-header.zip` | `SUA_CODE_2021` ("1031", no prefix) | 110 |
| `2021_GCP_LGA_for_AUS_short-header.zip` | `LGA_CODE_2021` (**"LGA10050": strip the "LGA" prefix** to join) | 564 |
| `2021_WPP_{AUS,STE,GCCSA,LGA,SA2}_...zip` | `POW_<geo>_CODE_2021` ("LGA10050"; SA2 9 digits, no prefix) | LGA 564, SA2 2,471 |
| `2021_TSP_{AUS,STE,GCCSA,LGA}_...zip` | as GCP | |

Member names: `2021 Census GCP Local Government Areas for AUS/2021Census_G01_AUST_LGA.csv` (AUS pack:
`2021Census_G01_AUS_AUS.csv`); WPP: `2021Census_W09A_AUST_POW_SA2.csv`. Wide tables are split into A, B, C...
files that share the geography column. Column suffix `_M`, `_F`, `_P` = males, females, persons.

### GCP tables that matter (names as in the metadata)

- **G01 Selected person characteristics**: `Tot_P_P` (usual residents), age groups `Age_0_4_yr_P` ...
  `Age_85ov_P` (0-4, 5-14, 15-19, 20-24, 25-34, 35-44, 45-54, 55-64, 65-74, 75-84, 85+), `Indigenous_P_Tot_P`
  (Aboriginal and/or Torres Strait Islander), `Indigenous_psns_Aboriginal_P`, `Indig_psns_Torres_Strait_Is_P`,
  `Indig_Bth_Abor_Torres_St_Is_P`, `Birthplace_Australia_P`, `Birthplace_Elsewhere_P`, `Lang_used_home_Eng_only_P`,
  `Lang_used_home_Oth_Lang_P`, `Australian_citizen_P`, `High_yr_schl_comp_Yr_12_eq_P` ... `_Yr_8_belw_P`,
  `_D_n_g_sch_P`, `Count_psns_occ_priv_dwgs_P`.
- **G02 Medians and averages**: `Median_age_persons, Median_mortgage_repay_monthly, Median_tot_prsnl_inc_weekly,
  Median_rent_weekly, Median_tot_fam_inc_weekly, Average_num_psns_per_bedroom, Median_tot_hhd_inc_weekly,
  Average_household_size` (dollars per week/month, 2021).
- **G04A/B Age by sex**: single years and 5-year groups.
- **G07 Indigenous status by age**: `Tot_Indigenous_P, Tot_Non_Indigenous_P, Tot_Indig_status_ns_P, Tot_Tot_P`.
  Plan rule: Indigenous shares are context only (neutral scale, no "largest group", feed no score).
- **G08 Ancestry** (responses, up to two per person, so they sum to more than persons): `<group>_Tot_resp` for
  `Aust, Aust_Abor, Chinese, Croatian, Dutch, English, Filipino, French, German, Greek, Hungarian, Indian, Irish,
  Italian, Korean, Lebanese, Macedonian, Maltese, Maori, NZ, Polish, Russian, Samoan, Scottish, Serbian,
  Sth_African, Spanish, Sri_Lankan, Vietnamese, Welsh, Other, Ancestry_NS`; total `Tot_P_Tot_resp`;
  also by parents' birthplace (`_BP_B_OS`, `_FO_B_OS`, `_MO_B_OS`, `_BP_B_Aus`).
- **G09A-H Country of birth by age**: `P_<country>_Tot` (e.g. `P_PNG_Tot`, `P_Sri_Lanka_Tot`, `P_Elsewhere_Tot`,
  `P_COB_NS_Tot`, `P_Tot_Tot`).
- **G13A-E Language used at home**.
- **G14 Religious affiliation**: `Buddhism_P, Christianity_Anglican_P, Christianity_Catholic_P, ...,
  Christianity_Tot_P, Hinduism_P, Islam_P, Judaism_P, Othr_Rel_Aust_Abor_Trad_Rel_P, Othr_Rel_Sikhism_P,
  Other_Religions_Tot_P, SB_OSB_NRA_Tot_P` (secular beliefs, other spiritual beliefs and no religion),
  `Religious_affiliation_ns_P`, `Tot_P`. Same context-only rules as Malaysia's religion.
- **G17A-C Total personal income (weekly) by age**, persons 15+: `P_Neg_Nil_income_Tot, P_1_149_Tot, P_150_299_Tot,
  P_300_399_Tot, P_400_499_Tot, P_500_649_Tot, P_650_799_Tot, P_800_999_Tot, P_1000_1249_Tot, P_1250_1499_Tot,
  P_1500_1749_Tot, P_1750_1999_Tot, P_2000_2999_Tot, P_3000_3499_Tot, P_3500_more_Tot, P_PI_NS_ns_Tot, P_Tot_Tot`.
- **G33 Household income (weekly)**, G34 motor vehicles, G36 dwelling structure, G37 tenure, G40 rent.
- **G43 Labour force, education, migration**: `P_15_yrs_over_P, lfs_Emplyed_wrked_full_time_P,
  lfs_Emplyed_wrked_part_time_P, lfs_Employed_away_from_work_P, lfs_Unmplyed_lookng_for_wrk_P, lfs_Tot_LF_P,
  lfs_N_the_labour_force_P, Percent_Unem_loyment_P, Percnt_LabForc_prticipation_P, Percnt_Employment_to_populn_P,
  non_sch_qual_PostGrad_Dgre_P, non_sch_qual_Gr_Dip_Gr_Crt_P, non_sch_qual_Bchelr_Degree_P,
  non_sch_qual_Advnd_Dip_Dip_P, non_sch_qual_Cert3a4_Level_P, non_sch_qual_Cert1a2_Level_P, ...`. This is the
  `unemployment_census` source.
- **G46 Labour force status by age**; **G49A/B Highest non-school qualification level by age**:
  `P_PGrad_Deg_Total, P_GradDip_and_GradCert_Total, P_BachDeg_Total, P_AdvDip_and_Dip_Total, P_Cert_III_IV_Total,
  P_Cert_I_II_Total, P_Cert_Levl_nfd_Total, P_Lev_Edu_IDes_Total, P_Lev_Edu_NS_Total, P_Tot_Total` (only people
  with a qualification; use G01 `High_yr_schl_comp_*` and G43 for the rest).
- **G54A-D Industry of employment (ANZSIC06 divisions) by age by sex**, employed 15+ at place of residence:
  `P_Ag_For_Fshg_Tot, P_Mining_Tot, P_Manufact_Tot, P_El_Gas_Wt_Waste_Tot, P_Constru_Tot, P_WhlesaleTde_Tot,
  P_RetTde_Tot, P_Accom_food_Tot, P_Trans_post_wrehsg_Tot, P_Info_media_teleco_Tot, P_Fin_Insur_Tot,
  P_RtnHir_REst_Tot, P_Pro_scien_tec_Tot, P_Admin_supp_Tot, P_Public_admin_sfty_Tot, P_Educ_trng_Tot,
  P_HlthCare_SocAs_Tot, P_Art_recn_Tot` (G54C), `P_Oth_scs_Tot, P_ID_NS_Tot, P_Tot_Tot` (G54D).
- **G56A/B Industry by occupation**; **G60A/B Occupation (ANZSCO major groups) by age**: `P_Tot_Managers,
  P_Tot_Professionals, P_Tot_TechnicTrades_W, P_Tot_CommunPersnlSvc_W, P_Tot_ClericalAdminis_W, P_Tot_Sales_W,
  P_Tot_Mach_oper_drivers, P_Tot_Labourers, P_Tot_Occu_ID_NS, P_Tot_Tot` (G60B). These eight groups map onto
  `citizens.json` workforce figures.
- **G62 Method of travel to work**: `One_method_Train_P, One_method_Bus_P, One_method_Ferry_P,
  One_met_Tram_or_lt_rail_P, One_method_Car_as_driver_P, One_method_Car_as_passenger_P, One_method_Bicycle_P,
  One_method_Walked_only_P, Two_methods_*, Three_meth_*, Worked_home_P, Did_not_go_to_work_P, Tot_P`.
- G22 Australian Defence Force service (`citizens`/military context), G19-G21 long-term health conditions.

Sample rows (GCP LGA):

```
G01: LGA10050 Tot_P_P=56093 Indigenous_P_Tot_P=2126 Birthplace_Elsewhere_P=6990
G02: LGA10050 Median_age_persons=39 Median_tot_prsnl_inc_weekly=779 Median_rent_weekly=270 Median_tot_hhd_inc_weekly=...
G60B: LGA10050 P_Tot_Managers=3066 P_Tot_Professionals=5299 P_Tot_Labourers=2589 P_Tot_Tot=26344
G14: LGA10050 Christianity_Tot_P=26928 Islam_P=328 SB_OSB_NRA_Tot_P=22224 Tot_P=56093
G43 (SUA): 1001 Percent_Unem_loyment_P=4.6 lfs_Tot_LF_P=48391 non_sch_qual_Bchelr_Degree_P=9467
```

Largest SUAs by 2021 `Tot_P_P`: `1031` Sydney 4,830,047; `2011` Melbourne 4,817,843; `3002` Brisbane 2,447,280;
`5009` Perth 2,098,239; `4001` Adelaide 1,368,209.

### WPP (Working Population Profile): jobs at place of work, the QCEW analogue

Counts employed people aged 15+ **where they work** (place of work, POW). Tables: W01 labour force status, W09
**industry of employment by sex at ANZSIC subdivision (2-digit) level**, W10 owner managers, W12 industry by
occupation, W13 occupation (ANZSCO sub-major groups) by sex, W15-W18 occupation by income, W21-W22 travel to work,
W26-W27 Indigenous status. W09 column names are `<division>_<subdivision>_<sex>`, e.g. `AgFF_Agriculture_P`,
`Min_Coal_min_P`, `Min_Oil_gas_extrac_P`, `Min_Metal_ore_min_P`, `Mnf_Food_pdt_mnf_P`,
`Mnf_Petroleum_coal_pdt_mnf_P`, `Mnf_Pri_met_and_met_pr_mnf_P`, `Mnf_Transpt_equip_mnf_P`, `EGWWS_ElecSup_P`,
`TPW_Wh_storage_Svs_P`, `IMT_MotionP_SR_Act_P`, `IMT_Brdcast_ex_Inet_P`, `FinIns_Finance_P`,
`FinIns_Ins_and_super_funds_P`, `ProSTS_CSD_RS_P` (computer system design), `PubAS_PubAdm_P`, `PubAS_Defen_P`
(defence: the Encampment district), `EdTrn_Tertiary_ed_P`, `HC_SA_Hospitals_P`, division totals `<div>_Tot_P`
(`AgFF, Min, Mnf, EGWWS, Const, WST, RetT, AcFd, TPW, IMT, FinIns, RHRE, ProSTS, AdSup, PubAS, EdTrn, HC_SA,
ArtsR, OthSvs`), and the grand total `Tot_P` (also `Tot_M`, `Tot_F`). Look the exact names up in the W09 headers; the subdivisions are the
2-digit ANZSIC06 ones. Defence uniformed personnel ARE included (unlike QCEW). SA2 pack rows include
POW-only codes per SA3 for "no fixed place of work" style areas (`...94`, `...97`, `...99` endings), which are not
in `SA2_2021_AUST.xlsx`; they fall out of an SA2 -> SUA join, which is correct.

Sample: `W09A SA2 101021007 (Braidwood): Min_Tot_P=104, Mnf_Tot_P=58`.

### TSP (Time Series Profile)

2011, 2016 and 2021 Census counts on 2021 boundaries, tables T01-T35 (T01 age by sex: `Tot_persons_C11_P`,
`Tot_persons_C16_P`, `Tot_persons_C21_P`; later tables cover income, education, industry, occupation). Sample:
`T01 LGA10050 Tot_persons_C11_P=47807`.

## Population estimates (`erp/`, ABS Regional population 2024-25, released 31 March 2026, CC BY 4.0)

- `erp_lga2025.csv` (ABS Data API `ERP_LGA2025`, labelled CSV, 13,950 rows): `REGION_TYPE` "LGA2025" (547 LGAs),
  "STE" (9) or "AUS"; `REGION` code; `TIME_PERIOD` 2001..2025 (30 June); `OBS_VALUE` persons. Codes match
  `LGA_CODE_2025` exactly. This is the population and growth source (`GROWTH_START = 2021` like the other
  editions).
  `ERP,...,LGA2025,...,10300,Balranald,A,Annual,2025,,2244,,PSNS,Persons`
- `erp_comp_lga2025.csv` (`ERP_COMP_LGA2025`, 22,320 rows): `POP_COMP` 1 Births, 2 Deaths, 3 Natural Increase,
  4 Internal Arrivals, 5 Internal Departures, 6 Net Internal Migration, 7 Overseas Arrivals, 8 Overseas Departures,
  9 Net Overseas Migration, 10 ERP; years 2022-2025 (year to 30 June).
- `32180DS0002_2024-25.xlsx`: one sheet per state ("Table 1" NSW ... "Table 8"), header rows 4-6, data from row 7:
  `LGA code, LGA name, ERP 2024, ERP 2025, change no., change %, natural increase, net internal migration, net
  overseas migration, area km2, density 2025`. Sample: `10050 Albury 58768 59538 770 1.3 201 335 234 305.6 194.8`.
- `32180DS0003_2001-25.xlsx`: ERP 2001-2025 by SA2 and above (SA3, SA4, GCCSA, state), one sheet per state.
- `32180DS0004_2001-25.xlsx`: ERP 2001-2025; "Table 1" LGA (2025 boundaries), **"Table 2" SUA** (header row 6:
  `SUA code, SUA name, 2001 ... 2025` in columns C..AA), "Table 3" Remoteness Areas, "Table 4" CED, "Table 5" SED.
  `1001 Albury - Wodonga 76451 ... 102435` (2001 ... 2025). This is the city population and growth source.

## Data by Region (`regional/`, ABS, CC BY 4.0)

- `regional_lga2021.csv` (`ABS_REGIONAL_LGA2021`, `format=csv`, `startPeriod=2018`, 943,646 rows, 694 measures):
  `DATAFLOW,MEASURE,REGIONTYPE,LGA_2021,FREQUENCY,TIME_PERIOD,OBS_VALUE,UNIT_MEASURE,UNIT_MULT,OBS_STATUS,OBS_COMMENT`.
  `LGA_2021` is the 2021 code without prefix (547 LGAs). Years 2018-2025, each measure has its own latest year.
- `regional_ste_gccsa.csv` (`ABS_REGIONAL_ASGS2021`, key `.STE+GCCSA+AUS..A`): same layout, `ASGS_2021` code
  (`1`, `1GSYD`, `AUS`).
- `CL_REGIONAL_MEASURE_2026.xml`: SDMX code list, 996 codes; `<structure:Code id="INCOME_2">` with
  `<common:Name xml:lang="en">Personal income:Median employee income ($)</common:Name>`.

Useful measure codes (latest year in the LGA file):

| Code | Meaning | Years |
| --- | --- | --- |
| `INCOME_2` / `INCOME_21` | Median / mean employee income ($, ATO personal income tax data, financial year ending) | 2019-2023 |
| `INCOME_17`, `INCOME_36`, `INCOME_18` | Median / mean / total income excl. government pensions | 2019-2023 |
| `LEED_4`, `LEED_24` | Number of jobs; employee jobs (ABS Jobs in Australia, LEED) | 2018-2023 |
| `LEED_5` ... `LEED_23` | Employee jobs by ANZSIC division (5 agriculture, 6 mining, 7 manufacturing, 8 utilities, 9 construction, 10 wholesale, 11 retail, 12 accommodation and food, 13 transport, 14 information media, 15 finance, 16 rental and real estate, 17 professional, 18 administrative, 19 public administration, 20 education, 21 health, 22 arts and recreation, 23 other services) | 2018-2023 |
| `CABEE_5`, `CABEE_2`, `CABEE_19`..`CABEE_37` | Businesses: total, non-employing, by industry | 2021-2025 |
| `LF_4` | Census unemployment rate (%) | 2021 |
| `EMP_IND_2`..`EMP_IND_22`, `EMP_OCC_2`..`EMP_OCC_10` | Census industry and occupation shares (%) | 2021 |
| `AGRIC_15`, `AGRIC_16`, `AGRIC_17` | Agricultural production gross value ($m): total, crops, livestock | 2021 |
| `AGRIC_3`, `AGRIC_11`, `AGRIC_12`, `AGRIC_20` | Area of holding (ha), meat cattle, sheep, broadacre crops (ha) | 2021 |
| `BUILDING_4`, `BUILDING_10` | Dwelling units approved; value of total building ($m) | 2021-2025 |
| `HOUSES_3` | Median price of established house transfers ($) | 2020-2025 |
| `ERP_23` | Median age, persons | 2020-2025 |
| `LAND` | Land area (ha) | 2021 |
| `SOLAR_7` | Small-scale solar panel installations | 2020-2025 |
| `PROTECTED_AREA_*` | Protected land areas (no., ha, %) | state/GCCSA file only |

Sample (Albury, `10050`): `INCOME_2` 2019 49,465 ... 2023 58,366; `LEED_4` 2018 41,056 ... 2023 51,461;
`CABEE_5` 2021 4,711 ... 2025 5,317.

## Economy and labour

### `state_accounts/` (ABS 5220.0 State Accounts, 2025-26, financial years 1989-90 to 2025-26)

ABS time-series workbooks: sheets `Index`, `Data1` (and `Data2`), `Enquiries`. In `Data1`: row 1 series
description, row 2 unit, row 3 series type, row 10 `Series ID`, data from row 11 with column A the period as an
Excel serial date of the June that ends the financial year (`46174` = June 2026 = 2025-26).

- `5220001_Annual_Gross_State_Product_All_States.xlsx` (Table 1): for each state and Australia,
  `"<State> ;  Gross state product: Chain volume measures ;"` ($ millions), `... Current prices ;`, `... per capita:
  Chain volume measures ;` and `... per capita: Current prices ;` ($), real gross state income, percentage changes.
  Sample 2025-26 chain volume $m: NSW 880,872; Vic. 653,357; Qld 551,828; SA 162,406; WA 462,299; Tas. 45,655;
  NT 36,527; ACT 59,824; Australia 2,852,768.
- `5220002_Annual_NSW.xlsx` ... `5220009_Annual_ACT.xlsx` (Tables 2-9), `5220010_Annual_AUS.xlsx` (Table 10):
  expenditure, income and **industry gross value added** by ANZSIC division:
  `"Mining (B) ;  Industry gross value added: Current prices ;"`, also chain volume measures, contributions to
  growth and percentage changes, for A Agriculture ... S Other services, "Ownership of dwellings", "Total all
  industries"; plus "Total all industries ; Gross state product: Current prices ;".
- `5220012_Annual_Household_NSW.xlsx` ... `5220020_Annual_Household_AUS.xlsx` (Tables 12-20): household income
  account and per capita, current prices.

### `labour/lf_states.csv` (ABS Labour Force, monthly, labelled CSV, 11,360 rows)

Key `M3+M6+M9+M12+M13.3.1599.10+20.AUS+1+2+3+4+5+6+7+8.M`, Jan 2015 to Oct 2026: `MEASURE` M3 employed ('000),
M6 unemployed ('000), M9 labour force ('000), M12 participation rate (%), M13 unemployment rate (%); `SEX` 3
persons; `AGE` 1599 15+; `TSEST` 10 original, 20 seasonally adjusted; `REGION` AUS or state code 1-8 (NT and ACT
have no seasonally adjusted series for some measures). Annual averages of the original series give
`unemployment_by_year`. Oct 2026 SA unemployment rate: Australia 4.86, NSW 4.63, Vic. 5.39, Qld 4.81, SA 4.80, WA
4.47, Tas. 5.35.

### `labour/salm_lga_asgs2025_jun2026.csv` (DEWR Small Area Labour Markets, LGA 2025)

Row 1 a note, row 2 blank, row 3 header: `Data Item, Local Government Area (LGA) (2025 ASGS), LGA Code (2025 ASGS),
Dec-10, Mar-11, ..., Jun-26`. Three data items x 544 LGAs: "Smoothed unemployment rate (%)", "Smoothed unemployment
(persons)", "Smoothed labour force (persons)". Numbers are quoted with thousands separators (`"1,671"`); "-" =
unavailable (LGA too small, or a break in series). Smoothed = four-quarter moving average. All 544 codes are in
`LGA_CODE_2025`; 3 small LGAs (and the non-spatial codes) are absent. City unemployment = labour-force-weighted sum
of the member LGAs is an approximation; prefer Census G43 (SUA) for `unemployment_census` and SALM for the
divisions.

```
Smoothed unemployment (persons),Albury,10050,"1,671","1,469",...
```

### `trade/merch_exp_2025.csv`, `trade/merch_imp_2025.csv` (ABS international merchandise trade)

Monthly, January-December 2025, AUD thousand (`UNIT_MULT` 3). Exports: `COMMODITY_SITC` (TOT and SITC sections
0-9), `COUNTRY_DEST` (ABS 4-letter country codes, e.g. `CHIN`, `JAPN`, `KORS`, `USA`, `INDI`, `TOT`),
`STATE_ORIGIN` (1-8, TOT; label column "State of Origin"). Imports: `COUNTRY_ORIGIN`, `STATE_DEST`. 67,533 and
67,027 rows. Sum the 12 months for calendar 2025; the country label column gives names.

## Resources

- `resources/ga_major_power_stations.geojson` (Geoscience Australia, 430 points, service copyright 2026): fields
  `feature_name, feature_subtype` (Renewable / Non-Renewable), `status` (Operational, ...), `owner,
  primary_fuel_type` (Solar, Wind, Coal, Natural Gas, Hydro, Diesel, Battery, Biomass, ...), `technology_type,
  generation_capacity_mw, number_of_units, locality, state` (NSW...), `latitude, longitude, attribute_source`
  (often AEMO). Covers the NEM, WA and NT grids. Sample: `Gangarri Solar Farm, Solar, Solar Photovoltaic, 120 MW,
  QLD, -26.269, 149.764, Operational`.
- `resources/ga_operating_mines_2025.xlsx` (GA Australian Operating Mines Map 2025, mines as at December 2025):
  sheet "Australian Operating Mines 2025", header row 13, data from row 14: `Name, State, Latitude, Longitude,
  Status, Commodity Group`; 529 mines. Status: 340 "Operating mine", 134 "Care and maintenance", 55 "Developing
  mine" (one spelled "Developing Mine"). Commodity groups: Precious metals - Au, Ag (152), Coal (112), Iron ore (73),
  Base metals - Cu (Zn, Pb, Mo, Ag, Au) (43), Battery/alloy metals - Ni (Co, Cu, PGE, Sc) (27), Base metals - Zn, Pb
  (Cu, Ag) (22), Heavy mineral sands - Ti, Zr (16), High-purity elements - Al, Si (13), Battery/alloy metals - Li, Ta
  (10), Bauxite (9), Fertiliser elements - P,K (9), Manganese, Heavy mineral sands - Ti, Zr, REE, Tin, Tungsten, Rare
  earth elements, Magnesium, Uranium (4), Battery/alloy metals - V (Mo, Ti), Graphite. A few rows have stray empty
  cells after the commodity. The "About" sheet has GA's notes. Sample: `Amrun | QLD | -12.9472 | 141.6806 |
  Operating mine | Bauxite`. No production volumes.
- `resources/wikidata_energy_sites.json` (SPARQL JSON, 9 rows): oil fields, gas fields, LNG terminals with a point;
  bindings `item, name, point` ("Point(lon lat)"), `kind`. Very thin, and petroleum is not in the GA mines file either. Treat oil and gas fields as a gap (see below) and
  show the industry through State Accounts mining GVA and WPP `Min_Oil_gas_extrac_P` jobs.
- Crops: `regional_lga2021.csv` AGRIC_* measures (2021 Agricultural Census by LGA).

## Infrastructure

- `infrastructure/ourairports.csv` (global, public domain): `ident, type, name, latitude_deg, longitude_deg,
  iso_country, iso_region` (AU-NSW, ...), `municipality, scheduled_service, icao_code, iata_code`. 2,795 AU rows
  (16 large, 177 medium airports).
- `infrastructure/bitre_airport_traffic_fy_2025-26.xlsx` and `..._cy_1985-2025.xlsx` (BITRE, RPT services only):
  sheet "Airport Passengers": header row 7 `AIRPORT | Year | Rank | INBOUND | OUTBOUND | TOTAL` for domestic
  (cols E-G), international (H-J), total (K-M); column A is airport+year. Airport names are upper case BITRE names
  (`ADELAIDE`, `ALICE SPRINGS`, `TOTAL AUSTRALIA`); 104 airports in 2025-26. Match to OurAirports by name /
  municipality (no codes in the file). Sample 2025-26: `ADELAIDE rank 5, total 8,776,823 (domestic 7,549,759,
  international 1,227,064)`; Australia 166,127,697. Sheets "Aircraft Movements" and "International Air Freight"
  (tonnes) have the same layout. Avalon is excluded (commercial in confidence).
- `infrastructure/asf-2023-24-*.zip` (BITRE Australian Sea Freight 2023-24, xlsx tables inside folders "Chapter 1",
  "Chapter 2", "Chapter 4", "Chapter 5", "Appendix C"): **no complete per-port list exists in them**; they give the
  top ten ports only. Table 1.4 top ten ports by international freight weight (exports, imports; million tonnes;
  2014-15 to 2023-24: Port Hedland, Port Walcott, Dampier, Newcastle, Hay Point, Gladstone, Abbot Point, Weipa,
  ...); Table 1.3 by value; Table 2.5 top ten coastal-freight ports; Table 4.1 total throughput by state; Table 4.2
  top ten ports by ten-year total throughput (loaded and discharged, 2011-12 onward: Port Hedland, Dampier, Port
  Walcott, Newcastle, Hay Point, Gladstone, Weipa, Abbot Point, Fremantle, Brisbane); Table 5.2 top ten by port
  calls (Melbourne, Port Hedland, Brisbane, Newcastle, Gladstone, Dampier, Sydney, Fremantle, Hay Point, Adelaide);
  Appendix C nominal values. Layout: title in B2, port names in row 3, unit in row 4, years from row 5 in column B.
- `infrastructure/bitre-yearbook-2025-07-shipping.xlsx` (BITRE yearbook 2025, shipping chapter): Table 7.2 vessels
  by major port, 7.4a cargo loaded by selected ports (Port Hedland, Dampier, Newcastle, Hay Point, Gladstone, Port
  Walcott, Weipa, Port Kembla; 1995-96 to 2020-21), 7.4b discharged, 7.6 containers (TEU) at selected ports.
- `infrastructure/wikidata_ports.json` (98 ports with points, some with `unlocode`).
- Natural Earth `ports.json` (global points, filter by BBOX) is the other port position source.

## Military

`military/wikidata_defence_sites.json` (309 items): items in Australia with a point that are operated by the ADF
(Q625657), Army (Q781360), RAN (Q741691) or RAAF (Q823635), or are (subclasses of) military base, air base, naval
base or military facility. Bindings: `item, name, point, types` ("airbase|airport"), `operators`, `inception`,
`dissolved`. It includes historic sites, joint civil airports, colleges and drill halls: keep items whose types
include air base / naval base / barracks / military base (or whose name starts RAAF Base, HMAS, ... Barracks) and
that have no `dissolved`. No personnel figures: use Census G22 / WPP `PubAS_Defen_P` jobs for size, as Canada does
with census counts (`military.json` without `national.personnel`).

## Wonders, parks, universities, disasters

- `parks/capad2024_terrestrial_attributes_{0..4}.json` (DCCEEW CAPAD 2024, data at 30 June 2024; ArcGIS JSON pages
  of 3,000, 14,492 features in all; pages 0-3 carry `exceededTransferLimit: true` because more pages follow, which
  is expected): `features[].attributes` = `PA_ID, PA_PID, NAME, TYPE` (National Park, Nature Reserve, Conservation
  Park, Indigenous Protected Area, ...), `TYPE_ABBR, IUCN, GAZ_AREA, GIS_AREA` (ha), `GAZ_DATE` (epoch ms),
  `STATE, AUTHORITY, GOVERNANCE, EPBC, LONGITUDE, LATITUDE` (centroid), `PA_SYSTEM`. One protected area can have
  several rows (zones, `PA_PID` parts).
- `parks/capad2024_national_parks.geojson`: 1,473 polygons with `TYPE LIKE 'National Park%'` (National Park,
  National Park (Commonwealth), National Park Aboriginal, National Park (Scientific)), generalised to 0.005 degrees;
  properties `PA_ID, PA_PID, NAME, TYPE, IUCN, GIS_AREA` (hectares as in CAPAD), `GAZ_AREA, STATE, AUTHORITY,
  LONGITUDE, LATITUDE`.
- `wonders/wikidata_visitors.json` (37 statements): `item, name, point, types, visitors, year` for Australian items
  with visitors per year (P1174): Uluru-Kata Tjuta (250,000 and 270,000, year missing on some), museums, galleries.
  **No national series of park visits exists** (states publish their own, irregularly); "parks by visitors" can
  rank only the few parks here, so rank national-park wonders by area (CAPAD `GIS_AREA`) with that rule declared.
- `wonders/wikidata_world_heritage.json` (22 rows for 21 properties; Kakadu appears twice, items Q189657 and
  Q65096742): `name, point, whc_id` (e.g. "154" Great Barrier Reef, "166rev" Sydney Opera House, "447"
  Uluru-Kata Tjuta, "1709" Murujuga, inscribed 2025), `inscribed` (date), `criteria` ("(x)|(ix)|(viii)|(vii)"),
  `located_in`. Heard and McDonald Islands and Macquarie Island are off the map. whc.unesco.org refused automated
  requests (Cloudflare), so the list is Wikidata's copy of it.
- `wonders/wikidata_universities.json` (84 items): `name, point, types, inception, ror_id, student_count`
  (sparse). Includes colleges and former institutions; match to HERDC providers by name.
- `wonders/herdc_research_income_1992-2024.xlsx` (Department of Education, released December 2025): sheet
  "1. Summary by Category", header row 3: `HEP Code, Higher Education Provider, Year, State/Territory, Cohort,
  Category 1, Category 2, Category 3, Category 4, Total` (AUD; years 1992-2024; cohorts Go8, ATN, IRU, RUN,
  non-aligned). Sheet "3. Accessible column format" has one row per sub-category. Sample 2024: `2200 Central
  Queensland University, QLD, RUN, total 24,466,898`. Rank research-university wonders by 2024 `Total`.
- `disasters/drfa_activation_history_2026-08-11.csv` (NEMA, 2,475 rows, 378 events): `Location_Name,
  Location_Type` (LGA 2,305 rows, SAL suburb/locality 170), `Location_code` (LGA codes match LGA 2025 except
  `71300` old East Arnhem; SAL codes are 2021 suburbs), `STATE, event_name, agrn` (event id), `cat_A..cat_D` (0/1
  DRFA categories activated), `highest_drfa_category_group, AGDRP, DRA, hazard_type` (Flood 1,180, Storm 645,
  Bushfire 299, Cyclone 259, combinations, Storm surge, Earthquake, Tornado), `disaster_start_date` (2017-09-08 to
  2026-06-29; despite the dataset title, nothing before September 2017). No damage dollars: count activations per
  LGA and per hazard.

## Natural Earth v5.1.2 (`natural_earth/`, public domain)

GeoJSON: `admin_0_countries.json` (258 countries; `ADM0_A3` AUS, PNG, IDN, TLS, NZL, SLB present), `lakes.json`,
`lakes_australia.json` (84, the 1:10m Australia supplement: mostly salt lakes such as Lake Callabonna, Lake Blanche,
Lake Austin; `name, featurecla`; Lake Eyre and Lake Torrens are in the global `lakes.json`), `rivers_lake_centerlines.json`, `rivers_australia.json` (339 supplement river lines, e.g. Murray,
Murrumbidgee, Barcoo, Ashburton; `name, strokeweig, scalerank`), `reefs.json` (1,043 polygons incl. the Great Barrier Reef),
`populated_places.json` (7,342, 224 in Australia; `NAME, ADM0_A3, ADM1NAME, POP_MAX, LATITUDE, LONGITUDE, SCALERANK`), `ports.json`,
`airports.json` (`iata_code, name, type`), `geography_regions_polys.json` / `_points.json` (named deserts, ranges,
basins worldwide; Australian ones include the Simpson, Tanami, Gibson and Strzelecki deserts). Shapefiles `ne_roads.shp/.dbf` and
`ne_railroads.shp/.dbf` (global, read as Malaysia's `malaysia_layers.py` does; filter to BBOX).

## Gaps and things not fetched

- **Per-port throughput for every port**: no national per-port table was found. Ports Australia's trade
  statistics page is gone (404) and its "State of Trade 2024" PDF has only aggregates (checked, not kept). BITRE
  gives the top ten ports (by weight, value, throughput, calls) plus selected ports in the yearbook. Phase B: rate
  the top ten by BITRE throughput and the rest as minor ports from Wikidata / Natural Earth positions, with null
  throughput. Second-round candidates (local fetch): state port authority annual reports (Qld TMR trade statistics
  page, WA DoT port handbook), Port of Melbourne, NSW Ports.
- **National park visitor numbers**: not published nationally; only the 37 Wikidata statements above.
- **Oil and gas fields / LNG**: Wikidata has 9; GA's mines file excludes petroleum. Second-round candidate: GA
  "Australian Energy Resources" / NOPTA field lists, or the Australian Petroleum Statistics.
- **Defence personnel by base**: not published; census counts only.
- **Open Electricity / AEMO generator list**: not fetched (the GA layer already has fuel and capacity for every
  major station, with AEMO as its attribute source).
- **BOM climate normals**: not attempted (not needed by any current data file).
- **ICA catastrophe list / dollar losses**: not fetched; DRFA activations are counts.
- **Census 2021 GCP by SA2**: not fetched (42 MB) because cities come from the SUA pack directly; the WPP SA2 pack
  is here for place-of-work industry.
- **ERP by age by LGA** (`ABS_ANNUAL_ERP_LGA2025`): not fetched; Census G01/G04 give age.
