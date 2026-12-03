import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from llm import LLMClient
from memory import MemoryStore, build_chat_messages


PROJECT_DIR = Path(__file__).resolve().parent
TELEGRAM_MESSAGE_LIMIT = 3900

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


NO_LLM_RESPONSE = (
    "Запомнил в короткой памяти. Чтобы я отвечал осмысленно, задайте "
    "OPENAI_API_KEY в .env. Сохранить это надолго: /remember <факт>. "
    "Посмотреть память: /memory."
)


def build_memory_text(store: MemoryStore, user_id: int) -> str:
    recent = store.get_recent_messages(user_id)
    facts = store.get_facts(user_id)
    sections = ["Короткая память (последние сообщения):"]

    if recent:
        sections.extend(
            f"{'Вы' if item['role'] == 'user' else 'Бот'}: {item['content']}"
            for item in recent
        )
    else:
        sections.append("Пока пуста.")

    sections.append("\nДолгая память (сохранённые факты):")
    if facts:
        sections.extend(f"{number}. {fact}" for number, fact in enumerate(facts, start=1))
        sections.append("\nУдалить факт: /forget <номер> или /forget <точный текст>")
    else:
        sections.append("Пока пуста. Добавьте факт командой /remember.")

    text = "\n".join(sections)
    if len(text.encode("utf-16-le")) // 2 > TELEGRAM_MESSAGE_LIMIT:
        text = _truncate_telegram_text(text, TELEGRAM_MESSAGE_LIMIT)
    return text


def _truncate_telegram_text(text: str, max_units: int) -> str:
    suffix = "\n… (показана только часть памяти)"
    available_units = max_units - len(suffix.encode("utf-16-le")) // 2
    result: list[str] = []
    units = 0
    for character in text:
        character_units = 2 if ord(character) > 0xFFFF else 1
        if units + character_units > available_units:
            break
        result.append(character)
        units += character_units
    return "".join(result) + suffix


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message is not None:
        await update.effective_message.reply_text(
            "Привет! Я отвечаю с учётом нашей переписки и помню важные "
            "факты о вас.\n\n"
            "Обычное сообщение — поговорить со мной.\n"
            "/remember <факт> — сохранить факт надолго.\n"
            "/memory — посмотреть обе памяти.\n"
            "/forget <номер или текст> — удалить сохранённый факт."
        )


async def remember(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None:
        return

    fact = " ".join(context.args).strip()
    if not fact:
        await message.reply_text("Укажите факт: /remember Я предпочитаю чай")
        return

    store: MemoryStore = context.application.bot_data["memory_store"]
    added = store.add_fact(user.id, fact)
    response = "Факт сохранён в долгую память." if added else "Этот факт уже сохранён."
    await message.reply_text(response)


async def show_memory(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None:
        return

    store: MemoryStore = context.application.bot_data["memory_store"]
    await message.reply_text(build_memory_text(store, user.id))


async def forget(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None:
        return

    store: MemoryStore = context.application.bot_data["memory_store"]
    query = " ".join(context.args).strip()
    if not query:
        await message.reply_text(
            "Укажите номер факта из /memory или его точный текст: /forget 2"
        )
        return

    if query.isdigit():
        removed_fact = store.forget_fact_by_index(user.id, int(query))
        if removed_fact is None:
            await message.reply_text("Факта с таким номером нет. Список: /memory")
        else:
            await message.reply_text(f"Удалил факт: {removed_fact}")
        return

    removed = store.forget_fact(user.id, query)
    response = "Факт удалён из долгой памяти." if removed else "Такой факт не найден."
    await message.reply_text(response)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or not message.text:
        return

    store: MemoryStore = context.application.bot_data["memory_store"]
    llm: LLMClient = context.application.bot_data["llm_client"]

    history = store.get_recent_messages(user.id)
    facts = store.get_facts(user.id)
    store.add_message(user.id, "user", message.text)

    response = None
    if llm.available:
        response = llm.generate(build_chat_messages(history, facts, message.text))
    if response is None:
        response = NO_LLM_RESPONSE

    store.add_message(user.id, "assistant", response)
    await message.reply_text(response)


def main() -> None:
    load_dotenv(PROJECT_DIR / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Не задан TELEGRAM_BOT_TOKEN. Создайте .env по образцу .env.example."
        )

    short_memory_limit = int(os.getenv("SHORT_MEMORY_LIMIT", "10"))
    database_path = Path(os.getenv("MEMORY_DB_PATH", "data/memory.sqlite3"))
    if not database_path.is_absolute():
        database_path = PROJECT_DIR / database_path

    store = MemoryStore(database_path, short_memory_limit)
    llm_client = LLMClient()

    application = Application.builder().token(token).build()
    application.bot_data["memory_store"] = store
    application.bot_data["llm_client"] = llm_client

    private_chat = filters.ChatType.PRIVATE
    application.add_handler(CommandHandler("start", start, filters=private_chat))
    application.add_handler(
        CommandHandler("remember", remember, filters=private_chat)
    )
    application.add_handler(CommandHandler("memory", show_memory, filters=private_chat))
    application.add_handler(CommandHandler("forget", forget, filters=private_chat))
    application.add_handler(
        MessageHandler(
            private_chat & filters.TEXT & ~filters.COMMAND,
            handle_text,
        )
    )

    logger.info("Starting Telegram bot with SQLite memory at %s", database_path)
    application.run_polling()


if __name__ == "__main__":
    main()
