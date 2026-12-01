import os
import re
from itertools import groupby
from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
import furia_coach_clients as clients
import furia_coach_workout_drafts as drafts
import furia_coach_workouts as journal
from furia_coach_workout_parser import parse_workout


def format_workout(workout):
    lines = [workout["date"], workout.get("title") or "Тренировка"]
    for exercise in workout["exercises"]:
        lines.append("\n" + exercise["name"])
        for item, group in groupby(exercise["sets"]):
            count = sum(1 for _ in group)
            parts = []
            if item["weight_kg"] is not None:
                prefix = "противовес " if item["load_type"] == "assistance" else ""
                parts.append(f"{prefix}{item['weight_kg']:g} кг")
            elif item["load_type"] == "bodyweight":
                parts.append("свой вес")
            if item["reps"] is not None:
                parts.append(f"{item['reps']} повт.")
            if item["seconds"] is not None:
                parts.append(f"{item['seconds']:g} сек.")
            if item["distance_m"] is not None:
                parts.append(f"{item['distance_m']:g} м")
            lines.append(f"{count} × " + " · ".join(parts))
    if workout.get("notes"):
        lines.append("\nЗаметки: " + workout["notes"])
    return "\n".join(lines)


async def send_text(message, text, keyboard=None):
    chunks = [text[i:i+3500] for i in range(0, len(text), 3500)]
    for i, chunk in enumerate(chunks):
        await message.answer(chunk, parse_mode=None,
                             reply_markup=keyboard if i == len(chunks)-1 else None)


async def show_draft(message, profile, draft):
    key = draft["id"]
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Сохранить тренировку", callback_data="fw:save:" + key)],
        [InlineKeyboardButton(text="Отменить", callback_data="fw:cancel:" + key)]
    ])
    await send_text(message, ("Черновик исправления №" + str(draft["edit_id"]) + " — " if draft.get("edit_id") else "Черновик — ") + profile["name"] + "\n\n" +
                    format_workout(draft["workout"]) +
                    "\n\nПроверь данные. Для исправления отмени черновик и пришли исправленный текст.",
                    keyboard)


async def handle_workout_command(message, owner, client, record_ai_call, record_usage):
    text = (message.text or "").strip()
    match = re.match(r"^(?:/workout(?=\s|$)|запиши тренировку(?=\s|[:.!]|$))", text, re.I)
    edit = re.fullmatch(r"/editworkout\s+([0-9]{1,18})(?:\s+([\s\S]+))?", text, re.I)
    delete = re.fullmatch(r"/deleteworkout\s+([0-9]{1,18})(?:\s+(CONFIRM))?", text, re.I)
    if not match and not edit and not delete and text.lower() != "/workouts":
        return False
    active = clients.active_client(owner)
    if active is None:
        await send_text(message, "Сначала выбери подопечного через /clients.")
        return True
    profile = clients.get_client(owner, active)
    if text.lower() == "/workouts":
        rows = journal.list_workouts(owner, active)
        await send_text(message, profile["name"] + "\n" + ("\n".join(
            f"/workout {r['id']} — {r['date']} — {r['title'] or 'Тренировка'}" for r in rows
        ) or "Тренировок пока нет."))
        return True
    if delete:
        wid = int(delete.group(1))
        workout = journal.get_workout(owner, active, wid)
        if not workout:
            await send_text(message, "Тренировка не найдена.")
        elif delete.group(2):
            await send_text(message, "Тренировка удалена." if journal.delete_workout(owner, active, wid) else "Тренировка не найдена.")
        else:
            await send_text(message, f"{profile['name']} — тренировка №{wid} от {workout['date']}.\nУдаление необратимо. Подтверди: /deleteworkout {wid} CONFIRM")
        return True
    edit_id = None
    if edit:
        edit_id = int(edit.group(1))
        original = journal.get_workout(owner, active, edit_id)
        if not original:
            await send_text(message, "Тренировка не найдена.")
            return True
        if not edit.group(2):
            await send_text(message, format_workout(original) + f"\n\nПришли полную исправленную тренировку: /editworkout {edit_id} текст")
            return True
        arg = edit.group(2)
    else:
        arg = text[match.end():].lstrip(" :.!\n")
    if not edit and text.startswith("/") and arg.isascii() and arg.isdecimal() and len(arg) <= 18:
        workout = journal.get_workout(owner, active, int(arg))
        await send_text(message, profile["name"] + "\n\n" + format_workout(workout)
                        if workout else "Тренировка не найдена.")
        return True
    draft = drafts.get_draft(owner, active)
    if draft:
        await show_draft(message, profile, draft)
        return True
    if not arg:
        await send_text(message, "Формат: /workout жим лёжа 90 кг 4×5")
        return True
    today = datetime.now(ZoneInfo(os.getenv("FURIA_COACH_TIMEZONE", "Europe/Samara"))).date().isoformat()
    if edit_id is not None:
        today = original["date"]
    result = await parse_workout(client, arg, today, record_ai_call, record_usage)
    if "question" in result:
        await send_text(message, result["question"] + "\nПришли полный уточнённый текст с " + (f"/editworkout {edit_id}" if edit_id is not None else "/workout"))
        return True
    drafts.create_draft(owner, active, result["workout"], edit_id=edit_id)
    await show_draft(message, profile, drafts.get_draft(owner, active))
    return True


async def handle_workout_callback(query, owner):
    active = clients.active_client(owner)
    if active is None:
        await query.answer("Сначала выбери подопечного.", show_alert=True)
        return
    _, action, key = query.data.split(":", 2)
    if action == "save":
        wid = drafts.confirm_draft(owner, active, key)
        answer = f"Тренировка сохранена: /workout {wid}" if wid else "Черновик недоступен для выбранного подопечного."
    elif action == "cancel":
        answer = "Черновик отменён." if drafts.cancel_draft(owner, active, key) else "Черновик недоступен."
    else:
        await query.answer("Неизвестное действие.")
        return
    await query.answer(answer, show_alert=True)
