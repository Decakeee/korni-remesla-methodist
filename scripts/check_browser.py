"""Браузерная проверка форм и совпадения Python-ответов в двух средах."""

import argparse
import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Page, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from methodist.config import read_json  # noqa: E402
from methodist.demo_api import dispatch  # noqa: E402
from methodist.server import DemoHandler  # noqa: E402


@contextmanager
def local_site(static: bool) -> Iterator[str]:
    """Отдаёт статическую сборку или HTTP API на свободном локальном порту."""
    handler = SimpleHTTPRequestHandler if static else DemoHandler
    path = ROOT / ("dist" if static else "web")
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(handler, directory=str(path))) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}/"
        finally:
            httpd.shutdown()
            thread.join()


def expect_result(page: Page, text: str) -> None:
    """Дожидается пересчёта и проверяет видимый результат."""
    expect(page.locator("#state")).to_have_text("Расчёт выполнен", timeout=90000)
    expect(page.locator("#output")).to_contain_text(text)


def exercise(page: Page, url: str, screenshots: Path | None) -> int:
    """Проверяет три формы, неопределённые данные и равенство с локальным Python."""
    origin = urlsplit(url).netloc
    external = []
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "request",
        lambda r: external.append(r.url)
        if urlsplit(r.url).scheme in {"http", "https"} and urlsplit(r.url).netloc != origin
        else None,
    )
    page.goto(url)
    expect_result(page, "Нарушение техники безопасности")
    expect(page.locator("#output")).to_contain_text("KB4")
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(screenshots / "desktop.png"), full_page=True)
    page.get_by_label("Пример из задания").select_option("Q5")
    expect_result(page, "Подтверждён базой")
    page.get_by_label("Ответ для проверки").fill("45 минут.")
    page.get_by_role("button", name="Проверить ответ", exact=True).click()
    expect_result(page, "Фактическая ошибка")
    page.get_by_text("Редактировать базу знаний").click()
    editor = page.get_by_label("Фрагменты базы (JSON)")
    editor.fill(editor.input_value().replace("90 минут", "45 минут"))
    page.get_by_role("button", name="Проверить ответ", exact=True).click()
    expect_result(page, "Подтверждён базой")
    editor.fill("[")
    page.get_by_role("button", name="Проверить ответ", exact=True).click()
    expect(page.locator("#output")).to_contain_text("синтаксис JSON")

    page.get_by_role("button", name="Подбор программы", exact=True).click()
    expect_result(page, "Резьба по сосне")
    page.get_by_label("Пример из задания").select_option("M7")
    expect_result(page, "Нет подходящей программы")
    page.get_by_label("Пример из задания").select_option("M4")
    expect_result(page, "Роспись бересты")
    expect(page.get_by_label("Инструменты через запятую")).to_be_disabled()
    page.get_by_role("button", name="Материалы", exact=True).click()
    expect_result(page, "5,0")
    page.get_by_label("Программа", exact=True).select_option("lipa_vypilovka")
    page.get_by_label("Количество участников").fill("25")
    page.get_by_role("button", name="Рассчитать материалы").click()
    expect_result(page, "подгруппы")
    expect(page.locator("#output")).to_contain_text("отсутствуют нормы")
    page.set_viewport_size({"width": 375, "height": 810})
    page.get_by_role("button", name="Проверка ответа", exact=True).click()
    page.get_by_label("Пример из задания").select_option("Q4")
    expect_result(page, "Нарушение техники безопасности")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    if screenshots:
        page.screenshot(path=str(screenshots / "mobile.png"), full_page=True)

    source = read_json(ROOT / "dataset.json")
    catalog = read_json(ROOT / "catalog.json")
    challenges = read_json(ROOT / "evaluation/challenges.json")
    cases = [
        ["verify", {k: row[k] for k in ("question", "answer")}]
        for row in source["qa_pairs"] + challenges
    ]
    cases += [["recommend", row["params"]] for row in source["matching_queries"]]
    cases += [
        ["materials", {"program_id": p["id"], "participants_count": n}]
        for p in catalog
        for n in (5, 10, 25)
    ]
    actual = page.evaluate(
        """async cases => {
        const results = [];
        for (const [op, payload] of cases) results.push(await window.callMethodist(op, payload));
        return results;
    }""",
        cases,
    )
    assert actual == [dispatch(op, params) for op, params in cases], (
        "Среды вернули разные результаты."
    )
    assert not errors, errors
    assert not external, external
    return len(cases)


def main() -> None:
    """По умолчанию исполняет полный тест API и готового дистрибутива Pages."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chrome", help="путь к системному Chromium или Chrome")
    parser.add_argument("--url", help="проверить уже опубликованный сайт")
    parser.add_argument("--screenshots", type=Path, help="сохранить два изображения демо")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.chrome, args=["--no-sandbox"])
        if args.url:
            page = browser.new_page(viewport={"width": 1280, "height": 870})
            print(exercise(page, args.url, args.screenshots), "сценариев на опубликованном сайте")
            page.close()
        else:
            for static in (False, True):
                with local_site(static) as url:
                    page = browser.new_page(viewport={"width": 1280, "height": 870})
                    print(
                        exercise(page, url, args.screenshots if static else None),
                        "сценариев, режим",
                        "Pages" if static else "локального API",
                    )
                    page.close()
        browser.close()


if __name__ == "__main__":
    main()
