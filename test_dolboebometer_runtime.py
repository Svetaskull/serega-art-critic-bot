import asyncio
import unittest

from datetime import datetime, timezone
from unittest.mock import AsyncMock, Mock, patch

from aiogram import Bot, Dispatcher
from aiogram.types import Update, Message, Chat, User, Voice

from dolboebometer_access import ACCESS_ENV
from dolboebometer_router import create_private_router


class TestRouterRuntime(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.client = Mock()

        self.bot = Bot(token="123456:TEST_TOKEN")

        self.bot_call = AsyncMock(return_value=True)

        self.session_patch = patch.object(
            self.bot.session,
            "__call__",
            self.bot_call,
        )

        self.env_patch = patch.dict(
            "os.environ",
            {ACCESS_ENV: "123456789,987654321"},
        )

        self.analysis_patch = patch(
            "dolboebometer_router.analyze_statement",
            new_callable=AsyncMock,
        )

        self.voice_patch = patch(
            "dolboebometer_router.process_private_voice",
            new_callable=AsyncMock,
        )

        self.env_patch.start()
        self.analysis = self.analysis_patch.start()
        self.voice = self.voice_patch.start()

        self.analysis.return_value = (
            "success",
            "TEST REPORT",
        )

        self.voice.return_value = (
            "success",
            "TEST TRANSCRIPT",
        )

        self.call_patch = patch.object(
            Bot,
            "__call__",
            new=self.bot_call,
        )
        self.call_patch.start()

        self.dp = Dispatcher()
        self.dp.include_router(
            create_private_router(self.client)
        )

        self.update_id = 0

    async def test_power_switch_blocks_private_analysis(self):
        self.dp = Dispatcher()
        enabled = AsyncMock(return_value=False)
        self.dp.include_router(create_private_router(self.client, enabled_filter=enabled))
        await self.send(text="test")
        self.analysis.assert_not_awaited()
        self.bot_call.assert_not_awaited()
        enabled.assert_awaited()

    async def asyncTearDown(self):
        self.call_patch.stop()
        self.voice_patch.stop()
        self.analysis_patch.stop()
        self.env_patch.stop()

        await self.bot.session.close()

    async def send(
        self,
        text=None,
        user_id=123456789,
        chat_type="private",
        voice=False,
        reply=False,
        forwarded=False,
    ):
        self.update_id += 1

        chat = Chat(
            id=user_id if chat_type == "private" else -100123,
            type=chat_type,
        )

        user = User(
            id=user_id,
            is_bot=False,
            first_name="Test",
        )

        data = {
            "message_id": self.update_id,
            "date": datetime.now(timezone.utc),
            "chat": chat,
            "from_user": user,
            "text": text,
        }

        if forwarded:
            data["forward_origin"] = {
                "type": "hidden_user",
                "date": datetime.now(timezone.utc),
                "sender_user_name": "Test sender",
            }

        if voice:
            data["voice"] = Voice(
                file_id="test_voice",
                file_unique_id="unique_voice",
                duration=10,
                file_size=1024,
            )

        if reply:
            data["reply_to_message"] = Message(
                message_id=999,
                date=datetime.now(timezone.utc),
                chat=chat,
                text="Previous report",
            )

        update = Update(
            update_id=self.update_id,
            message=Message(**data),
        )

        return await self.dp.feed_update(
            self.bot,
            update,
        )

    async def test_default_analysis(self):
        await self.send("Test statement")

        self.analysis.assert_awaited_once_with(
            self.client,
            "Test statement",
            mode="autopsy",
        )

    async def test_absurd_mode(self):
        await self.send("/absurd")
        await self.send("Test statement")

        self.analysis.assert_awaited_once_with(
            self.client,
            "Test statement",
            mode="absurd",
        )

    async def test_translate_mode(self):
        await self.send("/translate")
        await self.send("Test statement")

        self.analysis.assert_awaited_once_with(
            self.client,
            "Test statement",
            mode="translate",
        )

    async def test_reset(self):
        await self.send("/absurd")
        await self.send("/reset")
        await self.send("Test statement")

        self.analysis.assert_awaited_once_with(
            self.client,
            "Test statement",
            mode="autopsy",
        )

    async def test_unauthorized_user(self):
        await self.send("Test statement", user_id=999)

        self.analysis.assert_not_awaited()
        self.voice.assert_not_awaited()
        self.bot_call.assert_not_awaited()

    async def test_group_rejected(self):
        await self.send(
            "Test statement",
            chat_type="supergroup",
        )

        self.analysis.assert_not_awaited()
        self.bot_call.assert_not_awaited()

    async def test_voice_analysis(self):
        await self.send(voice=True)

        self.voice.assert_awaited_once()

        self.analysis.assert_awaited_once_with(
            self.client,
            "TEST TRANSCRIPT",
            mode="autopsy",
        )

    async def test_no_speech(self):
        self.voice.return_value = ("no_speech", "")

        await self.send(voice=True)

        self.analysis.assert_not_awaited()

    async def test_voice_failure(self):
        self.voice.return_value = ("error", "")

        await self.send(voice=True)

        self.analysis.assert_not_awaited()

    async def test_private_reply(self):
        await self.send(
            "Test reply",
            reply=True,
        )

        self.analysis.assert_awaited_once_with(
            self.client,
            "Test reply",
            mode="autopsy",
        )

    async def test_help(self):
        await self.send("/help")

        self.analysis.assert_not_awaited()
        self.bot_call.assert_awaited()

    async def test_unknown_command(self):
        await self.send("/unknown")

        self.analysis.assert_not_awaited()

    async def test_user_mode_isolation(self):
        await self.send("/absurd")

        await self.send(
            "Second user",
            user_id=987654321,
        )

        self.analysis.assert_awaited_once_with(
            self.client,
            "Second user",
            mode="autopsy",
        )

    async def test_parallel_protection(self):
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow_analysis(*args, **kwargs):
            started.set()
            await release.wait()
            return "success", "TEST REPORT"

        self.analysis.side_effect = slow_analysis

        first = asyncio.create_task(
            self.send("First statement")
        )

        try:
            await asyncio.wait_for(
                started.wait(),
                timeout=2,
            )

            await self.send("Second statement")

            self.assertEqual(
                self.analysis.await_count,
                1,
            )
        finally:
            release.set()
            await first

    async def test_recovery_after_failure(self):
        self.analysis.side_effect = RuntimeError(
            "Simulated failure"
        )

        await self.send("First statement")

        self.analysis.side_effect = None

        await self.send("Second statement")

        self.assertEqual(
            self.analysis.await_count,
            2,
        )


    async def test_forwarded_reset(self):
        await self.send("/absurd")
        await self.send("/reset", forwarded=True)

        self.analysis.assert_awaited_once_with(
            self.client,
            "/reset",
            mode="absurd",
        )

    async def test_forwarded_absurd(self):
        await self.send("/absurd", forwarded=True)

        self.analysis.assert_awaited_once_with(
            self.client,
            "/absurd",
            mode="autopsy",
        )

    async def test_forwarded_unknown_command(self):
        await self.send("/unknown", forwarded=True)

        self.analysis.assert_awaited_once_with(
            self.client,
            "/unknown",
            mode="autopsy",
        )


if __name__ == "__main__":
    unittest.main()
