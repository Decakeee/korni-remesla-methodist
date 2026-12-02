"""Возрастные границы, численный эталон score и свойства упорядочивания."""

from copy import deepcopy
from fractions import Fraction

import pytest

from methodist import recommend_program
from methodist.config import ROOT, read_json
from methodist.recommend import parse_age

QUERIES = read_json(ROOT / "dataset.json")["matching_queries"]


@pytest.mark.parametrize(
    ("value", "bounds"),
    [
        (9, (9, 9)),
        (" 9–11 ", (9, 11)),
        ("9-11лет", (9, 11)),
        ("7-12", (7, 12)),
        ("от 9 до 11 лет", (9, 11)),
        ("10 лет", (10, 10)),
        ("9‑11", (9, 11)),
    ],
)
def test_age_formats(value: object, bounds: tuple[int, int]) -> None:
    """Поддерживаются типы и способы записи из интерфейса и выгрузок."""
    assert parse_age(value) == bounds


@pytest.mark.parametrize(
    "value", [True, 9.5, None, "", "12–7", "0", -1, "около десяти", "9 лет 15"]
)
def test_bad_age(value: object) -> None:
    """Возраст не угадывается при некорректной или неоднозначной записи."""
    with pytest.raises(ValueError):
        parse_age(value)


@pytest.mark.parametrize("case", QUERIES, ids=lambda q: q["id"])
def test_reference_top(case: dict, catalog: list[dict]) -> None:
    """Проверяются весь диапазон, объяснения и каждый ожидаемый лидер."""
    result = recommend_program(case["params"], catalog)
    assert (result[0]["program_id"] if result else None) == case["expected_top"]
    assert all(
        set(r) == {"program_id", "score", "reasons", "missing_tools"} and len(r["reasons"]) >= 3
        for r in result
    )
    assert all(0 <= r["score"] <= 1 for r in result)
    assert [r["score"] for r in result] == sorted((r["score"] for r in result), reverse=True)
    lo, hi = parse_age(case["params"]["age"])
    selected = {r["program_id"] for r in result}
    assert selected == {p["id"] for p in catalog if p["age_min"] <= lo <= hi <= p["age_max"]}


def test_exact_score_and_missing_tools(catalog: list[dict]) -> None:
    """Независимый численный эталон для одной группы и частичного инвентаря."""
    result = recommend_program(QUERIES[8]["params"], catalog)[0]
    expected = Fraction(1, 4) * Fraction(1, 3) + Fraction(3, 5) + Fraction(3, 20) * Fraction(1, 3)
    assert result["score"] == round(float(expected), 4) == 0.7333
    assert result["missing_tools"] == ["молоток", "стусло"]
    assert "подгруппы" in " ".join(result["reasons"])


def test_unknown_empty_full_and_synonyms(catalog: list[dict]) -> None:
    """Пустой перечень, неизвестность, подтверждённое наличие и дубли различаются."""
    p = next(p for p in catalog if p["id"] == "lipa_vypilovka")
    base = dict(age=11, duration_minutes=75, participants_count=6)

    def score(tools: list[str] | None) -> dict:
        return recommend_program(dict(base, available_tools=tools), [p])[0]

    empty, unknown, full = score([]), score(None), score(["ЛОБЗИК", "наждачка", "наждачная бумага"])
    assert empty["score"] < unknown["score"] < full["score"]
    assert empty["missing_tools"] == p["required_tools"]
    assert full["missing_tools"] == unknown["missing_tools"] == []
    assert "Уточнить наличие" in " ".join(unknown["reasons"])


def test_no_tools_and_tie(catalog: list[dict]) -> None:
    """Нулевые требования и сортировка при равном счёте воспроизводимы."""
    p = next(p for p in catalog if p["id"] == "bereza_rospis")
    programs = [dict(p, id="z"), dict(p, id="a")]
    params = dict(age="7-12", duration_minutes=90, participants_count=5, available_tools=None)
    original = deepcopy(programs)
    result = recommend_program(params, programs)
    assert recommend_program(params, list(reversed(programs))) == result
    assert [(r["program_id"], r["score"], r["missing_tools"]) for r in result] == [
        ("a", 1.0, []),
        ("z", 1.0, []),
    ]
    assert programs == original


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("duration_minutes", 0),
        ("duration_minutes", True),
        ("participants_count", -2),
        ("available_tools", "всё есть"),
        ("available_tools", [""]),
    ],
)
def test_invalid_parameters(field: str, value: object, catalog: list[dict]) -> None:
    """Дефекты параметров объясняются вызывающему коду."""
    with pytest.raises(ValueError):
        recommend_program({**QUERIES[0]["params"], field: value}, catalog)


def test_invalid_catalog(catalog: list[dict]) -> None:
    """Конфликтующие первичные ключи не создают дубликаты в выдаче."""
    with pytest.raises(ValueError, match="уникальный"):
        recommend_program(QUERIES[0]["params"], [catalog[0], catalog[0]])


def test_all_ages_and_overlapping_groups(catalog: list[dict]) -> None:
    """Частичного пересечения возрастов недостаточно для включения всей группы."""
    for lo in range(1, 17):
        for hi in range(lo, 17):
            params = dict(QUERIES[0]["params"], age=f"{lo}–{hi}")
            ids = {x["program_id"] for x in recommend_program(params, catalog)}
            assert ids == {p["id"] for p in catalog if p["age_min"] <= lo <= hi <= p["age_max"]}
