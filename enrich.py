"""Enrichment steps that add derived fields to raw listings.

Currently:
  - predict_sale_price: list_price * per-neighborhood ratio → predicted_sale_price
  - enrich_hpi: lat/lon → census tract → CA Healthy Places Index → hpi_pctile
  - enrich_fire: point-in-polygon vs CalFire FHSZ zones → fire_zone (int or None)
  - enrich_seismic: PIP vs CGS seismic zones → seismic_risk (str or None)
  - enrich_schools: nearest-school SBAC proficiency lookup → school_score (0-100)
  - enrich_amenities: count of OSM walkable POIs within radius → amenity_count
"""

import json
import math
import urllib.parse
import urllib.request
from pathlib import Path

RATIOS_PATH = Path(__file__).parent / "ratios.json"


def _load_ratios():
    if not RATIOS_PATH.exists():
        return {"default": 1.10, "neighborhoods": {}}
    return json.loads(RATIOS_PATH.read_text())


def predict_sale_price(listing):
    ratios = _load_ratios()
    list_price = listing.get("list_price")
    if not list_price:
        listing["predicted_sale_price"] = None
        return listing

    nbhd = (listing.get("neighborhood") or "").lower()
    # Substring match so "upper laurel" picks up its own ratio rather than
    # falling through to default. Longer keys take precedence when nested.
    ratio = ratios["default"]
    best_match_len = 0
    for key, value in ratios["neighborhoods"].items():
        if key in nbhd and len(key) > best_match_len:
            ratio = value
            best_match_len = len(key)
    listing["predicted_sale_price"] = int(list_price * ratio)
    listing["predicted_ratio"] = ratio
    return listing


def enrich_all(listings):
    return [predict_sale_price(l) for l in listings]


# --- Crime enrichment ---------------------------------------------------------

def _haversine_m(lat1, lon1, lat2, lon2):
    R = 6_371_000
    lat1_r, lat2_r = math.radians(lat1), math.radians(lat2)
    dlat = lat2_r - lat1_r
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1_r) * math.cos(lat2_r) * math.sin(dlon / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def _float_or_none(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# --- Healthy Places Index enrichment ------------------------------------------

HPI_PATH = Path(__file__).parent / "hpi.json"
FCC_GEOCODER_URL = "https://geo.fcc.gov/api/census/area"


def _load_hpi():
    if not HPI_PATH.exists():
        return {}
    return json.loads(HPI_PATH.read_text())


def _lookup_tract(lat, lon, cache):
    """lat/lon → 11-char census tract GEOID via FCC's free Census Block API.
    Cached by rounded coords so a cluster of listings on the same block only
    pays for one round trip."""
    key = (round(lat, 4), round(lon, 4))
    if key in cache:
        return cache[key]
    url = f"{FCC_GEOCODER_URL}?lat={lat}&lon={lon}&censusYear=2020&format=json"
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            doc = json.loads(resp.read().decode("utf-8"))
    except Exception:
        cache[key] = None
        return None
    results = doc.get("results") or []
    if not results:
        cache[key] = None
        return None
    block = results[0].get("block_fips") or ""
    geoid = block[:11] if len(block) >= 11 else None
    cache[key] = geoid
    return geoid


def enrich_hpi(listings, hpi_table=None):
    """Attach `hpi_pctile` (0–1, higher = healthier per California Healthy
    Places Index 3.0) and `hpi_tract` (11-char GEOID) to each listing.
    None if the listing has no lat/lon or its tract isn't in the bundled
    table (e.g., outside Alameda County)."""
    if hpi_table is None:
        hpi_table = _load_hpi()
    if not hpi_table:
        for l in listings:
            l["hpi_pctile"] = None
        return listings

    cache = {}
    for listing in listings:
        lat = _float_or_none(listing.get("lat"))
        lon = _float_or_none(listing.get("lon"))
        if lat is None or lon is None:
            listing["hpi_pctile"] = None
            continue
        geoid = _lookup_tract(lat, lon, cache)
        if not geoid:
            listing["hpi_pctile"] = None
            continue
        rec = hpi_table.get(geoid)
        if not rec:
            listing["hpi_pctile"] = None
            continue
        listing["hpi_tract"]  = geoid
        listing["hpi_pctile"] = rec.get("percentile")
    return listings


# --- Fire hazard enrichment ---------------------------------------------------

def _ring_bbox(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return min(xs), min(ys), max(xs), max(ys)


def _point_in_ring(x, y, ring):
    """Ray-casting. `ring` is a list of [lon, lat] pairs (GeoJSON order)."""
    inside = False
    n = len(ring)
    j = n - 1
    for i in range(n):
        xi, yi = ring[i][0], ring[i][1]
        xj, yj = ring[j][0], ring[j][1]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _indexed_polygons(polygons):
    """Attach outer-ring bboxes once so enrich_fire can skip the ray cast fast."""
    indexed = []
    for p in polygons:
        rings = p.get("rings") or []
        if not rings:
            continue
        bbox = _ring_bbox(rings[0])
        indexed.append({**p, "_bbox": bbox})
    return indexed


# --- Schools enrichment -------------------------------------------------------

SCHOOLS_PATH = Path(__file__).parent / "schools.json"

# How far we'll look for an "assigned" school of each grade band before giving
# up on that band. 8 km / ~5 mi is loose enough to cover sparse East Bay
# districts while still being plausibly local.
SCHOOL_MAX_RADIUS_M = 8_000


def _grade_to_int(g):
    g = (g or "").strip().upper()
    if g in ("KG", "K", "P", "PS"): return 0
    try:
        return int(g)
    except ValueError:
        return None


def _serves_grade(school, target_grade):
    lo = _grade_to_int(school.get("gs_low"))
    hi = _grade_to_int(school.get("gs_high"))
    if lo is None or hi is None:
        return False
    return lo <= target_grade <= hi


def _load_schools():
    if not SCHOOLS_PATH.exists():
        return []
    return json.loads(SCHOOLS_PATH.read_text())


def _nearest(lat, lon, schools, max_radius_m):
    """Linear scan with bbox prefilter. Few hundred schools × few hundred
    listings is fine without a spatial index."""
    lat_half = max_radius_m / 111_000
    lon_half = max_radius_m / 88_000
    best = None
    best_d = max_radius_m
    for s in schools:
        if abs(s["lat"] - lat) > lat_half: continue
        if abs(s["lon"] - lon) > lon_half: continue
        d = _haversine_m(lat, lon, s["lat"], s["lon"])
        if d <= best_d:
            best_d = d
            best = s
    return best


def enrich_schools(listings, schools=None):
    """Attach `school_score` (0-100, mean SBAC proficiency of the nearest
    elementary + middle + high) to each listing. None if no usable lat/lon
    or no schools found within radius."""
    if schools is None:
        schools = _load_schools()
    if not schools:
        for l in listings:
            l["school_score"] = None
        return listings

    elems   = [s for s in schools if _serves_grade(s, 3)]
    middles = [s for s in schools if _serves_grade(s, 7)]
    highs   = [s for s in schools if _serves_grade(s, 11)]

    for listing in listings:
        lat = _float_or_none(listing.get("lat"))
        lon = _float_or_none(listing.get("lon"))
        if lat is None or lon is None:
            listing["school_score"] = None
            continue

        composites = []
        names = []
        for tier in (elems, middles, highs):
            near = _nearest(lat, lon, tier, SCHOOL_MAX_RADIUS_M)
            if near and near.get("composite") is not None:
                composites.append(near["composite"])
                names.append(near.get("name"))

        if not composites:
            listing["school_score"] = None
        else:
            listing["school_score"]  = round(sum(composites) / len(composites), 1)
            listing["school_nearest"] = names
    return listings


def enrich_fire(listings, polygons):
    """Attach `fire_zone` — the highest FHSZ code (1/2/3 = Moderate/High/Very High)
    the listing's lat/lon falls inside. 0 means outside all mapped zones = safest.
    None means listing lacks lat/lon so the scorer will renormalize around it."""
    if not polygons:
        for l in listings:
            l["fire_zone"] = None
        return listings

    indexed = _indexed_polygons(polygons)

    for listing in listings:
        lat = _float_or_none(listing.get("lat"))
        lon = _float_or_none(listing.get("lon"))
        if lat is None or lon is None:
            listing["fire_zone"] = None
            continue

        worst = 0
        for p in indexed:
            xmin, ymin, xmax, ymax = p["_bbox"]
            if lon < xmin or lon > xmax or lat < ymin or lat > ymax:
                continue
            rings = p["rings"]
            # Outer ring must contain; any holes must not.
            if not _point_in_ring(lon, lat, rings[0]):
                continue
            in_hole = any(_point_in_ring(lon, lat, h) for h in rings[1:])
            if in_hole:
                continue
            fhsz = p.get("fhsz") or 0
            if fhsz > worst:
                worst = fhsz
        listing["fire_zone"] = worst
    return listings


# --- Seismic-hazard enrichment ------------------------------------------------

# Severity rank — fault zone is worse than liquefaction (active surface
# rupture vs. shaking-induced ground failure).
_SEISMIC_RANK = {None: 0, "liquefaction": 1, "fault_zone": 2}


def enrich_seismic(listings, polygons):
    """Attach `seismic_risk` — None (outside any regulated zone),
    'liquefaction', or 'fault_zone' (worst case wins). The PIP is the
    same as fire's; we just pre-tag each polygon with its risk_type."""
    if not polygons:
        for l in listings:
            l["seismic_risk"] = None
        return listings

    indexed = []
    for p in polygons:
        rings = p.get("rings") or []
        if not rings:
            continue
        bbox = _ring_bbox(rings[0])
        indexed.append({**p, "_bbox": bbox})

    for listing in listings:
        lat = _float_or_none(listing.get("lat"))
        lon = _float_or_none(listing.get("lon"))
        if lat is None or lon is None:
            listing["seismic_risk"] = None
            continue

        worst = None
        worst_rank = 0
        for p in indexed:
            xmin, ymin, xmax, ymax = p["_bbox"]
            if lon < xmin or lon > xmax or lat < ymin or lat > ymax:
                continue
            rings = p["rings"]
            if not _point_in_ring(lon, lat, rings[0]):
                continue
            if any(_point_in_ring(lon, lat, h) for h in rings[1:]):
                continue
            rt = p.get("risk_type")
            r = _SEISMIC_RANK.get(rt, 0)
            if r > worst_rank:
                worst_rank = r
                worst = rt
        listing["seismic_risk"] = worst
    return listings


# --- Walkable-amenities enrichment --------------------------------------------

AMENITIES_PATH = Path(__file__).parent / "amenities.json"
AMENITIES_RADIUS_M = 800   # ~0.5 mile


def _load_amenities():
    if not AMENITIES_PATH.exists():
        return []
    return json.loads(AMENITIES_PATH.read_text())


def enrich_amenities(listings, amenities=None, radius_m=AMENITIES_RADIUS_M):
    """Attach `amenity_count` — number of indexed walkable POIs within
    `radius_m` of the listing's lat/lon. None if no usable lat/lon."""
    if amenities is None:
        amenities = _load_amenities()
    if not amenities:
        for l in listings:
            l["amenity_count"] = None
        return listings

    lat_half = radius_m / 111_000
    lon_half = radius_m / 88_000

    for listing in listings:
        lat = _float_or_none(listing.get("lat"))
        lon = _float_or_none(listing.get("lon"))
        if lat is None or lon is None:
            listing["amenity_count"] = None
            continue

        count = 0
        for a in amenities:
            if abs(a["lat"] - lat) > lat_half: continue
            if abs(a["lon"] - lon) > lon_half: continue
            if _haversine_m(lat, lon, a["lat"], a["lon"]) <= radius_m:
                count += 1
        listing["amenity_count"] = count
    return listings
