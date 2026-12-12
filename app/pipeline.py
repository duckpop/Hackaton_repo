"""From one free-text message to routed items: understand, locate, route, group, prioritise."""
import json
import math
from datetime import datetime, timezone

import db
import geo
import models_client as mc
from catalogue import CITIZEN_BY_ID, INTENT_BY_ID, INTENTS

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


def _cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


def _intent_prototypes():
    global _prototypes
    if _prototypes is None:
        flat = [(i["id"], e) for i in INTENTS for e in i["examples"]]
        vecs = mc.embed([e for _, e in flat])
        if vecs is None:
            return None
        protos: dict[str, list] = {}
        for (iid, _), v in zip(flat, vecs):
            protos.setdefault(iid, []).append(v)
        _prototypes = protos
    return _prototypes


def classify(text: str, entities: list[dict] | None) -> tuple[list[dict], str]:
    """Return ([{"intent", "summary"}], method). Qwen4 decides; embeddings are the fallback."""
    ents = ", ".join(f"{e['text']} ({e['label']})" for e in entities or [])
    out = mc.chat_json(_SYSTEM, f"Порака: {text}\nПрепознаени ентитети: {ents or 'нема'}")
    if out is not None and isinstance(out.get("items"), list):
        seen, items = set(), []
        for it in out["items"]:
            iid = it.get("intent") if isinstance(it, dict) else None
            if iid in INTENT_BY_ID and iid not in seen:
                seen.add(iid)
                items.append({"intent": iid, "summary": str(it.get("summary") or INTENT_BY_ID[iid]["title"])[:120]})
        return items, "qwen4"
    # Fallback: nearest intent by embeddings, only when the match is clear enough.
    protos, vec = _intent_prototypes(), mc.embed([text])
    if protos and vec:
        scores = {iid: max(_cos(vec[0], p) for p in ps) for iid, ps in protos.items()}
        best = max(scores, key=scores.get)
        if scores[best] >= 0.55:
            return [{"intent": best, "summary": text[:80]}], "embeddings (fallback)"
        return [], "embeddings (fallback)"
    return [], "unavailable"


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


LEVELS = [(5.0, "critical", "Критично"), (3.5, "high", "Високо"), (2.0, "medium", "Средно"), (0, "low", "Ниско")]


def priority(incident: dict, at: datetime | None = None) -> dict:
    at = at or datetime.now(timezone.utc)
    n = db.one("SELECT COUNT(DISTINCT citizen_id) n FROM items WHERE incident_id=?", (incident["id"],))["n"]
    severity = INTENT_BY_ID[incident["intent"]].get("severity", 1)
    age = _hours_since(incident["last_report_at"], at)
    recency = 2 if age < 2 else 1 if age < 24 else 0
    score = severity + 1.5 * math.log2(max(n, 1)) + recency
    level, label = next((lv, lb) for th, lv, lb in LEVELS if score >= th)
    if age < 1:
        when = f"пред {max(1, int(age * 60))} мин"
    elif age < 48:
        when = f"пред {int(age)} ч"
    else:
        when = f"пред {int(age / 24)} дена"
    who = "1 граѓанин пријавил" if n == 1 else f"{n} граѓани пријавиле"
    why = f"{who} · последна {when} · {'висока' if severity == 3 else 'ниска'} важност на услугата"
    return {"score": round(score, 1), "level": level, "label": label, "why": why, "reports": n}


# ---- The whole flow -----------------------------------------------------------

class SubmitError(Exception):
    pass


def submit(citizen_id: str, text: str, lat: float | None, lon: float | None, source: str | None,
           created_at: datetime | None = None, forced: list[dict] | None = None) -> dict:
    citizen = CITIZEN_BY_ID[citizen_id]
    at = created_at or datetime.now(timezone.utc)
    ts = at.isoformat(timespec="seconds")
    text = text.strip()

    entities = mc.entities(text) if forced is None else []
    if forced is not None:
        items, method = forced, "seed"
    else:
        items, method = classify(text, entities)

    # Location: pin first, then a place named in the text.
    municipality, loc_source = None, None
    if lat is not None and lon is not None:
        municipality, loc_source = geo.municipality_at(lat, lon), source or "pin"
        if municipality is None:
            raise SubmitError("Пинот е надвор од пилот-подрачјето (10-те општини на Град Скопје).")
        lat, lon = geo.round_point(lat, lon)
    else:
        place_text = " ".join(e["text"] for e in entities or [] if e["label"] in
                              ("location", "street", "neighbourhood", "municipality"))
        municipality = geo.municipality_from_text(place_text, text)
        if municipality:
            lat, lon = geo.round_point(*geo.MUNICIPALITIES[municipality]["centroid"])
            loc_source = "text"

    if not items:
        return {"items": [], "method": method, "entities": entities,
                "message": "Не препознавме проблем или барање за документ. Опишете што се случило или што ви треба."}

    needs_location = any(INTENT_BY_ID[i["intent"]]["kind"] == "issue" for i in items) and municipality is None
    if needs_location:
        raise SubmitError("Каде е проблемот? Поставете пин на мапата или напишете ја населбата.")

    sub_id = db.ex("INSERT INTO submissions(citizen_id,text,lat,lon,location_source,municipality,entities,method,created_at)"
                   " VALUES(?,?,?,?,?,?,?,?,?)",
                   (citizen_id, text, lat, lon, loc_source, municipality, db.dumps(entities), method, ts))

    vecs = mc.embed([f"{i['summary']}. {text}" for i in items]) or [None] * len(items)
    results = []
    for it, vec in zip(items, vecs):
        intent = INTENT_BY_ID[it["intent"]]
        kind, category = intent["kind"], intent["category"]
        # Documents for the municipality go to the citizen's registered municipality, not the pin.
        if kind == "document":
            target_mun = citizen["municipality"]
        else:
            target_mun = municipality
        inst = institution_for(category, target_mun)
        incident_id, grouping = None, None
        if kind == "issue":
            status = "received"
            incident_id, grouping = find_incident(intent["id"], lat, lon, vec, at, precise=loc_source != "text")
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
            "summary,embedding,incident_id,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (sub_id, citizen_id, intent["id"], kind, category, intent.get("mode"), inst,
             target_mun if kind == "document" else municipality, lat, lon, it["summary"],
             db.dumps(vec) if vec else None, incident_id, status, ts, ts))
        results.append({"item_id": item_id, "intent": intent["id"], "grouped_with_existing": bool(grouping),
                        "grouping": grouping})
    return {"submission_id": sub_id, "items": results, "method": method, "entities": entities,
            "municipality": municipality, "location_source": loc_source}
