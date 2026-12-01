import sqlite3

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove
import furia_coach_clients as db


async def reply(message, text, **kwargs):
    for offset in range(0, len(text), 3500):
        await message.answer(text[offset:offset + 3500], parse_mode=None, **kwargs)


async def handle_client_command(message, owner):
    text = message.text or ""
    command, _, arg = text.partition(" ")
    command = command.lower()
    if command not in {
        "/clients", "/addclient", "/client", "/profile", "/editclient",
        "/note", "/coach", "/deleteclient"
    }:
        return False
    arg = arg.strip()
    try:
        active = db.active_client(owner)
        if command == "/clients":
            clients = db.list_clients(owner)
            rows = [[KeyboardButton(text=f"/client {c['id']}")] for c in clients[:50]]
            rows.append([KeyboardButton(text="/coach"), KeyboardButton(text="/profile")])
            keyboard = ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)
            listing = "\n".join(f"{c['id']} — {c['name']}" + (" (активный)" if c["id"] == active else "") for c in clients)
            await reply(message, (listing or "Подопечных пока нет.") + "\nДобавить: /addclient Имя | описание", reply_markup=keyboard)
        elif command == "/addclient":
            name, _, profile = arg.partition("|")
            if not name.strip():
                await reply(message, "Формат: /addclient Имя | описание")
            else:
                client_id = db.add_client(owner, name, profile)
                db.select_client(owner, client_id)
                await reply(message, f"Создан и выбран подопечный: {name.strip()} (ID {client_id}).", reply_markup=ReplyKeyboardRemove())
        elif command == "/client":
            if not arg.isdecimal() or len(arg) > 18:
                await reply(message, "Выбери ID из /clients: /client ID")
            elif db.select_client(owner, int(arg)):
                client = db.get_client(owner, int(arg))
                await reply(message, f"Активный подопечный: {client['name']}.", reply_markup=ReplyKeyboardRemove())
            else:
                await reply(message, "Подопечный не найден.")
        elif command == "/coach":
            db.select_client(owner, None)
            await reply(message, "Общий тренерский режим.", reply_markup=ReplyKeyboardRemove())
        elif active is None:
            await reply(message, "Сначала выбери подопечного через /clients.")
        elif command == "/profile":
            client = db.get_client(owner, active)
            await reply(message, f"{client['name']} (ID {active})\n\nПрофиль:\n{client['profile'] or 'Не заполнен'}\n\nЗаметки:\n{client['notes'] or 'Нет'}")
        elif command == "/editclient":
            name, sep, profile = arg.partition("|")
            if not sep or not name.strip():
                await reply(message, "Формат: /editclient Имя | полное описание")
            else:
                db.edit_client(owner, active, name, profile)
                await reply(message, "Карточка обновлена.")
        elif command == "/note":
            if not arg:
                await reply(message, "Формат: /note текст заметки")
            else:
                db.add_note(owner, active, arg)
                await reply(message, "Заметка сохранена.")
        elif command == "/deleteclient":
            if arg != f"{active} CONFIRM":
                await reply(message, f"Удаление карточки, заметок, контекста, тренировок и черновиков необратимо. Для подтверждения: /deleteclient {active} CONFIRM")
            else:
                db.delete_client(owner, active)
                await reply(message, "Карточка удалена. Общий тренерский режим.", reply_markup=ReplyKeyboardRemove())
    except sqlite3.IntegrityError:
        await reply(message, "Не удалось сохранить карточку. Возможно, такое имя уже существует.")
    except ValueError:
        await reply(message, "Проверь длину и формат данных.")
    return True
