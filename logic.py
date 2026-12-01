"""Логика расчётов: статусы ТО, средний расход, форматирование, поиск по базе."""
from datetime import date, datetime

import kb

SOON_KM = 1500
SOON_DAYS = 30


def _add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y = d.year + m // 12
    m = m % 12 + 1
    day = min(d.day, [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28,
                      31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
    return date(y, m, day)


def compute_due(records: list[dict], mileage: int, today: date | None = None,
                profile: dict | None = None) -> list[dict]:
    """Статусы по регламенту: overdue / soon / ok / unknown.
    Если передан profile, пункты, привязанные к другой КПП/двигателю, отфильтровываются."""
    today = today or date.today()
    result = []
    for item in kb.SCHEDULE:
        if profile is not None:
            gbs = item.get("gearboxes")
            if gbs is not None and profile.get("gearbox") not in gbs:
                continue
            ens = item.get("engines")
            if ens is not None and profile.get("engine") not in ens:
                continue
        last = None
        for r in records:
            if r["type_id"] == item["id"]:
                if last is None or (r["mileage"], r["date"]) > (last["mileage"], last["date"]):
                    last = r
        km_left = days_left = None
        status = "unknown"
        if last:
            parts = []
            if item["km"]:
                km_left = item["km"] - (mileage - last["mileage"])
                parts.append("overdue" if km_left <= 0 else "soon" if km_left <= SOON_KM else "ok")
            if item["months"]:
                due_at = _add_months(datetime.fromisoformat(last["date"]).date(), item["months"])
                days_left = (due_at - today).days
                parts.append("overdue" if days_left <= 0 else "soon" if days_left <= SOON_DAYS else "ok")
            rank = {"overdue": 3, "soon": 2, "ok": 1}
            status = max(parts, key=lambda s: rank[s])
        result.append({"item": item, "status": status, "km_left": km_left, "days_left": days_left, "last": last})
    return result


def average_consumption(fuel: list[dict]) -> float | None:
    """Средний расход от полного бака до полного бака, л/100 км."""
    last_full = None
    liters_since = total_liters = total_km = 0.0
    for r in sorted(fuel, key=lambda x: x["mileage"]):
        if last_full is None:
            if r["full_tank"]:
                last_full = r
            continue
        liters_since += r["liters"]
        if r["full_tank"]:
            km = r["mileage"] - last_full["mileage"]
            if km > 0:
                total_km += km
                total_liters += liters_since
            last_full = r
            liters_since = 0.0
    if total_km <= 0 or total_liters <= 0:
        return None
    return total_liters / total_km * 100


def fmt_km(n: int | float) -> str:
    return f"{int(n):,} км".replace(",", " ")


def fmt_rub(n: float) -> str:
    return f"{int(round(n)):,} ₽".replace(",", " ")


# ── Боли и решения: статусы по пробегу ───────────────────────

def pain_status(pain: dict, mileage: int) -> tuple[str, int | None]:
    """('always', None) | ('soon', km_left) | ('risk', None) | ('early', km_left)."""
    check = pain.get("km_check")
    if check is None:
        return "always", None
    warn = pain.get("km_warn", 15000)
    if mileage >= check:
        return "risk", None
    if mileage >= check - warn:
        return "soon", check - mileage
    return "early", check - mileage


def pain_applies(pain: dict, profile: dict | None) -> bool:
    if not profile:
        return True
    if pain["engines"] is not None and profile.get("engine") not in pain["engines"]:
        return False
    if pain["gearboxes"] is not None and profile.get("gearbox") not in pain["gearboxes"]:
        return False
    return True


def attention_items(profile: dict) -> list[dict]:
    """Рекомендации по пробегу: только статусы always/soon/risk, отсортированы по важности."""
    mileage = profile["mileage"]
    rank = {"risk": 0, "soon": 1, "always": 2}
    items = []
    for pain in kb.PAINS:
        if not pain_applies(pain, profile):
            continue
        status, km_left = pain_status(pain, mileage)
        if status == "early":
            continue
        items.append({"pain": pain, "status": status, "km_left": km_left})
    items.sort(key=lambda x: rank[x["status"]])
    return items


PAIN_ICON = {"risk": "🔴", "soon": "🟡", "always": "💡"}


def pain_card(pain: dict) -> str:
    solutions = "\n".join(f"{i}. {s}" for i, s in enumerate(pain["solutions"], 1))
    check = pain.get("km_check")
    threshold = f"\nПорог внимания: {fmt_km(check)}" if check else "\nАктуально на любом пробеге"
    return f"🩺 <b>{pain['name']}</b>{threshold}\n\n{pain['problem']}\n\n<b>Что делать:</b>\n{solutions}"


# ── Поиск по базе знаний ─────────────────────────────────────

def _score(query: str, haystacks: list[str]) -> int:
    q = query.lower().replace(" ", "").replace("/", "").replace("-", "")
    score = 0
    for h in haystacks:
        hh = h.lower().replace(" ", "").replace("/", "").replace("-", "")
        if q and q in hh:
            score += 10
        else:
            for word in query.lower().split():
                if len(word) >= 3 and word in hh:
                    score += 2
    return score


def search_kb(query: str) -> list[tuple[str, str]]:
    """Возвращает [(заголовок, текст ответа)] — до 3 лучших совпадений."""
    hits: list[tuple[int, str, str]] = []

    for code, e in kb.ENGINES.items():
        hay = [code, e["name"], e["family"], e["oil_spec"], e["oil_viscosity"]]
        hay += [t for t, _ in e["issues"]]
        for p in e["parts"]:
            hay += [p["name"], p["oem"]] + [f"{b} {n}" for b, n, _ in p["analogs"]]
        s = _score(query, hay)
        if s:
            hits.append((s, f"Двигатель {code}", engine_card(code)))

    for code, g in kb.GEARBOXES.items():
        s = _score(query, [code, g["name"], g["fluid"], g["fluid_oem"]])
        if s:
            hits.append((s, f"Коробка {code}", gearbox_card(code)))

    for p in kb.COMMON_PARTS:
        s = _score(query, [p["name"], p["oem"]] + [f"{b} {n}" for b, n, _ in p["analogs"]])
        if s:
            hits.append((s, p["name"], part_card(p)))

    for item in kb.SCHEDULE:
        s = _score(query, [item["name"], item["note"]])
        if s:
            hits.append((s, item["name"],
                         f"🔧 <b>{item['name']}</b>\nИнтервал: {item['km'] and fmt_km(item['km']) or '—'}"
                         f"{' / ' + str(item['months']) + ' мес.' if item['months'] else ''}\n{item['note']}"))

    for pain in kb.PAINS:
        s = _score(query, [pain["name"], pain["symptoms"], pain["problem"]])
        if s:
            hits.append((s + 2, pain["name"], pain_card(pain)))  # симптомы приоритетнее

    hits.sort(key=lambda x: -x[0])
    return [(t, txt) for _, t, txt in hits[:3]]


# ── Карточки базы знаний ─────────────────────────────────────

def _analogs_text(analogs: list[tuple[str, str, str]]) -> str:
    icons = {"оптимум": "🟢", "бюджет": "⚪", "премиум": "🟡"}
    return "\n".join(f"  {icons.get(tag, '•')} {brand} {num} — {tag}" for brand, num, tag in analogs)


def part_card(p: dict) -> str:
    return (f"🔩 <b>{p['name']}</b>\nОригинал: <code>{p['oem']}</code>\nИнтервал: {p['interval']}\n\n"
            f"Аналоги (цена/качество):\n{_analogs_text(p['analogs'])}")


def engine_card(code: str) -> str:
    e = kb.ENGINES[code]
    parts = "\n\n".join(part_card(p) for p in e["parts"])
    issues = "\n".join(f"⚠️ <b>{t}</b> — {x}" for t, x in e["issues"])
    return (
        f"🚗 <b>{code} {e['name']}</b> ({e['family']}, {e['years']})\n"
        f"Мощность: {e['power']}\nМомент: {e['torque']}\nГРМ: {e['timing']}\nТопливо: {e['fuel']}\n\n"
        f"🛢 <b>Масло:</b> {e['oil_spec']}, {e['oil_viscosity']}, {e['oil_volume']}\n\n"
        f"{parts}\n\n{issues}"
    )


def gearbox_card(code: str) -> str:
    g = kb.GEARBOXES[code]
    notes = "\n".join(f"• {n}" for n in g["notes"])
    return (
        f"⚙️ <b>{g['name']}</b> ({g['kind']}, {g['years']})\n"
        f"Жидкость: {g['fluid']}\nАртикул: <code>{g['fluid_oem']}</code>\n"
        f"Объём: {g['volume']}\nИнтервал: {g['interval']}\n\n{notes}"
    )
