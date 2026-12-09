def main():

    import os
    import json

    from psycopg.conninfo import conninfo_to_dict, make_conninfo
    from persistent_storage import PostgresStorage

    params = conninfo_to_dict(os.environ["DATABASE_URL"])
    params["user"] = params["user"].replace(
        "postgres.", "frankenstein_runtime.", 1
    )
    params["password"] = os.environ["RUNTIME_PASSWORD"]

    assert params["user"].startswith("frankenstein_runtime.")

    storage = PostgresStorage(make_conninfo(**params))
    key = "mark_memory"

    count_sql = """
    SELECT COUNT(*)
    FROM bot_storage.persistent_documents
    """

    insert_sql = """
    INSERT INTO bot_storage.persistent_documents
        (key, payload, revision)
    VALUES (%s, %s::json, 1)
    ON CONFLICT (key) DO NOTHING
    RETURNING revision
    """

    read_sql = """
    SELECT payload::text, revision
    FROM bot_storage.persistent_documents
    WHERE key = %s
    """

    update_sql = """
    UPDATE bot_storage.persistent_documents
    SET payload = %s::json,
        revision = revision + 1,
        updated_at = NOW()
    WHERE key = %s AND revision = %s
    RETURNING revision
    """

    with storage._connect() as conn:
        with conn.transaction(force_rollback=True):
            identity = conn.execute(
                "SELECT current_user"
            ).fetchone()[0]

            assert identity == "frankenstein_runtime"
            assert conn.execute(count_sql).fetchone()[0] == 0

            row = conn.execute(
                insert_sql, (key, '{"z":1,"a":2}')
            ).fetchone()

            assert row == (1,)
            print("Create document: PASS")

            row = conn.execute(read_sql, (key,)).fetchone()

            assert row[1] == 1
            assert list(json.loads(row[0])) == ["z", "a"]

            print("Read document: PASS")
            print("Key order preservation: PASS")

            row = conn.execute(
                update_sql, ('{"value":2}', key, 1)
            ).fetchone()

            assert row == (2,)
            print("Update document: PASS")

            row = conn.execute(
                update_sql, ('{"value":999}', key, 1)
            ).fetchone()

            assert row is None
            print("Stale revision protection: PASS")

            row = conn.execute(read_sql, (key,)).fetchone()

            assert json.loads(row[0]) == {"value": 2}
            assert row[1] == 2

            print("Data integrity: PASS")

    with storage._connect() as conn:
        assert conn.execute(count_sql).fetchone()[0] == 0

    print("Transaction rollback: PASS")
    print("Live SQL test: PASS")


if __name__ == "__main__":
    main()
