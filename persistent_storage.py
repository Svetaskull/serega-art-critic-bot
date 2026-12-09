"""Persistent storage foundation for Frankenstein Lab."""

import json
import os
from dataclasses import dataclass
from typing import Any


DOCUMENT_KEYS = frozenset({
    "furia_memory",
    "furia_coach_memory",
    "mark_memory",
    "lab_settings",
    "lab_activity",
    "lab_analytics",
    "lab_costs",
    "lab_access",
    "lab_testers",
    "lab_diagnostics",
})


class StorageError(RuntimeError):
    """Base persistent storage error."""


class StorageConfigurationError(StorageError):
    """Invalid storage configuration."""


class StorageUnavailableError(StorageError):
    """Storage cannot be reached."""


class StorageIntegrityError(StorageError):
    """Stored document is invalid."""


class StorageConflictError(StorageError):
    """Document revision has changed."""


class StorageNotFoundError(StorageError):
    """Required document does not exist."""


@dataclass(frozen=True)
class Document:
    key: str
    payload: dict[str, Any]
    revision: int


def validate_key(key: str) -> str:
    if key not in DOCUMENT_KEYS:
        raise StorageConfigurationError("Unknown document key")
    return key


def get_backend() -> str:
    backend = os.getenv("STORAGE_BACKEND", "local").strip().lower()

    if backend not in ("local", "postgres"):
        raise StorageConfigurationError("Invalid storage backend")

    if backend == "postgres" and not os.getenv("DATABASE_URL", "").strip():
        raise StorageConfigurationError("DATABASE_URL is required")

    return backend


def encode_payload(payload: dict[str, Any]) -> str:
    if not isinstance(payload, dict):
        raise StorageIntegrityError("Document must be a JSON object")

    try:
        return json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, OverflowError):
        raise StorageIntegrityError("Invalid document payload") from None


def decode_payload(raw: str) -> dict[str, Any]:
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        raise StorageIntegrityError("Invalid stored JSON") from None

    if not isinstance(payload, dict):
        raise StorageIntegrityError("Document must be a JSON object")

    encode_payload(payload)
    return payload


from pathlib import Path
import tempfile
import threading
import hashlib


class LocalStorage:
    """Atomic local JSON document storage."""

    _lock = threading.RLock()

    def __init__(self, directory):
        self.directory = Path(directory)

    def _path(self, key):
        return self.directory / f"{validate_key(key)}.json"

    @staticmethod
    def _revision(raw):
        digest = hashlib.sha256(raw).digest()
        return int.from_bytes(digest, "big")

    def read(self, key):
        path = self._path(key)

        with self._lock:
            try:
                raw = path.read_bytes()
            except FileNotFoundError:
                raise StorageNotFoundError(
                    "Document does not exist"
                ) from None
            except OSError:
                raise StorageUnavailableError(
                    "Cannot read local document"
                ) from None

            try:
                text = raw.decode("utf-8-sig")
            except UnicodeError:
                raise StorageIntegrityError(
                    "Invalid document encoding"
                ) from None

            return Document(
                key=key,
                payload=decode_payload(text),
                revision=self._revision(raw),
            )

    def write(self, key, payload, expected_revision):
        path = self._path(key)
        raw = encode_payload(payload).encode("utf-8")

        with self._lock:
            try:
                current = self.read(key)
                current_revision = current.revision
            except StorageNotFoundError:
                current_revision = None

            if current_revision != expected_revision:
                raise StorageConflictError(
                    "Document revision conflict"
                )

            temporary = None

            try:
                self.directory.mkdir(
                    parents=True,
                    exist_ok=True,
                )

                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=self.directory,
                    prefix=f".{key}.",
                    suffix=".tmp",
                    delete=False,
                ) as file:
                    temporary = Path(file.name)
                    file.write(raw)
                    file.flush()
                    os.fsync(file.fileno())

                os.replace(temporary, path)

            except OSError:
                raise StorageUnavailableError(
                    "Cannot write local document"
                ) from None

            finally:
                if temporary is not None:
                    try:
                        temporary.unlink(missing_ok=True)
                    except OSError:
                        pass

            return Document(
                key=key,
                payload=decode_payload(raw.decode("utf-8")),
                revision=self._revision(raw),
            )


class PostgresStorage:
    """PostgreSQL document storage with atomic revision checks."""

    def __init__(self, database_url=None):
        self.database_url = (
            database_url or os.getenv("DATABASE_URL", "")
        ).strip()

        if not self.database_url:
            raise StorageConfigurationError(
                "DATABASE_URL is required"
            )

    def _connect(self):
        import psycopg

        try:
            return psycopg.connect(
                self.database_url,
                connect_timeout=10,
                sslmode="verify-full",
                sslrootcert=os.getenv(
                    "DATABASE_SSL_ROOT_CERT", "system"
                ),
                options="-c statement_timeout=10000 -c lock_timeout=5000",
            )
        except psycopg.Error:
            raise StorageUnavailableError(
                "Cannot connect to PostgreSQL"
            ) from None

    def read(self, key):
        import psycopg

        validate_key(key)

        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:
                    cursor.execute(
                        """
                        SELECT payload::text, revision
                        FROM bot_storage.persistent_documents
                        WHERE key = %s
                        """,
                        (key,),
                    )
                    row = cursor.fetchone()

        except psycopg.Error:
            raise StorageUnavailableError(
                "Cannot read PostgreSQL document"
            ) from None

        if row is None:
            raise StorageNotFoundError(
                "Document does not exist"
            )

        return Document(
            key=key,
            payload=decode_payload(row[0]),
            revision=row[1],
        )

    def write(self, key, payload, expected_revision):
        import psycopg

        validate_key(key)
        raw = encode_payload(payload)

        if expected_revision is not None:
            if (
                type(expected_revision) is not int
                or not 1 <= expected_revision < 2**63 - 1
            ):
                raise StorageConfigurationError(
                    "Invalid PostgreSQL revision"
                )

        try:
            with self._connect() as connection:
                with connection.cursor() as cursor:

                    if expected_revision is None:
                        cursor.execute(
                            """
                            INSERT INTO
                                bot_storage.persistent_documents
                                (key, payload, revision)
                            VALUES (%s, %s::json, 1)
                            ON CONFLICT (key) DO NOTHING
                            RETURNING revision
                            """,
                            (key, raw),
                        )

                    else:
                        cursor.execute(
                            """
                            UPDATE
                                bot_storage.persistent_documents
                            SET
                                payload = %s::json,
                                revision = revision + 1,
                                updated_at = NOW()
                            WHERE key = %s
                                AND revision = %s
                            RETURNING revision
                            """,
                            (raw, key, expected_revision),
                        )

                    row = cursor.fetchone()

                    if row is None:
                        raise StorageConflictError(
                            "Document revision conflict"
                        )

        except psycopg.Error:
            raise StorageUnavailableError(
                "Cannot write PostgreSQL document"
            ) from None

        return Document(
            key=key,
            payload=decode_payload(raw),
            revision=row[0],
        )
