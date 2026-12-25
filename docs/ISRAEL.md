# Israel edition (`il`)

An Israel edition of EarthCiv, on the coverage of Israel's Central Bureau of Statistics (CBS): its 6 districts and the
Israeli localities in the West Bank as a seventh region, 259 local authorities and the 100 localities of 20,000 or more
residents, on 2 km hexes. Built by `pipeline/israel.py` (with `israel_tables.py`, `israel_people.py`,
`israel_economy.py` and `israel_layers.py`) into `web/data/il/`, from the cached inputs of `pipeline/israel_inputs.py`.

[ISRAEL_INPUTS.md](ISRAEL_INPUTS.md) describes every raw file, how each figure is made, the checks against published
totals, and what was looked for and not found.

Run `uv run python -m pipeline serve` from the project root and open
[the local site](http://127.0.0.1:8765/?country=il).

## Coverage

CBS's coverage is one publisher's definition, not a neutral border. The edition says so in its description and in the
Almanac.

- CBS includes East Jerusalem and the Golan, where Israel applies its law and which most states do not recognise as
  Israeli territory. The Golan is in the Northern District and East Jerusalem in the Jerusalem District, as CBS counts
  them.
- In the West Bank CBS counts only the residents of Israeli localities. They are a region of their own, under CBS's
  name for it, "Judea and Samaria Area".
- Palestinian residents of the West Bank and Gaza are not in the figures. That land is drawn without data, and the
  Almanac says that it is inhabited.
- The dashed green line is the 1949 armistice line around the West Bank, from OpenStreetMap.
- No figure comes from the Palestinian Central Bureau of Statistics: both agencies count East Jerusalem, so mixing them
  would count people twice.
- Military sites are not mapped.

## Rebuild

```sh
uv run --group build python -m pipeline.israel_inputs   # download every input into data/raw/israel/ (once)
uv run --group build python -m pipeline.israel          # about 30 s; nothing is downloaded
uv run python -m pipeline.earth                         # the edition on the other editions' maps
```

`data/raw/israel/` is not in this repository. Publishers update their files, so a fresh download can differ from the
one this build used. `web/data/il/sources.json` lists every file that the build reads, with its address, retrieval time
and SHA-256.

## Data

| Publisher and dataset | Vintage | Licence | What the map uses |
| --- | --- | --- | --- |
| [CBS: statistical areas](https://www.cbs.gov.il/he/Pages/geo-layers.aspx) | Boundaries of 2011 | CBS Open License 2.1 | District and local authority of every hex |
| [CBS: localities file](https://www.cbs.gov.il/he/Settlements/Pages/default.aspx) | End of 2025 | CBS Open License 2.1 | Population of cities and local authorities, names, positions |
| CBS: local authorities file | 2024 | CBS Open License 2.1 | Areas, ages, employment of cities |
| [CBS: Census 2022](https://www.cbs.gov.il/en/Surveys/Pages/Population-Census.aspx) | April 2022 | CBS Open License 2.1 | Population change |
| [CBS: Statistical Abstract No. 77](https://www.cbs.gov.il/en/publications/Pages/2026/Statistical-Abstract-of-Israel-2026-No-77.aspx) | 2025 and earlier | CBS Open License 2.1 | Population of districts and the nation, density, GDP, installed capacity |
| [CBS: Labour Force Survey](https://www.cbs.gov.il/en/subjects/Pages/Labour-Market.aspx) | 2024 | CBS Open License 2.1 | Employed people, industries, unemployment |
| [CBS: employee jobs by geographic area](https://www.cbs.gov.il/he/mediarelease/DocLib/2026/008/29_26_008b.pdf) | 2024 | CBS Open License 2.1 | Jobs by industry in 20 large cities |
| [National Insurance Institute: survey 326](https://www.btl.gov.il/Publications/survey/Pages/hachnasa2023-2024.aspx) | 2024 | Government publication, used with credit | Median monthly wage |
| [CBS: Transport Statistics Quarterly](https://www.cbs.gov.il/en/subjects/Pages/Transport-and-Communication.aspx) | 2025 (ports), 2024 (Ben Gurion) | CBS Open License 2.1 | Port cargo, airport passengers |
| [Shipping and Ports Authority: yearbook](https://www.gov.il/he/departments/shipping_and_ports_authority) | 2025 | Government publication, used with credit | Containers |
| Reports of the Electricity Authority, Israel Electric Corporation, Noga and the owners of private stations | 2022 to 2026 | Public documents, figures only | Capacity of power stations |
| [OpenStreetMap, via Geofabrik](https://download.geofabrik.de/asia/israel-and-palestine.html) | 23 December 2026 | ODbL 1.0 | Roads, rail, armistice line, lakes, positions of ports and power stations |
| [OurAirports](https://ourairports.com/data/) | As retrieved | Public domain | Airports with scheduled flights |
| [NOAA NCEI: ETOPO 2022](https://www.ncei.noaa.gov/products/etopo-global-relief-model) | 15 arc-seconds | Public domain | Elevation, relief, sea depth |
| [Impact Observatory, Microsoft and Esri: Sentinel-2 land cover](https://livingatlas.arcgis.com/landcover/) | 2025 | CC BY 4.0 | Terrain colours, land shares |
| [Natural Earth v5.1.2](https://www.naturalearthdata.com/) | 1:10m | Public domain | Neighbouring land, coast, rivers |

CBS publishes its information under the [CBS Open License 2.1](https://www.cbs.gov.il/en/Pages/Enduser-license.aspx):
reuse, also commercial, and adaptation are allowed with credit to CBS, without misleading changes and without suggesting
that CBS endorses the result. No open licence was found for the National Insurance Institute and the two authorities.
What the map takes from them is facts, figures only, used with credit.

## Map

- **Projection.** Lambert azimuthal equal-area centred at 35.0°E 31.4°N, hexes of 2 km radius (10.4 km² each), with 60 km
  of sea and neighbouring land around the country.
- **Owner of a hex.** Each hex takes seven samples of CBS's polygons. 2,099 hexes have data.
- **The West Bank.** A hex there belongs to the edition when at least 4 of its 7 samples lie in Israeli localities, or
  when a locality of 5,000 or more residents stands in it: 22 hexes in all. Such a hex can also hold Palestinian towns,
  whose residents are not counted. Qiryat Arba is the exception. Its hex is also the centre of Hebron, so the hex has no
  data, and Qiryat Arba's residents count only in the region's total.
- **Below sea level.** The shores of the Dead Sea and the Sea of Galilee have negative elevation and are land. Both are
  lakes, not sea.
- **Roads and railways** join neighbouring hexes with data, so they break between the localities in the West Bank. The
  gaps are in the map, not in the roads.

## People

- **Regions and the nation** use CBS's own totals for the end of 2025. The seven regions add up to 10,202,800.
- **Local authorities and cities** add up the localities file, which leaves some places blank, the Bedouin tribes among
  them. They come to about 90,000 fewer.
- **Cities** are all localities of 20,000 or more residents, by one rule for the whole map.
- **Change** runs from the census of April 2022 to the end of 2025.
- **Density** is blank in the Judea and Samaria Area, because CBS computes none there.

Lenses: Population (density), Population change, Under 18, Aged 65+, Median wage, Employment rate, Unemployment.

## Economy

| Figure | Year | Geography |
| --- | --- | --- |
| GDP, and by industry | 2025 | Nation only. No official figure by district or city was found, so those are `null` and not estimated |
| Employed people and industries, counted where they live | 2024 | Nation, districts; employed people also in cities of 50,000 or more |
| Employee jobs by industry, counted where the work is (`workplace_jobs`) | 2024 | 20 large cities |
| Unemployment | 2024 | Nation, districts, most cities of 50,000 or more; a smaller authority shows its sub-district's rate |
| Median monthly wage of employees (`median_wage`) | 2024 | Nation, districts, cities and local authorities |
| Work and incomes from the census (`city_figures`) | 2022 | All 100 cities |
| Income per person, socio-economic cluster (`city_figures`) | 2023 | All 100 cities; no national figure |
| Unemployment benefit, matriculation, degrees (`city_figures`) | 2024, 2023/24, 2024/25 | All 100 cities |
| Household size, owned and rented homes (`city_figures`) | 2022 | All 100 cities |
| Average rent (`city_figures`) | July–September 2026 | 18 cities of more than 100,000 residents |

- The yields Food, Production, Science and Culture are workers of the Labour Force Survey. Cities have none, because the
  survey gives industries for districts only. Gold is GDP, so only the nation has it.
- Jobs in a city are not its employed residents: Haifa has 194,764 jobs and 145,500 employed residents. They are shown
  apart, and never enter a yield or a rank.
- The figures in `city_figures` do not fill the gaps of the Labour Force Survey, because they count something else: having
  worked in the last 12 months is not an employment rate, and recipients of unemployment benefit are not all the
  unemployed. They have rows of their own.
- Wages are not household incomes, so they are not in `median_income`.

## Infrastructure

- **Ports:** six, by cargo loaded and unloaded in 2025.
- **Airports:** the three with scheduled flights. Only Ben Gurion has an official passenger figure.
- **Power stations:** those of 10 MW or more, 20,372 MW of the 26,114 MW installed at the end of 2025. No single official
  list was found, so their capacity is put together from several reports.

## Not built

- **City View districts and citizens** (`districts.json`, `citizens.json`), **wonders** and **disasters:** not built yet.
- **Trade:** no open freight flows between districts were found.
- **Mines, quarries and gas fields:** not added yet.
- **Military:** left out by choice.

## Hebrew

The edition opens in English. The **HE** button, or `?lang=he`, changes it to Hebrew, laid out from right to left. The
pack is `web/data/il/locale/he.json`. `pipeline/israel_locale.py` writes its `names` from the bureau's localities file;
the rest is written by hand. When an English text in `text.json` or `sources.json` changes, change its key in the pack
too, or that text shows in English. The world map with its rankings stays in English.

## Checks

`tests/test_israel_edition.py` checks the published areas of the districts, the coverage, the population and employment
totals, the wages and jobs of sample cities, port cargo, power stations and the armistice line, and that an unknown
figure is `null` and never 0.
