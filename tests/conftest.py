"""Свежие копии открытых данных для каждого теста."""

import pytest

from methodist.config import ROOT, read_json


@pytest.fixture
def dataset() -> dict:
    """Приложение с базой знаний и контрольными запросами."""
    return read_json(ROOT / "dataset.json")


@pytest.fixture
def kb(dataset: dict) -> list[dict]:
    """База без эталонных меток ответов."""
    return dataset["knowledge_base"]


@pytest.fixture
def catalog() -> list[dict]:
    """Исходный справочник с пятью программами."""
    return read_json(ROOT / "catalog.json")
