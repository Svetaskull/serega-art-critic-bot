SCORE_CRITERIA = {
    "logic": "Логическая несостоятельность",
    "contradictions": "Внутренние противоречия",
    "unsupported_claims": "Необоснованные утверждения",
    "argument_substitution": "Подмена аргументации",
    "reality_disconnect": "Отрыв от реальности",
}

ALLOWED_SCORES = (0, 5, 10, 15, 20)

SCORE_LEVELS = (
    (19, "Когнитивно сохранён"),
    (39, "Незначительная ебанинка"),
    (59, "Логический саботаж"),
    (79, "Когнитивная авария"),
    (94, "Концентрированная ебанина"),
    (100, "Когнитивный Чернобыль"),
)


def calculate_score(scores):
    if scores is None:
        return {
            "score": None,
            "level": "Недостаточно данных",
            "breakdown": None,
        }

    if not isinstance(scores, dict):
        raise ValueError("Scores must be a dictionary")

    if set(scores) != set(SCORE_CRITERIA):
        raise ValueError("Invalid scoring criteria")

    for key, value in scores.items():
        if type(value) is not int or value not in ALLOWED_SCORES:
            raise ValueError(f"Invalid score for {key}")

    total = sum(scores.values())

    level = next(
        name
        for maximum, name in SCORE_LEVELS
        if total <= maximum
    )

    return {
        "score": total,
        "level": level,
        "breakdown": {
            SCORE_CRITERIA[key]: scores[key]
            for key in SCORE_CRITERIA
        },
    }


def format_score(result):
    if result["score"] is None:
        return "Долбоёбометр: N/A — недостаточно данных."

    lines = [
        f"Долбоёбометр: {result['score']}/100",
        result["level"],
        "",
    ]

    for name, value in result["breakdown"].items():
        filled = value // 5
        bar = "█" * filled + "░" * (4 - filled)
        lines.append(f"{bar} {value}/20 — {name}")

    lines.extend([
        "",
        "Сатирическая оценка высказывания,",
        "а не личности или интеллекта автора.",
    ])

    return "\n".join(lines)
