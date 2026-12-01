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

# ТО: замена масла на 60000, текущий пробег 62000 -> ok, осталось 13000
db.add_maintenance(UID, "2026-11-01", 60000, "oil", "", 4500)
due = logic.compute_due(db.list_maintenance(UID), 62000, today=__import__("datetime").date(2026, 12, 1))
oil = next(d for d in due if d["item"]["id"] == "oil")
check("oil status ok, 13000 left", oil["status"] == "ok" and oil["km_left"] == 13000)
unknown = next(d for d in due if d["item"]["id"] == "timing")
check("timing unknown (no records)", unknown["status"] == "unknown")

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

# Карточки
check("engine card has parts", "Mann" in logic.engine_card("CWVA"))
check("gearbox card", "Aisin" in logic.gearbox_card("09G"))

# Компиляция bot.py (синтаксис + импорты без запуска сети)
import py_compile
py_compile.compile("bot.py", doraise=True)
check("bot.py compiles", True)

print("\n" + ("ALL OK" if ok else "ERRORS FOUND"))
sys.exit(0 if ok else 1)
