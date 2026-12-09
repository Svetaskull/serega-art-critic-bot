import os
import unittest
from unittest.mock import MagicMock, patch

import psycopg

from persistent_storage import (
    PostgresStorage,
    StorageConfigurationError,
    StorageNotFoundError,
    StorageIntegrityError,
    StorageConflictError,
    StorageUnavailableError,
)


class PostgresStorageTests(unittest.TestCase):

    def setUp(self):
        self.storage = PostgresStorage("test-placeholder")
        self.key = "mark_memory"

        self.connection = MagicMock()
        self.cursor = MagicMock()

        self.connection.__enter__.return_value = self.connection
        self.connection.cursor.return_value.__enter__.return_value = (
            self.cursor
        )

        self.patcher = patch.object(
            self.storage,
            "_connect",
            return_value=self.connection,
        )

        self.connect = self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_missing_database_url(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(StorageConfigurationError):
                PostgresStorage()

    def test_read_document(self):
        self.cursor.fetchone.return_value = ('{"value":1}', 7)
        doc = self.storage.read(self.key)
        self.assertEqual(doc.payload, {"value": 1})
        self.assertEqual(doc.revision, 7)

    def test_read_key_order(self):
        self.cursor.fetchone.return_value = ('{"z":1,"a":2}', 1)
        doc = self.storage.read(self.key)
        self.assertEqual(list(doc.payload), ["z", "a"])

    def test_missing_document(self):
        self.cursor.fetchone.return_value = None
        with self.assertRaises(StorageNotFoundError):
            self.storage.read(self.key)

    def test_corrupted_document(self):
        self.cursor.fetchone.return_value = ('[]', 1)
        with self.assertRaises(StorageIntegrityError):
            self.storage.read(self.key)

    def test_create_document(self):
        self.cursor.fetchone.return_value = (1,)
        doc = self.storage.write(self.key, {"value": 1}, None)
        self.assertEqual(doc.revision, 1)
        sql, params = self.cursor.execute.call_args.args
        self.assertIn("ON CONFLICT (key) DO NOTHING", sql)
        self.assertEqual(params, (self.key, '{"value":1}'))

    def test_update_document(self):
        self.cursor.fetchone.return_value = (8,)
        doc = self.storage.write(self.key, {"value": 2}, 7)
        self.assertEqual(doc.revision, 8)
        sql, params = self.cursor.execute.call_args.args
        self.assertIn("AND revision = %s", sql)
        self.assertIn("revision = revision + 1", sql)
        self.assertEqual(params, ('{"value":2}', self.key, 7))

    def test_create_conflict(self):
        self.cursor.fetchone.return_value = None
        with self.assertRaises(StorageConflictError):
            self.storage.write(self.key, {}, None)

    def test_stale_revision(self):
        self.cursor.fetchone.return_value = None
        with self.assertRaises(StorageConflictError):
            self.storage.write(self.key, {}, 7)

    def test_invalid_revision(self):
        for revision in (0, -1, True, "1", 1.5, 2**63):
            with self.subTest(revision=revision):
                with self.assertRaises(StorageConfigurationError):
                    self.storage.write(self.key, {}, revision)

        self.connect.assert_not_called()

    def test_invalid_payload(self):
        with self.assertRaises(StorageIntegrityError):
            self.storage.write(self.key, [], None)
        self.connect.assert_not_called()

    def test_unknown_key(self):
        with self.assertRaises(StorageConfigurationError):
            self.storage.read("unknown")
        self.connect.assert_not_called()

    def test_connection_failure(self):
        self.connect.side_effect = StorageUnavailableError(
            "Cannot connect"
        )
        with self.assertRaises(StorageUnavailableError):
            self.storage.read(self.key)

    def test_read_query_failure(self):
        self.cursor.execute.side_effect = psycopg.OperationalError(
            "simulated database failure"
        )
        with self.assertRaises(StorageUnavailableError):
            self.storage.read(self.key)

    def test_write_query_failure(self):
        self.cursor.execute.side_effect = psycopg.OperationalError(
            "simulated database failure"
        )
        with self.assertRaises(StorageUnavailableError):
            self.storage.write(self.key, {}, None)

    def test_commit_failure(self):
        self.cursor.fetchone.return_value = (1,)
        self.connection.__exit__.side_effect = (
            psycopg.OperationalError("simulated commit failure")
        )
        with self.assertRaises(StorageUnavailableError):
            self.storage.write(self.key, {}, None)

        self.connect.assert_called_once()
        self.cursor.execute.assert_called_once()

    def test_sensitive_error_not_exposed(self):
        self.cursor.execute.side_effect = psycopg.OperationalError(
            "password=secret-test-value"
        )
        with self.assertRaises(StorageUnavailableError) as error:
            self.storage.read(self.key)

        self.assertNotIn("secret-test-value", str(error.exception))


class PostgresSSLTests(unittest.TestCase):

    @patch("psycopg.connect")
    def test_ssl_verification_required(self, connect):
        PostgresStorage("test-placeholder")._connect()
        self.assertEqual(
            connect.call_args.kwargs["sslmode"],
            "verify-full",
        )

    @patch("psycopg.connect")
    def test_default_system_certificate(self, connect):
        with patch.dict(os.environ, {}, clear=True):
            PostgresStorage("test-placeholder")._connect()

        self.assertEqual(
            connect.call_args.kwargs["sslrootcert"],
            "system",
        )

    @patch("psycopg.connect")
    def test_custom_certificate(self, connect):
        with patch.dict(os.environ, {
            "DATABASE_SSL_ROOT_CERT": "custom-ca.crt"
        }):
            PostgresStorage("test-placeholder")._connect()

        self.assertEqual(
            connect.call_args.kwargs["sslrootcert"],
            "custom-ca.crt",
        )

    @patch("psycopg.connect")
    def test_no_insecure_fallback(self, connect):
        connect.side_effect = psycopg.OperationalError(
            "certificate verify failed"
        )

        with self.assertRaises(StorageUnavailableError):
            PostgresStorage("test-placeholder")._connect()

        connect.assert_called_once()
        self.assertEqual(
            connect.call_args.kwargs["sslmode"],
            "verify-full",
        )


if __name__ == "__main__":
    unittest.main()
