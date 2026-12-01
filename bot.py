"""Polo Assistant Bot — Telegram-бот для владельцев VW Polo Sedan / Liftback.

Запуск:
    pip install -r requirements.txt
    # положите токен в файл token.txt рядом с bot.py ИЛИ в переменную окружения BOT_TOKEN
    python bot.py
"""
import asyncio
import logging
import os
from datetime import date

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

import db
import kb
from logic import (PAIN_ICON, attention_items, average_consumption, compute_due,
                   engine_card, fmt_km, fmt_rub, gearbox_card, pain_applies, pain_card, search_kb)

logging.basicConfig(level=logging.INFO)


def load_token() -> str:
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        token_file = os.path.join(os.path.dirname(__file__), "token.txt")
        if os.path.exists(token_file):
            with open(token_file, encoding="utf-8") as f:
                token = f.read().strip()
    if not token:
        raise SystemExit(
            "Токен не найден! Положите токен от @BotFather в файл token.txt "
            "рядом с bot.py или задайте переменную окружения BOT_TOKEN."
        )
    return token


bot = Bot(load_token(), default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher(storage=MemoryStorage())

# ── Клавиатуры ───────────────────────────────────────────────

MAIN_KB = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="🚗 Мой Polo"), KeyboardButton(text="🔧 Обслуживание")],
        [KeyboardButton(text="⛽ Топливо"), KeyboardButton(text="💰 Расходы")],
        [KeyboardButton(text="📚 Справочник")],
    ],
    resize_keyboard=True,
)

CANCEL_KB = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="❌ Отмена")]], resize_keyboard=True)

STATUS_ICON = {"overdue": "🔴", "soon": "🟡", "ok": "🟢", "unknown": "⚪"}


def engines_kb(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(
            text=f"{c} {e['name']} · {e['power'].split('(')[0].strip()} ({e['years']})",
            callback_data=f"{prefix}:{c}")]
        for c, e in kb.ENGINES.items()
    ])


def gearboxes_kb(prefix: str, engine_code: str | None = None) -> InlineKeyboardMarkup:
    allowed = kb.ENGINES[engine_code]["gearboxes"] if engine_code else list(kb.GEARBOXES)
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=kb.GEARBOXES[c]["name"], callback_data=f"{prefix}:{c}")]
        for c in allowed
    ])


# ── FSM ──────────────────────────────────────────────────────

class ProfileFSM(StatesGroup):
    engine = State()
    gearbox = State()
    year = State()
    mileage = State()


class FuelFSM(StatesGroup):
    mileage = State()
    liters = State()
    price = State()
    full = State()


class MaintFSM(StatesGroup):
    type = State()
    mileage = State()
    cost = State()


class ExpenseFSM(StatesGroup):
    category = State()
    amount = State()
    description = State()


# ── Базовые ──────────────────────────────────────────────────

@dp.message(CommandStart())
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    p = db.get_profile(m.from_user.id)
    text = (
        "🚗 <b>Polo Assistant</b> — помощник владельца VW Polo Sedan / Liftback\n\n"
        "Веду журнал ТО, считаю расход топлива и траты, а ещё знаю все двигатели, "
        "коробки, артикулы и аналоги запчастей.\n\n"
        "Просто напишите вопрос — например: <i>«какое масло в CWVA»</i> "
        "или <i>«04E115561H аналог»</i>."
    )
    if not p:
        text += "\n\nДля начала настройте профиль автомобиля 👇"
        await m.answer(text, reply_markup=MAIN_KB)
        await start_profile(m, state)
    else:
        await m.answer(text, reply_markup=MAIN_KB)


@dp.message(Command("cancel"))
@dp.message(F.text == "❌ Отмена")
async def cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Отменено.", reply_markup=MAIN_KB)


# ── Профиль ──────────────────────────────────────────────────

async def start_profile(m: Message, state: FSMContext):
    await state.set_state(ProfileFSM.engine)
    await m.answer("Выберите двигатель:", reply_markup=engines_kb("setengine"))


@dp.callback_query(F.data.startswith("setengine:"))
async def set_engine(cb: CallbackQuery, state: FSMContext):
    code = cb.data.split(":")[1]
    await state.update_data(engine=code)
    await state.set_state(ProfileFSM.gearbox)
    await cb.message.edit_text(f"Двигатель: {code}. Теперь коробка передач:",
                               reply_markup=gearboxes_kb("setgear", code))
    await cb.answer()


@dp.callback_query(F.data.startswith("setgear:"))
async def set_gearbox(cb: CallbackQuery, state: FSMContext):
    await state.update_data(gearbox=cb.data.split(":")[1])
    await state.set_state(ProfileFSM.year)
    data = await state.get_data()
    await cb.message.edit_text(f"Год выпуска? {engine_years_text(data.get('engine'))}")
    await cb.answer()


def engine_years(engine_code: str | None) -> tuple[int, int]:
    """Диапазон лет выпуска конкретного двигателя (из карточки вида '2010–2015')."""
    years = kb.ENGINES.get(engine_code or "", {}).get("years", "2010–2022")
    try:
        a, b = years.replace(" ", "").split("–")
        return int(a), int(b)
    except ValueError:
        return 2010, 2022


def engine_years_text(engine_code: str | None) -> str:
    a, b = engine_years(engine_code)
    return f"({a}–{b} — годы выпуска {engine_code or 'этого двигателя'})"


@dp.message(ProfileFSM.year)
async def set_year(m: Message, state: FSMContext):
    data = await state.get_data()
    y_from, y_to = engine_years(data.get("engine"))
    try:
        year = int(m.text.strip())
        assert y_from <= year <= y_to
    except (ValueError, AssertionError):
        await m.answer(f"❌ Двигатель {data.get('engine')} выпускался только с {y_from} по {y_to} год.\n"
                       f"Введите год из этого диапазона:")
        return
    await state.update_data(year=year)
    await state.set_state(ProfileFSM.mileage)
    await m.answer("Текущий пробег, км?")


@dp.message(ProfileFSM.mileage)
async def set_mileage(m: Message, state: FSMContext):
    try:
        mileage = int(m.text.replace(" ", "").strip())
        assert 0 <= mileage <= 2_000_000
    except (ValueError, AssertionError):
        await m.answer("Введите пробег числом, например 85000:")
        return
    data = await state.get_data()
    db.save_profile(m.from_user.id, engine=data["engine"], gearbox=data["gearbox"],
                    year=data["year"], mileage=mileage)
    await state.clear()
    await m.answer("✅ Профиль сохранён!", reply_markup=MAIN_KB)
    await show_profile(m)


@dp.message(F.text == "🚗 Мой Polo")
async def show_profile(m: Message):
    p = db.get_profile(m.from_user.id)
    if not p:
        await m.answer("Профиль ещё не настроен.")
        return
    e = kb.ENGINES.get(p["engine"], {})
    g = kb.GEARBOXES.get(p["gearbox"], {})
    fuel = db.list_fuel(m.from_user.id)
    avg = average_consumption(fuel)
    expenses = db.list_expenses(m.from_user.id)
    maint = db.list_maintenance(m.from_user.id)
    total = sum(x["amount"] for x in expenses) + sum(x["cost"] for x in maint) + \
        sum(x["liters"] * x["price"] for x in fuel)
    await m.answer(
        f"🚗 <b>VW Polo · {p['year']} г.</b>\n"
        f"Двигатель: <b>{p['engine']}</b> {e.get('name', '')} · {e.get('power', '').split('(')[0].strip()}\n"
        f"Коробка: {g.get('name', p['gearbox'])}\n"
        f"Пробег: <b>{fmt_km(p['mileage'])}</b>\n\n"
        f"⛽ Средний расход: <b>{f'{avg:.1f} л/100 км' if avg else 'нет данных'}</b>\n"
        f"💰 Всего вложено: <b>{fmt_rub(total)}</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✏️ Изменить профиль", callback_data="editprofile"),
            InlineKeyboardButton(text="📏 Обновить пробег", callback_data="editmileage"),
        ]]),
    )


@dp.callback_query(F.data == "editprofile")
async def edit_profile(cb: CallbackQuery, state: FSMContext):
    await cb.message.delete()
    await start_profile(cb.message, state)
    await cb.answer()


@dp.callback_query(F.data == "editmileage")
async def edit_mileage(cb: CallbackQuery, state: FSMContext):
    await state.set_state(ProfileFSM.mileage)
    await state.update_data(engine=None, gearbox=None, year=None)
    await cb.message.answer("Новый пробег, км?", reply_markup=CANCEL_KB)
    await cb.answer()


# ── Обслуживание ─────────────────────────────────────────────

@dp.message(F.text == "🔧 Обслуживание")
async def show_maintenance(m: Message):
    p = db.get_profile(m.from_user.id)
    if not p:
        await m.answer("Сначала настройте профиль — кнопка «🚗 Мой Polo».")
        return
    records = db.list_maintenance(m.from_user.id)
    due = compute_due(records, p["mileage"], profile=p)
    lines = []
    for d in due:
        left = ""
        if d["km_left"] is not None:
            left = f"осталось {fmt_km(d['km_left'])}" if d["km_left"] > 0 else f"просрочено на {fmt_km(-d['km_left'])}"
        elif d["days_left"] is not None:
            left = f"осталось {d['days_left']} дн." if d["days_left"] > 0 else f"просрочено на {-d['days_left']} дн."
        lines.append(f"{STATUS_ICON[d['status']]} <b>{d['item']['name']}</b>" + (f"\n   {left}" if left else ""))
    # Рекомендации по «болячкам» с учётом двигателя/коробки и пробега
    attention = attention_items(p)
    if attention:
        att_lines = []
        for a in attention:
            detail = ""
            if a["status"] == "soon" and a["km_left"]:
                detail = f" — порог через {fmt_km(a['km_left'])}"
            elif a["status"] == "risk":
                detail = " — порог пройден, проверьте узел"
            att_lines.append(f"{PAIN_ICON[a['status']]} <b>{a['pain']['name']}</b>{detail}")
        lines.append("\n🩺 <b>Внимание по пробегу</b> (подробности: 📚 Справочник → «Причины и решения»):\n" + "\n".join(att_lines))
    await m.answer(
        "🔧 <b>Статус обслуживания</b>\n\n" + "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➕ Отметить работу", callback_data="maint:add")],
            [InlineKeyboardButton(text="📜 История", callback_data="maint:history")],
        ]),
    )


@dp.callback_query(F.data == "maint:history")
async def maint_history(cb: CallbackQuery):
    records = db.list_maintenance(cb.from_user.id)[:10]
    if not records:
        await cb.message.answer("История пуста.")
    else:
        lines = []
        for r in records:
            name = next((i["name"] for i in kb.SCHEDULE if i["id"] == r["type_id"]), "Прочие работы")
            lines.append(f"• {r['date']} · {fmt_km(r['mileage'])} · {name}"
                         + (f" · {fmt_rub(r['cost'])}" if r["cost"] else ""))
        await cb.message.answer("📜 <b>Последние работы</b>\n\n" + "\n".join(lines))
    await cb.answer()


@dp.callback_query(F.data == "maint:add")
async def maint_add(cb: CallbackQuery, state: FSMContext):
    p = db.get_profile(cb.from_user.id)
    buttons = []
    for i in kb.SCHEDULE:
        gbs = i.get("gearboxes")
        if gbs is not None and (not p or p.get("gearbox") not in gbs):
            continue
        buttons.append([InlineKeyboardButton(text=i["name"], callback_data=f"maint:type:{i['id']}")])
    await cb.message.answer("Что делали?", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await cb.answer()


@dp.callback_query(F.data.startswith("maint:type:"))
async def maint_type(cb: CallbackQuery, state: FSMContext):
    await state.update_data(type_id=cb.data.split(":")[2])
    await state.set_state(MaintFSM.mileage)
    p = db.get_profile(cb.from_user.id)
    await cb.message.answer(f"Пробег на момент работы? (текущий: {fmt_km(p['mileage'])})", reply_markup=CANCEL_KB)
    await cb.answer()


@dp.message(MaintFSM.mileage)
async def maint_mileage(m: Message, state: FSMContext):
    try:
        mileage = int(m.text.replace(" ", "").strip())
        assert 0 <= mileage <= 2_000_000
    except (ValueError, AssertionError):
        await m.answer("Введите пробег числом:")
        return
    await state.update_data(mileage=mileage)
    await state.set_state(MaintFSM.cost)
    await m.answer("Стоимость работ, ₽ (0 — пропустить):")


@dp.message(MaintFSM.cost)
async def maint_cost(m: Message, state: FSMContext):
    try:
        cost = max(0.0, float(m.text.replace(",", ".").replace(" ", "").strip() or 0))
    except ValueError:
        await m.answer("Введите сумму числом или 0:")
        return
    data = await state.get_data()
    db.add_maintenance(m.from_user.id, date.today().isoformat(), data["mileage"], data["type_id"], "", cost)
    await state.clear()
    await m.answer("✅ Запись добавлена!", reply_markup=MAIN_KB)
    await show_maintenance(m)


# ── Топливо ──────────────────────────────────────────────────

@dp.message(F.text == "⛽ Топливо")
async def show_fuel(m: Message):
    fuel = db.list_fuel(m.from_user.id)
    avg = average_consumption(fuel)
    total_l = sum(r["liters"] for r in fuel)
    total_c = sum(r["liters"] * r["price"] for r in fuel)
    last = fuel[-5:][::-1]
    history = "\n".join(
        f"• {r['date']} · {r['liters']:.1f} л · {fmt_rub(r['liters'] * r['price'])}"
        + (" (полный)" if r["full_tank"] else "")
        for r in last
    ) or "Заправок пока нет."
    await m.answer(
        f"⛽ <b>Топливо</b>\n\n"
        f"Средний расход: <b>{f'{avg:.1f} л/100 км' if avg else '— (нужны 2 полные заправки)'}</b>\n"
        f"Всего заправлено: {total_l:.0f} л на {fmt_rub(total_c)}\n\n"
        f"<b>Последние заправки:</b>\n{history}",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="➕ Добавить заправку", callback_data="fuel:add")]]),
    )


@dp.callback_query(F.data == "fuel:add")
async def fuel_add(cb: CallbackQuery, state: FSMContext):
    await state.set_state(FuelFSM.mileage)
    p = db.get_profile(cb.from_user.id)
    await cb.message.answer(f"Пробег? (текущий: {fmt_km(p['mileage']) if p else '—'})", reply_markup=CANCEL_KB)
    await cb.answer()


@dp.message(FuelFSM.mileage)
async def fuel_mileage(m: Message, state: FSMContext):
    try:
        mileage = int(m.text.replace(" ", "").strip())
        assert 0 <= mileage <= 2_000_000
    except (ValueError, AssertionError):
        await m.answer("Введите пробег числом:")
        return
    await state.update_data(mileage=mileage)
    await state.set_state(FuelFSM.liters)
    await m.answer("Сколько литров?")


@dp.message(FuelFSM.liters)
async def fuel_liters(m: Message, state: FSMContext):
    try:
        liters = float(m.text.replace(",", ".").strip())
        assert 0 < liters <= 200
    except (ValueError, AssertionError):
        await m.answer("Введите объём в литрах, например 42.5:")
        return
    await state.update_data(liters=liters)
    await state.set_state(FuelFSM.price)
    await m.answer("Цена за литр, ₽?")


@dp.message(FuelFSM.price)
async def fuel_price(m: Message, state: FSMContext):
    try:
        price = float(m.text.replace(",", ".").strip())
        assert 0 < price <= 1000
    except (ValueError, AssertionError):
        await m.answer("Введите цену, например 58.90:")
        return
    await state.update_data(price=price)
    await state.set_state(FuelFSM.full)
    await m.answer("До полного бака?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Да, полный", callback_data="fuel:full:1"),
        InlineKeyboardButton(text="🔋 Нет, частичная", callback_data="fuel:full:0"),
    ]]))


@dp.callback_query(F.data.startswith("fuel:full:"))
async def fuel_full(cb: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    db.add_fuel(cb.from_user.id, date.today().isoformat(), data["mileage"],
                data["liters"], data["price"], cb.data.endswith(":1"))
    await state.clear()
    await cb.message.answer("✅ Заправка сохранена!", reply_markup=MAIN_KB)
    await cb.answer()


# ── Расходы ──────────────────────────────────────────────────

@dp.message(F.text == "💰 Расходы")
async def show_expenses(m: Message):
    expenses = db.list_expenses(m.from_user.id)
    by_cat: dict[str, float] = {}
    for e in expenses:
        by_cat[e["category"]] = by_cat.get(e["category"], 0) + e["amount"]
    lines = [f"• {kb.EXPENSE_CATEGORIES.get(c, c)}: <b>{fmt_rub(v)}</b>"
             for c, v in sorted(by_cat.items(), key=lambda x: -x[1])]
    total = sum(by_cat.values())
    await m.answer(
        f"💰 <b>Расходы</b> (всего {fmt_rub(total)})\n\n" + ("\n".join(lines) or "Записей пока нет."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="➕ Добавить расход", callback_data="exp:add")]]),
    )


@dp.callback_query(F.data == "exp:add")
async def exp_add(cb: CallbackQuery, state: FSMContext):
    buttons = [[InlineKeyboardButton(text=v, callback_data=f"exp:cat:{k}")]
               for k, v in kb.EXPENSE_CATEGORIES.items()]
    await cb.message.answer("Категория?", reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await cb.answer()


@dp.callback_query(F.data.startswith("exp:cat:"))
async def exp_cat(cb: CallbackQuery, state: FSMContext):
    await state.update_data(category=cb.data.split(":")[2])
    await state.set_state(ExpenseFSM.amount)
    await cb.message.answer("Сумма, ₽?", reply_markup=CANCEL_KB)
    await cb.answer()


@dp.message(ExpenseFSM.amount)
async def exp_amount(m: Message, state: FSMContext):
    try:
        amount = float(m.text.replace(",", ".").replace(" ", "").strip())
        assert amount > 0
    except (ValueError, AssertionError):
        await m.answer("Введите сумму числом:")
        return
    await state.update_data(amount=amount)
    await state.set_state(ExpenseFSM.description)
    await m.answer("Описание (или «-» чтобы пропустить):")


@dp.message(ExpenseFSM.description)
async def exp_desc(m: Message, state: FSMContext):
    data = await state.get_data()
    desc = "" if m.text.strip() == "-" else m.text.strip()
    db.add_expense(m.from_user.id, date.today().isoformat(), data["category"], desc, data["amount"])
    await state.clear()
    await m.answer("✅ Расход добавлен!", reply_markup=MAIN_KB)
    await show_expenses(m)


# ── Справочник ───────────────────────────────────────────────

REF_KB = InlineKeyboardMarkup(inline_keyboard=[
    [InlineKeyboardButton(text="🔩 Двигатели", callback_data="ref:engines"),
     InlineKeyboardButton(text="⚙️ Коробки", callback_data="ref:gearboxes")],
    [InlineKeyboardButton(text="⭐ Комплектации", callback_data="ref:trims"),
     InlineKeyboardButton(text="🛢 Жидкости", callback_data="ref:fluids")],
    [InlineKeyboardButton(text="🩺 Причины и решения", callback_data="ref:pains")],
    [InlineKeyboardButton(text="🔗 Источники", callback_data="ref:sources")],
])


@dp.message(F.text == "📚 Справочник")
async def show_reference(m: Message):
    await m.answer(
        "📚 <b>Справочник Polo</b>\n\n"
        "Polo Sedan (PQ25) выпускался в Калуге в 2010–2020, Polo Liftback — в 2020–2022.\n"
        "Выберите раздел или просто напишите вопрос текстом:",
        reply_markup=REF_KB,
    )


@dp.callback_query(F.data == "ref:engines")
async def ref_engines(cb: CallbackQuery):
    await cb.message.edit_text("Выберите двигатель:", reply_markup=engines_kb("refengine"))
    await cb.answer()


@dp.callback_query(F.data.startswith("refengine:"))
async def ref_engine(cb: CallbackQuery):
    await cb.message.edit_text(engine_card(cb.data.split(":")[1]), reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="◀️ К списку", callback_data="ref:engines")]]))
    await cb.answer()


@dp.callback_query(F.data == "ref:gearboxes")
async def ref_gearboxes(cb: CallbackQuery):
    await cb.message.edit_text("Выберите коробку:", reply_markup=gearboxes_kb("refgear"))
    await cb.answer()


@dp.callback_query(F.data.startswith("refgear:"))
async def ref_gearbox(cb: CallbackQuery):
    await cb.message.edit_text(gearbox_card(cb.data.split(":")[1]), reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="◀️ К списку", callback_data="ref:gearboxes")]]))
    await cb.answer()


@dp.callback_query(F.data == "ref:trims")
async def ref_trims(cb: CallbackQuery):
    lines = []
    for t in kb.TRIMS:
        feats = "\n".join(f"  • {f}" for f in t["features"])
        lines.append(f"⭐ <b>{t['name']}</b> ({t['body']}, {t['years']})\n{feats}")
    text = "\n\n".join(lines)
    # Telegram лимит 4096 — режем на два сообщения при необходимости
    await cb.message.edit_text("⭐ <b>Комплектации</b>")
    for chunk_start in range(0, len(text), 4000):
        await cb.message.answer(text[chunk_start:chunk_start + 4000])
    await cb.answer()


@dp.callback_query(F.data == "ref:fluids")
async def ref_fluids(cb: CallbackQuery):
    lines = [f"🛢 <b>{name}</b>\n  {spec}\n  Объём: {vol} · Интервал: {interval}"
             for name, spec, vol, interval in kb.FLUIDS]
    parts = "\n\n".join(
        f"🔩 <b>{p['name']}</b> — <code>{p['oem']}</code> ({p['interval']})" for p in kb.COMMON_PARTS)
    await cb.message.edit_text(
        "🛢 <b>Жидкости и объёмы</b>\n\n" + "\n\n".join(lines) +
        "\n\n<b>Общие расходники:</b>\n\n" + parts)
    await cb.answer()


@dp.callback_query(F.data == "ref:pains")
async def ref_pains(cb: CallbackQuery):
    p = db.get_profile(cb.from_user.id)
    pains = [pain for pain in kb.PAINS if pain_applies(pain, p)]
    buttons = [[InlineKeyboardButton(text=pain["name"], callback_data=f"pain:{pain['id']}")]
               for pain in pains]
    note = " (подобрано под ваш автомобиль)" if p else ""
    await cb.message.edit_text(
        f"🩺 <b>Причины и решения</b>{note}\nВыберите узел:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    await cb.answer()


@dp.callback_query(F.data.startswith("pain:"))
async def pain_detail(cb: CallbackQuery):
    pain = next((x for x in kb.PAINS if x["id"] == cb.data.split(":")[1]), None)
    if not pain:
        await cb.answer("Не найдено")
        return
    await cb.message.edit_text(pain_card(pain), reply_markup=InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="◀️ К списку", callback_data="ref:pains")]]))
    await cb.answer()


@dp.callback_query(F.data == "ref:sources")
async def ref_sources(cb: CallbackQuery):
    lines = [f"• <a href=\"{url}\">{label}</a>" for label, url in kb.SOURCES]
    await cb.message.edit_text(
        "🔗 <b>Источники данных</b>\n\n" + "\n".join(lines) +
        "\n\nПеред покупкой сверяйте применимость по VIN.",
        disable_web_page_preview=True)
    await cb.answer()


# ── Свободный вопрос → поиск по базе ─────────────────────────

@dp.message(F.text)
async def free_text(m: Message):
    query = m.text.strip()
    if len(query) < 3:
        await m.answer("Напишите вопрос подробнее, например: «масло CWVA» или «аналог 04E115561H».")
        return
    hits = search_kb(query)
    if not hits:
        await m.answer(
            "Ничего не нашёл по запросу. Попробуйте код двигателя (CWVA, CFNA), "
            "артикул (04E115561H) или название работы («свечи», «тормозная жидкость»). "
            "Или откройте «📚 Справочник».")
        return
    for _, text in hits:
        await m.answer(text)


# ── Запуск ───────────────────────────────────────────────────

async def main():
    db.init()
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
