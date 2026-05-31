# East Bay Property Ranker

Fetches East Bay real estate listings, scores them against weighted criteria,
and emails a ranked digest. Runs three ways:

- **Locally on macOS** via launchd (keeps full SQLite history)
- **In GitHub Actions** — manual by default, with an optional daily-email cron
- **On-demand** via Claude Dispatch (drive it from your phone)

## 1. One-time local setup

```bash
git clone https://github.com/LGOICOUR/east-bay-property-ranker.git
cd east-bay-property-ranker
python3 run.py --demo          # confirms everything works
open dashboard.html            # inspect the generated dashboard
```

The tool needs only Python 3.10+ — standard library, no `pip install`.

Then edit `config.py` and paste your Redfin CSV URLs into `REDFIN_CSV_URLS`.

### Getting Redfin CSV URLs

1. Go to redfin.com, build a search (Oakland + Redwood Heights, <$1M, etc.)
2. Scroll to the bottom of the results and click "(Download All)"
3. In your browser's download history, copy the URL of the CSV
4. Paste into `REDFIN_CSV_URLS` in `config.py`
5. Repeat for each neighborhood/search you want to track

Redfin caps exports at 350 listings per search, so use several narrow
searches rather than one broad one.

## 2. Schedule on macOS (launchd)

Apple deprecated cron; launchd is the modern equivalent and handles sleep/wake
correctly. Create `~/Library/LaunchAgents/com.you.eastbayranker.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.you.eastbayranker</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>/Users/YOURNAME/path/to/eastbay_ranker/run.py</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/Users/YOURNAME/path/to/eastbay_ranker</string>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>7</integer>
    <key>Minute</key><integer>0</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>/Users/YOURNAME/path/to/eastbay_ranker/cron.log</string>
  <key>StandardErrorPath</key>
  <string>/Users/YOURNAME/path/to/eastbay_ranker/cron.log</string>
</dict>
</plist>
```

Then load it:

```bash
launchctl load ~/Library/LaunchAgents/com.you.eastbayranker.plist

# to run immediately for testing:
launchctl start com.you.eastbayranker

# to unload later:
launchctl unload ~/Library/LaunchAgents/com.you.eastbayranker.plist
```

If your laptop is asleep at 7am, launchd runs the job when it wakes — unlike
classic cron which silently skips missed runs.

## 3. GitHub Actions + daily email

The repo includes a GitHub Actions workflow that ranks listings and emails the
result. **By default it only runs when you click "Run workflow"** (manual
dispatch) — the daily `schedule` and run-on-push triggers are commented out in
`.github/workflows/ranker.yml`, so a fresh clone never runs unattended.
Uncomment them to enable the daily email.

Secrets required (repo Settings → Secrets and variables → Actions):
- `GMAIL_APP_PASSWORD` — a Gmail App Password (needs 2FA enabled first;
  generate at myaccount.google.com/apppasswords)

Set the sender/recipient: replace `your-email@gmail.com` in
`.github/workflows/ranker.yml` (three places) with your own address.

**Heads-up:** the CI run uses `SKIP_DB=1`, so history isn't retained between
runs. Your local laptop run is the source of truth for history, price
changes, and long-term calibration.

## 4. Talk to it from your phone via Dispatch

Dispatch lets you tell Claude on your laptop to do things from the Claude
mobile app. Once set up (see Anthropic's help docs for pairing), you can
send messages like:

- *"Run the ranker now and tell me the top 3."*
- *"Edit config.py — add Glenview to TARGET_NEIGHBORHOODS and re-run."*
- *"Drop the price ceiling to $850k, re-rank, and open the dashboard."*
- *"Why did 3945 Maybelle score 0.5? Show me the breakdown."*

Dispatch requires your laptop to be awake with the Claude Desktop app running.
Enable the "prevent sleep" toggle during Dispatch setup.

## Data sources

Sources live under `fetchers/`. Each module exposes a `fetch() -> list[dict]`
function returning listings in the normalized schema. The aggregator in
`fetchers/__init__.py` runs them all, tolerates individual failures, and
dedupes by `mls_id` / `address`.

To add a new source:

1. Create `fetchers/my_source.py` with a top-level `fetch()`
2. Normalize its output to match `fetchers/redfin_csv.py`'s `normalize()`
3. Add `("my_source", my_source.fetch)` to `FETCHERS` in `fetchers/__init__.py`

Currently active: **Redfin CSV**. Candidates for expansion (see discussion in
commit history): HUD Homes (low East Bay volume, JS-driven site), Craigslist
FSBO (ToS issues, low volume), Zillow FSBO filter (anti-scrape measures),
Alameda County Assessor Open Data (public, best for parcel enrichment and
sold-price validation — doesn't carry list price).

## Calibrating list-to-sale ratios

`enrich.py` predicts sale price by multiplying list price by a per-neighborhood
ratio stored in `ratios.json`. Defaults are rough guesses — update them:

- **Manually**: edit `ratios.json` directly.
- **Automatically**: add Redfin *sold* search URLs to `REDFIN_SOLD_CSV_URLS` in
  `config.py`. On each run, `calibrate.py` pulls those CSVs, extracts
  (list, sale) pairs by neighborhood, and writes the median back. Needs at
  least 3 sales per neighborhood to update. Note: Redfin's default sold export
  may not include a list-price column — when that's the case, calibration
  no-ops and the existing ratios.json is left in place.

## Tuning the ranker

Everything lives in `config.py`. Each criterion is a function returning
a score in [0, 1] plus a weight. To add "prefers larger homes":

```python
def score_sqft(listing):
    sqft = listing.get("sqft")
    if sqft is None: return None
    if sqft >= 1800: return 1.0
    if sqft <= 900:  return 0.0
    return (sqft - 900) / 900

CRITERIA = [
    {"name": "predicted_price", "score_fn": score_predicted_price, "weight": 2.0},
    {"name": "neighborhood",    "score_fn": score_neighborhood,    "weight": 1.5},
    {"name": "sqft",            "score_fn": score_sqft,            "weight": 0.5},
]
```

Weights are relative — they don't need to sum to anything particular.

## Bundled data & licenses

This project's code is MIT-licensed (see `LICENSE`), but the bundled and fetched
**data** comes from third parties under their own terms — see **`DATA_LICENSES.md`**:

- `amenities.json` — © OpenStreetMap contributors, ODbL (attribution + share-alike)
- `schools.json` — California Dept. of Education (CAASPP / Smarter Balanced), public data
- `hpi.json` — California Healthy Places Index; **not bundled** due to its license.
  Run `build_hpi_db.py` to generate it locally if you want the HPI signal; the
  ranker runs fine without it (that criterion is just skipped).
- Live feeds (CalFire FHSZ, CGS seismic, FCC census geocoder) are queried at
  runtime, not redistributed here.

## Files

- `run.py` — entry point; `SKIP_DB=1` env var toggles CI mode
- `config.py` — **the main file you'll edit**: criteria, weights, URLs
- `score.py` — weighted scoring engine
- `enrich.py` — predicted price + HPI / schools / fire / seismic / amenities signals
- `calibrate.py` — refreshes `ratios.json` from Redfin sold CSVs
- `ratios.json` — per-neighborhood list-to-sale ratios (this project's own data)
- `fetchers/` — `redfin_csv.py` (active) + `calfire_fhsz.py`, `ca_seismic.py`,
  `oakland_crime.py` (live feeds fetched at runtime)
- `build_amenities_db.py` / `build_schools_db.py` / `build_hpi_db.py` — one-shot
  scripts that (re)generate the bundled data files
- `amenities.json`, `schools.json` — bundled derived data (see `DATA_LICENSES.md`)
- `hpi.json` — **not bundled** (HPI license); generate with `build_hpi_db.py`
- `store.py` — SQLite persistence + history
- `dashboard.py` — HTML renderer (also used as email body)
- `.github/workflows/ranker.yml` — manual (or optional daily) ranker + Gmail sender
- `DATA_LICENSES.md` — provenance + license for all bundled/fetched data
- `data/listings.db` — SQLite (laptop only; gitignored)
- `dashboard.html` — generated dashboard (gitignored)

## Roadmap

- **Calibration loop** — when tracked listings close, compare predicted vs.
  actual, nudge ratios automatically (requires persistent local DB)
- **Alerts** — send only when a listing scores above a threshold, rather
  than daily full digest
- **Parcel enrichment** from Alameda County Assessor Open Data (lot size,
  tax history, year built if missing)
- **More criteria** — lot size, schools, commute, walk score, fire/flood
  zones, foundation type
