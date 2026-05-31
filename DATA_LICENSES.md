# Data sources & licenses

This project's **code** is MIT-licensed (see [`LICENSE`](LICENSE)). The **data**
it uses comes from third parties under their own terms, summarized below. Where a
dataset permits redistribution with attribution, a generated copy is bundled;
where it does not, the data is **not** included and you regenerate it yourself
with the matching `build_*.py` script.

## Bundled in this repo

### `amenities.json` — OpenStreetMap
Walkable-amenity points derived from OpenStreetMap via the Overpass API.
© OpenStreetMap contributors, licensed under the **Open Database License (ODbL)**.
You may use, share, and adapt this data **with attribution and share-alike**; any
use of `amenities.json` must credit OpenStreetMap contributors.
- License: https://www.openstreetmap.org/copyright
- Attribution guidelines: https://osmfoundation.org/wiki/Attribution_Guidelines

Regenerate: `python3 build_amenities_db.py`

### `schools.json` — California Department of Education
School locations (Public School Directory) joined with CAASPP / Smarter Balanced
(SBAC) proficiency results — both published by the California Department of
Education as public records. Attribution: *California Department of Education,
CAASPP / Smarter Balanced*.
- CAASPP results: https://caaspp-elpac.ets.org/
- CDE data files: https://www.cde.ca.gov/ds/

Regenerate: `python3 build_schools_db.py`

### `ratios.json` — this project
Per-neighborhood list-to-sale ratios computed by this project. No third-party
license; covered by this repo's MIT license.

## NOT bundled — generate locally

### `hpi.json` — California Healthy Places Index (HPI)
The HPI dataset (Public Health Alliance of Southern California / UC Berkeley) is
published under terms that restrict redistribution and commercial use, so **HPI
data is intentionally not included in this repository** and is git-ignored. The
ranker runs fine without it — the HPI criterion is simply skipped.

To enable the HPI signal, review the terms and generate the file yourself:
- Terms & conditions: https://www.healthyplacesindex.org/terms-and-conditions
- Official API: https://api.healthyplacesindex.org/documentation

Then run `python3 build_hpi_db.py`. The resulting `hpi.json` is subject to HPI's
terms, **not** this repo's MIT license.

## Fetched live at runtime (not redistributed)

These are queried per run and never stored in the repo:

- **CalFire Fire Hazard Severity Zones (FHSZ)** — wildfire-risk polygons.
- **California Geological Survey** — seismic-hazard zones.
- **FCC Census Block / Area API** — latitude/longitude → census tract.
- **Redfin** — listing CSV exports you configure in `config.py`. Note that
  Redfin's Terms of Service restrict automated access; you are responsible for
  your own use of their data.
