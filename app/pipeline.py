"""From one free-text message to routed items: understand, locate, route, group, prioritise."""
import json
import math
from concurrent.futures import ThreadPoolExecutor
import re
from datetime import datetime, timedelta, timezone

import db
import geo
import landmarks
import models_client as mc
from catalogue import water_institution, CITIZEN_BY_ID, INTENT_BY_ID, INTENTS, NONE_EXAMPLES

# ---- Understanding ------------------------------------------------------------

_SYSTEM = "\n".join([
    "Ти си систем кој ги чита пораките од граѓаните до институциите во Северна Македонија.",
    "Одреди кои од следните типови се спомнати во пораката. Една порака може да има повеќе типови.",
    "Ако пораката не е ни проблем ни барање за документ, врати празна листа.",
    "Типови:",
    *[f"- {i['id']}: {i['title']}" for i in INTENTS],
    "Одговори САМО со JSON: {\"items\": [{\"intent\": \"<тип>\", \"summary\": \"<кратко, до 8 зборови, на македонски>\"}]}",
])

_prototypes: dict[str, list[list[float]]] | None = None

# Embeddings decide first. A clause is accepted only when its best match is strong enough and
# clearly ahead of the runner-up; anything unsure goes to Qwen4 as the last resort.
# Measured on 23 labelled messages: 18 decided by embeddings, 5 sent to Qwen4, 0 wrong.
CONFIDENT_SIM, CONFIDENT_MARGIN = 0.55, 0.05
PLACE_LABELS = {"location", "street", "neighbourhood", "municipality"}
_CLAUSE_SPLIT = re.compile(r"[.!?;\n]+|,?\s+(?:а|но|исто така|и исто така|плус)\s+|,\s+(?:и|а)\s+", re.I)


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def intent_prototypes():
    """Embeddings of every example phrase, computed once (about 1 s) and kept in memory."""
    global _prototypes
    if _prototypes is None:
        flat = [(i["id"], e) for i in INTENTS for e in i["examples"]] + [("none", e) for e in NONE_EXAMPLES]
        vecs = mc.embed([e for _, e in flat])
        if vecs is None:
            return None
        protos: dict[str, list] = {}
        for (iid, _), v in zip(flat, vecs):
            protos.setdefault(iid, []).append(v)
        _prototypes = protos
    return _prototypes


def _clauses(text: str) -> list[str]:
    parts = [p.strip(" ,") for p in _CLAUSE_SPLIT.split(text) if p and p.strip(" ,")]
    return [p for p in parts if len(p.split()) >= 2] or [text]


def _strip_places(text: str, entities: list[dict] | None) -> str:
    """Remove proper-noun place names found by GLiNER: they pull the meaning away from the problem."""
    for e in sorted(entities or [], key=lambda e: -e.get("start", 0)):
        if e["label"] in PLACE_LABELS and "start" in e and e["text"][:1].isupper():
            text = text[:e["start"]] + text[e["end"]:]
    return re.sub(r"\s+", " ", text).strip()


def _summary(clause: str, intent_id: str) -> str:
    s = clause.strip(" ,.")
    return (s[:1].upper() + s[1:])[:90] if len(s.split()) >= 2 else INTENT_BY_ID[intent_id]["title"]


def _ask_qwen(text: str, entities: list[dict] | None) -> list[dict] | None:
    ents = ", ".join(f"{e['text']} ({e['label']})" for e in entities or [])
    out = mc.chat_json(_SYSTEM, f"Порака: {text}\nПрепознаени ентитети: {ents or 'нема'}")
    if out is None or not isinstance(out.get("items"), list):
        return None
    seen, items = set(), []
    for it in out["items"]:
        iid = it.get("intent") if isinstance(it, dict) else None
        if iid in INTENT_BY_ID and iid not in seen:
            seen.add(iid)
            items.append({"intent": iid, "summary": str(it.get("summary") or INTENT_BY_ID[iid]["title"])[:120]})
    return items


def classify(text: str, entities: list[dict] | None) -> tuple[list[dict], str]:
    """Return ([{"intent", "summary"}], method)."""
    protos = intent_prototypes()
    confident: list[dict] = []
    unsure = protos is None
    if protos:
        originals = _clauses(text)
        cleaned = _clauses(_strip_places(text, entities))
        vecs = mc.embed(cleaned)
        if vecs is None:
            unsure = True
        else:
            for i, (clause, vec) in enumerate(zip(cleaned, vecs)):
                ranked = sorted(((max(_cos(vec, p) for p in ps), iid) for iid, ps in protos.items()), reverse=True)
                (s1, best), (s2, _) = ranked[0], ranked[1]
                if s1 < CONFIDENT_SIM or s1 - s2 < CONFIDENT_MARGIN:
                    unsure = True
                    break
                if best != "none" and best not in {c["intent"] for c in confident}:
                    source = originals[i] if len(originals) == len(cleaned) else clause
                    confident.append({"intent": best, "summary": _summary(source, best)})
    if not unsure:
        return confident, "embeddings"
    items = _ask_qwen(text, entities)
    if items is not None:
        return items, "qwen4 (last resort)"
    return confident, "embeddings (Qwen4 unavailable)" if protos else "unavailable"


# ---- Routing ------------------------------------------------------------------

def institution_for(category: str, municipality: str | None) -> str | None:
    if category == "water":
        return water_institution(municipality)
    if category == "electricity":
        return "electricity"
    if category == "mvr":
        return "mvr"
    return f"mun-{municipality}" if municipality else None


# ---- Grouping and priority ----------------------------------------------------

# Text-only locations are just the municipality centre, so they need a closer meaning to merge.
# Similarity is measured on the text without its street, place and house number (location is compared
# separately, by distance): different problems on one street score ~0.43, the same problem in other
# words 0.63-0.95.
MERGE_SIM, MERGE_SIM_TEXT_LOCATION, MERGE_KM, MERGE_HOURS = 0.60, 0.70, 1.5, 48


def without_location(text: str, names: list[str]) -> str:
    """The text minus the place words, so "light out on X street" and "pothole on X street" do not look alike."""
    stems = {k[: max(3, len(k) - 2)] for n in names if n for w in n.split() if len(k := geo.skeleton(w)) >= 3}
    words = [w for w in text.split()
             if not re.fullmatch(r"\d+\w?[,.]?", w) and not any(geo.skeleton(w).startswith(st) for st in stems)]
    return " ".join(words) or text


def _hours_since(ts: str, ref: datetime) -> float:
    return (ref - datetime.fromisoformat(ts)).total_seconds() / 3600


def find_incident(intent: str, lat: float, lon: float, vec, at: datetime,
                  precise: bool = True, on_street: bool = False) -> tuple[int | None, dict]:
    """Best open incident of the same type that is close in meaning, distance and time."""
    best, best_info = None, {}
    for inc in db.q("SELECT * FROM incidents WHERE intent=? AND status!='resolved'", (intent,)):
        km = geo.distance_km(lat, lon, inc["lat"], inc["lon"])
        hours = _hours_since(inc["last_report_at"], at)
        if km > MERGE_KM or hours > MERGE_HOURS or hours < -1:
            continue
        sims = []
        if vec:
            for r in db.q("SELECT embedding FROM items WHERE incident_id=? AND embedding IS NOT NULL", (inc["id"],)):
                sims.append(_cos(vec, json.loads(r["embedding"])))
        sim = max(sims) if sims else None
        # Two reports placed on the same named street (same point) match in location as well as pinned ones.
        same_street = on_street and km < 0.05
        if sim is not None and sim < (MERGE_SIM if precise or same_street else MERGE_SIM_TEXT_LOCATION):
            continue
        if sim is None and (km > 0.5 or not precise):  # no embeddings: only merge very close pinned reports
            continue
        score = (sim if sim is not None else 0.6) * math.exp(-km / MERGE_KM) * math.exp(-hours / MERGE_HOURS)
        if best is None or score > best_info["score"]:
            best = inc["id"]
            best_info = {"score": round(score, 2), "similarity": round(sim, 2) if sim is not None else None,
                         "km": round(km, 2), "hours": round(hours, 1)}
    return best, best_info


# Priority = how many different citizens reported the same problem. Thirty messages about one
# outage are one entry whose priority was raised thirty times, not thirty entries.
LEVELS = [(10, "critical", "Критично"), (5, "high", "Високо"), (2, "medium", "Средно"), (0, "low", "Ниско")]


def priority(incident: dict, at: datetime | None = None) -> dict:
    at = at or datetime.now(timezone.utc)
    n = db.one("SELECT COUNT(DISTINCT citizen_id) n FROM items WHERE incident_id=?", (incident["id"],))["n"]
    if INTENT_BY_ID[incident["intent"]].get("sensitive"):
        return {"score": 100, "level": "critical", "label": "Итно", "reports": n,
                "why": "Чувствителна пријава (семејно насилство): секогаш итно, не се спојува со други пријави"}
    level, label = next((lv, lb) for th, lv, lb in LEVELS if n >= th)
    age = _hours_since(incident["last_report_at"], at)
    if age < 1:
        when = f"пред {max(1, int(age * 60))} мин"
    elif age < 48:
        when = f"пред {int(age)} ч"
    else:
        when = f"пред {int(age / 24)} дена"
    who = "1 граѓанин пријавил" if n == 1 else f"{n} граѓани пријавиле"
    why = f"{who} · последна пријава {when} · прагови: 2 средно, 5 високо, 10 критично"
    return {"score": n, "level": level, "label": label, "why": why, "reports": n}


# ---- The whole flow -----------------------------------------------------------

class SubmitError(Exception):
    pass


# ---- Anti-spam: one account cannot report the same thing again and again ----------
RATE_LIMITS = [(10 / 60, 5), (24, 30)]  # (hours, max messages): 5 per 10 minutes, 30 per day
OWN_REPEAT_SIM, OWN_REPEAT_HOURS = 0.80, 48  # same citizen, same type, this similar, this recent
SENSITIVE_REPEAT_SIM, SENSITIVE_REPEAT_HOURS = 0.85, 1


def _check_rate(citizen_id: str, at: datetime):
    for hours, limit in RATE_LIMITS:
        since = (at - timedelta(hours=hours)).isoformat(timespec="seconds")
        n = db.one("SELECT COUNT(*) n FROM submissions WHERE citizen_id=? AND created_at>=?", (citizen_id, since))["n"]
        if n >= limit:
            raise SubmitError("Испративте премногу пораки за кратко време. Ако проблемот е итен, јавете се на 112; "
                              "инаку обидете се повторно подоцна." if hours < 1 else
                              "Го достигнавте дневниот број пораки за оваа сметка. Обидете се повторно утре.")


def _own_repeat(citizen_id: str, intent: dict, vec, at: datetime, incident_id: int | None) -> int | None:
    """The citizen's own earlier item this message repeats, or None. An issue repeats when the citizen is
    already among the reporters of the incident it would join, or reported the same type with very
    similar words recently (even with another pin). A personal document repeats while the earlier
    request is still open."""
    if intent["kind"] == "document":
        if intent["mode"] != "personal":
            return None  # general forms are answered instantly: asking twice harms no one
        r = db.one("SELECT id FROM items WHERE citizen_id=? AND intent=? AND status IN ('sent','in_review','needs_info')",
                   (citizen_id, intent["id"]))
        return r["id"] if r else None
    if incident_id:
        r = db.one("SELECT id FROM items WHERE citizen_id=? AND incident_id=?", (citizen_id, incident_id))
        if r:
            return r["id"]
    if not vec:
        return None
    sensitive = intent.get("sensitive")
    hours = SENSITIVE_REPEAT_HOURS if sensitive else OWN_REPEAT_HOURS
    need = SENSITIVE_REPEAT_SIM if sensitive else OWN_REPEAT_SIM
    since = (at - timedelta(hours=hours)).isoformat(timespec="seconds")
    for r in db.q("SELECT i.id, i.embedding FROM items i JOIN incidents n ON n.id=i.incident_id WHERE i.citizen_id=? "
                  "AND i.intent=? AND i.created_at>=? AND n.status!='resolved' AND i.embedding IS NOT NULL",
                  (citizen_id, intent["id"], since)):
        if _cos(vec, json.loads(r["embedding"])) >= need:
            return r["id"]
    return None


_ADDRESS_SYSTEM = "\n".join([
    "Од пораката на граѓанин извлечи ја адресата, ако ја има.",
    "street: името на улицата, булеварот или патот, без зборовите „улица“, „ул.“, „бул.“, во основна форма "
    "(„кај Даме Груев“ → „Даме Груев“). null ако нема улица.",
    "number: куќниот број само со цифри и буква („дваесет и три“ → „23“, „седум б“ → „7б“); „бб“ ако пишува бб, "
    "б.б. или без број; null ако нема.",
    "place: градот, селото или населбата, ако се спомнати; null ако не.",
    "landmark: објект во близина на проблемот: институција, факултет, училиште, болница, студентски дом, "
    "трговски центар, продавница, парк, споменик, плоштад, станица; во основна форма, со името ако е дадено "
    "(„покрај студентскиот дом Гоце Делчев“ → „студентски дом Гоце Делчев“, „кај Рамстор“ → „Рамстор“). null ако нема.",
    "Не измислувај: ако нешто не е напишано, врати null.",
    'Одговори САМО со JSON: {"street": ..., "number": ..., "place": ..., "landmark": ...}',
])
_address_cache: dict[str, dict | None] = {}


def extract_address(text: str) -> dict | None:
    """Qwen4 reads the street, house number (also written in words, or "бб") and place out of free text,
    so a road is found without "улица/ул." in front of it. About 0.5 s; None if the model is unavailable."""
    key = text.strip()
    if key in _address_cache:
        return _address_cache[key]
    out = mc.chat_json(_ADDRESS_SYSTEM, key, timeout=8)
    res = None
    if isinstance(out, dict):
        res = {k: (str(out[k]).strip() if out.get(k) not in (None, "", "null") else None)
               for k in ("street", "number", "place", "landmark")}
    if len(_address_cache) > 500:
        _address_cache.clear()
    _address_cache[key] = res
    return res


def resolve_location(text: str, place_phrases: list[str], pin: tuple | None, source: str | None,
                     citizen: dict, extracted: dict | None = None) -> dict:
    """Where the message is about, in this order: 1. a street (and house number) named in the text,
    2. a landmark named in the text (Nominatim), 3. a settlement, neighbourhood or municipality named in the
    text, 4. the map pin, 5. the account address.
    Returns {lat, lon, municipality, source, precise, exact, street, number, place, landmark, lines}."""
    pin_mun = geo.municipality_at(*pin) if pin else None
    ex = dict(extracted or {})
    if ex.get("street") and geo.is_place_name(ex["street"]) and \
            not geo.exact_street_in(ex["street"], geo.city_group(pin_mun or citizen["municipality"])):
        ex["place"], ex["street"] = ex.get("place") or ex["street"], None  # "патот за Сопиште": a village, not a street
    near = pin or citizen["home"]
    # A town the model read ("во Битола") goes first; a place name that is only part of a landmark's name
    # ("споменикот на Гоце Делчев") is not a place.
    lm_key = f" {geo.skeleton(ex['landmark'])} " if ex.get("landmark") else ""
    in_landmark = lambda name: bool(lm_key) and f" {geo.skeleton(name)} " in lm_key  # noqa: E731
    if lm_key:  # GLiNER often tags "Гоце Делчев" of "студентски дом Гоце Делчев" as a place
        place_phrases = [ph for ph in place_phrases if not in_landmark(ph)]
    place = geo.place_in_text(ex["place"], [ex["place"]], near=near) \
        if ex.get("place") and not in_landmark(ex["place"]) else None
    if not place:
        rest = text
        place = geo.place_in_text(rest, place_phrases, near=near)
        for _ in range(3):  # a place that is only part of the landmark's name (any kind) is not the place
            if not (place and in_landmark(place["name"])):
                break
            rest = re.sub(re.escape(place["name"]), " ", rest, flags=re.I)
            place = geo.place_in_text(rest, place_phrases, near=near)
    text_mun = place["municipality"] if place else None
    town = "centar" if not text_mun and geo.names_skopje(text) else None  # "во Скопје" points streets at Skopje
    hints = [m for m in (text_mun, town, pin_mun, citizen["municipality"]) if m]
    out = {"street": None, "number": None, "exact": False, "place": place["name"] if place else None, "lines": None,
           "landmark": None}

    # The street: from the text patterns and from the address model (which also reads numbers written in
    # words and "бб"). When they disagree, the name that fits the words actually written wins.
    found = geo.street_in_text(text, place_phrases, prefer=geo.city_group(hints[0]))
    model_number = geo.number_supported(geo.normalize_number(ex.get("number")), text)
    model_name = geo.match_street(ex["street"], geo.city_group(hints[0])) if ex.get("street") else None
    if model_name and (not found or (model_name != found[0]
                                     and geo.text_fit(model_name, text) > geo.text_fit(found[0], text))):
        found = (model_name, model_number or (found[1] if found else None))
    elif found and not found[1] and model_number:
        found = (found[0], model_number)
    if found and ex.get("landmark") and not ex.get("street") and geo._norm(found[0]) in geo.skeleton(ex["landmark"]):
        found = None  # "кај споменикот на Гоце Делчев": part of a landmark's name, not the street
    if found and text_mun and not set(geo.STREETS[found[0]]) & geo.city_group(text_mun) \
            and geo.skeleton(place["name"]) != geo._norm(found[0]):
        found = None  # a street of another town than the one written in the text
    if found and place and geo.skeleton(place["name"]) == geo._norm(found[0]):
        # The "place" was the street's own name (a neighbourhood called like the street): it is a street here.
        place, text_mun, out["place"] = None, None, None
        town = "centar" if geo.names_skopje(text) else None
        hints = [m for m in (town, pin_mun, citizen["municipality"]) if m]
    if found:
        st = geo.locate_street(found[0], found[1], pin if pin_mun else None, hints)
        lat, lon = geo.round_point(st["lat"], st["lon"], exact=bool(st["number"]))
        number = st["number"] or ("бб" if found[1] == geo.NO_NUMBER else None)
        return {**out, "lat": lat, "lon": lon, "municipality": st["municipality"], "precise": st["precise"],
                "source": "address" if st["number"] else "street", "street": found[0], "number": number,
                "exact": st["exact"], "lines": st["lines"]}
    if ex.get("landmark"):  # "кај студентскиот дом Гоце Делчев": looked up by name only
        lm = landmarks.find_landmark(ex["landmark"], hints[0], pin or citizen["home"])
        if lm and (not text_mun or lm["municipality"] in geo.city_group(text_mun)):
            lat, lon = geo.round_point(lm["lat"], lm["lon"], exact=True)  # a public place, not the citizen's home
            return {**out, "lat": lat, "lon": lon, "municipality": lm["municipality"], "precise": True,
                    "source": "landmark", "landmark": lm["name"]}
    if place:
        if pin_mun == text_mun:  # a pin inside the named place's municipality only sharpens the point
            lat, lon = geo.round_point(*pin)
            return {**out, "lat": lat, "lon": lon, "municipality": text_mun, "precise": True, "source": "text"}
        lat, lon = geo.round_point(place["lat"], place["lon"])
        return {**out, "lat": lat, "lon": lon, "municipality": text_mun, "precise": False, "source": "text"}
    if pin_mun:
        lat, lon = geo.round_point(*pin)
        return {**out, "lat": lat, "lon": lon, "municipality": pin_mun, "precise": True, "source": source or "pin"}
    if pin:
        raise SubmitError("Пинот е надвор од Северна Македонија. Поместете го пинот или напишете ја улицата или местото.")
    lat, lon = geo.round_point(*citizen["home"])
    return {**out, "lat": lat, "lon": lon, "municipality": citizen["municipality"], "precise": False, "source": "account"}


def submit(citizen_id: str, text: str, lat: float | None, lon: float | None, source: str | None,
           created_at: datetime | None = None, forced: list[dict] | None = None, hidden: bool = False) -> dict:
    citizen = CITIZEN_BY_ID[citizen_id]
    at = created_at or datetime.now(timezone.utc)
    ts = at.isoformat(timespec="seconds")
    text = text.strip()

    if forced is None:  # GLiNER and the address model run side by side
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_ents, f_addr = pool.submit(mc.entities, text), pool.submit(extract_address, text)
            entities, extracted = f_ents.result(), f_addr.result()
        items, method = classify(text, entities)
    else:
        entities, extracted = [], None
        items, method = forced, "seed"

    place_phrases = [e["text"] for e in entities or [] if e["label"] in
                     ("location", "street", "neighbourhood", "municipality")]
    loc = resolve_location(text, place_phrases, (lat, lon) if lat is not None and lon is not None else None,
                           source, citizen, extracted)
    lat, lon, municipality, loc_source, precise = loc["lat"], loc["lon"], loc["municipality"], loc["source"], loc["precise"]

    if not items:
        return {"items": [], "method": method, "entities": entities,
                "message": "Не препознавме проблем или барање за документ. Опишете што се случило или што ви треба."}
    if hidden and any(INTENT_BY_ID[i["intent"]]["kind"] == "document" for i in items):
        raise SubmitError("Скриената пријава е за проблеми без одговор. За документ испратете обично барање, "
                          "бидејќи одговорот стигнува во вашата листа.")

    if forced is None:
        _check_rate(citizen_id, at)

    names = place_phrases + [loc["street"], loc["place"], geo.MUNICIPALITIES[municipality]["name"]]
    vecs = mc.embed([without_location(f"{i['summary']}. {text}", names) for i in items]) or [None] * len(items)
    # Which incident each issue would join, and whether this citizen already reported it.
    plan, duplicates = [], []
    for it, vec in zip(items, vecs):
        intent = INTENT_BY_ID[it["intent"]]
        incident_id, grouping = None, None
        if intent["kind"] == "issue" and not intent.get("sensitive"):  # sensitive reports are never merged
            incident_id, grouping = find_incident(intent["id"], lat, lon, vec, at, precise=precise,
                                                  on_street=loc_source in ("street", "address"))
        earlier = _own_repeat(citizen_id, intent, vec, at, incident_id) if forced is None else None
        if earlier:
            duplicates.append({"intent": intent["id"], "title": intent["title"], "item_id": earlier,
                               "kind": intent["kind"]})
        else:
            plan.append((it, vec, incident_id, grouping))
    if not plan:
        return {"items": [], "duplicates": duplicates, "method": method, "hidden": hidden,
                "message": "Ова веќе го имате пријавено, па не е испратено повторно. "
                           "Повторените пријави од иста сметка не го зголемуваат приоритетот."}

    sub_id = db.ex("INSERT INTO submissions(citizen_id,text,lat,lon,location_source,municipality,entities,method,created_at)"
                   " VALUES(?,?,?,?,?,?,?,?,?)",
                   (citizen_id, text, lat, lon, loc_source, municipality, db.dumps(entities), method, ts))

    results = []
    for it, vec, incident_id, grouping in plan:
        intent = INTENT_BY_ID[it["intent"]]
        kind, category = intent["kind"], intent["category"]
        inst = institution_for(category, municipality)
        if kind == "issue":
            status = "received"
            if incident_id:
                db.ex("UPDATE incidents SET last_report_at=?, updated_at=? WHERE id=?", (ts, ts, incident_id))
            else:
                incident_id = db.ex(
                    "INSERT INTO incidents(intent,category,institution_id,municipality,lat,lon,title,status,created_at,updated_at,last_report_at)"
                    " VALUES(?,?,?,?,?,?,?,'received',?,?,?)",
                    (intent["id"], category, inst, municipality, lat, lon, it["summary"], ts, ts, ts))
            status = db.one("SELECT status FROM incidents WHERE id=?", (incident_id,))["status"]
        elif intent["mode"] == "general":
            status = "instant"
        else:
            status = "sent"
        item_id = db.ex(
            "INSERT INTO items(submission_id,citizen_id,intent,kind,category,mode,institution_id,municipality,lat,lon,"
            "summary,embedding,incident_id,status,created_at,updated_at,hidden) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sub_id, citizen_id, intent["id"], kind, category, intent.get("mode"), inst,
             municipality, lat, lon, it["summary"],
             db.dumps(vec) if vec else None, incident_id, status, ts, ts, 1 if hidden else 0))
        results.append({"item_id": item_id, "intent": intent["id"], "grouped_with_existing": bool(grouping),
                        "grouping": grouping})
    if hidden:  # tell the citizen only that it was sent: nothing about it is kept on their side
        return {"hidden": True, "items": [{"item_id": r["item_id"]} for r in results], "method": method,
                "duplicates": duplicates,
                "sensitive": any(INTENT_BY_ID[r["intent"]].get("sensitive") for r in results)}
    return {"submission_id": sub_id, "items": results, "duplicates": duplicates, "method": method, "entities": entities,
            "sensitive": any(INTENT_BY_ID[r["intent"]].get("sensitive") for r in results),
            "municipality": municipality, "municipality_name": geo.MUNICIPALITIES[municipality]["name"],
            "location_source": loc_source, "street": loc["street"], "house_number": loc["number"],
            "exact": loc["exact"], "place": loc["place"], "landmark": loc["landmark"], "street_lines": loc["lines"],
            "lat": lat, "lon": lon}
