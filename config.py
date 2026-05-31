"""
Configuration for East Bay property ranker.

This is the main file you'll edit to tune the ranking. Each criterion has:
  - a `score_fn` that maps a listing to a [0.0, 1.0] score (higher = better fit)
  - a `weight` that determines its importance in the final ranking

Final score = sum(weight_i * score_i) / sum(weights)

Philosophy: we trust Redfin's AVM for the composite value signal (it already
embeds hedonic features like schools, comps, lot size, condition). On top of
that we only add signals Redfin does NOT bake into its price model:
  - local crime density (Oakland PD's rolling 90-day feed)
  - wildfire hazard zone (CalFire FHSZ, required for CA real-estate disclosure
    but not in the Redfin Estimate)
The neighborhood tier stays as a light thumb-on-the-scale for user preference;
its weight is kept low on purpose to avoid double-counting what price already
captures.
"""

# --- Price thresholds ---------------------------------------------------------
PRICE_CEILING = 900_000  # hard: predicted sale must go below this
PRICE_IDEAL = 700_000    # score peaks at or below this


# --- Property types to drop entirely ------------------------------------------
# Matched as a substring against the PROPERTY TYPE column (lower-cased).
# Condos and vacant lots are both outside what the user wants.
EXCLUDE_PROPERTY_TYPES = {"condo", "vacant land"}


# --- City allowlist -----------------------------------------------------------
# Redfin's city region IDs cover adjacent ZIPs, so an Oakland search pulls in
# Emeryville and San Leandro listings. This pins the final set to just the
# cities you want. The example below is an East Bay set — edit for your market.
# Compared case-insensitively.
ALLOWED_CITIES = {"oakland", "berkeley", "alameda", "piedmont"}


# --- Recency window -----------------------------------------------------------
# Cap on Redfin's DAYS ON MARKET column so the daily email only covers fresh
# inventory. 3 days ~= 72 hours, which gives a one-day buffer if a scheduled
# run is missed. Listings with no DOM value are treated as "unknown age" and
# dropped (safer than letting stale data repeat day after day).
MAX_DAYS_ON_MARKET = 3


# --- Healthy Places Index ------------------------------------------------------
# California HPI 3.0 (UC Berkeley + Public Health Alliance) — composite of 25
# indicators across economic, education, housing, neighborhood, social,
# clean-environment, and pollution domains, rolled up to a 0–1 statewide
# percentile per census tract. Higher percentile = healthier place.
#
# Replaces the per-listing OPD CrimeWatch signal because that feed has
# structural coverage gaps near Port of Oakland Police jurisdictions
# (OAK Airport, Hegenberger commercial corridor) — see fetchers/oakland_crime.py
# (kept for reference, no longer wired into run.py).
#
# HPI's "neighborhood" sub-domain includes its own crime component (sourced
# from CDPH death-record + DOJ data, not from individual police feeds), so
# the safety signal is preserved without the jurisdictional dropout.
# Tract-level resolution is coarser than radius-based crime density, but
# Oakland's tract boundaries align well with neighborhood-character changes.


# --- School quality scoring ---------------------------------------------------
# Replaces the old hand-curated neighborhood-tier list. school_score is the
# mean SBAC "% met or exceeded standard" across the listing's nearest
# elementary, middle, and high (see enrich.enrich_schools). Roughly:
#   90+ % proficient = top-decile schools (Piedmont, parts of N. Berkeley)
#   60 %             = solid suburban-tier
#   40 %             = California state median
#   20 %             = bottom-tier
SCHOOL_IDEAL  = 80.0   # at/above: score 1.0
SCHOOL_FLOOR  = 25.0   # at/below: score 0.0


# --- Seismic-hazard scoring ---------------------------------------------------
# CGS regulated zones. Fault zone (active surface rupture) is materially
# worse than liquefaction (shaking-induced ground failure) — both are
# disclosable and affect insurance, but only fault zones effectively kill
# new vertical construction. Outside both = clean.
SEISMIC_SCORES = {
    None:           1.00,
    "liquefaction": 0.50,
    "fault_zone":   0.10,
}


# --- Walkable-amenities scoring -----------------------------------------------
# Count of walkable POIs (cafes, restaurants, groceries, parks, transit)
# within AMENITIES_RADIUS_M of the listing. Calibrated against East Bay
# typical density:
#   ~ 5 = sparse residential street
#   ~25 = walkable commercial corridor (Piedmont Ave, Solano Ave)
#   ~50+ = downtown / dense mixed-use
AMENITIES_FLOOR = 0     # at/below: 0.0
AMENITIES_IDEAL = 30    # at/above: 1.0


# --- Wildfire hazard scoring --------------------------------------------------
# CalFire FHSZ codes (1/2/3 = Moderate/High/Very High). 0 means outside all
# mapped zones — the safest case. These are mandatory real-estate disclosure
# categories in CA (AB38) and are NOT in Redfin's AVM.
# A Very High zone is a serious material risk (insurance non-renewal, home
# hardening mandates, defensible-space costs) — the gradient is steep on purpose.
FIRE_SCORES = {
    0: 1.00,  # outside any FHSZ
    1: 0.70,  # Moderate
    2: 0.35,  # High
    3: 0.05,  # Very High
}


# --- Scoring functions --------------------------------------------------------
# Each takes a listing dict and returns a float in [0, 1].
# Return None if data is missing — the ranker renormalizes over what's left.

def score_predicted_price(listing):
    """Score based on predicted sale price vs. $900k ceiling.
    1.0 at/below $700k, linearly falling to 0.0 at $900k, 0.0 above."""
    price = listing.get("predicted_sale_price")
    if price is None:
        return None
    if price <= PRICE_IDEAL:
        return 1.0
    if price >= PRICE_CEILING:
        return 0.0
    return 1.0 - (price - PRICE_IDEAL) / (PRICE_CEILING - PRICE_IDEAL)


def score_schools(listing):
    """Mean SBAC % proficient across nearest elementary/middle/high. Linear
    from SCHOOL_FLOOR (0.0) to SCHOOL_IDEAL (1.0). None if no school within
    range or listing lacks lat/lon."""
    s = listing.get("school_score")
    if s is None:
        return None
    if s >= SCHOOL_IDEAL:
        return 1.0
    if s <= SCHOOL_FLOOR:
        return 0.0
    return (s - SCHOOL_FLOOR) / (SCHOOL_IDEAL - SCHOOL_FLOOR)


def score_hpi(listing):
    """Map the listing's HPI percentile (0-1) directly to a fitness score.
    HPI is already in the orientation we want: 0 = least healthy, 1 = most
    healthy. None if the listing's tract isn't in our bundled table (e.g.,
    out-of-county) or it has no lat/lon."""
    p = listing.get("hpi_pctile")
    if p is None:
        return None
    return max(0.0, min(1.0, p))


def score_fire(listing):
    """Maps CalFire FHSZ code to a fitness score. 0=outside all zones (best),
    3=Very High (worst). None if the listing has no lat/lon."""
    zone = listing.get("fire_zone")
    if zone is None:
        return None
    return FIRE_SCORES.get(zone, FIRE_SCORES[0])


def score_earthquake(listing):
    """Maps CGS seismic-hazard tag to a fitness score. None=outside all
    regulated zones (best), 'liquefaction' (mid), 'fault_zone' (worst).
    Returns None if the listing has no lat/lon."""
    if "seismic_risk" not in listing:
        return None
    risk = listing["seismic_risk"]
    return SEISMIC_SCORES.get(risk, SEISMIC_SCORES[None])


def score_amenities(listing):
    """Linear from AMENITIES_FLOOR (0.0) to AMENITIES_IDEAL (1.0) walkable
    POIs within ~0.5 mi. None if listing has no lat/lon."""
    n = listing.get("amenity_count")
    if n is None:
        return None
    if n >= AMENITIES_IDEAL:
        return 1.0
    if n <= AMENITIES_FLOOR:
        return 0.0
    return (n - AMENITIES_FLOOR) / (AMENITIES_IDEAL - AMENITIES_FLOOR)


# --- Criteria registry --------------------------------------------------------
# Price + HPI (composite neighborhood quality, replaces crime) lead at 1.0.
# Walkable amenities and schools at 0.5 each. Fire and earthquake are the
# orthogonal risk axes.
CRITERIA = [
    {"name": "predicted_price",   "score_fn": score_predicted_price, "weight": 1.0},
    {"name": "hpi",               "score_fn": score_hpi,             "weight": 1.0},
    {"name": "walkable_amenities","score_fn": score_amenities,       "weight": 0.5},
    {"name": "schools",           "score_fn": score_schools,         "weight": 0.5},
    {"name": "fire",              "score_fn": score_fire,            "weight": 0.3},
    {"name": "earthquake",        "score_fn": score_earthquake,      "weight": 0.2},
]


# --- Data sources -------------------------------------------------------------
# Redfin "Download all" CSV URLs from saved searches (ACTIVE listings).
# Covers Oakland (region_id=13654), Berkeley (1590), and Alameda (117), all
# at region_type=6 (city). Oakland gets two price-band URLs because it has
# ~350 listings in the $490k-$950k range alone; Berkeley and Alameda each
# fit in a single URL.
#
# Price floor at $490k is deliberate — the user chose to drop the $300-490k
# band on the theory that homes that cheap in the East Bay are cheap for
# reasons (condition, deal issues, problem areas) that won't rank well anyway.
REDFIN_CSV_URLS = [
    # ▼ Paste YOUR Redfin "Download All" CSV URLs here (see README, section 1).
    #   While this list is empty, `python3 run.py` runs in DEMO mode, so you can
    #   confirm everything works before wiring up your own searches.
    #
    #   The lines below are kept as a working example of the URL shape (an East
    #   Bay set) — delete them, or uncomment and swap region_id/price for your
    #   own market:
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=700000&min_price=490000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=13654&region_type=6&sf=1,2,3,5,6,7&status=9&uipt=1,2,3,4,5,6,7,8&v=8",  # Oakland $490k-$700k
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=950000&min_price=700000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=13654&region_type=6&sf=1,2,3,5,6,7&status=9&uipt=1,2,3,4,5,6,7,8&v=8",  # Oakland $700k-$950k
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=950000&min_price=490000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=1590&region_type=6&sf=1,2,3,5,6,7&status=9&uipt=1,2,3,4,5,6,7,8&v=8",  # Berkeley $490k-$950k
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=950000&min_price=490000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=117&region_type=6&sf=1,2,3,5,6,7&status=9&uipt=1,2,3,4,5,6,7,8&v=8",  # Alameda $490k-$950k
]

# Optional: Redfin sold-listing CSV URLs for the same neighborhoods.
# When set, calibrate.py uses these to compute real list-to-sale ratios and
# overwrite ratios.json. Same URL shape as above but with status=128 (sold)
# and sold_within_days filter.
REDFIN_SOLD_CSV_URLS = [
    # Optional — only needed if you want calibrate.py to auto-tune list-to-sale
    # ratios. Paste your own sold-search CSV URLs, or uncomment the East Bay
    # examples below. Leave empty to keep the defaults in ratios.json.
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=1500000&min_price=300000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=13654&region_type=6&sf=1,2,3,5,6,7&sold_within_days=180&status=128&uipt=1,2,3,4,5,6,7,8&v=8",  # Oakland sold, 180d
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=1500000&min_price=300000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=1590&region_type=6&sf=1,2,3,5,6,7&sold_within_days=180&status=128&uipt=1,2,3,4,5,6,7,8&v=8",  # Berkeley sold, 180d
    # "https://www.redfin.com/stingray/api/gis-csv?al=1&market=bayarea&max_price=1500000&min_price=300000&num_homes=350&ord=redfin-recommended-asc&page_number=1&region_id=117&region_type=6&sf=1,2,3,5,6,7&sold_within_days=180&status=128&uipt=1,2,3,4,5,6,7,8&v=8",  # Alameda sold, 180d
]
