# Sri Lanka edition: raw inputs (Phase A)

Everything the Sri Lanka (`lk`) build may read lives in `data/raw/srilanka/` (111 declared files, 580 MB, plus 29
derived files in `extracted/`, 11 MB), fetched on 2026-11-28 by

```sh
uv run --group build python -m pipeline.srilanka_inputs            # download what is missing, then verify
uv run --group build python -m pipeline.srilanka_inputs --verify   # only check the cached files
uv run --group build python -m pipeline.srilanka_extract           # PDF / XML / parquet -> extracted/*.csv (offline, ~20 s)
```

`pipeline/srilanka_inputs.py` declares each input with Malaysia's `source(...)` pattern (`INPUTS[key] = (info,
{file: url})`), so a Phase B module can `from .srilanka_inputs import INPUTS, SOURCE_ID, BBOX` to build
`sources.json` exactly as `pipeline/malaysia.py` `record_provenance()` does. `manifest.json` in the raw folder
gives each file's URL, sha256, size and retrieval time. Query APIs (Wikidata SPARQL, ArcGIS REST, OPeNDAP, ERDDAP,
the World Bank API, the Esri ImageServer) carry their whole query in the URL. With `core.fetch.OFFLINE = True`
nothing is downloaded: every file below is cached. `pipeline/srilanka_extract.py` needs only the cached files and
the `build` group (it added `pdfplumber==0.11.11` to that group); its outputs are part of the raw folder, so Phase
B can read `extracted/*.csv` directly without re-running it.

This page is the only description of the data a Phase B agent has. Paths are relative to `data/raw/srilanka/`.

Reading notes:

- **Fetching**: `statistics.gov.lk` answers a missing path with HTTP 200 and a ~28-byte HTML page ("page not
  found"), and several `.gov.lk` hosts refuse urllib's default agent, so every `.gov.lk` / `.lk` file is fetched with
  a browser User-Agent (`HEADERS` in the module) and `verify()` checks content, not status: no HTML, zips and xlsx
  open, `.xls` has the OLE2 signature, PDFs start with `%PDF` and end with `%%EOF`, JSON parses with no `error`
  and no ArcGIS `exceededTransferLimit`, every Wikidata result is non-empty. All 111 files pass.
- **xlsx**: there is no openpyxl in the `build` group. `srilanka_extract.read_xlsx(path)` reads sheets with the
  standard library (yields `(sheet name, [row dicts keyed by column letter])`); reuse it, or add a pinned openpyxl.
- **xls** (`census2024/HH_DS.xls`, `OHU_DS.xls`) are BIFF8 workbooks: they need `xlrd` (not in the group; add a
  pinned one from PyPI if used).
- **DCS tables are trilingual** (Sinhala, Tamil, English). In the Excel files a name cell holds three lines with the
  English last (`"කොළඹ\nகொழும்பு\nColombo"`): take `cell.split("\n")[-1]`. In the Abstract PDFs the Tamil is in a
  legacy (Bamini) font and extracts as Latin gibberish (`nfhOk;G` for Colombo); the extractors match English names
  only.
- **District names** in sources differ from COD-AB spellings: `Nuwara-eliya`/`NuwaraEliya` = Nuwara Eliya,
  `Moneragala` = Monaragala, `Rathnapura` = Ratnapura, `Vavunia` = Vavuniya. `srilanka_extract.district_pcode(name)`
  resolves all of them. Every extracted district row already carries its P-code.
- **Null, never zero**: `..`, `-` and blank cells in a publication are empty in the CSVs (not published, nil or not
  applicable as the source says). Do not fill them with 0.
- **Licences**: DCS, CBSL, SLTDA, SLPA, UGC and CEB publications carry no open licence; they are public government
  statistics, used with credit (say so in `sources.json`). COD-AB and COD-PS are CC BY-IGO, Esri land cover CC BY
  4.0, OSM ODbL 1.0, Wikidata CC0, Natural Earth / ETOPO / OurAirports / USGS public domain, WRI CC BY 4.0, UNESCO
  CC BY-SA 3.0 IGO, World Bank CC BY 4.0. **WDPA** (`parks/wdpa_lka.geojson`) is under the WDPA terms
  (non-commercial, attribution, no redistribution of the raw data without permission): derive only what the map
  needs (park polygons simplified onto hexes) and credit "UNEP-WCMC and IUCN, Protected Planet".

## Codes and joins

OCHA COD-AB v03 P-codes are the spine. Every table is joined to them:

| Level | Code | Count | Example |
| --- | --- | --- | --- |
| country | `LK` | 1 | `LK` Sri Lanka |
| province (adm1) | `LK1`..`LK9` | 9 | `LK1` Western, `LK2` Central, `LK3` Southern, `LK4` Northern, `LK5` Eastern, `LK6` North Western, `LK7` North Central, `LK8` Uva, `LK9` Sabaragamuwa |
| district (adm2) | `LK11`..`LK92` (province digit + district digit) | 25 | `LK11` Colombo, `LK12` Gampaha, `LK13` Kalutara, `LK21` Kandy, `LK23` Nuwara Eliya, `LK41` Jaffna, `LK52` Ampara, `LK82` Monaragala, `LK92` Kegalle |
| DS division (adm3) | `LK` + 4 digits (district + DS) | 339 | `LK1103` Colombo, `LK1106` Kolonnawa, `LK2130` Gangawata Korale |
| GN division (adm4) | `LK` + 7 digits | 14,043 | `LK1103005` Sammanthranapura |

- **DS divisions by name**: the census 2024 DS workbooks (A5, A6, A7, HousingA A9-A16) have **no codes**, only
  names. `extracted/ds_crosswalk.csv` pairs the 340 census DS rows with the 339 COD-AB polygons (matched within each
  district: 274 exact, 62 spelling variants by string ratio, all checked by eye, 3 overrides, 1 merge). The merge:
  the census splits Kalmunai into `Kalmunai` and `Kalmunai North Sub`; COD-AB has one Kalmunai polygon (`LK5221`),
  which takes both. Join any census DS table by `(adm2_pcode, census2024_name)`.
- **DCS numeric codes**: the single-year-of-age and GN-level census workbooks carry DCS codes (District Code `11`,
  DSD Code `03`, GND Code `5`). For 327 of 340 DS divisions `"LK" + district + DS (2 digits)` equals the COD-AB
  P-code, but **13 differ** (Nuwara Eliya's Kothmale West, Mathurata, Walapane, Nildandahinna, Thalawakele, Norwood;
  Galle's Wanduramba, Madampagama, Rathgama; Batticaloa's Eravur Pattu and Eravur Town; Kalmunai; Ratnapura's
  Kalthota). `ds_crosswalk.csv` column `dcs2024_code` (4 digits, e.g. `1103`, `2302`) gives the right DCS code for
  each P-code: join GN-level rows by `District Code * 100 + DSD Code` to it. Never build P-codes from DCS codes.
- **DesInventar** has its own codes (`lka001` province, `lka001001` district, `lka001001003` DS);
  `extracted/desinventar_geography.csv` maps them to P-codes (see Disasters).
- **Provinces in sources** are names (`Western` ... `Sabaragamuwa`, sometimes `North-Western`); extracted rows carry
  `adm1_pcode`.

## Choices: divisions, cities, regions

- **Regions = the 9 provinces** (`LK1`..`LK9`).
- **Divisions = DS divisions** (339 COD-AB polygons). Reasons: the 2024 census publishes population, age, sex,
  ethnicity, religion, housing and amenities for every DS division (Excel, final results), and DesInventar records
  disasters at DS level; 339 units on ~2,500 land hexes of 3 km gives about 7 hexes per division (median DS area
  136 km2; Colombo district's DS divisions are 8-146 km2, so 1-19 hexes each). The cost: income, poverty, labour and GDP exist only by district or
  province, so DS divisions take those from their district (say so in the UI). Districts (25) stay available as an
  aggregation level.
- **Cities = municipal councils (MC) and urban councils (UC)**, the local authorities that are legally urban. The
  2012 census population of each council is in `extracted/abstract_2_4_council_population_2012.csv` (23 MCs + 41
  UCs = 64 councils, named and placed in their district). The 2023 list (Table 15.1) has 24 MCs (Polonnaruwa became an MC since
  2012) with area, voters and staff (`abstract_15_councils_2023.csv`); UCs in 2023 are given only as counts per
  district. The 2024 census gives MC/UC/PS population only as a split per GN division
  (`census2024/GN_population_by_local_government_area.xlsx`, no council names). Summing its MC and UC columns per DS
  division gives each DS's municipal and urban population in 2024; a council is the sum over the DS divisions it
  covers. A council can span DS divisions and a DS can hold an MC part and a UC part, so attribute each DS's MC/UC
  population to the council of the same district that the 2012 table and the 15.1 list name, nearest by position.
  Examples from the file: DS Colombo 292,089 + Thimbirigasyaya 217,118 are all MC (Colombo MC); Dehiwala 93,815 +
  Ratmalana 88,063 (Dehiwala-Mount Lavinia MC); Kandy Four Gravets & Gangawata Korale has MC 89,360 and the
  neighbouring Pathadumbara MC 3,373 and UC 8,324 (Wattegama UC). The 2024 file also has MC population in DS
  divisions whose council was a UC in the 2012 and 2023 tables (Kalutara 69,214, Vavuniya 28,681, Puttalam 51,321,
  Trincomalee Town and Gravets 51,774): councils upgraded to MC after 2023, so take the council type from the 2024
  file and the names from 2.4/15.1. Place each council at the OSM `place=city/town` point of the same name
  (`osm/hotosm_lka_populated_places_osm_geojson.zip`) or the Wikidata city point.
- **Colombo metro**: treat the contiguous councils of the Colombo conurbation as one metro city, named Colombo.
  Core members (Table 2.4 names): Colombo MC, Dehiwala-Mt. Laviniya MC, Sri Jayawar. Kotte MC, Moratuwa MC,
  Kaduwela MC, Kolonnawa UC, Maharagama UC, Kesbewa UC, Boralasgamuwa UC (Colombo district); optional northern
  members: Negambo (Negombo) MC, Peliyagoda UC, Wattala Mabola UC, Ja-Ela UC, Katunayaka Seeduwa UC (Gampaha). Sum
  member populations; list members in City View. Declare the member list as a rule in `docs/SRILANKA.md`.
- **Spellings**: use the DCS spelling of a place in labels (census 2024 English names), COD-AB names for polygons.

## Map window, relief and land cover

`BBOX = (78.4, 5.2, 82.6, 10.6)` (west, south, east, north, degrees): Sri Lanka (79.5-81.9 E, 5.9-9.85 N) with
60-80 km of sea and the tip of southern India (Rameswaram, Point Calimere) around it.

### `relief15s.ascii` (ETOPO 2022, 15 arc-seconds, NOAA NCEI, public domain)

OPeNDAP ASCII of tile N15E075, cut to BBOX by index: `z[lat = 1296][lon = 1008]`, metres (negative = depth). After
the DDS header, data lines look like `[0], -3682.0, -3679.0, ...` (one line per latitude row, south to north, 1,008
values), then `z.lat[1296]` (5.2020833 ... 10.5979167) and `z.lon[1008]` (78.4020833 ... 82.5979167): cell centres
at `(i + 0.5) / 240` degrees. Use this for elevation (~460 m cells, ~40 per 3 km hex).

### `relief.csv` (ETOPO1 via ERDDAP, public domain)

Malaysia's exact shape (two header lines, `latitude,longitude,altitude`, 82,225 rows at 1 arc-minute), a fallback
if the 15 s parse is not wanted. Read as `pipeline/malaysia.py` `sample_elevation` does.

### `landcover.png` (Esri / Impact Observatory Sentinel-2 10 m LULC 2025, CC BY 4.0)

3111 x 4000 RGB, plate carree over BBOX (~150 m pixels): column = `(lon - 78.4) * 3111 / 4.2`, row =
`(10.6 - lat) * 4000 / 5.4`. Colours seen: `(0,0,0)` no data/sea (7.7 M px), `(53,130,33)` trees (1.6 M),
`(26,91,171)` water (1.2 M), `(255,219,92)` crops (0.9 M), `(237,2,42)` built area (0.5 M), `(239,207,168)`
rangeland (0.45 M), `(135,209,158)` flooded vegetation, `(237,233,228)` bare ground, `(200,200,200)` clouds (443
px, treat as no data), `(242,250,255)` snow (2 px, noise). Malaysia's `PALETTE` covers these. Tea, rubber and
coconut estates are mostly "trees" here: use `abstract_5_2` for plantation districts.

## Boundaries and population (OCHA, CC BY-IGO)

- `cod_ab/lka_admin_boundaries.geojson.zip` (133 MB zip): `lka_admin0..4.geojson`, `lka_adminlines.geojson`,
  `lka_adminpoints.geojson` (WGS84, full resolution; admin4 alone is 312 MB unzipped, so read admin1-3 only and
  simplify to ~100 m). Properties: `adm{n}_name` (English), `adm{n}_name1` (Sinhala), `adm{n}_name2` (Tamil),
  `adm{n}_pcode`, parent names and P-codes, `area_sqkm`, `center_lat`, `center_lon`, `valid_on` (2022), `version`
  v03.
- `cod_ab/lka_admin_boundaries.xlsx`: the same attribute tables, sheets `lka_admin0` .. `lka_admin4`,
  `lka_adminlines`, `lka_adminpoints` (header row 1). Sample admin3: `Colombo | LK1103 | Colombo | LK11 | Western |
  LK1 | area_sqkm 24.54 | 6.947, 79.865`.
- `cod_ps/lka_admpop_adm1_2023.csv`, `lka_admpop_adm2_2023.csv` (UNFPA projections for 2023, based on 2012):
  `year, ISO3, ADM0_EN, ADM0_PCODE, ADM1_EN, ADM1_PCODE, ADM2_NAME, ADM2_PCODE, F_TL, M_TL, T_TL, F_00_04 ..
  T_80Plus`. `lka_admpop_2022_v2.xlsx` carries DS divisions too. A fallback only: the 2024 census supersedes them.

## Census of Population and Housing 2024 (`census2024/`, DCS, final results)

National total 21,781,800 persons (A5). All Excel tables have a title in three languages in the first rows, a
two-row header, a national row (`Sri Lanka`), then district header rows (`X District`) each followed by its DS rows
(DS workbooks) or district rows only (district workbooks). Blank spacer rows sit between blocks.

| File | Level | Columns (English header) |
| --- | --- | --- |
| `PopulationA_A1.xlsx` | district | persons; male, female; age < 15, 15-59, 60-64, 65+ (by sex too) |
| `PopulationA_A2.xlsx` | district | ethnic group: Sinhalese, Sri Lanka Tamil, Indian Tamil/Malaiyaga Thamilar, Sri Lanka Moor/Muslim, Burgher, Malay, Sri Lanka Chetty, Bharatha, Veddhas, Other |
| `PopulationA_A3.xlsx` | district | religion: Buddhist, Hindu, Islam, Roman Catholic, Other Christian, Other |
| `PopulationA_A4.xlsx` | district | migrants by main reason (marriage, employment, education, accompanying family, returning, development project, resettled, disaster, other) |
| `PopulationA_A5.xlsx` | DS (B name, C persons, D male, E female, F < 15, G 15-59, H 60-64, I 65+) | as A1 |
| `PopulationA_A6.xlsx` | DS | ethnic groups as A2 (C total, D..M groups) |
| `PopulationA_A7.xlsx` | DS | religions as A3 |
| `HousingA_A1..A8.xlsx` | district | A1 housing units by structure (single house 1/2/3+ storeys, attached house by floor), A2 wall, A3 roof, A4 floor material, A5 drinking water source, A6 cooking fuel, A7 lighting, A8 toilet |
| `HousingA_A9..A16.xlsx` | DS | the same eight topics by DS (A9 structure, A10 wall, A11 roof, A12 floor, A13 cooking fuel, A14 drinking water, A15 lighting: electricity from grid, kerosene, solar..., A16 toilet) |
| `Population_Tables.xlsx`, `Housing_Tables.xlsx` | | the A tables again, one sheet each (A1..A7, A1..A16) |
| `single_year_age_by_district_ds_sex.xlsx` | DS, with codes | A District Code, B District Name, C DS Division Code (blank + "Total" on district rows), D DS name, then for "All ages", "Under 1", 1 .. 94, "95 & over": Both Sexes, Male, Female (3 columns each) |
| `HH_DS.xls`, `OHU_DS.xls` | DS (BIFF .xls) | households and occupied housing units by DS with amenities |
| `GN_population_by_local_government_area.xlsx` | GN, with codes | A District Code, B District Name, C DSD Code, D DSD Name, E GND Code, F GND Name; G Total, H Municipal Council, I Urban Council, J Pradeshiya Sabha (persons living in each type of local authority). District and DS subtotal rows have blank GND columns |
| `GN_population_by_sector.xlsx` | GN, with codes | same keys; G Total, H Urban, I Rural, J Estate (2012 "Estate" sector; see the sheet's notes) |
| `CPH2024_Final_Eng.pdf` | report, 266 pp | analytical tables, e.g. Table 7.7 education attainment (age 25+) by district 2012 and 2024, 7.8-7.9 language literacy, 9.x marital status; not extracted |

Samples: A5 `Colombo District 2375415 1154799 1220616 392721 1525340 136268 321086`, DS `Kolonnawa 214070 104663
109407 40660 137846 11591 23973`. GN by LGA: `11 Colombo 3 Colombo 5 Sammanthranapura 7640 7640 0 0`; national
`21781800 | MC 2574112 | UC 1245091 | PS 17962597`. GN by sector national `Urban 3819203, Rural 17096918, Estate
865679`.

**Ethnicity and religion** (A2, A3, A6, A7) follow Malaysia's five rules: context only, neutral colour scale, fixed
0-100% domain, no "largest group" lens, nothing else reads them.

### `extracted/ds_crosswalk.csv` (340 rows)

`adm2_pcode, district, adm1_pcode, adm3_pcode, cod_ab_name, census2024_name, method, score, dcs2024_code`.
`method` is `exact` (274), `fuzzy` (62, string ratio within the district, score 0.61-1.0, every pair read and
correct: e.g. `Mathugama`/`Matugama`, `Kamburupitiya`/`Kaburupitiya`, `Island North (Kayts)`/`Islands North
(Kayts)`, `Laggala-Pallegama`/`Laggala`), `override` (3: `Kandy Four Gravets & Gangawata Korale` -> `LK2130`
Gangawata Korale, `Trincomalee Town and Gravets` -> `LK5315` Town & Gravets, `Koralai Pattu (Valachchenai)` ->
`LK5109` Koralai Pattu) or `merged (shares this COD-AB polygon)` (1: Kalmunai North Sub -> `LK5221`). Every COD-AB
polygon has exactly one census row except `LK5221` (two).

```
LK11,Colombo,LK1,LK1103,Colombo,Colombo,exact,1.0,1103
LK23,Nuwara Eliya,LK2,LK2321,Kothmale West,Kothmale West,exact,1.0,2302
```

### `extracted/census2024_ds_population.csv` (339 rows, one per COD-AB DS polygon)

`adm3_pcode, census2024_name, adm2_pcode, district, adm1_pcode, persons, male, female, age_0_14, age_15_59,
age_60_64, age_65_plus` from Table A5 (Kalmunai rows summed into `LK5221`, name `Kalmunai + Kalmunai North Sub`).
Checked: each row's persons = male + female = sum of age bands; the rows add up to the national 21,781,800.
`LK1103,Colombo,LK11,Colombo,LK1,292089,145398,146691,60723,185998,15570,29798`.

## Population over time

- `population/midyear_district_sex_2014-2024.pdf` (3 pages: 2014-2017, 2018-2021, 2022-2024; 2018 onward
  provisional; based on the 2012 census) and `population/midyear_district_sex_2025-2026.pdf` (provisional, based
  on the 2024 census), Registrar General's Department via DCS, thousands.
- **`extracted/midyear_population_district.csv`** (338 rows = 13 years x 26): `pcode` (`LK` or `LK11`..),
  `name, adm1_pcode, year, total_thousands, male_thousands, female_thousands, provisional` (True for starred
  years), `census_base` (2012 or 2024). The 2025-26 page prints stray space glyphs inside numbers; the extractor
  drops them. Each year's districts add up to the national row within 6 thousand (rounding). Note the break: 2024
  (2012 base) is 21,916 thousand, 2025 (2024 base) 21,756 thousand: the series is rebased, not a fall of 160,000.
  Use 2025 or the census itself for "now"; use growth only within one base.
- `abstract/2.7_ds_population_2012.pdf` (6 pp, census 2012 by DS and sex) and `abstract/1.2_land_area_ds.pdf` (7
  pp, land area km2 by province, district and DS): text PDFs, **not extracted** (rows are `Sinhala Tamil(Bamini)
  English-name n n n`; the same `district_rows`-style regex plus `match_names` against COD-AB names would do it).
  Sample 2.7: `Colombo District 2,324,349 1,140,472 1,183,877`, `Kolonnawa 191,687 94,125 97,562`; 1.2: `Colombo
  District 699`, `Kolonnawa 28`.

## Economy, labour, income

### `economy/` (Central Bank of Sri Lanka)

- `PGDP_current_market_price_20250205.xlsx`, sheet `PGDP` (43 rows): row 3 = province names `B` Western .. `J`
  Sabaragamuwa, `K` Sri Lanka; then blocks per year `2019`, `2020`, `2021`, `2022 (b)`, `2023 (b)`, `2024 (c)`
  ((b) revised, (c) provisional), each with rows `Agriculture`, `Industry`, `Services`, `Gross Domestic Product
  (GDP), at Current Market Prices (d)`; Rs. million, base year 2015. Note (d): the three sectors do not add to GDP
  (taxes less subsidies are not allocated). Sample 2019 Western: Agriculture 123,519, Industry 2,114,857, Services
  3,941,749, GDP 6,703,457; Sri Lanka GDP 15,910,976. **Gold = provincial GDP 2024**; a district or DS gets a share
  of its province's GDP by population (state the rule).
- `pgdp_2024_press_release.pdf` (2 pp, 22 Dec 2025): 2024 shares and growth by province (text).
- `GDP_by_Industrial_Origin_current_20260921.xlsx`, sheet `GDP Current` (317 rows): column A = economic activity
  (about 50 activities under Agriculture, Forestry and Fishing / Industries / Services, e.g. `Growing of Tea (Green
  leaves)`, `Mining and quarrying`, `Manufacture of textiles, wearing apparel...`, `Telecommunication`), columns B..
  = quarters and annual totals 2020 Q1 .. 2026 Q2 (header row 3, e.g. `2024 Annual (b)(c)`, `2025 Annual (c)`); Rs.
  million. National only: use it for the national industry mix and for naming district specialisations.

### `worldbank/*.json` (World Bank API, CC BY 4.0)

`NY.GDP.MKTP.CN` (GDP, current LKR), `NY.GDP.MKTP.CD` (current USD), `SP.POP.TOTL`, `SL.UEM.TOTL.ZS`
(ILO-modelled unemployment). Standard API JSON: `[meta, [{"date": "2025", "value": 21756000, ...}, ...]]`, newest
first, last updated 2026-11-11.

### Labour Force Survey 2025 (`labour/LFS2025.pdf`, DCS; `LFS2024.pdf` kept for 2024 comparisons)

PDF page = printed page + 20. The report warns that district figures have high coefficients of variation.
Extracted:

- **`lfs2025_t4_2_industry_share_district.csv`** (Table 4.2, p37): `adm2_pcode, district, adm1_pcode, total_pct,
  agriculture_pct, industry_pct, services_pct` (+ national row `LK`). Shares checked to add to 100 (+-0.25).
- **`lfs2025_t5_3_unemployment_district.csv`** (Table 5.3, p44): `unemployment_rate_pct` per district; national
  3.9.
- **`lfs2025_t5_6_province_status.csv`** (Table 5.6, p47): `unemployment_rate_pct, employed_total_pct,
  paid_employee_pct, employer_pct, own_account_worker_pct, contributing_family_worker_pct` per province.
- **`lfs2025_t13_employment_district.csv`** (Tables 13, 13A, 13B, p95-96, 78 rows): `sex` (both, male, female),
  `employed, agriculture, industry, services` (persons). Checked: districts add to the national row (+-25) and each
  district's three sectors add to its total (+-3). Total employed 8,079,040. **Citizens = employed persons.**
- **`lfs2025_t14_occupation_province.csv`** (Table 14, p97, long): `adm1_pcode, province, code, group, employed`;
  ISCO-08 major groups `1` Managers .. `9` Elementary, `0` Armed forces and unidentified. Rows and columns checked
  against the printed totals.
- **`lfs2025_t15_industry_province.csv`** (Table 15, p98, long): ISIC Rev. 4 groups as printed: `1` A Agriculture,
  `2` B Mining, `3` C Manufacturing, `6` D+E+F (construction with utilities), `7` G Trade, `8` H Transport, `9` I
  Accommodation and food, `10` J ICT, `11` K Finance, `13` M Professional, `14` N Administrative, `15` O Public
  administration and defence, `16` P Education, `17` Q Health, `19` S Other services, `20` T Households,
  `other` = L + R + U. Checked against the printed totals. **Districts (map specialisations)**: industry detail
  exists only by province; districts have the three sectors.

### `income/HIES2019_final_results.pdf` (DCS, HIES 2019)

**`extracted/hies2019_t01_household_income.csv`** (Table 01, p3, 38 rows): `pcode, name, level` (country, sector,
province, district), `mean_income_rs, ci95_low_rs, ci95_high_rs, cv_pct, median_income_rs` (monthly household
income, Rs., 2019). Sectors have an empty `pcode` (Urban, Rural, Estate).

### Poverty: `abstract/4.6_poverty_headcount_district.pdf`, `abstract/4.7_poor_households_district.pdf`

**`extracted/abstract_4_6_poverty_headcount_district.csv`** (175 rows = 25 districts x 7 surveys): `adm2_pcode,
district, adm1_pcode, survey` (`1995-96, 2002, 2006-07, 2009-10, 2012-13, 2016, 2019`), `poverty_headcount_pct`.
Surveys before 2012-13 exclude the Northern and Eastern provinces (null). 2019 uses the 2012/13 poverty line
adjusted by the NCPI. Table 4.7 (share of poor households) is downloaded, not extracted (same layout).

## Agriculture (DCS)

- **`extracted/abstract_5_2_tea_rubber_coconut_district.csv`** (Abstract 2025 Table 5.2): `tea_ha_2002,
  tea_ha_2014, rubber_ha_2002, rubber_ha_2014, coconut_ha_2002, coconut_ha_2014` per district (Census of
  Agriculture 2002, Economic Census 2013/14 printed as 2014; hectares; `..` null). Plantation districts: tea
  Nuwara Eliya 55,344 ha, Ratnapura 46,084, Badulla 38,937 (2014).
- **`extracted/abstract_5_4_paddy_extent_district.csv`** (Table 5.4, 8 pages, 208 rows): `pcode` (`LK` or
  district), `season` (Maha/Yala), `year` (`2020/2021` .. `2023/2024` for Maha, `2021`..`2024` for Yala), sown and
  harvested hectares by irrigation scheme (major, minor, rainfed, total). Every column checked against the national
  row (+-3).
- **`extracted/abstract_5_20_paddy_production_district.csv`** (Table 5.20, 104 rows): `production_thousand_t,
  avg_yield_kg_per_net_ha` for Maha 2022/2023, Yala 2023, Maha 2023/2024, Yala 2024. Jaffna has no Yala
  cultivation (null). Checked against the national row (+-6).
- `agriculture/paddy_yala_2025.pdf`, `paddy_maha_2025_2026.pdf`: the two latest seasons by district (1 page each,
  text), not extracted.

## Local authorities (cities)

- **`extracted/abstract_2_4_council_population_2012.csv`** (Abstract 2024 Table 2.4, 64 rows): `adm2_pcode,
  district, adm1_pcode, council` (English name as printed, e.g. `Dehiwala-Mt. Laviniya`, `Sri Jayawar. Kotte`,
  `Negambo`, `Kanttankudy`), `type` (MC/UC), `population_2012, male, female`. Checked: male + female = total for
  every council, and each district's councils add up to its printed district subtotal.
- **`extracted/abstract_15_councils_2023.csv`** (Tables 15.1 and 15.2, 2023 provisional, 43 rows): 24 `MC` rows,
  one per municipal council (`name, adm2_pcode`, `area_km2, registered_voters` (estimated), `members`, employees
  by class and total), and 19 `UC` rows that are **district sums** of urban councils (`number_of_councils`, area,
  voters, ...). 41 UCs in all. Columns checked against the printed totals (area +-1 km2 for rounding).

## Infrastructure

- `ourairports.csv` (OurAirports, public domain): 38 `iso_country = LK` rows (32 with an IATA code), positions and
  types. `wikidata/airport_passengers.json` has `pax` statements for Bandaranaike (CMB) and Mattala (HRI) only, and
  most of them are **monthly** figures with a `date` qualifier: aggregate by year with care. The AASL annual report
  (airport list, traffic) could not be fetched (incomplete TLS certificate chain for Python): see Gaps.
- **`extracted/slpa2024_port_statistics.csv`** (SLPA Annual Report 2024, p10-12, 110 rows, long): `measure`
  (`ship_arrivals`, `container_throughput`, `cargo_all_ports`, `cargo_discharged_colombo_slpa`,
  `cargo_loaded_colombo_slpa`, `cargo_handled_colombo_slpa`, `cargo_handled_trincomalee`, `cargo_handled_galle`,
  `cargo_handled_hambantota`, `employees`), `terminal` (for container throughput: SLPA terminals JCT+ECT, SAGT, CICT,
  Port of Colombo), `item` (port or Imports/Exports/Transshipment/Re-stowing/Total, Containerized/Break Bulk/...),
  `unit` (vessels, TEU, thousand or million tonnes, persons), `year` (2023, 2024), `value`. Ports: Colombo (3,968
  ship arrivals 2024, 7,792,069 TEU), Hambantota (472 arrivals, 3,032 thousand t), Trincomalee (116, 2,613 thousand
  t), Galle (6), and "KKS, Myliddy, PP & Karainagar" (43).
- `power/CEB_sales_generation_data_book_2024.pdf` (CEB, 115 pp) -> **`extracted/ceb2024_power_stations.csv`** (385
  rows): `type` (`CEB hydro` 23 rows, `CEB wind` 1, `CEB thermal oil` 13, `CEB coal` 2, `Private mini hydro` 217,
  `Private wind` 19, `Private solar` 93, `Private dendro` 8, `Private biomass` 6, `Private municipal waste` 1,
  `Private thermal` 2), `station` (as printed; CEB rows are units or stages, e.g. `Victoria power station - Unit 1
  (1x70)`), `ceb_code` (LAX, VIC, KOT, KPS (GT 7), LVPP...), `capacity_mw`, `commissioned` (year, or month and year
  for private plants), `owner`. Every type's rows add up to the book's printed total (CEB hydro 1,533.4 MW, thermal
  801, coal 900; private mini hydro 432.051, wind 163.45, solar 169.86, dendro 26.99, biomass 25.83, waste 10,
  thermal 482). No coordinates: place stations by name via `wri_plants.csv` (48 LKA plants with lat/lon, capacity
  as of 2019) and `wikidata/power_stations.json` (63 items, P2109 capacity), else OSM. Group CEB units into
  stations by `ceb_code` (e.g. the two Victoria rows = 210 MW).
- `wri_plants.csv` (WRI GPPD v1.3.0): filter `country = LKA`; `name, capacity_mw, latitude, longitude,
  primary_fuel` (Hydro, Oil, Coal, Wind, Solar, Biomass), `commissioning_year, owner`.

## Resources (minerals)

- **`extracted/usgs2024_mineral_production.csv`** (USGS Minerals Yearbook 2024, production table p5, 95 rows):
  `commodity, unit` (metric tons, or carats when the name says so), `year` (2020-2024), `quantity, estimated`
  (the "e" mark). Commodities: cement, feldspar, gemstones (alexandrite, pathmaraga, ruby, sapphire, chrysoberyl,
  other), graphite (3,122 t in 2024), kaolin, secondary lead, mica, phosphate rock (54,793 t) and its P2O5 content,
  steel products, quartzite, ilmenite and leucoxene, rutile, zircon. Superscript footnote digits were removed by
  font size (the chrysoberyl rows print `30,0771` = 30,077 + note 1).
- **`extracted/usgs2024_mineral_facilities.csv`** (facilities table p6-8, 53 rows): `commodity` (with its group:
  `Clays: Ball clay`, `Titanium: Concentrates, ilmenite`, `Stone, sand, and gravel: ...`), `company` (owners in
  brackets), `facility` (`Bogala Mine`, `Quarry in Eppawala`, `Mine in Pulmoddai`, `Maha Lewaya saltern`...),
  `location` (place, district, province as text), `capacity` (null for NA), `capacity_estimated`,
  `shared_capacity_group` (`C1`: the six National Gem and Jewellery Authority gem mines share one 14,500,000 ct
  capacity; `C2`: two SR Steel plants), `unit` (t, ct), `capacity_as_printed`. "Do."/"do." (ditto) were resolved
  from the row above. No coordinates: geocode `location` / `facility` by name (OSM populated places, COD-AB
  adminpoints `lka_adminpoints` with GN names). Key sites: graphite (Bogala, Kegalle; Kahatagaha, Kurunegala;
  Ragedara, Melsiripura), ilmenite, rutile, zircon and monazite (Pulmoddai, Trincomalee coast), phosphate
  (Eppawala), gems (Ratnapura, Balangoda, Elahera, Kamburupitiya, Moneragala, Okkampitiya), salt (Hambantota,
  Puttalam), cement (Puttalam, Galle, China Bay Trincomalee, Hambantota).
- `minerals/myb3-2022-sri-lanka-adv.xlsx`, `minerals/myb3-2020-21-sri-lanka.xlsx`: the earlier yearbook tables
  (USGS publishes no 2024 workbook; the 2024 PDF is the latest).
- `wikidata/mines.json` has only 3 items (Kahatagaha and Bogala graphite mines, plus a peak); use USGS.

## Wonders, parks, universities, tourism

- `wonders/unesco_whc_sri_lanka.json` (UNESCO open data, 8 sites): `id_no, name_en, category` (Cultural 6,
  Natural 2), `date_inscribed, criteria_txt, area_hectares, coordinates` (MultiPoint; the Central Highlands has
  three components), `components_list, short_description_en, main_image_url`. Sites: 200 Sacred City of
  Anuradhapura, 201 Ancient City of Polonnaruwa, 202 Ancient City of Sigiriya (all 1982), 405 Sinharaja Forest
  Reserve, 450 Sacred City of Kandy, 451 Old Town of Galle and its Fortifications (1988), 561 Rangiri Dambulla Cave
  Temple (1991), 1203 Central Highlands of Sri Lanka (2010). `wikidata/world_heritage.json` (12 items, P757) is the
  Wikidata copy.
- **`extracted/sltda2023_t18b_cultural_sites.csv`** (SLTDA Annual Statistical Report 2023, Table 18(b), p89; source
  Central Cultural Fund; 17 sites): `site, foreign_visitors, local_visitors, total_visitors, local_income_rs,
  foreign_income_rs, total_income_rs`. Sigiriya (museum and rock) 900,187 visitors, Polonnaruwa 137,709, Jaffna
  Fort 255,119, Galle Museum 64,605, Jethawanaya (Anuradhapura) 55,292. Checked: foreign + local = total per row;
  columns add to the printed totals (foreign income within Rs. 2, a rounding slip in the print). Kandy's Temple of
  the Tooth and Dambulla's cave temple are not Central Cultural Fund ticket sites here (Dambulla Museum only).
- **`extracted/sltda2023_t21a_wildlife_parks.csv`** (Table 21(a), p95; source Department of Wildlife Conservation;
  22 parks): `park, local_visitors, local_income_rs, foreign_visitors, foreign_income_rs, total_visitors,
  total_income_rs`. Yala 466,437 visitors, Horton Plains 245,706, Udawalawa 188,388, Kaudulla 94,623, Wilpattu
  74,083, Minneriya 62,064, Pigeon Island 63,376, Mirissa (whale watching) 76,959. Columns checked against the
  printed TOTAL (+-2). **Park wonders**: rank national parks by 2023 visitors with this rule declared.
- The SLTDA PDF also holds Table 4 arrivals by port of entry (p59) and Table 11 hotel rooms by district (p77): not
  extracted.
- `parks/wdpa_lka.geojson` (679 polygons, WGS84): `site_id, name_eng, desig_eng` (Reserved Forest 384, Forest
  Reserve 94, Conservation Forest 62, Sanctuary 58, Other State Forest 23, National Park 20, Environmental
  Protection Area 14, Nature Reserve 11, UNESCO-MAB Biosphere Reserve 4, Strict Nature Reserve 3, World Heritage
  Site 2, Jungle Corridor 1), `iucn_cat, gis_area` (km2), `status_yr, mang_auth` (Department of Wildlife
  Conservation, Forest Department). Join SLTDA park names to `name_eng` by spelling (Udawalawa = Udawalawe, Galoya =
  Gal Oya, Maduruoya = Maduru Oya). `wikidata/national_parks.json` (26 items with area and WDPA id) is a cross-check.
- **`extracted/ugc2024_t3_02_undergraduate_enrolment.csv`** (UGC University Statistics 2024 Table 03-02, PDF p29-31,
  60 rows): `institution, year` (2022-2024), `undergraduates` (excluding the backlog and the Open University). 20
  institutions: the 17 universities under the Universities Act plus institutes (IHRA, UCSC, Swamy Vipulananda
  Institute; the Institute of Indigenous Medicine became a faculty of Colombo in 2023, so its 2023-24 values are
  null). Names were tied to rows by position on the page; each year's rows add to the printed total (148,027 in
  2024).
- **`extracted/ugc2024_t5_03a_academic_staff.csv`** (Table 05-03(a), chapter 5 p13, 18 rows): `institution`
  (short name as printed: Colombo, Peradeniya, ..., Open University, All Institutes), `academic_staff`
  (31 Dec 2024), `phd_or_doctorate, phd_pct`. Checked against the printed totals (6,788 staff, 3,067 PhDs).
  **University wonders**: rank by undergraduates or academic staff (rule declared). Positions:
  `wikidata/universities.json` (37 items with coordinates).

## Disasters (`disasters/DI_export_lka.zip`, DesInventar Sri Lanka, Disaster Management Centre / UNDRR)

The zip (18 MB) holds `DI_export_lka.xml` (1.2 GB, never unpacked to disk) and district/province shapefiles. The
extractor streams the XML once:

- **`extracted/desinventar_by_year_event_place.csv`** (15,497 rows): `year, event` (English event name: EPIDEMIC,
  ANIMAL ATTACK, FLOOD, STRONG WIND, FIRE, DROUGHT, HEAVY RAINS, LANDSLIDE, LIGHTNING, GALE, TSUNAMI, CYCLONE, ...),
  `di_level0, di_level1, di_level2` (DesInventar codes), `adm2_pcode, adm3_pcode` (empty when the record has no DS
  or the DS has no COD-AB match), `records` (fichas), sums of `deaths, injured, missing, affected,
  houses_destroyed, houses_damaged, victims, evacuated, relocated` (negative or non-numeric fields count as 0 in
  the sum). The records add up to the export's 130,140 fichas. Years 1965-2020s; dense 1974-2010 (2000s: 60,861
  records; 2020s: 150). 88,293 records have no DS code (mostly epidemics reported by district). Sample: `1965,
  GALE, lka003, lka003003, lka003003015, LK33, LK3315, 1 record, 0 deaths, 30 affected, 1 house destroyed, 5
  damaged` (checked against the XML record `GA1965`).
- **`extracted/desinventar_by_district_year_event.csv`**: the same sums by `adm2_pcode, year, event`.
- **`extracted/desinventar_geography.csv`** (359 rows): `level` (district/ds), `di_code, di_name, pcode,
  cod_ab_name, method, score`. Districts all exact. DS: exact or fuzzy within the district (every pair read), plus
  overrides: Hanwella -> `LK1115` Seethawaka (former name), Kandy Four Gravets & Gangawata -> `LK2130`, Kalmunai
  Tamil -> `LK5221`, Verugal/Echchalampattai -> `LK5333`, Welioya -> `LK4418` (DesInventar files it under
  Anuradhapura, COD-AB places it in Mullaitivu), and two left unmatched on purpose: Kothmale (since split into
  Kothmale East and West) and Katupotha (no COD-AB division of that name); their records keep the district.
- Phase B: count disasters per DS (or district) per hazard, weight by deaths/affected/houses, and label the period
  (e.g. "1974-2020, DesInventar"). Do not read coverage gaps after 2010 as fewer disasters.

## Natural Earth, OpenStreetMap, Survey Department, Wikidata

- `ne/*.json` (Natural Earth v5.1.2 1:10m GeoJSON, public domain): `admin_0_countries` (India `ADM0_A3 = IND` is
  the neighbour), `admin_1_states_provinces` (Tamil Nadu), `coastline, lakes, rivers_lake_centerlines,
  populated_places` (7,342; 14 in LKA), `ports, airports` (none tagged LKA at this scale), `minor_islands,
  geography_marine_polys` (Gulf of Mannar, Palk Strait, Bay of Bengal); shapefiles `ne_10m_roads.shp/.dbf`,
  `ne_10m_railroads.shp/.dbf` (global; filter to BBOX).
- `osm/` (OpenStreetMap via HOT Export Tool, ODbL, export 2026-11-03): `roads.parquet` (GeoParquet, all highways
  with `id, name, name_en, highway, adm1_pcode, adm2_pcode, geom`), and zipped GeoJSON themes `railways,
  waterways, airports, sea_ports, populated_places` (one `.geojson` + README + metadata per zip),
  `cultural_places`. **`extracted/osm_main_roads.geojson`** (13,292 lines): motorway, trunk, primary, secondary
  (+ links), properties `osm_id, name, name_en, highway, adm1_pcode, adm2_pcode`, coordinates rounded to 1e-5.
- `survey/lka_rlwl_250k_sdlka.zip` (railway lines) and `survey/lka_lakeresa_lake_250k_sdlka.zip` (lakes and
  reservoirs, including the ancient irrigation tanks): Survey Department 1:250,000 shapefiles (.shp/.dbf/.prj),
  2012.
- `wikidata/*.json` (SPARQL JSON results, CC0; `results.bindings[]` with `{var: {"value": ...}}`; `coord` is
  `Point(lon lat)`): items / rows: `world_heritage` 12/13, `power_stations` 63/71 (`capacity` MW, `typeLabel`,
  `operatorLabel`, `inception`), `mines` 3/4, `airport_passengers` 17/139, `ports` 10/10 (Colombo Harbour, Galle
  Harbor, Trincomalee Harbor, Kankesanturai, Hambantota as two items, two naval items), `national_parks` 26/28,
  `universities` 37/38 (`students`, `staff` sparse), `military_bases` 35/35 (`typeLabel`, `operatorLabel`: use for
  military points; personnel are not published), `dams_reservoirs` 232/233 (`capacity`, `area`), `ds_divisions`
  333/336 (`districtLabel`, a few `pop`), `cities` 59/66 (`pop`, `popdate`). The queries are the `WIKIDATA` dict in
  `pipeline/srilanka_inputs.py`; all 11 ran and returned rows.

## Checks done by hand (rows compared with the PDF text)

| Output | Rows checked against the publication |
| --- | --- |
| midyear_population_district | 2014 Colombo 2,353 / 1,155 / 1,198; 2014 Nuwara Eliya 733; 2014 Mullaitivu 95; 2024 Kandy 1,471 / 701 / 770; 2025 Mannar 124 / 61 / 63; 2026 Kandy 1,461; Sri Lanka 2025 21,756 |
| lfs2025_t4_2 | Colombo 2.5 / 25.7 / 71.8; Mullaitivu 55.6 / 15.6 / 28.8; Ratnapura 39.3 / 26.9 / 33.8 |
| lfs2025_t5_3 | Mullaitivu 1.7; Trincomalee 0.6; Ratnapura 2.9; national 3.9 |
| lfs2025_t5_6 | Central 4.8 / 61.6 / 3.2 / 30.6 / 4.7; Uva 4.5 / 49.1 / 0.9 / 39.6 / 10.4 |
| lfs2025_t13 | Colombo 906,877 / 23,106 / 232,684 / 651,087; Gampaha 904,299; national 8,079,040 |
| lfs2025_t14, t15 | Central group 1 30,827, group 2 73,438; Sabaragamuwa B mining 29,874, other 5,010 |
| hies2019_t01 | Jaffna 55,380 / 49,962 / 60,797 / 5.0 / 41,822; Mannar 50,978; Monaragala 55,221 ... 40,000; Sri Lanka 76,414 |
| abstract_4_6 | Anuradhapura 27, 20, 15, 5.7, 7.6, 3.8, 8.1; Trincomalee null x4, 9.0, 10.0, 18.3; Polonnaruwa 2012-13 6.7, 2019 17.0 |
| abstract_5_2 | Colombo 154 / 523 / 7,062 / 6,467 / 7,292 / 8,801; Nuwara Eliya tea 50,266 / 55,344; Hambantota coconut 20,733 / 17,915 |
| abstract_5_4 | Maha 2020/21 Sri Lanka 352,875 ... 762,411; Hambantota 28,878 / 4,886 / 1,148 / 34,912; Jaffna major and minor null |
| abstract_5_20 | Maha 2022/23 Hambantota 178 t, 5,468 kg; Yala 2023 Hambantota 146, 5,087; Nuwara Eliya 11 / 3,905 |
| abstract_2_4 | Colombo MC 561,314; Dehiwala-Mt. Laviniya MC 184,468 (wrapped row); Kalmunai MC 99,893; Kegalle UC 15,993 |
| abstract_15 | Colombo MC 37 km2, 389,586 voters, 5,441 employees; Kalmunai 27 km2; UC Colombo district 5 councils |
| sltda 18b, 21a | Sigiriya 272,475 / 627,712 / 900,187; Jaffna Fort 255,119; Yala 251,865 local, 214,572 foreign; Horton Plains 245,706 |
| slpa | Colombo arrivals 4,237 (2023) / 3,968 (2024); CICT 2024 total 3,353,067 TEU; Hambantota cargo 2024 3,032.15 |
| ugc 3-02, 5-03a | Colombo 11,982 / 13,867 / 14,240; Ruhuna 2024 14,241; UCSC 2024 1,092; staff Peradeniya 829, PhD 464 |
| ceb | Victoria Unit 1 70 MW 1985; Upper Kotmale 150 MW 2012; Uma Oya 120 MW 2024; West Coast 270 MW; Sobadhanavi 212 MW |
| usgs | Graphite 2024 3,122 t; phosphate rock 2020 52,103 t; chrysoberyl 2020 30,077 ct; Pulmoddai ilmenite 60,000 t capacity |
| census2024_ds_population | Colombo DS 292,089; Kolonnawa 214,070 (from the workbook); national sum 21,781,800 |
| desinventar | ficha GA1965 (Hambantota DS lka003003015): 30 affected, 1 house destroyed, 5 damaged |

Every extractor also raises if its rows fail the printed totals, so a re-run on changed files cannot silently drift.

## Gaps and things not fetched

- **AASL annual report 2024** (`https://www.airport.lk/aasl/company_overview/Annual_Report_2024.pdf`, 18 MB):
  Python's TLS rejects the host's incomplete certificate chain, so it is not cached (a browser or curl can fetch
  it; it lists airports and traffic). Airport passengers: only Bandaranaike and Mattala on Wikidata (mostly
  monthly). Phase B: rate CMB as the only large airport, HRI and the domestic aerodromes as minor, null traffic.
- **Statistical Abstract 2024 Table 2.1a** (mid-year population 2019-2023) is not at the expected URL; the mid-year
  PDFs above cover those years.
- **Census 2012 district A-tables** (`statistics.gov.lk/PopHouSat/CPH2011/...`) were not fetched: the old paths
  return 404 pages, and Abstract Table 2.7 (DS population 2012) and the 2024 report's Table 7.7 (education 2012 and
  2024) carry what the build needs. Table 14.2b (education attainment by district, 2012) is downloaded, not
  extracted.
- **Not extracted (text PDFs, extractable the same way)**: Abstract 1.2 (DS land area), 2.7 (DS population 2012),
  4.7 (poor households), 14.2b; paddy Yala 2025 / Maha 2025-26; SLTDA Tables 4 and 11; the census 2024 report's
  tables; the CEB book's generation by station (p75-90); LFS 2024 tables.
- **No image-only tables** were met: every table listed above had a text layer (the UGC tables print rotated
  headers, read by position).
- **GDP below province**: none is published. Districts and DS divisions get provincial GDP by population share.
- **Labour by DS**: none; district (LFS) is the finest.
- **Poverty by DS**: `PovertyStatisticsDSDivision` exists on statistics.gov.lk (found by the research agents) but was
  not fetched in this round; a second-round candidate.
- **Council (MC/UC) populations for 2024 by name** are not published; build them from the GN-level LGA split (see
  Choices).
- **Power station coordinates** are not in the CEB book; join by name to WRI / Wikidata / OSM.
- **Hotel and tourism by DS**: none.
- **WDPA redistribution terms** (see Reading notes): keep derived park shapes only.
