"""Phase A for the Sri Lanka edition: every raw input, declared and downloaded.

Each input is declared with source(...) in the same shape as pipeline/malaysia.py (id, title, publisher, homepage,
licence, vintage, used_for, description, {file: url}), so the Phase B build can turn INPUTS into sources.json exactly as
malaysia.record_provenance() does. download_inputs() fetches every file into data/raw/srilanka/ and records it in
that folder's manifest.json. docs/SRILANKA_INPUTS.md describes every file: fields, codes, joins, samples and gaps.

Tables that are only published as PDF are turned into CSV by pipeline/srilanka_extract.py (data/raw/srilanka/extracted/).

    uv run --group build python -m pipeline.srilanka_inputs [--force] [--verify]
    uv run --group build python -m pipeline.srilanka_extract
"""

from __future__ import annotations

import argparse
import json
import zipfile
from urllib.parse import quote

from .core.fetch import download
from .core.paths import RAW

SOURCE_ID = "srilanka"
SOURCE_DIR = RAW / SOURCE_ID
# lon/lat window for relief and land cover: Sri Lanka (79.5-81.9 E, 5.9-9.85 N) with ~60-80 km of sea and the tip of
# southern India (Rameswaram, Point Calimere) around it. Phase B can crop; it cannot widen without a refetch.
BBOX = (78.4, 5.2, 82.6, 10.6)
EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2"
HDX = "https://data.humdata.org/dataset"
HOT = "https://production-raw-data-api.s3.amazonaws.com/ISO3/LKA"
DCS = "Department of Census and Statistics (DCS), Sri Lanka"
DCS_LICENCE = "Government of Sri Lanka publication (no open licence stated; reuse with credit to DCS)"
STATS = "https://www.statistics.gov.lk"
# A browser User-Agent: several .gov.lk hosts answer the pipeline's default agent with 403 or an HTML error page.
BROWSER = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                         "Chrome/131.0 Safari/537.36"}

INPUTS = {}
HEADERS = {}  # file name -> extra request headers (hosts that refuse the default agent)


def source(key, title, publisher, homepage, license, vintage, used_for, description, files, headers=None):
    INPUTS[key] = ({"id": key, "title": title, "publisher": publisher, "homepage": homepage, "license": license,
                    "description": description, "used_for": used_for, "vintage": vintage}, files)
    for name in files:
        if headers:
            HEADERS[name] = headers


def sparql(query):
    """A Wikidata query service URL that returns JSON for `query` (the query is in the URL, so a rerun repeats it)."""
    return "https://query.wikidata.org/sparql?format=json&query=" + quote(" ".join(query.split()))


# ------------------------------------------------------------------------------------------------ boundaries
source("cod_ab", "Sri Lanka subnational administrative boundaries (COD-AB), version 03",
       "OCHA Regional Office for Asia and the Pacific, from the Survey Department of Sri Lanka, via HDX",
       f"{HDX}/cod-ab-lka", "CC BY-IGO", "Boundaries of 2022 (reviewed 30 October 2025)",
       ["Province, district and DS division of every hex", "Name and P-code joins for every statistical table"],
       "Polygons of the 9 provinces (admin 1), 25 districts (admin 2), 339 Divisional Secretariat divisions (admin 3) "
       "and 14,043 Grama Niladhari divisions (admin 4), with OCHA P-codes and English, Sinhala and Tamil names; and the "
       "same attribute tables as a workbook.", {
           "cod_ab/lka_admin_boundaries.geojson.zip":
               f"{HDX}/0bedcaf3-88cd-4591-b9d5-5d3220e26abf/resource/ac173fa4-dd42-4be4-aaed-a2e445525865/download/"
               "lka_admin_boundaries.geojson.zip",
           "cod_ab/lka_admin_boundaries.xlsx":
               f"{HDX}/0bedcaf3-88cd-4591-b9d5-5d3220e26abf/resource/89f5e8ba-4385-48ad-a328-2006ab717ab3/download/"
               "lka_admin_boundaries.xlsx"})
source("cod_ps", "Sri Lanka subnational population statistics (COD-PS)", "OCHA ROAP and UNFPA, from DCS, via HDX",
       f"{HDX}/cod-ps-lka", "CC BY-IGO", "2023 projections (and the 2022 v2 workbook)",
       ["Population by age and sex at P-code level (a cross-check and fallback)"],
       "Population by sex and five-year age group for the nation, provinces and districts with OCHA P-codes; the 2022 "
       "workbook also carries DS divisions.", {
           "cod_ps/lka_admpop_adm1_2023.csv":
               f"{HDX}/e982aec3-478e-4910-ae5c-072ae2cf6933/resource/62dbf08d-a2bb-42bd-bdb5-aa5b6903ea98/download/"
               "lka_admpop_adm1_2023.csv",
           "cod_ps/lka_admpop_adm2_2023.csv":
               f"{HDX}/e982aec3-478e-4910-ae5c-072ae2cf6933/resource/4405f46a-e4b3-4778-9290-131613a7ce71/download/"
               "lka_admpop_adm2_2023.csv",
           "cod_ps/lka_admpop_2022_v2.xlsx":
               f"{HDX}/e982aec3-478e-4910-ae5c-072ae2cf6933/resource/5e43e0da-675e-4efd-978c-3fa9a10c724e/download/"
               "lka_admpop_2022_v2.xlsx"})

# ------------------------------------------------------------------------------------------- relief and cover
# ETOPO 2022 at 15 arc-seconds (~460 m) through NCEI's OPeNDAP server: one tile (N15E075 spans 0-15 N, 75-90 E,
# 3600 x 3600 cells, cell centres at (i + 0.5) / 240 degrees), cut to BBOX by index. ETOPO1 (1', ~1.8 km) via ERDDAP
# as Malaysia uses it is kept as well, in Malaysia's exact CSV shape.
_LAT0, _LAT1 = round(BBOX[1] * 240), round(BBOX[3] * 240) - 1
_LON0, _LON1 = round((BBOX[0] - 75) * 240), round((BBOX[2] - 75) * 240) - 1
source("etopo2022", "ETOPO 2022 Global Relief Model, 15 arc-second surface elevation",
       "NOAA National Centers for Environmental Information (NCEI)",
       "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "Public domain", "ETOPO 2022 v1, 15 arc-seconds",
       ["Elevation, relief and water depth of every hex"],
       "Surface elevation and sea depth (m) every 15 arc-seconds over BBOX, as OPeNDAP ASCII.", {
           "relief15s.ascii":
               "https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/15s/15s_surface_elev_netcdf/"
               f"ETOPO_2022_v1_15s_N15E075_surface.nc.ascii?z%5B{_LAT0}:1:{_LAT1}%5D%5B{_LON0}:1:{_LON1}%5D"})
source("etopo", "ETOPO1 Global Relief Model", "NOAA National Centers for Environmental Information (via ERDDAP)",
       "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "Public domain", "ETOPO1, 1 arc-minute",
       ["Fallback elevation (Malaysia's exact format)"], "Elevations and depths from ETOPO1 at every arc-minute.", {
           "relief.csv": "https://coastwatch.pfeg.noaa.gov/erddap/griddap/etopo180.csv?altitude"
                         f"%5B({BBOX[1]}):1:({BBOX[3]})%5D%5B({BBOX[0]}):1:({BBOX[2]})%5D"})
# The 2025 annual map (time = 2025-01-01 .. 2025-12-31 in epoch ms), 3111 x 4000 px (the service's limit is 4000), so
# one pixel is 0.00135 degrees (~150 m).
source("esri_cover", "Sentinel-2 10m Land Use/Land Cover, 2025", "Impact Observatory, Microsoft and Esri",
       "https://livingatlas.arcgis.com/landcover/", "CC BY 4.0", "2025 annual map",
       ["Terrain colours and symbols", "Forest, farmland and built-up shares"],
       "The annual 10 m land-cover map for 2025, exported as one ~150 m image over BBOX, in Esri's legend colours. "
       "Tea, rubber and coconut estates are mostly classed as trees by this map.", {
           "landcover.png": "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/"
                            f"exportImage?bbox={','.join(map(str, BBOX))}&bboxSR=4326&imageSR=4326&size=3111,4000"
                            "&time=1735689600000,1767225599000&format=png&f=image"})

# ---------------------------------------------------------------------------------------------- natural earth
source("natural_earth", "Natural Earth v5.1.2", "Natural Earth", "https://www.naturalearthdata.com/", "Public domain",
       "v5.1.2 (1:10m)", ["Neighbouring land (India), lakes, rivers, coast", "City banner positions", "Roads and rail"],
       "Countries (India is the neighbour), first-level divisions (Tamil Nadu), coastline, lakes, rivers, settlements, "
       "ports, airports, roads and railroads at 1:10m.", {
           **{f"ne/{layer}.json": f"{EARTH}/geojson/ne_10m_{layer}.geojson"
              for layer in ("admin_0_countries", "admin_1_states_provinces", "coastline", "lakes",
                            "rivers_lake_centerlines", "populated_places", "ports", "airports", "minor_islands",
                            "geography_marine_polys")},
           **{f"ne/ne_10m_{layer}.{ext}": f"{EARTH}/10m_cultural/ne_10m_{layer}.{ext}"
              for layer in ("roads", "railroads") for ext in ("shp", "dbf")}})

# ------------------------------------------------------------------------------------------ OpenStreetMap (HOT)
source("hot_osm", "OpenStreetMap exports for Sri Lanka (HOT Export Tool)", "OpenStreetMap contributors, via the "
       "Humanitarian OpenStreetMap Team on HDX", f"{HDX}/hotosm_lka_roads", "ODbL 1.0", "Export of 2026-11-03",
       ["Roads, rail, rivers", "Town and village points", "Ports and airports", "Cultural sites"],
       "OSM features of Sri Lanka by theme. Roads are GeoParquet (WKB geometry; read with duckdb, in the build group); "
       "pipeline/srilanka_extract.py keeps the main classes as GeoJSON. The other themes are zipped GeoJSON.", {
           "osm/roads.parquet": f"{HOT}/_layers/osm/roads.parquet",
           **{f"osm/hotosm_lka_{theme}_osm_geojson.zip": f"{HOT}/{theme}/hotosm_lka_{theme}_osm_geojson.zip"
              for theme in ("railways", "waterways", "airports", "sea_ports", "populated_places", "cultural_places")}})
source("survey_dept_250k", "Sri Lanka 1:250,000 railways and lakes/reservoirs", "Survey Department of Sri Lanka, via HDX",
       f"{HDX}/sri-lanka-railways", "Other (HDX: see dataset page)", "2012",
       ["Official rail lines", "Tanks and reservoirs (the ancient irrigation tanks)"],
       "Survey Department 1:250k railway lines and lake/reservoir polygons as shapefiles.", {
           "survey/lka_rlwl_250k_sdlka.zip":
               f"{HDX}/c3a49f85-e7c4-4213-a061-72ebb52a1fb4/resource/5b899339-2cf7-4c6a-90e1-aa7dce112968/download/"
               "lka_rlwl_250k_sdlka.zip",
           "survey/lka_lakeresa_lake_250k_sdlka.zip":
               f"{HDX}/083cdbe8-8b22-4a7e-8bcd-e710f1e7b101/resource/0b9bd702-dd50-4416-a952-c6805464839f/download/"
               "lka_lakeresa_lake_250k_sdlka.zip"})

# ------------------------------------------------------------------------------------------------- airports
source("ourairports", "OurAirports", "OurAirports (David Megginson)", "https://ourairports.com/data/", "Public domain",
       "As retrieved", ["Airport positions by IATA code"],
       "Airport reference points for the whole world (filter iso_country = LK, and IN for the neighbours).",
       {"ourairports.csv": "https://davidmegginson.github.io/ourairports-data/airports.csv"})

# --------------------------------------------------------------------------------------------- power plants
source("wri_plants", "Global Power Plant Database v1.3.0", "World Resources Institute",
       "https://datasets.wri.org/datasets/global-power-plant-database", "CC BY 4.0", "v1.3.0 (2021; capacity as of 2019)",
       ["Power plants with fuel and capacity"],
       "Every power plant in the database (filter country = LKA): name, capacity (MW), primary fuel, coordinates, "
       "owner and, for some, generation estimates.", {
           "wri_plants.csv": "https://raw.githubusercontent.com/wri/global-power-plant-database/"
                             "7a91cfbb2a4e272597acbc00506d61fc1ec73b3d/output_database/global_power_plant_database.csv"})

# -------------------------------------------------------------------------------------------- census 2024
# The census pages link to extensionless paths under Population/StaticalInformation/CPH2024/ that answer with the
# workbook itself (the PDFs live under Resource/en/Population/CPH_2024/). Unknown paths answer HTTP 200 with a tiny
# HTML "page not found" page, which download() refuses (Content-Type text/html) and verify() catches by content.
CPH24 = f"{STATS}/Population/StaticalInformation/CPH2024"
source("census2024", "Census of Population and Housing 2024: district and DS division tables (Excel)", DCS,
       f"{STATS}/Population/StaticalInformation/CPH2024", DCS_LICENCE, "Census 2024 (census day 2024; final results 2025)",
       ["Population, age, sex of every DS division", "Ethnicity and religion (context only)", "Housing and amenities",
        "Urban/rural/estate sector and MC/UC/PS split (cities)"],
       "Final 2024 census tables as Excel. PopulationA A1-A4 are by district (sex and age bands, ethnicity, religion, "
       "migrants); A5-A7 are by DS division (sex and age bands, ethnicity, religion); the single-year-of-age workbook "
       "is by district and DS division; HousingA A1-A16 are housing tables (A9-A16 by DS division); HH_DS and OHU_DS "
       "are households and occupied housing units by DS division (.xls, BIFF); the GN-level workbooks give every "
       "Grama Niladhari division's population by local-government area (MC/UC/PS) and by sector. The census report "
       "PDF holds the analytical tables (education Table 7.7 with 2012, literacy, digital literacy).", {
           **{f"census2024/PopulationA_A{n}.xlsx": f"{CPH24}/PopulationA/A{n}" for n in range(1, 8)},
           **{f"census2024/HousingA_A{n}.xlsx": f"{CPH24}/HousingA/A{n}" for n in range(1, 17)},
           "census2024/single_year_age_by_district_ds_sex.xlsx":
               f"{CPH24}/Population_distribution_by_Single_years_of_age_District_Divisional_SecretaryDivision_and_Sex",
           "census2024/HH_DS.xls": f"{CPH24}/HH_DS_excel",
           "census2024/OHU_DS.xls": f"{CPH24}/OHU_DS_excel",
           "census2024/Population_Tables.xlsx": f"{CPH24}/Population_Tables",
           "census2024/Housing_Tables.xlsx": f"{CPH24}/Housing_Tables",
           "census2024/GN_population_by_local_government_area.xlsx":
               f"{CPH24}/GNLevel/GN_Level_Population_by_Local_Government_Area",
           "census2024/GN_population_by_sector.xlsx": f"{CPH24}/GNLevel/GN_Level_Population_by_Sector",
           "census2024/CPH2024_Final_Eng.pdf": f"{STATS}/Resource/en/Population/CPH_2024/CPH2024_Final_Eng.pdf"},
       headers=BROWSER)

# ---------------------------------------------------------------------- Statistical Abstract (census 2012 etc.)
AB24, AB25 = f"{STATS}/abstract2024", f"{STATS}/abstract2025"
source("abstract", "Statistical Abstract of Sri Lanka 2024 and 2025 (selected tables)", DCS,
       f"{STATS}/Publication/Abstract", DCS_LICENCE, "Abstract 2024 (census 2012 tables) and Abstract 2025",
       ["Land area by DS division", "2012 census population by DS division and by MC/UC (cities, growth)",
        "Municipal and urban councils (city list)", "Poverty by district", "Tea, rubber, coconut and paddy by district",
        "Education attainment 2012"],
       "Trilingual PDF tables: 1.2 land area by province, district and DS division; 2.4 population of municipal and urban councils (census 2012); 2.7 population by DS "
       "division (census 2012); 14.2b education attainment by district (census 2012); 15.1 municipal councils and "
       "15.2 urban councils (local authorities); 4.6 poverty headcount ratio by district and survey; 4.7 share of "
       "poor households by district; 5.2 tea, rubber and coconut extent by district (agricultural census years); 5.4 "
       "paddy extent sown and harvested by district; 5.20 paddy production by district.", {
           "abstract/1.2_land_area_ds.pdf": f"{AB24}/CHAP1/1.2.pdf",
           "abstract/2.4_mc_uc_population_2012.pdf": f"{AB24}/CHAP2/2.4.pdf",
           "abstract/2.7_ds_population_2012.pdf": f"{AB24}/CHAP2/2.7.pdf",
           "abstract/14.2b_education_district_2012.pdf": f"{AB24}/CHAP14/14.2b.pdf",
           "abstract/15.1_municipal_councils.pdf": f"{AB24}/CHAP15/15.1.pdf",
           "abstract/15.2_urban_councils.pdf": f"{AB24}/CHAP15/15.2.pdf",
           "abstract/4.6_poverty_headcount_district.pdf": f"{AB25}/CHAP4/4.6.pdf",
           "abstract/4.7_poor_households_district.pdf": f"{AB25}/CHAP4/4.7.pdf",
           "abstract/5.2_tea_rubber_coconut_district.pdf": f"{AB25}/CHAP5/5.2.pdf",
           "abstract/5.4_paddy_extent_district.pdf": f"{AB25}/CHAP5/5.4.pdf",
           "abstract/5.20_paddy_production_district.pdf": f"{AB25}/CHAP5/5.20.pdf"},
       headers=BROWSER)

VITAL = f"{STATS}/Resource/en/Population/Vital_Statistics"
source("midyear_population", "Mid-year population estimates by district and sex", DCS,
       f"{STATS}/Population/StaticalInformation/VitalStatistics", DCS_LICENCE,
       "2014-2024 (2012-census based); 2025-2026 provisional (2024-census based)",
       ["Current population of every district", "Population growth"],
       "Estimated mid-year population (thousands) by district and sex, one PDF for 2014-2024 and one for 2025-2026.", {
           "population/midyear_district_sex_2014-2024.pdf":
               f"{VITAL}/Mid-year_population_by_district_and_sex_2014_2024.pdf",
           "population/midyear_district_sex_2025-2026.pdf":
               f"{VITAL}/Mid-year_population_by_district_and_sex_2025-2026.pdf"},
       headers=BROWSER)

# ----------------------------------------------------------------------------------------- economy and labour
CBSL = "https://www.cbsl.gov.lk/sites/default/files/cbslweb_documents"
source("cbsl_pgdp", "Provincial Gross Domestic Product and GDP by industrial origin", "Central Bank of Sri Lanka (CBSL)",
       "https://www.cbsl.gov.lk/en/statistics/economic-indicators/provincial-gdp", "CBSL terms (free reuse with credit)",
       "Provincial GDP 2019-2024 (released December 2025); national GDP by activity to 2025",
       ["Gold: GDP of every province, by agriculture, industry and services", "National GDP by activity"],
       "Provincial GDP at current market prices (Rs. million) for the 9 provinces by Agriculture, Industry, Services "
       "(and taxes less subsidies), 2019-2024; the press release with the 2024 shares; national GDP by industrial "
       "origin at current market prices.", {
           "economy/PGDP_current_market_price_20250205.xlsx":
               f"{CBSL}/statistics/sheets/PGDP_Current_Market_Price_20250205_e.xlsx",
           "economy/pgdp_2024_press_release.pdf": f"{CBSL}/press/pr/press_20251222_pgdp_2024_e.pdf.pdf",
           "economy/GDP_by_industrial_origin_current_20260921.xlsx":
               f"{CBSL}/statistics/sheets/GDP_by_Industrial_Origin_at_Current_Market_Prices_20260921_e.xlsx"},
       headers=BROWSER)
WB = "https://api.worldbank.org/v2/country/LKA/indicator"
source("world_bank", "World Development Indicators: Sri Lanka", "World Bank", "https://data.worldbank.org/country/LK",
       "CC BY 4.0", "As retrieved (annual series to 2025)", ["National totals for scale (GDP in LKR and USD, population, "
       "unemployment)"],
       "World Bank API JSON for GDP in current LKR and USD, total population and ILO-modelled unemployment.",
       {f"worldbank/{ind}.json": f"{WB}/{ind}?format=json&per_page=100"
        for ind in ("NY.GDP.MKTP.CN", "NY.GDP.MKTP.CD", "SP.POP.TOTL", "SL.UEM.TOTL.ZS")})
source("lfs", "Sri Lanka Labour Force Survey Annual Report 2025 (and 2024)", DCS,
       f"{STATS}/LabourForce/StaticalInformation/AnnualReports", DCS_LICENCE, "2025 (and 2024)",
       ["Unemployment by district and province", "Employment by industry (citizens and districts)", "Occupations"],
       "Annual LFS reports (PDF). 2025: Table 4.2 share employed by major industry by district; 5.3 unemployment rate "
       "by district; 5.6 by province; 13 employment by sector by district; 14 occupation (ISCO-08) by province; 15 "
       "industry (ISIC Rev. 4) by province.", {
           "labour/LFS2025.pdf": f"{STATS}/Resource/en/LabourForce/Annual_Reports/LFS2025.pdf",
           "labour/LFS2024.pdf": f"{STATS}/Resource/en/LabourForce/Annual_Reports/LFS2024.pdf"},
       headers=BROWSER)
source("hies", "Household Income and Expenditure Survey 2019: final results", DCS,
       f"{STATS}/IncomeAndExpenditure/StaticalInformation", DCS_LICENCE, "HIES 2019",
       ["Household income of every district"],
       "HIES 2019 final results (PDF); Table 01 gives mean and median monthly household income by district.",
       {"income/HIES2019_final_results.pdf":
            f"{STATS}/Resource/en/IncomeAndExpenditure/HouseholdIncomeandExpenditureSurvey2019FinalResults.pdf"},
       headers=BROWSER)
PADDY = f"{STATS}/Resource/en/Agriculture/paddystatistics/PaddyStatsPages"
source("paddy", "Paddy statistics: Yala 2025 and Maha 2025/2026", DCS, f"{STATS}/Agriculture/StaticalInformation/"
       "PaddyStatistics", DCS_LICENCE, "Yala 2025, Maha 2025/26", ["Rice harvest of every district (latest seasons)"],
       "Extent sown and harvested, yield and production by district for the two latest seasons (PDF, metric units).", {
           "agriculture/paddy_yala_2025.pdf": f"{PADDY}/Yala2025Metric.pdf",
           "agriculture/paddy_maha_2025_2026.pdf": f"{PADDY}/2025_2026Maha_Metric.pdf"},
       headers=BROWSER)

# --------------------------------------------------------------------------------------------- infrastructure
source("sltda", "Annual Statistical Report 2023", "Sri Lanka Tourism Development Authority (SLTDA)",
       "https://www.sltda.gov.lk/en/annual-statistical-report", "SLTDA (government publication, reuse with credit)",
       "2023", ["Visitors to cultural sites and wildlife parks (wonders)", "Hotel rooms by district"],
       "Tourism statistics: Table 4 arrivals by port of entry, Table 11 rooms by district, Table 18b foreign and local "
       "visitors to Central Cultural Fund sites (Sigiriya, Polonnaruwa, Dambulla, Galle...), Table 21a visitors and "
       "revenue of national parks.",
       {"tourism/SLTDA_Annual_Statistical_Report_2023.pdf":
            "https://www.sltda.gov.lk/storage/common_media/Annual_Statistical_Report_2023.pdf"}, headers=BROWSER)
source("slpa", "Sri Lanka Ports Authority Annual Report 2024", "Sri Lanka Ports Authority (SLPA)",
       "https://www.slpa.lk/annual-reports", "SLPA (government publication, reuse with credit)", "2024",
       ["Port throughput (Colombo, Galle, Trincomalee, Hambantota, Kankesanthurai, Oluvil)"],
       "Annual report (PDF): ship arrivals per port, Colombo container throughput (TEU) by terminal, cargo handled.",
       {"ports/SLPA_annual_report_2024.pdf": "https://www.slpa.lk/uploads/article_attachment/annual-report-2024.pdf"},
       headers=BROWSER)
UGC = "https://www.ugc.ac.lk/downloads/statistics/stat_2024"
source("ugc", "Sri Lanka University Statistics 2024", "University Grants Commission (UGC)",
       "https://www.ugc.ac.lk/en/statistics.html", "UGC (government publication, reuse with credit)", "2024",
       ["University wonders and campus points (students and academic staff per university)"],
       "Chapter 3 (student enrolment per university and faculty, Table 3-02) and Chapter 5 (academic staff per "
       "university, Table 5-03a) of the annual statistics.", {
           "universities/ugc_2024_chapter3_students.pdf": f"{UGC}/Chapter%203.pdf",
           "universities/ugc_2024_chapter5_staff.pdf": f"{UGC}/Chapter%205.pdf"}, headers=BROWSER)
source("ceb", "Sales and Generation Data Book 2024", "Ceylon Electricity Board (CEB)",
       "https://www.ceb.lk/publication-media/statistical-reports/en", "CEB (government publication, reuse with credit)",
       "2024", ["Power stations: capacity, type, commissioning year"],
       "CEB data book (PDF): CEB hydro, thermal and wind stations with capacity (MW) and year, private (IPP) thermal "
       "and renewable plants, installed capacity and generation by source.",
       {"power/CEB_sales_generation_data_book_2024.pdf":
            "https://www.ceb.lk/front_img/img_reports/1763693515Sales_and_Generation_Data_Book_2024.pdf"},
       headers=BROWSER)
USGS = "https://pubs.usgs.gov/myb/vol3"
source("usgs_minerals", "USGS Minerals Yearbook: The Mineral Industry of Sri Lanka", "U.S. Geological Survey",
       "https://www.usgs.gov/centers/national-minerals-information-center/asia-and-pacific", "Public domain",
       "2024 chapter; 2022 and 2020-21 tables", ["Mines and quarries (graphite, ilmenite, phosphate, gems, salt, cement...)"],
       "Country chapter (PDF) with Table 1 mineral production and Table 2 structure of the industry (commodity, major "
       "operating companies, location of main facilities, annual capacity); the 2022 (advance release) and 2020-21 tables as Excel (no 2024 workbook is published).", {
           "minerals/myb3-2024-sri-lanka.pdf": f"{USGS}/2024/myb3-2024-sri-lanka.pdf",
           "minerals/myb3-2022-sri-lanka-adv.xlsx": "https://d9-wret.s3.us-west-2.amazonaws.com/assets/palladium/"
                                                    "production/s3fs-public/media/files/myb3-2022-Sri_Lanka-adv.xlsx",
           "minerals/myb3-2020-21-sri-lanka.xlsx": f"{USGS}/2020-21/myb3-2020-21-sri-lanka.xlsx"})

# ------------------------------------------------------------------------------- wonders, parks and disasters
source("unesco", "UNESCO World Heritage List: Sri Lanka", "UNESCO World Heritage Centre",
       "https://whc.unesco.org/en/statesparties/lk", "CC BY-SA 3.0 IGO", "As retrieved",
       ["World Heritage wonders"],
       "The World Heritage List records for Sri Lanka (8 sites) from UNESCO's open data portal, with id, name, "
       "category, criteria, date inscribed, area and coordinates.",
       {"wonders/unesco_whc_sri_lanka.json": "https://data.unesco.org/api/explore/v2.1/catalog/datasets/whc001/exports/"
                                             "json?refine=states_names%3A%22Sri%20Lanka%22"})
source("wdpa", "World Database on Protected Areas: Sri Lanka", "UNEP-WCMC and IUCN (Protected Planet)",
       "https://www.protectedplanet.net/country/LKA", "WDPA terms (non-commercial use with credit)", "As retrieved",
       ["National parks and other protected areas (lens, park wonders)"],
       "Every protected-area polygon of Sri Lanka in the WDPA (national parks, sanctuaries, forest reserves...), all "
       "attributes, from UNEP-WCMC's public ArcGIS service, as GeoJSON in WGS84.",
       {"parks/wdpa_lka.geojson": "https://data-gis.unep-wcmc.org/server/rest/services/ProtectedSites/"
                                  "The_World_Database_of_Protected_Areas/MapServer/1/query?where=iso3%3D%27LKA%27"
                                  "&outFields=*&outSR=4326&f=geojson"})
source("desinventar", "DesInventar Sri Lanka disaster database", "Disaster Management Centre of Sri Lanka and UNDRR "
       "(DesInventar Sendai)", "https://www.desinventar.net/DesInventar/profiletab.jsp?countrycode=lka",
       "DesInventar (open, reuse with credit)", "Records 1974-2020s (dense 1974-2010)",
       ["Disasters by DS division, district and year"],
       "The whole database export (zip, 18 MB; the XML inside is 1.2 GB): one record (ficha) per event and place with "
       "date, event type, deaths, injured, missing, affected, houses destroyed and damaged, with province, district "
       "and DS division codes. pipeline/srilanka_extract.py aggregates it to CSV without unpacking it to disk.",
       {"disasters/DI_export_lka.zip": "https://www.desinventar.net/DesInventar/download/DI_export_lka.zip"})

# ------------------------------------------------------------------------------------------------- Wikidata
WIKIDATA = {
    "wikidata/world_heritage.json": """
        SELECT ?item ?itemLabel ?whs ?coord WHERE { ?item wdt:P757 ?whs ; wdt:P17 wd:Q854 .
        OPTIONAL { ?item wdt:P625 ?coord } SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/power_stations.json": """
        SELECT DISTINCT ?item ?itemLabel ?typeLabel ?coord ?capacity ?operatorLabel ?inception WHERE {
        ?item wdt:P17 wd:Q854 ; wdt:P31 ?type . ?type wdt:P279* wd:Q159719 .
        OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item wdt:P2109 ?capacity }
        OPTIONAL { ?item wdt:P137 ?operator } OPTIONAL { ?item wdt:P571 ?inception }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/mines.json": """
        SELECT DISTINCT ?item ?itemLabel ?typeLabel ?coord ?productLabel WHERE {
        ?item wdt:P17 wd:Q854 ; wdt:P31 ?type . ?type rdfs:label ?tl .
        FILTER(LANG(?tl) = "en" && REGEX(?tl, "mine|quarry|mineral|ore deposit|mineral deposit|saltern|salt pan", "i"))
        OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item wdt:P1056 ?product }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/airport_passengers.json": """
        SELECT ?item ?itemLabel ?iata ?icao ?pax ?date WHERE {
        ?item wdt:P31/wdt:P279* wd:Q1248784 ; wdt:P17 wd:Q854 . OPTIONAL { ?item wdt:P238 ?iata }
        OPTIONAL { ?item wdt:P239 ?icao } OPTIONAL { ?item p:P3872 ?s . ?s ps:P3872 ?pax . OPTIONAL { ?s pq:P585 ?date } }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/ports.json": """
        SELECT DISTINCT ?item ?itemLabel ?typeLabel ?coord ?unlocode WHERE {
        ?item wdt:P17 wd:Q854 ; wdt:P31 ?type . ?type wdt:P279* wd:Q44782 .
        OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item wdt:P1937 ?unlocode }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/national_parks.json": """
        SELECT DISTINCT ?item ?itemLabel ?coord ?area ?wdpa ?inception WHERE {
        ?item wdt:P31 wd:Q46169 ; wdt:P17 wd:Q854 . OPTIONAL { ?item wdt:P625 ?coord }
        OPTIONAL { ?item p:P2046/psv:P2046 [ wikibase:quantityAmount ?area ; wikibase:quantityUnit ?unit ] }
        OPTIONAL { ?item wdt:P809 ?wdpa } OPTIONAL { ?item wdt:P571 ?inception }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/universities.json": """
        SELECT DISTINCT ?item ?itemLabel ?coord ?students ?staff ?inception ?website WHERE {
        ?item wdt:P31/wdt:P279* wd:Q3918 ; wdt:P17 wd:Q854 . OPTIONAL { ?item wdt:P625 ?coord }
        OPTIONAL { ?item wdt:P2196 ?students } OPTIONAL { ?item wdt:P1128 ?staff } OPTIONAL { ?item wdt:P571 ?inception }
        OPTIONAL { ?item wdt:P856 ?website } SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/military_bases.json": """
        SELECT DISTINCT ?item ?itemLabel ?typeLabel ?coord ?operatorLabel WHERE {
        ?item wdt:P17 wd:Q854 ; wdt:P31 ?type . ?type wdt:P279* wd:Q18691599 .
        OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item wdt:P137 ?operator }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/dams_reservoirs.json": """
        SELECT DISTINCT ?item ?itemLabel ?typeLabel ?coord ?capacity ?area WHERE {
        ?item wdt:P17 wd:Q854 ; wdt:P31 ?type . VALUES ?type { wd:Q12323 wd:Q131681 } OPTIONAL { ?item wdt:P625 ?coord }
        OPTIONAL { ?item wdt:P2234 ?capacity } OPTIONAL { ?item wdt:P2046 ?area }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/ds_divisions.json": """
        SELECT ?item ?itemLabel ?coord ?districtLabel ?pop ?popdate WHERE {
        ?item wdt:P31 wd:Q1990968 . OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item wdt:P131 ?district }
        OPTIONAL { ?item p:P1082 ?ps . ?ps ps:P1082 ?pop . OPTIONAL { ?ps pq:P585 ?popdate } }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
    "wikidata/cities.json": """
        SELECT DISTINCT ?item ?itemLabel ?typeLabel ?coord ?pop ?popdate WHERE {
        ?item wdt:P17 wd:Q854 ; wdt:P31 ?type . VALUES ?type { wd:Q515 wd:Q3957 wd:Q1637706 wd:Q200250 }
        OPTIONAL { ?item wdt:P625 ?coord } OPTIONAL { ?item p:P1082 ?ps . ?ps ps:P1082 ?pop . OPTIONAL { ?ps pq:P585 ?popdate } }
        SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }""",
}
source("wikidata", "Wikidata: Sri Lankan sites", "Wikidata contributors", "https://www.wikidata.org/", "CC0",
       "Query results as retrieved",
       ["World Heritage, power station, mine, port, airport, park, university, military, dam and city points"],
       "SPARQL query results (JSON) for items whose country is Sri Lanka (Q854): World Heritage sites (P757), power "
       "stations with capacity, mines, ports, airports with annual passengers, national parks with area, universities "
       "with students and staff, military bases, dams and reservoirs, DS divisions and cities/towns.",
       {name: sparql(q) for name, q in WIKIDATA.items()})


def download_inputs(force=False):
    failed = []
    for _, files in INPUTS.values():
        for name, url in files.items():
            try:
                download(SOURCE_ID, url, name, force=force, timeout=900, headers=HEADERS.get(name),
                         expect_binary=not name.endswith(".ascii"))
            except Exception as exc:  # keep going: report every failure at the end
                print(f"      FAILED {name}: {exc}")
                failed.append((name, url, str(exc)))
    for name, url, exc in failed:
        print(f"failed: {name} {url} ({exc})")
    return failed


def verify():
    """Open every cached file and check it is the kind of file its name says. statistics.gov.lk answers a missing
    path with HTTP 200 and a tiny HTML page, so the content is checked, not the status."""
    problems = []
    for _, files in INPUTS.values():
        for name in files:
            path = SOURCE_DIR / name
            if not path.exists():
                problems.append(f"missing: {name}")
                continue
            head = path.read_bytes()[:512].lstrip().lower()
            try:
                if head.startswith((b"<!doctype", b"<html", b"<a href", b"<iframe", b"<head", b"<body")) or (
                        path.stat().st_size < 2000 and b"<" in head[:5]):
                    raise ValueError("an HTML page")
                if name.endswith((".zip", ".xlsx")):
                    with zipfile.ZipFile(path) as z:
                        if name.endswith(".xlsx") and "xl/workbook.xml" not in z.namelist():
                            raise ValueError("a zip without a workbook")
                        if path.stat().st_size < 50_000_000 and z.testzip() is not None:
                            raise ValueError("a corrupt zip")
                elif name.endswith(".xls") and not head.startswith(bytes.fromhex("d0cf11e0a1b11ae1")):
                    raise ValueError("not an OLE2 .xls workbook")
                elif name.endswith((".json", ".geojson")):
                    data = json.loads(path.read_text(encoding="utf8"))
                    if isinstance(data, dict) and "error" in data:
                        raise ValueError(f"an error response: {data['error']}")
                    if isinstance(data, dict) and (data.get("exceededTransferLimit")
                                                   or data.get("properties", {}).get("exceededTransferLimit")):
                        raise ValueError("a truncated ArcGIS page")
                    if name.startswith("wikidata/") and not data["results"]["bindings"]:
                        raise ValueError("an empty Wikidata result")
                elif name.endswith(".png") and not head.startswith(b"\x89png"):
                    raise ValueError("not a PNG")
                elif name.endswith(".pdf"):
                    if not head.startswith(b"%pdf"):
                        raise ValueError("not a PDF")
                    if b"%%EOF" not in path.read_bytes()[-2048:]:
                        raise ValueError("a truncated PDF (no %%EOF trailer)")
            except Exception as exc:  # noqa: BLE001 - report every bad file
                problems.append(f"{name}: {exc}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    parser.add_argument("--verify", action="store_true", help="only check the cached files")
    args = parser.parse_args()
    failed = [] if args.verify else download_inputs(force=args.force)
    problems = verify()
    total = sum((SOURCE_DIR / n).stat().st_size for _, f in INPUTS.values() for n in f if (SOURCE_DIR / n).exists())
    print(f"{sum(len(f) for _, f in INPUTS.values())} files, {total / 1e6:.0f} MB in {SOURCE_DIR}")
    for p in problems:
        print("  PROBLEM", p)
    raise SystemExit(1 if failed or problems else 0)


if __name__ == "__main__":
    main()
