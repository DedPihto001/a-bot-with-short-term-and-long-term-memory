from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


def build_chat_messages(
    history: list[dict[str, str]],
    facts: list[str],
    user_text: str,
) -> list[dict[str, str]]:
    """Собрать сообщения для Chat Completions из памяти бота.

    Долгая память (факты) уходит в системный промпт, короткая память
    (последние сообщения диалога) — в стандартный контекст user/assistant.
    """
    if history and history[-1]["role"] == "user" and history[-1]["content"] == user_text:
        history = history[:-1]

    system_parts = [
        "Ты — дружелюбный Telegram-бот с памятью. Отвечай на русском, "
        "кратко и по делу, учитывая контекст диалога."
    ]
    if facts:
        system_parts.append("Долгосрочные факты о пользователе:")
        system_parts.extend(f"- {fact}" for fact in facts)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": "\n".join(system_parts)}
    ]
    messages.extend(
        {"role": item["role"], "content": item["content"]} for item in history
    )
    messages.append({"role": "user", "content": user_text})
    return messages


class MemoryStore:
    def __init__(self, database_path: str | Path, short_memory_limit: int = 12) -> None:
        if short_memory_limit < 1:
            raise ValueError("short_memory_limit must be at least 1")

        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.short_memory_limit = short_memory_limit
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (user_id, content)
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS messages_by_user ON messages (user_id, id)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS facts_by_user ON facts (user_id, id)"
            )

    def add_message(self, user_id: int, role: str, content: str) -> None:
        if role not in {"user", "assistant"}:
            raise ValueError("role must be 'user' or 'assistant'")
        if not content:
            raise ValueError("content must not be empty")

        with self._connection() as connection:
            connection.execute(
                "INSERT INTO messages (user_id, role, content) VALUES (?, ?, ?)",
                (user_id, role, content),
            )
            connection.execute(
                """
                DELETE FROM messages
                WHERE user_id = ?
                  AND id NOT IN (
                      SELECT id FROM messages
                      WHERE user_id = ?
                      ORDER BY id DESC
                      LIMIT ?
                  )
                """,
                (user_id, user_id, self.short_memory_limit),
            )

    def get_recent_messages(self, user_id: int) -> list[dict[str, str]]:
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT role, content FROM (
                    SELECT id, role, content
                    FROM messages
                    WHERE user_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                )
                ORDER BY id ASC
                """,
                (user_id, self.short_memory_limit),
            ).fetchall()
        return [{"role": row["role"], "content": row["content"]} for row in rows]

    def add_fact(self, user_id: int, content: str) -> bool:
        fact = content.strip()
        if not fact:
            raise ValueError("fact must not be empty")

        with self._connection() as connection:
            cursor = connection.execute(
                "INSERT OR IGNORE INTO facts (user_id, content) VALUES (?, ?)",
                (user_id, fact),
            )
        return cursor.rowcount == 1

    def get_facts(self, user_id: int) -> list[str]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT content FROM facts WHERE user_id = ? ORDER BY id",
                (user_id,),
            ).fetchall()
        return [row["content"] for row in rows]

    def forget_fact(self, user_id: int, content: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM facts WHERE user_id = ? AND content = ?",
                (user_id, content.strip()),
            )
        return cursor.rowcount == 1

    def forget_fact_by_index(self, user_id: int, index: int) -> str | None:
        """Удалить факт по номеру (1-based, как в выводе /memory)."""
        if index < 1:
            return None
        with self._connection() as connection:
            row = connection.execute(
                """
                SELECT id, content FROM facts
                WHERE user_id = ?
                ORDER BY id
                LIMIT 1 OFFSET ?
                """,
                (user_id, index - 1),
            ).fetchone()
            if row is None:
                return None
            connection.execute("DELETE FROM facts WHERE id = ?", (row["id"],))
        return row["content"]
