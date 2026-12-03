import tempfile
import unittest
from pathlib import Path

from memory import MemoryStore, build_chat_messages


class MemoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "memory.sqlite3"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_short_memory_is_capped_and_isolated_per_user(self) -> None:
        store = MemoryStore(self.database_path, short_memory_limit=2)
        store.add_message(1, "user", "старое")
        store.add_message(1, "assistant", "ответ")
        store.add_message(1, "user", "новое")
        store.add_message(2, "user", "другой пользователь")

        self.assertEqual(
            store.get_recent_messages(1),
            [
                {"role": "assistant", "content": "ответ"},
                {"role": "user", "content": "новое"},
            ],
        )
        self.assertEqual(
            store.get_recent_messages(2),
            [{"role": "user", "content": "другой пользователь"}],
        )

    def test_long_term_facts_persist_and_can_be_removed(self) -> None:
        store = MemoryStore(self.database_path)
        self.assertTrue(store.add_fact(1, "  Люблю чай  "))
        self.assertFalse(store.add_fact(1, "Люблю чай"))

        reopened_store = MemoryStore(self.database_path)
        self.assertEqual(reopened_store.get_facts(1), ["Люблю чай"])
        self.assertTrue(reopened_store.forget_fact(1, "Люблю чай"))
        self.assertEqual(reopened_store.get_facts(1), [])

    def test_forget_fact_by_index(self) -> None:
        store = MemoryStore(self.database_path)
        store.add_fact(1, "первый")
        store.add_fact(1, "второй")
        store.add_fact(1, "третий")

        self.assertEqual(store.forget_fact_by_index(1, 2), "второй")
        self.assertEqual(store.get_facts(1), ["первый", "третий"])
        self.assertIsNone(store.forget_fact_by_index(1, 5))
        self.assertIsNone(store.forget_fact_by_index(1, 0))


class BuildChatMessagesTests(unittest.TestCase):
    def test_facts_go_to_system_and_history_is_preserved(self) -> None:
        history = [
            {"role": "user", "content": "Меня зовут Максим"},
            {"role": "assistant", "content": "Приятно познакомиться!"},
        ]
        messages = build_chat_messages(history, ["Предпочитает чай"], "Что я люблю пить?")

        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("Предпочитает чай", messages[0]["content"])
        self.assertEqual(messages[1:3], history)
        self.assertEqual(messages[-1], {"role": "user", "content": "Что я люблю пить?"})

    def test_current_message_is_not_duplicated_from_history(self) -> None:
        history = [{"role": "user", "content": "текущее сообщение"}]
        messages = build_chat_messages(history, [], "текущее сообщение")
        user_messages = [m for m in messages if m["role"] == "user"]
        self.assertEqual(user_messages, [{"role": "user", "content": "текущее сообщение"}])

    def test_empty_facts_and_history(self) -> None:
        messages = build_chat_messages([], [], "привет")
        self.assertEqual(len(messages), 2)
        self.assertEqual(messages[-1]["content"], "привет")


if __name__ == "__main__":
    unittest.main()
