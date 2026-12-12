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
    # Fictional people and demo phone numbers. "home" is the registered address, used as the last
    # location fallback (text first, then the map pin, then the account address).
    {"id": "c1", "name": "Ана Петровска", "municipality": "karposh", "phone": "+389 70 000 101",
     "address": "бул. Партизански одреди 70", "home": (42.0016, 21.4048)},
    {"id": "c2", "name": "Марко Стојанов", "municipality": "aerodrom", "phone": "+389 70 000 102",
     "address": "бул. Јане Сандански 40", "home": (41.9862, 21.4691)},
    {"id": "c3", "name": "Елена Николовска", "municipality": "centar", "phone": "+389 70 000 103",
     "address": "ул. Македонија 12", "home": (41.9960, 21.4300)},
    {"id": "c4", "name": "Бесим Алиу", "municipality": "chair", "phone": "+389 70 000 104",
     "address": "ул. Цветан Димов 25", "home": (42.0040, 21.4400)},
    {"id": "c5", "name": "Ивана Трајковска", "municipality": "kisela-voda", "phone": "+389 70 000 105",
     "address": "ул. Првомајска 15", "home": (41.9768, 21.4410)},
    {"id": "c6", "name": "Горан Илиевски", "municipality": "karposh", "phone": "+389 70 000 106",
     "address": "бул. Партизански одреди 102", "home": (42.0040, 21.3950)},
    {"id": "c7", "name": "Сара Димова", "municipality": "karposh", "phone": "+389 70 000 107",
     "address": "ул. Орце Николов 50", "home": (41.9995, 21.4000)},
    {"id": "c8", "name": "Арбен Рами", "municipality": "chair", "phone": "+389 70 000 108",
     "address": "ул. Цветан Димов 60", "home": (42.0060, 21.4420)},
    {"id": "c9", "name": "Мила Костовска", "municipality": "centar", "phone": "+389 70 000 109",
     "address": "ул. Даме Груев 7", "home": (41.9940, 21.4290)},
    {"id": "c10", "name": "Филип Ристовски", "municipality": "gazi-baba", "phone": "+389 70 000 110",
     "address": "бул. Александар Македонски 25", "home": (42.0100, 21.4700)},
    {"id": "c11", "name": "Јована Савевска", "municipality": "aerodrom", "phone": "+389 70 000 111",
     "address": "ул. Васил Ѓоргов 18", "home": (41.9858, 21.4699)},
    {"id": "c12", "name": "Дарко Спасов", "municipality": "butel", "phone": "+389 70 000 112",
     "address": "ул. Радишанска 12", "home": (42.0350, 21.4450)},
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
         "Пукна водовод и тече вода", "Нема топла ни ладна вода", "Цела улица е без вода", "Водата од чешмата смрди", "Тече вода од шахтот на улицата",
         "Нема вода од утрово", "Немаме вода во зградата", "Пукната цевка, тече вода по улицата",
         "Од чешмата тече матна и валкана вода", "Многу слаб притисок на водата",
         "Се излева канализација на улица", "Затнат шахт и смрди", "nema voda vo celata ulica",
     ]},
    {"id": "issue_electricity", "kind": "issue", "category": "electricity", "severity": 3,
     "title": "Проблем со струја",
     "examples": [
         "Струјата постојано ни се исклучува", "Без струја сме цела зграда", "Изгоре трафото", "Висат жици од столбот", "Нема електрична енергија во населбата",
         "Нема струја веќе три часа", "Целата населба е без струја", "Паднат кабел на тротоарот",
         "Оштетен електричен столб", "Скокови во напонот, ни изгореа апарати",
         "Искри од трафостаницата", "nema struja od vcera",
     ]},
    {"id": "issue_municipality", "kind": "issue", "category": "municipality", "severity": 1,
     "title": "Комунален проблем (улици, осветлување, отпад)",
     "examples": [
         "Има огромна дупка на улицата", "Дупки по патот, опасно за возилата", "Не светат уличните светилки", "Контејнерите се преполни со ѓубре", "Скршен семафор на раскрсницата", "Паднато дрво на тротоарот",
         "Голема дупка на патот", "Уличното осветлување не работи", "Ѓубрето не е собрано цела недела",
         "Дива депонија покрај реката", "Паднато дрво го блокира патот", "Оштетен тротоар",
         "Скршени клупи и лулашки во паркот", "dupka na patot kaj skolata",
     ]},
    # Sensitive: goes only to МВР, is never grouped with other reports, and is always urgent.
    {"id": "issue_domestic_violence", "kind": "issue", "category": "mvr", "severity": 3, "sensitive": True,
     "title": "Семејно насилство",
     "examples": [
         "Сопругот ме тепа", "Мојот партнер ме малтретира и ми се заканува", "Слушам како соседот ја тепа жената",
         "Семејно насилство во станот до мене", "Таткото ги удира децата", "Се плашам од мојот маж, ме удира",
         "Насилство во семејството", "Мајка ми ја малтретира баба ми",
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
         "Префрлање на сметката за вода на ново име",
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
         "Префрлање на сметката за струја на ново име", "Струјата да гласи на мое име",
         "Сакам сметката за струја да гласи на мое име", "Купив стан, да се префрли струјата на мене",
         "Промена на корисник на електрично броило", "Се селам и треба да ја пренесам струјата на мое име",
     ]},
    {"id": "doc_municipality_personal_data", "kind": "document", "category": "municipality", "mode": "personal",
     "title": "Барање за пристап до лични податоци",
     "examples": [
         "Барам податоци за мене од општината", "Кои информации има општината за мене",
         "Кои мои лични податоци ги чува општината", "Барам увид во моите лични податоци",
         "Сакам копија од податоците што општината ги има за мене",
     ]},
    {"id": "doc_municipality_property_tax", "kind": "document", "category": "municipality", "mode": "personal",
     "title": "Потврда за данок на имот",
     "examples": [
         "Колку ми е данокот на имот", "Потврда за данок на имот за банка",
         "Ми треба потврда дека немам долг за данок на имот", "Решение за данок на имот за мојот стан",
         "Уверение за платен данок на имот",
     ]},
    {"id": "doc_mvr_id_card", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Лична карта – барање и упатство",
     "examples": [
         "Треба да извадам нова лична карта", "Личната карта ми е оштетена", "Ми ја украдоа личната карта",
         "Ми истече личната карта", "Изгубив лична карта", "Како да извадам нова лична карта",
     ]},
    {"id": "doc_mvr_passport", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Пасош – барање и упатство",
     "examples": [
         "Сакам нов пасош", "Изгубив пасош", "Како се вади пасош","Треба да извадам пасош", "Ми истекува пасошот", "Пасош за дете"]},
    {"id": "doc_mvr_driving_licence", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Возачка дозвола – барање и упатство",
     "examples": [
         "Треба да ја сменам возачката", "Возачката дозвола ми е истечена","Ми истече возачката дозвола", "Замена на возачка дозвола", "Изгубив возачка"]},
    {"id": "doc_mvr_address_change", "kind": "document", "category": "mvr", "mode": "general",
     "title": "Пријава на промена на адреса на живеење",
     "examples": [
         "Треба да ја сменам адресата на живеење", "Сменив адреса, каде да ја пријавам",
         "Се преселив и треба да ја сменам адресата", "Пријава на ново живеалиште",
         "Промена на адреса во личната карта по селење",
     ]},
]
INTENT_BY_ID = {i["id"]: i for i in INTENTS}

# Messages that are neither an issue nor a document request. Used only by the embedding classifier,
# so that small talk lands here instead of on the nearest real intent.
NONE_EXAMPLES = [
    "Здраво, како сте?", "Добар ден", "Фала многу", "Ок, благодарам", "Тест порака", "Кое време е сега?",
    "Што има ново?", "zdravo", "Кој ќе победи на изборите?", "Каде има добра пица?",
]
