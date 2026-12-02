"""Загрузка параметров, общих для командной строки и браузерной версии."""

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> Any:
    """Читает данные UTF-8, в том числе файлы с BOM."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


POLICY = read_json(ROOT / "config" / "catalog.json")
