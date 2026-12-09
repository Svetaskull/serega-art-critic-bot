import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from persistent_storage import (
    LocalStorage,
    StorageNotFoundError,
    StorageIntegrityError,
    StorageConflictError,
    StorageUnavailableError,
    StorageConfigurationError,
)


class LocalStorageTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.storage = LocalStorage(self.directory)
        self.key = "mark_memory"
        self.path = self.directory / "mark_memory.json"

    def test_missing_document(self):
        with self.assertRaises(StorageNotFoundError):
            self.storage.read(self.key)

    def test_create_document(self):
        doc = self.storage.write(
            self.key, {"message": "test"}, None
        )
        self.assertEqual(doc.payload, {"message": "test"})
        self.assertTrue(self.path.exists())

    def test_read_after_write(self):
        written = self.storage.write(
            self.key, {"value": 1}, None
        )
        restored = self.storage.read(self.key)
        self.assertEqual(written, restored)

    def test_update_document(self):
        first = self.storage.write(
            self.key, {"value": 1}, None
        )
        second = self.storage.write(
            self.key, {"value": 2}, first.revision
        )
        self.assertNotEqual(first.revision, second.revision)
        self.assertEqual(second.payload, {"value": 2})

    def test_stale_revision(self):
        first = self.storage.write(
            self.key, {"value": 1}, None
        )
        self.storage.write(
            self.key, {"value": 2}, first.revision
        )
        with self.assertRaises(StorageConflictError):
            self.storage.write(
                self.key, {"value": 3}, first.revision
            )
        self.assertEqual(
            self.storage.read(self.key).payload,
            {"value": 2},
        )

    def test_existing_document_cannot_be_recreated(self):
        self.storage.write(self.key, {"value": 1}, None)
        with self.assertRaises(StorageConflictError):
            self.storage.write(self.key, {}, None)

    def test_key_order_preserved(self):
        payload = {"z": 1, "a": 2, "m": 3}
        self.storage.write(self.key, payload, None)
        self.assertEqual(
            list(self.storage.read(self.key).payload),
            ["z", "a", "m"],
        )

    def test_unicode_preserved(self):
        payload = {"text": "\u041c\u0430\u0440\u043a"}
        self.storage.write(self.key, payload, None)
        self.assertEqual(
            self.storage.read(self.key).payload,
            payload,
        )

    def test_corrupted_document(self):
        self.path.write_text("{broken", encoding="utf-8")
        with self.assertRaises(StorageIntegrityError):
            self.storage.read(self.key)

    def test_corrupted_document_cannot_be_overwritten(self):
        original = b"{broken"
        self.path.write_bytes(original)

        with self.assertRaises(StorageIntegrityError):
            self.storage.write(self.key, {}, None)

        self.assertEqual(self.path.read_bytes(), original)

    def test_invalid_encoding(self):
        self.path.write_bytes(b"\xff\xfe\xff")
        with self.assertRaises(StorageIntegrityError):
            self.storage.read(self.key)

    def test_read_failure(self):
        with patch.object(
            Path, "read_bytes", side_effect=PermissionError
        ):
            with self.assertRaises(StorageUnavailableError):
                self.storage.read(self.key)

    def test_failed_replace_preserves_original(self):
        first = self.storage.write(
            self.key, {"value": 1}, None
        )
        original = self.path.read_bytes()

        with patch(
            "persistent_storage.os.replace",
            side_effect=OSError("simulated failure"),
        ):
            with self.assertRaises(StorageUnavailableError):
                self.storage.write(
                    self.key, {"value": 2}, first.revision
                )

        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(
            list(self.directory.glob("*.tmp")), []
        )

    def test_concurrent_writers(self):
        first = self.storage.write(
            self.key, {"value": 0}, None
        )

        def writer(value):
            try:
                self.storage.write(
                    self.key,
                    {"value": value},
                    first.revision,
                )
                return "success"
            except StorageConflictError:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(writer, [1, 2]))

        self.assertCountEqual(
            results, ["success", "conflict"]
        )
        self.assertIn(
            self.storage.read(self.key).payload["value"],
            (1, 2),
        )

    def test_unknown_document(self):
        with self.assertRaises(StorageConfigurationError):
            self.storage.read("../unknown")


if __name__ == "__main__":
    unittest.main()
