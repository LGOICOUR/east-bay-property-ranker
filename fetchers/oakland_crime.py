"""Fetch rolling 90-day Oakland PD incident data from Socrata.

Dataset: data.oaklandca.gov/resource/ym6k-rx7a (CrimeWatch Maps Past 90-Days).
Free, no auth required for modest use (optional X-App-Token raises limits).

Output schema (per incident):
    {"lat": float, "lon": float, "crime_type": str, "weight": float}

`weight` lets downstream scoring treat violent/residential crime more heavily
than property/petty incidents. Tune at module top.
"""

import json
import urllib.request

DATASET_ID = "ym6k-rx7a"
ENDPOINT = f"https://data.oaklandca.gov/resource/{DATASET_ID}.json"
PAGE_SIZE = 10000  # single page covers ~90-day Oakland volume

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}

# Per-incident weights — violent + residential break-ins matter more to a
# homeowner than a distant auto burglary. Categories not listed default to 0.3.
CRIME_WEIGHTS = {
    "FELONY ASSAULT":      1.0,
    "ROBBERY":             1.0,
    "WEAPONS":             1.0,
    "HOMICIDE":            1.0,
    "SEX CRIMES":          1.0,
    "BURG - RESIDENTIAL":  1.0,
    "DOMESTIC VIOLENCE":   0.7,
    "MISDEMEANOR ASSAULT": 0.6,
    "THREATS":             0.6,
    "ARSON":               0.8,
    "BURG - COMMERCIAL":   0.4,
    "NARCOTICS":           0.3,
    "STOLEN VEHICLE":      0.3,
    "BURG - AUTO":         0.3,
    "VANDALISM":           0.2,
    "PETTY THEFT":         0.2,
    "GRAND THEFT":         0.3,
    "DISORDERLY CONDUCT":  0.1,
    "OTHER":               0.3,
}
DEFAULT_WEIGHT = 0.3


def fetch():
    req = urllib.request.Request(
        f"{ENDPOINT}?$limit={PAGE_SIZE}&$select=crimetype,location_1",
        headers=HEADERS,
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        rows = json.loads(resp.read().decode("utf-8"))

    out = []
    for row in rows:
        loc = row.get("location_1")
        if not loc or "coordinates" not in loc:
            continue
        lon, lat = loc["coordinates"]
        ctype = (row.get("crimetype") or "").upper()
        weight = CRIME_WEIGHTS.get(ctype, DEFAULT_WEIGHT)
        out.append({"lat": lat, "lon": lon, "crime_type": ctype, "weight": weight})
    return out
