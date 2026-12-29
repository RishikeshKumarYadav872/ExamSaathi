"""A small server that speaks like the Tavily search API, so tests never search the real web.

CI runs it as a separate container (python fake_tavily.py). It uses only the standard library.
"""

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Request = dict[str, Any]


def results(*pages: tuple[str, str, str]) -> dict[str, Any]:
    return {
        "query": "...",
        "answer": None,
        "images": [],
        "results": [
            {"url": url, "title": title, "content": content, "score": 0.9, "raw_content": None}
            for url, title, content in pages
        ],
        "response_time": 0.5,
    }


def one_page(_: Request) -> dict[str, Any]:
    text = "The French Revolution began in 1789 with the storming of the Bastille."
    return results(("https://history.example/revolution", "The French Revolution", text))


@dataclass
class FakeTavily:
    respond: Callable[[Request], Any] = one_page
    status_code: int = 200
    failures: int = 0  # So many times "500" before the normal reply.
    delay_seconds: float = 0
    headers: dict[str, str] = field(default_factory=dict)
    requests: list[Request] = field(default_factory=list)
    keys: list[str | None] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)
    url: str = ""

    def start(self, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(request)
                fake.keys.append(self.headers.get("Authorization"))
                fake.paths.append(self.path)
                time.sleep(fake.delay_seconds)
                status = 500 if len(fake.requests) <= fake.failures else fake.status_code
                if status == 200:
                    reply = fake.respond(request)
                else:
                    reply = {"detail": {"error": f"Bad request: {request['query']}"}}
                body = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    for name, value in fake.headers.items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass  # The client stopped waiting.

            def log_message(self, format: str, *args: Any) -> None:
                pass

        server = ThreadingHTTPServer((host, port), Handler)
        self.url = f"http://{host}:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server


if __name__ == "__main__":
    FakeTavily().start("0.0.0.0", 9001)  # noqa: S104 - only inside a test container
    threading.Event().wait()
