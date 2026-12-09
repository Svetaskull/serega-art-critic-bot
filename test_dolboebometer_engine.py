import json
import unittest
from unittest.mock import Mock, AsyncMock

from dolboebometer_engine import (
    analyze_sync,
    analyze_statement,
    load_prompt,
    MAX_TEXT_LENGTH,
    MAX_CONTEXT_LENGTH,
)


def make_report():
    return {
        "summary": "Тестовое высказывание",
        "anomalies": "Обнаружена ошибка аргументации",
        "translation": "Простой смысл",
        "devils_advocate": "Альтернативное объяснение",
        "possible_reply": "Уточни свою мысль",
        "verdict": "Прокуратура завершила проверку",
        "scores": {
            "logic": 20,
            "contradictions": 10,
            "unsupported_claims": 20,
            "argument_substitution": 15,
            "reality_disconnect": 10,
        },
    }


class TestCognitiveEngine(unittest.TestCase):

    def setUp(self):
        self.client = Mock()
        self.api = self.client.with_options.return_value
        self.create = self.api.responses.create
        self.set_response(make_report())

    def set_response(self, data):
        self.create.return_value.output_text = json.dumps(
            data,
            ensure_ascii=False,
        )

    def test_prompt_loading(self):
        prompt = load_prompt()
        self.assertIn("АНАЛИТИК", prompt)
        self.assertIn("СКЕПТИК", prompt)
        self.assertIn("ОКРЩИК", prompt)
        self.assertIn("КОНТРАКТ ВЫХОДНЫХ ДАННЫХ", prompt)

    def test_autopsy(self):
        status, report = analyze_sync(
            self.client, "Тестовое сообщение"
        )
        self.assertEqual(status, "success")
        self.assertIn("КОГНИТИВНАЯ ПРОКУРАТУРА", report)
        self.assertIn("75/100", report)
        self.assertIn("Когнитивная авария", report)
        self.assertIn("Адвокат дьявола", report)

    def test_absurd(self):
        status, report = analyze_sync(
            self.client, "Абсурд", mode="absurd"
        )
        self.assertEqual(status, "success")
        self.assertIn("АБСУРДИСТСКАЯ ЭКСПЕРТИЗА", report)

    def test_translate(self):
        data = make_report()
        data["scores"] = None
        self.set_response(data)

        status, report = analyze_sync(
            self.client, "Текст", mode="translate"
        )
        self.assertEqual(status, "success")
        self.assertIn("ПЕРЕВОД С ЕБАНУТОГО", report)
        self.assertNotIn("Долбоёбометр:", report)

    def test_translate_with_score(self):
        status, _ = analyze_sync(
            self.client, "Текст", mode="translate"
        )
        self.assertEqual(status, "invalid_response")

    def test_no_score(self):
        data = make_report()
        data["scores"] = None
        self.set_response(data)

        status, report = analyze_sync(
            self.client, "Недостаточно информации"
        )
        self.assertEqual(status, "success")
        self.assertIn("N/A", report)

    def test_empty_input(self):
        for value in ["", "   ", None]:
            status, _ = analyze_sync(self.client, value)
            self.assertEqual(status, "no_speech")

        self.create.assert_not_called()

    def test_invalid_mode(self):
        status, _ = analyze_sync(
            self.client, "Текст", mode="unknown"
        )
        self.assertEqual(status, "invalid_mode")
        self.create.assert_not_called()

    def test_text_limit(self):
        status, _ = analyze_sync(
            self.client, "a" * (MAX_TEXT_LENGTH + 1)
        )
        self.assertEqual(status, "too_long")
        self.create.assert_not_called()

    def test_context_limit(self):
        status, _ = analyze_sync(
            self.client,
            "Текст",
            context="a" * (MAX_CONTEXT_LENGTH + 1),
        )
        self.assertEqual(status, "context_too_long")
        self.create.assert_not_called()

    def test_invalid_context(self):
        status, _ = analyze_sync(
            self.client, "Текст", context=None
        )
        self.assertEqual(status, "invalid_context")
        self.create.assert_not_called()

    def test_invalid_json(self):
        self.create.return_value.output_text = "Broken JSON"
        status, _ = analyze_sync(self.client, "Текст")
        self.assertEqual(status, "invalid_response")

    def test_missing_field(self):
        data = make_report()
        del data["verdict"]
        self.set_response(data)

        status, _ = analyze_sync(self.client, "Текст")
        self.assertEqual(status, "invalid_response")

    def test_extra_field(self):
        data = make_report()
        data["invented"] = "Unexpected"
        self.set_response(data)

        status, _ = analyze_sync(self.client, "Текст")
        self.assertEqual(status, "invalid_response")

    def test_invalid_field_type(self):
        data = make_report()
        data["summary"] = ["Invalid"]
        self.set_response(data)

        status, _ = analyze_sync(self.client, "Текст")
        self.assertEqual(status, "invalid_response")

    def test_invalid_score(self):
        data = make_report()
        data["scores"]["logic"] = 99
        self.set_response(data)

        status, _ = analyze_sync(self.client, "Текст")
        self.assertEqual(status, "invalid_response")

    def test_api_failure(self):
        self.create.side_effect = RuntimeError("API failure")

        status, report = analyze_sync(self.client, "Текст")
        self.assertEqual(status, "error")
        self.assertEqual(report, "")

    def test_request_configuration(self):
        analyze_sync(
            self.client,
            "Исследуемое сообщение",
            context="Дополнительный контекст",
        )

        self.client.with_options.assert_called_once_with(
            timeout=90.0,
            max_retries=0,
        )

        kwargs = self.create.call_args.kwargs

        self.assertIs(kwargs["store"], False)
        self.assertEqual(
            kwargs["text"]["format"]["type"],
            "json_object",
        )

        prefix = "Return a valid JSON object.\n\n"
        self.assertTrue(kwargs["input"].startswith(prefix))
        payload = json.loads(kwargs["input"][len(prefix):])

        self.assertEqual(
            payload["statement"],
            "Исследуемое сообщение",
        )
        self.assertEqual(
            payload["context"],
            "Дополнительный контекст",
        )
        self.assertEqual(payload["mode"], "autopsy")

        self.create.assert_called_once()


class TestAsyncEngine(unittest.IsolatedAsyncioTestCase):

    async def test_async_analysis(self):
        client = Mock()

        client.with_options.return_value.responses.create.return_value.output_text = (
            json.dumps(make_report(), ensure_ascii=False)
        )

        status, report = await analyze_statement(
            client, "Асинхронный тест"
        )

        self.assertEqual(status, "success")
        self.assertIn("75/100", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
