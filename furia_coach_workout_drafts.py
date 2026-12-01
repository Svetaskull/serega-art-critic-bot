import json
import uuid
from contextlib import contextmanager

from furia_coach_workouts import database as journal_database, validate, _insert_exercises


@contextmanager
def database():
    with journal_database() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS workout_drafts (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                client_id INTEGER NOT NULL,
                payload TEXT NOT NULL,
                UNIQUE(owner, client_id),
                FOREIGN KEY(owner, client_id) REFERENCES clients(owner, id)
                    ON DELETE CASCADE
            )
        """)
        yield conn


def create_draft(owner, client_id, workout, edit_id=None):
    data = validate(workout)
    if edit_id is not None:
        data["edit_id"] = edit_id
    payload = json.dumps(data, ensure_ascii=False)
    draft_id = str(uuid.uuid4())
    with database() as conn:
        conn.execute(
            """INSERT INTO workout_drafts(id, owner, client_id, payload)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(owner, client_id) DO UPDATE SET
               id=excluded.id, payload=excluded.payload""",
            (draft_id, owner, client_id, payload),
        )
    return draft_id


def get_draft(owner, client_id):
    with database() as conn:
        row = conn.execute(
            "SELECT id, payload FROM workout_drafts WHERE owner=? AND client_id=?",
            (owner, client_id),
        ).fetchone()
        if not row:
            return None
        data = json.loads(row["payload"])
        return {"id": row["id"], "workout": validate(data), "edit_id": data.get("edit_id")}


def cancel_draft(owner, client_id, draft_id):
    with database() as conn:
        return bool(conn.execute(
            "DELETE FROM workout_drafts WHERE owner=? AND client_id=? AND id=?",
            (owner, client_id, draft_id),
        ).rowcount)


def confirm_draft(owner, client_id, draft_id):
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        active = conn.execute(
            "SELECT client_id FROM active_clients WHERE owner=?", (owner,)
        ).fetchone()
        if not active or active["client_id"] != client_id:
            return None
        existing = conn.execute(
            "SELECT id FROM workouts WHERE owner=? AND client_id=? AND request_id=?",
            (owner, client_id, draft_id),
        ).fetchone()
        if existing:
            return existing["id"]
        row = conn.execute(
            "SELECT payload FROM workout_drafts WHERE owner=? AND client_id=? AND id=?",
            (owner, client_id, draft_id),
        ).fetchone()
        if not row:
            return None
        raw = json.loads(row["payload"])
        data = validate(raw)
        edit_id = raw.get("edit_id")
        if edit_id is not None:
            if not conn.execute(
                "UPDATE workouts SET workout_date=?, title=?, notes=? WHERE owner=? AND client_id=? AND id=?",
                (data["date"], data["title"], data["notes"], owner, client_id, edit_id),
            ).rowcount:
                return None
            conn.execute("DELETE FROM workout_exercises WHERE workout_id=?", (edit_id,))
            _insert_exercises(conn, edit_id, data["exercises"])
            conn.execute("DELETE FROM workout_drafts WHERE id=?", (draft_id,))
            return edit_id
        workout_id = conn.execute(
            """INSERT INTO workouts(owner, client_id, workout_date, title, notes, request_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (owner, client_id, data["date"], data["title"], data["notes"], draft_id),
        ).lastrowid
        _insert_exercises(conn, workout_id, data["exercises"])
        conn.execute(
            "DELETE FROM workout_drafts WHERE owner=? AND client_id=? AND id=?",
            (owner, client_id, draft_id),
        )
        return workout_id
