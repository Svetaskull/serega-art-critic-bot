import json
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import furia_coach_clients as clients
import furia_coach_workouts as journal
import furia_coach_workout_drafts as drafts
from furia_coach_workout_context import workout_context, MAX_CHARS
from furia_coach_workout_menu import format_workout
from furia_coach_workout_parser import parse_output


class WorkoutTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        p = patch.object(clients, "DB_FILE", Path(folder.name) / "test.db")
        p.start()
        self.addCleanup(p.stop)
        self.a = clients.add_client("100", "A")
        self.b = clients.add_client("100", "B")
        clients.select_client("100", self.a)

    def workout(self, weight=90, name="Bench", day="2026-12-01"):
        return dict(date=day, exercises=[dict(name=name, sets=[
            dict(weight_kg=weight, reps=5, load_type="external") for _ in range(4)
        ])])

    def save(self, client_id=None, **kwargs):
        return journal.save_workout("100", client_id or self.a,
                                    self.workout(**kwargs), str(uuid.uuid4()))

    def test_validation(self):
        with self.assertRaises(ValueError):
            journal.validate(self.workout(weight=-1))
        self.assertEqual(parse_output('{"question":"Clarify"}'), {"question":"Clarify"})
        self.assertEqual(parse_output(json.dumps({"workout": self.workout()}))
                         ["workout"]["exercises"][0]["sets"][0]["reps"], 5)

    def test_confirm_and_duplicate(self):
        key = drafts.create_draft("100", self.a, self.workout())
        self.assertEqual(journal.list_workouts("100", self.a), [])
        self.assertIsNone(drafts.confirm_draft("100", self.b, key))
        wid = drafts.confirm_draft("100", self.a, key)
        self.assertIsNotNone(wid)
        self.assertEqual(drafts.confirm_draft("100", self.a, key), wid)
        self.assertEqual(len(journal.list_workouts("100", self.a)), 1)

    def test_edit_cancel_and_confirm(self):
        wid = self.save()
        def weight():
            return journal.get_workout("100", self.a, wid)["exercises"][0]["sets"][0]["weight_kg"]
        key = drafts.create_draft("100", self.a, self.workout(95), edit_id=wid)
        self.assertEqual(weight(), 90)
        self.assertTrue(drafts.cancel_draft("100", self.a, key))
        self.assertEqual(weight(), 90)
        key = drafts.create_draft("100", self.a, self.workout(95), edit_id=wid)
        clients.select_client("100", self.b)
        self.assertIsNone(drafts.confirm_draft("100", self.a, key))
        clients.select_client("100", self.a)
        self.assertEqual(drafts.confirm_draft("100", self.a, key), wid)
        self.assertEqual(weight(), 95)
        self.assertIsNone(drafts.confirm_draft("100", self.a, key))
        self.assertIn("4 \u00d7 95", format_workout(journal.get_workout("100", self.a, wid)))

    def test_delete_isolation(self):
        wid = self.save()
        key = drafts.create_draft("100", self.a, self.workout(95), edit_id=wid)
        self.assertFalse(journal.delete_workout("100", self.b, wid))
        self.assertFalse(journal.delete_workout("999", self.a, wid))
        self.assertTrue(journal.delete_workout("100", self.a, wid))
        self.assertIsNone(drafts.confirm_draft("100", self.a, key))

    def test_context_isolation(self):
        self.save(name="ConfirmedA")
        self.save(self.b, name="PrivateB")
        drafts.create_draft("100", self.a, self.workout(name="DraftA"))
        raw = workout_context("100", self.a)
        self.assertIn("ConfirmedA", raw)
        self.assertNotIn("PrivateB", raw)
        self.assertNotIn("DraftA", raw)
        self.assertEqual(json.loads(raw)["workouts"][0]["exercises"][0]["sets"][0]["count"], 4)
        self.assertEqual(json.loads(workout_context("999", self.a))["workouts"], [])

    def test_context_limits(self):
        for i in range(12):
            self.save(day=f"2026-11-{i+1:02d}")
        raw = workout_context("100", self.a)
        rows = json.loads(raw)["workouts"]
        self.assertEqual(len(rows), 10)
        self.assertEqual(rows[0]["date"], "2026-11-12")
        self.assertLessEqual(len(raw), MAX_CHARS)
        with patch("furia_coach_workout_context.MAX_CHARS", 400):
            raw = workout_context("100", self.a)
            self.assertLessEqual(len(raw), 400)
            self.assertGreater(json.loads(raw)["omitted_recent"], 0)

    def test_client_cascade(self):
        self.save()
        drafts.create_draft("100", self.a, self.workout())
        clients.delete_client("100", self.a)
        self.assertEqual(journal.list_workouts("100", self.a), [])
        self.assertIsNone(drafts.get_draft("100", self.a))


if __name__ == "__main__":
    unittest.main()
