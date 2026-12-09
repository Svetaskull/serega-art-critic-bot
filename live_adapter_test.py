def main():

    import os
    import uuid
    from concurrent.futures import ThreadPoolExecutor

    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from persistent_storage import (
        PostgresStorage,
        StorageConflictError,
        StorageNotFoundError,
    )

    params = conninfo_to_dict(os.environ["DATABASE_URL"])
    params["user"] = params["user"].replace(
        "postgres.", "frankenstein_runtime.", 1
    )
    params["password"] = os.environ["RUNTIME_PASSWORD"]

    assert params["user"].startswith("frankenstein_runtime.")

    dsn = make_conninfo(**params)
    storage = PostgresStorage(dsn)

    key = "mark_memory"
    test_id = uuid.uuid4().hex

    with storage._connect() as conn:
        assert conn.execute(
            "SELECT current_user"
        ).fetchone()[0] == "frankenstein_runtime"

        assert conn.execute(
            "SELECT COUNT(*) FROM bot_storage.persistent_documents"
        ).fetchone()[0] == 0

    print("Safety preflight: PASS")
    print("Test ID:", test_id)

    try:
        storage.read(key)
    except StorageNotFoundError:
        print("Missing document: PASS")
    else:
        raise AssertionError("Document already exists")

    payload = {
        "_migration_test": test_id,
        "z": 1,
        "a": 2,
    }

    created = storage.write(key, payload, None)
    assert created.revision == 1
    print("Committed creation: PASS")

    fresh = PostgresStorage(dsn)
    loaded = fresh.read(key)

    assert loaded.payload == payload
    assert loaded.revision == 1
    assert list(loaded.payload) == list(payload)

    print("Persistence across connections: PASS")
    print("Key order preservation: PASS")

    try:
        fresh.write(key, payload, None)
    except StorageConflictError:
        print("Duplicate creation protection: PASS")
    else:
        raise AssertionError("Duplicate creation accepted")

    updated = fresh.write(
        key,
        {"_migration_test": test_id, "value": 2},
        loaded.revision,
    )

    assert updated.revision == 2
    print("Committed update: PASS")

    try:
        storage.write(key, payload, 1)
    except StorageConflictError:
        print("Stale revision protection: PASS")
    else:
        raise AssertionError("Stale revision accepted")


    def concurrent_writer(value):
        worker = PostgresStorage(dsn)

        try:
            worker.write(
                key,
                {"_migration_test": test_id, "value": value},
                2,
            )
            return "success"
        except StorageConflictError:
            return "conflict"


    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(concurrent_writer, [3, 4]))

    assert sorted(results) == ["conflict", "success"]
    print("Concurrent writers: PASS")

    final = PostgresStorage(dsn).read(key)

    assert final.revision == 3
    assert final.payload["_migration_test"] == test_id
    assert final.payload["value"] in (3, 4)

    print("Final data integrity: PASS")
    print("Live adapter test: PASS")
    print("Cleanup required: YES")


if __name__ == "__main__":
    main()
