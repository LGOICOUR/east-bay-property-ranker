"""Fetch CalFire Fire Hazard Severity Zone polygons for the East Bay.

Source: services1.arcgis.com/jUJYIo9tSA7EHvfZ (OSFM-hosted), layer
`fhsz24_5` — titled "FHSZ FOR REAL ESTATE INSPECTIONS", which is the
layer used for the AB38 real-estate-inspection mandate. Combines SRA
(statewide, effective 2024-04-01) with LRA Recommended (2024). No auth.

Output schema (per polygon):
    {
        "fhsz":        int,  # 1=Moderate, 2=High, 3=Very High
        "description": str,  # "Moderate" | "High" | "Very High"
        "sra":         str,  # "SRA" | "LRA" | "FRA"
        "rings":       [[[lon,lat], ...], ...]  # GeoJSON Polygon coords
    }

A listing whose lat/lon falls in *no* returned polygon is outside all
mapped hazard zones — scored as the safest possible.
"""

import json
import urllib.parse
import urllib.request

ENDPOINT = (
    "https://services1.arcgis.com/jUJYIo9tSA7EHvfZ/arcgis/rest/services"
    "/fhsz24_5/FeatureServer/0/query"
)

# Bounding box covering Oakland + Berkeley + Alameda + Piedmont with slack.
# Tight box keeps the GeoJSON payload ~1 MB (vs ~5 MB for full county).
EAST_BAY_BBOX = {
    "xmin": -122.35, "ymin": 37.72,
    "xmax": -122.10, "ymax": 37.91,
    "spatialReference": {"wkid": 4326},
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
    )
}


def fetch():
    params = {
        "where": "1=1",
        "geometry": json.dumps(EAST_BAY_BBOX),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "FHSZ,FHSZ_Description,SRA22_2",
        "returnGeometry": "true",
        "f": "geojson",
    }
    url = f"{ENDPOINT}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        doc = json.loads(resp.read().decode("utf-8"))

    out = []
    for feat in doc.get("features", []):
        geom = feat.get("geometry") or {}
        props = feat.get("properties") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        # Normalize both Polygon and MultiPolygon into a flat list of rings.
        if gtype == "Polygon":
            rings = coords
        elif gtype == "MultiPolygon":
            rings = [ring for poly in coords for ring in poly]
        else:
            continue
        out.append({
            "fhsz":        props.get("FHSZ"),
            "description": props.get("FHSZ_Description") or "",
            "sra":         props.get("SRA22_2") or "",
            "rings":       rings,
        })
    return out
