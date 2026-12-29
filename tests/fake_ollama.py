"""A stand-in for Ollama, for tests only. Loading, thinking and answering take made-up times."""
import json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
LOAD, THINK, ANSWER = 2.0, 3.0, 0.5
MODELS = json.loads(os.environ.get("FAKE_MODELS") or '[{"name": "big:7b", "size": 2000}, {"name": "small:1b", "size": 1000}, {"name": "nomic-embed-text:latest", "size": 9000}, {"name": "giant:cloud", "size": 99999}, {"name": "far:70b", "size": 88888, "remote_host": "https://ollama.com"}]')
S = {"model": "", "until": 0.0, "ctx": 0, "seen": [], "gone": 0}; L = threading.Lock()
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def js(self, o, code=200):
        b = json.dumps(o).encode(); self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/api/tags": self.js({"models": MODELS})
        elif self.path == "/api/ps": self.js({"models": [{"name": S["model"]}] if time.time() < S["until"] else []})
        elif self.path == "/seen": self.js(S)
        elif self.path == "/api/version": self.js({"version": "stand-in"})
    def do_POST(self):
        r = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/generate": S["until"] = 0; return self.js({"done": True})
        q = r["messages"][-1]["content"]; ka = r["keep_alive"]; ctx = r["options"]["num_ctx"]
        with L:                                                   # one at a time, as Ollama's default is
            S["seen"].append({"think": r.get("think"), "ctx": ctx, "keep_alive": ka, "len": len(q), "user": q[:50], "tail": q[-60:], "model": r["model"], "said": [[m["role"], m["content"][:300], len(m["content"])] for m in r["messages"][1:]], "system": "".join(m["content"] for m in r["messages"] if m["role"] == "system")})
            # A question with DENSE in it counts a token a character, more than handaround can guess. An old Ollama does not know "truncate" and cuts in silence.
            real = sum(len(m["content"]) for m in r["messages"]) // (1 if "DENSE" in q else 5); old = os.environ.get("FAKE_OLD")
            if "TINY" in q: real = 40
            if real > ctx and not old and r.get("truncate") is False: return self.js({"error": "the input length exceeds the context length"}, 400)
            real = ctx * 2 if "GREEDY" in q else min(real, ctx); load = 0
            if time.time() > S["until"] or ctx != S["ctx"]: load = LOAD; time.sleep(LOAD)
            S["ctx"] = ctx; S["model"] = r["model"]
            if r.get("think") is not False: time.sleep(THINK)
            S["until"] = time.time() + 60 * int(ka[:-1])
            last = {"done": True, "done_reason": "stop", "load_duration": int(load * 1e9), "prompt_eval_count": real}
            if "NOTHINK" in q and "think" in r: return self.js({"error": "model does not support thinking"}, 400)
            if "QERROR" in q: return self.js({"error": "model fault"}, 500)
            if not r["stream"]: time.sleep(ANSWER); return self.js(dict(last, message={"content": "local answer"}))
            self.send_response(200); self.end_headers()
            try:
                for w in (["local ", "answer"] if "SLOW" not in q else ["w "] * 400):
                    time.sleep(ANSWER / 2); self.wfile.write((json.dumps({"message": {"content": w}, "done": False}) + "\n").encode()); self.wfile.flush()
                if "BREAKOFF" in q: return
                self.wfile.write((json.dumps(dict(last, message={"content": ""})) + "\n").encode())
            except OSError: S["gone"] += 1
s = ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H); s.daemon_threads = True; s.serve_forever()
