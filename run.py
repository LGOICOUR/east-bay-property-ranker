#!/usr/bin/env python3
"""East Bay property ranker — main entry point.

Usage:
    ./run.py          # fetch, rank, update dashboard
    ./run.py --demo   # force demo data regardless of config

If REDFIN_CSV_URLS is empty, demo mode kicks in automatically with a warning.
"""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import calibrate
import config
import dashboard
import enrich
import fetchers
import score
import store
from fetchers import ca_seismic, calfire_fhsz


def demo_listings():
    """Fake data so you can see the pipeline work before setting up URLs."""
    return [
        {"source": "demo", "mls_id": "D1", "address": "3945 Maybelle Ave",
         "city": "Oakland", "neighborhood": "redwood heights",
         "list_price": 795_000, "beds": 3, "baths": "2", "sqft": 1450,
         "year_built": 1948, "days_on_market": 5,
         "url": "https://www.redfin.com/"},
        {"source": "demo", "mls_id": "D2", "address": "2828 Carmel St",
         "city": "Oakland", "neighborhood": "laurel",
         "list_price": 650_000, "beds": 2, "baths": "1", "sqft": 1100,
         "year_built": 1925, "days_on_market": 12,
         "url": "https://www.redfin.com/"},
        {"source": "demo", "mls_id": "D3", "address": "500 Nowhere Ln",
         "city": "Oakland", "neighborhood": "rockridge",
         "list_price": 1_200_000, "beds": 4, "baths": "3", "sqft": 2200,
         "year_built": 1960, "days_on_market": 3,
         "url": "https://www.redfin.com/"},
        {"source": "demo", "mls_id": "D4", "address": "4100 Fair Ave",
         "city": "Oakland", "neighborhood": "redwood heights",
         "list_price": 875_000, "beds": 3, "baths": "2", "sqft": 1600,
         "year_built": 1952, "days_on_market": 8,
         "url": "https://www.redfin.com/"},
    ]


def main():
    force_demo = "--demo" in sys.argv
    no_sources = not config.REDFIN_CSV_URLS
    demo = force_demo or no_sources

    if force_demo:
        print("East Bay Ranker — demo mode (--demo)")
    elif no_sources:
        print("East Bay Ranker — demo mode (no REDFIN_CSV_URLS configured)")
    else:
        print("East Bay Ranker — live fetch")

    store.init_db()
    skip_db = os.environ.get("SKIP_DB") == "1"

    if demo:
        listings = demo_listings()
    else:
        try:
            calibrate.recompute()
        except Exception as e:
            print(f"  ! ratio recompute failed, continuing with existing ratios: {e}")
        listings = fetchers.fetch_all()

    excluded = config.EXCLUDE_PROPERTY_TYPES
    if excluded:
        before = len(listings)
        listings = [
            l for l in listings
            if not any(bad in (l.get("property_type") or "") for bad in excluded)
        ]
        dropped = before - len(listings)
        if dropped:
            print(f"  dropped {dropped} listing(s) matching {sorted(excluded)}")

    allowed = {c.lower() for c in getattr(config, "ALLOWED_CITIES", ())}
    if allowed:
        before = len(listings)
        listings = [
            l for l in listings
            if (l.get("city") or "").strip().lower() in allowed
        ]
        dropped = before - len(listings)
        if dropped:
            print(f"  dropped {dropped} listing(s) outside {sorted(allowed)}")

    max_dom = getattr(config, "MAX_DAYS_ON_MARKET", None)
    if max_dom is not None:
        before = len(listings)
        listings = [
            l for l in listings
            if l.get("days_on_market") is not None
            and l["days_on_market"] <= max_dom
        ]
        dropped = before - len(listings)
        if dropped:
            print(f"  dropped {dropped} listing(s) with DOM > {max_dom} or missing")

    print(f"  {len(listings)} listings total")

    listings = enrich.enrich_all(listings)
    listings = enrich.enrich_schools(listings)
    listings = enrich.enrich_amenities(listings)

    if not demo:
        try:
            listings = enrich.enrich_hpi(listings)
            attached = sum(1 for l in listings if l.get("hpi_pctile") is not None)
            print(f"  HPI: {attached}/{len(listings)} listings tagged with tract percentile")
        except Exception as e:
            print(f"  ! HPI enrichment failed, skipping: {e}")

        try:
            polygons = calfire_fhsz.fetch()
            print(f"  FHSZ feed: {len(polygons)} polygons")
            listings = enrich.enrich_fire(listings, polygons)
        except Exception as e:
            print(f"  ! FHSZ fetch failed, skipping fire enrichment: {e}")

        try:
            seismic_polys = ca_seismic.fetch()
            print(f"  seismic feed: {len(seismic_polys)} polygons")
            listings = enrich.enrich_seismic(listings, seismic_polys)
        except Exception as e:
            print(f"  ! seismic fetch failed, skipping earthquake enrichment: {e}")

    ranked = score.rank(listings)

    if skip_db:
        current = [{**l, "breakdown_json": json.dumps(l.get("breakdown", {}))}
                   for l in ranked]
    else:
        store.upsert(ranked)
        current = store.load_current()

    out = dashboard.render(current)
    print(f"  dashboard: file://{out.resolve()}")

    top = current[:3]
    if top:
        print("\nTop 3:")
        for l in top:
            print(f"  {l['score']:.2f}  {l['address']}  "
                  f"(${l['list_price']:,} → est ${l['predicted_sale_price']:,})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
