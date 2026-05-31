"""Aggregator for all listing sources.

Each fetcher exposes a `fetch() -> list[dict]` returning listings in the
normalized schema (see redfin_csv.normalize for the shape). To add a new
source (HUD, Alameda Assessor, Zillow, etc.):

    1. Create fetchers/my_source.py with a top-level `fetch()` function
    2. Normalize its output to the same schema as redfin_csv.normalize
    3. Add ('my_source', my_source.fetch) to FETCHERS below

`fetch_all()` runs every active fetcher, tolerates individual failures,
and dedupes by mls_id / address.
"""

import config
from . import redfin_csv


def _redfin_fetch():
    return redfin_csv.fetch_all(config.REDFIN_CSV_URLS)


FETCHERS = [
    ("redfin", _redfin_fetch),
]


def fetch_all():
    seen = set()
    out = []
    for name, fn in FETCHERS:
        try:
            results = fn() or []
        except Exception as e:
            print(f"  ! fetcher '{name}' failed: {e}")
            continue
        for listing in results:
            key = listing.get("mls_id") or listing.get("address")
            if key and key not in seen:
                seen.add(key)
                out.append(listing)
        print(f"  fetcher '{name}': {len(results)} listings")
    return out
