import os
import json
import furia_coach_workouts as journal
import furia_coach_workout_drafts as drafts
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiogram import Dispatcher
import furia_coach as coach
import furia_coach_clients as db


class ClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for module, key, value in [
            (db, "DB_FILE", Path(folder.name) / "test.db"),
            (coach, "MEMORY_FILE", Path(folder.name) / "memory.json"),
        ]:
            p = patch.object(module, key, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.dict(os.environ, {"FURIA_COACH_OWNER_ID": "123"})
        p.start()
        self.addCleanup(p.stop)
        self.api = Mock()
        self.api.responses.create.return_value.output_text = "test answer"
        dp = Dispatcher()
        coach.register_coach(dp, self.api, lambda _: True, Mock(), Mock(), Mock())
        self.handler = dp.message.handlers[0].callback
        self.callback = dp.callback_query.handlers[0].callback

    async def send(self, text=None, video=None, owner=123):
        message = SimpleNamespace(
            text=text, video=video, caption="test video", bot=Mock(),
            from_user=SimpleNamespace(id=owner),
            chat=SimpleNamespace(type="private"), answer=AsyncMock(),
        )
        await self.handler(message)
        return message

    def request(self):
        return self.api.responses.create.call_args.kwargs["input"]

    def test_crud_and_owner_isolation(self):
        a = db.add_client("123", "A", "profile A")
        b = db.add_client("456", "A", "profile B")
        self.assertIsNone(db.get_client("123", b))
        self.assertFalse(db.select_client("123", b))
        self.assertFalse(db.edit_client("123", b, "X", "X"))
        self.assertFalse(db.delete_client("123", b))
        self.assertFalse(db.add_note("123", b, "X"))
        self.assertTrue(db.edit_client("123", a, "AA", "new"))
        self.assertTrue(db.add_note("123", a, "note"))
        self.assertTrue(db.select_client("123", a))
        self.assertEqual(db.active_client("123"), a)
        self.assertEqual(db.get_client("123", a)["notes"], "note")
        self.assertEqual(db.get_client("123", a)["profile"], "new")
        self.assertEqual(len(db.list_clients("123")), 1)
        with self.assertRaises(LookupError):
            db.load_client_history("123", b)
        with self.assertRaises(LookupError):
            db.save_client_history("123", b, [])
        self.assertTrue(db.delete_client("123", a))
        self.assertIsNone(db.active_client("123"))
        self.assertIsNone(db.get_client("123", a))
        self.assertIsNotNone(db.get_client("456", b))

    def test_history_limit(self):
        a = db.add_client("123", "A")
        history = [{"role": "user", "content": str(i)} for i in range(20)]
        db.save_client_history("123", a, history)
        self.assertEqual(db.load_client_history("123", a), history[-12:])

    async def test_switch_reset_and_general_memory(self):
        await self.send("general secret")
        await self.send("/addclient A | profile A")
        a = db.active_client("123")
        await self.send("secret A")
        self.assertIn("profile A", str(self.request()))
        self.assertNotIn("general secret", str(self.request()))
        await self.send("/addclient B | profile B")
        b = db.active_client("123")
        await self.send("secret B")
        self.assertNotIn("secret A", str(self.request()))
        self.assertNotIn("profile A", str(self.request()))
        await self.send(f"/client {a}")
        await self.send("followup")
        self.assertIn("secret A", str(self.request()))
        self.assertNotIn("secret B", str(self.request()))
        await self.send("/reset")
        self.assertEqual(db.load_client_history("123", a), [])
        self.assertTrue(db.load_client_history("123", b))
        self.assertIsNotNone(db.get_client("123", a))
        await self.send("/coach")
        await self.send("general followup")
        self.assertIn("general secret", str(self.request()))
        self.assertNotIn("secret B", str(self.request()))

    async def test_video_and_access(self):
        await self.send("/addclient A | profile A")
        a = db.active_client("123")
        content = [{"type": "input_image", "image_url": "data:image/jpeg;base64,TEST"}]
        with patch.object(coach, "video_content", new=AsyncMock(return_value=content)) as prepare:
            await self.send(video=Mock(), owner=456)
            prepare.assert_not_awaited()
            self.api.responses.create.assert_not_called()
            await self.send(video=Mock())
            prepare.assert_awaited_once()
        self.assertEqual(self.request()[-1]["content"], content)
        self.assertIn("profile A", str(self.request()))
        self.assertNotIn("base64", str(db.load_client_history("123", a)))
        await self.send("/deleteclient")
        self.assertIsNotNone(db.get_client("123", a))
        await self.send(f"/deleteclient {a} CONFIRM")
        self.assertIsNone(db.get_client("123", a))
        self.assertIsNone(db.active_client("123"))

    async def test_commands_do_not_call_ai(self):
        await self.send("/addclient A | profile")
        await self.send("/clients")
        await self.send("/profile")
        await self.send("/editclient AA | updated")
        await self.send("/note observation")
        a = db.active_client("123")
        self.assertEqual(db.get_client("123", a)["profile"], "updated")
        self.assertEqual(db.get_client("123", a)["notes"], "observation")
        self.api.responses.create.assert_not_called()

    async def test_workout_flow_and_context(self):
        await self.send("/addclient A | profile A")
        a = db.active_client("123")
        data = {"date":"2026-12-01","exercises":[{"name":"ConfirmedBench","sets":[{"weight_kg":90,"reps":5,"load_type":"external"}]}]}
        self.api.responses.create.return_value.output_text = json.dumps({"workout":data})
        await self.send("/workout bench 90 kg 5 reps", owner=456)
        self.api.responses.create.assert_not_called()
        message = await self.send("/workout bench 90 kg 5 reps")
        draft = drafts.get_draft("123", a)
        self.assertIsNotNone(draft)
        self.assertEqual(journal.list_workouts("123", a), [])
        keyboard = message.answer.call_args.kwargs["reply_markup"]
        key = keyboard.inline_keyboard[0][0].callback_data
        query = SimpleNamespace(data=key, from_user=SimpleNamespace(id=456),
                                message=message, answer=AsyncMock())
        await self.callback(query)
        self.assertEqual(journal.list_workouts("123", a), [])
        query.from_user.id = 123
        await self.send("/addclient B | profile B")
        await self.callback(query)
        self.assertEqual(journal.list_workouts("123", a), [])
        await self.send(f"/client {a}")
        await self.callback(query)
        await self.callback(query)
        self.assertEqual(len(journal.list_workouts("123", a)), 1)
        self.api.responses.create.reset_mock()
        await self.send("/workouts")
        wid = journal.list_workouts("123", a)[0]["id"]
        await self.send(f"/workout {wid}")
        self.api.responses.create.assert_not_called()
        self.api.responses.create.return_value.output_text = "test answer"
        await self.send("progress?")
        self.assertIn("ConfirmedBench", str(self.request()))
        await self.send("/coach")
        await self.send("general question")
        self.assertNotIn("ConfirmedBench", str(self.request()))


if __name__ == "__main__":
    unittest.main()
