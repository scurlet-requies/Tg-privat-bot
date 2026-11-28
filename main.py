# ====================== ОДИН ФАЙЛ — ВЕСЬ БОТ ======================

import logging
import asyncio
import sqlite3
import time
from pathlib import Path

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery, PreCheckoutQuery, LabeledPrice, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

# ====================== НАСТРОЙКИ ======================

BOT_TOKEN = "8734049745:AAFQTLuJBvZU9JMTAB6nxh0mjfqlAs0E3LI"
ADMIN_IDS = [9066058099]

# =====================================================
# ⬇️⬇️⬇️  СЮДА ДОБАВЛЯЙ ПРИВАТЫ  ⬇️⬇️⬇️
# =====================================================

PRIVATES = [

    {
        "id": "mirika",
        "name": "Приват Мирика",
        "price_owner": 75,          # сколько платит владельцу
        "price_admin": 10,          # сколько платит тебе
        "owner_username": "Xqwxy",  # юзернейм владельца
        "owner_id": 0,              # ID владельца (поставь обязательно)
        "invite_link": "https://t.me/+apjMcrUWmecyNzA6",
        "description": "Приват Мирика"
    },

]

PRIVATES_BY_ID = {p["id"]: p for p in PRIVATES}

# ====================== БАЗА ДАННЫХ ======================

DB_PATH = Path(__file__).parent / "payments.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                private_id TEXT NOT NULL,
                pay_type TEXT NOT NULL,          -- 'owner' или 'admin'
                amount INTEGER NOT NULL,
                charge_id TEXT UNIQUE,
                created_at REAL NOT NULL,
                UNIQUE(user_id, private_id, pay_type)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                first_seen REAL
            )
        """)
        conn.commit()


def save_user(user_id: int, username: str | None, full_name: str):
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO users (user_id, username, full_name, first_seen)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name
            """,
            (user_id, username or "", full_name or "", time.time())
        )
        conn.commit()


def mark_paid(user_id: int, private_id: str, pay_type: str, amount: int, charge_id: str):
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO payments (user_id, private_id, pay_type, amount, charge_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, private_id, pay_type) DO UPDATE SET
                amount = excluded.amount,
                charge_id = excluded.charge_id,
                created_at = excluded.created_at
            """,
            (user_id, private_id, pay_type, amount, charge_id, time.time())
        )
        conn.commit()


def is_paid(user_id: int, private_id: str, pay_type: str) -> bool:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT 1 FROM payments WHERE user_id = ? AND private_id = ? AND pay_type = ?",
            (user_id, private_id, pay_type)
        ).fetchone()
        return row is not None


def is_fully_paid(user_id: int, private_id: str) -> bool:
    return is_paid(user_id, private_id, "owner") and is_paid(user_id, private_id, "admin")


# ====================== КЛАВИАТУРЫ ======================

def main_menu_kb() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if not PRIVATES:
        builder.button(text="⏳ Приваты пока не добавлены", callback_data="none")
    else:
        for p in PRIVATES:
            total = p["price_owner"] + p["price_admin"]
            builder.button(
                text=f"{p['name']} — {total} ⭐",
                callback_data=f"select:{p['id']}"
            )
    builder.adjust(1)
    return builder.as_markup()


def private_menu_kb(private_id: str, price_owner: int, price_admin: int, owner_username: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text=f"💰 {price_owner} ⭐ владельцу",
        callback_data=f"pay:{private_id}:owner"
    )
    builder.button(
        text=f"💰 {price_admin} ⭐ (комиссия)",
        callback_data=f"pay:{private_id}:admin"
    )
    builder.button(
        text="✅ Готово",
        callback_data=f"ready:{private_id}"
    )
    builder.button(
        text="◀️ Назад к выбору",
        callback_data="back_to_menu"
    )
    builder.adjust(1)
    return builder.as_markup()


def after_payment_kb(private_id: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✅ Готово — получить ссылку", callback_data=f"ready:{private_id}")
    builder.button(text="◀️ В меню", callback_data="back_to_menu")
    builder.adjust(1)
    return builder.as_markup()


# ====================== ТЕКСТЫ ======================

WELCOME_TEXT = """
🌟 <b>Добро пожаловать в проводник приватов!</b>

Здесь ты можешь выбрать закрытый канал / чат и получить к нему доступ.

<b>Как это работает:</b>
1️⃣ Выбери приват
2️⃣ Оплати <b>две</b> кнопки (владельцу + комиссия)
3️⃣ Нажми «Готово»
4️⃣ Получи ссылку и подай заявку

⚡️ Без обеих оплат ссылка не выдаётся.
"""

PRIVATE_CARD = """
{name}

{description}

💰 Владельцу: <b>{price_owner} ⭐</b>
💰 Комиссия: <b>{price_admin} ⭐</b>

Сначала оплати <b>обе</b> кнопки, потом нажми «Готово».
"""

# ====================== ХЕНДЛЕРЫ ======================

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)
router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    user = message.from_user
    save_user(user.id, user.username, user.full_name)

    text = WELCOME_TEXT
    if not PRIVATES:
        text += "\n\n⏳ <i>Приваты пока не добавлены.</i>"

    await message.answer(text, reply_markup=main_menu_kb(), parse_mode=ParseMode.HTML)


@router.callback_query(F.data == "back_to_menu")
async def back_to_menu(callback: CallbackQuery):
    text = WELCOME_TEXT
    if not PRIVATES:
        text += "\n\n⏳ <i>Приваты пока не добавлены.</i>"
    await callback.message.edit_text(text, reply_markup=main_menu_kb(), parse_mode=ParseMode.HTML)
    await callback.answer()


@router.callback_query(F.data == "none")
async def none_callback(callback: CallbackQuery):
    await callback.answer("Приваты ещё не добавлены", show_alert=True)


@router.callback_query(F.data.startswith("select:"))
async def select_private(callback: CallbackQuery):
    private_id = callback.data.split(":")[1]
    private = PRIVATES_BY_ID.get(private_id)
    if not private:
        await callback.answer("Приват не найден", show_alert=True)
        return

    text = PRIVATE_CARD.format(
        name=private["name"],
        description=private.get("description", ""),
        price_owner=private["price_owner"],
        price_admin=private["price_admin"]
    )
    await callback.message.edit_text(
        text,
        reply_markup=private_menu_kb(
            private_id,
            private["price_owner"],
            private["price_admin"],
            private["owner_username"]
        ),
        parse_mode=ParseMode.HTML
    )
    await callback.answer()


@router.callback_query(F.data.startswith("pay:"))
async def process_pay(callback: CallbackQuery, bot: Bot):
    parts = callback.data.split(":")
    private_id = parts[1]
    pay_type = parts[2]  # owner или admin

    private = PRIVATES_BY_ID.get(private_id)
    if not private:
        await callback.answer("Приват не найден", show_alert=True)
        return

    user_id = callback.from_user.id

    if is_paid(user_id, private_id, pay_type):
        await callback.answer("Ты уже оплатил эту часть ✅", show_alert=True)
        return

    amount = private["price_owner"] if pay_type == "owner" else private["price_admin"]
    label = "владельцу" if pay_type == "owner" else "комиссия"

    payload = f"{user_id}:{private_id}:{pay_type}"
    prices = [LabeledPrice(label=f"{private['name']} ({label})", amount=amount)]

    try:
        await bot.send_invoice(
            chat_id=user_id,
            title=f"{private['name']} — {label}",
            description=f"Оплата {amount} ⭐ ({label})",
            payload=payload,
            provider_token="",
            currency="XTR",
            prices=prices
        )
        await callback.answer("Счёт отправлен ⭐")
    except Exception as e:
        logger.error(f"Ошибка инвойса: {e}")
        await callback.answer("Ошибка при создании счёта", show_alert=True)


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def successful_payment_handler(message: Message, bot: Bot):
    payment = message.successful_payment
    payload = payment.invoice_payload

    try:
        user_id_str, private_id, pay_type = payload.split(":")
        user_id = int(user_id_str)
    except Exception:
        logger.error(f"Неверный payload: {payload}")
        await message.answer("Ошибка обработки платежа")
        return

    private = PRIVATES_BY_ID.get(private_id)
    if not private:
        await message.answer("Приват не найден")
        return

    mark_paid(user_id, private_id, pay_type, payment.total_amount, payment.telegram_payment_charge_id)

    part_name = "владельцу" if pay_type == "owner" else "комиссия"
    await message.answer(
        f"✅ Оплачено <b>{payment.total_amount} ⭐</b> ({part_name})\n\n"
        f"Теперь оплати вторую часть (если ещё не оплатил) и нажми «Готово».",
        parse_mode=ParseMode.HTML
    )

    # Уведомление админу
    user = message.from_user
    admin_text = (
        f"💰 Оплата ({part_name})\n\n"
        f"Пользователь: {user.full_name} (@{user.username or 'нет'})\n"
        f"ID: <code>{user.id}</code>\n"
        f"Приват: {private['name']}\n"
        f"Сумма: {payment.total_amount} ⭐"
    )
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(admin_id, admin_text, parse_mode=ParseMode.HTML)
        except Exception:
            pass


@router.callback_query(F.data.startswith("ready:"))
async def process_ready(callback: CallbackQuery, bot: Bot):
    private_id = callback.data.split(":")[1]
    private = PRIVATES_BY_ID.get(private_id)
    if not private:
        await callback.answer("Приват не найден", show_alert=True)
        return

    user = callback.from_user

    if not is_fully_paid(user.id, private_id):
        missing = []
        if not is_paid(user.id, private_id, "owner"):
            missing.append("владельцу")
        if not is_paid(user.id, private_id, "admin"):
            missing.append("комиссию")
        await callback.answer(
            f"❌ Сначала оплати: {', '.join(missing)}",
            show_alert=True
        )
        return

    link = private.get("invite_link", "")
    if not link:
        await callback.message.answer("⚠️ Ссылка ещё не настроена.")
        await callback.answer()
        return

    await callback.message.answer(
        f"🎉 <b>Готово!</b>\n\n"
        f"Вот ссылка на <b>{private['name']}</b>:\n\n"
        f"👉 {link}\n\n"
        f"1. Перейди по ссылке\n"
        f"2. Нажми «Подать заявку»\n"
        f"3. Владелец примет тебя\n\n"
        f"Спасибо!",
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True
    )
    await callback.answer("Ссылка отправлена!")

    # Уведомление владельцу
    owner_id = private.get("owner_id")
    if owner_id and owner_id != 0:
        try:
            await bot.send_message(
                owner_id,
                f"📥 Новая заявка в приват <b>{private['name']}</b>\n\n"
                f"Пользователь: {user.full_name}\n"
                f"@{user.username or 'нет'} | <code>{user.id}</code>\n\n"
                f"Он оплатил и сейчас подаст заявку. Прими его 🙏",
                parse_mode=ParseMode.HTML
            )
        except Exception as e:
            logger.warning(f"Не удалось уведомить владельца: {e}")

    # Уведомление админу
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"✅ Пользователь полностью оплатил и получил ссылку\n\n"
                f"{user.full_name} (@{user.username or 'нет'}) — <code>{user.id}</code>\n"
                f"Приват: {private['name']}",
                parse_mode=ParseMode.HTML
            )
        except Exception:
            pass


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM payments").fetchone()[0]
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    await message.answer(f"📊 Статистика:\nОплат: {total}\nПользователей: {users}")


# ====================== ЗАПУСК ======================

async def main():
    init_db()
    bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)
    logger.info("Бот успешно запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
