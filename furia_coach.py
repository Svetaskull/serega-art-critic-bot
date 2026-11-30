import asyncio
import os
from pathlib import Path

from aiogram.types import Message

PROMPT = Path(__file__).with_name("furia_coach_prompt.txt").read_text(encoding="utf-8")
MAX_HISTORY = 12


def register_coach(dp, client, enabled, record_event, record_ai_call, record_usage):
    history = []
    lock = asyncio.Lock()

    @dp.message(lambda message: message.chat.type == "private")
    async def coach_handler(message: Message):
        owner = os.getenv("FURIA_COACH_OWNER_ID", "").strip()
        if not owner.isdecimal() or not message.from_user or str(message.from_user.id) != owner:
            return
        if not enabled("furia"):
            return
        if message.text in ("/start", "/reset"):
            async with lock:
                history.clear()
            await message.answer("Фурия: тренерский режим. Задавай вопрос. /reset — очистить контекст.")
            return
        if not message.text:
            await message.answer("Пока принимаю только текст. Видео подключим отдельно.")
            return
        async with lock:
            request = history + [{"role": "user", "content": message.text[:6000]}]
            try:
                record_ai_call("furia", "generation")
                response = await asyncio.to_thread(
                    client.responses.create,
                    model="gpt-5.6-luna",
                    instructions=PROMPT,
                    input=request,
                    max_output_tokens=1800,
                    store=False,
                )
                record_usage(response, "generation")
                answer = response.output_text
                if not answer:
                    raise ValueError("Empty coach response")
            except Exception:
                record_event("furia", "error")
                await message.answer("Не удалось получить ответ. Попробуй позже.")
                return
            history[:] = (request + [{"role": "assistant", "content": answer}])[-MAX_HISTORY:]
            for offset in range(0, len(answer), 3500):
                await message.answer(answer[offset:offset + 3500], parse_mode=None)
                record_event("furia", "sent")
