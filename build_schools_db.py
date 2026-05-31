#!/usr/bin/env python3
"""One-shot build script for schools.json.

Downloads two free public datasets:
  1. CA DOE Public School Directory (pubschls) — names, lat/lon, grade range
  2. CA Smarter Balanced (SBAC) Test Results — % proficient per school

Joins them by CDSCode and writes Alameda County public schools to
schools.json with a composite (ELA + Math) "% met or exceeded" score.

Run manually any time CA DOE publishes new SBAC data (~once per year):
    python3 build_schools_db.py

Output schema (schools.json):
    [
      {
        "cds": "01612596001911",      # CA DOE 14-char school code
        "name": "Hillcrest",
        "lat":  37.8438,
        "lon": -122.2350,
        "gs_low":  "K",                # lowest grade offered
        "gs_high": "8",                # highest grade offered
        "ela_pct":  72.4,              # % met-or-exceeded standard
        "math_pct": 65.1,
        "composite": 68.8,             # mean of ela_pct + math_pct
        "district": "Oakland Unified",
      },
      ...
    ]
"""

import io
import json
import urllib.request
import zipfile
from pathlib import Path

PUBSCHLS_URL = "https://www.cde.ca.gov/SchoolDirectory/Report?rid=dl1&tp=txt&ict=Y"
SBAC_ALAMEDA_ZIP = (
    "https://caaspp-elpac.ets.org/caaspp/researchfiles/sb_ca2024_1_csv_v1.zip"
)
COUNTY_NAME = "Alameda"

OUT_PATH = Path(__file__).parent / "schools.json"

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def load_pubschls():
    """Returns dict cds_code -> {name, lat, lon, gs_low, gs_high, district, city}."""
    print("Fetching CA DOE Public School Directory...")
    raw = _fetch(PUBSCHLS_URL).decode("utf-8", errors="replace")
    out = {}
    lines = raw.split("\n")
    header = lines[0].split("\t")
    idx = {h: i for i, h in enumerate(header)}
    keep_county = COUNTY_NAME.lower()

    for line in lines[1:]:
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) < len(header):
            continue
        if (cols[idx["County"]].strip().lower() != keep_county
                or cols[idx["StatusType"]].strip().lower() != "active"):
            continue
        cds = cols[idx["CDSCode"]].strip()
        try:
            lat = float(cols[idx["Latitude"]])
            lon = float(cols[idx["Longitude"]])
        except (ValueError, IndexError):
            continue
        out[cds] = {
            "cds":      cds,
            "name":     cols[idx["School"]].strip(),
            "district": cols[idx["District"]].strip(),
            "city":     cols[idx["City"]].strip(),
            "lat":      round(lat, 6),
            "lon":      round(lon, 6),
            "gs_low":   cols[idx["GSoffered"]].strip().split("-")[0] if "-" in cols[idx["GSoffered"]] else cols[idx["GSoffered"]].strip(),
            "gs_high":  cols[idx["GSoffered"]].strip().split("-")[-1] if "-" in cols[idx["GSoffered"]] else cols[idx["GSoffered"]].strip(),
        }
    print(f"  {len(out)} active public schools in {COUNTY_NAME} County")
    return out


def load_sbac_scores():
    """Returns dict cds_code -> {ela_pct, math_pct} (% met-or-exceeded standard).

    SBAC research file is caret-delimited. We want:
      - Test Type    = 'B' (Smarter Balanced)
      - Student Group ID = '1' (All Students)
      - Grade        = '13' (overall school summary)
      - Test ID      = '1' (ELA) or '2' (Math)
      - 'Percentage Standard Met and Above' is column index 20
    """
    print("Fetching CA SBAC results (Alameda County)...")
    raw = _fetch(SBAC_ALAMEDA_ZIP)
    z = zipfile.ZipFile(io.BytesIO(raw))
    results_name = next(n for n in z.namelist() if n.endswith("_csv_v1.txt"))
    text = z.read(results_name).decode("utf-8", errors="replace")

    out = {}
    header = None
    for line in text.split("\n"):
        if not line.strip():
            continue
        cols = line.split("^")
        if header is None:
            header = cols
            idx = {h.strip(): i for i, h in enumerate(header)}
            need = ("County Code", "District Code", "School Code", "Test Type",
                    "Test ID", "Student Group ID", "Grade",
                    "Percentage Standard Met and Above")
            for n in need:
                if n not in idx:
                    raise RuntimeError(f"missing column: {n}")
            continue
        # Filters
        if cols[idx["Test Type"]] != "B": continue
        if cols[idx["Student Group ID"]] != "1": continue
        if cols[idx["Grade"]] != "13": continue
        test_id = cols[idx["Test ID"]]
        if test_id not in ("1", "2"): continue
        # Skip aggregate rows (district/county/state) — school code 0000000.
        sc = cols[idx["School Code"]]
        if sc == "0000000": continue

        cds = (cols[idx["County Code"]].zfill(2)
               + cols[idx["District Code"]].zfill(5)
               + sc.zfill(7))
        try:
            pct = float(cols[idx["Percentage Standard Met and Above"]])
        except ValueError:
            continue

        rec = out.setdefault(cds, {})
        rec["ela_pct" if test_id == "1" else "math_pct"] = round(pct, 1)
    print(f"  {len(out)} schools with at least one SBAC subject score")
    return out


def main():
    schools = load_pubschls()
    scores = load_sbac_scores()

    out = []
    matched = 0
    for cds, info in schools.items():
        s = scores.get(cds)
        if not s:
            continue
        ela = s.get("ela_pct")
        math = s.get("math_pct")
        if ela is None and math is None:
            continue
        # Composite: mean of whichever subjects are present.
        present = [v for v in (ela, math) if v is not None]
        composite = round(sum(present) / len(present), 1)
        out.append({
            **info,
            "ela_pct":   ela,
            "math_pct":  math,
            "composite": composite,
        })
        matched += 1

    out.sort(key=lambda x: -x["composite"])
    OUT_PATH.write_text(json.dumps(out, indent=2) + "\n")
    print(f"Wrote {OUT_PATH} — {matched} schools with composite scores")
    print("\nTop 5:")
    for s in out[:5]:
        print(f"  {s['composite']:>5.1f}  {s['name']!r} ({s['city']}, {s['district']})")


if __name__ == "__main__":
    main()
