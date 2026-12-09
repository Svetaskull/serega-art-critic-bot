import unittest
from itertools import product

from dolboebometer_scoring import (
    SCORE_CRITERIA,
    ALLOWED_SCORES,
    calculate_score,
    format_score,
)


class TestScoring(unittest.TestCase):

    def make_scores(self, values):
        return dict(zip(SCORE_CRITERIA, values))

    def test_all_combinations(self):
        for values in product(ALLOWED_SCORES, repeat=5):
            result = calculate_score(self.make_scores(values))
            self.assertEqual(result["score"], sum(values))
            self.assertGreaterEqual(result["score"], 0)
            self.assertLessEqual(result["score"], 100)
            self.assertEqual(
                list(result["breakdown"].values()),
                list(values),
            )

    def test_level_boundaries(self):
        cases = [
            (0, "Когнитивно сохранён"),
            (15, "Когнитивно сохранён"),
            (20, "Незначительная ебанинка"),
            (35, "Незначительная ебанинка"),
            (40, "Логический саботаж"),
            (55, "Логический саботаж"),
            (60, "Когнитивная авария"),
            (75, "Когнитивная авария"),
            (80, "Концентрированная ебанина"),
            (90, "Концентрированная ебанина"),
            (95, "Когнитивный Чернобыль"),
            (100, "Когнитивный Чернобыль"),
        ]

        for total, expected in cases:
            values = []
            remaining = total

            for _ in range(5):
                value = min(20, remaining)
                values.append(value)
                remaining -= value

            result = calculate_score(self.make_scores(values))
            self.assertEqual(result["level"], expected)

    def test_no_data(self):
        result = calculate_score(None)
        self.assertIsNone(result["score"])
        self.assertIsNone(result["breakdown"])
        self.assertIn("N/A", format_score(result))

    def test_invalid_values(self):
        for invalid in [-5, 25, 7, 5.0, "10", True, None]:
            scores = self.make_scores([0] * 5)
            scores["logic"] = invalid

            with self.assertRaises(ValueError):
                calculate_score(scores)

    def test_missing_criterion(self):
        scores = self.make_scores([0] * 5)
        del scores["logic"]

        with self.assertRaises(ValueError):
            calculate_score(scores)

    def test_extra_criterion(self):
        scores = self.make_scores([0] * 5)
        scores["invented"] = 20

        with self.assertRaises(ValueError):
            calculate_score(scores)

    def test_invalid_input(self):
        for invalid in [[], "100", 100, True]:
            with self.assertRaises(ValueError):
                calculate_score(invalid)

    def test_formatting(self):
        result = calculate_score(
            self.make_scores([20, 10, 20, 15, 10])
        )

        text = format_score(result)

        self.assertIn("75/100", text)
        self.assertIn("Когнитивная авария", text)
        self.assertIn("████", text)
        self.assertIn("██░░", text)
        self.assertIn("███░", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
