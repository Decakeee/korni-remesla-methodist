"""Фильтрация по полному возрастному интервалу и объяснимое ранжирование."""

import re
from fractions import Fraction

from .config import POLICY
from .language import normalize, tool_key
from .materials import positive_int, subgroup_note
from .models import Recommendation

AGE_INPUT = re.compile(r"(?:от\s*)?(\d+)(?:\s*(?:-|до)\s*(\d+))?\s*(?:лет|год[а]?)?")


def parse_age(value: object) -> tuple[int, int]:
    """Принимает целое число, «9–11», «9-11лет» или «от 9 до 11 лет»."""
    if type(value) is int:
        value = str(value)
    match = AGE_INPUT.fullmatch(normalize(value)) if isinstance(value, str) else None
    if not match:
        raise ValueError("Укажите возраст целым числом или диапазоном, например 9–11.")
    low = int(match[1])
    high = int(match[2] or match[1])
    if not 0 < low <= high:
        raise ValueError("Границы возраста должны быть положительными и идти по возрастанию.")
    return low, high


def _tools(value: object, field: str) -> dict[str, str]:
    if not isinstance(value, list) or not all(isinstance(t, str) and t.strip() for t in value):
        raise ValueError(f"{field} должен быть списком непустых названий.")
    return {tool_key(t): t.strip() for t in value}


def recommend_program(params: dict, programs: list[dict]) -> list[Recommendation]:
    """Возвращает только программы, охватывающие всех участников, в порядке убывания score."""
    return rank_with_policy(params, programs, POLICY["ranking"])


def rank_with_policy(params: dict, programs: list[dict], rules: dict) -> list[Recommendation]:
    """Применяет заданную политику, в том числе при анализе чувствительности весов."""
    if not isinstance(params, dict) or not isinstance(programs, list):
        raise ValueError("Нужны объект параметров и список программ.")
    low, high = parse_age(params.get("age"))
    minutes = positive_int(params.get("duration_minutes"), "Время занятия")
    count = positive_int(params.get("participants_count"), "Количество участников")
    available = params.get("available_tools")
    known = None if available is None else _tools(available, "available_tools")
    weights = [Fraction(str(rules[f"{key}_weight"])) for key in ("age", "duration", "tools")]
    if sum(weights) != 1 or min(weights) < 0:
        raise ValueError("Веса ранжирования должны быть неотрицательными и давать в сумме 1.")
    scored: list[tuple[Fraction, Recommendation]] = []
    ids = set()
    for program in programs:
        if not isinstance(program, dict):
            raise ValueError("Каждая программа должна быть объектом.")
        pid = program.get("id")
        if not isinstance(pid, str) or not pid.strip() or pid in ids:
            raise ValueError("Нужен уникальный непустой id каждой программы.")
        ids.add(pid)
        left = positive_int(program.get("age_min"), "Минимальное значение возраста")
        right = positive_int(program.get("age_max"), "Максимальное значение возраста")
        if left > right:
            raise ValueError(f"Перепутаны границы возраста у программы {pid}.")
        if not left <= low <= high <= right:
            continue
        scheduled = positive_int(program.get("duration_minutes"), "Время программы")
        required = _tools(program.get("required_tools"), "required_tools")
        missing = [v for k, v in required.items() if known is not None and k not in known]
        if not required:
            availability = Fraction(1)
            tools_reason = "Обязательные инструменты отсутствуют в перечне."
        elif known is None:
            availability = Fraction(str(rules["unknown_availability"]))
            tools_reason = (
                "Инвентарь не указан. Уточнить наличие: " + ", ".join(required.values()) + "."
            )
        else:
            matched = len(required) - len(missing)
            availability = Fraction(matched, len(required))
            tools_reason = f"В наличии {matched} из {len(required)} обязательных инструментов."
        age_fit = Fraction(high - low + 1, right - left + 1)
        time_fit = Fraction(min(scheduled, minutes), max(scheduled, minutes))
        score = weights[0] * age_fit + weights[1] * time_fit + weights[2] * availability
        reasons = [
            f"Возраст группы {low}–{high}, программа для {left}–{right} лет.",
            f"Программа на {scheduled} мин, запрошено {minutes} мин.",
            tools_reason,
        ]
        if note := subgroup_note(count):
            reasons.append(note)
        item = Recommendation(
            program_id=pid,
            score=round(float(score), rules["score_digits"]),
            reasons=reasons,
            missing_tools=missing,
        )
        scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1]["program_id"]))
    return [item for _, item in scored]
