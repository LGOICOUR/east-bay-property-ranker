#!/usr/bin/env python3
"""One-shot build script for hpi.json — California Healthy Places Index 3.0.

OPTIONAL, and not run by the pipeline. HPI data is NOT bundled in this repo
because of the HPI license (see DATA_LICENSES.md); the ranker runs fine without
it. Run this only if you want the HPI signal, and review the terms first:
  Terms:        https://www.healthyplacesindex.org/terms-and-conditions
  Official API: https://api.healthyplacesindex.org/documentation
This convenience script reads the HPI map's public backing service at
heat.healthyplacesindex.org (no auth). Prefer the official API above for any
supported or production use. Generated data is subject to HPI's terms, not this
repo's MIT license.

HPI is a UC Berkeley + Public Health Alliance composite that combines 25
indicators across economic, education, housing, neighborhood, social,
clean-environment, and pollution domains into a single 0–1 percentile
per California census tract. Higher percentile = healthier place. Annual
update; current version is HPI 3.0 (2022 data).

Run when you want to refresh (yearly is plenty):
    python3 build_hpi_db.py

Output schema (hpi.json):
    {
      "06001400100": {"value": 0.523, "percentile": 0.872},
      ...
    }
"""

import json
import urllib.request
from pathlib import Path

OUT_PATH = Path(__file__).parent / "hpi.json"

# Parameters below match the HPI map's public API (map.healthyplacesindex.org).
# The 'indicator' id is "HPI: California Healthy Places Index 3.0 Score" (from
# /api/v1/indicators); geography=14 is "Tracts". See the official API docs for
# supported equivalents: https://api.healthyplacesindex.org/documentation
API_URL = "https://heat.healthyplacesindex.org/api/v1/indicator/"
HPI_INDICATOR_ID = 266
HPI_YEAR = "2022"
GEOGRAPHY_TRACT = 14

# County FIPS prefix for Alameda. The HPI dataset is statewide; we trim to
# our county's tracts to keep the bundled file small. Bump this list if the
# search ever expands beyond Alameda County.
KEEP_COUNTY_FIPS = ("06001",)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    ),
    "Origin":  "https://map.healthyplacesindex.org",
    "Referer": "https://map.healthyplacesindex.org/",
    "Content-Type": "application/json",
}


def fetch():
    body = json.dumps({
        "indicator":  HPI_INDICATOR_ID,
        "year":       HPI_YEAR,
        "geography":  GEOGRAPHY_TRACT,
        "attributes": ["value", "percentile"],
    }).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    print("Fetching HPI 3.0 statewide tract data...")
    doc = fetch()
    rows = doc.get("response", [])
    print(f"  {len(rows)} statewide tracts received")

    keep = {}
    for r in rows:
        gid = r.get("geoid") or ""
        if not any(gid.startswith(p) for p in KEEP_COUNTY_FIPS):
            continue
        keep[gid] = {
            "value":      round(r["value"],      4) if r.get("value") is not None else None,
            "percentile": round(r["percentile"], 4) if r.get("percentile") is not None else None,
        }
    print(f"  {len(keep)} tracts in {KEEP_COUNTY_FIPS}")

    OUT_PATH.write_text(json.dumps(keep, indent=2, sort_keys=True) + "\n")
    print(f"Wrote {OUT_PATH}")

    # Sanity peek
    pcts = sorted([v["percentile"] for v in keep.values() if v["percentile"] is not None])
    if pcts:
        n = len(pcts)
        p = lambda q: pcts[min(int(q * n), n - 1)]
        print(f"  percentile distribution: p10={p(0.1):.2f} p50={p(0.5):.2f} p90={p(0.9):.2f}")


if __name__ == "__main__":
    main()
