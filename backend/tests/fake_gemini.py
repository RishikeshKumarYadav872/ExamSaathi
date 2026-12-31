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


def obedient_reply(data: dict[str, Any]) -> dict[str, Any]:
    """Fills in the right form for each step, but does not understand anything: it "answers"
    with the best passage, and finds every statement supported."""
    if "task" in data:
        return {"items": _study_items(data)}
    if "facts" in data and "wanted" in data:
        return {"facts": [fact["number"] for fact in data["facts"]][: data["wanted"]]}
    if "facts" in data:
        return {"verdicts": [{"fact": f["number"], "verdict": "supported"} for f in data["facts"]]}
    if "questions" in data:
        texts = [" ".join(passage["text"].split()) for passage in data["passages"]]
        return {
            "solutions": [
                {
                    "question": question["number"],
                    "correct_options": [
                        o["number"] for o in question["options"] if o["text"] in texts
                    ],
                }
                for question in data["questions"]
            ]
        }
    if "aspects" in data:
        return {"relations": [{"aspect": a["number"], "relation": "same"} for a in data["aspects"]]}
    if "earlier_messages" in data:
        return {"full_question": data["question"], "parts": [data["question"]]}
    if "statements" in data:
        numbers = [statement["number"] for statement in data["statements"]]
        return {
            "verdicts": [{"statement": n, "verdict": "supported"} for n in numbers],
            "coverage": [{"part": part["number"], "statements": numbers} for part in data["parts"]],
            "conflicts": [],
        }
    best = data["passages"][0]["text"]
    return {"statements": [{"text": best, "evidence": [{"passage": 1, "quote": best}]}]}


def _study_items(data: dict[str, Any]) -> list[dict[str, Any]]:
    """One item for each passage: a summary that repeats everything, or a question about it."""

    def fact(number: int) -> dict[str, Any]:
        text = data["passages"][number - 1]["text"]
        return {"text": text, "evidence": [{"passage": number, "quote": text}]}

    if data["task"] == "comparison":
        documents = [
            {"document": d["number"], "facts": [fact(d["passages"][0])]} for d in data["documents"]
        ]
        return [{"aspect": data["topic"], "documents": documents}]
    items = []
    for passage in data["passages"][: data["wanted"]]:
        item = fact(passage["number"])
        question = f"What does it say about {item['text'].split()[-1]}?"
        if data["task"] == "multiple_choice":
            wrong = [f"Wrong {n}" for n in range(1, 4)]
            item |= {"question": question, "correct_answer": item["text"], "wrong_answers": wrong}
        elif data["task"] in ("important_questions", "short_answer", "flashcards"):
            item = {"question": question, "answer": [item]}
        elif data["task"] == "notes":
            item["term"] = item["text"].split()[0]
        items.append(item)
    return items


def fill_form(schema: dict[str, Any], names: dict[str, Any] | None = None) -> Any:
    """The smallest reply that fits the form: every text is "Text", and every verdict is 1."""
    names = names if names is not None else schema.get("$defs", {})
    if "$ref" in schema:
        return fill_form(names[schema["$ref"].rsplit("/", 1)[-1]], names)
    if schema["type"] == "object":
        return {name: fill_form(field, names) for name, field in schema["properties"].items()}
    if schema["type"] == "array":
        return [fill_form(schema["items"], names)]
    return {"string": "Text", "integer": 1}[schema["type"]]


def repeat_best_passage(request: Request) -> dict[str, Any]:
    try:
        data = json.loads(request["input"])
    except ValueError:  # The judge of an evaluation gets a normal text, not our JSON.
        return completed(json.dumps(fill_form(request["response_format"]["schema"])))
    return completed(json.dumps(obedient_reply(data)))


class _Server(ThreadingHTTPServer):
    # The default is 5. Linux refuses more waiting connections than that, and then a test with
    # many students fails now and then, although nothing is wrong with the app.
    request_queue_size = 128


@dataclass
class FakeGemini:
    respond: Callable[[Request], dict[str, Any]] = repeat_best_passage
    status_code: int = 200
    retry_after: str | None = None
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
                    if fake.retry_after is not None:
                        self.send_header("Retry-After", fake.retry_after)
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


def play_scenarios(request: Request) -> dict[str, Any]:
    """Words in the question decide what happens, so a browser test can reach every result.

    "slowly": 3 seconds for each step, enough to press Stop.
    "dinosaurs": the documents say nothing about it. Web pages do.
    "disagree": another document says something else.
    " and also ": a question with two parts.
    "And ...": a follow-up question, which needs the first question of the chat.
    """
    if "slowly" in request["input"]:
        time.sleep(3)
    try:
        data = json.loads(request["input"])
    except ValueError:
        return repeat_best_passage(request)
    reply = obedient_reply(data)
    if "earlier_messages" in data:
        if data["earlier_messages"] and data["question"].startswith("And "):
            first = data["earlier_messages"][0]["text"]
            reply["full_question"] = f"{data['question']} (about: {first})"
        reply["parts"] = data["question"].split(" and also ")
    elif "statements" in data and "parts" in data:
        for part, coverage in zip(data["parts"], reply["coverage"], strict=True):
            if "dinosaurs" in part["text"] and _from_documents(data):
                coverage["statements"] = []
        if "disagree" in data["parts"][0]["text"]:
            used = data["passages"][data["statements"][0]["quotes"][0]["passage"] - 1]
            reply["conflicts"] = [
                {"statement": 1, "passage": other["number"], "quote": other["text"]}
                for other in data["passages"]
                if other["document"] != used["document"]
            ]
    elif (
        "passages" in data
        and _from_documents(data)
        and "dinosaurs" in data.get("question", "")
        and " and also " not in data["question"]
    ):
        reply["statements"] = []
    return completed(json.dumps(reply))


def _from_documents(data: dict[str, Any]) -> bool:
    return "document" in data["passages"][0]


if __name__ == "__main__":
    FakeGemini(play_scenarios).start("0.0.0.0", 9000)  # noqa: S104 - only inside a test container
    threading.Event().wait()
