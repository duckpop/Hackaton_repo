"""Landmarks ("кај студентскиот дом Гоце Делчев", "пред ФИНКИ", "до Рамстор") through OpenStreetMap's
Nominatim search. Only the landmark name the address model extracted is sent, never the citizen's
message; results are cached, and requests are spaced at most one per second (Nominatim usage policy)."""
import logging
import os
import threading
import time

import httpx

import geo

log = logging.getLogger("landmarks")

NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org").rstrip("/")
USER_AGENT = "Shalter-prototype/1.0 (AJ HACK 2026 student project)"
_client = httpx.Client(timeout=httpx.Timeout(4.0, connect=3.0), headers={"User-Agent": USER_AGENT})
_lock = threading.Lock()
_last_call = 0.0
_cache: dict[tuple, list[dict] | None] = {}

# Points that only name a stop or a road near the landmark; used only when nothing better is found.
_WEAK = {("highway", "bus_stop"), ("public_transport", "platform"), ("public_transport", "stop_position"),
         ("highway", "residential"), ("highway", "service")}


def _search(q: str, viewbox: tuple | None) -> list[dict] | None:
    key = (geo.skeleton(q), viewbox)
    if key in _cache:
        return _cache[key]
    params = {"q": q, "countrycodes": "mk", "format": "jsonv2", "limit": 6, "accept-language": "mk"}
    if viewbox:
        params.update(viewbox=",".join(f"{v:.4f}" for v in viewbox), bounded=1)
    global _last_call
    with _lock:  # at most one request per second
        wait = 1.0 - (time.time() - _last_call)
        if wait > 0:
            time.sleep(wait)
        try:
            r = _client.get(f"{NOMINATIM_URL}/search", params=params)
            r.raise_for_status()
            res = r.json()
        except Exception as e:  # noqa: BLE001 - location falls back to the next source
            log.warning("nominatim search failed: %s", e)
            res = None
        finally:
            _last_call = time.time()
    if len(_cache) > 1000:
        _cache.clear()
    _cache[key] = res
    return res


# Words that say what kind of place it is, not which one: they do not have to appear in the result's name.
_GENERIC = {geo.skeleton(w) for w in """споменик споменикот студентски студентскиот дом домот парк паркот училиште
    училиштето школо факултет факултетот зграда зградата трговски трговскиот центар центарот продавница продавницата
    маркет плоштад плоштадот станица станицата црква црквата џамија џамијата мост мостот на кај во до и од
    амбуланта амбулантата""".split()}


def _matches(query: str, result: dict) -> bool:
    """The result's own name contains the query's distinctive words ("Гоце Делчев" in "студентски дом Гоце
    Делчев"), so a monument that only stands on Гоце Делчев boulevard is not taken for his monument."""
    name = geo.skeleton(result.get("name") or result["display_name"].split(",")[0]).split()
    words = [w for w in geo.skeleton(query).split() if w not in _GENERIC and len(w) >= 3]
    return all(any(t.startswith(w[: max(3, min(5, len(w) - 1))]) for t in name) for w in words)


def _town_box(muns: set[str]) -> tuple | None:
    boxes = [geo.MUNICIPALITIES[m]["bbox"] for m in muns if m in geo.MUNICIPALITIES]
    if not boxes:
        return None
    pad = 0.01
    return (min(b[0] for b in boxes) - pad, max(b[3] for b in boxes) + pad,
            max(b[2] for b in boxes) + pad, min(b[1] for b in boxes) - pad)  # left, top, right, bottom


def find_landmark(name: str, town: str | None, near: tuple | None) -> dict | None:
    """The landmark's point: searched in the citizen's town first (the named place, else the pin's or the
    account's municipality), then the whole country. Among same-named results ("студентски дом", "Рамстор")
    the one closest to the pin or home wins. Returns {name, lat, lon, municipality, kind} or None."""
    if not name or len(name.strip()) < 3:
        return None
    short = " ".join(w for w in name.split() if geo.skeleton(w) not in _GENERIC)  # "црква Св. Софија" -> "Св. Софија"
    tries = [(q, box) for box in (_town_box(geo.city_group(town)), None)
             for q in dict.fromkeys([name.strip(), short.strip()]) if len(q) >= 3]
    for q, box in tries:
        res = _search(q, box)
        if not res:
            continue
        named = [r for r in res if _matches(name, r)]
        if not named:
            continue
        strong = [r for r in named if (r.get("category"), r.get("type")) not in _WEAK] or named
        if near:
            strong.sort(key=lambda r: geo.distance_km(near[0], near[1], float(r["lat"]), float(r["lon"])))
        best = strong[0]
        lat, lon = float(best["lat"]), float(best["lon"])
        mun = geo.municipality_at(lat, lon)
        if not mun:
            continue
        label = best.get("name") or best["display_name"].split(",")[0]
        return {"name": label, "lat": lat, "lon": lon, "municipality": mun,
                "kind": f"{best.get('category')}/{best.get('type')}", "address": best["display_name"]}
    return None
