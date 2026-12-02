"""Одинаковые операции демонстрации для локального сервера и браузерного Python."""

import json
from functools import lru_cache

from . import calculate_materials, recommend_program
from .config import ROOT, read_json
from .verify import audit_answer


@lru_cache(maxsize=1)
def _demo_data() -> tuple[dict, list[dict]]:
    return read_json(ROOT / "dataset.json"), read_json(ROOT / "catalog.json")


def dispatch(operation: str, payload: dict) -> dict | list:
    """Обрабатывает ввод формы с теми же контрактами, что и пакет Python."""
    dataset, catalog = _demo_data()
    if not isinstance(payload, dict):
        raise ValueError("Ожидается объект JSON.")
    if operation == "init":
        return {
            "programs": catalog,
            "questions": [
                {k: q[k] for k in ("id", "question", "answer")} for q in dataset["qa_pairs"]
            ],
            "queries": [
                {"id": q["id"], "params": q["params"]} for q in dataset["matching_queries"]
            ],
            "knowledge_base": dataset["knowledge_base"],
        }
    if operation == "verify":
        base = payload.get("knowledge_base", dataset["knowledge_base"])
        if not isinstance(base, list):
            raise ValueError("База знаний должна быть списком.")
        return audit_answer(payload.get("question"), payload.get("answer"), base)
    if operation == "recommend":
        return recommend_program(payload, catalog)
    if operation == "materials":
        program = next((p for p in catalog if p["id"] == payload.get("program_id")), None)
        if program is None:
            raise ValueError("Выберите программу из каталога.")
        return calculate_materials(program, payload.get("participants_count"))
    raise ValueError("Неизвестная операция.")


def json_call(operation: str, message: str) -> str:
    """Строковый мост обеспечивает один формат ошибок в HTTP и в Web Worker."""
    try:
        envelope = {"data": dispatch(operation, json.loads(message))}
    except (ValueError, TypeError) as exc:
        envelope = {"error": str(exc)}
    return json.dumps(envelope, ensure_ascii=False, allow_nan=False)
