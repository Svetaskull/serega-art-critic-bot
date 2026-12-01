import json
from itertools import groupby

import furia_coach_workouts as journal

MAX_WORKOUTS = 10
MAX_CHARS = 12000


def workout_context(owner, client_id):
    rows = journal.list_workouts(owner, client_id, limit=MAX_WORKOUTS)
    result = {"workouts": [], "limited": True, "omitted_recent": 0}
    for row in rows:
        workout = journal.get_workout(owner, client_id, row["id"])
        if workout is None:
            continue
        for exercise in workout["exercises"]:
            exercise["sets"] = [
                dict(item, count=sum(1 for _ in group))
                for item, group in groupby(exercise["sets"])
            ]
        result["workouts"].append(workout)
        if len(json.dumps(result, ensure_ascii=False)) > MAX_CHARS - 100:
            result["workouts"].pop()
            result["omitted_recent"] = len(rows) - len(result["workouts"])
            break
    return json.dumps(result, ensure_ascii=False)
