import asyncio
import json
import os
from pathlib import Path

from dolboebometer_scoring import (
    calculate_score,
    format_score,
)


PROMPT_PATH = Path(__file__).with_name(
    "dolboebometer_prompt.txt"
)

MODEL = os.getenv(
    "DOLBOEBOMETER_MODEL",
    "gpt-5.6-luna",
)

VALID_MODES = {"autopsy", "absurd", "translate"}

MAX_TEXT_LENGTH = 20000
MAX_CONTEXT_LENGTH = 10000


OUTPUT_CONTRACT = """
КОНТРАКТ ВЫХОДНЫХ ДАННЫХ

Возвращай только валидный JSON.
Не используй Markdown-обёртки.

Обязательные поля:

{
    "summary": "Краткое содержание",
    "anomalies": "Обнаруженные аномалии с цитатами",
    "translation": "Перевод с ебанутого",
    "devils_advocate": "Альтернативные объяснения",
    "possible_reply": "Возможный ответ",
    "verdict": "Заключение ОКРщика",
    "scores": {
        "logic": 0,
        "contradictions": 0,
        "unsupported_claims": 0,
        "argument_substitution": 0,
        "reality_disconnect": 0
    }
}

Все текстовые поля должны быть строками.

КРИТЕРИИ ОЦЕНКИ

logic:
Ошибки логического вывода и причинных связей.

contradictions:
Взаимоисключающие утверждения.

unsupported_claims:
Необоснованные утверждения, выдаваемые за факты.

argument_substitution:
Подмена аргументации, уход от сути,
манипулятивные аргументативные приёмы.

reality_disconnect:
Утверждения, противоречащие надёжно
установленным фактам.

Допустимые баллы по каждому критерию:
0, 5, 10, 15, 20.

0 — нарушение не обнаружено.
5 — незначительный дефект.
10 — заметный дефект.
15 — существенный дефект.
20 — критический дефект.

Каждый ненулевой балл должен быть обоснован
в поле anomalies.

Не учитывай один дефект дважды.
Не штрафуй за недостаток контекста.
Не штрафуй за эмоции или разговорную речь.
Не штрафуй намеренный абсурд как логическую ошибку.
Не выдумывай фактические опровержения.

Если данных недостаточно для оценки,
верни "scores": null.

В режиме translate также возвращай "scores": null.

Не рассчитывай итоговую сумму.
Не присваивай итоговую категорию.
Это делает Python.
"""


TEXT_FIELDS = (
    "summary",
    "anomalies",
    "translation",
    "devils_advocate",
    "possible_reply",
    "verdict",
)


def load_prompt():
    return (
        PROMPT_PATH.read_text(encoding="utf-8-sig")
        + "\n\n"
        + OUTPUT_CONTRACT
    )


def validate_report(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid report")

    required = set(TEXT_FIELDS) | {"scores"}

    if set(data) != required:
        raise ValueError("Invalid report fields")

    for field in TEXT_FIELDS:
        if not isinstance(data[field], str):
            raise ValueError(f"Invalid field: {field}")

    return calculate_score(data["scores"])


def format_report(data, score, mode):
    if mode == "translate":
        return (
            "ПЕРЕВОД С ЕБАНУТОГО\n\n"
            + data["translation"]
            + "\n\n"
            + data["devils_advocate"]
        )

    heading = (
        "АБСУРДИСТСКАЯ ЭКСПЕРТИЗА"
        if mode == "absurd"
        else "КОГНИТИВНАЯ ПРОКУРАТУРА"
    )

    sections = [
        heading,
        "Краткое содержание:\n" + data["summary"],
        "Обнаруженные аномалии:\n" + data["anomalies"],
        "Перевод с ебанутого:\n" + data["translation"],
        "Адвокат дьявола:\n" + data["devils_advocate"],
        format_score(score),
        "Возможный ответ:\n" + data["possible_reply"],
        "Заключение ОКРщика:\n" + data["verdict"],
    ]

    return "\n\n".join(sections)


def analyze_sync(client, text, mode="autopsy", context=""):
    if mode not in VALID_MODES:
        return "invalid_mode", ""

    if not isinstance(text, str) or not text.strip():
        return (
            "no_speech",
            "Речевая активность не обнаружена. "
            "Материал для когнитивного вскрытия отсутствует.",
        )

    if len(text) > MAX_TEXT_LENGTH:
        return "too_long", ""

    if not isinstance(context, str):
        return "invalid_context", ""

    if len(context) > MAX_CONTEXT_LENGTH:
        return "context_too_long", ""

    payload = json.dumps(
        {
            "mode": mode,
            "context": context,
            "statement": text,
        },
        ensure_ascii=False,
    )

    try:
        private_client = client.with_options(
            timeout=90.0,
            max_retries=0,
        )

        response = private_client.responses.create(
            model=MODEL,
            instructions=load_prompt(),
            input="Return a valid JSON object.\n\n" + payload,
            store=False,
            text={
                "format": {
                    "type": "json_object"
                }
            },
        )

        data = json.loads(response.output_text)
        score = validate_report(data)

        if mode == "translate" and score["score"] is not None:
            raise ValueError("Unexpected translation score")

        report = format_report(data, score, mode)

        return "success", report

    except (ValueError, TypeError, KeyError):
        return "invalid_response", ""

    except Exception:
        return "error", ""


async def analyze_statement(
    client,
    text,
    mode="autopsy",
    context="",
):
    return await asyncio.to_thread(
        analyze_sync,
        client,
        text,
        mode,
        context,
    )
