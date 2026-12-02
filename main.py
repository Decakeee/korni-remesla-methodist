"""Точка входа для пайплайна, проверки протокола и демонстрации."""

import argparse

from evaluation.run import artifacts, evaluate
from methodist import calculate_materials, recommend_program, verify_answer

__all__ = ["calculate_materials", "recommend_program", "verify_answer"]


def main() -> int:
    """Без параметров выполняет все сценарии и обновляет файлы результатов."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="сверить пересчитанные результаты с сохранёнными"
    )
    mode.add_argument("--demo", action="store_true", help="запустить демонстрацию в браузере")
    parser.add_argument("--port", type=int, default=8765, help="порт локальной демонстрации")
    parser.add_argument(
        "--no-browser", action="store_true", help="пропустить автоматическое открытие браузера"
    )
    args = parser.parse_args()
    if args.demo:
        from methodist.server import serve

        serve(args.port, not args.no_browser)
        return 0
    result = evaluate()
    metrics = result["metrics"]
    errors = []
    for path, content in artifacts(result).items():
        if args.check:
            if not path.is_file() or path.read_bytes() != content.encode("utf-8"):
                errors.append(path.name)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode("utf-8"))
    print(
        f"Обязательные сценарии {metrics['mandatory_passed']}/{metrics['mandatory_total']}. "
        f"Дополнительные {metrics['challenges_passed']}/{metrics['challenges_total']}."
    )
    if errors:
        print("Нужно обновить протокол командой python main.py. Расхождения в " + ", ".join(errors))
    return int(
        bool(errors)
        or metrics["mandatory_passed"] != metrics["mandatory_total"]
        or metrics["challenges_passed"] != metrics["challenges_total"]
    )


if __name__ == "__main__":
    raise SystemExit(main())
