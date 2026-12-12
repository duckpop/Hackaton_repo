"""From one free-text message to routed items: understand, locate, route, group, prioritise."""
import json
import math
import re
from datetime import datetime, timezone

import db
import geo
import models_client as mc
from catalogue import CITIZEN_BY_ID, INTENT_BY_ID, INTENTS, NONE_EXAMPLES

# ---- Understanding ------------------------------------------------------------

_SYSTEM = "\n".join([
    "Ти си систем кој ги чита пораките од граѓаните до институциите во Скопје.",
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
        return "water-skopje"
    if category == "electricity":
        return "electricity"
    if category == "mvr":
        return "mvr"
    return f"mun-{municipality}" if municipality else None


# ---- Grouping and priority ----------------------------------------------------

# Text-only locations are just the municipality centre, so they need a closer meaning to merge.
MERGE_SIM, MERGE_SIM_TEXT_LOCATION, MERGE_KM, MERGE_HOURS = 0.55, 0.70, 1.5, 48


def _hours_since(ts: str, ref: datetime) -> float:
    return (ref - datetime.fromisoformat(ts)).total_seconds() / 3600


def find_incident(intent: str, lat: float, lon: float, vec, at: datetime,
                  precise: bool = True) -> tuple[int | None, dict]:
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
        if sim is not None and sim < (MERGE_SIM if precise else MERGE_SIM_TEXT_LOCATION):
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


def submit(citizen_id: str, text: str, lat: float | None, lon: float | None, source: str | None,
           created_at: datetime | None = None, forced: list[dict] | None = None, hidden: bool = False) -> dict:
    citizen = CITIZEN_BY_ID[citizen_id]
    at = created_at or datetime.now(timezone.utc)
    ts = at.isoformat(timespec="seconds")
    text = text.strip()

    entities = mc.entities(text) if forced is None else []
    if forced is not None:
        items, method = forced, "seed"
    else:
        items, method = classify(text, entities)

    # Location, in this order: 1. a street named in the text, 2. a municipality or neighbourhood named
    # in the text, 3. the map pin, 4. the account address.
    place_phrases = [e["text"] for e in entities or [] if e["label"] in
                     ("location", "street", "neighbourhood", "municipality")]
    text_mun = geo.municipality_from_text(" ".join(place_phrases)) or geo.municipality_from_text(text, strict=True)
    pin = (lat, lon) if lat is not None and lon is not None else None
    pin_mun = geo.municipality_at(*pin) if pin else None
    street = geo.street_in_text(text, place_phrases)
    if street:
        hints = [m for m in (text_mun, pin_mun, citizen["municipality"]) if m]
        lat, lon, municipality, precise = geo.street_point(street, pin if pin_mun else None, hints)
        lat, lon = geo.round_point(lat, lon)
        loc_source = "street"
    elif text_mun:
        municipality, loc_source = text_mun, "text"
        if pin_mun == text_mun:  # a pin inside the named municipality only sharpens the point
            lat, lon = geo.round_point(*pin)
            precise = True
        else:
            lat, lon = geo.round_point(*geo.MUNICIPALITIES[text_mun]["centroid"])
            precise = False
    elif pin_mun:
        municipality, loc_source, precise = pin_mun, source or "pin", True
        lat, lon = geo.round_point(*pin)
    elif pin:
        raise SubmitError("Пинот е надвор од пилот-подрачјето (10-те општини на Град Скопје). "
                          "Поместете го пинот или напишете ја улицата или населбата.")
    else:
        municipality, loc_source, precise = citizen["municipality"], "account", False
        lat, lon = geo.round_point(*citizen["home"])

    if not items:
        return {"items": [], "method": method, "entities": entities,
                "message": "Не препознавме проблем или барање за документ. Опишете што се случило или што ви треба."}
    if hidden and any(INTENT_BY_ID[i["intent"]]["kind"] == "document" for i in items):
        raise SubmitError("Скриената пријава е за проблеми без одговор. За документ испратете обично барање, "
                          "бидејќи одговорот стигнува во вашата листа.")

    sub_id = db.ex("INSERT INTO submissions(citizen_id,text,lat,lon,location_source,municipality,entities,method,created_at)"
                   " VALUES(?,?,?,?,?,?,?,?,?)",
                   (citizen_id, text, lat, lon, loc_source, municipality, db.dumps(entities), method, ts))

    vecs = mc.embed([f"{i['summary']}. {text}" for i in items]) or [None] * len(items)
    results = []
    for it, vec in zip(items, vecs):
        intent = INTENT_BY_ID[it["intent"]]
        kind, category = intent["kind"], intent["category"]
        inst = institution_for(category, municipality)
        incident_id, grouping = None, None
        if kind == "issue":
            status = "received"
            # Sensitive reports are never merged: each case stands on its own.
            incident_id, grouping = (None, None) if intent.get("sensitive") else \
                find_incident(intent["id"], lat, lon, vec, at, precise=precise)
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
                "sensitive": any(INTENT_BY_ID[r["intent"]].get("sensitive") for r in results)}
    return {"submission_id": sub_id, "items": results, "method": method, "entities": entities,
            "sensitive": any(INTENT_BY_ID[r["intent"]].get("sensitive") for r in results),
            "municipality": municipality, "municipality_name": geo.MUNICIPALITIES[municipality]["name"],
            "location_source": loc_source, "street": street, "lat": lat, "lon": lon}
