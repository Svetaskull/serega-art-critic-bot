
import asyncio
from copy import deepcopy
from pathlib import Path

from persistent_storage import (
    LocalStorage,
    PostgresStorage,
    StorageNotFoundError,
    StorageIntegrityError,
    get_backend,
)


class BotMemory:
    def __init__(self, key, directory, max_records=500):
        self.key = key
        self.directory = Path(directory)
        self.max_records = max_records

        self.backend = None
        self.storage = None
        self.revision = None
        self.messages = {}
        self.ready = False
        self.failed = False
        self.lock = asyncio.Lock()

    async def load(self):
        async with self.lock:
            self.ready = False
            self.backend = get_backend()

            if self.backend == "postgres":
                self.storage = PostgresStorage()
            else:
                self.storage = LocalStorage(self.directory)

            try:
                document = await asyncio.to_thread(
                    self.storage.read, self.key
                )
            except StorageNotFoundError:
                if self.backend == "postgres":
                    raise

                self.messages = {}
                self.revision = None
            else:
                self.messages = deepcopy(document.payload)
                self.revision = document.revision

            self.failed = False
            self.ready = True

            return self.messages

    async def save(self):
        async with self.lock:
            if not self.ready or self.failed:
                raise StorageIntegrityError(
                    "Memory storage is not writable"
                )

            snapshot = deepcopy(
                dict(
                    list(self.messages.items())[
                        -self.max_records:
                    ]
                )
            )

            task = asyncio.create_task(
                asyncio.to_thread(
                    self.storage.write,
                    self.key,
                    snapshot,
                    self.revision,
                )
            )

            try:
                document = await asyncio.shield(task)

            except asyncio.CancelledError:
                try:
                    document = await task
                    self.revision = document.revision
                except Exception:
                    self.failed = True

                raise

            except Exception:
                self.failed = True
                raise

            self.revision = document.revision

            while len(self.messages) > self.max_records:
                oldest = next(iter(self.messages))
                del self.messages[oldest]

            return self.revision
