"""Потребность в расходниках по утверждённым нормам программы."""

import math
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

from .config import POLICY
from .models import Estimate, Material


def positive_int(value: object, title: str) -> int:
    """Проверяет целочисленный параметр без неявного преобразования bool и float."""
    if type(value) is not int or value <= 0:
        raise ValueError(f"{title} должно быть целым числом больше нуля.")
    return value


def subgroup_note(count: int) -> str:
    """Формирует подсказку организатору при большой численности."""
    limit = POLICY["materials"]["subgroup_above"]
    if count > limit:
        return f"В группе {count} участников. Разделите группу на подгруппы (свыше {limit})."
    return ""


def calculate_materials(program: dict, participants_count: int) -> Estimate:
    """Умножает норму на группу. Округление до десятых выполняется после умножения."""
    count = positive_int(participants_count, "Количество участников")
    if not isinstance(program, dict):
        raise ValueError("Программа должна быть объектом.")
    rows = program.get("materials_calc")
    notes: list[str] = []
    items: list[Material] = []
    if rows is None or rows == []:
        notes.append("Нормы расхода не указаны. Уточните перечень и количество у методиста.")
    elif not isinstance(rows, list):
        raise ValueError("materials_calc должен быть списком или null.")
    else:
        for idx, row in enumerate(rows, start=1):
            if not isinstance(row, dict):
                raise ValueError(f"Строка материалов {idx} должна быть объектом.")
            name, unit = row.get("name"), row.get("unit")
            if (
                not isinstance(name, str)
                or not name.strip()
                or not isinstance(unit, str)
                or not unit.strip()
            ):
                raise ValueError(f"В строке материалов {idx} нужны название и единица.")
            try:
                rate = Decimal(str(row.get("per_person")))
                if not rate.is_finite() or rate < 0:
                    raise ValueError("Норма расхода должна быть конечной и неотрицательной.")
                with localcontext() as ctx:
                    ctx.prec = max(ctx.prec, len(rate.as_tuple().digits) + len(str(count)) + 2)
                    total = (rate * count).quantize(
                        Decimal(POLICY["materials"]["quantity_step"]), rounding=ROUND_HALF_UP
                    )
                if not math.isfinite(float(total)):
                    raise ValueError("Итог выходит за поддерживаемый диапазон.")
            except InvalidOperation as exc:
                raise ValueError(f"Некорректная норма расхода в строке {idx}.") from exc
            name = name.strip()
            canonical = POLICY["materials"]["name_corrections"].get(name, name)
            if canonical != name:
                notes.append(f"Название из каталога «{name}» приведено к «{canonical}».")
            items.append(
                Material(
                    name=canonical,
                    quantity_per_person=float(rate),
                    total_quantity=float(total),
                    unit=unit.strip(),
                )
            )
    if note := subgroup_note(count):
        notes.append(note)
    return Estimate(items=items, notes=notes)
