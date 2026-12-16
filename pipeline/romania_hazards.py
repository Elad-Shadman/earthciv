"""Earthquakes of the Romania edition: two lenses in the Hazards group, from the USGS earthquake catalogue (ComCat).

Romania's great earthquakes come from the Vrancea zone at the bend of the Carpathians, 60–200 km deep (1940 M7.7, 1977
M7.5, 1986 M7.2, 1990 M7.0). Deep shocks are felt far from their epicentre: the 1977 one killed about 1,500 people,
most of them in Bucharest, 160 km away. Both lenses measure epicentres, not shaking, and say so.

* `quakes`: earthquakes of magnitude 4 or more since 1973 (when the global catalogue becomes complete at M4) whose
  epicentre lies within QUAKE_KM of the hex centre.
* `quake_max`: the largest magnitude since 1900 within MAX_KM of the hex centre.

INFP's ROMPLUS catalogue is the Romanian reference; infp.ro does not answer automated clients, so USGS is used. Its
magnitudes for the great Vrancea shocks agree with ROMPLUS within 0.1–0.2.
"""

from __future__ import annotations

import csv
import math

import numpy as np

QUAKES_URL = ("https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&starttime=1900-01-01&endtime=2026-12-01"
              "&minlatitude=42.0&maxlatitude=49.9&minlongitude=18.3&maxlongitude=31.7&minmagnitude=4&orderby=time-asc")
QUAKES_FILE = "usgs_quakes.csv"
COMPLETE_FROM = 1973
QUAKE_KM = 50
MAX_KM = 100
NOTE = (" Epicentres, not shaking: Vrancea's earthquakes are 60–200 km deep and are felt far away (the 1977 one did most "
        "of its damage in Bucharest, 160 km from its epicentre).")


def register_inputs(source):
    source("usgs_quakes", "ANSS Comprehensive Earthquake Catalog (ComCat)", "U.S. Geological Survey",
           "https://earthquake.usgs.gov/earthquakes/search/", "Public domain", "Events 1900 to November 2026",
           ["Earthquake lenses"],
           "Earthquakes of magnitude 4 or more in and around Romania since 1900, with time, epicentre, depth and "
           "magnitude. Romania's own catalogue (INFP's ROMPLUS) cannot be read from here.", {QUAKES_FILE: QUAKES_URL})


def events(source_dir):
    with (source_dir / QUAKES_FILE).open(encoding="utf8", newline="") as f:
        return [(int(r["time"][:4]), float(r["longitude"]), float(r["latitude"]), float(r["mag"]), float(r["depth"] or 0),
                 r["time"][:10]) for r in csv.DictReader(f) if r["mag"]]


def lenses(source_dir, grid, xy, owners):
    ev = events(source_dir)
    ex, ey = (np.asarray(v, dtype=float) for v in xy(np.array([e[1] for e in ev]), np.array([e[2] for e in ev])))
    year = np.array([e[0] for e in ev])
    mag = np.array([e[3] for e in ev])
    recent = year >= COMPLETE_FROM
    count, strongest = [], []
    for cell, o in enumerate(owners):
        if o < 0:
            count.append(None)
            strongest.append(None)
            continue
        x, y = grid.center(*grid.col_row(cell))
        d = np.hypot(ex - x, ey - y)
        count.append(int(((d <= QUAKE_KM) & recent).sum()))
        near = mag[d <= MAX_KM]
        strongest.append(round(float(near.max()), 1) if near.size else None)
    great = sorted((e for e in ev if e[3] >= 7 and 43.5 <= e[2] <= 48.5 and 20 <= e[1] <= 30), key=lambda e: e[5])
    listing = "; ".join(f"{e[5][:4]} M{e[3]:.1f} at {e[4]:.0f} km" for e in great)
    print(f"    earthquakes: {len(ev)} events M4+ since {ev[0][0]}; M7+ in Romania: {listing}")
    ramp = ["#14161f", "#2e2a4a", "#5b3466", "#93405f", "#cf6a4a", "#f4b860"]
    return [
        {"id": "quakes", "group": "hazards", "name": "Earthquakes", "icon": "l-disasters", "emoji": "🫨",
         "unit": f"quakes M4+ since {COMPLETE_FROM}", "format": "int", "scale": "linear", "higher_is": "bad",
         "source": "usgs_quakes", "ramp": ramp,
         "description": f"Earthquakes of magnitude 4 or more from {COMPLETE_FROM} to November 2026 whose epicentre lies "
                        f"within {QUAKE_KM} km of the hex (USGS catalogue; complete at M4 from {COMPLETE_FROM})." + NOTE,
         "values": count},
        {"id": "quake_max", "group": "hazards", "name": "Strongest earthquake", "icon": "l-disasters", "emoji": "🌋",
         "unit": "magnitude", "format": "float", "scale": "linear", "higher_is": "bad", "source": "usgs_quakes",
         "ramp": ramp,
         "description": f"The largest earthquake since 1900 with its epicentre within {MAX_KM} km of the hex (USGS "
                        f"catalogue, moment magnitude where known). Romania's M7+ earthquakes: {listing}." + NOTE,
         "values": strongest},
    ]
