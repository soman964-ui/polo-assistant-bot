"""Smoke-тест бота без Telegram: БД, расчёты, поиск по базе."""
import os
import sys
import tempfile

# Подменяем БД на временную
tmp = tempfile.mkdtemp()
os.chdir(os.path.dirname(os.path.abspath(__file__)))

import db
db.DB_PATH = os.path.join(tmp, "test.db")
db.init()

import logic

UID = 12345
ok = True

def check(name, cond):
    global ok
    print(("PASS" if cond else "FAIL"), name)
    if not cond:
        ok = False

# Профиль
db.save_profile(UID, engine="CWVA", gearbox="09G", year=2016, mileage=60000)
p = db.get_profile(UID)
check("profile saved", p["engine"] == "CWVA" and p["mileage"] == 60000)

# ТО: замена масла на 60000, текущий пробег 62000 -> ok, осталось 5500
db.add_maintenance(UID, "2026-11-01", 60000, "oil", "", 4500)
due = logic.compute_due(db.list_maintenance(UID), 62000, today=__import__("datetime").date(2026, 12, 1))
oil = next(d for d in due if d["item"]["id"] == "oil")
check("oil status ok, 5500 left", oil["status"] == "ok" and oil["km_left"] == 5500)
unknown = next(d for d in due if d["item"]["id"] == "timing")
check("timing unknown (no records)", unknown["status"] == "unknown")

# Фильтрация регламента по КПП профиля
prof_cwva_09g = db.get_profile(UID)
due_p = logic.compute_due(db.list_maintenance(UID), 62000, profile=prof_cwva_09g)
check("due: atf kept for 09G", any(d["item"]["id"] == "atf" for d in due_p))
check("due: dsg hidden for 09G", not any(d["item"]["id"] == "dsg" for d in due_p))
prof_mech = {"engine": "CWVB", "gearbox": "MQ200-5", "mileage": 62000}
due_m = logic.compute_due(db.list_maintenance(UID), 62000, profile=prof_mech)
check("due: atf+dsg hidden for МКПП", not any(d["item"]["id"] in ("atf", "dsg") for d in due_m))
check("due: mtf shown for МКПП", any(d["item"]["id"] == "mtf" for d in due_m))
check("due: mtf hidden for 09G", not any(d["item"]["id"] == "mtf" for d in due_p))

# Авто-поднятие пробега
check("mileage bumped to 60000+", db.get_profile(UID)["mileage"] == 60000)

# Топливо: две полные заправки -> расход 8.0
db.add_fuel(UID, "2026-11-20", 59800, 43.2, 57.9, True)
db.add_fuel(UID, "2026-11-30", 60320, 41.5, 58.4, True)
avg = logic.average_consumption(db.list_fuel(UID))
check("avg consumption ~8.0", avg is not None and abs(avg - 7.98) < 0.1)
db.add_fuel(UID, "2026-12-01", 61000, 10.0, 58.4, True)
check("profile mileage bumped to 61000", db.get_profile(UID)["mileage"] == 61000)

# Расходы
db.add_expense(UID, "2026-11-28", "insurance", "ОСАГО", 8500)
exps = db.list_expenses(UID)
check("expense saved", len(exps) == 1 and exps[0]["amount"] == 8500)

# Поиск по базе
hits = logic.search_kb("04E115561H аналог")
check("search by part number", len(hits) > 0 and "Mann" in hits[0][1])
hits = logic.search_kb("какое масло в cwva")
check("search by engine oil", any("CWVA" in t for t, _ in hits))
hits = logic.search_kb("тормозная жидкость")
check("search schedule item", len(hits) > 0)
hits = logic.search_kb("абракадабра xyz")
check("search no results", len(hits) == 0)
hits = logic.search_kb("стучит на холодную")
check("search pain by symptom", any("CFN" in t or "поршн" in t for t, _ in hits))
hits = logic.search_kb("толкается автомат толчки")
check("search 09G pain", any("09G" in t for t, _ in hits))

# Боли и рекомендации по пробегу
# Профиль CWVA + 09G, пробег 61000 -> масложор always, помпа soon(60000-61000=-1000? нет: soon от 45000..60000 => risk), 09G risk
att = logic.attention_items(db.get_profile(UID))
names = [a["pain"]["name"] for a in att]
check("attention: масложор CWVA always", any("Масложор" in n for n in names))
check("attention: помпа 60k risk", any(a["pain"]["id"] == "cwv-pump" and a["status"] == "risk" for a in att))
check("attention: 09G risk", any(a["pain"]["id"] == "09g-heat" and a["status"] == "risk" for a in att))
check("attention: DQ200 not for 09G profile", not any(a["pain"]["id"] == "dq200-clutch" for a in att))
check("attention: CFN pains not for CWVA", not any(a["pain"]["id"] == "cfn-knock" for a in att))
# Низкий пробег: рейка soon с 20 ткм, помпа early
db.save_profile(UID, mileage=22000)
att2 = logic.attention_items(db.get_profile(UID))
check("attention: рейка soon at 22k", any(a["pain"]["id"] == "steering-rack" and a["status"] == "soon" for a in att2))
check("attention: помпа early at 22k", not any(a["pain"]["id"] == "cwv-pump" for a in att2))
card = logic.pain_card(next(x for x in logic.kb.PAINS if x["id"] == "steering-rack"))
check("pain card has solutions", "6RU423057" in card and "Что делать" in card)
db.save_profile(UID, mileage=61000)

# Карточки
check("engine card has parts", "Mann" in logic.engine_card("CWVA"))
check("gearbox card", "Aisin" in logic.gearbox_card("09G"))

# Компиляция bot.py (синтаксис + импорты без запуска сети)
import py_compile
py_compile.compile("bot.py", doraise=True)
check("bot.py compiles", True)

print("\n" + ("ALL OK" if ok else "ERRORS FOUND"))
sys.exit(0 if ok else 1)
