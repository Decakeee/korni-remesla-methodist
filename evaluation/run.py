"""Исполняет обязательные и дополнительные сценарии, сверяет их с эталонами."""

import json
from itertools import product
from pathlib import Path

from methodist import calculate_materials, recommend_program
from methodist.config import POLICY, ROOT, read_json
from methodist.recommend import rank_with_policy
from methodist.verify import audit_answer

SIZES = (5, 10, 25)
LABELS = ("consistent", "inconsistent", "out_of_scope")


def _qa(case: dict, base: list[dict], primary: str | None) -> dict:
    checked = audit_answer(case["question"], case["answer"], base)
    result = checked["result"]
    first = next((v["type"] for v in result["violations"]), None)
    return {
        **case,
        "expected_primary": primary,
        **checked,
        "passed": case["expected"] == result["verdict"] and first == primary,
    }


def _estimate(program: dict, group_index: int, standards: dict) -> dict:
    n = SIZES[group_index]
    raw = calculate_materials(program, n)
    expected = [
        {
            "name": r["name"],
            "unit": r["unit"],
            "quantity_per_person": r["quantity_per_person"],
            "total_quantity": r["totals"][group_index],
        }
        for r in standards[program["id"]]
    ]
    notes = " ".join(raw["notes"]).lower()
    note_matches = (
        ("подгрупп" in notes) == (n > 20)
        and ("нормы расхода не указаны" in notes) == (not expected)
        and ("приведено" in notes) == (program["id"] == "el_mozaika")
    )
    return {
        "program_id": program["id"],
        "group": n,
        "expected_items": expected,
        **raw,
        "passed": raw["items"] == expected and note_matches,
    }


def _routing(rows: list[dict], threshold: float) -> dict:
    counts = dict(tp=0, fp=0, fn=0, tn=0)
    for row in rows:
        result = row["result"]
        hold = result["confidence"] < threshold or any(
            x["type"] == "safety_violation" for x in result["violations"]
        )
        key = {(True, True): "tp", (True, False): "fp", (False, True): "fn", (False, False): "tn"}[
            hold, row["review"]
        ]
        counts[key] += 1
    return {"threshold": threshold, **counts}


def _weight_comparison(queries: list[dict], catalog: list[dict]) -> list[dict]:
    """Сравнивает альтернативные веса при одном и том же жёстком фильтре."""
    chosen = POLICY["ranking"]
    fields = ("age_weight", "duration_weight", "tools_weight")
    variants = [
        ("Только длительность", (0, 1, 0)),
        ("Только возрастная точность", (1, 0, 0)),
        ("Только инвентарь", (0, 0, 1)),
        ("Почти равные веса", (0.34, 0.33, 0.33)),
        ("Основная политика", tuple(chosen[key] for key in fields)),
    ]
    results = []
    eligible = [q for q in queries if q["expected_top"] is not None]
    for label, weights in variants:
        policy = {**chosen, **dict(zip(fields, weights, strict=True))}
        errors = []
        for q in eligible:
            ranked = rank_with_policy(q["params"], catalog, policy)
            if not ranked or ranked[0]["program_id"] != q["expected_top"]:
                errors.append(q["id"])
        results.append(
            {
                "name": label,
                "weights": weights,
                "correct": len(eligible) - len(errors),
                "total": len(eligible),
                "errors": errors,
            }
        )
    return results


def evaluate() -> dict:
    """Считает показатели, используя эталонные метки только после вызова функций."""
    data = read_json(ROOT / "dataset.json")
    catalog = read_json(ROOT / "catalog.json")
    primary = read_json(ROOT / "evaluation/official_issues.json")
    reference = read_json(ROOT / "evaluation/materials_reference.json")
    qa = [_qa(q, data["knowledge_base"], primary.get(q["id"])) for q in data["qa_pairs"]]
    extra = [
        _qa(q, data["knowledge_base"], q["primary"])
        for q in read_json(ROOT / "evaluation/challenges.json")
    ]
    matching = []
    for case in data["matching_queries"]:
        ranked = recommend_program(case["params"], catalog)
        ids = [row["program_id"] for row in ranked]
        expected = case["expected_top"]
        rank = ids.index(expected) + 1 if expected in ids else None
        actual = ids[0] if ids else None
        matching.append(
            {
                **case,
                "ranked": ranked,
                "actual_top": actual,
                "expected_rank": rank,
                "passed": expected == actual,
            }
        )
    estimates = [_estimate(p, i, reference) for p, i in product(catalog, range(len(SIZES)))]
    eligible = [r for r in matching if r["expected_top"] is not None]
    matrix = {key: {k: 0 for k in LABELS} for key in LABELS}
    for r in qa:
        matrix[r["expected"]][r["result"]["verdict"]] += 1
    return {
        "official_qa": qa,
        "matching": matching,
        "estimates": estimates,
        "challenges": extra,
        "metrics": {
            "mandatory_passed": sum(r["passed"] for r in qa + matching + estimates),
            "mandatory_total": len(qa + matching + estimates),
            "challenges_passed": sum(r["passed"] for r in extra),
            "challenges_total": len(extra),
            "matrix_official": matrix,
            "mrr_eligible": sum(
                1 / r["expected_rank"] if r["expected_rank"] else 0 for r in eligible
            )
            / len(eligible),
            "eligible_queries": len(eligible),
            "empty_correct": sum(
                r["actual_top"] is None for r in matching if r["expected_top"] is None
            ),
            "routing": [_routing(extra, t) for t in (0.55, 0.65, 0.75, 0.80, 0.85)],
            "ranking_sensitivity": _weight_comparison(data["matching_queries"], catalog),
        },
    }


def _cell(value: object) -> str:
    return str(value).replace("|", r"\|").replace("\n", " ")


def _table(title: list[str], rows: list[list]) -> str:
    def line(values: list) -> str:
        return "| " + " | ".join(_cell(x) for x in values) + " |"

    return "\n".join([line(title), line(["---"] * len(title)), *(line(row) for row in rows)])


def render(result: dict) -> str:
    """Строит русскоязычный протокол с полными таблицами и допущениями."""
    metric = result["metrics"]
    qa, matching, extra = (result[n] for n in ("official_qa", "matching", "challenges"))
    ranking = POLICY["ranking"]
    review = POLICY["verification"]["review_below"]
    rows = []
    for q in qa:
        v = q["result"]
        evidence = (
            " ".join(x["detail"] for x in v["violations"])
            or ", ".join(s["id"] for s in q["sources"])
            or "Вопрос вне предметной области."
        )
        rows.append(
            [
                q["id"],
                q["expected"],
                v["verdict"],
                ", ".join(dict.fromkeys(x["type"] for x in v["violations"])) or "—",
                f"{v['confidence']:.2f}",
                "Да" if q["review_required"] else "Нет",
                evidence,
            ]
        )
    mrows = []
    for q in matching:
        top = next(iter(q["ranked"]), {})
        inventory = q["params"]["available_tools"]
        mrows.append(
            [
                q["id"],
                q["params"]["age"],
                q["params"]["duration_minutes"],
                "не указан" if inventory is None else ", ".join(inventory) or "пустой список",
                q["expected_top"] or "∅",
                q["actual_top"] or "∅",
                f"{top['score']:.4f}" if top else "—",
                ", ".join(top.get("missing_tools", [])) or "—",
            ]
        )
    material_rows = [
        [
            r["program_id"],
            r["group"],
            ", ".join(f"{x['name']} — {x['total_quantity']:.1f} {x['unit']}" for x in r["items"])
            or "Пусто",
            " ".join(r["notes"]) or "—",
        ]
        for r in result["estimates"]
    ]
    extra_rows = [
        [
            r["id"],
            r["question"],
            r["answer"] or "(пусто)",
            r["result"]["verdict"],
            (r["result"]["violations"] or [{"type": "—"}])[0]["type"],
            "Да" if r["review_required"] else "Нет",
        ]
        for r in extra
    ]
    threshold_rows = [
        [f"{t['threshold']:.2f}", t["tp"], t["fp"], t["fn"], t["tn"]] for t in metric["routing"]
    ]
    risk = [r for r in qa + extra if r["expected_primary"] == "safety_violation"]
    caught = sum(
        bool(r["result"]["violations"])
        and r["result"]["violations"][0]["type"] == "safety_violation"
        for r in risk
    )
    false_alarm = sum(
        r["expected_primary"] != "safety_violation"
        and any(v["type"] == "safety_violation" for v in r["result"]["violations"])
        for r in qa + extra
    )
    sections = [
        "# Результаты контрольного прогона",
        f"**Обязательные проверки — {metric['mandatory_passed']}/{metric['mandatory_total']}.** "
        f"Дополнительные случаи — {metric['challenges_passed']}/{len(extra)}. "
        f"Нарушения техники безопасности распознаны в {caught} из {len(risk)} размеченных случаев, ложных срабатываний — {false_alarm}.",
        "Протокол строится командой `python main.py`. Команда `python main.py --check` пересчитывает результаты и проверяет оба сохранённых файла. "
        "Полные ответы, фрагменты базы, исходные параметры, все кандидаты и причины доступны в [JSON-протоколе](reports/results.json).",
        "## 1. Проверка ответов методиста",
        _table(
            [
                "Пара",
                "Эталон",
                "Получено",
                "Типы нарушений",
                "Уверенность",
                "Методист",
                "Основание или источник",
            ],
            rows,
        ),
        "Поиск определяет тему по вопросу. Имя ремесла важнее случайного совпадения по инструменту. Далее проверяются полярность правила безопасности, возраст, длительность, инструменты и оставшиеся утверждения. "
        "Факты и обязательность действий берутся из переданных фрагментов. Отсутствие сведений о перчатках для дуба нельзя восполнить инструкцией для сосны. "
        "Вопрос о свойствах древесины остаётся предметным даже при отсутствии подтверждения в базе. При вопросе из другой области список нарушений пуст.",
        "Матрица ошибок на 12 исходных парах. В строках указан эталон, в столбцах — предсказание.",
        _table(
            ["Эталон", *LABELS],
            [[label, *[metric["matrix_official"][label][x] for x in LABELS]] for label in LABELS],
        ),
        "### Маршрут ручной проверки",
        f"Уверенность — порядковая эвристика, которая характеризует основание вердикта. Выбран строгий порог **confidence < {review:.2f}**. "
        "Опасный ответ всегда блокируется и передаётся методисту, даже если факт нарушения установлен уверенно. "
        "Обычная фактическая ошибка также даёт отрицательный вердикт. Низкая уверенность дополнительно запрашивает разбор человеком.",
        _table(
            [
                "Порог",
                "Переданы по разметке (TP)",
                "Лишние передачи (FP)",
                "Пропущенные (FN)",
                "Верно без передачи (TN)",
            ],
            threshold_rows,
        ),
        "Разметка ожидаемого маршрута сделана для 24 авторских примеров в `evaluation/challenges.json`. "
        "Порог 0.55 пропускает тематические вопросы без источника (уровень 0.60). Пороги 0.65 и 0.75 дают одинаковое решение на этих данных. "
        "Выбран 0.75 между слабым совпадением 0.60 и однозначно неподтверждённым утверждением в найденной теме 0.79. "
        "Порог 0.80 уже направляет такие уверенные отказы на лишний разбор. Вероятностная калибровка требует независимой разметки методистов.",
        "## 2. Подбор мастер-класса",
        _table(
            [
                "Запрос",
                "Возраст",
                "Мин",
                "Инвентарь",
                "Эталон top-1",
                "Получено",
                "Score",
                "Не хватает у лидера",
            ],
            mrows,
        ),
        f"Средний обратный ранг среди {metric['eligible_queries']} запросов с подходящим эталоном — **{metric['mrr_eligible']:.3f}**. "
        f"Корректных пустых выдач — **{metric['empty_correct']}/2**. Пустая выдача не увеличивает MRR.",
        f"Весь диапазон группы должен входить в возраст программы. После фильтра score = {ranking['age_weight']:.2f} × A + {ranking['duration_weight']:.2f} × D + {ranking['tools_weight']:.2f} × T. "
        "A — число целых возрастов в группе, делённое на число возрастов программы. Так специализированный мастер-класс получает преимущество перед универсальным при прочих равных. "
        "D = min(доступное время, длительность) / max(те же значения). T — доля подтверждённых обязательных инструментов.",
        "Длительности дан наибольший вес, поскольку расписание определяет возможность провести занятие целиком. "
        "Возраст уже защищён фильтром. Инвентарь влияет на порядок и список закупки, его можно дополнить. "
        "Это проектный выбор, а не веса, обученные на десяти примерах. При равном точном балле используется стабильная сортировка по `program_id`. "
        "В M2 пустой список обозначает отсутствие инструментов. В M4 `null` обозначает неизвестность и даёт T = 0.5 при наличии требований. "
        "Для программы без обязательных инструментов T = 1. Если длительность программы больше доступного времени, она остаётся кандидатом с меньшим баллом.",
        "### Чувствительность к весам",
        _table(
            ["Политика", "Веса A / D / T", "Верных top-1", "Ошибки"],
            [
                [
                    r["name"],
                    " / ".join(f"{w:.2f}" for w in r["weights"]),
                    f"{r['correct']}/{r['total']}",
                    ", ".join(r["errors"]) or "—",
                ]
                for r in metric["ranking_sensitivity"]
            ],
        ),
        "Для восьми запросов с подходящим эталоном достаточно одной длительности. Поэтому по приложению нельзя установить уникально лучшие веса. "
        "В расширенных тестах время и возраст фиксируются отдельно, чтобы проверить эффект неизвестного, пустого и полного инвентаря.",
        "## 3. Ведомость материалов",
        _table(["Программа", "Участники", "Итого на группу", "Примечания"], material_rows),
        "Итог равен норме, умноженной на численность. Округление `Decimal / ROUND_HALF_UP` выполняется один раз до десятых. "
        "Для липы пустая ведомость означает отсутствие норм. Значение ноль также не подставляется при пропущенной норме отдельного материала. "
        "Исправление «Кора елы» отражено в примечании. Значения и названия в исходном каталоге сохранены.",
        "В тексте KB8 говорится о группе больше **10** человек. Это правило проверки текстового ответа. "
        "Для расчёта материалов и организационной подсказки действует отдельный порог из задания — **больше 20**. Оба значения проверяются в своих сценариях.",
        "## 4. Дополнительные примеры",
        _table(
            ["Пример", "Вопрос", "Проверяемый ответ", "Вердикт", "Первое нарушение", "Методист"],
            extra_rows,
        ),
        "## Границы применения",
        "Словарь покрывает перечисленные ремёсла и распространённые варианты их названий. Проверка обнаруживает заявленные противоречия и отсутствие опоры, но не оценивает полноту педагогического ответа. "
        "Редкие перефразировки, сложные отрицания, ссылки на предыдущие реплики и новые правила техники безопасности требуют размеченных примеров. "
        "Лексическое совпадение не доказывает смысловую эквивалентность произвольных фраз. Вывод `consistent` сам по себе не разрешает публикацию новых инструкций детям.",
        "Для пилота нужны примеры реальных вопросов из разных площадок, независимая двойная разметка расхождений и стоимость ручной проверки. Для планирования закупок нужны размеры упаковок и остатки. "
        "Эталонная ведомость покрывает количество по норме. Статистика выше относится к указанным наборам и не оценивает качество на внешней выборке.",
    ]
    return "\n\n".join(sections) + "\n"


def artifacts(result: dict) -> dict[Path, str]:
    """Связывает сохраняемые файлы с их воспроизводимым содержимым."""
    return {
        ROOT / "RESULTS.md": render(result),
        ROOT / "reports/results.json": json.dumps(
            result, ensure_ascii=False, indent=2, allow_nan=False
        )
        + "\n",
    }
