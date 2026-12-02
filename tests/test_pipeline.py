"""Целостность опубликованного отчёта, контракты демонстрации и CLI."""

import json
import socket
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from evaluation.run import artifacts, evaluate
from methodist import calculate_materials, recommend_program, verify_answer
from methodist.config import ROOT
from methodist.demo_api import dispatch, json_call


def test_reports_equal_real_run() -> None:
    """Сохранённые в Git числа и разметка отчёта совпадают с новым прогоном."""
    result = evaluate()
    for path, content in artifacts(result).items():
        assert path.read_bytes() == content.encode("utf-8")
    metrics = result["metrics"]
    assert (metrics["mandatory_passed"], metrics["mandatory_total"]) == (37, 37)
    assert (metrics["challenges_passed"], metrics["challenges_total"]) == (24, 24)
    assert metrics["mrr_eligible"] == 1
    assert metrics["empty_correct"] == 2


def test_cli_any_working_directory(tmp_path: Path) -> None:
    """Запуск извне проекта находит исходные файлы по расположению пакета."""
    command = subprocess.run(
        [sys.executable, str(ROOT / "main.py"), "--check"],
        cwd=tmp_path,
        capture_output=True,
        check=False,
    )
    assert command.returncode == 0, command.stderr


def test_demo_exposes_only_inputs_and_returns_evidence() -> None:
    """Формы отправляют входные поля, а вердикт строит серверный пакет."""
    info = dispatch("init", {})
    assert "expected" not in info["questions"][0] and "expected_top" not in info["queries"][0]
    case = deepcopy(info["questions"][3])
    output = dispatch("verify", case)
    assert output["result"]["violations"][0]["type"] == "safety_violation"
    assert output["review_required"]
    assert "KB4" in [s["id"] for s in output["sources"]]


@pytest.mark.parametrize(
    ("operation", "data"),
    [
        ("verify", "[]"),
        ("verify", '{"question":"?", "answer":"!", "knowledge_base":null}'),
        ("materials", "{}"),
        ("recommend", "x"),
        ("несуществующая", "{}"),
    ],
)
def test_demo_returns_input_errors(operation: str, data: str) -> None:
    """Обе среды публикуют одинаковый JSON-конверт для ошибок ввода."""
    assert set(json.loads(json_call(operation, data))) == {"error"}


def test_stale_report_makes_cli_fail(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Режим CI замечает устаревшие файлы и оставляет их для просмотра."""
    import main as cli

    report = tmp_path / "RESULTS.md"
    report.write_text("старый результат", encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["main.py", "--check"])
    monkeypatch.setattr(cli, "artifacts", lambda result: {report: "новый результат"})
    assert cli.main() == 1
    assert report.read_text(encoding="utf-8") == "старый результат"


def test_core_with_network_disabled(
    dataset: dict, catalog: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Три публичные функции выполняются с запрещённым созданием сетевого сокета."""

    def forbid_network(*args: object, **kwargs: object) -> None:
        pytest.fail("Прикладной модуль попытался открыть сетевой сокет.")

    monkeypatch.setattr(socket, "socket", forbid_network)
    case = dataset["qa_pairs"][0]
    assert (
        verify_answer(case["question"], case["answer"], dataset["knowledge_base"])["verdict"]
        == "consistent"
    )
    assert (
        recommend_program(dataset["matching_queries"][0]["params"], catalog)[0]["program_id"]
        == "sosna_rezb"
    )
    assert calculate_materials(catalog[0], 5)["items"][0]["total_quantity"] == 10.0
