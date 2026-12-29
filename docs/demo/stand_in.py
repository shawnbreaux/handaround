#!/usr/bin/env python3
"""Stand-ins for the two AIs, so that the video needs no account, no model and no network.

  stand_in.py -p QUESTION ...     plays agy, Antigravity's command line (this is how handaround calls it)
  stand_in.py --ollama PORT       plays Ollama on this machine, with one small model in it

They give the sample answers in texts.json (or the file named in DEMO_TEXTS) after a short, made-up wait.
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ONLINE_WAIT, LOCAL_WAIT = 6.0, 2.5         # seconds; a real review takes minutes

with open(os.environ.get("DEMO_TEXTS") or os.path.join(HERE, "texts.json"), encoding="utf-8") as f:
    TEXTS = json.load(f)


def play_agy(args):
    if args[:2] == ["login", "--status"]:
        print("Signed in as demo@example.com")
    elif args[:1] == ["usage"]:
        print("Demo\tWeekly Limit Remaining\t90%\tsoon")
    else:
        time.sleep(ONLINE_WAIT)
        print(json.dumps({"event": "result", "conversation_id": "demo", "status": "SUCCESS",
                          "response": TEXTS["online_answer"]}))


def play_ollama(port):
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, answer):
            data = json.dumps(answer).encode() + b"\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.send({"models": [{"name": "qwen3:8b", "size": 5200000000}]})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(LOCAL_WAIT)
            self.send({"message": {"content": TEXTS["local_answer"]}, "done": True, "done_reason": "stop"})

    HTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--ollama"]:
        play_ollama(int(sys.argv[2]))
    else:
        play_agy(sys.argv[1:])
