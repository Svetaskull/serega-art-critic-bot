import unittest

from unittest.mock import Mock

from dolboebometer_router import (
    create_private_router,
    split_message,
)


def utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


class TestMessageSplitting(unittest.TestCase):

    def check_chunks(self, text):
        chunks = split_message(text)

        self.assertEqual("".join(chunks), text)

        for chunk in chunks:
            self.assertTrue(chunk)
            self.assertLessEqual(
                utf16_length(chunk),
                3500,
            )

        return chunks

    def test_empty(self):
        self.assertEqual(split_message(""), [])

    def test_short(self):
        self.assertEqual(
            self.check_chunks("Short report"),
            ["Short report"],
        )

    def test_exact_limit(self):
        chunks = self.check_chunks("a" * 3500)
        self.assertEqual(len(chunks), 1)

    def test_over_limit(self):
        chunks = self.check_chunks("a" * 3501)
        self.assertEqual(len(chunks), 2)

    def test_long_report(self):
        self.check_chunks("Report text\n" * 2000)

    def test_cyrillic(self):
        self.check_chunks(chr(0x0416) * 12000)

    def test_emoji(self):
        self.check_chunks(chr(0x1F600) * 5000)

    def test_mixed_unicode(self):
        text = (
            chr(0x0416)
            + chr(0x1F600)
            + "\n"
        ) * 4000

        self.check_chunks(text)

    def test_newline_boundary(self):
        text = "a" * 3000 + "\n" + "b" * 1000

        chunks = self.check_chunks(text)

        self.assertTrue(chunks[0].endswith("\n"))

    def test_no_data_loss(self):
        text = "  Report\n\n" * 2000
        self.check_chunks(text)


class TestRouterCreation(unittest.TestCase):

    def test_router_creation(self):
        router = create_private_router(Mock())

        self.assertEqual(
            router.name,
            "dolboebometer",
        )

    def test_handlers_registered(self):
        router = create_private_router(Mock())

        self.assertEqual(
            len(router.message.handlers),
            6,
        )

    def test_independent_instances(self):
        first = create_private_router(Mock())
        second = create_private_router(Mock())

        self.assertIsNot(first, second)


if __name__ == "__main__":
    unittest.main()
