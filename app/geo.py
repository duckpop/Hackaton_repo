"""Location helpers for all of North Macedonia: which municipality a point is in, and places, streets
and house numbers named in a citizen's text. Everything runs on offline OpenStreetMap data built by
scripts/build_osm_data.py, so a citizen's text is never sent to an outside geocoding service."""
import difflib
import json
import math
import re
from pathlib import Path

DATA = Path(__file__).parent / "data"

with (DATA / "municipalities.geojson").open(encoding="utf-8") as f:
    GEOJSON = json.load(f)

# id -> {"name", "name_en", "skopje", "polygons": [[ring, hole, ...], ...], "bbox", "centroid": (lat, lon)}
MUNICIPALITIES: dict[str, dict] = {}


def _ring_centroid(ring):
    return sum(p[1] for p in ring) / len(ring), sum(p[0] for p in ring) / len(ring)


for feat in GEOJSON["features"]:
    props = feat["properties"]
    polys = feat["geometry"]["coordinates"]
    xs = [p[0] for poly in polys for p in poly[0]]
    ys = [p[1] for poly in polys for p in poly[0]]
    MUNICIPALITIES[props["id"]] = {
        "id": props["id"], "name": props["name"], "name_en": props["name_en"], "skopje": props["skopje"],
        "polygons": polys, "bbox": (min(xs), min(ys), max(xs), max(ys)),
        "centroid": _ring_centroid(max((p[0] for p in polys), key=len)),
    }
SKOPJE_MUNICIPALITIES = {m for m, v in MUNICIPALITIES.items() if v["skopje"]}


def city_group(mid: str | None) -> set[str]:
    """The municipalities that form one town: the ten of the City of Skopje, otherwise just itself."""
    return SKOPJE_MUNICIPALITIES if mid in SKOPJE_MUNICIPALITIES else ({mid} if mid else set())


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


def distance_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_municipality(lat: float, lon: float, max_km: float = 1.5) -> str | None:
    """For points in the thin gaps the simplified borders leave: the municipality with the closest border point."""
    best = None
    for mid, m in MUNICIPALITIES.items():
        x0, y0, x1, y1 = m["bbox"]
        if not (x0 - 0.03 <= lon <= x1 + 0.03 and y0 - 0.03 <= lat <= y1 + 0.03):
            continue
        for poly in m["polygons"]:
            for x, y in poly[0]:
                d = distance_km(lat, lon, y, x)
                if d <= max_km and (best is None or d < best[0]):
                    best = (d, mid)
    return best[1] if best else None


def municipality_at(lat: float, lon: float) -> str | None:
    """The municipality containing the point, or None outside North Macedonia."""
    for mid, m in MUNICIPALITIES.items():
        x0, y0, x1, y1 = m["bbox"]
        if not (x0 <= lon <= x1 and y0 <= lat <= y1):
            continue
        for poly in m["polygons"]:
            if _in_ring(lon, lat, poly[0]) and not any(_in_ring(lon, lat, hole) for hole in poly[1:]):
                return mid
    return nearest_municipality(lat, lon, 0.3)


def round_point(lat, lon, exact: bool = False):
    """Approximate locations are stored rounded to ~100 m; an exact address the citizen wrote is kept to ~1 m."""
    return (round(lat, 5), round(lon, 5)) if exact else (round(lat, 3), round(lon, 3))


# ---- Spelling-tolerant keys -------------------------------------------------------
# People write "Штип", "Shtip" or "Stip". All of them reduce to the same rough Latin key.

_CYR = dict(zip("абвгдѓежзѕијклљмнњопрстќуфхцчџшѐѝ",
                ["a", "b", "v", "g", "d", "g", "e", "z", "z", "dz", "i", "j", "k", "l", "l", "m", "n", "n",
                 "o", "p", "r", "s", "t", "k", "u", "f", "h", "c", "c", "dz", "s", "e", "i"]))
_LAT = [("dzh", "dz"), ("dž", "dz"), ("zh", "z"), ("ch", "c"), ("sh", "s"), ("gj", "g"), ("kj", "k"),
        ("nj", "n"), ("lj", "l"), ("č", "c"), ("ć", "c"), ("ž", "z"), ("š", "s"), ("đ", "dz"), ("ǵ", "g"), ("ḱ", "k")]


def skeleton(s: str) -> str:
    s = (s or "").lower()
    for a, b in _LAT:
        s = s.replace(a, b)
    s = "".join(_CYR.get(ch, ch) for ch in s)
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


# ---- Places named in text -----------------------------------------------------------

with (DATA / "places.json").open(encoding="utf-8") as f:
    _PLACES = [{"name": p[0], "name_en": p[1], "kind": p[2], "lat": p[3], "lon": p[4], "municipality": p[5]}
               for p in json.load(f)["places"]]
_KIND_RANK = {"city": 0, "town": 1, "suburb": 2, "quarter": 3, "village": 4, "neighbourhood": 5, "hamlet": 6}
PLACES_BY_KEY: dict[str, list[dict]] = {}
for _p in _PLACES:
    for _n in {_p["name"], _p["name_en"]} - {""}:
        PLACES_BY_KEY.setdefault(skeleton(_n), []).append(_p)

# Municipality names plus well-known Skopje neighbourhoods. Matched in lower case anywhere in the text,
# also with the definite ending ("Аеродромот").
_EXTRA_NAMES = {
    "aerodrom": ["ново лисиче", "лисиче", "јане сандански"],
    "gazi-baba": ["автокоманда"], "gjorche-petrov": ["ѓорче"], "karposh": ["тафталиџе", "влае"],
    "kisela-voda": ["драчево"], "centar": ["дебар маало", "капиштец"], "chair": ["бит пазар"],
    "shuto-orizari": ["шутка"],
}
GAZETTEER: list[tuple[str, str]] = []  # (key, municipality), longest first
for _mid, _m in MUNICIPALITIES.items():
    for _n in [_m["name"], _m["name_en"]] + _EXTRA_NAMES.get(_mid, []):
        GAZETTEER.append((skeleton(_n), _mid))
GAZETTEER.sort(key=lambda kv: -len(kv[0]))

# Names that are also ordinary words or holidays ("трговски центар", "Илинден", "ново село").
# In free text they count only when GLiNER marked them as a place.
AMBIGUOUS = {skeleton(n) for n in ["центар", "centar", "чаир", "илинден", "ново село", "могила", "конче"]}
_SUFFIX = r"(?:ot|ta|to)?(?!\w)"


def municipality_from_text(text: str, strict: bool = False) -> str | None:
    """Municipality (or Skopje neighbourhood) named in the text. strict=True skips ambiguous names."""
    blob = skeleton(text)
    for key, mid in GAZETTEER:
        if strict and key in AMBIGUOUS:
            continue
        if re.search(r"(?<!\w)" + re.escape(key) + _SUFFIX, blob):
            return mid
    return None


_UPPER = "А-ЯЀЃЅЈЉЊЌЏA-ZČŠŽĆĐ"
_PLACE_AFTER_PREPOSITION = re.compile(
    rf"(?:^|[\s,(])(?:во|кај|од|на|до|покрај|близу|село|с\.|vo|kaj|od|na|do|selo)\s+"
    rf"([{_UPPER}][\w\-]+(?:\s+[{_UPPER}][\w\-]+)?)")


def _pick_place(cands: list[dict], near: tuple | None) -> dict:
    return min(cands, key=lambda p: (_KIND_RANK.get(p["kind"], 9),
                                     distance_km(near[0], near[1], p["lat"], p["lon"]) if near else 0))


def _settlement(phrase: str, near: tuple | None) -> dict | None:
    key = skeleton(phrase)
    for k in (key, re.sub(r"(ot|ta|to)$", "", key)):
        if k in PLACES_BY_KEY:
            return _pick_place(PLACES_BY_KEY[k], near)
    return None


def names_skopje(text: str) -> bool:
    """"во Скопје": not a municipality, but it tells which town a street is in."""
    return bool(re.search(r"(?<!\w)skopje(?!\w)", skeleton(text)))


def place_in_text(text: str, entity_phrases: list[str], near: tuple | None = None) -> dict | None:
    """The most specific place named in the text: a settlement or neighbourhood (from GLiNER's place
    phrases, or a capitalised name after "во/кај/село…"), else a municipality. Returns
    {"name", "municipality", "lat", "lon", "kind"}; near (pin or home) breaks ties between same-named villages."""
    phrases = list(entity_phrases) + [m.group(1) for m in _PLACE_AFTER_PREPOSITION.finditer(text or "")]
    by_name = {skeleton(m["name"]): mid for mid, m in MUNICIPALITIES.items()}
    for ph in phrases:  # exactly a municipality's name ("Карпош"): the municipality, not a same-named village
        mid = by_name.get(re.sub(r"(ot|ta|to)$", "", skeleton(ph))) or by_name.get(skeleton(ph))
        if mid:
            return _municipality_place(mid)
    for ph in phrases:
        for cand in (ph, " ".join(ph.split()[:1])):
            if skeleton(cand) in NOT_STREETS:
                continue
            p = _settlement(cand, near)
            if p and p["kind"] not in ("city", "town"):
                return {**p, "kind": "settlement"}
    mid = municipality_from_text(" ".join(entity_phrases)) or municipality_from_text(text, strict=True)
    if not mid:
        return None
    return _municipality_place(mid)


def _municipality_place(mid: str) -> dict:
    """A municipality as a place: its main town's point if there is one, else the middle of its area."""
    m = MUNICIPALITIES[mid]
    town = next((p for p in PLACES_BY_KEY.get(skeleton(m["name"]), []) if p["municipality"] == mid), None)
    lat, lon = (town["lat"], town["lon"]) if town else m["centroid"]
    return {"name": m["name"], "municipality": mid, "lat": lat, "lon": lon, "kind": "municipality"}


# ---- Streets and house numbers -------------------------------------------------------
# streets.json: {"streets": {name: {municipality: [polyline, ...]}}, "houses": {street: {municipality: [[no, lat, lon]]}}}

with (DATA / "streets.json").open(encoding="utf-8") as f:
    _raw = json.load(f)
STREETS: dict[str, dict[str, list]] = _raw["streets"]

_PREFIX = re.compile(r"^(bulevar|bul|ulica|ul|plostad|kej)\s+")


def _norm(name: str) -> str:
    return _PREFIX.sub("", skeleton(name)).strip()


# What people say versus the official name.
STREET_ALIASES = {"partizanska": "булевар партизански одреди"}

_STREET_INDEX: dict[str, list[str]] = {}
for _name in STREETS:
    _STREET_INDEX.setdefault(_norm(_name), []).append(_name)

HOUSES: dict[str, dict[str, list]] = {}
for _street, _by_mun in _raw["houses"].items():
    _dst = HOUSES.setdefault(_norm(_street), {})
    for _mun, _rows in _by_mun.items():
        _dst.setdefault(_mun, []).extend(_rows)
del _raw


def _size(name: str) -> int:
    return sum(len(line) for lines in STREETS[name].values() for line in lines)


def _stem(tok: str) -> str:
    return tok[: max(4, len(tok) - 2)]


def find_street(phrase: str, prefer: set[str] | None = None) -> str | None:
    """Official street name for a phrase like "улица Партизанска", "Jane Sandanski" or "Даме Груев".
    prefer: municipalities whose streets win a tie (where the citizen is)."""
    q = _norm(phrase)
    if len(q) < 4 or q.isdigit():
        return None
    q = _norm(STREET_ALIASES.get(q, q))
    prefer = prefer or set()

    def rank(n):
        return (0 if prefer & set(STREETS[n]) else 1, -_size(n))

    if q in _STREET_INDEX:
        return min(_STREET_INDEX[q], key=rank)
    qtoks = q.split()
    best = None
    for norm, names in _STREET_INDEX.items():
        toks = norm.split()
        if not toks or (toks[-1].isdigit() and toks[-1] not in qtoks):
            continue  # numbered streets ("Партизанска 3") only when the number was written
        if all(any(t.startswith(_stem(qt)) for t in toks) for qt in qtoks):
            for n in names:
                key = (len(toks) - len(qtoks),) + rank(n)  # fewest extra words, then local, then bigger
                if best is None or key < best[0]:
                    best = (key, n)
    return best[1] if best else None


def match_street(name: str, prefer: set[str] | None = None) -> str | None:
    """Closest street in the data for a name a model wrote ("Партизанска", "Partizanski odredi", a typo):
    the usual lookup first, then the most similar name, in the citizen's town before the rest of the country."""
    if not name or skeleton(name) in NOT_STREETS:
        return None
    exact = find_street(name, prefer)
    if exact:
        return exact
    q = _norm(STREET_ALIASES.get(_norm(name), name))
    if len(q) < 4:
        return None
    prefer = prefer or set()
    local = [k for k, names in _STREET_INDEX.items() if any(prefer & set(STREETS[n]) for n in names)]
    for keys, cutoff in ((local + list(STREET_ALIASES), 0.78), (list(_STREET_INDEX), 0.86)):
        hit = difflib.get_close_matches(q, keys, n=1, cutoff=cutoff)
        if hit:
            key = _norm(STREET_ALIASES.get(hit[0], hit[0]))
            return min(_STREET_INDEX[key], key=lambda n: (0 if prefer & set(STREETS[n]) else 1, -_size(n)))
    return None


def exact_street_in(name: str, muns: set[str]) -> bool:
    """A street with exactly this name exists in these municipalities."""
    return any(muns & set(STREETS[n]) for n in _STREET_INDEX.get(_norm(name), []))


def text_fit(name: str, text: str) -> float:
    """How closely the street name (or a nickname of it) appears in the text, 0..1."""
    toks = skeleton(text).split()
    forms = [_norm(name)] + [k for k, v in STREET_ALIASES.items() if _norm(v) == _norm(name)]
    best = 0.0
    for f in forms:
        k = max(1, len(f.split()))
        for i in range(len(toks) - k + 1):
            best = max(best, difflib.SequenceMatcher(None, f, " ".join(toks[i:i + k])).ratio())
    return best


def is_place_name(name: str) -> bool:
    return _is_place(name)


# Place names GLiNER finds that are also street names but almost never mean the street.
NOT_STREETS = {skeleton(n) for n in ["македонија", "скопје", "skopje", "србија", "грција", "европа", "косово",
                                     "албанија", "бугарија"]}

_STREET_AFTER_KEYWORD = re.compile(r"(?:улица|ул\.|булевар|бул\.|ulica|ul\.|bul\.)\s*([\w\-]+(?:\s+[\w\-]+){0,2})", re.I)
_STREET_AFTER_PREPOSITION = re.compile(
    rf"(?:^|\s)(?:на|кај|пред|покрај|по|до|од|во|na|kaj|pred|pokraj)\s+"
    rf"([{_UPPER}][\w\-]+(?:\s+(?:[{_UPPER}0-9][\w\-]*|одреди|сандански))?)")
_HOUSE_NUMBER = re.compile(r"^[\s,]*(?:(бб|б\.\s?б\.?|bb|без\s+број|bez\s+broj)(?!\w)|(?:бр\.?|број|br\.?|broj|№)?\s*(\d{1,4})(?:\s?([а-шa-z])(?![\w]))?)", re.I)
NO_NUMBER = "bb"  # "бб" / "без број": the address officially has no house number


def _is_place(phrase: str) -> bool:
    return bool(municipality_from_text(phrase) or _settlement(phrase, None))


def normalize_number(n: str | None) -> str | None:
    """"23", "7б" -> "7b", "бб"/"без број" -> "bb"."""
    if not n:
        return None
    n = str(n).strip().lower()
    if re.fullmatch(r"(бб|б\.\s?б\.?|bb|без\s+број|bez\s+broj)", n):
        return NO_NUMBER
    m = re.match(r"(\d{1,4})\s*-?\s*([а-шa-z])?(?!\w)", n)
    return (m.group(1) + skeleton(m.group(2) or "")) if m else None


_NO_NUMBER_IN_TEXT = re.compile(r"(?<!\w)(бб|б\.\s?б|bb|без\s+број|bez\s+broj)(?!\w)", re.I)
_NUMBER_WORDS = re.compile(r"(?<!\w)(eden|edna|edno|dva|dve|tri|cetiri|pet|sest|sedum|osum|devet|\w*eset|sto|dvesta|trista|\w*stotini)(?!\w)")


def number_supported(number: str | None, text: str) -> str | None:
    """Keep a house number a model returned only if the text really has one (digits, words or "бб")."""
    if not number:
        return None
    if number == NO_NUMBER:
        return number if _NO_NUMBER_IN_TEXT.search(text) else None
    return number if re.search(r"\d", text) or _NUMBER_WORDS.search(skeleton(text)) else None


def _number_after(text: str, end: int) -> str | None:
    m = _HOUSE_NUMBER.match(text[end:])
    if not m:
        return None
    return NO_NUMBER if m.group(1) else m.group(2) + skeleton(m.group(3) or "")


def street_in_text(text: str, entity_phrases: list[str], prefer: set[str] | None = None) -> tuple[str, str | None] | None:
    """(street, house number or None) named in the text: after "улица/ул./бул.", in a place phrase
    GLiNER found, or as a capitalised name after a preposition ("на Партизанска 70", "кај Даме Груев")."""
    text = text or ""
    for m in _STREET_AFTER_KEYWORD.finditer(text):
        words = m.group(1).split()
        for k in range(len(words), 0, -1):  # "Партизански одреди", then just "Партизански"
            if words[k - 1].isdigit():
                continue
            name = find_street(" ".join(words[:k]), prefer)
            if name:
                end = m.start(1) + len(" ".join(words[:k]))
                return name, _number_after(text, end)
    for phrase in entity_phrases:
        if skeleton(phrase) in NOT_STREETS or _is_place(phrase):
            continue  # a municipality, town or village, not a street
        name = find_street(re.sub(r"\s*\d+\w?$", "", phrase), prefer)
        if name:
            num = re.search(r"(\d{1,4})\s?([а-шa-z])?$", phrase)
            if num:
                return name, num.group(1) + skeleton(num.group(2) or "")
            pos = text.find(phrase)
            return name, _number_after(text, pos + len(phrase)) if pos >= 0 else None
    for m in _STREET_AFTER_PREPOSITION.finditer(text):
        phrase = re.sub(r"\s+\d+$", "", m.group(1))
        if skeleton(phrase) in NOT_STREETS:
            continue
        number = _number_after(text, m.start(1) + len(phrase))
        name = find_street(phrase, prefer) or (match_street(phrase, prefer) if number else None)
        # A name that is also a town or village counts as a street only with a house number after it,
        # or when the street is in the citizen's own town ("на Цар Самоил 9").
        if name and (number or not _is_place(phrase)
                     or (prefer and prefer & set(STREETS[name]) and _norm(phrase) == _norm(name))):
            return name, number
    return None


def _xy(lat, lon, lat0):
    return lon * 111.32 * math.cos(math.radians(lat0)), lat * 110.57


def _nearest_on_lines(lat, lon, lines) -> tuple[float, float, float]:
    """(distance km, lat, lon) of the closest point on the polylines."""
    px, py = _xy(lat, lon, lat)
    best = (float("inf"), lat, lon)
    for line in lines:
        for (alat, alon), (blat, blon) in zip(line, line[1:]):
            ax, ay = _xy(alat, alon, lat)
            bx, by = _xy(blat, blon, lat)
            dx, dy = bx - ax, by - ay
            t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d < best[0]:
                best = (d, alat + t * (blat - alat), alon + t * (blon - alon))
    return best


def _house(street: str, number: str, muns: set[str]) -> tuple[float, float, str, bool] | None:
    """(lat, lon, number found, exact) for a house number on the street, from OSM addresses. A missing
    number falls back to the nearest number within 6 on the same street."""
    rows = [r for mun, rs in HOUSES.get(_norm(street), {}).items() if mun in muns for r in rs]
    if not rows:
        return None
    for r in rows:
        if skeleton(r[0]).replace(" ", "") == number:
            return r[1], r[2], r[0], True
    if not number[:1].isdigit():
        return None  # "бб" that OSM does not have: the whole street
    base = int(re.match(r"\d+", number).group(0))
    nums = [(int(m.group(0)), r) for r in rows if (m := re.match(r"\d+", r[0]))]
    same = [r for n, r in nums if n == base]
    if same:
        r = min(same, key=lambda r: len(r[0]))
        return r[1], r[2], r[0], True
    near = [(abs(n - base), r) for n, r in nums if abs(n - base) <= 6]
    if near:
        r = min(near, key=lambda x: x[0])[1]
        return r[1], r[2], r[0], False
    return None


def locate_street(name: str, number: str | None, pin: tuple | None, prefer: list[str]) -> dict:
    """Where on the street: the house if a number was written and is known, else the pin if it is on
    the street, else the middle of the street. Also returns the whole street's lines (in that town) for the map.
    Returns {lat, lon, municipality, precise, exact, number, lines}."""
    by_mun = STREETS[name]
    mun = next((m for m in prefer if m in by_mun), None) \
        or next((m for p in prefer for m in sorted(city_group(p)) if m in by_mun), None) \
        or max(by_mun, key=lambda m: sum(len(line) for line in by_mun[m]))
    group = city_group(mun)
    town_lines = [line for m, lines in by_mun.items() if m in group for line in lines]
    part = by_mun[mun]
    out = {"lines": town_lines, "number": None, "exact": False}
    if number:
        house = _house(name, number, group)
        if house:
            lat, lon, found, exact = house
            return {**out, "lat": lat, "lon": lon, "municipality": municipality_at(lat, lon) or mun,
                    "precise": True, "exact": exact, "number": found}
    if pin:
        d, _, _ = _nearest_on_lines(pin[0], pin[1], town_lines)
        if d <= 0.4:
            return {**out, "lat": pin[0], "lon": pin[1], "municipality": municipality_at(*pin) or mun, "precise": True}
    pts = [p for line in part for p in line]
    clat, clon = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    _, lat, lon = _nearest_on_lines(clat, clon, part)
    spread = max(distance_km(lat, lon, p[0], p[1]) for p in pts)
    return {**out, "lat": lat, "lon": lon, "municipality": mun, "precise": spread <= 1.5}
