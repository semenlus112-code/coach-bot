# -*- coding: utf-8 -*-
"""
COACH BOT — Telegram бот тренера
Версія 3.0

Потрібно:
    pip install python-telegram-bot matplotlib

Перед запуском Windows PowerShell:
    $env:8822622469:AAFYRLxhGmwbO4L7WNZKbUZTmqSB1gD-XV8"

Потім:
    python coach_bot.py

Дані зберігаються локально у coach_bot.db.
"""

import os
import io
import sqlite3
import logging
from datetime import datetime, date

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import Defaults
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters
)

TOKEN = os.getenv("BOT_TOKEN", "").strip()
DB_FILE = "coach_bot.db"

if not TOKEN:
    raise RuntimeError(
        "Не знайдено BOT_TOKEN. У PowerShell виконай:\n"
        '$env:BOT_TOKEN="ТВІЙ_ТОКЕН"'
    )

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO
)

# =========================================================
# DATABASE
# =========================================================

def connect():
    c = sqlite3.connect(DB_FILE)
    c.row_factory = sqlite3.Row
    return c


def init_db():
    c = connect()

    c.execute("""
    CREATE TABLE IF NOT EXISTS clients (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        birth_date TEXT,
        status TEXT DEFAULT 'active',
        created_at TEXT NOT NULL,
        archived_at TEXT,
        next_contact TEXT,
        height REAL,
        weight REAL,
        phone TEXT
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS measurements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        weight REAL,
        chest REAL,
        biceps REAL,
        forearm REAL,
        waist REAL,
        hips REAL,
        thigh REAL,
        calf REAL
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS nutrition (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        sex TEXT,
        age REAL,
        height REAL,
        weight REAL,
        activity REAL,
        protein_per_kg REAL,
        deficit REAL,
        total_before_sex REAL,
        total_after_sex REAL,
        calories REAL,
        protein REAL,
        fat REAL,
        carbs REAL
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS programs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        text TEXT NOT NULL
    )
    """)

    c.execute("""
    CREATE TABLE IF NOT EXISTS notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        text TEXT NOT NULL
    )
    """)

    cols = {r["name"] for r in c.execute("PRAGMA table_info(clients)").fetchall()}
    if "height" not in cols:
        c.execute("ALTER TABLE clients ADD COLUMN height REAL")
    if "weight" not in cols:
        c.execute("ALTER TABLE clients ADD COLUMN weight REAL")
    if "phone" not in cols:
        c.execute("ALTER TABLE clients ADD COLUMN phone TEXT")

    c.execute("""CREATE TABLE IF NOT EXISTS photos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        file_id TEXT NOT NULL,
        caption TEXT
    )""")

    c.commit()
    c.close()


def timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def get_client(cid):
    c = connect()
    row = c.execute(
        "SELECT * FROM clients WHERE id=?", (cid,)
    ).fetchone()
    c.close()
    return row


def status_icon(status):
    return {"active": "🟢", "pause": "🟡", "inactive": "🔴", "archived": "⚪"}.get(status, "⚪")


def active_clients():
    c = connect()
    rows = c.execute(
        "SELECT * FROM clients WHERE status!='archived' "
        "ORDER BY name COLLATE NOCASE"
    ).fetchall()
    c.close()
    return rows


def archived_clients():
    c = connect()
    rows = c.execute(
        "SELECT * FROM clients WHERE status='archived' "
        "ORDER BY name COLLATE NOCASE"
    ).fetchall()
    c.close()
    return rows


def latest(table, cid):
    c = connect()
    row = c.execute(
        f"SELECT * FROM {table} WHERE client_id=? "
        "ORDER BY id DESC LIMIT 1", (cid,)
    ).fetchone()
    c.close()
    return row


def history(table, cid, limit=100):
    c = connect()
    rows = c.execute(
        f"SELECT * FROM {table} WHERE client_id=? "
        "ORDER BY id DESC LIMIT ?", (cid, limit)
    ).fetchall()
    c.close()
    return rows


def age_from_birthdate(value):
    if not value:
        return None
    try:
        d = datetime.strptime(value, "%Y-%m-%d").date()
        today = date.today()
        return today.year - d.year - (
            (today.month, today.day) < (d.month, d.day)
        )
    except Exception:
        return None


# =========================================================
# EDIT CLIENT
# =========================================================

async def edit_client_menu(update, context, cid):
    cl = get_client(cid)
    if not cl:
        await render(update, "❌ Клієнта не знайдено.", home_keyboard())
        return
    await render(
        update,
        f"✏️ <b>Редагувати дані — {cl['name']}</b>\n\n"
        "Обери, що змінити:",
        InlineKeyboardMarkup([
            [InlineKeyboardButton("👤 Ім'я", callback_data=f"editfield:name:{cid}")],
            [InlineKeyboardButton("🎂 Дата народження", callback_data=f"editfield:birth:{cid}")],
            [InlineKeyboardButton("📏 Зріст", callback_data=f"editfield:height:{cid}")],
            [InlineKeyboardButton("⚖️ Вага", callback_data=f"editfield:weight:{cid}")],
            [InlineKeyboardButton("📱 Номер телефону", callback_data=f"editfield:phone:{cid}")],
            [InlineKeyboardButton("🟢🟡🔴 Статус", callback_data=f"editfield:status:{cid}")],
            [InlineKeyboardButton("◀️ Назад", callback_data=f"client:{cid}")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ])
    )


async def edit_client_field(update, context, field, cid):
    context.user_data.clear()
    context.user_data["flow"] = "edit_client"
    context.user_data["edit_client_id"] = cid
    context.user_data["edit_field"] = field

    prompts = {
        "name": "👤 Введи нове ім'я:",
        "birth": "🎂 Введи нову дату народження у форматі ДД.ММ.РРРР:",
        "height": "📏 Введи новий зріст у см:",
        "weight": "⚖️ Введи нову вагу у кг:",
        "phone": "📱 Введи номер телефону (або напиши «-», щоб очистити):",
        "status": "🟢🟡🔴 Обери статус:"
    }
    if field == "status":
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🟢", callback_data=f"editstatus:active:{cid}"),
             InlineKeyboardButton("🟡", callback_data=f"editstatus:pause:{cid}"),
             InlineKeyboardButton("🔴", callback_data=f"editstatus:inactive:{cid}")],
            [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ])
        await update.callback_query.edit_message_text("🟢🟡🔴 <b>Обери новий статус:</b>", reply_markup=kb)
        return
    await update.callback_query.edit_message_text(prompts[field], reply_markup=cancel_keyboard())


async def edit_client_text(update, context):
    cid = context.user_data.get("edit_client_id")
    field = context.user_data.get("edit_field")
    if not cid or not field:
        return False
    value = update.message.text.strip()
    try:
        if field == "birth":
            d = datetime.strptime(value, "%d.%m.%Y").date()
            if d >= date.today():
                raise ValueError
            value = d.strftime("%Y-%m-%d")
        elif field == "height":
            value = float(value.replace(",", "."))
            if value <= 0: raise ValueError
        elif field == "weight":
            value = float(value.replace(",", "."))
            if value <= 0: raise ValueError
        elif field == "phone":
            value = None if value == "-" else value
        elif field == "name":
            if not value: raise ValueError
    except ValueError:
        await update.message.reply_text("❌ Некоректне значення. Спробуй ще раз.", reply_markup=cancel_keyboard())
        return True

    c = connect()
    c.execute(f"UPDATE clients SET {field if field != 'birth' else 'birth_date'}=? WHERE id=?", (value, cid))
    c.commit(); c.close()
    context.user_data.clear()
    await update.message.reply_text("✅ Дані клієнта збережено.", reply_markup=client_keyboard(cid))
    return True


async def edit_client_status(update, context, cid, status):
    c = connect(); c.execute("UPDATE clients SET status=? WHERE id=?", (status, cid)); c.commit(); c.close()
    context.user_data.clear()
    await show_client(update, context, cid)


# =========================================================
# NUTRITION FORMULA
# =========================================================

def nutrition_formula(sex, age, height, weight, activity,
                      protein_per_kg, deficit):
    """
    Базова формула:
        10*вага + 6.25*зріст - 5*вік + 5

    Чоловік:
        результат без зміни

    Жінка:
        від загальної цифри віднімаємо 161

    Далі:
        підтримка = результат * активність
        калорії = підтримка - дефіцит
        білок = вага * білок/кг
        жир = вага * 1 г/кг
        вуглеводи = залишок калорій / 4
    """

    total = 10 * weight + 6.25 * height - 5 * age + 5

    # Саме ця різниця для жінок, яку ти попросив.
    if sex == "female":
        total -= 161

    maintenance = total * activity
    calories = maintenance * (1 + deficit / 100)

    protein = weight * protein_per_kg
    fat = weight
    carbs = (calories - protein * 4 - fat * 9) / 4

    return {
        "total_before_sex": round(
            10 * weight + 6.25 * height - 5 * age + 5, 1
        ),
        "total_after_sex": round(total, 1),
        "calories": round(calories),
        "protein": round(protein, 1),
        "fat": round(fat, 1),
        "carbs": round(carbs, 1)
    }


# =========================================================
# KEYBOARDS
# =========================================================

def home_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("👥 Клієнти", callback_data="clients")],
        [InlineKeyboardButton("⚠️ Потребують уваги", callback_data="attention")],
        [InlineKeyboardButton("➕ Додати клієнта", callback_data="add")],
        [InlineKeyboardButton("📦 Архів клієнтів", callback_data="archive")]
    ])


def back_home(target):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("◀️ Назад", callback_data=target)],
        [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
    ])


def cancel_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
        [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
    ])


def client_keyboard(cid):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🥗 Харчування", callback_data=f"nut:{cid}"),
            InlineKeyboardButton("📏 Заміри", callback_data=f"meas:{cid}")
        ],
        [
            InlineKeyboardButton("🏋️ Програма", callback_data=f"prog:{cid}"),
            InlineKeyboardButton("📝 Нотатки", callback_data=f"notes:{cid}")
        ],
        [InlineKeyboardButton("📈 Прогрес", callback_data=f"progress:{cid}")],
        [InlineKeyboardButton("📸 Фото", callback_data=f"photos:{cid}")],
        [InlineKeyboardButton("✏️ Редагувати дані", callback_data=f"editclient:{cid}")],
        [InlineKeyboardButton("⚙️ Клієнт", callback_data=f"settings:{cid}")],
        [InlineKeyboardButton("◀️ Клієнти", callback_data="clients")],
        [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
    ])


# =========================================================
# HOME
# =========================================================

def attention_list():
    result = []
    today = date.today()

    for cl in active_clients():
        m = latest("measurements", cl["id"])
        p = latest("programs", cl["id"])

        if not m:
            result.append((cl["id"], cl["name"], "📏 немає замірів"))
        else:
            try:
                d = datetime.strptime(
                    m["created_at"], "%Y-%m-%d %H:%M"
                ).date()
                if (today - d).days >= 30:
                    result.append(
                        (cl["id"], cl["name"], "📏 заміри давно не робили")
                    )
            except Exception:
                pass

        if not p:
            result.append((cl["id"], cl["name"], "🏋️ немає програми"))
        else:
            try:
                d = datetime.strptime(
                    p["created_at"], "%Y-%m-%d %H:%M"
                ).date()
                if (today - d).days >= 30:
                    result.append(
                        (cl["id"], cl["name"], "🏋️ давно не змінювали програму")
                    )
            except Exception:
                pass

        if cl["next_contact"]:
            try:
                d = datetime.strptime(
                    cl["next_contact"], "%Y-%m-%d"
                ).date()
                if d <= today:
                    result.append(
                        (cl["id"], cl["name"], "📅 час контакту")
                    )
            except Exception:
                pass

    return result


async def show_home(update, context):
    clients = active_clients()
    attention = attention_list()

    text = (
        "🤖 <b>COACH MANAGER</b>\n\n"
        f"👥 Клієнтів: <b>{len(clients)}</b>\n"
        f"⚠️ Потребують уваги: <b>{len(attention)}</b>\n"
    )

    if attention:
        text += "\n<b>Що потрібно перевірити:</b>\n"
        for _, name, task in attention[:8]:
            text += f"• {name} — {task}\n"

    await render(update, text, home_keyboard())


async def show_attention(update, context):
    items = attention_list()

    if not items:
        await render(
            update,
            "⚠️ <b>Потребують уваги</b>\n\n✅ Все добре.",
            back_home("home")
        )
        return

    text = "⚠️ <b>Потребують уваги</b>\n\n"
    buttons = []

    for cid, name, task in items:
        text += f"• <b>{name}</b> — {task}\n"
        buttons.append([
            InlineKeyboardButton(
                f"👤 {name}", callback_data=f"client:{cid}"
            )
        ])

    buttons.append([
        InlineKeyboardButton("🏠 Головне меню", callback_data="home")
    ])

    await render(update, text, InlineKeyboardMarkup(buttons))


# =========================================================
# GENERIC RENDER
# =========================================================

async def render(update, text, keyboard=None):
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(
                text, reply_markup=keyboard
            )
        except Exception:
            await update.callback_query.message.reply_text(
                text, reply_markup=keyboard
            )
    else:
        await update.message.reply_text(
            text, reply_markup=keyboard
        )


# =========================================================
# CLIENTS
# =========================================================

async def show_clients(update, context):
    clients = active_clients()

    buttons = []
    for cl in clients:
        age = age_from_birthdate(cl["birth_date"])
        label = f"👤 {cl['name']}"
        if age is not None:
            label += f" — {age} р."

        if cl["status"] == "pause":
            label += " 🟡"
        elif cl["status"] == "inactive":
            label += " 🔴"

        buttons.append([
            InlineKeyboardButton(
                label, callback_data=f"client:{cl['id']}"
            )
        ])

    buttons.append([
        InlineKeyboardButton("🔎 Пошук", callback_data="search")
    ])
    buttons.append([
        InlineKeyboardButton("➕ Додати клієнта", callback_data="add")
    ])
    buttons.append([
        InlineKeyboardButton("🏠 Головне меню", callback_data="home")
    ])

    await render(
        update,
        "👥 <b>Клієнти</b>\n\nОберіть клієнта:",
        InlineKeyboardMarkup(buttons)
    )


async def show_client(update, context, cid):
    cl = get_client(cid)
    if not cl:
        await render(update, "❌ Клієнта не знайдено.", home_keyboard())
        return

    age = age_from_birthdate(cl["birth_date"])
    m = latest("measurements", cid)
    n = latest("nutrition", cid)
    p = latest("programs", cid)

    text = (
        f"👤 <b>{cl['name']}</b>\n\n"
        f"Статус: {status_icon(cl['status'])}\n"
        f"🎂 Вік: {age if age is not None else '—'}\n"
        f"📅 Дата народження: {cl['birth_date'] or '—'}\n"
        f"📱 Телефон: {cl['phone'] or '—'}\n\n"
        f"📏 Заміри: {m['created_at'] if m else '❌ немає'}\n"
        f"🥗 Харчування: {n['created_at'] if n else '❌ немає'}\n"
        f"🏋️ Програма: {p['created_at'] if p else '❌ немає'}\n"
    )

    await render(update, text, client_keyboard(cid))


# =========================================================
# ADD CLIENT
# =========================================================

async def add_start(update, context):
    context.user_data.clear()
    context.user_data["flow"] = "add"
    context.user_data["step"] = "name"

    await render(
        update,
        "➕ <b>Додати клієнта</b>\n\nВведи ім'я:",
        cancel_keyboard()
    )


async def add_text(update, context):
    step = context.user_data.get("step")

    if step == "name":
        context.user_data["name"] = update.message.text.strip()
        context.user_data["step"] = "birth"
        await update.message.reply_text(
            "🎂 Введи дату народження у форматі <b>ДД.ММ.РРРР</b>.",
            reply_markup=cancel_keyboard()
        )
        return

    if step == "birth":
        try:
            d = datetime.strptime(update.message.text.strip(), "%d.%m.%Y").date()
            if d >= date.today():
                raise ValueError
        except ValueError:
            await update.message.reply_text("❌ Невірна дата. Приклад: 15.04.1998", reply_markup=cancel_keyboard())
            return
        context.user_data["birth"] = d.strftime("%Y-%m-%d")
        context.user_data["step"] = "height"
        await update.message.reply_text("📏 Введи зріст у см:", reply_markup=cancel_keyboard())
        return

    if step == "height":
        try:
            h = float(update.message.text.strip().replace(",", "."))
            if h <= 0: raise ValueError
        except ValueError:
            await update.message.reply_text("❌ Введи коректний зріст.", reply_markup=cancel_keyboard())
            return
        context.user_data["height"] = h
        context.user_data["step"] = "weight"
        await update.message.reply_text("⚖️ Введи вагу у кг:", reply_markup=cancel_keyboard())
        return

    if step == "weight":
        try:
            w = float(update.message.text.strip().replace(",", "."))
            if w <= 0: raise ValueError
        except ValueError:
            await update.message.reply_text("❌ Введи коректну вагу.", reply_markup=cancel_keyboard())
            return

        name = context.user_data["name"]
        birth = context.user_data["birth"]
        h = context.user_data["height"]
        c = connect()
        cur = c.cursor()
        cur.execute(
            "INSERT INTO clients (name,birth_date,status,created_at,height,weight) VALUES (?,?,?,?,?,?)",
            (name, birth, "active", timestamp(), h, w)
        )
        cid = cur.lastrowid
        c.commit()
        c.close()
        age = age_from_birthdate(birth)
        context.user_data.clear()
        await update.message.reply_text(
            f"✅ Клієнта <b>{name}</b> додано.\n🎂 Вік: {age}\n📏 Зріст: {h} см\n⚖️ Вага: {w} кг",
            reply_markup=client_keyboard(cid)
        )


# =========================================================
# NUTRITION
# =========================================================

async def nutrition_menu(update, context, cid):
    cl = get_client(cid)
    n = latest("nutrition", cid)

    if not n:
        text = f"🥗 <b>Харчування — {cl['name']}</b>\n\nРозрахунку ще немає."
    else:
        sex = "👨 Чоловік" if n["sex"] == "male" else "👩 Жінка"
        text = (
            f"🥗 <b>Харчування — {cl['name']}</b>\n\n"
            f"{sex}\n"
            f"Вік: {n['age']}\n"
            f"Зріст: {n['height']} см\n"
            f"Вага: {n['weight']} кг\n"
            f"Активність: {n['activity']}\n"
            f"Білок: {n['protein_per_kg']} г/кг\n"
            f"Дефіцит: {n['deficit']}%\n\n"
            f"🔥 Калорії: <b>{n['calories']} ккал</b>\n"
            f"🥩 Б: <b>{n['protein']} г</b>\n"
            f"🥑 Ж: <b>{n['fat']} г</b>\n"
            f"🍚 В: <b>{n['carbs']} г</b>\n\n"
            f"📅 {n['created_at']}"
        )

    await render(
        update, text,
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🔄 Новий розрахунок",
                callback_data=f"newnut:{cid}"
            )],
            [InlineKeyboardButton(
                "📜 Історія",
                callback_data=f"nuthistory:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Назад", callback_data=f"client:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def nutrition_start(update, context, cid):
    context.user_data.clear()
    context.user_data["flow"] = "nutrition"
    context.user_data["nut"] = {"client_id": cid}

    await render(
        update,
        "🥗 <b>Новий розрахунок</b>\n\nОбери стать:",
        InlineKeyboardMarkup([
            [
                InlineKeyboardButton("👨 Чоловік", callback_data="sex:male"),
                InlineKeyboardButton("👩 Жінка", callback_data="sex:female")
            ],
            [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ])
    )


async def nutrition_sex(update, context):
    sex = update.callback_query.data.split(":")[1]
    context.user_data["nut"]["sex"] = sex
    context.user_data["nut"]["step"] = "age"

    cid = context.user_data["nut"]["client_id"]
    cl = get_client(cid)
    automatic_age = age_from_birthdate(cl["birth_date"])

    await update.callback_query.edit_message_text(
        f"Введи <b>вік</b>.\n\n"
        f"Автоматично з дати народження: "
        f"<b>{automatic_age if automatic_age is not None else 'немає'}</b>\n\n"
        "Можеш просто ввести актуальний вік вручну.",
        reply_markup=cancel_keyboard()
    )


async def nutrition_text(update, context):
    data = context.user_data["nut"]
    step = data.get("step")
    value = update.message.text.strip().replace(",", ".")

    try:
        number = float(value)
    except ValueError:
        await update.message.reply_text(
            "❌ Введи число.", reply_markup=cancel_keyboard()
        )
        return

    prompts = {
        "age": ("height", "Введи зріст у см:"),
        "height": ("weight", "Введи вагу в кг:"),
        "weight": (
            "activity",
            "Введи коефіцієнт активності.\n"
            "Наприклад: 1.2 / 1.375 / 1.55 / 1.725"
        )
    }

    if step in prompts:
        data[step] = number
        data["step"] = prompts[step][0]

        await update.message.reply_text(
            prompts[step][1],
            reply_markup=cancel_keyboard()
        )
        return

    if step == "activity":
        data["activity"] = number

        await update.message.reply_text(
            "🥩 Обери білок на кг:",
            reply_markup=InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("1 г", callback_data="protein:1"),
                    InlineKeyboardButton("1.2 г", callback_data="protein:1.2")
                ],
                [
                    InlineKeyboardButton("1.5 г", callback_data="protein:1.5"),
                    InlineKeyboardButton("1.8 г", callback_data="protein:1.8")
                ],
                [InlineKeyboardButton("2 г", callback_data="protein:2")],
                [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
                [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
            ])
        )
        return


async def nutrition_protein(update, context):
    data = context.user_data["nut"]
    data["protein_per_kg"] = float(
        update.callback_query.data.split(":")[1]
    )

    await update.callback_query.edit_message_text(
        "🔥 <b>Що потрібно розрахувати?</b>\n\n"
        "Обери дефіцит або профіцит:",
        reply_markup=InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📉 Дефіцит", callback_data="adjustmode:deficit"),
                InlineKeyboardButton("📈 Профіцит", callback_data="adjustmode:surplus")
            ],
            [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ])
    )


async def nutrition_adjust_mode(update, context):
    mode = update.callback_query.data.split(":")[1]
    context.user_data["nut"]["adjust_mode"] = mode

    title = "📉 <b>Обери дефіцит:</b>" if mode == "deficit" else "📈 <b>Обери профіцит:</b>"
    values = [5, 10, 15, 20] if mode == "deficit" else [5, 10, 15]

    keyboard = []
    row = []
    for value in values:
        signed = -value if mode == "deficit" else value
        row.append(InlineKeyboardButton(f"{value}%", callback_data=f"adjust:{signed}"))
        if len(row) == 2:
            keyboard.append(row)
            row = []
    if row:
        keyboard.append(row)

    keyboard += [
        [InlineKeyboardButton("↩️ Назад", callback_data="nutrition_adjust_back")],
        [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
        [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
    ]

    await update.callback_query.edit_message_text(
        title,
        reply_markup=InlineKeyboardMarkup(keyboard)
    )


async def nutrition_adjust(update, context):
    data = context.user_data["nut"]
    data["adjustment"] = float(update.callback_query.data.split(":")[1])
    data["deficit"] = data["adjustment"]

    result = nutrition_formula(
        data["sex"],
        data["age"],
        data["height"],
        data["weight"],
        data["activity"],
        data["protein_per_kg"],
        data["deficit"]
    )
    data.update(result)

    sex = "👨 Чоловік" if data["sex"] == "male" else "👩 Жінка"

    text = (
        "🥗 <b>Розрахунок готовий</b>\n\n"
        f"{sex}\n"
        f"Вік: {data['age']}\n"
        f"Зріст: {data['height']} см\n"
        f"Вага: {data['weight']} кг\n"
        f"Активність: {data['activity']}\n"
        f"Білок: {data['protein_per_kg']} г/кг\n"
        f"Корекція: {abs(data['adjustment']):g}% " f"{'дефіцит' if data['adjustment'] < 0 else 'профіцит'}\n\n"
        f"📌 Загальна цифра до корекції статі: "
        f"{data['total_before_sex']}\n"
        f"📌 Після корекції статі: "
        f"{data['total_after_sex']}\n\n"
        f"🔥 <b>{data['calories']} ккал</b>\n"
        f"🥩 Б: <b>{data['protein']} г</b>\n"
        f"🥑 Ж: <b>{data['fat']} г</b>\n"
        f"🍚 В: <b>{data['carbs']} г</b>"
    )

    await update.callback_query.edit_message_text(
        text,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "💾 Зберегти", callback_data="save_nut"
            )],
            [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ])
    )


async def save_nutrition(update, context):
    data = context.user_data["nut"]

    c = connect()
    c.execute("""
    INSERT INTO nutrition (
        client_id,created_at,sex,age,height,weight,activity,
        protein_per_kg,deficit,total_before_sex,total_after_sex,
        calories,protein,fat,carbs
    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
    """, (
        data["client_id"], timestamp(), data["sex"], data["age"],
        data["height"], data["weight"], data["activity"],
        data["protein_per_kg"], data["deficit"],
        data["total_before_sex"], data["total_after_sex"],
        data["calories"], data["protein"], data["fat"], data["carbs"]
    ))
    c.commit()
    c.close()

    cid = data["client_id"]
    context.user_data.clear()

    await update.callback_query.edit_message_text(
        "✅ <b>Харчування збережено.</b>",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🥗 До харчування", callback_data=f"nut:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def nutrition_history(update, context, cid):
    data = history("nutrition", cid)

    if not data:
        text = "📜 <b>Історія харчування</b>\n\nПорожньо."
    else:
        text = "📜 <b>Історія харчування</b>\n"
        for n in data:
            sex = "👨" if n["sex"] == "male" else "👩"
            text += (
                f"\n<b>{n['created_at']}</b> {sex}\n"
                f"{n['age']} р. | {n['height']} см | {n['weight']} кг\n"
                f"🔥 {n['calories']} ккал | "
                f"Б {n['protein']} | Ж {n['fat']} | В {n['carbs']}\n"
                f"Корекція {n['deficit']:+g}% | "
                f"Білок {n['protein_per_kg']} г/кг\n"
            )

    await render(
        update, text,
        back_home(f"nut:{cid}")
    )


# =========================================================
# MEASUREMENTS
# =========================================================

MEAS = [
    ("weight", "вагу в кг"),
    ("chest", "груди у см"),
    ("biceps", "біцепс у см"),
    ("forearm", "передпліччя у см"),
    ("waist", "талію у см"),
    ("hips", "сідниці у см"),
    ("thigh", "стегно у см"),
    ("calf", "литки у см")
]


async def measurements_menu(update, context, cid):
    m = latest("measurements", cid)

    if m:
        text = (
            "📏 <b>Останні заміри</b>\n\n"
            f"📅 {m['created_at']}\n"
            f"⚖️ Вага: {m['weight']} кг\n"
            f"Груди: {m['chest']} см\n"
            f"Біцепс: {m['biceps']} см\n"
            f"Передпліччя: {m['forearm']} см\n"
            f"Талія: {m['waist']} см\n"
            f"Сідниці: {m['hips']} см\n"
            f"Стегно: {m['thigh']} см\n"
            f"Литки: {m['calf']} см"
        )
    else:
        text = "📏 <b>Заміри</b>\n\nЗаміри ще не додані."

    await render(
        update, text,
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "➕ Додати заміри", callback_data=f"newmeas:{cid}"
            )],
            [InlineKeyboardButton(
                "📜 Всі заміри", callback_data=f"allmeas:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Назад", callback_data=f"client:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def measurement_start(update, context, cid):
    context.user_data.clear()
    context.user_data["flow"] = "measurement"
    context.user_data["meas"] = {
        "client_id": cid,
        "index": 0,
        "values": {}
    }

    await render(
        update,
        f"📏 Введи {MEAS[0][1]}:",
        cancel_keyboard()
    )


async def measurement_text(update, context):
    data = context.user_data["meas"]

    try:
        value = float(update.message.text.strip().replace(",", "."))
    except ValueError:
        await update.message.reply_text(
            "❌ Введи число.", reply_markup=cancel_keyboard()
        )
        return

    field, _ = MEAS[data["index"]]
    data["values"][field] = value
    data["index"] += 1

    if data["index"] < len(MEAS):
        await update.message.reply_text(
            f"Введи {MEAS[data['index']][1]}:",
            reply_markup=cancel_keyboard()
        )
        return

    v = data["values"]

    text = (
        "📏 <b>Перевір заміри</b>\n\n"
        f"⚖️ Вага: {v['weight']} кг\n"
        f"Груди: {v['chest']} см\n"
        f"Біцепс: {v['biceps']} см\n"
        f"Передпліччя: {v['forearm']} см\n"
        f"Талія: {v['waist']} см\n"
        f"Сідниці: {v['hips']} см\n"
        f"Стегно: {v['thigh']} см\n"
        f"Литки: {v['calf']} см"
    )

    await update.message.reply_text(
        text,
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "💾 Зберегти", callback_data="save_meas"
            )],
            [InlineKeyboardButton(
                "❌ Скасувати", callback_data="cancel"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def save_measurement(update, context):
    data = context.user_data["meas"]
    v = data["values"]

    c = connect()
    c.execute("""
    INSERT INTO measurements (
        client_id,created_at,weight,chest,biceps,forearm,
        waist,hips,thigh,calf
    ) VALUES (?,?,?,?,?,?,?,?,?,?)
    """, (
        data["client_id"], timestamp(), v["weight"], v["chest"],
        v["biceps"], v["forearm"], v["waist"], v["hips"],
        v["thigh"], v["calf"]
    ))
    c.commit()
    c.close()

    cid = data["client_id"]
    context.user_data.clear()

    await update.callback_query.edit_message_text(
        "✅ <b>Заміри збережено.</b>",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "📏 До замірів", callback_data=f"meas:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def all_measurements(update, context, cid):
    data = history("measurements", cid)

    if not data:
        text = "📜 <b>Історія замірів</b>\n\nПорожньо."
    else:
        text = "📜 <b>Історія замірів</b>\n"
        for i, m in enumerate(data, 1):
            text += (
                f"\n<b>#{i} — {m['created_at']}</b>\n"
                f"⚖️ Вага: {m['weight']} кг\n"
                f"Груди: {m['chest']} см\n"
                f"Біцепс: {m['biceps']} см\n"
                f"Передпліччя: {m['forearm']} см\n"
                f"Талія: {m['waist']} см\n"
                f"Сідниці: {m['hips']} см\n"
                f"Стегно: {m['thigh']} см\n"
                f"Литки: {m['calf']} см\n"
            )

    await render(
        update, text,
        back_home(f"meas:{cid}")
    )


# =========================================================
# PROGRAM / NOTES
# =========================================================

async def program_menu(update, context, cid):
    p = latest("programs", cid)

    text = "🏋️ <b>Програма тренування</b>\n\n"
    if p:
        text += f"📅 {p['created_at']}\n\n{p['text']}"
    else:
        text += "Програми немає."

    await render(
        update, text,
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "✏️ Редагувати програму" if p else "➕ Додати програму",
                callback_data=f"editprog:{cid}" if p else f"newprog:{cid}"
            )],
            [InlineKeyboardButton(
                "📜 Історія",
                callback_data=f"proghistory:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Назад", callback_data=f"client:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def program_edit_start(update, context, cid):
    p = latest("programs", cid)
    if not p:
        await program_start(update, context, cid)
        return
    context.user_data.clear()
    context.user_data["flow"] = "program_edit"
    context.user_data["program_edit"] = {"client_id": cid, "old_id": p["id"]}
    await render(
        update,
        "✏️ <b>Редагування програми</b>\n\n"
        "Надішли оновлений текст програми одним повідомленням.\n"
        "Можеш прямо записувати ваги, повторення та підходи.\n\n"
        "Після надсилання програма автоматично збережеться як нова версія.",
        cancel_keyboard()
    )


async def program_edit_text(update, context):
    data = context.user_data["program_edit"]
    text = update.message.text.strip()
    if not text:
        await update.message.reply_text("❌ Текст програми не може бути порожнім.", reply_markup=cancel_keyboard())
        return
    c = connect()
    c.execute("INSERT INTO programs(client_id,created_at,text) VALUES(?,?,?)", (data["client_id"], timestamp(), text))
    c.commit(); c.close()
    cid = data["client_id"]
    context.user_data.clear()
    await update.message.reply_text("✅ <b>Програму автоматично збережено.</b>", reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton("🏋️ До програми", callback_data=f"prog:{cid}")],
        [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
    ]))


async def program_start(update, context, cid):
    context.user_data.clear()
    context.user_data["flow"] = "program"
    context.user_data["program"] = {"client_id": cid}

    await render(
        update,
        "🏋️ Надішли нову програму одним або кількома повідомленнями.\n\n"
        "Для простоти збереження зараз — одним повідомленням.",
        cancel_keyboard()
    )


async def program_text(update, context):
    data = context.user_data["program"]
    data["text"] = update.message.text.strip()

    await update.message.reply_text(
        "🏋️ <b>Перевір програму:</b>\n\n" + data["text"],
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "💾 Зберегти", callback_data="save_prog"
            )],
            [InlineKeyboardButton(
                "❌ Скасувати", callback_data="cancel"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def save_program(update, context):
    data = context.user_data["program"]

    c = connect()
    c.execute(
        "INSERT INTO programs(client_id,created_at,text) VALUES(?,?,?)",
        (data["client_id"], timestamp(), data["text"])
    )
    c.commit()
    c.close()

    cid = data["client_id"]
    context.user_data.clear()

    await update.callback_query.edit_message_text(
        "✅ <b>Програму збережено.</b>",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🏋️ До програми", callback_data=f"prog:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def program_history(update, context, cid):
    data = history("programs", cid)

    text = "📜 <b>Історія програм</b>\n"
    if not data:
        text += "\nПорожньо."
    else:
        for p in data:
            text += f"\n<b>{p['created_at']}</b>\n{p['text']}\n"

    await render(update, text, back_home(f"prog:{cid}"))


async def notes_menu(update, context, cid):
    data = history("notes", cid)

    text = "📝 <b>Нотатки</b>\n"
    if not data:
        text += "\nНотаток немає."
    else:
        for n in data:
            text += f"\n<b>{n['created_at']}</b>\n{n['text']}\n"

    await render(
        update, text,
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "➕ Додати", callback_data=f"newnote:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Назад", callback_data=f"client:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def note_start(update, context, cid):
    context.user_data.clear()
    context.user_data["flow"] = "note"
    context.user_data["cid"] = cid

    await render(
        update,
        "📝 Напиши нотатку:",
        cancel_keyboard()
    )


async def note_text(update, context):
    cid = context.user_data["cid"]

    c = connect()
    c.execute(
        "INSERT INTO notes(client_id,created_at,text) VALUES(?,?,?)",
        (cid, timestamp(), update.message.text.strip())
    )
    c.commit()
    c.close()

    context.user_data.clear()

    await update.message.reply_text(
        "✅ Нотатку збережено.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "📝 До нотаток", callback_data=f"notes:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


# =========================================================
# PROGRESS
# =========================================================

def graph(cid, field, title, unit):
    data = list(reversed(history("measurements", cid)))

    if len(data) < 2:
        return None

    x = [m["created_at"][:10] for m in data]
    y = [m[field] for m in data]

    fig = plt.figure(figsize=(9, 5))
    ax = fig.add_subplot(111)
    ax.plot(x, y, marker="o")
    ax.set_title(title)
    ax.set_ylabel(unit)
    ax.grid(True, alpha=.3)
    fig.autofmt_xdate()
    fig.tight_layout()

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=150)
    plt.close(fig)
    buf.seek(0)
    return buf


async def progress_menu(update, context, cid):
    data = history("measurements", cid)

    if len(data) < 2:
        text = (
            "📈 <b>Прогрес</b>\n\n"
            "Потрібно мінімум 2 заміри."
        )
    else:
        old = data[-1]
        new = data[0]

        def diff(field):
            return round(float(new[field]) - float(old[field]), 1)

        text = (
            "📈 <b>Прогрес</b>\n\n"
            f"Період: {old['created_at'][:10]} → {new['created_at'][:10]}\n\n"
            f"⚖️ Вага: {diff('weight'):+g} кг\n"
            f"Груди: {diff('chest'):+g} см\n"
            f"Талія: {diff('waist'):+g} см\n"
            f"Сідниці: {diff('hips'):+g} см\n"
            f"Стегно: {diff('thigh'):+g} см"
        )

    await render(
        update, text,
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "📊 Вага", callback_data=f"graph:weight:{cid}"
            )],
            [InlineKeyboardButton(
                "📊 Талія", callback_data=f"graph:waist:{cid}"
            )],
            [InlineKeyboardButton(
                "📊 Сідниці", callback_data=f"graph:hips:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Назад", callback_data=f"client:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def send_graph(update, context, field, cid):
    names = {
        "weight": ("Графік ваги", "кг"),
        "waist": ("Графік талії", "см"),
        "hips": ("Графік сідниць", "см")
    }

    title, unit = names[field]
    image = graph(cid, field, title, unit)

    if not image:
        await render(
            update,
            "❌ Потрібно мінімум 2 заміри.",
            back_home(f"progress:{cid}")
        )
        return

    await update.callback_query.message.reply_photo(
        photo=image,
        caption=f"📈 {title}",
        reply_markup=back_home(f"progress:{cid}")
    )


# =========================================================
# CONTACT
# =========================================================

async def contact_menu(update, context, cid):
    cl = get_client(cid)

    context.user_data.clear()
    context.user_data["flow"] = "contact"
    context.user_data["cid"] = cid

    await render(
        update,
        f"📅 <b>Наступний контакт</b>\n\n"
        f"Зараз: {cl['next_contact'] or 'не встановлено'}\n\n"
        "Введи дату ДД.ММ.РРРР:",
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🗑 Очистити", callback_data=f"clearcontact:{cid}"
            )],
            [InlineKeyboardButton(
                "❌ Скасувати", callback_data="cancel"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def contact_text(update, context):
    cid = context.user_data["cid"]

    try:
        d = datetime.strptime(
            update.message.text.strip(), "%d.%m.%Y"
        ).date()
    except ValueError:
        await update.message.reply_text(
            "❌ Невірний формат. Наприклад 25.08.2026",
            reply_markup=cancel_keyboard()
        )
        return

    c = connect()
    c.execute(
        "UPDATE clients SET next_contact=? WHERE id=?",
        (d.strftime("%Y-%m-%d"), cid)
    )
    c.commit()
    c.close()

    context.user_data.clear()

    await update.message.reply_text(
        "✅ Дату контакту збережено.",
        reply_markup=client_keyboard(cid)
    )


# =========================================================
# PHOTOS
# =========================================================

async def photos_menu(update, context, cid):
    cl = get_client(cid)
    c = connect()
    count = c.execute("SELECT COUNT(*) FROM photos WHERE client_id=?", (cid,)).fetchone()[0]
    c.close()
    await render(update, f"📸 <b>Фото — {cl['name']}</b>\n\nЗбережено фото: <b>{count}</b>",
        InlineKeyboardMarkup([
            [InlineKeyboardButton("➕ Додати фото", callback_data=f"newphoto:{cid}")],
            [InlineKeyboardButton("📜 Історія фото", callback_data=f"photohistory:{cid}")],
            [InlineKeyboardButton("◀️ Назад", callback_data=f"client:{cid}")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ]))

async def photo_start(update, context, cid):
    context.user_data.clear()
    context.user_data["flow"] = "photo"
    context.user_data["photo_client"] = cid
    await render(update, "📸 <b>Додати фото</b>\n\nНадішли фото клієнта як фотографію.",
        InlineKeyboardMarkup([
            [InlineKeyboardButton("❌ Скасувати", callback_data="cancel")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ]))

async def photo_received(update, context):
    cid = context.user_data.get("photo_client")
    if not cid:
        return
    photo = update.message.photo[-1]
    caption = update.message.caption or ""
    c = connect()
    c.execute("INSERT INTO photos (client_id,created_at,file_id,caption) VALUES (?,?,?,?)",
              (cid, timestamp(), photo.file_id, caption))
    c.commit()
    c.close()
    context.user_data.clear()
    await update.message.reply_text("✅ Фото збережено.",
        reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton("📸 До фото", callback_data=f"photos:{cid}")],
            [InlineKeyboardButton("🏠 Головне меню", callback_data="home")]
        ]))

async def photo_history(update, context, cid):
    c = connect()
    rows = c.execute("SELECT * FROM photos WHERE client_id=? ORDER BY id DESC", (cid,)).fetchall()
    c.close()
    if not rows:
        await render(update, "📸 <b>Історія фото</b>\n\nПоки порожньо.", back_home(f"photos:{cid}"))
        return
    for r in rows:
        cap = f"📅 {r['created_at']}" + (f"\n{r['caption']}" if r["caption"] else "")
        await update.callback_query.message.reply_photo(r["file_id"], caption=cap, parse_mode=ParseMode.HTML)
    await render(update, "📸 <b>Історія фото</b>\n\nВсі збережені фото показані вище.", back_home(f"photos:{cid}"))

# =========================================================
# SETTINGS / ARCHIVE
# =========================================================

async def settings_menu(update, context, cid):
    cl = get_client(cid)

    await render(
        update,
        f"⚙️ <b>{cl['name']}</b>\n\nСтатус: {status_icon(cl['status'])}",
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🟢 Активний",
                callback_data=f"status:active:{cid}"
            )],
            [InlineKeyboardButton(
                "🟡 Пауза",
                callback_data=f"status:pause:{cid}"
            )],
            [InlineKeyboardButton(
                "🔴 Неактивний",
                callback_data=f"status:inactive:{cid}"
            )],
            [InlineKeyboardButton(
                "📦 Архівувати",
                callback_data=f"archiveconfirm:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Назад", callback_data=f"client:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def archive_menu(update, context):
    data = archived_clients()

    buttons = []

    for cl in data:
        buttons.append([
            InlineKeyboardButton(
                f"📦 {cl['name']}",
                callback_data=f"archived:{cl['id']}"
            )
        ])

    buttons.append([
        InlineKeyboardButton(
            "🏠 Головне меню", callback_data="home"
        )
    ])

    await render(
        update,
        "📦 <b>Архів клієнтів</b>\n\n"
        + ("Архів порожній." if not data else "Оберіть клієнта:"),
        InlineKeyboardMarkup(buttons)
    )


async def archive_confirm(update, context, cid):
    cl = get_client(cid)

    await render(
        update,
        f"⚠️ Архівувати <b>{cl['name']}</b>?\n\n"
        "Дані не видаляться.",
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "📦 Так, архівувати",
                callback_data=f"archivedo:{cid}"
            )],
            [InlineKeyboardButton(
                "❌ Ні", callback_data=f"settings:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def archive_do(update, context, cid):
    c = connect()
    c.execute(
        "UPDATE clients SET status='archived',archived_at=? WHERE id=?",
        (timestamp(), cid)
    )
    c.commit()
    c.close()

    await render(
        update,
        "📦 <b>Клієнта архівовано.</b>",
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "📦 Архів", callback_data="archive"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def archived_client(update, context, cid):
    cl = get_client(cid)

    await render(
        update,
        f"📦 <b>{cl['name']}</b>\n\nКлієнт в архіві.",
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "♻️ Відновити", callback_data=f"restore:{cid}"
            )],
            [InlineKeyboardButton(
                "🗑 Видалити назавжди",
                callback_data=f"deleteconfirm:{cid}"
            )],
            [InlineKeyboardButton(
                "◀️ Архів", callback_data="archive"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def restore(update, context, cid):
    c = connect()
    c.execute(
        "UPDATE clients SET status='active',archived_at=NULL WHERE id=?",
        (cid,)
    )
    c.commit()
    c.close()

    await render(
        update,
        "♻️ <b>Клієнта відновлено.</b>",
        home_keyboard()
    )


async def delete_confirm(update, context, cid):
    cl = get_client(cid)

    await render(
        update,
        f"🚨 <b>УВАГА</b>\n\n"
        f"Видалити <b>{cl['name']}</b> назавжди?\n\n"
        "Буде видалено всю історію клієнта.",
        InlineKeyboardMarkup([
            [InlineKeyboardButton(
                "🗑 ТАК, ВИДАЛИТИ",
                callback_data=f"deletedo:{cid}"
            )],
            [InlineKeyboardButton(
                "❌ Ні", callback_data=f"archived:{cid}"
            )],
            [InlineKeyboardButton(
                "🏠 Головне меню", callback_data="home"
            )]
        ])
    )


async def delete_do(update, context, cid):
    c = connect()

    for table in ["measurements", "nutrition", "programs", "notes"]:
        c.execute(
            f"DELETE FROM {table} WHERE client_id=?", (cid,)
        )

    c.execute("DELETE FROM clients WHERE id=?", (cid,))
    c.commit()
    c.close()

    await render(
        update,
        "🗑 <b>Клієнта видалено назавжди.</b>",
        home_keyboard()
    )


# =========================================================
# STATS
# =========================================================

async def stats(update, context):
    clients = active_clients()
    archived = archived_clients()
    attention = attention_list()

    await render(
        update,
        "📊 <b>Статистика</b>\n\n"
        f"👥 Активних: {len(clients)}\n"
        f"📦 Архів: {len(archived)}\n"
        f"⚠️ Потребують уваги: {len(attention)}",
        back_home("home")
    )


# =========================================================
# SEARCH
# =========================================================

async def search_start(update, context):
    context.user_data.clear()
    context.user_data["flow"] = "search"

    await render(
        update,
        "🔎 Введи ім'я або частину імені:",
        cancel_keyboard()
    )


async def search_text(update, context):
    q = update.message.text.strip().lower()

    found = [
        c for c in active_clients()
        if q in c["name"].lower()
    ]

    if not found:
        await update.message.reply_text(
            "❌ Нічого не знайдено.",
            reply_markup=back_home("clients")
        )
        return

    buttons = [
        [InlineKeyboardButton(
            f"👤 {c['name']}",
            callback_data=f"client:{c['id']}"
        )]
        for c in found
    ]
    buttons.append([
        InlineKeyboardButton("👥 Клієнти", callback_data="clients")
    ])
    buttons.append([
        InlineKeyboardButton("🏠 Головне меню", callback_data="home")
    ])

    context.user_data.clear()

    await update.message.reply_text(
        f"🔎 Знайдено: {len(found)}",
        reply_markup=InlineKeyboardMarkup(buttons)
    )


# =========================================================
# CALLBACK ROUTER
# =========================================================

async def callbacks(update, context):
    q = update.callback_query
    await q.answer()
    data = q.data

    if data == "home":
        context.user_data.clear()
        await show_home(update, context)

    elif data == "cancel":
        context.user_data.clear()
        await show_home(update, context)

    elif data == "clients":
        await show_clients(update, context)

    elif data == "attention":
        await show_attention(update, context)

    elif data == "add":
        await add_start(update, context)

    elif data == "search":
        await search_start(update, context)

    elif data == "archive":
        await archive_menu(update, context)

    elif data.startswith("client:"):
        await show_client(update, context, int(data.split(":")[1]))

    elif data.startswith("editclient:"):
        await edit_client_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("editfield:"):
        _, field, cid = data.split(":")
        await edit_client_field(update, context, field, int(cid))

    elif data.startswith("editstatus:"):
        _, status, cid = data.split(":")
        await edit_client_status(update, context, int(cid), status)

    elif data.startswith("nut:"):
        await nutrition_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("newnut:"):
        await nutrition_start(update, context, int(data.split(":")[1]))

    elif data.startswith("nuthistory:"):
        await nutrition_history(update, context, int(data.split(":")[1]))

    elif data.startswith("sex:"):
        await nutrition_sex(update, context)

    elif data.startswith("protein:"):
        await nutrition_protein(update, context)

    elif data.startswith("adjustmode:"):
        await nutrition_adjust_mode(update, context)

    elif data == "nutrition_adjust_back":
        await nutrition_protein(update, context)

    elif data.startswith("adjust:"):
        await nutrition_adjust(update, context)

    elif data == "save_nut":
        await save_nutrition(update, context)

    elif data.startswith("meas:"):
        await measurements_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("newmeas:"):
        await measurement_start(update, context, int(data.split(":")[1]))

    elif data.startswith("allmeas:"):
        await all_measurements(update, context, int(data.split(":")[1]))

    elif data == "save_meas":
        await save_measurement(update, context)

    elif data.startswith("prog:"):
        await program_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("newprog:"):
        await program_start(update, context, int(data.split(":")[1]))

    elif data.startswith("editprog:"):
        await program_edit_start(update, context, int(data.split(":")[1]))

    elif data == "save_prog":
        await save_program(update, context)

    elif data.startswith("proghistory:"):
        await program_history(update, context, int(data.split(":")[1]))

    elif data.startswith("notes:"):
        await notes_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("newnote:"):
        await note_start(update, context, int(data.split(":")[1]))

    elif data.startswith("progress:"):
        await progress_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("graph:"):
        _, field, cid = data.split(":")
        await send_graph(update, context, field, int(cid))

    elif data.startswith("photos:"):
        await photos_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("newphoto:"):
        await photo_start(update, context, int(data.split(":")[1]))

    elif data.startswith("photohistory:"):
        await photo_history(update, context, int(data.split(":")[1]))

    elif data.startswith("clearcontact:"):
        cid = int(data.split(":")[1])
        c = connect()
        c.execute(
            "UPDATE clients SET next_contact=NULL WHERE id=?", (cid,)
        )
        c.commit()
        c.close()
        await show_client(update, context, cid)

    elif data.startswith("settings:"):
        await settings_menu(update, context, int(data.split(":")[1]))

    elif data.startswith("status:"):
        _, status, cid = data.split(":")
        c = connect()
        c.execute(
            "UPDATE clients SET status=? WHERE id=?",
            (status, int(cid))
        )
        c.commit()
        c.close()
        await settings_menu(update, context, int(cid))

    elif data.startswith("archiveconfirm:"):
        await archive_confirm(update, context, int(data.split(":")[1]))

    elif data.startswith("archivedo:"):
        await archive_do(update, context, int(data.split(":")[1]))

    elif data.startswith("archived:"):
        await archived_client(update, context, int(data.split(":")[1]))

    elif data.startswith("restore:"):
        await restore(update, context, int(data.split(":")[1]))

    elif data.startswith("deleteconfirm:"):
        await delete_confirm(update, context, int(data.split(":")[1]))

    elif data.startswith("deletedo:"):
        await delete_do(update, context, int(data.split(":")[1]))


# =========================================================
# TEXT ROUTER
# =========================================================

async def text_router(update, context):
    flow = context.user_data.get("flow")

    if flow == "add":
        await add_text(update, context)

    elif flow == "edit_client":
        await edit_client_text(update, context)

    elif flow == "nutrition":
        await nutrition_text(update, context)

    elif flow == "measurement":
        await measurement_text(update, context)

    elif flow == "program":
        await program_text(update, context)

    elif flow == "program_edit":
        await program_edit_text(update, context)

    elif flow == "note":
        await note_text(update, context)

    elif flow == "contact":
        await contact_text(update, context)

    elif flow == "search":
        await search_text(update, context)

    else:
        await update.message.reply_text(
            "Оберіть дію:",
            reply_markup=home_keyboard()
        )


# =========================================================
# START
# =========================================================

async def start(update, context):
    context.user_data.clear()
    await show_home(update, context)


def main():
    init_db()

    app = Application.builder().token(TOKEN).defaults(Defaults(parse_mode=ParseMode.HTML)).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(callbacks))
    app.add_handler(MessageHandler(filters.PHOTO, photo_received))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_router))

    print("======================================")
    print("COACH BOT запущений.")
    print("Ctrl+C — зупинити.")
    print("======================================")

    app.run_polling()


if __name__ == "__main__":
    main()
from flask import Flask
import threading
import os

web_app = Flask(__name__)

@web_app.route('/')
def home():
    return "Bot is alive!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)

Thread(target=run_web).daemon = True
Thread().start()
