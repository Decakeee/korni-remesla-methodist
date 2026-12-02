"""Локальная демонстрация без внешних сервисов и сетевых библиотек."""

import threading
import webbrowser
from functools import partial
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

from .config import ROOT
from .demo_api import json_call


class DemoHandler(SimpleHTTPRequestHandler):
    """Отдаёт интерфейс и JSON только из локального демонстрационного приложения."""

    def do_POST(self) -> None:
        """Выполняет одну операцию без сохранения пользовательского ввода."""
        if not self.path.startswith("/api/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 128 * 1024:
                self.send_error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                return
            body = self.rfile.read(length).decode("utf-8")
        except (ValueError, UnicodeError):
            self.send_error(HTTPStatus.BAD_REQUEST)
            return
        response = json_call(self.path.removeprefix("/api/"), body).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


def serve(port: int, open_browser: bool) -> None:
    """Запускает сервер на loopback. Нулевой порт выбирается операционной системой."""
    handler = partial(DemoHandler, directory=str(ROOT / "web"))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Демонстрация доступна по адресу {url}", flush=True)
        if open_browser:
            threading.Timer(0.3, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
