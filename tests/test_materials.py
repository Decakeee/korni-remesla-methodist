"""Независимые эталоны расхода, десятичное округление и неполные данные."""

from copy import deepcopy
from itertools import product

import pytest

from methodist import calculate_materials
from methodist.config import ROOT, read_json

STANDARD = read_json(ROOT / "evaluation/materials_reference.json")
SIZES = (5, 10, 25)


@pytest.mark.parametrize(("pid", "size"), product(STANDARD, SIZES))
def test_reference_estimate(pid: str, size: int, catalog: list[dict]) -> None:
    """Сверяет названия, единицы, нормы, итоги и обязательные примечания."""
    program = next(p for p in catalog if p["id"] == pid)
    original = deepcopy(program)
    result = calculate_materials(program, size)
    assert set(result) == {"items", "notes"}
    assert result["items"] == [
        dict(
            name=row["name"],
            quantity_per_person=row["quantity_per_person"],
            total_quantity=row["totals"][SIZES.index(size)],
            unit=row["unit"],
        )
        for row in STANDARD[pid]
    ]
    notes = " ".join(result["notes"])
    assert ("подгруппы" in notes) == (size == 25)
    assert ("у методиста" in notes) == (pid == "lipa_vypilovka")
    assert ("Кора елы" in notes) == (pid == "el_mozaika")
    assert program == original


@pytest.mark.parametrize(
    ("rate", "count", "expected"),
    [(0.25, 1, 0.3), ("0.125", 2, 0.3), ("0.015", 10, 0.2), (0.1, 3, 0.3), (0, 5, 0.0)],
)
def test_round_once_after_multiplication(rate: str | float, count: int, expected: float) -> None:
    """Серединные десятичные значения округляются коммерческим способом."""
    new_program = {"materials_calc": [{"name": "Нить", "unit": "м", "per_person": rate}]}
    row = calculate_materials(new_program, count)["items"][0]
    assert row["total_quantity"] == expected
    assert row["quantity_per_person"] == float(rate)


@pytest.mark.parametrize("count", [0, -1, None, True, 2.5, "10"])
def test_invalid_count(count: object) -> None:
    """Некорректная численность отклоняется даже при отсутствии норм."""
    with pytest.raises(ValueError, match="целым"):
        calculate_materials({}, count)


@pytest.mark.parametrize("p", [{}, {"materials_calc": None}, {"materials_calc": []}])
def test_no_rates(p: dict) -> None:
    """Отсутствующее поле и null порождают понятное пояснение."""
    r = calculate_materials(p, 1)
    assert r["items"] == [] and "у методиста" in r["notes"][0]


@pytest.mark.parametrize(("count", "split"), [(10, False), (11, False), (20, False), (21, True)])
def test_subgroups_boundary(count: int, split: bool) -> None:
    """Организационный порог ведомости не смешивается с текстовым правилом KB8."""
    assert any("подгруппы" in n for n in calculate_materials({}, count)["notes"]) is split


@pytest.mark.parametrize("rate", ["совсем мало", -0.5, None, float("inf"), "NaN"])
def test_invalid_rates(rate: object) -> None:
    """Пропущенные, отрицательные и неконечные нормы не превращаются в ноль."""
    with pytest.raises(ValueError):
        calculate_materials(
            {"materials_calc": [{"name": "Нить", "unit": "м", "per_person": rate}]}, 2
        )
