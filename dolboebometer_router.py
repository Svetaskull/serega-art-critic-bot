from aiogram import Router, F
from aiogram.filters import Command
from aiogram.enums import ChatAction

from dolboebometer_access import is_authorized
from dolboebometer_engine import analyze_statement
from dolboebometer_voice import process_private_voice


MODE_NAMES = {
    "autopsy": "Когнитивное вскрытие",
    "absurd": "Абсурдистская экспертиза",
    "translate": "Перевод с ебанутого",
}

HELP_TEXT = (
    "КОГНИТИВНАЯ ПРОКУРАТУРА\n\n"
    "Отправь текст или голосовое сообщение "
    "для проведения экспертизы.\n\n"
    "/autopsy — полное когнитивное вскрытие\n"
    "/absurd — абсурдистская экспертиза\n"
    "/translate — перевод с ебанутого\n"
    "/reset — сброс режима\n"
    "/help — справка\n\n"
    "Исследуем высказывания, а не личности."
)

VOICE_ERRORS = {
    "too_long": "Голосовое длиннее 10 минут.",
    "too_large": "Размер голосового превышает 20 МБ.",
    "download_error": "Не удалось загрузить голосовое.",
    "conversion_error": "Не удалось обработать аудио.",
    "error": "Ошибка распознавания речи.",
    "no_speech": (
        "Речевой аппарат активирован. "
        "Смысловая нагрузка не поступила. "
        "Оснований для возбуждения дела нет."
    ),
}


def split_message(text, limit=3500):
    chunks = []

    while text:
        units = 0
        end = 0

        for char in text:
            size = 2 if ord(char) > 0xFFFF else 1

            if units + size > limit:
                break

            units += size
            end += 1

        if end == len(text):
            chunks.append(text)
            break

        boundary = text.rfind("\n", 0, end)

        if boundary > end // 2:
            end = boundary + 1

        chunks.append(text[:end])
        text = text[end:]

    return chunks


def create_private_router(client, enabled_filter=None):
    router = Router(name="dolboebometer")

    router.message.filter(
        F.chat.type == "private",
        is_authorized,
    )

    if enabled_filter is not None:
        router.message.filter(enabled_filter)

    modes = {}
    busy_users = set()

    async def send_report(message, report):
        for chunk in split_message(report):
            await message.answer(
                chunk,
                parse_mode=None,
            )

    async def change_mode(message, mode):
        user_id = message.from_user.id

        if user_id in busy_users:
            await message.answer(
                "Сначала дождись завершения экспертизы."
            )
            return

        modes[user_id] = mode

        await message.answer(
            f"Режим: {MODE_NAMES[mode]}.\n"
            "Ожидаю материалы дела."
        )

    @router.message(F.forward_origin == None, Command("start", "help"))
    async def help_handler(message):
        await message.answer(
            HELP_TEXT,
            parse_mode=None,
        )

    @router.message(F.forward_origin == None, Command("autopsy"))
    async def autopsy_handler(message):
        await change_mode(message, "autopsy")

    @router.message(F.forward_origin == None, Command("absurd"))
    async def absurd_handler(message):
        await change_mode(message, "absurd")

    @router.message(F.forward_origin == None, Command("translate"))
    async def translate_handler(message):
        await change_mode(message, "translate")

    @router.message(F.forward_origin == None, Command("reset"))
    async def reset_handler(message):
        user_id = message.from_user.id

        if user_id in busy_users:
            await message.answer(
                "Экспертиза ещё продолжается."
            )
            return

        modes.pop(user_id, None)

        await message.answer(
            "Режим сброшен. "
            "Прокуратура готова к новому делу."
        )

    @router.message(F.voice | F.text)
    async def examination_handler(message):
        user_id = message.from_user.id

        if (message.forward_origin is None and message.text and message.text.startswith("/")):
            await message.answer(
                "Неизвестная команда. Используй /help."
            )
            return

        if user_id in busy_users:
            await message.answer(
                "Предыдущее дело ещё рассматривается. "
                "Не заваливай прокуратуру материалами."
            )
            return

        busy_users.add(user_id)

        try:
            mode = modes.get(user_id, "autopsy")

            await message.answer(
                "Материалы получены. "
                "Когнитивная прокуратура приступила "
                "к экспертизе."
            )

            await message.bot.send_chat_action(
                chat_id=message.chat.id,
                action=ChatAction.TYPING,
            )

            if message.voice:
                private_client = client.with_options(
                    timeout=90.0,
                    max_retries=0,
                )

                status, text = await process_private_voice(
                    message.bot,
                    private_client,
                    message.voice,
                )

                if status != "success":
                    await message.answer(
                        VOICE_ERRORS.get(
                            status,
                            "Не удалось обработать голосовое.",
                        )
                    )
                    return
            else:
                text = message.text

            status, report = await analyze_statement(
                client,
                text,
                mode=mode,
            )

            if status == "success":
                await send_report(message, report)
            elif status == "no_speech":
                await message.answer(
                    VOICE_ERRORS["no_speech"]
                )
            elif status == "too_long":
                await message.answer(
                    "Материалы дела слишком объёмные. "
                    "Раздели сообщение на части."
                )
            else:
                await message.answer(
                    "Экспертиза не завершена. "
                    "Технический отдел расследует "
                    "собственную несостоятельность. "
                    "Попробуй позже."
                )

        except Exception:
            await message.answer(
                "Произошёл технический сбой. "
                "Попробуй позже."
            )

        finally:
            busy_users.discard(user_id)

    return router
