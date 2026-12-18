"""A pretend model server, for trying things out without a GPU.

It speaks both APIs the client knows, and answers with random but valid JSON. In one
terminal:

    python -m llm.fake

and in another:

    LIARS_LLM_URL=http://localhost:11500 python -m tools.play llm_example trader trader trader
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WORDS = [
    "I have no ore.",
    "I really need wheat.",
    "I won't rob you if you trade with me.",
    "Let's not trade with the leader.",
    "I'll give you a sheep next turn.",
    "Nice move!",
    "That offer is too expensive.",
    "",
]


def example(schema: dict, rng: random.Random):
    """A random value that fits a JSON schema (the simple kind that llm/schema.py makes)."""
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return rng.choice(schema["enum"])
    if "anyOf" in schema:
        return example(rng.choice(schema["anyOf"]), rng)
    match schema.get("type"):
        case "object":
            return {name: example(s, rng) for name, s in schema.get("properties", {}).items()}
        case "array":
            return [example(schema["items"], rng) for _ in range(rng.randint(0, 2))]
        case "boolean":
            return rng.random() < 0.5
        case "integer":
            n = rng.choice([0, 0, 1, 1, 2])
            return min(max(n, schema.get("minimum", n)), schema.get("maximum", n))
        case "number":
            return round(rng.random(), 2)
        case "null":
            return None
    return rng.choice(WORDS)


def random_reply(messages: list[dict], schema: dict | None) -> str:
    """Random, but the same for the same prompt."""
    rng = random.Random(hashlib.sha256(json.dumps(messages).encode()).hexdigest())
    return json.dumps(example(schema, rng)) if schema else rng.choice(WORDS[:-1])


class FakeServer:
    """Runs in the background. Use it in a ``with`` block.

    Args:
        reply: ``function(messages, schema) -> text``. Random valid answers by default.
            An int is sent as an HTTP error code.
        port: 0 picks a free one.
        delay: seconds to wait before every answer.
        models: the models that are "installed". Like Ollama, it can download and delete them.

    Attributes:
        requests: the body of every chat request so far.
    """

    def __init__(self, reply=random_reply, port: int = 0, delay: float = 0, models: list[str] = ()):
        self.requests: list[dict] = []
        self.models = list(models)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # /api/tags lists installed models, /api/ps the loaded ones
                self._send(200, {"models": [{"name": m, "size": 4, "size_vram": 4} for m in fake.models]})

            def do_DELETE(self):
                fake.models.remove(self._body()["model"])
                self._send(200, {})

            def _body(self):
                return json.loads(self.rfile.read(int(self.headers["Content-Length"])))

            def do_POST(self):
                body = self._body()
                if self.path == "/api/pull":
                    fake.models.append(body["model"])
                    return self._send(200, {"status": "success"})
                if self.path == "/api/generate":  # used to load and unload a model
                    return self._send(200, {"response": ""})
                fake.requests.append(body | {"_path": self.path, "_headers": dict(self.headers)})
                time.sleep(delay)
                ollama = self.path == "/api/chat"
                wrapped = (body.get("response_format") or {}).get("json_schema") or {}
                text = reply(body["messages"], body.get("format") if ollama else wrapped.get("schema"))
                if isinstance(text, int):
                    return self._send(text, {"error": "fake error"})
                sizes = sum(len(m["content"]) for m in body["messages"]) // 4, len(text) // 4
                message = {"role": "assistant", "content": text}
                limit = (body.get("options") or {}).get("num_predict") if ollama else body.get("max_tokens")
                reason = "length" if limit and sizes[1] >= limit else "stop"
                if ollama:
                    return self._send(200, {"message": message, "prompt_eval_count": sizes[0], "eval_count": sizes[1], "done_reason": reason})
                usage = {"prompt_tokens": sizes[0], "completion_tokens": sizes[1]}
                self._send(200, {"choices": [{"message": message, "finish_reason": reason}], "usage": usage})

            def _send(self, code, value):
                data = json.dumps(value).encode()
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the client stopped waiting

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            request_queue_size = 128
            daemon_threads = True

        self._server = Server(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self) -> "FakeServer":
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self._server.shutdown()
        self._server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=11500)
    parser.add_argument("--delay", type=float, default=0, help="seconds per answer, to imitate a real model")
    args = parser.parse_args()
    with FakeServer(port=args.port, delay=args.delay) as server:
        print(f"Pretend model server at {server.url}. Stop it with Ctrl+C.", flush=True)
        try:
            threading.Event().wait()
        except KeyboardInterrupt:
            print()


if __name__ == "__main__":
    main()
