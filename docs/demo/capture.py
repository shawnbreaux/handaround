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
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))

# The made-up project. Line 6 of shopping.py has a real bug, line 12 does not. The last file has a harmless name; what
# keeps it here is the word at the top of the document itself.
PROJECT = {
    "shopping.py": '"""Shopping list for the recipe box."""\n\n\ndef shopping_list(recipes):\n    items = []\n'
    '    for i in range(len(recipes) - 1):\n        items += recipes[i]["needs"]\n'
    '    return sorted(set(items))\n\n\ndef save(items, path):\n    with open(path, "w") as f:\n'
    '        f.write("\\n".join(items))\n',
    "recipes.json": '[{"name": "Pancakes", "needs": ["eggs", "milk"]}, {"name": "Soup", "needs": ["leeks"]}]\n',
    "passwords.txt": "nothing real in here\n",
    "party-plan.docx": ["Confidential", "nothing real in here"],
}


def write_file(path, content):
    """Write one file of the project. A list becomes a small Word file with one paragraph for each entry."""
    if isinstance(content, str):
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return
    paragraphs = "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % line for line in content)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document><w:body>%s</w:body></w:document>" % paragraphs)


def prove_the_checks(folder):
    """Stop unless both findings that the video judges are judged rightly on the made-up code.

    The bug is there: the last recipe is missed. And the second finding is wrong: save() does close its file. The line
    numbers that the video shows are checked too, since they move when somebody edits PROJECT.
    """
    spec = importlib.util.spec_from_file_location("shopping", os.path.join(folder, "shopping.py"))
    shopping = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(shopping)
    assert shopping.shopping_list(json.loads(PROJECT["recipes.json"])) == [
        "eggs",
        "milk",
    ], "the last recipe is not missed"
    lines = PROJECT["shopping.py"].splitlines()
    assert "len(recipes) - 1" in lines[5] and lines[11].strip().startswith("with open("), "the line numbers moved"


def read_lines(stream, name, began, seen):
    """Keep every line of one output with the moment it came. Runs in a thread, one for each of the two outputs.

    Both have to be read at the same time: a program that fills one pipe while nobody reads it stands still.
    """
    for line in stream:
        seen.append({"at": round(time.monotonic() - began, 2), "on": name, "text": line.rstrip("\n")})


def main():
    """Make the project, run the script on it, and write down what it printed and when."""
    p = argparse.ArgumentParser()
    p.add_argument("--script", default=os.path.join(HERE, "..", "..", "handaround"))
    p.add_argument("--texts", default=os.path.join(HERE, "texts.json"))
    p.add_argument("--out", default=os.path.join(HERE, "capture.json"))
    a = p.parse_args()
    with open(a.texts, encoding="utf-8") as f:
        t = json.load(f)
    with socket.socket() as s:  # a free port for the pretend Ollama
        s.bind(("127.0.0.1", 0))
        # The system names a free one. Closed again at once, so that the pretend Ollama can have it.
        port = s.getsockname()[1]
    command = [
        "team",
        "--repo",
        t["project"],
        "--job",
        t["online"]["job"],
        t["online_question"],
        "--job",
        t["local"]["job"],
        t["local_question"] + " " + t["note"],
    ]

    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, t["project"])
        os.mkdir(folder)
        for name, content in PROJECT.items():
            write_file(os.path.join(folder, name), content)
        prove_the_checks(folder)
        subprocess.run(["git", "init", "-q", folder], check=True)
        subprocess.run(["git", "-C", folder, "add", "-A"], check=True)
        # The script's own folder is a temporary one, so the runs of the person who makes the video stay out of it.
        env = dict(
            os.environ,
            DEMO_TEXTS=os.path.abspath(a.texts),
            HANDAROUND_AGY=os.path.join(HERE, "stand_in.py"),
            HANDAROUND_OLLAMA="http://127.0.0.1:%d" % port,
            HANDAROUND_HOME=os.path.join(tmp, "kept"),
        )
        server = subprocess.Popen([sys.executable, os.path.join(HERE, "stand_in.py"), "--ollama", str(port)], env=env)
        try:
            for _ in range(100):  # until the pretend Ollama answers
                try:
                    urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.05)
            began, seen = time.monotonic(), []
            with subprocess.Popen(
                [sys.executable, "-I", os.path.abspath(a.script)] + command,
                cwd=tmp,
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            ) as run:
                readers = [
                    threading.Thread(target=read_lines, args=(run.stdout, "out", began, seen)),
                    threading.Thread(target=read_lines, args=(run.stderr, "err", began, seen)),
                ]
                for r in readers:
                    r.start()
                for r in readers:
                    r.join()
            code = run.returncode
        finally:
            # Also when the script failed: a server left behind would keep its port and its memory.
            server.terminate()
            server.wait()
    if code:
        sys.exit("handaround ended with code %d: %s" % (code, seen))
    seen.sort(key=lambda l: l["at"])
    # The reasons in the video are the script's own words and not written by hand.
    kept = [l["text"].split(": ", 2)[1:] for l in seen if "left out, " in l["text"]]
    result = {
        "files": list(PROJECT),
        "kept_back": {name: why.replace("left out, ", "") for why, name in kept},
        "lines": seen,
    }
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    print("\n".join("%5.1f s  %s  %s" % (l["at"], l["on"], l["text"]) for l in seen))


if __name__ == "__main__":
    main()
