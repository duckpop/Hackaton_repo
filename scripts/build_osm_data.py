"""Build the offline map data in app/data/ from OpenStreetMap (© OpenStreetMap contributors, ODbL).

Usage:  python3 scripts/build_osm_data.py RAW_DIR

RAW_DIR caches the downloads; files already there are not fetched again:
  mk_admin.json         all administrative relations of North Macedonia (Overpass)
  <relation>.geojson    one boundary per municipality (polygons.openstreetmap.fr)
  mk_places.json        settlements and neighbourhoods (Overpass)
  mk_streets_raw.json   named roads with geometry (Overpass)
  mk_addr.json          objects with a house number and street (Overpass)

Writes:
  app/data/municipalities.geojson   80 municipalities, simplified
  app/data/places.json              settlement/neighbourhood name -> point and municipality
  app/data/streets.json             street name -> polylines per municipality, plus house numbers
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "app" / "data"
OVERPASS = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
AREA = 'area["ISO3166-1"="MK"][admin_level=2]->.a;'
UA = {"User-Agent": "hackathon-prototype/1.0"}
SKOPJE_RELATIONS = {2432321, 2432325, 2433366, 2433475, 2433521, 2433628, 2439777, 2440308, 2440352, 2440380}
QUERIES = {
    "mk_admin.json": 'rel(area.a)[boundary=administrative][admin_level~"^(6|7|8)$"];out tags;',
    "mk_places.json": 'node(area.a)[place~"^(city|town|village|suburb|neighbourhood|quarter|hamlet)$"][name];out;',
    "mk_streets_raw.json": 'way(area.a)[highway][name][highway!~"^(motorway|motorway_link|trunk_link|footway|path|'
                           'track|steps|cycleway|bridleway|corridor|platform|construction|proposed|bus_stop|'
                           'elevator|rest_area|raceway)$"];out tags geom;',
    "mk_addr.json": 'nwr(area.a)["addr:housenumber"]["addr:street"];out center tags;',
}


def fetch(raw: Path):
    for name, q in QUERIES.items():
        f = raw / name
        if f.exists() and f.stat().st_size > 1000:
            continue
        body = ("data=" + urllib.parse.quote(f"[out:json][timeout:300];{AREA}{q}")).encode()
        for attempt in range(4):
            try:
                data = urllib.request.urlopen(urllib.request.Request(OVERPASS, data=body, headers=UA), timeout=400).read()
                json.loads(data)
                f.write_bytes(data)
                break
            except Exception:  # noqa: BLE001 - busy server, back off
                time.sleep(10 * 2 ** attempt)
        else:
            sys.exit(f"could not download {name}")
    for m in admin_municipalities(raw):
        f = raw / f"{m['id']}.geojson"
        if f.exists() and f.stat().st_size > 1000:
            continue
        url = f"https://polygons.openstreetmap.fr/get_geojson.py?id={m['id']}&params=0"
        f.write_bytes(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read())
        time.sleep(1)


def admin_municipalities(raw: Path):
    return [e for e in json.load((raw / "mk_admin.json").open())["elements"] if e["tags"].get("admin_level") == "7"]


def simplify(pts, tol):
    """Douglas-Peucker on [x, y] points."""
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = (dx * dx + dy * dy) ** 0.5
    best, bi = 0.0, 0
    for i in range(1, len(pts) - 1):
        p = pts[i]
        d = (abs(dy * p[0] - dx * p[1] + b[0] * a[1] - b[1] * a[0]) / length if length
             else ((p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2) ** 0.5)
        if d > best:
            best, bi = d, i
    if best <= tol:
        return [a, b]
    return simplify(pts[:bi + 1], tol)[:-1] + simplify(pts[bi:], tol)


def build_municipalities(raw: Path):
    feats = []
    for m in admin_municipalities(raw):
        t = m["tags"]
        g = json.load((raw / f"{m['id']}.geojson").open())
        geom = g["geometries"][0] if g.get("type") == "GeometryCollection" else g
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        tol = 0.0001 if m["id"] in SKOPJE_RELATIONS else 0.0003
        out = []
        for p in polys:
            rings = []
            for r in p:
                r = [[round(x, 5), round(y, 5)] for x, y in r]
                s = simplify(r, tol)
                rings.append(s if len(s) >= 4 else r)
            if len(rings[0]) >= 4:
                out.append(rings)
        en = t["name:en"].replace("Municipality of ", "").split("/")[0]
        feats.append({"type": "Feature", "properties": {
            "id": re.sub(r"[^a-z]+", "-", en.lower()).strip("-"),
            "name": t["name"].replace("Општина ", "").split("/")[0], "name_en": en,
            "osm_relation": m["id"], "skopje": m["id"] in SKOPJE_RELATIONS},
            "geometry": {"type": "MultiPolygon", "coordinates": out}})
    feats.sort(key=lambda f: (not f["properties"]["skopje"], f["properties"]["name"]))
    write(OUT / "municipalities.geojson",
          {"type": "FeatureCollection", "attribution": "© OpenStreetMap contributors (ODbL)", "features": feats})


def write(path: Path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{path.relative_to(ROOT)}: {path.stat().st_size // 1024} KB")


def main(raw: Path):
    raw.mkdir(parents=True, exist_ok=True)
    fetch(raw)
    build_municipalities(raw)

    # geo loads all three data files at import; empty ones are enough to place points in municipalities.
    write(OUT / "places.json", {"places": []})
    write(OUT / "streets.json", {"streets": {}, "houses": {}})
    sys.path.insert(0, str(ROOT / "app"))
    import geo  # uses the boundaries just written

    places = []
    for e in json.load((raw / "mk_places.json").open())["elements"]:
        mun = geo.municipality_at(e["lat"], e["lon"])
        if mun:
            places.append([e["tags"]["name"], e["tags"].get("name:en", ""), e["tags"]["place"],
                           round(e["lat"], 5), round(e["lon"], 5), mun])
    write(OUT / "places.json", {"attribution": "© OpenStreetMap contributors (ODbL)", "places": places})

    streets: dict[str, dict[str, list]] = {}
    for w in json.load((raw / "mk_streets_raw.json").open())["elements"]:
        pts = [[round(p["lat"], 5), round(p["lon"], 5)] for p in w.get("geometry", [])]
        if len(pts) < 2:
            continue
        mid = pts[len(pts) // 2]
        mun = geo.municipality_at(*mid) or geo.nearest_municipality(*mid)
        if not mun:
            continue
        line = simplify(pts, 0.00003)
        streets.setdefault(w["tags"]["name"].strip(), {}).setdefault(mun, []).append(line)

    houses: dict[str, dict[str, list]] = {}
    for e in json.load((raw / "mk_addr.json").open())["elements"]:
        c = e.get("center") or {"lat": e.get("lat"), "lon": e.get("lon")}
        if c["lat"] is None:
            continue
        mun = geo.municipality_at(c["lat"], c["lon"])
        if not mun:
            continue
        number = e["tags"]["addr:housenumber"].strip().lower()
        houses.setdefault(e["tags"]["addr:street"].strip(), {}).setdefault(mun, []).append(
            [number, round(c["lat"], 6), round(c["lon"], 6)])
    write(OUT / "streets.json", {"attribution": "© OpenStreetMap contributors (ODbL)",
                                 "streets": streets, "houses": houses})


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "osm-raw"))
