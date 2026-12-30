"""A stand-in for Ollama, for the tests only: python3 fake_ollama.py PORT

It answers the few calls that handaround makes, with made-up times for loading, thinking and answering. Words in a
question steer what goes wrong, so that a test can ask for a fault by name:

  DENSE     a token for every character, far more than handaround can guess
  TINY      reports that only 40 tokens arrived
  GREEDY    an engine that takes more than the working size
  NOTHINK   a model that does not know the "think" switch
  QERROR    the model fails
  BREAKOFF  the answer ends in the middle
  SLOW      writes 400 words, long enough to be interrupted

From the environment: FAKE_MODELS (the list of models as JSON), FAKE_OLD (an older Ollama that does not know "truncate"
and cuts a long text in silence).

GET /seen gives everything it was asked so far, so that a test can check what really arrived.
"""

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOAD_S, THINK_S, ANSWER_S = 2.0, 3.0, 0.5
# Two chat models, and three that must never be picked: one that only makes vectors, and two that run on other machines.
MODELS = json.loads(
    os.environ.get("FAKE_MODELS")
    or '[{"name": "big:7b", "size": 2000}, {"name": "small:1b", "size": 1000},'
    ' {"name": "nomic-embed-text:latest", "size": 9000}, {"name": "giant:cloud", "size": 99999},'
    ' {"name": "far:70b", "size": 88888, "remote_host": "https://ollama.com"}]'
)
# What the pretend Ollama remembers: the loaded model, until when, its working size, all questions, and how many answers
# nobody waited for.
STATE = {"model": "", "until": 0.0, "ctx": 0, "seen": [], "gone": 0}
ONE_AT_A_TIME = threading.Lock()  # as Ollama's default is


class Handler(BaseHTTPRequestHandler):
    """One request. ThreadingHTTPServer runs each in a thread of its own."""

    def log_message(self, *args):
        """Say nothing: the lines would end up between the results of the tests."""

    def send_json(self, answer, code=200):
        """A whole answer in one piece."""
        data = json.dumps(answer).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        """What is installed, what is loaded, and for the tests: what was asked."""
        if self.path == "/api/tags":
            self.send_json({"models": MODELS})
        elif self.path == "/api/ps":
            self.send_json({"models": [{"name": STATE["model"]}] if time.time() < STATE["until"] else []})
        elif self.path == "/seen":
            self.send_json(STATE)
        elif self.path == "/api/version":
            self.send_json({"version": "stand-in"})

    def do_POST(self):
        """A question, or with /api/generate the wish that the model leaves memory."""
        r = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/generate":
            STATE["until"] = 0
            return self.send_json({"done": True})
        with ONE_AT_A_TIME:
            return self.answer(r)

    def answer(self, r):
        """Note down the question, then answer it as Ollama would, faults included."""
        q, ctx = r["messages"][-1]["content"], r["options"]["num_ctx"]
        # Only the ends of long texts are kept: the tests send megabytes.
        STATE["seen"].append(
            {
                "think": r.get("think"),
                "ctx": ctx,
                "keep_alive": r["keep_alive"],
                "len": len(q),
                "user": q[:50],
                "tail": q[-60:],
                "model": r["model"],
                "said": [[m["role"], m["content"][:300], len(m["content"])] for m in r["messages"][1:]],
                "system": "".join(m["content"] for m in r["messages"] if m["role"] == "system"),
            }
        )
        tokens = sum(len(m["content"]) for m in r["messages"]) // (1 if "DENSE" in q else 5)
        if "TINY" in q:
            tokens = 40
        # Today's Ollama says when a text does not fit, if it is asked to. An older one cuts it and counts what is left.
        if tokens > ctx and not os.environ.get("FAKE_OLD") and r.get("truncate") is False:
            return self.send_json({"error": "the input length exceeds the context length"}, 400)
        tokens = ctx * 2 if "GREEDY" in q else min(tokens, ctx)
        load = 0
        if time.time() > STATE["until"] or ctx != STATE["ctx"]:  # another working size means loading again
            load = LOAD_S
            time.sleep(LOAD_S)
        STATE["ctx"], STATE["model"] = ctx, r["model"]
        if r.get("think") is not False:
            time.sleep(THINK_S)
        STATE["until"] = time.time() + 60 * int(r["keep_alive"][:-1])
        if "NOTHINK" in q and "think" in r:
            return self.send_json({"error": "model does not support thinking"}, 400)
        if "QERROR" in q:
            return self.send_json({"error": "model fault"}, 500)
        last = {"done": True, "done_reason": "stop", "load_duration": int(load * 1e9), "prompt_eval_count": tokens}
        if not r["stream"]:
            time.sleep(ANSWER_S)
            return self.send_json(dict(last, message={"content": "local answer"}))
        self.send_response(200)
        self.end_headers()
        try:
            for word in ["local ", "answer"] if "SLOW" not in q else ["w "] * 400:
                time.sleep(ANSWER_S / 2)
                self.wfile.write((json.dumps({"message": {"content": word}, "done": False}) + "\n").encode())
                self.wfile.flush()
            if "BREAKOFF" in q:
                return
            self.wfile.write((json.dumps(dict(last, message={"content": ""})) + "\n").encode())
        except OSError:
            # The other side hung up. A test counts on this: a stopped handaround must not leave the model writing.
            STATE["gone"] += 1


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler)
    server.daemon_threads = True  # so that the tests can end it while an answer is still being written
    server.serve_forever()
