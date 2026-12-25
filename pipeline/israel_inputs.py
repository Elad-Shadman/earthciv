"""Every raw input of the Israel edition, declared and downloaded.

Each input is declared with source(...) in the same shape as pipeline/srilanka_inputs.py, so the build can turn INPUTS
into sources.json. download_inputs() fetches every file into data/raw/israel/ and records its address, SHA-256, size
and retrieval time in that folder's manifest.json. docs/ISRAEL_INPUTS.md describes the files, their joins and the gaps.

Every request uses the pipeline's own User-Agent. A publisher that refuses it is not worked around: the file is
reported, to be downloaded by hand into data/raw/israel/.

    uv run --group build python -m pipeline.israel_inputs [--force] [--verify]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from urllib.parse import quote

from .core.fetch import discard, download, read_manifest
from .core.paths import RAW

SOURCE_ID = "israel"
SOURCE_DIR = RAW / SOURCE_ID
# lon/lat window for relief and land cover: the land (34.2-35.9 E, 29.5-33.35 N) with about 60 km around it.
BBOX = (33.5, 28.9, 36.6, 33.95)

CBS = "Central Bureau of Statistics (CBS), Israel"
CBS_LICENCE = ("Government of Israel publication (the End-User License page had no text when read on 2026-12-25; "
               "reuse with credit to CBS)")
CBS_SITE = "https://www.cbs.gov.il"
CBS_DOCS = f"{CBS_SITE}/he/publications/DocLib"
ABSTRACT = f"{CBS_DOCS}/2026"  # Statistical Abstract of Israel 2026, No. 77: one folder per chapter
ABSTRACT_PAGE = f"{CBS_SITE}/en/publications/Pages/2026/Statistical-Abstract-of-Israel-2026-No-77.aspx"
LFS = f"{CBS_DOCS}/2026/lfs24_1988"
NII = "National Insurance Institute of Israel (NII)"
NII_WAGES = "https://www.btl.gov.il/Publications/survey/Documents/seker_326"
GOV = "https://www.gov.il/BlobFolder"
TASE = "https://mayafiles.tase.co.il/rpdf"  # the stock exchange's copies of company reports
NOGA_PLAN = "https://www.noga-iso.co.il/media/yw2nht1o/תכנית_פיתוח_אינטגרטיבית_מלאה_עד_2030.pdf"
MESHEK_REPORT = "https://mske.co.il/wp-content/uploads/2026/03/משק_אנרגיה_-_דוח_תקופתי_לשנת_2025_isa.pdf"
GOV_LICENCE = "Government of Israel publication (no open licence stated; reuse with credit)"
EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2"

INPUTS = {}


def source(key, title, publisher, homepage, license, vintage, used_for, description, files):
    INPUTS[key] = ({"id": key, "title": title, "publisher": publisher, "homepage": homepage, "license": license,
                    "description": description, "used_for": used_for, "vintage": vintage},
                   {name: quote(url, safe=":/?&=%+,()") for name, url in files.items()})


# ------------------------------------------------------------------------------------- boundaries and population
source("cbs_stat_areas", "Statistical areas of 2011 with 2020 population", CBS, f"{CBS_SITE}/he/Pages/geo-layers.aspx",
       CBS_LICENCE, "Boundaries of 2011, population of 2020",
       ["Locality of every hex", "Shape of districts and local authorities"],
       "File geodatabase (EPSG:2039): 3,187 polygons with locality code, area code and population by age. Used for "
       "shapes only; population comes from the 2025 localities file.",
       {"boundaries/statistical_areas_2011.gdb.zip": f"{CBS_SITE}/he/Documents/statisticalareas_2020_demography.gdb.zip"})
source("cbs_localities", "Localities file 2025", CBS, f"{CBS_SITE}/he/Settlements/Pages/default.aspx", CBS_LICENCE,
       "End of 2025",
       ["Population of localities, local authorities and districts", "Place names", "City positions"],
       "One row per locality: code, Hebrew and English names, district, sub-district, natural region, local authority, "
       "population and Israeli Transverse Mercator coordinates.",
       {"population/localities_2025.xlsx": f"{CBS_DOCS}/2019/ishuvim/bycode2025.xlsx"})
source("cbs_authorities", "Local authorities in Israel 2024: file for processing", CBS,
       f"{CBS_SITE}/he/publications/Pages/2019/הרשויות-המקומיות-בישראל-קובצי-נתונים-לעיבוד-1999-2017.aspx",
       CBS_LICENCE, "2024 (updated 17 November 2026)",
       ["Areas and ages of local authorities", "Employment of large cities", "Education and unemployment benefits of cities"],
       "Municipalities, local councils and regional councils: area, population, budgets, wages and services.",
       {"authorities/local_authorities_2024.xlsx": f"{CBS_DOCS}/2019/hamakomiot1999_2017/p_libud_24.xlsx"})
source("cbs_census", "Population Census 2022: selected data by locality and statistical area", CBS,
       f"{CBS_SITE}/en/Surveys/Pages/Population-Census.aspx", CBS_LICENCE, "Census 2022",
       ["Census characteristics of localities", "Work, income and homes of cities"],
       "Age, education, work, commuting and housing by locality and statistical area. The Hebrew file also has the work "
       "and income columns, which the English one leaves out. With CBS's definitions (Hebrew).", {
           "population/census_2022_localities.xlsx": f"{CBS_SITE}/he/publications/LochutTlushim/2025/Selected data, by "
                                                     "localities and statistical areas - the 2022 Census.xlsx",
           "population/census_2022_localities_he.xlsx": f"{CBS_SITE}/he/publications/LochutTlushim/2024/מפקד-2022.xlsx",
           "population/census_2022_definitions.pdf": f"{CBS_SITE}/he/publications/LochutTlushim/2024/הגדרות והסברים.pdf"})
source("cbs_abstract", "Statistical Abstract of Israel 2026, No. 77 (selected tables)", CBS, ABSTRACT_PAGE, CBS_LICENCE,
       "2025 and earlier years",
       ["National and district totals", "Areas and density", "National GDP", "Industries", "Electricity and rail totals"],
       "Tables 1.1 (areas), 2.12 (population by district), 2.16 (density), 9.3 (employment by industry), 11.2 and 11.3 "
       "(GDP), 19.2 (railways) and 24.3 (electricity).", {
           "abstract/st01_01_areas.xlsx": f"{ABSTRACT}/1.ShnatonGeography/st01_01.xlsx",
           "abstract/st02_12_population.xlsx": f"{ABSTRACT}/2.ShnatonPopulation/st02_12x.xlsx",
           "abstract/st02_16_density.xlsx": f"{ABSTRACT}/2.ShnatonPopulation/st02_16 .xlsx",  # the space is CBS's
           "abstract/st09_03_industry.xlsx": f"{ABSTRACT}/9.ShnatonLabourMarket/st09_03x.xlsx",
           "abstract/st11_02_gdp.xlsx": f"{ABSTRACT}/11.ShnatonNationalAccounts/st11_02x.xlsx",
           "abstract/st11_03_gdp_industry.xlsx": f"{ABSTRACT}/11.ShnatonNationalAccounts/st11_03x.xlsx",
           "abstract/st19_02_railways.xlsx": f"{ABSTRACT}/19.ShnatonTransportandRoadSafety/st19_02.xlsx",
           "abstract/st24_03_electricity.xlsx": f"{ABSTRACT}/24.ShnatonEnergy/st24_03.xlsx"})

# ------------------------------------------------------------------------------------------------------- economy
source("cbs_lfs", "Labour Force Survey 2024", CBS, f"{CBS_SITE}/en/subjects/Pages/Labour-Market.aspx", CBS_LICENCE, "2024",
       ["Employment and unemployment by district, sub-district and large city", "Industries by district"],
       "Tables 1.14 and 1.15 (labour force by district, sub-district and localities of 100,000 or more), 2.5 (industry "
       "by district and sub-district of residence) and 2.8 (industry by district of work).", {
           "labour/lfs_2024_t01_14.xlsx": f"{LFS}/t01_14.xlsx",
           "labour/lfs_2024_t01_15.xlsx": f"{LFS}/t01_15.xlsx",
           "labour/lfs_2024_t02_05.xlsx": f"{LFS}/t02_05.xlsx",
           "labour/lfs_2024_t02_08.xlsx": f"{LFS}/t02_08.xlsx"})
source("nii_wages", "Income from work by various characteristics, 2023-2024 (survey 326)", NII,
       "https://www.btl.gov.il/Publications/survey/Pages/hachnasa2023-2024.aspx", GOV_LICENCE, "2024",
       ["Wages of localities, regional councils and districts"],
       "Employees, mean and median monthly wage by sex, in 2023 and 2024; the map uses 2024. Table 34: localities of "
       "2,000 or more residents; 35: regional councils; 36: districts and sub-districts. The report gives the "
       "definitions.", {
           "wages/nii_326_t34_localities.xlsx": f"{NII_WAGES}/34.xlsx",
           "wages/nii_326_t35_regional_councils.xlsx": f"{NII_WAGES}/35.xlsx",
           "wages/nii_326_t36_districts.xlsx": f"{NII_WAGES}/36.xlsx",
           "wages/nii_326_index.xlsx": f"{NII_WAGES}/Reshima 2023-2024.xlsx",
           "wages/nii_326_report.pdf": f"{NII_WAGES}/hachnasa20232024.pdf"})

# One answer of CBS's series service holds all 20 cities (or all 7 districts). Asking for the year 2024 leaves a figure
# CBS withholds empty; "the last value" would give an older year's instead.
CBS_SERIES = "https://apis.cbs.gov.il/series/data/path?id={}&format=json&download=false&lang=en" \
             "&startperiod=01-2024&endperiod=12-2024&PageSize=1000"
source("cbs_jobs", "Employee jobs by geographic area and industry 2024", CBS,
       f"{CBS_SITE}/he/mediarelease/DocLib/2026/008/29_26_008b.pdf", CBS_LICENCE, "2024",
       ["Employee jobs by industry in 20 large cities"],
       "CBS series 54.2: employee jobs by industry and size of employer, counted in the locality where the work is. Jobs of "
       "nationwide chains are spread over their branches by floor area. With the release (008/2026) and CBS's note on the "
       "method (421/2024).", {
           "jobs/employee_jobs_cities_2024.json": CBS_SERIES.format("54,2,3"),
           "jobs/employee_jobs_districts_2024.json": CBS_SERIES.format("54,2,1"),
           "jobs/release_008_2026.pdf": f"{CBS_SITE}/he/mediarelease/DocLib/2026/008/29_26_008b.pdf",
           "jobs/method_note_2023.pdf": f"{CBS_SITE}/he/mediarelease/DocLib/2024/421/29_24_421nispach.pdf"})

source("cbs_socioeconomic", "Socio-economic index of local authorities 2023", CBS,
       f"{CBS_SITE}/he/mediarelease/DocLib/2026/418/24_26_418b.pdf", CBS_LICENCE, "2023 (published 21 December 2026)",
       ["Socio-economic cluster and income per person of cities"],
       "Release 418/2026, table A2: the index, its cluster and the ten figures it is made of, for 257 local authorities.", {
           "index/socioeconomic_2023_a2.xlsx": f"{CBS_SITE}/he/mediarelease/DocLib/2026/418/24_26_418t2.xlsx",
           "index/socioeconomic_2023_release.pdf": f"{CBS_SITE}/he/mediarelease/DocLib/2026/418/24_26_418b.pdf"})
source("cbs_rents", "Average monthly rents, by district and large city", CBS,
       f"{CBS_SITE}/he/subjects/Pages/מדד-המחירים-לצרכן.aspx", CBS_LICENCE, "July to September 2026",
       ["Average rent of 18 large cities"],
       "Price Statistics Monthly, table 4.9: rents by quarter and number of rooms, for the country, the districts and the "
       "cities of more than 100,000 residents, with their sampling errors.",
       {"rents/rents_2026q3.xlsx": f"{CBS_SITE}/he/publications/Madad/DocLib/2026/price11a/a4_9_h.xlsx"})

# ------------------------------------------------------------------------------------------------ infrastructure
# A dated extract, so a rerun asks for the same file; Geofabrik removes old ones, and then the date must be moved on.
source("osm", "OpenStreetMap extract: Israel and Palestine", "OpenStreetMap contributors, via Geofabrik",
       "https://download.geofabrik.de/asia/israel-and-palestine.html", "ODbL 1.0", "Extract of 2026-12-23",
       ["Roads and rail", "The 1949 armistice line", "Lakes and rivers", "Power station and port sites"],
       "All OpenStreetMap features of the area as one PBF file (read with duckdb's spatial extension).",
       {"osm/israel-and-palestine-261223.osm.pbf":
            "https://download.geofabrik.de/asia/israel-and-palestine/israel-and-palestine-261223.osm.pbf"})
source("wri_plants", "Global Power Plant Database v1.3.0", "World Resources Institute",
       "https://datasets.wri.org/datasets/global-power-plant-database", "CC BY 4.0", "v1.3.0 (2021; capacity as of 2019)",
       ["Power station positions, checked against newer sources"],
       "Power stations (filter country = ISR): name, capacity (MW), fuel and coordinates.",
       {"power/wri_plants.csv": "https://raw.githubusercontent.com/wri/global-power-plant-database/"
                                "7a91cfbb2a4e272597acbc00506d61fc1ec73b3d/output_database/global_power_plant_database.csv"})
source("electricity_authority", "Report on the State of the Electricity Sector 2024, and selected tables for 2025",
       "Electricity Authority, Israel", "https://www.gov.il/he/pages/dochmeshek", GOV_LICENCE, "2024 and 2025",
       ["National capacity by fuel and producer"],
       "The Authority's annual report (English) and its newer slides (Hebrew). Neither lists capacity by station.", {
           "power/electricity_report_2024.pdf": f"{GOV}/generalpage/dochmeshek/he/General_2024_25_Report.pdf",
           "power/electricity_tables_2025.pdf":
               f"{GOV}/generalpage/dochmeshek/he/Files_doch_meshek_hashmal_luhot_niv_15062026.pdf"})
source("iec_report", "Periodic Report 2025", "Israel Electric Corporation",
       "https://maya.tase.co.il", "Public company filing (figures only)", "31 December 2025",
       ["Capacity of the corporation's own power stations"],
       "Section 7.1 (page 15) lists the capacity by station and unit type (PDF, Hebrew).",
       {"power/iec_report_2025.pdf": f"{TASE}/1729001-1730000/P1729334-00.pdf"})
source("noga_plan", "Development plan of the transmission system to 2030", "Noga, Israel Independent System Operator",
       "https://www.noga-iso.co.il", "Public document (figures only)", "2022",
       ["Capacity of three private power stations"],
       "Page 165 gives the licensed capacity of Dorad, Dalia and Be'er Tuvia (PDF, Hebrew).",
       {"power/noga_plan_2030.pdf": NOGA_PLAN})
source("station_owners", "Reports of the companies that own private power stations",
       "OPC Energy; Shikun & Binui Energy; Meshek Energy; MRC Alon Tavor Power", "https://maya.tase.co.il",
       "Public company filings (figures only)", "31 December 2025 to 30 September 2026",
       ["Capacity of private power stations"],
       "Tables of operating stations: OPC page 36, Shikun & Binui page 8, Meshek Energy page 10 (Eshkol), MRC note 1.", {
           "power/opc_report_2025.pdf": "https://opc-energy.com/wp-content/uploads/2026/03/OPC-Energy-Periodic-Report-2025.pdf",
           "power/shikun_binui_energy_2026q3.pdf": f"{TASE}/1781001-1782000/P1781958-00.pdf",
           "power/meshek_energy_2025.pdf": MESHEK_REPORT,
           "power/mrc_alon_tavor_2025.pdf": f"{TASE}/1731001-1732000/P1731732-01.pdf"})
source("ports_yearbook", "Shipping and Ports Statistical Yearbook 2025", "Shipping and Ports Authority, Israel",
       "https://www.gov.il/he/departments/shipping_and_ports_authority", GOV_LICENCE, "2010-2025",
       ["Containers by port"],
       "Cargo by port and type, containers, vehicles and passengers (PDF, Hebrew).",
       {"ports/ports_yearbook_2025.pdf": f"{GOV}/reports/statistical-yearbook-2025/he/שנתון סטטיסטי 2025.pdf"})
source("cbs_transport", "Transport Statistics Quarterly 1/2026 (selected tables)", CBS,
       f"{CBS_SITE}/en/subjects/Pages/Transport-and-Communication.aspx", CBS_LICENCE, "To early 2026",
       ["Cargo by port", "Passengers of Ben Gurion Airport"],
       "Tables 18 (cargo by port) and 28 (international passengers through Ben Gurion). The PDF versions: the "
       "spreadsheets are in the old .xls format, which the build group cannot read.", {
           "transport/rt0126_t18_ports.pdf": f"{ABSTRACT}/rt0126/t03_18.pdf",
           "transport/rt0126_t28_ben_gurion.pdf": f"{ABSTRACT}/rt0126/t03_28.pdf"})
source("ourairports", "OurAirports", "OurAirports (David Megginson)", "https://ourairports.com/data/", "Public domain",
       "As retrieved", ["Airport positions by IATA code"], "Airports of the whole world (filter iso_country = IL).",
       {"airports/ourairports.csv": "https://davidmegginson.github.io/ourairports-data/airports.csv"})

# ------------------------------------------------------------------------------------------------- land and relief
# ETOPO's 15-degree tiles are named by their north-west corner; this window crosses 30 N, so it takes two of them.
_LON0, _LON1 = round((BBOX[0] - 30) * 240), round((BBOX[2] - 30) * 240) - 1


def _etopo(tile_north, south, north):
    base = tile_north - 15
    rows = f"{round((south - base) * 240)}:1:{round((north - base) * 240) - 1}"
    return ("https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/15s/15s_surface_elev_netcdf/"
            f"ETOPO_2022_v1_15s_N{tile_north}E030_surface.nc.ascii?z%5B{rows}%5D%5B{_LON0}:1:{_LON1}%5D")


source("etopo2022", "ETOPO 2022 Global Relief Model, 15 arc-second surface elevation",
       "NOAA National Centers for Environmental Information (NCEI)",
       "https://www.ncei.noaa.gov/products/etopo-global-relief-model", "Public domain", "ETOPO 2022 v1, 15 arc-seconds",
       ["Elevation, relief and water depth of every hex"],
       "Surface elevation and sea depth (m) every 15 arc-seconds over BBOX, as OPeNDAP ASCII in two files that meet at "
       "30 N. Land around the Dead Sea is below sea level, so a negative value is not always water.", {
           "relief/etopo15s_south.ascii": _etopo(30, BBOX[1], 30),
           "relief/etopo15s_north.ascii": _etopo(45, 30, BBOX[3])})
source("esri_cover", "Sentinel-2 10m Land Use/Land Cover, 2025", "Impact Observatory, Microsoft and Esri",
       "https://livingatlas.arcgis.com/landcover/", "CC BY 4.0", "2025 annual map",
       ["Terrain colours and symbols", "Farmland, forest and built-up shares"],
       "The annual 10 m land-cover map for 2025, exported as one image of about 140 m a pixel over BBOX, in Esri's "
       "legend colours.",
       {"landcover/landcover_2025.png":
            "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer/"
            f"exportImage?bbox={','.join(map(str, BBOX))}&bboxSR=4326&imageSR=4326&size=2455,4000"
            "&time=1735689600000,1767225599000&format=png&f=image"})
source("natural_earth", "Natural Earth v5.1.2", "Natural Earth", "https://www.naturalearthdata.com/", "Public domain",
       "v5.1.2 (1:10m)", ["Neighbouring land", "Coast, lakes and rivers"],
       "Countries, disputed areas and their boundary lines, coastline, lakes and rivers at 1:10m.",
       {f"ne/{layer}.json": f"{EARTH}/geojson/ne_10m_{layer}.geojson"
        for layer in ("admin_0_countries", "admin_0_disputed_areas", "admin_0_boundary_lines_land",
                      "admin_0_boundary_lines_disputed_areas", "coastline", "lakes", "rivers_lake_centerlines")})


def check_file(name):
    """Raise ValueError unless the cached file is the kind its name says, and the one its manifest entry describes.

    cbs.gov.il answers a missing path with HTTP 200 and a small HTML page, so the content is checked, not the status."""
    path = SOURCE_DIR / name
    with open(path, "rb") as f:
        head = f.read(512)
        f.seek(max(0, path.stat().st_size - 2048))
        tail = f.read()
    if head.lstrip().lower().startswith((b"<!doctype", b"<html")):
        raise ValueError("an HTML page, not the file")
    if name.endswith((".zip", ".xlsx")):
        try:
            with zipfile.ZipFile(path) as z:
                if z.testzip() is not None:
                    raise ValueError("a corrupt zip")
                if name.endswith(".xlsx") and "xl/workbook.xml" not in z.namelist():
                    raise ValueError("a zip without a workbook")
        except zipfile.BadZipFile as exc:
            raise ValueError("not a zip") from exc
    elif name.endswith(".json"):
        data = json.loads(path.read_text(encoding="utf8"))
        if not (data.get("features") or data.get("DataSet", {}).get("Series")):
            raise ValueError("JSON without features or series")
    elif name.endswith(".png") and not head.startswith(b"\x89PNG"):
        raise ValueError("not a PNG")
    elif name.endswith(".pdf") and not (head.startswith(b"%PDF") and b"%%EOF" in tail):
        raise ValueError("not a complete PDF")
    elif name.endswith(".pbf") and b"OSMHeader" not in head:
        raise ValueError("not an OpenStreetMap PBF")
    elif name.endswith(".ascii") and not head.startswith(b"Dataset"):
        raise ValueError("not an OPeNDAP answer")
    entry = read_manifest(SOURCE_ID).get(name)
    if entry is None:
        raise ValueError("no provenance in manifest.json (downloaded by hand?)")
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError("differs from the SHA-256 in manifest.json")


def download_inputs(force=False):
    """Fetch what is not cached. Returns the failures as (name, url, reason); one failure does not stop the rest."""
    failed = []
    for _, files in INPUTS.values():
        for name, url in files.items():
            if (SOURCE_DIR / name).exists() and not force:
                continue
            try:
                download(SOURCE_ID, url, name, force=force, timeout=900, expect_binary=not name.endswith(".ascii"))
                check_file(name)
            except ValueError as exc:  # the publisher answered with something else: do not keep it as the input
                discard(SOURCE_ID, name)
                failed.append((name, url, str(exc)))
            except Exception as exc:  # noqa: BLE001 - keep going and report every failure at the end
                failed.append((name, url, str(exc)))
    return failed


def verify():
    """Every declared file that is missing or not what it should be."""
    problems = []
    for _, files in INPUTS.values():
        for name in files:
            if not (SOURCE_DIR / name).exists():
                problems.append(f"missing: {name}")
                continue
            try:
                check_file(name)
            except ValueError as exc:
                problems.append(f"{name}: {exc}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--force", action="store_true", help="download again even if cached")
    parser.add_argument("--verify", action="store_true", help="only check the cached files")
    args = parser.parse_args()
    failed = [] if args.verify else download_inputs(force=args.force)
    problems = verify()
    names = [name for _, files in INPUTS.values() for name in files]
    total = sum((SOURCE_DIR / name).stat().st_size for name in names if (SOURCE_DIR / name).exists())
    print(f"{len(names)} files declared, {total / 1e6:.0f} MB in {SOURCE_DIR}")
    for name, url, reason in failed:
        print(f"  FAILED {name}: {reason}\n         {url}")
    for problem in problems:
        print("  PROBLEM", problem)
    raise SystemExit(1 if failed or problems else 0)


if __name__ == "__main__":
    main()
