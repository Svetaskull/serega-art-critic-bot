import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from aiogram import Dispatcher
import furia_coach as coach


class CoachTests(unittest.IsolatedAsyncioTestCase):
    async def test_coach_flow(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            coach, "MEMORY_FILE", Path(tmp) / "memory.json"
        ), patch.dict("os.environ", {"FURIA_COACH_OWNER_ID": "123"}):
            dp = Dispatcher()
            api = Mock()
            api.responses.create.return_value.output_text = "Training advice"
            enabled = Mock(return_value=True)
            coach.register_coach(dp, api, enabled, Mock(), Mock(), Mock())
            handler = dp.message.handlers[0].callback

            def message(text=None, user=123, video=None):
                return SimpleNamespace(
                    text=text, from_user=SimpleNamespace(id=user),
                    video=video, caption="Squat", bot=Mock(),
                    answer=AsyncMock(), chat=SimpleNamespace(type="private"),
                )

            await handler(message("Unauthorized", user=456))
            api.responses.create.assert_not_called()
            enabled.return_value = False
            await handler(message("Disabled"))
            api.responses.create.assert_not_called()
            enabled.return_value = True

            await handler(message("Bench 90 kg"))
            await handler(message("Adjust the load"))
            request = api.responses.create.call_args.kwargs["input"]
            self.assertEqual(request[0]["content"], "Bench 90 kg")
            self.assertEqual(len(coach.load_history("123")), 4)

            frames = [{"type": "input_text", "text": "frames"},
                      {"type": "input_image", "image_url": "data:image/jpeg;base64,AAAA"}]
            with patch.object(coach, "video_content", AsyncMock(return_value=frames)):
                await handler(message(video=Mock()))
            self.assertEqual(api.responses.create.call_args.kwargs["input"][-1]["content"], frames)
            self.assertNotIn("base64", coach.MEMORY_FILE.read_text(encoding="utf-8"))

            await handler(message("/start"))
            self.assertEqual(len(coach.load_history("123")), 6)
            await handler(message("/reset"))
            self.assertEqual(coach.load_history("123"), [])

    def test_history_limit_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            coach, "MEMORY_FILE", Path(tmp) / "memory.json"
        ):
            coach.save_history("123", [{"role": "user", "content": str(i)} for i in range(20)])
            self.assertEqual(len(coach.load_history("123")), 12)
            self.assertEqual(coach.load_history("456"), [])


if __name__ == "__main__":
    unittest.main()
