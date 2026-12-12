"""Location helpers: which municipality a point falls in, and place names found in text."""
import json
import math
import re
from pathlib import Path

DATA = Path(__file__).parent / "data" / "municipalities.geojson"

with DATA.open(encoding="utf-8") as f:
    GEOJSON = json.load(f)

# id -> {"name", "name_en", "polygons": [[ring, hole, ...], ...], "centroid": (lat, lon)}
MUNICIPALITIES: dict[str, dict] = {}


def _ring_centroid(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return sum(ys) / len(ys), sum(xs) / len(xs)


for feat in GEOJSON["features"]:
    props = feat["properties"]
    geom = feat["geometry"]
    polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
    biggest = max((p[0] for p in polys), key=len)
    MUNICIPALITIES[props["id"]] = {
        "id": props["id"],
        "name": props["name"],
        "name_en": props["name_en"],
        "polygons": polys,
        "centroid": _ring_centroid(biggest),
    }


def _in_ring(lon, lat, ring):
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def municipality_at(lat: float, lon: float) -> str | None:
    """Return the municipality id containing the point, or None if outside the pilot area."""
    for mid, m in MUNICIPALITIES.items():
        for poly in m["polygons"]:
            if _in_ring(lon, lat, poly[0]) and not any(_in_ring(lon, lat, hole) for hole in poly[1:]):
                return mid
    return None


def distance_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def round_point(lat, lon):
    """Store locations rounded to ~100 m, as promised in the privacy rules."""
    return round(lat, 3), round(lon, 3)


# Place names a citizen may write instead of dropping a pin. Stems, so that
# inflected forms ("во Карпош", "кај Аеродромот") still match.
GAZETTEER = {
    "aerodrom": ["аеродром", "aerodrom", "ново лисиче", "лисиче", "jane sandanski", "јане сандански"],
    "butel": ["бутел", "butel"],
    "gazi-baba": ["гази баба", "gazi baba", "автокоманда", "avtokomanda"],
    "gjorche-petrov": ["ѓорче петров", "ѓорче", "gjorce petrov", "gjorche petrov", "gorce petrov"],
    "karposh": ["карпош", "karpos", "тафталиџе", "taftalidze", "влае", "vlae"],
    "kisela-voda": ["кисела вода", "kisela voda", "драчево", "dracevo"],
    "saraj": ["сарај", "saraj"],
    "centar": ["центар", "centar", "дебар маало", "debar maalo", "капиштец", "kapistec"],
    "chair": ["чаир", "cair", "chair", "бит пазар", "bit pazar"],
    "shuto-orizari": ["шуто оризари", "shuto orizari", "suto orizari", "шутка"],
}


def municipality_from_text(*texts: str) -> str | None:
    blob = " ".join(t for t in texts if t).lower()
    for mid, names in GAZETTEER.items():
        for n in names:
            if re.search(r"(?<![\w])" + re.escape(n), blob):
                return mid
    return None
