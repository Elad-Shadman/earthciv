"""Phase A of the Australia edition: declare and download every raw input into data/raw/australia/.

Each input is declared with Malaysia's source(...) pattern (pipeline/malaysia.py): an id, title, publisher, homepage,
licence, vintage, what it is used for, a description, and {file name: exact URL}. Query APIs (ABS Data API, Wikidata
SPARQL, ArcGIS REST, ERDDAP) carry the whole query in the URL, so a rerun asks for the same thing.
docs/AUSTRALIA_INPUTS.md describes every file (fields, codes, joins, samples, gaps) for the Phase B build.

    uv run --group build python -m pipeline.australia_inputs [--force] [--verify]
"""

from __future__ import annotations

import argparse
import json
import zipfile
from urllib.parse import quote, urlsplit

from .core.fetch import download
from .core.paths import RAW

SOURCE_ID = "australia"
SOURCE_DIR = RAW / SOURCE_ID
# lon/lat window for relief and land cover: the EPSG:3577 rectangle around all states and territories (Boigu Island
# to South East Cape, Steep Point to Cape Byron) plus 200 km, back-projected (106.35-160.31 E, 46.21-6.14 S), rounded out.
BBOX = (106.0, -46.5, 160.5, -5.5)
RELIEF_STRIDE = 2  # ETOPO1 arc-minutes per sample: ~3.7 km, ~40 samples per 25 km hex
COVER_SIZE = (4000, 3009)  # the ImageServer's maximum width; height keeps the bbox's aspect (~1.5 km pixels)

EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2"
ABS = "Australian Bureau of Statistics (ABS)"
ABS_LICENCE = "CC BY 4.0"
DATAPACKS = "https://www.abs.gov.au/census/find-census-data/datapacks/download"
ASGS = ("https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/"
        "edition-3-july-2021-june-2026/access-and-downloads")
ABS_GEO = "https://geo.abs.gov.au/arcgis/rest/services"
ABS_API = "https://data.api.abs.gov.au/rest"
STATE_ACCOUNTS = ("https://www.abs.gov.au/statistics/economy/national-accounts/australian-national-accounts-state-accounts/"
                  "2025-26-financial-year")
REGIONAL_POP = "https://www.abs.gov.au/statistics/people/population/regional-population/2024-25"
BITRE = "https://www.bitre.gov.au/sites/default/files/documents"
CAPAD = "https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/CAPAD/MapServer/0/query"
CAPAD_PAGE = 3000  # the layer's maxRecordCount; 14,492 features -> 5 pages
CAPAD_FEATURES = 14_492  # count at retrieval (2026-11-28)
NATIONAL_PARKS = quote("TYPE LIKE 'National Park%'")
GA_POWER = "https://services.ga.gov.au/gis/rest/services/Electricity_Infrastructure/MapServer/1/query"
# Hosts that refuse or redirect urllib's default agent; a browser User-Agent is sent to these only.
BROWSER_HOSTS = ("www.abs.gov.au", "www.dewr.gov.au", "www.bitre.gov.au", "www.education.gov.au")
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/120.0 Safari/537.36")

INPUTS = {}


def source(key, title, publisher, homepage, license, vintage, used_for, description, files):
    INPUTS[key] = ({"id": key, "title": title, "publisher": publisher, "homepage": homepage, "license": license,
                    "description": description, "used_for": used_for, "vintage": vintage}, files)


def sdmx(flow, key="all", labels=True, **params):
    """An ABS Data API (SDMX 2.1) query as CSV. With labels, every code column is followed by its label."""
    params["format"] = "csvfilewithlabels" if labels else "csv"
    return f"{ABS_API}/data/{flow}/{key}?" + "&".join(f"{k}={v}" for k, v in params.items())


def sparql(query):
    return "https://query.wikidata.org/sparql?format=json&query=" + quote(" ".join(query.split()))


def abs_layer(service, layer=0, offset=0.002, where="1=1"):
    """An ABS ASGS feature layer as GeoJSON in WGS84, generalised to `offset` degrees (~200 m), all attributes."""
    return (f"{ABS_GEO}/{service}/MapServer/{layer}/query?where={quote(where)}&outFields=*&returnGeometry=true"
            f"&outSR=4326&maxAllowableOffset={offset}&geometryPrecision=5&f=geojson")


# ---------------------------------------------------------------------------------------------------------------------
# Boundaries (ASGS Edition 3)
source("abs_boundaries", "ASGS Edition 3 digital boundaries (generalised GeoJSON)", ABS,
       "https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3",
       ABS_LICENCE, "States and GCCSA/SUA 2021; LGA 2021 and LGA 2025",
       ["State or territory and LGA of every hex", "City footprints (SUA) and capital-city areas (GCCSA)"],
       "States and territories, Local Government Areas (2021 boundaries, which the 2021 Census uses, and 2025 "
       "boundaries, which the latest population estimates use), Significant Urban Areas and Greater Capital City "
       "Statistical Areas, queried from the ABS ASGS ArcGIS services in WGS84 and generalised to 0.002 degrees.", {
           "boundaries/ste_2021.geojson": abs_layer("ASGS2021/STE"),
           "boundaries/lga_2021.geojson": abs_layer("ASGS2021/LGA"),
           "boundaries/lga_2025.geojson": abs_layer("ASGS2025/LGA"),
           "boundaries/sua_2021.geojson": abs_layer("ASGS2021/SUA"),
           "boundaries/gccsa_2021.geojson": abs_layer("ASGS2021/GCCSA"),
       })
source("abs_allocation", "ASGS Edition 3 allocation files", ABS, f"{ASGS}/allocation-files", ABS_LICENCE,
       "2021 Mesh Blocks; LGA 2021 and 2025",
       ["LGA 2021 -> LGA 2025 correspondence", "SA2 -> SUA membership (place-of-work data for cities)"],
       "Which LGA (2021 and 2025) each 2021 Mesh Block falls in, which SUA each SA2 belongs to, the SA2 hierarchy "
       "(SA3, SA4, GCCSA, state), and the 2021 Census count of persons and dwellings in each Mesh Block (the weights "
       "for moving 2021 LGA figures onto 2025 LGAs).", {
           "allocation/LGA_2021_AUST.xlsx": f"{ASGS}/allocation-files/LGA_2021_AUST.xlsx",
           "allocation/LGA_2025_AUST.xlsx": f"{ASGS}/allocation-files/LGA_2025_AUST.xlsx",
           "allocation/SUA_2021_AUST.xlsx": f"{ASGS}/allocation-files/SUA_2021_AUST.xlsx",
           "allocation/SA2_2021_AUST.xlsx": f"{ASGS}/allocation-files/SA2_2021_AUST.xlsx",
           "allocation/mesh_block_counts_2021.xlsx":
               "https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx",
       })

# ---------------------------------------------------------------------------------------------------------------------
# Census 2021 DataPacks
source("census_gcp", "Census 2021 General Community Profile (GCP) DataPacks", ABS,
       "https://www.abs.gov.au/census/find-census-data/datapacks", ABS_LICENCE, "2021 Census (10 August 2021)",
       ["Population, age, income, education, occupation, industry, religion, ancestry, language, Indigenous status, "
        "dwellings, internet, commute of the nation, states, capital-city areas, cities (SUA) and LGAs"],
       "The 59 GCP tables (G01-G62) at usual residence, short-header CSVs, one zip per geography, with the metadata "
       "workbook that names every column.", {
           f"census/2021_GCP_{geo}_for_AUS_short-header.zip": f"{DATAPACKS}/2021_GCP_{geo}_for_AUS_short-header.zip"
           for geo in ("AUS", "STE", "GCCSA", "SUA", "LGA")})
source("census_wpp", "Census 2021 Working Population Profile (WPP) DataPacks", ABS,
       "https://www.abs.gov.au/census/find-census-data/datapacks", ABS_LICENCE, "2021 Census",
       ["Jobs by industry and occupation at place of work: City View districts (the QCEW analogue)"],
       "The W tables count employed people where they work. No SUA pack exists, so cities are built from the SA2 "
       "pack with the SA2 -> SUA allocation file.", {
           f"census/2021_WPP_{geo}_for_AUS_short-header.zip": f"{DATAPACKS}/2021_WPP_{geo}_for_AUS_short-header.zip"
           for geo in ("AUS", "STE", "GCCSA", "LGA", "SA2")})
source("census_tsp", "Census 2021 Time Series Profile (TSP) DataPacks", ABS,
       "https://www.abs.gov.au/census/find-census-data/datapacks", ABS_LICENCE, "Censuses 2011, 2016, 2021",
       ["Ten-year change in population, income, education and industry on 2021 boundaries"],
       "2011, 2016 and 2021 Census counts recast onto 2021 geography (tables T01-T35).", {
           f"census/2021_TSP_{geo}_for_AUS_short-header.zip": f"{DATAPACKS}/2021_TSP_{geo}_for_AUS_short-header.zip"
           for geo in ("AUS", "STE", "GCCSA", "LGA")})

# ---------------------------------------------------------------------------------------------------------------------
# Population estimates
source("abs_erp", "Regional population: Estimated Resident Population (ERP)", ABS,
       "https://www.abs.gov.au/statistics/people/population/regional-population/latest-release", ABS_LICENCE,
       "30 June 2001-2025 (Regional population, 2024-25, released 2026)",
       ["Population and growth of the nation, states, LGAs and cities"],
       "ERP on 30 June of each year by LGA (2025 boundaries) with state and national totals, the components of "
       "change by LGA, and the release's data cubes: components by SA2 and LGA for 2024-25, and ERP 2001-2025 by SA2 "
       "and above (incl. GCCSA) and by LGA, SUA, Remoteness Area and electoral divisions.", {
           "erp/erp_lga2025.csv": sdmx("ERP_LGA2025"),
           "erp/erp_comp_lga2025.csv": sdmx("ERP_COMP_LGA2025"),
           "erp/32180DS0002_2024-25.xlsx": f"{REGIONAL_POP}/32180DS0002_2024-25.xlsx",
           "erp/32180DS0003_2001-25.xlsx": f"{REGIONAL_POP}/32180DS0003_2001-25.xlsx",
           "erp/32180DS0004_2001-25.xlsx": f"{REGIONAL_POP}/32180DS0004_2001-25.xlsx",
       })
source("abs_regional", "Data by Region (ABS), LGA 2021 and Main Structure", ABS,
       "https://www.abs.gov.au/statistics/people/people-and-communities/data-region", ABS_LICENCE,
       "2018-2025, latest year per measure",
       ["LGA and state context figures: personal income (ATO), businesses, building approvals, land use, health"],
       "About 1,000 regional indicators by LGA (2021 boundaries) and by state, GCCSA and Australia, as codes; the "
       "measure code list (XML) gives each code's name.", {
           "regional/regional_lga2021.csv": sdmx("ABS_REGIONAL_LGA2021", labels=False, startPeriod=2018),
           "regional/regional_ste_gccsa.csv": sdmx("ABS_REGIONAL_ASGS2021", ".STE+GCCSA+AUS..A", labels=False,
                                                   startPeriod=2018),
           "regional/CL_REGIONAL_MEASURE_2026.xml": f"{ABS_API}/codelist/ABS/CL_REGIONAL_MEASURE_2026",
       })

# ---------------------------------------------------------------------------------------------------------------------
# Economy and labour
source("abs_state_accounts", "Australian National Accounts: State Accounts, 2025-26", ABS,
       "https://www.abs.gov.au/statistics/economy/national-accounts/australian-national-accounts-state-accounts/latest-release",
       ABS_LICENCE, "Financial years 1989-90 to 2025-26",
       ["Gold: Gross State Product and GSP per person", "Industry gross value added by state"],
       "Table 1: GSP of every state, chain volume and current prices. Tables 2-9: expenditure, income and industry "
       "gross value added for each state; table 10 the same for Australia. Tables 12-20: household income per head.", {
           **{f"state_accounts/{name}.xlsx": f"{STATE_ACCOUNTS}/{name}.xlsx" for name in (
               "5220001_Annual_Gross_State_Product_All_States", "5220002_Annual_NSW", "5220003_Annual_VIC",
               "5220004_Annual_QLD", "5220005_Annual_SA", "5220006_Annual_WA", "5220007_Annual_TAS",
               "5220008_Annual_NT", "5220009_Annual_ACT", "5220010_Annual_AUS")},
           **{f"state_accounts/{n}_Annual_Household_{s}.xlsx": f"{STATE_ACCOUNTS}/{n}_Annual_Household_{s}.xlsx"
              for n, s in zip(range(5220012, 5220021), ("NSW", "VIC", "QLD", "SA", "WA", "TAS", "NT", "ACT", "AUS"))},
       })
source("abs_labour_force", "Labour Force, Australia (monthly)", ABS,
       "https://www.abs.gov.au/statistics/labour/employment-and-unemployment/labour-force-australia/latest-release",
       ABS_LICENCE, "January 2015 to October 2026",
       ["Unemployment and participation of the nation and states, by year"],
       "Unemployment rate (M13), participation rate (M12), labour force (M9), unemployed (M6) and employed (M3), "
       "persons aged 15+, original and seasonally adjusted, Australia and the 8 states and territories, monthly.", {
           "labour/lf_states.csv": sdmx("LF", "M3+M6+M9+M12+M13.3.1599.10+20.AUS+1+2+3+4+5+6+7+8.M",
                                        startPeriod="2015-01", endPeriod="2026-10")})
source("dewr_salm", "Small Area Labour Markets (SALM), smoothed LGA estimates", "Department of Employment and "
       "Workplace Relations (DEWR)", "https://www.dewr.gov.au/employment-research/small-area-labour-markets",
       "CC BY 4.0 (Commonwealth of Australia, DEWR)", "Quarterly to June quarter 2026, LGA 2025 boundaries",
       ["Unemployment rate of LGAs and cities"],
       "Smoothed (four-quarter average) unemployment rate, unemployed persons and labour force for each LGA, "
       "quarterly from December quarter 2010.", {
           "labour/salm_lga_asgs2025_jun2026.csv": "https://www.dewr.gov.au/download/17069/"
               "salm-smoothed-lga-datafiles-asgs-2025-june-quarter-2026/43878/"
               "salm-smoothed-lga-datafiles-asgs-2025-june-quarter-2026/csv"})
source("abs_merch_trade", "International merchandise trade by state, country and commodity (SITC)", ABS,
       "https://www.abs.gov.au/statistics/economy/international-trade/international-trade-goods/latest-release",
       ABS_LICENCE, "Calendar year 2025, monthly",
       ["Trade routes: exports and imports of each state by partner country"],
       "Merchandise exports (by state of origin, country of destination) and imports (by state of destination, "
       "country of origin), AUD thousand, SITC total and the ten 1-digit sections, every month of 2025.", {
           "trade/merch_exp_2025.csv": sdmx("MERCH_EXP", "TOT+0+1+2+3+4+5+6+7+8+9..1+2+3+4+5+6+7+8+TOT.M",
                                            startPeriod="2025-01", endPeriod="2025-12"),
           "trade/merch_imp_2025.csv": sdmx("MERCH_IMP", "TOT+0+1+2+3+4+5+6+7+8+9..1+2+3+4+5+6+7+8+TOT.M",
                                            startPeriod="2025-01", endPeriod="2025-12"),
       })

# ---------------------------------------------------------------------------------------------------------------------
# Terrain (as Malaysia)
west, south, east, north = BBOX
source("etopo", "ETOPO1 Global Relief Model", "NOAA National Centers for Environmental Information (via ERDDAP)",
       "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "Public domain",
       f"ETOPO1, every {RELIEF_STRIDE}nd arc-minute", ["Elevation, relief and water depth"],
       f"Elevations and depths from ETOPO1 at every {RELIEF_STRIDE} arc-minutes over the map window.", {
           "relief.csv": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv?altitude"
                         f"%5B({south}):{RELIEF_STRIDE}:({north})%5D%5B({west}):{RELIEF_STRIDE}:({east})%5D"})
source("esri_cover", "Sentinel-2 10m Land Use/Land Cover", "Impact Observatory, Microsoft and Esri",
       "https://livingatlas.arcgis.com/landcover/", "CC BY 4.0", "Latest annual map",
       ["Terrain colours and symbols", "Forest, farmland and built-up shares"],
       "The annual 10 m land-cover map, exported as one ~1.5 km image (the service's 4,000-pixel maximum) and grouped "
       "into the renderer's terrain classes.", {
           "landcover.png": "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/"
                            f"exportImage?bbox={','.join(map(str, BBOX))}&bboxSR=4326&imageSR=4326"
                            f"&size={COVER_SIZE[0]},{COVER_SIZE[1]}&format=png&f=image"})
source("natural_earth", "Natural Earth v5.1.2", "Natural Earth", "https://www.naturalearthdata.com/", "Public domain",
       "v5.1.2 (1:10m)", ["Neighbouring land, lakes, rivers and reefs", "City banner positions", "Roads and rail"],
       "Neighbouring countries (PNG, Indonesia, Timor-Leste, New Zealand), lakes and rivers (global and the more "
       "detailed Australia supplements), reefs, settlements, ports, airports and named regions as GeoJSON; roads and "
       "railroads as shapefiles.", {
           **{f"natural_earth/{layer}.json": f"{EARTH}/geojson/ne_10m_{layer}.geojson" for layer in (
               "admin_0_countries", "lakes", "lakes_australia", "rivers_lake_centerlines", "rivers_australia",
               "reefs", "populated_places", "ports", "airports", "geography_regions_polys",
               "geography_regions_points")},
           **{f"natural_earth/ne_{layer}.{ext}": f"{EARTH}/10m_cultural/ne_10m_{layer}.{ext}"
              for layer in ("roads", "railroads") for ext in ("shp", "dbf")},
       })

# ---------------------------------------------------------------------------------------------------------------------
# Resources
source("ga_power_stations", "Major Power Stations (Electricity Infrastructure)", "Geoscience Australia",
       "https://services.ga.gov.au/gis/rest/services/Electricity_Infrastructure/MapServer/1", "CC BY 4.0",
       "As retrieved (service copyright 2026)", ["Power plants: fuel, technology and capacity"],
       "Every major power station in Australia with primary fuel, technology, generating capacity (MW), status, "
       "owner, state and point.", {
           "resources/ga_major_power_stations.geojson": f"{GA_POWER}?where=1%3D1&outFields=*&outSR=4326&f=geojson"})
source("ga_operating_mines", "Australian Operating Mines Map 2025 (data)", "Geoscience Australia",
       "https://data.gov.au/data/dataset/australian-operating-mines-map-2025", "CC BY 4.0", "Mines operating, being "
       "developed or on care and maintenance as at December 2025", ["Mines and their commodities"],
       "The spreadsheet behind GA's operating mines map: mine name, commodities, state, status and coordinates.", {
           "resources/ga_operating_mines_2025.xlsx": "https://d28rz98at9flks.cloudfront.net/150821/150821_01_0.xlsx"})
ENERGY_SPARQL = """SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?coord) AS ?point) ?kind WHERE {
 VALUES (?class ?kind) { (wd:Q211748 "oil_field") (wd:Q1349805 "gas_field") (wd:Q1569416 "lng_terminal") }
 ?item wdt:P31/wdt:P279* ?class ; wdt:P17 wd:Q408 ; wdt:P625 ?coord .
 OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) = "en") } } GROUP BY ?item ?kind"""
source("wikidata_energy", "Wikidata: oil fields, gas fields and LNG terminals in Australia", "Wikidata contributors",
       "https://www.wikidata.org/", "CC0", "Query result as retrieved", ["Oil, gas and LNG sites"],
       "Items whose country is Australia and that are instances of (subclasses of) oil field, gas field or LNG "
       "terminal, with a point.", {"resources/wikidata_energy_sites.json": sparql(ENERGY_SPARQL)})

# ---------------------------------------------------------------------------------------------------------------------
# Infrastructure
source("ourairports", "OurAirports", "OurAirports (David Megginson)", "https://ourairports.com/data/", "Public domain",
       "As retrieved", ["Airport positions by IATA code"],
       "Airport reference points worldwide (filter iso_country = AU); passenger figures are not in it.", {
           "infrastructure/ourairports.csv": "https://davidmegginson.github.io/ourairports-data/airports.csv"})
source("bitre_airports", "Airport traffic data", "Bureau of Infrastructure and Transport Research Economics (BITRE)",
       "https://www.bitre.gov.au/publications/ongoing/airport_traffic_data", "CC BY 4.0",
       "Calendar years 1985-2025; financial years to 2025-26",
       ["Airports and their hub classes (passengers)"],
       "Domestic, regular-public-transport and international passenger movements and aircraft movements for every "
       "airport with scheduled services, by calendar year and by financial year.", {
           "infrastructure/bitre_airport_traffic_cy_1985-2025.xlsx": f"{BITRE}/WebAirport_CY_1985-2025.xlsx",
           "infrastructure/bitre_airport_traffic_fy_2025-26.xlsx": f"{BITRE}/aviation-airport_traffic_data-202526.xlsx",
       })
source("bitre_sea_freight", "Australian sea freight 2023-24 (tables)", "BITRE",
       "https://www.bitre.gov.au/publications/2025/australian-sea-freight-2023-24", "CC BY 4.0",
       "Financial years 2014-15 to 2023-24", ["Ports: throughput of the largest ports, port calls"],
       "Table zips: chapter 1 (international freight by state and the top ten ports by weight and value), chapter 2 "
       "(coastal freight, top ten coastal ports), chapter 4 (total throughput by state, top ten ports by ten-year "
       "throughput), chapter 5 (port calls by state, top ten ports by calls); plus the 2025 yearbook shipping "
       "workbook.", {
           **{f"infrastructure/asf-2023-24-{c}.zip": f"{BITRE}/asf-2023-24-{c}.zip"
              for c in ("chapter-1", "chapter-2", "chapter-4", "chapter-5", "appendix-c")},
           "infrastructure/bitre-yearbook-2025-07-shipping.xlsx": f"{BITRE}/bitre-yearbook-2025-07-shipping.xlsx",
       })
PORTS_SPARQL = """SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?coord) AS ?point)
 (GROUP_CONCAT(DISTINCT ?typeLabel; separator="|") AS ?types) (SAMPLE(?locode) AS ?unlocode) WHERE {
 ?item wdt:P31/wdt:P279* wd:Q44782 ; wdt:P17 wd:Q408 ; wdt:P625 ?coord .
 OPTIONAL { ?item wdt:P1937 ?locode }
 OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) = "en") }
 OPTIONAL { ?item wdt:P31 ?type . ?type rdfs:label ?typeLabel . FILTER(LANG(?typeLabel) = "en") } } GROUP BY ?item"""
source("wikidata_ports", "Wikidata: ports in Australia", "Wikidata contributors", "https://www.wikidata.org/", "CC0",
       "Query result as retrieved", ["Port positions"],
       "Items that are (subclasses of) port, country Australia, with a point and UN/LOCODE where recorded.",
       {"infrastructure/wikidata_ports.json": sparql(PORTS_SPARQL)})
MILITARY_SPARQL = """SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?coord) AS ?point)
 (GROUP_CONCAT(DISTINCT ?typeLabel; separator="|") AS ?types) (GROUP_CONCAT(DISTINCT ?opLabel; separator="|") AS ?operators)
 (MIN(?opened) AS ?inception) (MAX(?closed) AS ?dissolved) WHERE {
 { ?item wdt:P137 ?op0 . VALUES ?op0 { wd:Q625657 wd:Q781360 wd:Q741691 wd:Q823635 } }
 UNION { ?item wdt:P31/wdt:P279* ?root . VALUES ?root { wd:Q245016 wd:Q695850 wd:Q1324633 wd:Q18691599 } }
 ?item wdt:P17 wd:Q408 ; wdt:P625 ?coord .
 OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) = "en") }
 OPTIONAL { ?item wdt:P31 ?type . ?type rdfs:label ?typeLabel . FILTER(LANG(?typeLabel) = "en") }
 OPTIONAL { ?item wdt:P137 ?op . ?op rdfs:label ?opLabel . FILTER(LANG(?opLabel) = "en") }
 OPTIONAL { ?item wdt:P571 ?opened } OPTIONAL { ?item wdt:P576 ?closed } } GROUP BY ?item"""
source("wikidata_military", "Wikidata: defence bases in Australia", "Wikidata contributors", "https://www.wikidata.org/",
       "CC0", "Query result as retrieved", ["Military bases (Encampment)"],
       "Items in Australia with a point that are operated by the ADF, Army, RAN or RAAF, or are (subclasses of) "
       "military base, air base, naval base or military facility; types, operators, inception and dissolution.",
       {"military/wikidata_defence_sites.json": sparql(MILITARY_SPARQL)})

# ---------------------------------------------------------------------------------------------------------------------
# Wonders, parks, universities, disasters
source("capad_terrestrial", "Collaborative Australian Protected Areas Database (CAPAD) 2024, terrestrial",
       "Department of Climate Change, Energy, the Environment and Water (DCCEEW)",
       "https://gis.environment.gov.au/gispubmap/rest/services/ogc_services/CAPAD/MapServer/0", "CC BY 4.0",
       "30 June 2024", ["National parks and protected-area shares", "Park wonders"],
       "Every terrestrial protected area (attributes and centroid, no geometry, in pages of 3,000), and the polygons "
       "of national parks (TYPE starting 'National Park'), generalised to 0.005 degrees.", {
           **{f"parks/capad2024_terrestrial_attributes_{i}.json":
                  f"{CAPAD}?where=1%3D1&outFields=*&returnGeometry=false&orderByFields=OBJECTID"
                  f"&resultOffset={i * CAPAD_PAGE}&resultRecordCount={CAPAD_PAGE}&f=json"
              for i in range(-(-CAPAD_FEATURES // CAPAD_PAGE))},
           "parks/capad2024_national_parks.geojson":
               f"{CAPAD}?where={NATIONAL_PARKS}&outFields=PA_ID,PA_PID,NAME,TYPE,IUCN,GIS_AREA,"
               "GAZ_AREA,STATE,AUTHORITY,LONGITUDE,LATITUDE&returnGeometry=true&outSR=4326&maxAllowableOffset=0.005"
               "&geometryPrecision=4&f=geojson",
       })
VISITORS_SPARQL = """SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?coord) AS ?point)
 (GROUP_CONCAT(DISTINCT ?typeLabel; separator="|") AS ?types) ?visitors ?year WHERE {
 ?item wdt:P17 wd:Q408 ; p:P1174 ?s . ?s ps:P1174 ?visitors . OPTIONAL { ?s pq:P585 ?year }
 OPTIONAL { ?item wdt:P625 ?coord }
 OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) = "en") }
 OPTIONAL { ?item wdt:P31 ?type . ?type rdfs:label ?typeLabel . FILTER(LANG(?typeLabel) = "en") } }
 GROUP BY ?item ?visitors ?year"""
source("wikidata_visitors", "Wikidata: visitors per year of Australian places", "Wikidata contributors",
       "https://www.wikidata.org/", "CC0", "Query result as retrieved", ["Park and landmark wonders by visitors"],
       "Every visitors-per-year statement (P1174, with its point-in-time year) on items in Australia: parks, museums, "
       "galleries, landmarks. Sparse: no national series of park visits exists.",
       {"wonders/wikidata_visitors.json": sparql(VISITORS_SPARQL)})
WHS_SPARQL = """SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?coord) AS ?point) (SAMPLE(?whc) AS ?whc_id)
 (MIN(?start) AS ?inscribed) (GROUP_CONCAT(DISTINCT ?critLabel; separator="|") AS ?criteria)
 (GROUP_CONCAT(DISTINCT ?inLabel; separator="|") AS ?located_in) WHERE {
 ?item p:P1435 ?h . ?h ps:P1435 wd:Q9259 . OPTIONAL { ?h pq:P580 ?start }
 ?item wdt:P17 wd:Q408 .
 OPTIONAL { ?item wdt:P757 ?whc } OPTIONAL { ?item wdt:P625 ?coord }
 OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) = "en") }
 OPTIONAL { ?item wdt:P2614 ?crit . ?crit rdfs:label ?critLabel . FILTER(LANG(?critLabel) = "en") }
 OPTIONAL { ?item wdt:P131 ?in . ?in rdfs:label ?inLabel . FILTER(LANG(?inLabel) = "en") } } GROUP BY ?item"""
source("wikidata_world_heritage", "Wikidata: UNESCO World Heritage Sites in Australia", "Wikidata contributors "
       "(from the UNESCO World Heritage List)", "https://whc.unesco.org/en/statesparties/au", "CC0",
       "Inscriptions to 2025", ["World Heritage wonders"],
       "Items with heritage designation World Heritage Site (P1435 = Q9259) in Australia: WHC id, inscription date, "
       "criteria, point. whc.unesco.org itself refuses automated requests (Cloudflare challenge).",
       {"wonders/wikidata_world_heritage.json": sparql(WHS_SPARQL)})
UNIVERSITY_SPARQL = """SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?coord) AS ?point)
 (GROUP_CONCAT(DISTINCT ?typeLabel; separator="|") AS ?types) (MIN(?founded) AS ?inception) (SAMPLE(?ror) AS ?ror_id)
 (SAMPLE(?students) AS ?student_count) WHERE {
 ?item wdt:P31/wdt:P279* wd:Q3918 ; wdt:P17 wd:Q408 .
 OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item wdt:P571 ?founded } OPTIONAL { ?item wdt:P6782 ?ror }
 OPTIONAL { ?item wdt:P2196 ?students }
 OPTIONAL { ?item rdfs:label ?label . FILTER(LANG(?label) = "en") }
 OPTIONAL { ?item wdt:P31 ?type . ?type rdfs:label ?typeLabel . FILTER(LANG(?typeLabel) = "en") } } GROUP BY ?item"""
source("wikidata_universities", "Wikidata: universities in Australia", "Wikidata contributors",
       "https://www.wikidata.org/", "CC0", "Query result as retrieved", ["University positions"],
       "Items that are (subclasses of) university with country Australia: point, founding year, ROR id.",
       {"wonders/wikidata_universities.json": sparql(UNIVERSITY_SPARQL)})
source("herdc_income", "Research and development income time series (HERDC), 1992-2024", "Australian Government "
       "Department of Education", "https://www.education.gov.au/research-block-grants/resources/research-income-time-series",
       "CC BY 4.0 (Commonwealth of Australia)", "Calendar years 1992-2024 (released December 2025)",
       ["Research-university wonders (ranked by research income)"],
       "Research income of every higher education provider by year and HERDC category (1 competitive grants, 2 other "
       "public sector, 3 industry and other, 4 CRC), AUD.", {
           "wonders/herdc_research_income_1992-2024.xlsx": "https://www.education.gov.au/download/3974/"
               "research-and-development-income-time-series/43586/research-income-time-seris/xlsx"})
source("nema_drfa", "DRFA Activation History by LGA", "National Emergency Management Agency (NEMA)",
       "https://data.gov.au/data/dataset/drfa-activation-history-by-lga", "CC BY 2.5 AU", "2006 to 11 August 2026",
       ["Disasters by LGA and state"],
       "Every activation of the Disaster Recovery Funding Arrangements (and NDRRA before 2018) by LGA: event, hazard "
       "type, dates, state and LGA.", {
           "disasters/drfa_activation_history_2026-08-11.csv":
               "https://data.gov.au/data/dataset/10ba7303-e3af-41b4-98b5-e04db77caea8/resource/"
               "ada7908b-afe6-48f3-966b-789aa26c1391/download/drfa_activation_history_by_location_2026_august_11.csv"})


# ---------------------------------------------------------------------------------------------------------------------
def headers_for(url):
    return {"User-Agent": BROWSER_UA} if urlsplit(url).hostname in BROWSER_HOSTS else None


def download_inputs(force=False):
    for _, files in INPUTS.values():
        for name, url in files.items():
            download(SOURCE_ID, url, name, force=force, timeout=900, headers=headers_for(url), expect_binary=True)


def verify():
    """Open every cached file and check it is the kind of file its name says (not an HTML error page)."""
    problems = []
    for _, files in INPUTS.values():
        for name in files:
            path = SOURCE_DIR / name
            if not path.exists():
                problems.append(f"missing: {name}")
                continue
            head = path.read_bytes()[:512].lstrip().lower()
            try:
                if head.startswith((b"<!doctype html", b"<html")):
                    raise ValueError("an HTML page")
                if name.endswith((".zip", ".xlsx")):
                    with zipfile.ZipFile(path) as z:
                        if z.testzip() is not None:
                            raise ValueError("a corrupt zip")
                elif name.endswith((".json", ".geojson")):
                    data = json.loads(path.read_text(encoding="utf8"))
                    if "error" in data:
                        raise ValueError(f"an error response: {data['error']}")
                    paged = "_attributes_" in name and len(data.get("features", [])) == CAPAD_PAGE  # a full page
                    if not paged and (data.get("exceededTransferLimit")
                                      or data.get("properties", {}).get("exceededTransferLimit")):
                        raise ValueError("a truncated ArcGIS page")
                elif name.endswith(".png") and not head.startswith(b"\x89png"):
                    raise ValueError("not a PNG")
                elif name.endswith(".pdf") and not head.startswith(b"%pdf"):
                    raise ValueError("not a PDF")
            except Exception as exc:  # noqa: BLE001 - report every bad file
                problems.append(f"{name}: {exc}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="download again even when cached")
    parser.add_argument("--verify", action="store_true", help="only check the cached files")
    args = parser.parse_args()
    if not args.verify:
        download_inputs(force=args.force)
    problems = verify()
    total = sum((SOURCE_DIR / n).stat().st_size for _, f in INPUTS.values() for n in f if (SOURCE_DIR / n).exists())
    print(f"{sum(len(f) for _, f in INPUTS.values())} files, {total / 1e6:.0f} MB in {SOURCE_DIR}")
    for p in problems:
        print("  PROBLEM", p)
    raise SystemExit(1 if problems else 0)


if __name__ == "__main__":
    main()
