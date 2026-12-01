import asyncio
import os
import json
import re
from pathlib import Path

from aiogram.types import Message, ReplyKeyboardRemove
from furia_coach_video import video_content, CoachVideoError

PROMPT = Path(__file__).with_name("furia_coach_prompt.txt").read_text(encoding="utf-8")
MAX_HISTORY = 12
MEMORY_FILE = (Path('/data') if Path('/data').is_dir() else Path(__file__).parent) / 'furia_coach_memory.json'


def load_history(owner):
    if not MEMORY_FILE.exists():
        return []
    data = json.loads(MEMORY_FILE.read_text(encoding='utf-8'))
    if data.get('owner') != owner:
        return []
    history = data['history']
    if not isinstance(history, list) or any(not isinstance(m, dict) or m.get('role') not in ('user', 'assistant') or not isinstance(m.get('content'), str) for m in history):
        raise ValueError('Invalid coach history')
    return history[-MAX_HISTORY:]


def save_history(owner, history):
    temp = MEMORY_FILE.with_suffix('.json.tmp')
    temp.write_text(json.dumps({'owner': owner, 'history': history[-MAX_HISTORY:]}, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, MEMORY_FILE)


def plain_text(answer):
    return re.sub(r'^#{1,6}\s+', '', answer, flags=re.MULTILINE).replace('**', '').replace('__', '')


def register_coach(dp, client, enabled, record_event, record_ai_call, record_usage):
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
                if message.text == "/reset":
                    try:
                        save_history(owner, [])
                    except Exception:
                        await message.answer("Не удалось очистить память. Попробуй позже.")
                        return
            await message.answer("Фурия: тренерский режим. Присылай видео или задавай вопрос. /reset — начать новую тренировку с чистым контекстом.", reply_markup=ReplyKeyboardRemove())
            return
        video = getattr(message, "video", None)
        if not message.text and not video:
            await message.answer("Пришли текст или короткое видео упражнения до 30 секунд и 20 МБ.")
            return
        async with lock:
            try:
                history = load_history(owner)
                if video:
                    caption = message.caption or ""
                    content = await video_content(message.bot, video, caption)
                    user_text = "[Видео упражнения] " + caption[:2000]
                else:
                    user_text = message.text[:6000]
                    content = user_text
                request = history + [{"role": "user", "content": content}]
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
            except CoachVideoError as exc:
                await message.answer(str(exc))
                return
            except Exception:
                record_event("furia", "error")
                await message.answer("Не удалось получить ответ или обработать видео. Попробуй позже.")
                return
            answer = plain_text(answer)
            try:
                save_history(owner, history + [{"role": "user", "content": user_text}, {"role": "assistant", "content": answer}])
            except Exception:
                record_event("furia", "error")
                await message.answer("Внимание: не удалось сохранить контекст.")
            for offset in range(0, len(answer), 3500):
                await message.answer(answer[offset:offset + 3500], parse_mode=None)
                record_event("furia", "sent")
