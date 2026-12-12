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


# Names that are also ordinary words ("центар" = centre, as in "трговски центар"). In free text they
# count only when GLiNER marked them as a place; otherwise they are ignored.
AMBIGUOUS = {"центар", "centar", "чаир", "cair"}


def municipality_from_text(text: str, strict: bool = False) -> str | None:
    """Municipality named in the text. strict=True skips names that are also common words."""
    blob = (text or "").lower()
    for mid, names in GAZETTEER.items():
        for n in names:
            if strict and n in AMBIGUOUS:
                continue
            if re.search(r"(?<![\w])" + re.escape(n), blob):
                return mid
    return None


# ---- Streets ---------------------------------------------------------------------
# Named streets of the City of Skopje from OpenStreetMap, built once into data/streets.json:
# {name: [[lat, lon, municipality], ...]} with one point per road segment. Lookups run locally,
# so a citizen's text is never sent to an outside geocoding service.

with (Path(__file__).parent / "data" / "streets.json").open(encoding="utf-8") as f:
    STREETS: dict[str, list] = json.load(f)["streets"]

_PREFIX = re.compile(r"^(булевар|бул\.?|улица|ул\.?|bulevar|bul\.?|ulica|ul\.?)\s+", re.I)
# What people say versus the official name.
STREET_ALIASES = {"партизанска": "булевар партизански одреди", "partizanska": "булевар партизански одреди"}


def _norm(name: str) -> str:
    return _PREFIX.sub("", name.lower().strip(" ,.")).strip()


_STREET_INDEX = {}
for _name in STREETS:
    _STREET_INDEX.setdefault(_norm(_name), []).append(_name)


def _stem(tok: str) -> str:
    return tok[: max(4, len(tok) - 2)]


def find_street(phrase: str) -> str | None:
    """Official street name for a phrase like "улица Партизанска" or "Јане Сандански"."""
    q = _norm(phrase)
    if len(q) < 4:
        return None
    if q in STREET_ALIASES:
        q = _norm(STREET_ALIASES[q])
    if q in _STREET_INDEX:
        return max(_STREET_INDEX[q], key=lambda n: len(STREETS[n]))
    qtoks = q.split()
    best = None
    for norm, names in _STREET_INDEX.items():
        toks = norm.split()
        if toks[-1].isdigit() and toks[-1] not in qtoks:
            continue  # "Партизанска 3" only when the number was written
        if all(any(t.startswith(_stem(qt)) for t in toks) for qt in qtoks):
            for n in names:
                key = (len(toks) - len(qtoks), -len(STREETS[n]))  # fewest extra words, then the bigger street
                if best is None or key < best[0]:
                    best = (key, n)
    return best[1] if best else None


# Place names GLiNER finds that are also street names but almost never mean the street.
NOT_STREETS = {"македонија", "makedonija", "скопје", "skopje", "србија", "грција", "европа", "косово", "албанија"}

_STREET_AFTER_KEYWORD = re.compile(r"(?:улица|ул\.|булевар|бул\.|ulica|ul\.)\s+([\w\-]+(?:\s+[\w\-]+)?)", re.I)


_STREET_AFTER_PREPOSITION = re.compile(
    r"(?:^|\s)(?:на|кај|пред|покрај|по|до|од|во|na|kaj|pred|pokraj)\s+"
    r"([А-ЯЀЃЅЈЉЊЌЏA-Z][\w\-]+(?:\s+(?:[А-ЯЀЃЅЈЉЊЌЏA-Z0-9][\w\-]*|одреди|сандански))?)")


def street_in_text(text: str, entity_phrases: list[str]) -> str | None:
    """A street named after "улица/ул./бул.", in a place phrase GLiNER found, or as a capitalised
    name after a preposition ("на Партизанска", "кај Даме Груев")."""
    for m in _STREET_AFTER_KEYWORD.finditer(text or ""):
        words = m.group(1).split()
        for k in (len(words), 1):  # "Партизански одреди", then just "Партизански"
            name = find_street(" ".join(words[:k]))
            if name:
                return name
    for phrase in entity_phrases:
        if _norm(phrase) in NOT_STREETS or municipality_from_text(phrase):
            continue  # a municipality or neighbourhood, not a street
        name = find_street(phrase)
        if name:
            return name
    for m in _STREET_AFTER_PREPOSITION.finditer(text or ""):
        phrase = m.group(1)
        if _norm(phrase) in NOT_STREETS or municipality_from_text(phrase):
            continue
        name = find_street(phrase)
        if name:
            return name
    return None


def street_point(name: str, pin: tuple | None, prefer_municipality: list[str]) -> tuple[float, float, str, bool]:
    """Point on the street: the pin if it is on/near the street, else the middle of the street's part
    in the first preferred municipality it passes through. Returns (lat, lon, municipality, precise)."""
    pts = STREETS[name]
    if pin and min(distance_km(pin[0], pin[1], p[0], p[1]) for p in pts) <= 0.4:
        return pin[0], pin[1], municipality_at(*pin) or pts[0][2], True
    part = next(([p for p in pts if p[2] == m] for m in prefer_municipality if any(p[2] == m for p in pts)), pts)
    mlat, mlon = sum(p[0] for p in part) / len(part), sum(p[1] for p in part) / len(part)
    mid = min(part, key=lambda p: distance_km(mlat, mlon, p[0], p[1]))
    spread = max(distance_km(mid[0], mid[1], p[0], p[1]) for p in part)
    return mid[0], mid[1], mid[2], spread <= 1.5
