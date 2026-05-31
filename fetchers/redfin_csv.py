"""Fetch listings from Redfin 'Download all' CSV URLs.

Redfin exposes a CSV export on every search results page. This is a sanctioned
download (the 'Download all' button on the search page) so it's ToS-safe, though
rate limits still apply — don't hit it more than a couple times per hour.

To get a URL: go to redfin.com, build your search, click 'Download all' once to
confirm it works, then copy the URL from your browser's network tab or the
download link. Paste it into REDFIN_CSV_URLS in config.py.
"""

import csv
import io
import urllib.request


# Redfin blocks default python-urllib user agents. A normal browser UA works.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}


def fetch_csv(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
    return list(csv.DictReader(io.StringIO(raw)))


def normalize(row):
    """Map Redfin CSV columns to our internal listing schema.
    Redfin's column names are stable; if they change, update here only."""
    def to_int(v):
        try: return int(float(v))
        except (TypeError, ValueError): return None

    return {
        "source": "redfin",
        "mls_id": row.get("MLS#") or row.get("LISTING ID"),
        "address": row.get("ADDRESS"),
        "city": row.get("CITY"),
        "zip": row.get("ZIP OR POSTAL CODE"),
        "neighborhood": (row.get("LOCATION") or "").lower(),
        "property_type": (row.get("PROPERTY TYPE") or "").lower(),
        "list_price": to_int(row.get("PRICE")),
        "beds": to_int(row.get("BEDS")),
        "baths": row.get("BATHS"),
        "sqft": to_int(row.get("SQUARE FEET")),
        "year_built": to_int(row.get("YEAR BUILT")),
        "days_on_market": to_int(row.get("DAYS ON MARKET")),
        "url": row.get("URL (SEE https://www.redfin.com/buy-a-home/comparative-market-analysis FOR INFO ON PRICING)") or row.get("URL"),
        "lat": row.get("LATITUDE"),
        "lon": row.get("LONGITUDE"),
    }


def fetch_all(urls):
    """Fetch every configured URL, dedupe by mls_id, return normalized listings."""
    seen = set()
    out = []
    for url in urls:
        try:
            rows = fetch_csv(url)
        except Exception as e:
            print(f"  ! failed to fetch {url[:80]}...: {e}")
            continue
        for row in rows:
            listing = normalize(row)
            key = listing["mls_id"] or listing["address"]
            if key and key not in seen:
                seen.add(key)
                out.append(listing)
    return out
