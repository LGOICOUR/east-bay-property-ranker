"""Fetch California Geological Survey seismic-hazard polygons for the East Bay.

Source: services.gis.ca.gov, the State Geoportal. Two MapServer layers:
  1. Liquefaction Zone of Required Investigation
     /GeoscientificInformation/Liquefaction/MapServer/0
  2. Earthquake Fault Zone of Required Investigation (Alquist-Priolo)
     /GeoscientificInformation/Fault_Lines/MapServer/4

Both are regulated zones — being inside one triggers state-mandated
geotechnical investigation before construction. Material to insurance,
seismic retrofit costs, and resale. The Hayward Fault runs straight
through Berkeley/Oakland, and almost all bay-fill ground (including
Alameda Island and West Oakland) is in the liquefaction zone.

Output schema (per polygon):
    {
        "risk_type": "fault_zone" | "liquefaction",
        "rings":     [[[lon,lat], ...], ...]  # GeoJSON Polygon coords
    }
"""

import json
import urllib.parse
import urllib.request

LIQUEFACTION_URL = (
    "https://services.gis.ca.gov/arcgis/rest/services"
    "/GeoscientificInformation/Liquefaction/MapServer/0/query"
)
FAULT_ZONE_URL = (
    "https://services.gis.ca.gov/arcgis/rest/services"
    "/GeoscientificInformation/Fault_Lines/MapServer/4/query"
)

# Same East Bay bbox we use for the FHSZ fetch.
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


def _fetch_layer(url, risk_type):
    params = {
        "where": "1=1",
        "geometry": json.dumps(EAST_BAY_BBOX),
        "geometryType": "esriGeometryEnvelope",
        "inSR": "4326",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "returnGeometry": "true",
        "f": "geojson",
    }
    full_url = f"{url}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(full_url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:
        doc = json.loads(resp.read().decode("utf-8"))

    out = []
    for feat in doc.get("features", []):
        geom = feat.get("geometry") or {}
        gtype = geom.get("type")
        coords = geom.get("coordinates") or []
        if gtype == "Polygon":
            rings = coords
        elif gtype == "MultiPolygon":
            rings = [ring for poly in coords for ring in poly]
        else:
            continue
        out.append({"risk_type": risk_type, "rings": rings})
    return out


def fetch():
    polys = []
    polys.extend(_fetch_layer(LIQUEFACTION_URL, "liquefaction"))
    polys.extend(_fetch_layer(FAULT_ZONE_URL,   "fault_zone"))
    return polys
