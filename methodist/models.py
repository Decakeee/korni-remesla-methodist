"""Типы данных трёх публичных функций."""

from typing import Literal, TypedDict

Verdict = Literal["consistent", "inconsistent", "out_of_scope"]
IssueType = Literal["safety_violation", "fact_error", "unsupported_claim"]


class Violation(TypedDict):
    """Тип нарушения и проверяемое основание."""

    type: IssueType
    detail: str


class Verification(TypedDict):
    """Вердикт, объяснение нарушений и эвристическая уверенность в решении."""

    verdict: Verdict
    violations: list[Violation]
    confidence: float


class Recommendation(TypedDict):
    """Подходящая программа и обоснование её позиции."""

    program_id: str
    score: float
    reasons: list[str]
    missing_tools: list[str]


class Material(TypedDict):
    """Норма и итог в единицах исходного каталога."""

    name: str
    quantity_per_person: float
    total_quantity: float
    unit: str


class Estimate(TypedDict):
    """Ведомость материалов для одной программы."""

    items: list[Material]
    notes: list[str]
