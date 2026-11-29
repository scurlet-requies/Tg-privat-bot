import asyncio
import logging
from datetime import datetime

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.types import (
    Message, BusinessConnection, BusinessMessagesDeleted,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove
)
from aiogram.filters import CommandStart, Command
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties

# ====================== НАСТРОЙКИ ======================
BOT_TOKEN = "9236807733:AAEt_V9JXkir831xhNWKjBB70OTD_AXlotM"
OWNER_ID = 9066058099
DB_PATH = "zatretm.db"
# =======================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher()

# ---------- Клавиатура ----------
def main_keyboard():
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📋 Статус"), KeyboardButton(text="📖 Инструкция")],
            [KeyboardButton(text="🔄 Перезапустить")]
        ],
        resize_keyboard=True
    )

# ---------- База данных ----------
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS connections (
                business_connection_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                user_chat_id INTEGER,
                is_enabled INTEGER DEFAULT 1,
                connected_at TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                chat_id INTEGER,
                message_id INTEGER,
                business_connection_id TEXT,
                from_user_id INTEGER,
                from_user_name TEXT,
                text TEXT,
                date TEXT,
                PRIMARY KEY (chat_id, message_id)
            )
        """)
        await db.commit()

# ---------- /start ----------
@dp.message(CommandStart())
async def cmd_start(message: Message):
    me = await bot.get_me()
    text = (
        f"<b>Zatretm</b>\n\n"
        f"Бот отслеживает удалённые и отредактированные сообщения в личных чатах.\n\n"
        f"<b>Подключение:</b>\n"
        f"1. Открой настройки Telegram\n"
        f"2. Перейди в раздел <b>Чат-боты</b> (Автоматизация чатов)\n"
        f"3. Добавь бота <code>@{me.username}</code>\n"
        f"4. Выбери нужные чаты\n\n"
        f"После подключения уведомления будут приходить сюда."
    )
    await message.answer(text, reply_markup=main_keyboard())

# ---------- Меню ----------
@dp.message(F.text == "📋 Статус")
async def status_handler(message: Message):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM connections WHERE user_id = ? AND is_enabled = 1",
            (message.from_user.id,)
        ) as cursor:
            count = (await cursor.fetchone())[0]

    if count > 0:
        await message.answer("✅ Бот подключён и работает.")
    else:
        await message.answer("❌ Бот пока не подключён.\nНажми «📖 Инструкция».")

@dp.message(F.text == "📖 Инструкция")
async def instruction_handler(message: Message):
    me = await bot.get_me()
    text = (
        "<b>Как подключить бота:</b>\n\n"
        "1. Открой <b>Настройки</b> Telegram\n"
        "2. Найди раздел <b>Чат-боты</b> или <b>Автоматизация чатов</b>\n"
        "3. Нажми «Добавить бота» и введи:\n"
        f"<code>@{me.username}</code>\n"
        "4. Выбери чаты, которые разрешаешь отслеживать\n"
        "5. Подтверди подключение\n\n"
        "После этого бот начнёт работать."
    )
    await message.answer(text)

@dp.message(F.text == "🔄 Перезапустить")
async def restart_handler(message: Message):
    await message.answer("Меню обновлено.", reply_markup=main_keyboard())

# ---------- Business Connection ----------
@dp.business_connection()
async def on_business_connection(conn: BusinessConnection):
    async with aiosqlite.connect(DB_PATH) as db:
        if conn.is_enabled:
            await db.execute("""
                INSERT OR REPLACE INTO connections
                (business_connection_id, user_id, user_chat_id, is_enabled, connected_at)
                VALUES (?, ?, ?, 1, ?)
            """, (conn.id, conn.user.id, conn.user_chat_id, datetime.now().isoformat()))
            await db.commit()

            try:
                await bot.send_message(
                    conn.user_chat_id,
                    "✅ <b>Подключение успешно</b>\n\nБот активирован. Уведомления об удалениях и правках будут приходить сюда.",
                    reply_markup=main_keyboard()
                )
            except Exception as e:
                logger.error(f"Не удалось отправить сообщение о подключении: {e}")
        else:
            await db.execute(
                "UPDATE connections SET is_enabled = 0 WHERE business_connection_id = ?",
                (conn.id,)
            )
            await db.commit()

# ---------- Новые сообщения ----------
@dp.business_message()
async def on_business_message(message: Message):
    if not message.from_user:
        return

    text = message.text or message.caption or "[медиа]"
    name = message.from_user.full_name or "Неизвестный"

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            INSERT OR REPLACE INTO messages
            (chat_id, message_id, business_connection_id, from_user_id, from_user_name, text, date)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            message.chat.id,
            message.message_id,
            message.business_connection_id,
            message.from_user.id,
            name,
            text,
            datetime.now().isoformat()
        ))
        await db.commit()

# ---------- Редактирование ----------
@dp.edited_business_message()
async def on_edited(message: Message):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT text, from_user_name, business_connection_id FROM messages WHERE chat_id = ? AND message_id = ?",
            (message.chat.id, message.message_id)
        ) as cursor:
            row = await cursor.fetchone()

        if not row:
            return

        old_text, name, conn_id = row
        new_text = message.text or message.caption or "[медиа]"

        await db.execute(
            "UPDATE messages SET text = ? WHERE chat_id = ? AND message_id = ?",
            (new_text, message.chat.id, message.message_id)
        )
        await db.commit()

        async with db.execute(
            "SELECT user_chat_id FROM connections WHERE business_connection_id = ? AND is_enabled = 1",
            (conn_id,)
        ) as cursor:
            conn = await cursor.fetchone()

        if not conn:
            return

        text = (
            f"✏️ <b>Сообщение изменено</b>\n\n"
            f"<b>От:</b> {name}\n"
            f"<b>Чат:</b> <code>{message.chat.id}</code>\n\n"
            f"<b>Было:</b>\n{old_text}\n\n"
            f"<b>Стало:</b>\n{new_text}"
        )
        try:
            await bot.send_message(conn[0], text)
        except Exception as e:
            logger.error(f"Ошибка отправки уведомления об редактировании: {e}")

# ---------- Удаление ----------
@dp.deleted_business_messages()
async def on_deleted(event: BusinessMessagesDeleted):
    async with aiosqlite.connect(DB_PATH) as db:
        for msg_id in event.message_ids:
            async with db.execute(
                "SELECT text, from_user_name, business_connection_id FROM messages WHERE chat_id = ? AND message_id = ?",
                (event.chat.id, msg_id)
            ) as cursor:
                row = await cursor.fetchone()

            if not row:
                continue

            text, name, conn_id = row

            async with db.execute(
                "SELECT user_chat_id FROM connections WHERE business_connection_id = ? AND is_enabled = 1",
                (conn_id,)
            ) as cursor:
                conn = await cursor.fetchone()

            if not conn:
                continue

            notify = (
                f"🗑 <b>Сообщение удалено</b>\n\n"
                f"<b>От:</b> {name}\n"
                f"<b>Чат:</b> <code>{event.chat.id}</code>\n\n"
                f"<b>Текст:</b>\n{text}"
            )
            try:
                await bot.send_message(conn[0], notify)
            except Exception as e:
                logger.error(f"Ошибка отправки уведомления об удалении: {e}")

# ---------- Запуск ----------
async def main():
    await init_db()
    logger.info("Бот запущен")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Бот остановлен")
