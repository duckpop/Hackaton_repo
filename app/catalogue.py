"""Institutions, citizens and the catalogue of what a message can be about (demo data)."""

# ---- Institutions -----------------------------------------------------------
# kind: water | electricity | municipality | mvr
INSTITUTIONS = [
    {"id": "water-skopje", "kind": "water", "name": "ЈП Водовод и канализација – Скопје",
     "serves": "all"},
    {"id": "electricity", "kind": "electricity", "name": "Електродистрибуција (ЕВН)",
     "serves": "all"},
    {"id": "mvr", "kind": "mvr", "name": "Министерство за внатрешни работи (МВР)", "serves": "none"},
]
MUNICIPALITY_NAMES = {
    "aerodrom": "Аеродром", "butel": "Бутел", "gazi-baba": "Гази Баба", "gjorche-petrov": "Ѓорче Петров",
    "karposh": "Карпош", "kisela-voda": "Кисела Вода", "saraj": "Сарај", "centar": "Центар",
    "chair": "Чаир", "shuto-orizari": "Шуто Оризари",
}
for mid, name in MUNICIPALITY_NAMES.items():
    INSTITUTIONS.append({"id": f"mun-{mid}", "kind": "municipality", "name": f"Општина {name}",
                         "municipality": mid})
INSTITUTION_BY_ID = {i["id"]: i for i in INSTITUTIONS}

CATEGORY_LABEL = {"water": "Вода", "electricity": "Струја", "municipality": "Општина", "mvr": "МВР"}

# ---- Demo citizens (fictional people) ------------------------------------------
CITIZENS = [
    {"id": "c1", "name": "Ана Петровска", "municipality": "karposh"},
    {"id": "c2", "name": "Марко Стојанов", "municipality": "aerodrom"},
    {"id": "c3", "name": "Елена Николовска", "municipality": "centar"},
    {"id": "c4", "name": "Бесим Алиу", "municipality": "chair"},
    {"id": "c5", "name": "Ивана Трајковска", "municipality": "kisela-voda"},
]
CITIZEN_BY_ID = {c["id"]: c for c in CITIZENS}

# ---- Intents ------------------------------------------------------------------
# kind: issue | document.  mode (documents): general = instant template, personal = sent to an inbox.
# severity (issues): 1 low … 3 high, used as the base of the priority score.
# examples: phrasings used to build the embedding prototype of the intent.
INTENTS = [
    {"id": "issue_water", "kind": "issue", "category": "water", "severity": 3,
     "title": "Проблем со вода или канализација",
     "examples": [
         "Нема вода од утрово", "Немаме вода во зградата", "Пукната цевка, тече вода по улицата",
         "Од чешмата тече матна и валкана вода", "Многу слаб притисок на водата",
         "Се излева канализација на улица", "Затнат шахт и смрди", "nema voda vo celata ulica",
     ]},
    {"id": "issue_electricity", "kind": "issue", "category": "electricity", "severity": 3,
     "title": "Проблем со струја",
     "examples": [
         "Нема струја веќе три часа", "Целата населба е без струја", "Паднат кабел на тротоарот",
         "Оштетен електричен столб", "Скокови во напонот, ни изгореа апарати",
         "Искри од трафостаницата", "nema struja od vcera",
     ]},
    {"id": "issue_municipality", "kind": "issue", "category": "municipality", "severity": 1,
     "title": "Комунален проблем (улици, осветлување, отпад)",
     "examples": [
         "Голема дупка на патот", "Уличното осветлување не работи", "Ѓубрето не е собрано цела недела",
         "Дива депонија покрај реката", "Паднато дрво го блокира патот", "Оштетен тротоар",
         "Скршени клупи и лулашки во паркот", "dupka na patot kaj skolata",
     ]},
    {"id": "doc_water_connection", "kind": "document", "category": "water", "mode": "personal",
     "title": "Барање за приклучок на водовод и канализација",
     "examples": [
         "Сакам да приклучам нова куќа на водоводната мрежа", "Барам приклучок за вода за новиот објект",
         "Како да добијам приклучок на канализација", "Треба ни водомер за нов стан",
     ]},
    {"id": "doc_water_user_change", "kind": "document", "category": "water", "mode": "personal",
     "title": "Промена на корисник на водомер",
     "examples": [
         "Сакам сметката за вода да гласи на мое име", "Купив стан, да се префрли водата на мене",
         "Промена на сопственик на водомерот", "Се селам и треба да ја пренесам водата на мое име",
     ]},
    {"id": "doc_electricity_connection", "kind": "document", "category": "electricity", "mode": "personal",
     "title": "Барање за приклучок на електродистрибутивна мрежа",
     "examples": [
         "Сакам да приклучам нова куќа на струја", "Барам ново броило за струја",
         "Приклучок на електрична мрежа за викендица", "Треба приклучок за струја за деловен простор",
     ]},
    {"id": "doc_electricity_user_change", "kind": "document", "category": "electricity", "mode": "personal",
     "title": "Промена на корисник на броило",
     "examples": [
         "Сакам сметката за струја да гласи на мое име", "Купив стан, да се префрли струјата на мене",
         "Промена на корисник на електрично броило", "Се селам и треба да ја пренесам струјата на мое име",
     ]},
    {"id": "doc_municipality_personal_data", "kind": "document", "category": "municipality", "mode": "personal",
     "title": "Барање за пристап до лични податоци",
     "examples": [
         "Кои мои лични податоци ги чува општината", "Барам увид во моите лични податоци",
         "Сакам копија од податоците што општината ги има за мене",
     ]},
    {"id": "doc_municipality_property_tax", "kind": "document", "category": "municipality", "mode": "personal",
     "title": "Потврда за данок на имот",
     "examples": [
         "Ми треба потврда дека немам долг за данок на имот", "Решение за данок на имот за мојот стан",
         "Уверение за платен данок на имот",
     ]},
    {"id": "doc_mvr_id_card", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Лична карта – барање и упатство",
     "examples": [
         "Ми истече личната карта", "Изгубив лична карта", "Како да извадам нова лична карта",
     ]},
    {"id": "doc_mvr_passport", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Пасош – барање и упатство",
     "examples": ["Треба да извадам пасош", "Ми истекува пасошот", "Пасош за дете"]},
    {"id": "doc_mvr_driving_licence", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Возачка дозвола – барање и упатство",
     "examples": ["Ми истече возачката дозвола", "Замена на возачка дозвола", "Изгубив возачка"]},
    {"id": "doc_mvr_address_change", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Пријава на промена на адреса на живеење",
     "examples": [
         "Се преселив и треба да ја сменам адресата", "Пријава на ново живеалиште",
         "Промена на адреса во личната карта по селење",
     ]},
]
INTENT_BY_ID = {i["id"]: i for i in INTENTS}
