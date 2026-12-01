"""Хранилище SQLite: профили пользователей, ТО, заправки, расходы."""
import os
import sqlite3
from contextlib import contextmanager

DB_PATH = os.path.join(os.path.dirname(__file__), "polo_bot.db")


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init():
    with db() as c:
        c.executescript(
            """
            CREATE TABLE IF NOT EXISTS profile (
                user_id INTEGER PRIMARY KEY,
                year INTEGER, engine TEXT, gearbox TEXT,
                mileage INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS maintenance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, date TEXT, mileage INTEGER,
                type_id TEXT, note TEXT, cost REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS fuel (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, date TEXT, mileage INTEGER,
                liters REAL, price REAL, full_tank INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER, date TEXT, category TEXT,
                description TEXT, amount REAL
            );
            """
        )


# ── Профиль ──────────────────────────────────────────────────

def get_profile(user_id: int) -> dict | None:
    with db() as c:
        row = c.execute("SELECT * FROM profile WHERE user_id=?", (user_id,)).fetchone()
        return dict(row) if row else None


def save_profile(user_id: int, **fields):
    p = get_profile(user_id)
    if p is None:
        with db() as c:
            c.execute(
                "INSERT INTO profile (user_id, year, engine, gearbox, mileage) VALUES (?,?,?,?,?)",
                (user_id, fields.get("year"), fields.get("engine"), fields.get("gearbox"), fields.get("mileage", 0)),
            )
    else:
        sets = ", ".join(f"{k}=?" for k in fields)
        with db() as c:
            c.execute(f"UPDATE profile SET {sets} WHERE user_id=?", (*fields.values(), user_id))


def _bump_mileage(user_id: int, mileage: int):
    p = get_profile(user_id)
    if p and mileage > (p["mileage"] or 0):
        save_profile(user_id, mileage=mileage)


# ── Журналы ──────────────────────────────────────────────────

def add_maintenance(user_id: int, date: str, mileage: int, type_id: str, note: str, cost: float):
    with db() as c:
        c.execute(
            "INSERT INTO maintenance (user_id,date,mileage,type_id,note,cost) VALUES (?,?,?,?,?,?)",
            (user_id, date, mileage, type_id, note, cost),
        )
    _bump_mileage(user_id, mileage)


def list_maintenance(user_id: int) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM maintenance WHERE user_id=? ORDER BY date DESC, mileage DESC", (user_id,)
        )]


def add_fuel(user_id: int, date: str, mileage: int, liters: float, price: float, full_tank: bool):
    with db() as c:
        c.execute(
            "INSERT INTO fuel (user_id,date,mileage,liters,price,full_tank) VALUES (?,?,?,?,?,?)",
            (user_id, date, mileage, liters, price, 1 if full_tank else 0),
        )
    _bump_mileage(user_id, mileage)


def list_fuel(user_id: int) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM fuel WHERE user_id=? ORDER BY mileage ASC", (user_id,)
        )]


def add_expense(user_id: int, date: str, category: str, description: str, amount: float):
    with db() as c:
        c.execute(
            "INSERT INTO expenses (user_id,date,category,description,amount) VALUES (?,?,?,?,?)",
            (user_id, date, category, description, amount),
        )


def list_expenses(user_id: int) -> list[dict]:
    with db() as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM expenses WHERE user_id=? ORDER BY date DESC", (user_id,)
        )]


def delete_row(table: str, row_id: int, user_id: int):
    assert table in ("maintenance", "fuel", "expenses")
    with db() as c:
        c.execute(f"DELETE FROM {table} WHERE id=? AND user_id=?", (row_id, user_id))
