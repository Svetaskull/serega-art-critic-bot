import math
import uuid
from datetime import date
from contextlib import contextmanager

import furia_coach_clients as clients


@contextmanager
def database():
    with clients.database() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS workouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner TEXT NOT NULL,
                client_id INTEGER NOT NULL,
                workout_date TEXT NOT NULL,
                title TEXT NOT NULL,
                notes TEXT NOT NULL,
                request_id TEXT NOT NULL,
                UNIQUE(owner, request_id),
                FOREIGN KEY(owner, client_id) REFERENCES clients(owner, id)
                    ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS workout_exercises (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                workout_id INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                name TEXT NOT NULL,
                UNIQUE(workout_id, position)
            );
            CREATE TABLE IF NOT EXISTS workout_sets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                exercise_id INTEGER NOT NULL REFERENCES workout_exercises(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                weight_kg REAL,
                reps INTEGER,
                seconds REAL,
                distance_m REAL,
                load_type TEXT NOT NULL CHECK(load_type IN ('external','assistance','bodyweight','unknown')),
                UNIQUE(exercise_id, position)
            );
            CREATE INDEX IF NOT EXISTS workouts_client_date
                ON workouts(owner, client_id, workout_date);
        """)
        yield conn


def number(value, maximum, integer=False, minimum=0):
    if value is None:
        return None
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("Invalid numeric value")
    if integer and type(value) is not int:
        raise ValueError("Expected integer")
    return value


def validate(workout):
    day = date.fromisoformat(workout["date"]).isoformat()
    title = clients.clean(workout.get("title", ""), 120)
    notes = clients.clean(workout.get("notes", ""), 4000)
    exercises = workout["exercises"]
    if not isinstance(exercises, list) or not 1 <= len(exercises) <= 50:
        raise ValueError("Invalid exercise count")
    result = []
    for exercise in exercises:
        name = clients.clean(exercise["name"], 160, True)
        sets = exercise["sets"]
        if not isinstance(sets, list) or not 1 <= len(sets) <= 100:
            raise ValueError("Invalid set count")
        normalized = []
        for item in sets:
            kind = item.get("load_type", "unknown")
            if kind not in ("external", "assistance", "bodyweight", "unknown"):
                raise ValueError("Invalid load type")
            weight = number(item.get("weight_kg"), 5000)
            reps = number(item.get("reps"), 10000, integer=True, minimum=1)
            seconds = number(item.get("seconds"), 86400, minimum=0.01)
            distance = number(item.get("distance_m"), 1000000, minimum=0.01)
            if reps is None and seconds is None and distance is None:
                raise ValueError("Set requires reps, duration or distance")
            normalized.append(dict(weight_kg=weight, reps=reps, seconds=seconds,
                                   distance_m=distance, load_type=kind))
        result.append(dict(name=name, sets=normalized))
    return dict(date=day, title=title, notes=notes, exercises=result)


def _insert_exercises(conn, workout_id, exercises):
    for pos, exercise in enumerate(exercises, 1):
        exercise_id = conn.execute(
            "INSERT INTO workout_exercises(workout_id, position, name) VALUES (?, ?, ?)",
            (workout_id, pos, exercise["name"]),
        ).lastrowid
        for index, item in enumerate(exercise["sets"], 1):
            conn.execute(
                """INSERT INTO workout_sets(exercise_id, position, weight_kg, reps,
                   seconds, distance_m, load_type) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (exercise_id, index, item["weight_kg"], item["reps"],
                 item["seconds"], item["distance_m"], item["load_type"]),
            )


def save_workout(owner, client_id, workout, request_id):
    data = validate(workout)
    request_id = str(uuid.UUID(request_id))
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT id, client_id FROM workouts WHERE owner=? AND request_id=?",
            (owner, request_id),
        ).fetchone()
        if existing:
            if existing["client_id"] != client_id:
                raise ValueError("Request belongs to another client")
            return existing["id"]
        workout_id = conn.execute(
            """INSERT INTO workouts(owner, client_id, workout_date, title, notes, request_id)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (owner, client_id, data["date"], data["title"], data["notes"], request_id),
        ).lastrowid
        _insert_exercises(conn, workout_id, data["exercises"])
        return workout_id


def list_workouts(owner, client_id, limit=20):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid limit")
    with database() as conn:
        return [dict(row) for row in conn.execute(
            """SELECT id, workout_date AS date, title, notes FROM workouts
               WHERE owner=? AND client_id=? ORDER BY workout_date DESC, id DESC LIMIT ?""",
            (owner, client_id, limit),
        )]


def get_workout(owner, client_id, workout_id):
    with database() as conn:
        row = conn.execute(
            """SELECT id, workout_date AS date, title, notes FROM workouts
               WHERE owner=? AND client_id=? AND id=?""",
            (owner, client_id, workout_id),
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["exercises"] = []
        for exercise in conn.execute(
            "SELECT id, name FROM workout_exercises WHERE workout_id=? ORDER BY position",
            (workout_id,),
        ):
            sets = [dict(item) for item in conn.execute(
                """SELECT weight_kg, reps, seconds, distance_m, load_type FROM workout_sets
                   WHERE exercise_id=? ORDER BY position""", (exercise["id"],)
            )]
            result["exercises"].append(dict(name=exercise["name"], sets=sets))
        return result


def edit_workout(owner, client_id, workout_id, workout):
    data = validate(workout)
    with database() as conn:
        if not conn.execute(
            """UPDATE workouts SET workout_date=?, title=?, notes=?
               WHERE owner=? AND client_id=? AND id=?""",
            (data["date"], data["title"], data["notes"], owner, client_id, workout_id),
        ).rowcount:
            return False
        conn.execute("DELETE FROM workout_exercises WHERE workout_id=?", (workout_id,))
        _insert_exercises(conn, workout_id, data["exercises"])
        return True


def delete_workout(owner, client_id, workout_id):
    with database() as conn:
        return bool(conn.execute(
            "DELETE FROM workouts WHERE owner=? AND client_id=? AND id=?",
            (owner, client_id, workout_id),
        ).rowcount)
