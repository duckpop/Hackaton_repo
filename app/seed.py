"""Demo data, loaded once into an empty database so both windows have something to show."""
import logging
from datetime import datetime, timedelta, timezone

import db
import pipeline

log = logging.getLogger("seed")

# (minutes ago, citizen, text, lat, lon, [(intent, summary)])
SEED = [
    (95, "c1", "Нема вода на Партизанска од утрово, цела зграда е без вода.", 42.0016, 21.4048,
     [("issue_water", "Нема вода на ул. Партизанска")]),
    (40, "c3", "Без вода сме кај Партизанска, близу до Градскиот парк.", 42.0021, 21.4062,
     [("issue_water", "Без вода кај Партизанска")]),
    (25, "c5", "И кај нас на Партизанска нема вода веќе неколку часа.", 42.0012, 21.4041,
     [("issue_water", "Нема вода на Партизанска")]),
    (70, "c6", "Немаме вода во зградата на Партизанска.", 42.0019, 21.4055,
     [("issue_water", "Немаме вода во зградата")]),
    (55, "c7", "Нема вода од утрово, Карпош, кај Партизанска.", 42.0014, 21.4052,
     [("issue_water", "Нема вода од утрово")]),
    (18, "c9", "Пак нема вода кај Партизанска, ќе има ли денес?", 42.0023, 21.4058,
     [("issue_water", "Нема вода кај Партизанска")]),
    (10, "c12", "Без вода сме веќе неколку часа, Партизанска.", 42.0017, 21.4046,
     [("issue_water", "Без вода неколку часа")]),
    (180, "c2", "Нема струја во Ново Лисиче од синоќа.", 41.9862, 21.4691,
     [("issue_electricity", "Нема струја во Ново Лисиче")]),
    (120, "c11", "И ние во Лисиче сме без струја.", 41.9858, 21.4699,
     [("issue_electricity", "Без струја во Лисиче")]),
    (300, "c3", "Голема дупка на патот кај Ректоратот, опасно за возилата.", 41.9947, 21.4297,
     [("issue_municipality", "Дупка на патот кај Ректоратот")]),
    (1500, "c5", "Уличните светла не работат на целата улица во Кисела Вода.", 41.9768, 21.4410,
     [("issue_municipality", "Не работи уличното осветлување")]),
    (45, "c8", "Слушам викање и удирање од станот до мене, се плашам дека мажот ја тепа жената.", 42.0058, 21.4418,
     [("issue_domestic_violence", "Можно семејно насилство во соседен стан")], True),
    (60, "c4", "Сакам да видам кои лични податоци ги чува општината за мене.", None, None,
     [("doc_municipality_personal_data", "Пристап до лични податоци")]),
    (35, "c1", "Купив стан и сакам сметката за струја да гласи на мое име.", None, None,
     [("doc_electricity_user_change", "Промена на корисник на броило")]),
    (20, "c2", "Ми треба потврда дека немам долг за данок на имот.", None, None,
     [("doc_municipality_property_tax", "Потврда за данок на имот")]),
]


def run():
    if db.one("SELECT COUNT(*) n FROM submissions")["n"]:
        return
    log.info("seeding demo data")
    now = datetime.now(timezone.utc)
    for minutes, cid, text, lat, lon, intents, *hidden in SEED:
        pipeline.submit(cid, text, lat, lon, "pin", created_at=now - timedelta(minutes=minutes),
                        forced=[{"intent": i, "summary": s} for i, s in intents], hidden=bool(hidden))
    # The water utility has already picked up the Partizanska outage.
    inc = db.one("SELECT id FROM incidents WHERE intent='issue_water'")
    if inc:
        ts = (now - timedelta(minutes=15)).isoformat(timespec="seconds")
        db.ex("UPDATE incidents SET status='in_progress', updated_at=? WHERE id=?", (ts, inc["id"]))
        db.ex("UPDATE items SET status='in_progress' WHERE incident_id=?", (inc["id"],))
        db.ex("INSERT INTO messages(incident_id,author_role,author_name,status,text,created_at) VALUES(?,?,?,?,?,?)",
              (inc["id"], "institution", "ЈП Водовод и канализација – Скопје", "in_progress",
               "Екипа е на терен, дефект на главниот вод. Очекувано враќање до 18 ч.", ts))
