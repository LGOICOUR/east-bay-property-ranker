"""Refresh list-to-sale ratios from recently sold comps.

Fetches each URL in config.REDFIN_SOLD_CSV_URLS, pulls out (list price,
sale price) pairs per neighborhood, and writes per-neighborhood medians
back to ratios.json. Needs at least MIN_SAMPLES sales per neighborhood
to update; otherwise leaves the existing value in place.

If the sold CSV does not include a list-price column (Redfin's default
sold export often drops it), no ratios can be computed — the existing
ratios.json is left untouched and a warning is logged. Edit ratios.json
by hand in that case, or use a Redfin search configuration that exposes
the 'List Price' column.
"""

import json
import statistics
from collections import defaultdict
from datetime import date
from pathlib import Path

import config
from fetchers import redfin_csv

RATIOS_PATH = Path(__file__).parent / "ratios.json"
MIN_SAMPLES = 3

LIST_PRICE_COLS = ["LIST PRICE", "ORIGINAL LIST PRICE", "LATEST LIST PRICE"]
SALE_PRICE_COLS = ["PRICE", "SOLD PRICE", "LAST SALE PRICE"]


def _first_numeric(row, keys):
    for k in keys:
        v = row.get(k)
        if v in (None, ""):
            continue
        try:
            return float(v)
        except (TypeError, ValueError):
            continue
    return None


def recompute():
    sold_urls = getattr(config, "REDFIN_SOLD_CSV_URLS", None) or []
    if not sold_urls:
        return

    print(f"Recomputing ratios from {len(sold_urls)} sold URL(s)...")
    per_nbhd = defaultdict(list)

    for url in sold_urls:
        try:
            rows = redfin_csv.fetch_csv(url)
        except Exception as e:
            print(f"  ! sold fetch failed ({url[:60]}...): {e}")
            continue

        for row in rows:
            nbhd = (row.get("LOCATION") or "").strip().lower()
            sale = _first_numeric(row, SALE_PRICE_COLS)
            lst = _first_numeric(row, LIST_PRICE_COLS)
            if not (nbhd and sale and lst and lst > 0):
                continue
            per_nbhd[nbhd].append(sale / lst)

    if not per_nbhd:
        print("  ! no (list, sale) pairs parsed — ratios.json unchanged")
        return

    current = json.loads(RATIOS_PATH.read_text()) if RATIOS_PATH.exists() else {
        "default": 1.10, "neighborhoods": {}
    }
    current.setdefault("neighborhoods", {})

    updated = {}
    for nbhd, ratios in per_nbhd.items():
        if len(ratios) < MIN_SAMPLES:
            continue
        current["neighborhoods"][nbhd] = round(statistics.median(ratios), 3)
        updated[nbhd] = (current["neighborhoods"][nbhd], len(ratios))

    current["_meta"] = {
        "last_updated": date.today().isoformat(),
        "source": "Redfin sold CSV via calibrate.py",
        "min_samples": MIN_SAMPLES,
    }
    RATIOS_PATH.write_text(json.dumps(current, indent=2) + "\n")

    if updated:
        for nbhd, (ratio, n) in sorted(updated.items()):
            print(f"  {nbhd}: {ratio} (n={n})")
    else:
        print(f"  ! no neighborhood had >= {MIN_SAMPLES} samples — ratios.json unchanged")
