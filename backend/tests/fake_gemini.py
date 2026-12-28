"""A small server that speaks like the Gemini API, so tests cost nothing.

The tests use it with Google's real library, so they also check what we really send. CI runs
it as a separate container (python fake_gemini.py). It uses only the standard library.
"""

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

Request = dict[str, Any]


def completed(text: str, **changes: Any) -> dict[str, Any]:
    return {
        "id": "interaction-1",
        "status": "completed",
        "steps": [{"type": "model_output", "content": [{"type": "text", "text": text}]}],
        "usage": {"total_input_tokens": 100, "total_output_tokens": 20, "total_thought_tokens": 3},
        **changes,
    }


def repeat_best_passage(request: Request) -> dict[str, Any]:
    """The default: "answers" with the first passage. It does not understand anything."""
    best = json.loads(request["input"])["passages"][0]["text"]
    return completed(json.dumps({"answer_found": True, "answer": best}))


class _Server(ThreadingHTTPServer):
    # The default is 5. Linux refuses more waiting connections than that, and then a test with
    # many students fails now and then, although nothing is wrong with the app.
    request_queue_size = 128


@dataclass
class FakeGemini:
    respond: Callable[[Request], dict[str, Any]] = repeat_best_passage
    status_code: int = 200
    delay_seconds: float = 0
    requests: list[Request] = field(default_factory=list)
    api_keys: list[str | None] = field(default_factory=list)
    url: str = ""

    def start(self, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fake.requests.append(request)
                fake.api_keys.append(self.headers.get("x-goog-api-key"))
                time.sleep(fake.delay_seconds)
                if fake.status_code == 200:
                    reply = fake.respond(request)
                else:
                    # Real errors can repeat what we sent, so this one does too.
                    reply = {"error": {"code": "some_error", "message": str(request["input"])}}
                body = json.dumps(reply).encode()
                try:
                    self.send_response(fake.status_code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass  # The client stopped waiting.

            def log_message(self, format: str, *args: Any) -> None:
                pass

        server = _Server((host, port), Handler)
        self.url = f"http://{host}:{server.server_port}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return server


if __name__ == "__main__":
    FakeGemini().start("0.0.0.0", 9000)  # noqa: S104 - only inside a test container
    threading.Event().wait()
