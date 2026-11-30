import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_FILE = (Path("/data") if Path("/data").is_dir() else Path(__file__).parent) / "furia_coach.db"


@contextmanager
def database():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS clients (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL,
                name TEXT NOT NULL,
                profile TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                history TEXT NOT NULL DEFAULT '[]',
                UNIQUE(owner, name),
                UNIQUE(owner, id)
            );
            CREATE TABLE IF NOT EXISTS active_clients (
                owner TEXT PRIMARY KEY,
                client_id INTEGER NOT NULL,
                FOREIGN KEY(owner, client_id) REFERENCES clients(owner, id)
                    ON DELETE CASCADE
            );
        """)
        with conn:
            yield conn
    finally:
        conn.close()


def clean(value, limit, required=False):
    value = value.strip()
    if len(value) > limit or (required and not value):
        raise ValueError("Invalid field length")
    return value


def add_client(owner, name, profile=""):
    with database() as conn:
        return conn.execute(
            "INSERT INTO clients(owner, name, profile) VALUES (?, ?, ?)",
            (owner, clean(name, 80, True), clean(profile, 6000)),
        ).lastrowid


def list_clients(owner):
    with database() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT id, name FROM clients WHERE owner=? ORDER BY name, id", (owner,)
        )]


def get_client(owner, client_id):
    with database() as conn:
        row = conn.execute(
            "SELECT id, name, profile, notes FROM clients WHERE owner=? AND id=?",
            (owner, client_id),
        ).fetchone()
        return dict(row) if row else None


def edit_client(owner, client_id, name, profile):
    with database() as conn:
        return bool(conn.execute(
            "UPDATE clients SET name=?, profile=? WHERE owner=? AND id=?",
            (clean(name, 80, True), clean(profile, 6000), owner, client_id),
        ).rowcount)


def delete_client(owner, client_id):
    with database() as conn:
        return bool(conn.execute(
            "DELETE FROM clients WHERE owner=? AND id=?", (owner, client_id)
        ).rowcount)


def select_client(owner, client_id):
    with database() as conn:
        if client_id is None:
            conn.execute("DELETE FROM active_clients WHERE owner=?", (owner,))
            return True
        if not conn.execute(
            "SELECT 1 FROM clients WHERE owner=? AND id=?", (owner, client_id)
        ).fetchone():
            return False
        conn.execute(
            "INSERT INTO active_clients(owner, client_id) VALUES (?, ?) "
            "ON CONFLICT(owner) DO UPDATE SET client_id=excluded.client_id",
            (owner, client_id),
        )
        return True


def active_client(owner):
    with database() as conn:
        row = conn.execute(
            "SELECT client_id FROM active_clients WHERE owner=?", (owner,)
        ).fetchone()
        return row["client_id"] if row else None


def add_note(owner, client_id, note):
    note = clean(note, 2000, True)
    with database() as conn:
        row = conn.execute(
            "SELECT notes FROM clients WHERE owner=? AND id=?", (owner, client_id)
        ).fetchone()
        if not row:
            return False
        notes = clean((row["notes"] + "\n" + note).strip(), 12000)
        conn.execute("UPDATE clients SET notes=? WHERE owner=? AND id=?",
                     (notes, owner, client_id))
        return True


def load_client_history(owner, client_id):
    with database() as conn:
        row = conn.execute(
            "SELECT history FROM clients WHERE owner=? AND id=?", (owner, client_id)
        ).fetchone()
        if not row:
            raise LookupError("Client not found")
        history = json.loads(row["history"])
        if not isinstance(history, list) or any(
            not isinstance(m, dict) or m.get("role") not in ("user", "assistant")
            or not isinstance(m.get("content"), str) for m in history
        ):
            raise ValueError("Invalid client history")
        return history[-12:]


def save_client_history(owner, client_id, history):
    if any(not isinstance(m, dict) or m.get("role") not in ("user", "assistant")
           or not isinstance(m.get("content"), str) for m in history):
        raise ValueError("Invalid client history")
    with database() as conn:
        if not conn.execute(
            "UPDATE clients SET history=? WHERE owner=? AND id=?",
            (json.dumps(history[-12:], ensure_ascii=False), owner, client_id),
        ).rowcount:
            raise LookupError("Client not found")
