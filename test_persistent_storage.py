import os
import unittest
from unittest.mock import patch

from persistent_storage import (
    DOCUMENT_KEYS,
    StorageConfigurationError,
    StorageIntegrityError,
    validate_key,
    get_backend,
    encode_payload,
    decode_payload,
)


class StorageFoundationTests(unittest.TestCase):

    def test_document_registry(self):
        self.assertEqual(len(DOCUMENT_KEYS), 10)

    def test_known_keys(self):
        for key in DOCUMENT_KEYS:
            self.assertEqual(validate_key(key), key)

    def test_unknown_key(self):
        with self.assertRaises(StorageConfigurationError):
            validate_key("unknown_document")

    def test_default_backend(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(get_backend(), "local")

    def test_postgres_backend(self):
        with patch.dict(os.environ, {
            "STORAGE_BACKEND": "postgres",
            "DATABASE_URL": "test-placeholder",
        }, clear=True):
            self.assertEqual(get_backend(), "postgres")

    def test_missing_database_url(self):
        with patch.dict(os.environ, {
            "STORAGE_BACKEND": "postgres",
        }, clear=True):
            with self.assertRaises(StorageConfigurationError):
                get_backend()

    def test_invalid_backend(self):
        with patch.dict(os.environ, {
            "STORAGE_BACKEND": "unknown",
        }, clear=True):
            with self.assertRaises(StorageConfigurationError):
                get_backend()

    def test_unicode_roundtrip(self):
        payload = {"text": "\u041c\u0430\u0440\u043a"}
        self.assertEqual(
            decode_payload(encode_payload(payload)),
            payload,
        )

    def test_key_order(self):
        payload = {"z": 1, "a": 2, "m": 3}
        restored = decode_payload(encode_payload(payload))
        self.assertEqual(list(restored), ["z", "a", "m"])

    def test_nested_key_order(self):
        payload = {"memory": {"z": 1, "a": 2}}
        restored = decode_payload(encode_payload(payload))
        self.assertEqual(list(restored["memory"]), ["z", "a"])

    def test_invalid_json(self):
        with self.assertRaises(StorageIntegrityError):
            decode_payload("{broken")

    def test_invalid_document_type(self):
        for value in ([], None, 42, "text"):
            with self.subTest(value=value):
                with self.assertRaises(StorageIntegrityError):
                    encode_payload(value)

    def test_invalid_stored_type(self):
        for raw in ("[]", "null", "42", '"text"'):
            with self.subTest(raw=raw):
                with self.assertRaises(StorageIntegrityError):
                    decode_payload(raw)

    def test_nonfinite_numbers(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                with self.assertRaises(StorageIntegrityError):
                    encode_payload({"value": value})

    def test_invalid_stored_numbers(self):
        with self.assertRaises(StorageIntegrityError):
            decode_payload('{"value": NaN}')

    def test_empty_document(self):
        self.assertEqual(decode_payload(encode_payload({})), {})


if __name__ == "__main__":
    unittest.main()
