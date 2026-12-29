#!/usr/bin/env python3
"""Step 1 of the video: run the real handaround on a made-up project and keep what it prints, with the times.

  python3 capture.py [--script PATH]        writes capture.json next to this file

The AIs are stand-ins (stand_in.py), everything else is the real script: what it holds back, how it runs the two jobs
side by side, and every line it prints. The claims that "Claude checks" in the video are tested here against the made-up
code as well, so the video cannot show a check that is not true. Everything temporary is removed at the end.
"""
import argparse
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

# The made-up project. Line 6 of shopping.py has a real bug, line 12 does not.
PROJECT = {
    "shopping.py": '"""Shopping list for the recipe box."""\n\n\ndef shopping_list(recipes):\n    items = []\n'
                   '    for i in range(len(recipes) - 1):\n        items += recipes[i]["needs"]\n'
                   '    return sorted(set(items))\n\n\ndef save(items, path):\n    with open(path, "w") as f:\n'
                   '        f.write("\\n".join(items))\n',
    "recipes.json": '[{"name": "Pancakes", "needs": ["eggs", "milk"]}, {"name": "Soup", "needs": ["leeks"]}]\n',
    "passwords.txt": "nothing real in here\n",
    "budget-confidential.md": "nothing real in here\n",
}


def prove_the_checks(folder):
    """The bug is there, and the second finding is wrong: save() does close its file."""
    spec = importlib.util.spec_from_file_location("shopping", os.path.join(folder, "shopping.py"))
    shopping = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(shopping)
    assert shopping.shopping_list(json.loads(PROJECT["recipes.json"])) == ["eggs", "milk"], "the last recipe is not missed"
    lines = PROJECT["shopping.py"].splitlines()
    assert "len(recipes) - 1" in lines[5] and lines[11].strip().startswith("with open("), "the line numbers moved"


def read_lines(stream, name, began, seen):
    for line in stream:
        seen.append({"at": round(time.monotonic() - began, 2), "on": name, "text": line.rstrip("\n")})


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--script", default=os.path.join(HERE, "..", "..", "handaround"))
    p.add_argument("--texts", default=os.path.join(HERE, "texts.json"))
    p.add_argument("--out", default=os.path.join(HERE, "capture.json"))
    a = p.parse_args()
    with open(a.texts, encoding="utf-8") as f:
        t = json.load(f)
    with socket.socket() as s:                       # a free port for the pretend Ollama
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    command = ["team", "--repo", t["project"], "--job", t["online"]["job"], t["online_question"],
               "--job", t["local"]["job"], t["local_question"] + " " + t["note"]]

    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, t["project"])
        os.mkdir(folder)
        for name, text in PROJECT.items():
            with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                f.write(text)
        prove_the_checks(folder)
        subprocess.run(["git", "init", "-q", folder], check=True)
        subprocess.run(["git", "-C", folder, "add", "-A"], check=True)
        env = dict(os.environ, DEMO_TEXTS=os.path.abspath(a.texts), HANDAROUND_AGY=os.path.join(HERE, "stand_in.py"),
                   HANDAROUND_OLLAMA="http://127.0.0.1:%d" % port,
                   HANDAROUND_HOME=os.path.join(tmp, "kept"))
        server = subprocess.Popen([sys.executable, os.path.join(HERE, "stand_in.py"), "--ollama", str(port)], env=env)
        try:
            for _ in range(100):                     # until the pretend Ollama answers
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.05)
            began, seen = time.monotonic(), []
            with subprocess.Popen([sys.executable, "-I", os.path.abspath(a.script)] + command, cwd=tmp, env=env,
                                  text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as run:
                readers = [threading.Thread(target=read_lines, args=(run.stdout, "out", began, seen)),
                           threading.Thread(target=read_lines, args=(run.stderr, "err", began, seen))]
                for r in readers:
                    r.start()
                for r in readers:
                    r.join()
            code = run.returncode
        finally:
            server.terminate()
            server.wait()
    if code:
        sys.exit("handaround ended with code %d: %s" % (code, seen))
    seen.sort(key=lambda l: l["at"])
    kept = [l["text"].split(": ", 2)[1:] for l in seen if "left out, " in l["text"]]
    result = {"files": list(PROJECT), "kept_back": {name: why.replace("left out, ", "") for why, name in kept}, "lines": seen}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    print("\n".join("%5.1f s  %s  %s" % (l["at"], l["on"], l["text"]) for l in seen))


if __name__ == "__main__":
    main()
