# Israel edition: raw inputs

`pipeline/israel_inputs.py` declares and downloads every raw file of the Israel edition into `data/raw/israel/`
(git-ignored). `manifest.json` in that folder records each file's address, SHA-256, size and retrieval time.

```sh
uv run --group build python -m pipeline.israel_inputs            # download what is missing, then verify
uv run --group build python -m pipeline.israel_inputs --verify   # only check the cached files
```

54 files, 265 MB, retrieved on 2026-12-24 and 25 (UTC). No publisher refused the pipeline's own User-Agent. NOAA's server
answers HTTP 500 at times; run the module again and it fetches only what is missing.

**Coverage.** The figures follow the Central Bureau of Statistics (CBS): Israel with East Jerusalem and the Golan, and
the residents of Israeli localities in the West Bank ("Judea and Samaria Area"). Palestinian residents of the West Bank
and Gaza are not in them.

## Files

| Folder | Content | Publisher | Year |
| --- | --- | --- | --- |
| `boundaries/` | Statistical areas, 3,187 polygons | CBS | boundaries 2011 |
| `population/localities_2025.xlsx` | 1,511 localities: codes, names, district, population, coordinates | CBS | end of 2025 |
| `population/census_2022_localities.xlsx` | Census characteristics by locality and statistical area | CBS | 2022 |
| `population/census_2022_localities_he.xlsx` | The same in Hebrew, with 11 more columns on education, work and income; CBS's definitions (PDF) | CBS | 2022 |
| `authorities/` | Local authorities: area, population, budget, wages, services | CBS | 2024 |
| `abstract/` | Statistical Abstract No. 77: areas, population, density, industries, GDP, railways, electricity | CBS | to 2025 |
| `labour/` | Labour Force Survey: tables 1.14, 1.15, 2.5, 2.8 | CBS | 2024 |
| `jobs/` | Employee jobs by industry in 20 cities and the 7 districts (JSON); the release and the method note (PDF, Hebrew) | CBS | 2024 |
| `index/` | Socio-economic index of local authorities, table A2; the release (PDF, Hebrew) | CBS | 2023 |
| `rents/` | Average monthly rents by district and large city, table 4.9 | CBS | July–September 2026 |
| `wages/` | Survey 326: wages by locality, regional council and district; index and report | National Insurance Institute | 2023, 2024 |
| `osm/` | OpenStreetMap extract of Israel and Palestine (PBF) | OpenStreetMap, via Geofabrik | 2026-12-23 |
| `power/` | WRI plant database (not used by the build); two Electricity Authority reports | WRI; Electricity Authority | 2019; 2024, 2025 |
| `power/` | Company reports with capacity by station: IEC, OPC, Shikun & Binui, Meshek Energy, MRC; Noga's plan (PDF) | The companies; Noga | 2022 to 2026-09 |
| `ports/` | Shipping and ports yearbook (PDF, Hebrew) | Shipping and Ports Authority | 2010-2025 |
| `transport/` | Cargo by port; passengers of Ben Gurion Airport (PDF) | CBS | to early 2026 |
| `airports/` | Airports of the world | OurAirports | as retrieved |
| `relief/` | ETOPO 2022 at 15 arc-seconds, two files meeting at 30 N | NOAA NCEI | 2022 |
| `landcover/` | Sentinel-2 land cover, one image | Impact Observatory, Esri | 2025 |
| `ne/` | Natural Earth countries, disputed areas, lines, coast, lakes, rivers | Natural Earth | v5.1.2 |

## Codes and joins

- **Locality code** (`סמל יישוב`, `SEMEL_YISHUV`, `LocalityCode`) joins the localities file, the statistical areas and
  the census.
- **District code**: 1 Jerusalem, 2 Northern, 3 Haifa, 4 Central, 5 Tel Aviv, 6 Southern, 7 Judea and Samaria Area.
- **Open land**: 107 polygons (17,927 km²) have a code that is not a locality. Most are the land of a regional council
  outside its localities, named after the council (5548 Ramat Negev, 5571 Golan); others are land without jurisdiction
  (9971). They carry no district, so the build must assign one.
- **Coordinates** are 12 digits of Israeli Transverse Mercator (EPSG:2039): six for east, six for north. Every
  populated locality has them.
- **Wages** have no codes, only Hebrew names. Three are written differently from the localities file:
  `כוכב יאיר`, `בוסתן-אל-מרג'` and `מגילות`. Every locality of 20,000 or more and all 54 regional councils have a wage.
  Four authorities have none: Yesud HaMa'ala and Ma'ale Efrayim (under 2,000 residents) and two industrial councils.
- **Green Line and Gaza**: Natural Earth's disputed boundary lines hold only the Latrun, Jerusalem and Golan parts of the
  1949 line. The whole line has to be taken from the edge of its West Bank and Gaza areas (`admin_0_disputed_areas`).

## Checks

| Check | Result |
| --- | --- |
| Localities summed, against CBS's national total | 10,112,633 against 10,202,800: 90,167 fewer (0.9%) |
| The same by district | Southern -83.0 thousand; Northern -2.7, Central -2.6, Judea and Samaria Area -1.3, Haifa -0.7; Jerusalem and Tel Aviv agree |
| Area of the polygons | 22,146.6 km², of which 75.6 are localities of the Judea and Samaria Area; without them 22,071 against CBS's 22,072 |
| Land area by district, with the build's assignment of open land | Within 6 km² of table 1.1 in every district, once the Sea of Galilee (Northern) and the Dead Sea (Southern) are set aside: the table leaves lakes out of districts |
| Employed persons in tables 2.5 and 2.8 | 4,374.9 thousand in both |
| Localities of 20,000 or more | 100 (143 of 10,000 or more; 41 of 50,000 or more) |

## How the people are built

`pipeline/israel_people.py` writes `states.json`, `counties.json`, `cities.json`, `nation.json` and `lenses.json`.

- **Districts and the nation** use table 2.12 (end of 2025), and their densities table 2.16. The seven regions add up to
  the national 10,202,800; `tests/test_israel_edition.py` checks it.
- **Local authorities and cities** add up the localities file (end of 2025). Blank places are left out, not counted as 0.
- **Change** runs from the census of April 2022 to the end of 2025. A local authority compares only localities counted in
  both, and has none where those hold less than 95% of its residents.
- **Ages and areas** of local authorities are of 2024. They are shares and km², so no 2024 population is shown.
- **Judea and Samaria Area** has no density, as CBS computes none.

## How the economy is built

`pipeline/israel_economy.py` gives the economic fields of the same files. Panels show the year of each figure.

| Figure | Nation | Districts | Cities | Source |
| --- | --- | --- | --- | --- |
| GDP, and by industry | 2025 | none | none | Statistical Abstract, tables 11.2 and 11.3 |
| Employed people | 2024 | 2024 | 41 of 100 | Labour Force Survey, table 2.5; local authorities file |
| Workers by industry | 2024 | 2024 | none | Labour Force Survey, table 2.5 |
| Employee jobs by industry, where the work is | 2024 | not shown | 20 of 100 | CBS series 54.2 |
| Unemployment | 2024 | 2024 | 39 of 100 | Labour Force Survey, table 1.15; local authorities file |
| Median monthly wage | 2024 | 2024 | all 100 | National Insurance Institute, survey 326, tables 34 to 36 |

- **GDP** is ₪2,128.3 billion at market prices. CBS's national accounts cover the economic territory of Israel: its six
  districts, and the Israeli localities in the Judea and Samaria Area ([National Accounts 2022, publication
  1937](https://www.cbs.gov.il/he/publications/DocLib/2024/1937/e_print.pdf), printed under "Area Covered by the
  Statistical Data"). GDP per person divides by the average population of 2025, 10,124,300, which is CBS's own GDP ÷ its
  GDP per person. Industries are at basic prices and add up to ₪1,936.8 billion, without net taxes on products.
- **Employee jobs in cities** (`workplace_jobs`) are CBS's estimates for 2024 ([release
  008/2026](https://www.cbs.gov.il/he/mediarelease/DocLib/2026/008/29_26_008b.pdf), [note on the
  method](https://www.cbs.gov.il/he/mediarelease/DocLib/2024/421/29_24_421nispach.pdf)). They count jobs where the work
  is, those of workers from abroad and from the Palestinian Authority too. A person with two jobs counts twice; the
  self-employed do not count. A chain's jobs are spread over its branches by floor area. So they are kept apart from the
  employed residents, and give no yields. High-tech is an industry of its own, taken out of manufacturing,
  communications and professional services. A city is compared with the seven regions added up, 4,306.5 thousand jobs;
  CBS's total for Israel is 4,321.5 thousand.
- **Employed people** are counted where they live. The seven regions add up to the nation's 4,374.9 thousand.
- **Workers by industry** are the percentages of table 2.5 × the district's employed. The percentages leave out people
  whose industry is unknown, about 2.6%, so these are in effect spread over the industries, and the counts are that much
  higher than table 2.8's. Electricity and water workers of the Judea and Samaria Area are marked `..`: `null`.
- **Cities of 50,000 or more.** Employed people are the people aged 15 or over × the employment rate. Yavne and Netivot
  have no unemployment rate (`..`).
- **Local authorities** show the city's own rates where it has them, else those of the sub-district where most of its
  residents live; the column "Employment figures of" says which. The Golan is counted in the Northern District and has
  no row, so its authorities have no rate.
- **Wages** are gross, per month worked, of employees aged 17 or over registered as living there, part-time included.
  They are not household incomes, so they have a field of their own (`median_wage`). Workers without an Israeli identity
  number are not in the survey.

## How the city figures are built

`pipeline/israel_local.py` gives `city_figures` in `cities.json` and `nation.json`: 13 figures for all 100 cities, and
rents for 18. The files are joined by locality code.

| Figure | Source | Nation |
| --- | --- | --- |
| Worked in the last 12 months; self-employed; work outside the city | Census 2022, Hebrew file (`WrkY_pcnt`, `SelfEmpl_pcnt`, `WrkOutLoc_pcnt`) | yes |
| Median yearly income of employees and of the self-employed | Census 2022, Hebrew file (`employeesAnnual_medWage`, `SelfEmployedAnnual_medWage`) | yes |
| People per household; own or rent their home | Census 2022 (`size_avg`, `own_pcnt`, `rent_pcnt`) | yes |
| Average monthly income per person; cluster | Socio-economic index 2023, table A2 | not published |
| Unemployment benefit; matriculation; degrees | Local authorities file 2024, columns DB, FN, FP | yes |
| Average rent, all sizes | Price Statistics Monthly, table 4.9, third quarter of 2026 | yes |

- **The English census file leaves out the work and income columns.** Only the Hebrew one has them.
- **Census incomes** are gross and yearly, from administrative records, for people who worked in the 12 months before the
  census. The wages of survey 326 are monthly and of 2024, so the two are not compared.
- **Income of the self-employed** can rest on few people: in Ar'ara-BaNegev they are 1.2% of the workers.
- **Degrees** are those given in Israel. The file has no count of degrees from abroad.
- **Rents** have a sampling error, from ₪36 (Haifa) to ₪142 (Herzliyya).

## How the infrastructure is built

`pipeline/israel_layers.py` writes `infrastructure.json` and `resources.json`, and `lines` in `world.json`.

- **Roads and rail** are OpenStreetMap's motorways, trunk and primary roads, and railway lines without yards, sidings,
  industrial spurs or light rail. A link joins two neighbouring hexes with data, so lines break in the West Bank. The
  gaps are not bridged; the rules in the file and the Almanac explain them.
- **Ports.** Cargo is CBS's table 18 (2025). Containers are the yearbook's table 2.1, read from its columns; the build
  stops if the ports do not add up to the published total. Eilat and Israel Shipyards have no container figure.
- **Airports.** Boardings at Ben Gurion are CBS's departing international passengers in 2024, the last whole year in
  the file. Haifa and Ramon show none.
- **Power stations** of 10 MW or more stand at OpenStreetMap's positions. `REPORTED` in `pipeline/israel_layers.py` holds
  the capacity of the large ones, from company reports and Noga; `PAGES` names each page, and the build stops if a number
  is not on it. The rest use OpenStreetMap's capacity. The 54 items have 20,372 MW of 26,114 MW, 18,749 of it from
  reports and owners' websites. Stations with coal and gas units (Orot Rabin, Rutenberg) are two items.
- **The armistice line** is OpenStreetMap's, 378 km with both edges of the land between the lines. It lies a median of
  0.7 km, and at most 2.7 km, from the edge of Natural Earth's coarser West Bank.
- **A site's district and authority** are those of the CBS area its point is in, not of its hex: Atarot's power station
  is in Jerusalem although most of its hex is Giv'at Ze'ev.

## Gaps and cautions

- **Population not in any locality.** 287 localities have a blank population, among them all 28 Bedouin tribes. The
  tribes probably explain most of the Southern District's shortfall, but CBS does not give their numbers here. Districts
  and the nation must use table 2.12, and the difference must be stated. A blank is unknown, not 0.
- **Boundaries are of 2011.** No layer from the 2022 census was found. Seven populated localities (9,262 people) have no
  polygon, the largest being Tel Zion (7,222). An eighth, Sha'ar Shomron (8,795), is there under the codes of the two
  places that formed it (3720 and 3778). Five polygons contain arcs that shapely cannot read (four of Daliyat al-Karmel
  and code 9936); `pipeline/israel.py` draws the arcs as short lines and checks each area against CBS's.
- **Employee jobs by industry** are given for 20 cities only. CBS withholds "local government, public administration &
  defence" for five of them (Beit Shemesh, Bat Yam, Herzliyya, Modi'in and Ra'annana) and agriculture for two (Bene
  Beraq and Bat Yam). CBS's series service also drops a value now and then, a different one each time. Five downloads
  were compared: no value differed, and one copy lacked two. The build stops when a value is missing that CBS does not
  withhold; delete the file in `jobs/` and download it again.
- **GDP by district was not found**, in December 2026, after a third and wider search. It stays `null`, not estimated.
  - CBS: none in the Statistical Abstract, the searches, or the GDP branches of its series catalogue.
  - OECD: its regional database (`DSD_REG_ECO@DF_GDP`, 2.4) covers Israel's six districts, but only their population and
    employment. GDP and value added are given for the whole country alone.
  - Kummu et al. (gridded GDP, Zenodo 18429133) has no regional source for Israel, only the national figure.
  - One website, gdpindex.org, prints a GDP per person for the Tel Aviv and Northern districts. The sources it names
    are national (World Bank, IMF, FRED), so it is not used.
- **Employment by locality** is published for cities of 50,000 or more; below that, by sub-district. No table by industry
  goes below the sub-district.
- **Average home prices** by large city are in CBS release 361/2026 (PDF). Its table was not found as a spreadsheet, so they
  are not added.
- **Labour Force Survey 2025.** Its yearly tables by district were not found, so employment is of 2024.
- **Power stations.** No single official list was found; the figures are put together from the companies' own reports.
  Check: the Electricity Authority gives private gas stations 8,553 MW on 30 June 2025 (its report for 2024-2025), and
  the map's, without Alon Tavor's 230 MW opened that October, have about 8,460. Sources differ a little: Eshkol is 1,606
  MW by its licences and 1,683 in another table of the same report; Dorad 860 (Noga) or about 850 (Ellomay). Noga's three
  figures are from a plan of 2022. Six stations rest on their owners' websites: Dead Sea Works (icl-group-sustainability.com),
  Sorek and Ashkelon (migdal.co.il), Ramat Gabriel (generationcapital.co.il), Ramat Negev (edeltech.co.il) and Nesher
  Ramla (mashavenergy.co.il). Small solar and wind stations, Kokhav Hayarden, Alon Tavor Tnuva and the Ashdod refinery
  still use OpenStreetMap.
  Not drawn: IEC's jet turbines at Caesarea (130 MW), Kinarot (80) and Ra'anana (11), which OpenStreetMap does not have;
  Ashdod Energy (55), for the same reason; and the Haifa refinery's station, whose capacity no source gives. Reading (428
  MW) is left out: IEC's report says production there has stopped.
- **Airports.** Only Ben Gurion has an official passenger table. Figures for Ramon and Haifa were found in the press only.
- **Ports.** Early-year columns of CBS's table 18 are marked `..`; the yearbook covers every port by year. Its Hebrew
  text comes out of the PDF reversed, digits included, so check each number read from it.
- **Military sites.** OurAirports (Nevatim Air Base, code VTM) and OpenStreetMap contain them. The build must leave
  them out.
- **Below sea level.** Relief is negative around the Dead Sea and the Sea of Galilee. Do not read it as sea.
- **Different years.** The local authorities file gives the population of 2024 (10,065,454): do not mix it with 2025.
- **Licences.** CBS's files are under the [CBS Open License 2.1](https://www.cbs.gov.il/en/Pages/Enduser-license.aspx),
  which asks for credit. No open licence was found for the National Insurance Institute, Electricity Authority and
  Shipping and Ports Authority files. Confirm the terms before the pull request upstream. OpenStreetMap is ODbL and
  needs a credit on the map.
- **The OpenStreetMap file is dated.** Geofabrik removes old extracts, so a later download may need a newer date.
