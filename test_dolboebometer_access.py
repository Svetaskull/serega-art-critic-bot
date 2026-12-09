import unittest

from types import SimpleNamespace
from unittest.mock import patch

from dolboebometer_access import (
    ACCESS_ENV,
    parse_allowed_user_ids,
    is_authorized,
)


def make_message(
    user_id=123456789,
    chat_type="private",
    is_bot=False,
    has_user=True,
):
    return SimpleNamespace(
        chat=SimpleNamespace(type=chat_type),
        from_user=(
            SimpleNamespace(
                id=user_id,
                is_bot=is_bot,
            )
            if has_user else None
        ),
    )


class TestAccessControl(unittest.TestCase):

    def test_single_user(self):
        self.assertEqual(
            parse_allowed_user_ids("123456789"),
            frozenset({123456789}),
        )

    def test_multiple_users(self):
        self.assertEqual(
            parse_allowed_user_ids("123, 456, 789"),
            frozenset({123, 456, 789}),
        )

    def test_duplicates(self):
        self.assertEqual(
            parse_allowed_user_ids("123,123"),
            frozenset({123}),
        )

    def test_empty_configuration(self):
        for value in ("", " ", None):
            with self.subTest(value=value):
                self.assertEqual(
                    parse_allowed_user_ids(value),
                    frozenset(),
                )

    def test_invalid_configuration(self):
        values = (
            "abc",
            "123,abc",
            "123,",
            "-123",
            "0",
            "123.45",
            "*",
            str(2**52),
        )

        for value in values:
            with self.subTest(value=value):
                self.assertEqual(
                    parse_allowed_user_ids(value),
                    frozenset(),
                )

    @patch.dict("os.environ", {ACCESS_ENV: "123456789"})
    def test_authorized_private_user(self):
        self.assertTrue(
            is_authorized(make_message())
        )

    @patch.dict("os.environ", {ACCESS_ENV: "123456789"})
    def test_unauthorized_user(self):
        self.assertFalse(
            is_authorized(make_message(user_id=999))
        )

    @patch.dict("os.environ", {ACCESS_ENV: "123456789"})
    def test_non_private_chats(self):
        for chat_type in ("group", "supergroup", "channel"):
            with self.subTest(chat_type=chat_type):
                self.assertFalse(
                    is_authorized(
                        make_message(chat_type=chat_type)
                    )
                )

    @patch.dict("os.environ", {ACCESS_ENV: "123456789"})
    def test_bot_rejected(self):
        self.assertFalse(
            is_authorized(make_message(is_bot=True))
        )

    @patch.dict("os.environ", {ACCESS_ENV: "123456789"})
    def test_missing_user(self):
        self.assertFalse(
            is_authorized(make_message(has_user=False))
        )

    @patch.dict("os.environ", {}, clear=True)
    def test_missing_environment(self):
        self.assertFalse(
            is_authorized(make_message())
        )

    @patch.dict("os.environ", {ACCESS_ENV: "123456789,abc"})
    def test_invalid_environment(self):
        self.assertFalse(
            is_authorized(make_message())
        )


if __name__ == "__main__":
    unittest.main()
