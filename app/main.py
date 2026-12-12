"""HTTP API and the two windows: citizen (/) and institution (/institucija)."""
import logging
import os
import re
import secrets
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

import db
import geo
import models_client
import pipeline
from catalogue import (CATEGORY_LABEL, CITIZEN_BY_ID, CITIZENS, INSTITUTION_BY_ID, INSTITUTIONS,
                       INTENT_BY_ID, INTENTS)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
HERE = Path(__file__).parent
MAX_UPLOAD = 10 * 1024 * 1024
MAX_AUDIO = 8 * 1024 * 1024  # about 2 minutes of opus audio

app = FastAPI(title="Едно шалтер")
app.add_middleware(SessionMiddleware, secret_key=os.environ.get("SESSION_SECRET") or secrets.token_hex(32),
                   same_site="lax", https_only=False)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():  # browsers that ask for /favicon.ico before reading the page's <link rel="icon">
    return FileResponse(HERE / "static" / "favicon.svg", media_type="image/svg+xml")

STATUS_LABEL = {
    "received": "Примено", "in_progress": "Во тек", "resolved": "Решено",
    "sent": "Испратено", "in_review": "Во обработка", "needs_info": "Потребни се информации",
    "done": "Завршено", "rejected": "Одбиено", "instant": "Достапно веднаш",
}
ISSUE_STATUSES = {"received", "in_progress", "resolved"}
REQUEST_STATUSES = {"in_review", "needs_info", "done", "rejected"}


# ---- Session helpers ------------------------------------------------------------

def citizen(request: Request) -> dict:
    c = CITIZEN_BY_ID.get(request.session.get("citizen_id", ""))
    if not c:
        raise HTTPException(401, "Најавете се како граѓанин.")
    return c


def institution(request: Request) -> dict:
    i = INSTITUTION_BY_ID.get(request.session.get("institution_id", ""))
    if not i:
        raise HTTPException(401, "Најавете се како институција.")
    return i


# ---- Pages ----------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
def citizen_page():
    return (HERE / "static" / "citizen.html").read_text(encoding="utf-8")


@app.get("/institucija", response_class=HTMLResponse)
def institution_page():
    return (HERE / "static" / "institution.html").read_text(encoding="utf-8")


@app.get("/healthz")
def healthz():
    db.one("SELECT 1 x")
    return {"ok": True}


@app.get("/api/geo/municipalities")
def municipalities():
    return geo.GEOJSON


@app.get("/api/templates/{intent_id}", response_class=HTMLResponse)
def template(intent_id: str):
    intent = INTENT_BY_ID.get(intent_id)
    path = HERE / "templates" / f"{intent_id}.html"
    if not intent or intent.get("mode") != "general" or not path.exists():
        raise HTTPException(404, "Нема таков образец.")
    return path.read_text(encoding="utf-8")


# ---- Demo login -----------------------------------------------------------------

@app.get("/api/demo/accounts")
def accounts():
    return {"citizens": [{"id": c["id"], "name": c["name"] + (" (говорен режим)" if c.get("voice") else ""),
                          "municipality": geo.MUNICIPALITIES[c["municipality"]]["name"]} for c in CITIZENS],
            "institutions": [{"id": i["id"], "name": i["name"], "kind": i["kind"], "group": i["group"],
                              "municipalities": [i["municipality"]] if i.get("municipality") else i.get("municipalities")}
                             for i in INSTITUTIONS]}


class Login(BaseModel):
    role: str
    id: str


@app.post("/api/login")
def login(body: Login, request: Request):
    request.session.clear()
    if body.role == "citizen" and body.id in CITIZEN_BY_ID:
        request.session["citizen_id"] = body.id
    elif body.role == "institution" and body.id in INSTITUTION_BY_ID:
        request.session["institution_id"] = body.id
    else:
        raise HTTPException(400, "Непозната сметка.")
    return me(request)


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(request: Request):
    c = CITIZEN_BY_ID.get(request.session.get("citizen_id", ""))
    if c:
        return {"role": "citizen", "id": c["id"], "name": c["name"], "phone": c["phone"], "address": c["address"],
                "municipality": geo.MUNICIPALITIES[c["municipality"]]["name"], "home": c["home"],
                "voice": bool(c.get("voice"))}
    i = INSTITUTION_BY_ID.get(request.session.get("institution_id", ""))
    if i:
        return {"role": "institution", "id": i["id"], "name": i["name"], "kind": i["kind"],
                "municipalities": [i["municipality"]] if i.get("municipality") else i.get("municipalities")}
    return {"role": None}


# ---- Shared views ---------------------------------------------------------------

def _timeline(item_id: int | None, incident_id: int | None, file_base: str) -> list[dict]:
    rows = db.q("SELECT * FROM messages WHERE (item_id IS NOT NULL AND item_id=?) OR "
                "(incident_id IS NOT NULL AND incident_id=?) ORDER BY id", (item_id, incident_id))
    return [{"author": r["author_name"], "role": r["author_role"], "text": r["text"],
             "status": STATUS_LABEL.get(r["status"]) if r["status"] else None,
             "file": {"name": r["file_name"], "url": f"{file_base}/{r['id']}"} if r["file_path"] else None,
             "at": r["created_at"]} for r in rows]


def _mun_name(mid):
    return geo.MUNICIPALITIES[mid]["name"] if mid in geo.MUNICIPALITIES else None


def _text_for_institution(submission_id: int, full_text: str, summary: str) -> str:
    """A message that covers several things goes to several institutions: each sees only its own part."""
    n = db.one("SELECT COUNT(*) n FROM items WHERE submission_id=?", (submission_id,))["n"]
    return full_text if n == 1 else f"{summary} (дел од порака што се однесува и на други институции)"


# ---- Citizen API ----------------------------------------------------------------

class Submission(BaseModel):
    text: str = Field(min_length=3, max_length=2000)
    lat: float | None = None
    lon: float | None = None
    location_source: str | None = None
    hidden: bool = False


@app.post("/api/submit")
def submit(body: Submission, request: Request):
    c = citizen(request)
    src = body.location_source if body.location_source in ("pin", "browser") else "pin"
    try:
        return pipeline.submit(c["id"], body.text, body.lat, body.lon, src, hidden=body.hidden)
    except pipeline.SubmitError as e:
        raise HTTPException(422, str(e)) from e


class LocateQuery(BaseModel):
    text: str = Field(max_length=2000)
    lat: float | None = None
    lon: float | None = None


@app.post("/api/geo/locate")
def locate(body: LocateQuery, request: Request):
    """Live preview while the citizen types: the street, address or place found in the text, offline
    (no model calls). The final location after sending also uses GLiNER's place phrases."""
    c = citizen(request)
    pin = (body.lat, body.lon) if body.lat is not None and body.lon is not None else None
    try:
        loc = pipeline.resolve_location(body.text, [], pin, "pin", c)
        # Patterns found no full address: ask the address model (cached per text, ~0.5 s).
        if loc["source"] != "address" and len(body.text.split()) >= 3:
            ex = pipeline.extract_address(body.text)
            if ex and (ex.get("street") or ex.get("place") or ex.get("landmark")):
                loc = pipeline.resolve_location(body.text, [], pin, "pin", c, ex)
    except pipeline.SubmitError as e:
        raise HTTPException(422, str(e)) from e
    return {**loc, "municipality_name": geo.MUNICIPALITIES[loc["municipality"]]["name"]}


class SpeakQuery(BaseModel):
    text: str = Field(min_length=1, max_length=1500)


@app.post("/api/speak")
def speak(body: SpeakQuery, request: Request):
    """Read text aloud for the voice account (gateway TTS). 503 tells the page to use the browser's voice."""
    citizen(request)
    audio = models_client.speak(body.text)
    if not audio:
        raise HTTPException(503, "Синтезата на говор не е достапна.")
    return Response(audio, media_type="audio/mpeg")


@app.post("/api/transcribe")
async def transcribe(request: Request, file: UploadFile = File(...)):
    """Speech to text for the citizen's text box (Whisper on the VEZILKA gateway)."""
    citizen(request)
    data = await file.read(MAX_AUDIO + 1)
    if len(data) > MAX_AUDIO:
        raise HTTPException(413, "Снимката е предолга. Обидете се со пократка порака.")
    if len(data) < 1000:
        raise HTTPException(422, "Снимката е празна. Проверете го микрофонот.")
    ctype = (file.content_type or "audio/webm").split(";")[0]
    ext = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav"}.get(ctype, "webm")
    text = models_client.transcribe(data, f"speech.{ext}", ctype)
    if text is None:
        raise HTTPException(502, "Говорот не може да се препознае во моментов. Напишете ја пораката.")
    if not re.search(r"[A-Za-zЀ-ӿ]", text):  # silence or noise comes back as stray symbols
        text = ""
    return {"text": text}


@app.get("/api/my/items")
def my_items(request: Request):
    c = citizen(request)
    out = []
    for it in db.q("SELECT i.*, s.text AS text FROM items i JOIN submissions s ON s.id=i.submission_id "
                   "WHERE i.citizen_id=? AND i.hidden=0 AND i.citizen_deleted=0 ORDER BY i.id DESC", (c["id"],)):
        intent = INTENT_BY_ID[it["intent"]]
        status = it["status"]
        incident = None
        if it["incident_id"]:
            inc = db.one("SELECT * FROM incidents WHERE id=?", (it["incident_id"],))
            status = inc["status"]
            incident = {"id": inc["id"], "reports": pipeline.priority(inc)["reports"]}
        out.append({
            "id": it["id"], "submission_id": it["submission_id"], "text": it["text"], "summary": it["summary"],
            "title": intent["title"], "kind": it["kind"], "mode": it["mode"],
            "category": CATEGORY_LABEL[it["category"]], "institution": INSTITUTION_BY_ID[it["institution_id"]]["name"],
            "municipality": _mun_name(it["municipality"]), "status": status, "status_label": STATUS_LABEL[status],
            "template_url": f"/api/templates/{it['intent']}" if it["mode"] == "general" else None,
            "incident": incident, "created_at": it["created_at"],
            "timeline": _timeline(it["id"], it["incident_id"], "/api/my/files"),
        })
    return out


FINISHED = {"resolved", "done", "rejected", "instant"}


@app.delete("/api/my/items/{item_id}")
def delete_my_item(item_id: int, request: Request):
    """Remove a finished report or request from the citizen's own list (the institution keeps its record)."""
    c = citizen(request)
    it = db.one("SELECT * FROM items WHERE id=? AND citizen_id=? AND citizen_deleted=0", (item_id, c["id"]))
    if not it:
        raise HTTPException(404, "Нема таква ставка.")
    status = it["status"]
    if it["incident_id"]:
        status = db.one("SELECT status FROM incidents WHERE id=?", (it["incident_id"],))["status"]
    if status not in FINISHED:
        raise HTTPException(409, "Може да се бришат само решени или завршени ставки.")
    db.ex("UPDATE items SET citizen_deleted=1, updated_at=? WHERE id=?", (db.now(), item_id))
    return {"ok": True}


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


@app.post("/api/my/items/{item_id}/reply")
def reply(item_id: int, body: Reply, request: Request):
    c = citizen(request)
    it = db.one("SELECT * FROM items WHERE id=? AND citizen_id=?", (item_id, c["id"]))
    if not it or it["status"] != "needs_info":
        raise HTTPException(404, "Барањето не чека одговор од вас.")
    ts = db.now()
    db.ex("INSERT INTO messages(item_id,author_role,author_name,status,text,created_at) VALUES(?,?,?,?,?,?)",
          (item_id, "citizen", c["name"], "in_review", body.text, ts))
    db.ex("UPDATE items SET status='in_review', updated_at=? WHERE id=?", (ts, item_id))
    return {"ok": True}


@app.get("/api/my/files/{message_id}")
def my_file(message_id: int, request: Request):
    c = citizen(request)
    m = db.one("SELECT m.* FROM messages m JOIN items i ON i.id=m.item_id WHERE m.id=? AND i.citizen_id=?",
               (message_id, c["id"]))
    if not m or not m["file_path"]:
        raise HTTPException(404, "Нема таков документ.")
    return FileResponse(db.UPLOAD_DIR / m["file_path"], filename=m["file_name"])


# ---- Institution API --------------------------------------------------------------
# Who sees what (PLAN.md step 9):
#   water: water issues in its own service area (Skopje utility: the ten city municipalities; elsewhere
#          the municipality's ЈКП); electricity: all electricity issues (EVN, national); requests sent to them.
#   municipality: its own and water issues inside its borders (acts only on municipal ones); requests sent to it.
#   МВР: nothing (templates only).

def _visible_incidents(inst: dict) -> list[dict]:
    if inst["kind"] == "water":  # its own service area
        return db.q("SELECT * FROM incidents WHERE deleted=0 AND category='water' AND institution_id=?", (inst["id"],))
    if inst["kind"] == "electricity":
        return db.q("SELECT * FROM incidents WHERE deleted=0 AND category='electricity'")
    if inst["kind"] == "municipality":
        # Its own issues plus water (the water utility is a public enterprise of the city). Electricity
        # (EVN, a private national company) and МВР cases (domestic violence) are not shown.
        return db.q("SELECT * FROM incidents WHERE deleted=0 AND municipality=? AND category IN ('municipality','water')",
                    (inst["municipality"],))
    if inst["kind"] == "mvr":
        return db.q("SELECT * FROM incidents WHERE deleted=0 AND institution_id='mvr'")
    return []


def _can_act(inst: dict, inc: dict) -> bool:
    return inc["institution_id"] == inst["id"]


@app.get("/api/inst/incidents")
def inst_incidents(request: Request):
    inst = institution(request)
    out = []
    for inc in _visible_incidents(inst):
        act = _can_act(inst, inc)
        reports = db.q("SELECT i.id, i.citizen_id, i.created_at, i.submission_id, i.summary, i.hidden, s.text FROM items i "
                       "JOIN submissions s ON s.id=i.submission_id WHERE i.incident_id=? ORDER BY i.id", (inc["id"],))
        out.append({
            "id": inc["id"], "title": inc["title"], "type": INTENT_BY_ID[inc["intent"]]["title"],
            "category": inc["category"], "category_label": CATEGORY_LABEL[inc["category"]],
            "responsible": INSTITUTION_BY_ID[inc["institution_id"]]["name"], "can_act": act,
            "municipality": _mun_name(inc["municipality"]), "lat": inc["lat"], "lon": inc["lon"],
            "status": inc["status"], "status_label": STATUS_LABEL[inc["status"]],
            "priority": pipeline.priority(inc), "created_at": inc["created_at"], "last_report_at": inc["last_report_at"],
            # Reporter names only for the institution responsible for the issue.
            "reports": [{"text": _text_for_institution(r["submission_id"], r["text"], r["summary"]), "at": r["created_at"],
                         "by": CITIZEN_BY_ID[r["citizen_id"]]["name"] if act else "Скриено",
                         "phone": CITIZEN_BY_ID[r["citizen_id"]]["phone"] if act else None,
                         "hidden": bool(r["hidden"])} for r in reports],
            "sensitive": bool(INTENT_BY_ID[inc["intent"]].get("sensitive")),
            "timeline": _timeline(None, inc["id"], "/api/inst/files"),
        })
    order = {"received": 0, "in_progress": 1, "resolved": 2}
    out.sort(key=lambda x: (not x["can_act"], order[x["status"]], -x["priority"]["score"]))
    return out


@app.delete("/api/inst/incidents/{incident_id}")
def delete_incident(incident_id: int, request: Request):
    """The responsible institution removes a resolved problem from its window. Citizens keep it in their lists."""
    inst = institution(request)
    inc = db.one("SELECT * FROM incidents WHERE id=? AND deleted=0", (incident_id,))
    if not inc or not _can_act(inst, inc):
        raise HTTPException(404, "Нема таков проблем во вашата надлежност.")
    if inc["status"] != "resolved":
        raise HTTPException(409, "Може да се бришат само решени проблеми.")
    db.ex("UPDATE incidents SET deleted=1, updated_at=? WHERE id=?", (db.now(), incident_id))
    return {"ok": True}


@app.delete("/api/inst/requests/{item_id}")
def delete_request(item_id: int, request: Request):
    """Remove a finished (done or rejected) document request from the institution's inbox."""
    inst = institution(request)
    it = db.one("SELECT * FROM items WHERE id=? AND institution_id=? AND kind='document' AND inst_deleted=0",
                (item_id, inst["id"]))
    if not it:
        raise HTTPException(404, "Нема такво барање.")
    if it["status"] not in ("done", "rejected"):
        raise HTTPException(409, "Може да се бришат само завршени или одбиени барања.")
    db.ex("UPDATE items SET inst_deleted=1, updated_at=? WHERE id=?", (db.now(), item_id))
    return {"ok": True}


class IncidentUpdate(BaseModel):
    status: str
    text: str | None = Field(default=None, max_length=2000)


@app.post("/api/inst/incidents/{incident_id}/status")
def inst_incident_status(incident_id: int, body: IncidentUpdate, request: Request):
    inst = institution(request)
    inc = db.one("SELECT * FROM incidents WHERE id=?", (incident_id,))
    if not inc or inc not in _visible_incidents(inst):
        raise HTTPException(404, "Нема таков проблем.")
    if not _can_act(inst, inc):
        raise HTTPException(403, "Може само да го прегледувате овој проблем; надлежна е друга институција.")
    if body.status not in ISSUE_STATUSES:
        raise HTTPException(400, "Непознат статус.")
    ts = db.now()
    db.ex("UPDATE incidents SET status=?, updated_at=? WHERE id=?", (body.status, ts, incident_id))
    db.ex("UPDATE items SET status=?, updated_at=? WHERE incident_id=?", (body.status, ts, incident_id))
    db.ex("INSERT INTO messages(incident_id,author_role,author_name,status,text,created_at) VALUES(?,?,?,?,?,?)",
          (incident_id, "institution", inst["name"], body.status, (body.text or "").strip() or None, ts))
    return {"ok": True}


@app.get("/api/inst/requests")
def inst_requests(request: Request):
    inst = institution(request)
    out = []
    for it in db.q("SELECT i.*, s.text AS text FROM items i JOIN submissions s ON s.id=i.submission_id "
                   "WHERE i.institution_id=? AND i.kind='document' AND i.mode='personal' AND i.inst_deleted=0 ORDER BY i.id DESC",
                   (inst["id"],)):
        c = CITIZEN_BY_ID[it["citizen_id"]]
        out.append({"id": it["id"], "title": INTENT_BY_ID[it["intent"]]["title"], "summary": it["summary"],
                    "text": _text_for_institution(it["submission_id"], it["text"], it["summary"]), "citizen": c["name"], "citizen_municipality": _mun_name(c["municipality"]),
                    "citizen_phone": c["phone"], "citizen_address": c["address"],
                    "municipality": _mun_name(it["municipality"]),
                    "status": it["status"], "status_label": STATUS_LABEL[it["status"]], "created_at": it["created_at"],
                    "timeline": _timeline(it["id"], None, "/api/inst/files")})
    order = {"sent": 0, "in_review": 1, "needs_info": 2, "done": 3, "rejected": 4}
    out.sort(key=lambda x: order[x["status"]])
    return out


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w.\- ]", "_", Path(name or "dokument").name)[:100]
    return name or "dokument"


@app.post("/api/inst/requests/{item_id}/status")
async def inst_request_status(item_id: int, request: Request, status: str = Form(...),
                              text: str = Form(""), file: UploadFile | None = File(None)):
    inst = institution(request)
    it = db.one("SELECT * FROM items WHERE id=? AND institution_id=? AND kind='document' AND mode='personal'",
                (item_id, inst["id"]))
    if not it:
        raise HTTPException(404, "Нема такво барање.")
    if status not in REQUEST_STATUSES:
        raise HTTPException(400, "Непознат статус.")
    if status in ("needs_info", "rejected") and not text.strip():
        raise HTTPException(400, "Напишете порака до граѓанинот.")
    stored, fname = None, None
    if file is not None and file.filename:
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "Документот е поголем од 10 MB.")
        fname = _safe_name(file.filename)
        stored = f"{uuid.uuid4().hex}_{fname}"
        (db.UPLOAD_DIR / stored).write_bytes(data)
    if status == "done" and not stored:
        raise HTTPException(400, "Прикачете го документот за да го завршите барањето.")
    ts = db.now()
    db.ex("UPDATE items SET status=?, updated_at=? WHERE id=?", (status, ts, item_id))
    db.ex("INSERT INTO messages(item_id,author_role,author_name,status,text,file_name,file_path,created_at)"
          " VALUES(?,?,?,?,?,?,?,?)", (item_id, "institution", inst["name"], status, text.strip() or None, fname, stored, ts))
    return {"ok": True}


@app.get("/api/inst/files/{message_id}")
def inst_file(message_id: int, request: Request):
    inst = institution(request)
    m = db.one("SELECT m.* FROM messages m JOIN items i ON i.id=m.item_id WHERE m.id=? AND i.institution_id=?",
               (message_id, inst["id"]))
    if not m or not m["file_path"]:
        raise HTTPException(404, "Нема таков документ.")
    return FileResponse(db.UPLOAD_DIR / m["file_path"], filename=m["file_name"])


@app.get("/api/catalogue")
def catalogue():
    return [{"id": i["id"], "title": i["title"], "kind": i["kind"], "category": CATEGORY_LABEL[i["category"]],
             "mode": i.get("mode")} for i in INTENTS]


@app.exception_handler(HTTPException)
def http_error(_: Request, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)


@app.on_event("startup")
def startup():
    import seed
    seed.run()
    pipeline.intent_prototypes()  # warm up, so the first citizen does not wait for it
