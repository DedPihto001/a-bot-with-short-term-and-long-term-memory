import tempfile
import unittest
from pathlib import Path

from memory import MemoryStore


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


if __name__ == "__main__":
    unittest.main()
