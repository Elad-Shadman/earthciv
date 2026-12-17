"""Wikidata queries of the Kyrgyzstan edition, in one place: each result is a raw file (CSV) under
data/raw/kyrgyzstan/, fetched once and cached like every other input (delete one, or run the build with --force, to
refresh it). Labels are English, else Russian, else Kyrgyz; an item with none keeps its Q-id and the builders skip it.
"""

from __future__ import annotations

import csv
import re
import urllib.parse

from .core.paths import RAW

DIR = RAW / "kyrgyzstan"
KG = "wd:Q813"
LABELS = 'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,ru,ky". }'


def sparql(query: str) -> str:
    return "https://query.wikidata.org/sparql?" + urllib.parse.urlencode({"query": " ".join(query.split())})


# Power stations of every kind (Q159719 and its subclasses), with their capacity where stated.
POWER = sparql(f"""SELECT ?item ?itemLabel ?coord ?mw ?typeLabel WHERE {{
  ?item wdt:P17 {KG}; wdt:P625 ?coord; wdt:P31 ?type. ?type wdt:P279* wd:Q159719.
  OPTIONAL {{ ?item wdt:P2109 ?mw }} {LABELS} }}""")
# Mines (Q820477 and its subclasses) with what they produce (P1056), when Wikidata says.
MINES = sparql(f"""SELECT ?item ?itemLabel ?coord ?typeLabel ?productLabel WHERE {{
  ?item wdt:P17 {KG}; wdt:P625 ?coord; wdt:P31 ?type. ?type wdt:P279* wd:Q820477.
  OPTIONAL {{ ?item wdt:P1056 ?product }} {LABELS} }}""")
# World Heritage: every item with a World Heritage Site id (P757), properties and their component parts.
UNESCO = sparql(f"""SELECT ?item ?itemLabel ?coord ?whs WHERE {{
  ?item wdt:P17 {KG}; wdt:P757 ?whs. OPTIONAL {{ ?item wdt:P625 ?coord }} {LABELS} }}""")
# National parks (Q46169) and strict nature reserves (zapovedniks, Q179049 and the Russian-style Q2004011).
PARKS = sparql(f"""SELECT DISTINCT ?item ?itemLabel ?coord ?kind ?links WHERE {{
  VALUES ?kind {{ wd:Q46169 wd:Q179049 wd:Q2004011 }}
  ?item wdt:P31 ?kind; wdt:P17 {KG}; wikibase:sitelinks ?links. OPTIONAL {{ ?item wdt:P625 ?coord }} {LABELS} }}""")
QUERIES = {"wd_power.csv": POWER, "wd_mines.csv": MINES, "wd_unesco.csv": UNESCO, "wd_parks.csv": PARKS}


def rows(name: str) -> list[dict]:
    """The rows of a cached result, with `qid`, `label` (None when Wikidata has no label) and lon/lat."""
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
