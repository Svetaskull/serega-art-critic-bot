import os
import re

ACCESS_ENV = "DOLBOEBOMETER_ALLOWED_USER_IDS"


def parse_allowed_user_ids(raw):
    if not isinstance(raw, str) or not raw.strip():
        return frozenset()

    result = set()

    for item in raw.split(","):
        item = item.strip()

        if not re.fullmatch(r"[0-9]{1,16}", item):
            return frozenset()

        user_id = int(item)

        if not 0 < user_id < 2**52:
            return frozenset()

        result.add(user_id)

    return frozenset(result)


def get_allowed_user_ids():
    return parse_allowed_user_ids(
        os.getenv(ACCESS_ENV, "")
    )


def is_authorized(message):
    if message.chat.type != "private":
        return False

    user = message.from_user

    if user is None or user.is_bot:
        return False

    return user.id in get_allowed_user_ids()
