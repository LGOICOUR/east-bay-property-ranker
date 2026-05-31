#!/usr/bin/env python3
"""One-shot build script for amenities.json — walkable POIs in the East Bay.

Source: Overpass API (OpenStreetMap). Free, no auth. Rate-limited so this
is a build-time script run occasionally rather than per-pipeline-run.

We pull a "what would I walk to" set: groceries, restaurants, cafes, bars,
pharmacies, parks, transit stops. Intentionally focused — we're not trying
to build a full POI database, just a count-how-many-things-are-near-this-house
density signal.

Run when you want to refresh the data (amenities don't churn fast — months,
not days):
    python3 build_amenities_db.py

Output schema (amenities.json):
    [{"lat": float, "lon": float, "type": str}, ...]
"""

import json
import urllib.parse
import urllib.request
from pathlib import Path

OUT_PATH = Path(__file__).parent / "amenities.json"

# Same East Bay bbox the seismic + fire fetchers use. Overpass wants
# south, west, north, east order.
BBOX = (37.72, -122.35, 37.91, -122.10)

# Mirror servers — fall back if the first is rate-limited.
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.openstreetmap.fr/api/interpreter",
]

UA = (
    "eastbay-ranker/1.0 (open-source property-search tool; "
    "github.com/LGOICOUR/east-bay-property-ranker)"
)

# What counts as a "walkable amenity". Each (key, value) becomes one Overpass
# union member; the API returns nodes + ways + relations matching any of them.
QUERIES = [
    ("amenity", "cafe"),
    ("amenity", "restaurant"),
    ("amenity", "fast_food"),
    ("amenity", "bar"),
    ("amenity", "pub"),
    ("amenity", "marketplace"),
    ("amenity", "pharmacy"),
    ("shop",    "supermarket"),
    ("shop",    "convenience"),
    ("shop",    "grocery"),
    ("shop",    "bakery"),
    ("shop",    "butcher"),
    ("shop",    "greengrocer"),
    ("shop",    "deli"),
    ("leisure", "park"),
    ("railway", "station"),    # BART, Amtrak, ACE
]


def build_query():
    s, w, n, e = BBOX
    parts = []
    for key, val in QUERIES:
        # node + way + relation each, since amenities are tagged on different
        # geometries (a cafe may be a node OR a way for the building outline).
        for kind in ("node", "way", "relation"):
            parts.append(f'{kind}["{key}"="{val}"]({s},{w},{n},{e});')
    body = "[out:json][timeout:60];(\n" + "\n".join(parts) + "\n);out center tags;"
    return body


def fetch():
    body = build_query()
    data = urllib.parse.urlencode({"data": body}).encode()
    last_err = None
    for url in ENDPOINTS:
        try:
            print(f"Querying {url}...")
            req = urllib.request.Request(
                url, data=data,
                headers={"User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            print(f"  failed: {e}")
            last_err = e
    raise RuntimeError(f"all Overpass mirrors failed: {last_err}")


def main():
    raw = fetch()
    elements = raw.get("elements", [])
    print(f"Got {len(elements)} raw elements")

    out = []
    for el in elements:
        # nodes have lat/lon; ways/relations have a 'center' from out center.
        if el.get("type") == "node":
            lat, lon = el.get("lat"), el.get("lon")
        else:
            c = el.get("center") or {}
            lat, lon = c.get("lat"), c.get("lon")
        if lat is None or lon is None:
            continue

        tags = el.get("tags") or {}
        # Pick the most specific tag for the type label.
        atype = (tags.get("shop")
                 or tags.get("amenity")
                 or tags.get("leisure")
                 or tags.get("railway")
                 or "unknown")
        out.append({"lat": round(lat, 5), "lon": round(lon, 5), "type": atype})

    # Dedupe: a single store often appears as both a node + way; round to ~10m
    # and dedupe on (lat, lon, type).
    seen = set()
    deduped = []
    for a in out:
        key = (a["lat"], a["lon"], a["type"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(a)

    OUT_PATH.write_text(json.dumps(deduped, indent=2) + "\n")
    print(f"Wrote {OUT_PATH} — {len(deduped)} amenities")

    from collections import Counter
    by_type = Counter(a["type"] for a in deduped)
    print("\nBy type:")
    for t, n in by_type.most_common():
        print(f"  {n:>4}  {t}")


if __name__ == "__main__":
    main()
