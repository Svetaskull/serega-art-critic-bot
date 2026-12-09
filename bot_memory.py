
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

    async def put(self, key, record):
        async with self.lock:
            if not self.ready or self.failed:
                raise StorageIntegrityError("Memory storage is not writable")
            candidate = deepcopy(self.messages)
            candidate[key] = deepcopy(record)
            snapshot = dict(list(candidate.items())[-self.max_records:])
            task = asyncio.create_task(asyncio.to_thread(
                self.storage.write, self.key, snapshot, self.revision
            ))
            cancelled = False
            try:
                while True:
                    try:
                        document = await asyncio.shield(task)
                        break
                    except asyncio.CancelledError:
                        if task.cancelled():
                            raise
                        cancelled = True
                self.revision = document.revision
                self.messages.clear()
                self.messages.update(snapshot)
            except BaseException:
                self.failed = True
                raise
            if cancelled:
                raise asyncio.CancelledError
            return self.revision
