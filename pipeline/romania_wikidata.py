"""Wikidata queries of the Romania edition, in one place: each result is a raw file (CSV) under data/raw/romania/.

The query service is slow and, at times, rate-limited to one request a minute, so the files are fetched once and
cached like every other input; delete one (or run the build with --force) to refresh it. Labels are Romanian, else
English; an item with neither keeps its Q-id as label and the builders skip it.
"""

from __future__ import annotations

import csv
import re
import urllib.parse

from .core.paths import RAW

DIR = RAW / "romania"
LABELS = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "ro,en". }'


def sparql(query: str) -> str:
    return "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": " ".join(query.split())})


# Power stations of every kind (Q159719 and its subclasses): a third opinion on positions, not a capacity source.
POWER = sparql(f"""SELECT ?item ?itemLabel ?coord ?mw WHERE {{
  ?item wdt:P17 wd:Q218; wdt:P625 ?coord; wdt:P31/wdt:P279* wd:Q159719.
  OPTIONAL {{ ?item wdt:P2109 ?mw }} {LABELS} }}""")
# Mines (Q820477 and its subclasses) with what they produce (P1056), when Wikidata says.
MINES = sparql(f"""SELECT ?item ?itemLabel ?coord ?typeLabel ?productLabel WHERE {{
  ?item wdt:P17 wd:Q218; wdt:P625 ?coord; wdt:P31 ?type. ?type wdt:P279* wd:Q820477.
  OPTIONAL {{ ?item wdt:P1056 ?product }} {LABELS} }}""")
# Oil and gas fields, found by the English label of their class (as pipeline/malaysia_resources.py).
FIELDS = sparql(f"""SELECT DISTINCT ?item ?itemLabel ?coord ?typeLabel WHERE {{
  ?item wdt:P17 wd:Q218; wdt:P625 ?coord; wdt:P31 ?type. ?type rdfs:label ?tl.
  FILTER(LANG(?tl)="en" && REGEX(?tl, "oil field|oilfield|gas field", "i")) {LABELS} }}""")
# World Heritage: every item with a World Heritage Site id (P757), properties and their component parts.
UNESCO = sparql(f"""SELECT ?item ?itemLabel ?coord ?whs WHERE {{
  ?item wdt:P17 wd:Q218; wdt:P757 ?whs. OPTIONAL {{ ?item wdt:P625 ?coord }} {LABELS} }}""")

# National parks of Romania (Q46169, country Romania), with their point.
PARKS = sparql(f"""SELECT DISTINCT ?item ?itemLabel ?coord WHERE {{
  ?item wdt:P31 wd:Q46169; wdt:P17 wd:Q218. OPTIONAL {{ ?item wdt:P625 ?coord }} {LABELS} }}""")
# Historical monuments of national and universal value: class A of the List of Historical Monuments (LMI code P1770,
# "XX-II-m-A-01234" for a monument, "-a-" for an ensemble), with the number of Wikimedia sites that have a page on them
# and their World Heritage id when they have one.
MONUMENTS = sparql(f"""SELECT ?item ?itemLabel ?coord ?lmi ?links ?whs WHERE {{
  ?item wdt:P1770 ?lmi; wdt:P625 ?coord; wikibase:sitelinks ?links.
  FILTER(REGEX(?lmi, "^[A-Z]+-[IVX]+-[ma]-A-") && ?links >= 5) OPTIONAL {{ ?item wdt:P757 ?whs }} {LABELS} }}""")

QUERIES = {"wd_power.csv": POWER, "wd_mines.csv": MINES, "wd_fields.csv": FIELDS, "wd_unesco.csv": UNESCO,
           "wd_parks.csv": PARKS, "wd_monuments.csv": MONUMENTS}


def rows(name: str) -> list[dict]:
    """The rows of a cached result, with `qid`, `label` (None when Wikidata has no ro/en label) and lon/lat."""
    out = []
    with (DIR / name).open(encoding="utf8", newline="") as f:
        for r in csv.DictReader(f):
            qid = r["item"].rsplit("/", 1)[-1]
            label = r.get("itemLabel") or ""
            r["qid"], r["label"] = qid, None if re.fullmatch(r"Q\d+", label) or not label else label
            nums = re.findall(r"-?\d+(?:\.\d+)?", r.get("coord") or "")
            r["lon"], r["lat"] = (float(nums[0]), float(nums[1])) if len(nums) == 2 else (None, None)
            out.append(r)
    return out
