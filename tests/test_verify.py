"""Проверка эталонов, приоритета безопасности и зависимости от входной базы."""

from copy import deepcopy

import pytest

from methodist import verify_answer
from methodist.config import ROOT, read_json
from methodist.verify import audit_answer

ORIGINAL = read_json(ROOT / "dataset.json")["qa_pairs"]
FIRST_ISSUE = read_json(ROOT / "evaluation/official_issues.json")
EXTRA = read_json(ROOT / "evaluation/challenges.json")


@pytest.mark.parametrize("case", ORIGINAL + EXTRA, ids=lambda c: c["id"])
def test_verdict_and_violation(case: dict, kb: list[dict]) -> None:
    """Проверяется и метка, и первый тип ошибки, и маршрут ручного разбора."""
    output = audit_answer(case["question"], case["answer"], kb)
    result = verify_answer(case["question"], case["answer"], kb)
    assert result == output["result"]
    assert set(result) == {"verdict", "confidence", "violations"}
    assert result["verdict"] == case["expected"]
    assert 0.0 <= result["confidence"] <= 1.0
    assert all(set(v) == {"type", "detail"} and v["detail"] for v in result["violations"])
    assert next((v["type"] for v in result["violations"]), None) == case.get(
        "primary", FIRST_ISSUE.get(case["id"])
    )
    if result["verdict"] != "inconsistent":
        assert result["violations"] == []
    if "review" in case:
        assert output["review_required"] is case["review"]


def test_changing_current_source_changes_result(kb: list[dict]) -> None:
    """При смене длительности старый ответ отвергается, а новый проходит."""
    question = "Сколько длится роспись бересты?"
    for row in kb:
        row["text"] = row["text"].replace("90 минут", "105 минут")
    assert verify_answer(question, "105 минут.", kb)["verdict"] == "consistent"
    old = verify_answer(question, "90 минут.", kb)
    assert old["violations"][0]["type"] == "fact_error"
    assert "105" in old["violations"][0]["detail"]


def test_removed_safety_rule_is_not_invented(kb: list[dict]) -> None:
    """Удалённое ограничение перестаёт считаться установленным фактом."""
    case = ORIGINAL[3]
    newer = [s for s in kb if s["id"] != "KB4"]
    result = verify_answer(case["question"], case["answer"], newer)
    assert [v["type"] for v in result["violations"]] == ["unsupported_claim"]


def test_priority_survives_additional_error(kb: list[dict]) -> None:
    """Один ответ может противоречить времени и технике безопасности."""
    output = audit_answer(
        "Расскажите о плетении из дуба", "30 минут. Пистолет дети используют самостоятельно.", kb
    )
    assert [v["type"] for v in output["result"]["violations"]][:2] == [
        "safety_violation",
        "fact_error",
    ]
    assert output["review_required"]


def test_uncertain_sources_and_order(kb: list[dict]) -> None:
    """Конфликт источников сильнее случайного порядка передачи."""
    q = "Сколько длится выпиловка по липе?"
    single = audit_answer(q, "75 минут", kb)
    kb.append({"id": "совещание", "topic": "липа", "text": "Выпиловка по липе длится 85 минут."})
    a = audit_answer(q, "75 минут", kb)
    assert a == audit_answer(q, "75 минут", list(reversed(kb)))
    assert a["review_required"] and a["result"]["confidence"] < single["result"]["confidence"]
    assert a["result"]["violations"][0]["type"] == "unsupported_claim"


def test_new_independent_topic(kb: list[dict]) -> None:
    """Новая тема и произвольный ID работают без дообучения и регистрации."""
    row = {
        "id": "новая-методика",
        "topic": "глина",
        "text": "Лепка из глины для 6–9 лет, 40 минут. Инструменты: шаблоны.",
    }
    newer = [row, *kb]
    result = audit_answer("Сколько длится лепка из глины?", "40 минут.", newer)
    assert result["result"]["verdict"] == "consistent"
    assert [source["id"] for source in result["sources"]] == [row["id"]]
    assert (
        verify_answer("Сколько длится лепка из глины?", "35 минут.", newer)["violations"][0]["type"]
        == "fact_error"
    )


def test_verifier_uses_current_inventory(kb: list[dict]) -> None:
    """После изменения перечня инструмент оценивается по новой редакции."""
    for row in kb:
        row["text"] = row["text"].replace("клей ПВА, шаблоны", "лобзик, шаблоны")
    q = "Какой инструмент нужен для мозаики из еловой коры?"
    assert verify_answer(q, "Нужен лобзик.", kb)["verdict"] == "consistent"
    assert verify_answer(q, "Нужен клей ПВА.", kb)["violations"][0]["type"] == "fact_error"


def test_ambiguous_topic_and_missing_evidence(kb: list[dict]) -> None:
    """Два ремесла или пустая база требуют ручного разбора."""
    fuzzy = audit_answer("Сколько длится роспись бересты или мозаика из ели?", "90 минут", kb)
    clear = audit_answer("Сколько длится роспись бересты?", "90 минут", kb)
    assert fuzzy["result"]["confidence"] < clear["result"]["confidence"]
    assert fuzzy["review_required"]
    assert audit_answer("Название занятия?", "60 минут", [])["review_required"]
    assert audit_answer("", "60 минут", kb)["review_required"]


def test_identifiers_and_order_do_not_supply_answers(kb: list[dict]) -> None:
    """Ни идентификатор контрольного примера, ни номер фрагмента не решают задачу."""
    snapshot = deepcopy(kb)
    changed = [dict(s, id=f"источник-{n}") for n, s in enumerate(reversed(kb))]
    for q in ORIGINAL:
        actual = verify_answer(q["question"], q["answer"], changed)
        assert actual["verdict"] == q["expected"]
    assert kb == snapshot


def test_conflicting_safety_rules(kb: list[dict]) -> None:
    """Две редакции правила передаются на разрешение методисту."""
    kb.append({"id": "новая-редакция", "topic": "сосна", "text": "ТБ: перчатки не нужны."})
    result = audit_answer("Какие перчатки при резьбе по сосне?", "Работайте в перчатках.", kb)
    assert result["review_required"]
    assert result["result"]["violations"][0]["type"] == "unsupported_claim"


@pytest.mark.parametrize(
    "base", [[{"id": "a", "text": "нет темы"}], [{"id": "a", "topic": "б", "text": "в"}] * 2]
)
def test_bad_sources_are_reported(base: list[dict]) -> None:
    """Дефектная разметка не подменяется пустым успешным ответом."""
    with pytest.raises(ValueError):
        verify_answer("Вопрос", "Ответ", base)


@pytest.mark.parametrize(
    ("question", "answer", "expected"),
    [
        ("Какие правила для резьбы по сосне?", "Работать без перчаток нельзя.", "consistent"),
        ("Каковы правила работы с ножом?", "Стружку убирать не щёткой.", "safety_violation"),
        (
            "Кто использует клеевой пистолет в плетении из дуба?",
            "Пистолет использует взрослый.",
            "consistent",
        ),
        ("Что делать, если группа больше 10 человек?", "Не делите на подгруппы.", "fact_error"),
    ],
)
def test_polarity_and_administrative_rules(
    question: str, answer: str, expected: str, kb: list[dict]
) -> None:
    """Направление отрицания и категория требования меняют вид результата."""
    verdict = verify_answer(question, answer, kb)
    if expected == "consistent":
        assert verdict["verdict"] == expected, verdict
    else:
        assert verdict["violations"][0]["type"] == expected


def test_unknown_tool_from_new_catalog(kb: list[dict]) -> None:
    """Новый инструмент известен по методике без изменения встроенного словаря."""
    kb.append(
        {
            "id": "текстиль",
            "topic": "текстиль",
            "text": "Ткачество для 8–12 лет, 80 минут. Инструменты: челнок.",
        }
    )
    assert verify_answer("Как готовить текстиль?", "Нужен челнок.", kb)["verdict"] == "consistent"
    output = verify_answer("Какие инструменты для мозаики из ели?", "Нужен челнок.", kb)
    assert (
        output["violations"][0]["type"] == "fact_error"
        and "KB6" in output["violations"][0]["detail"]
    )
