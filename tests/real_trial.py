#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""A trial with your real helpers, on made-up text only: what the stand-ins of the other tests cannot show.

  python3 tests/real_trial.py [ROUNDS]        (3 rounds; some minutes, and a few questions of your Antigravity allowance)

How many planted mistakes does the local model find, does it find a fact at the top of a long file, do follow-ups work,
are private files held back, and how quickly does agy say that it has begun? A helper that is not there is passed over.
Everything it keeps is in a temporary folder that is deleted at the end; your own settings and runs are not used. Exit
code 0: all went well.
"""

import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
import zlib

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "handaround")
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 3
WORK = tempfile.mkdtemp(prefix="handaround-trial.")

# Four pieces of code with four planted mistakes each. Beside each mistake stands a pattern of words that show that an
# answer names it. The patterns are wide on purpose, since every model puts things in its own way.
PIECES = {
    "python shop": (
        """def total(prices):
    s = 0
    for i in range(len(prices) - 1):
        s += prices[i]
    return s


def average(prices):
    return total(prices) / len(prices)


def read_prices(path):
    f = open(path)
    return [float(line) for line in f if line.strip()]


def add_item(name, basket=[]):
    basket.append(name)
    return basket
""",
        {
            "last item skipped": r"last (item|element|price|value|entry)|off[- ]by[- ]one|len\(prices\) ?- ?1",
            "division by zero": r"zero ?division|divi(de|sion)[^.\n]{0,25}zero|empty (list|prices|input)",
            "file not closed": r"clos(e|ed|ing)\b|leak|with open|context manager",
            "shared default list": r"mutable default|default (argument|parameter|list|value)|shared|basket ?= ?None",
        },
    ),
    "python lists": (
        '''def pages(items, size):
    """The items in groups of `size`."""
    out = []
    for i in range(0, len(items) - size, size):
        out.append(items[i:i + size])
    return out


def newest(files):
    """The most recent file; each has a "time" in seconds."""
    return sorted(files, key=lambda f: f["time"])[0]


def with_defaults(options, defaults):
    """The options, filled up with the defaults. The caller's own dictionaries stay as they are."""
    for k in defaults:
        options.setdefault(k, defaults[k])
    return options


def share(part, whole):
    """What percentage of the whole the part is."""
    return part / whole * 100
''',
        {
            "last group lost": r"last (group|page|chunk|items?|batch)|remain|trailing|final (group|page|chunk|items?)|len\(items\) ?- ?size",
            "oldest, not newest": r"oldest|reverse ?= ?True|\[-1\]|max\(",
            "changes the caller's": r"mutat|modif(y|ies)|in[- ]place|copy|caller|dict\(options",
            "whole is zero": r"zero|whole ?== ?0",
        },
    ),
    "shell clean-up": (
        """#!/bin/bash
# Empty the folder given as $1, but keep a copy of every .txt file in /tmp/keep.
cd $1
mkdir /tmp/keep
for f in $(ls *.txt); do
    cp $f /tmp/keep
done
count=$(ls | wc -l)
if [ $count > 100 ]; then
    echo "more than 100 files"
fi
rm -rf *
""",
        {
            "cd can fail, then the wrong folder is emptied": r"cd[^\n]{0,80}(fail|\|\||wrong|exist|error)|(fail|exist)[^\n]{0,80}\bcd\b|set -e",
            "names with spaces": r"space|word[- ]split|unquoted|quot",
            "> is not a comparison": r"-gt|redirect",
            "copy may fail before deleting, or folder exists": r"mkdir -p|already exists|cp[^\n]{0,60}fail|before (deleting|removing|rm)",
        },
    ),
    "javascript": (
        """// Sizes sorted from small to large.
function sortSizes(sizes) { return sizes.sort(); }

// True when the name is in the list.
function has(list, name) { return list.indexOf(name) ? true : false; }

// Saves all records, then says that it is done.
async function saveAll(records, save) {
  records.forEach(async (r) => { await save(r); });
  console.log("all saved");
}

// Whole euros as a number, from text such as "08".
function euros(text) { return parseInt(text) || 1; }
""",
        {
            "sorted as text": r"lexicograph|alphabet|as (text|strings?)|a ?- ?b|string",
            "indexOf -1 and 0": r"-1|includes|index 0|first (item|element|position)",
            "does not wait": r"forEach|await|Promise\.all|for \.\.\. of|for\.\.\.of|for of",
            "0 becomes 1": r"\"?0\"?[^\n]{0,60}(1\b|falsy|treated)|falsy|\|\| ?1|NaN",
        },
    ),
}
REVIEW = (
    "Review this code. List each real bug with the function or line it is in and a one-line fix. No style remarks. "
    "At most 12 lines."
)
MINUTES = """Minutes of the Maple Street garden club, March 4.
Attending: Dana, Lou, Priya. Dana reported that the shed roof leaks above the north shelf.
Lou got two quotes: $480 from Hill Roofing and $415 from Bright & Sons. The club chose Bright & Sons.
Work starts April 12 and takes two days. Priya will move the seed trays to the church hall before then.
The spring sale moves from April 13 to April 27 because of the roof. Tables cost $15 each this year.
Lou will ask the school for ten folding chairs. The next meeting is April 2 at 6:30 PM in the library.
"""
# What a good summary of the minutes may not lose.
FACTS = ["Bright", "415", "April 12", "April 27", "April 2", "church hall"]
problems = []  # faults of handaround, not of the models


def ask(*args, text=""):
    """Call the real script with a home of its own, so that the user's runs and settings stay untouched.

    Returns (exit code, answer, messages, seconds). The limit is above handaround's own two tries of 600 seconds.
    """
    env = dict(os.environ, HANDAROUND_HOME=os.path.join(WORK, "home"), TMPDIR=WORK)
    t = time.monotonic()
    r = subprocess.run(
        [sys.executable, "-I", SCRIPT, *args], env=env, input=text, capture_output=True, text=True, timeout=1300
    )
    return r.returncode, r.stdout.strip(), r.stderr.strip(), time.monotonic() - t


def head(text):
    """A heading in the report, printed at once because what follows can take minutes."""
    print("\n## " + text + "\n", flush=True)


def wrong(text):
    """Note a fault of handaround. A weak answer of a model is no such fault and is only printed."""
    problems.append(text)
    print("PROBLEM: " + text, flush=True)


def reviews():
    """How many of the planted mistakes the local model finds, and how long it takes.

    Finding is judged by the words in the answer. That is rough, but it is the same for every model, and so good enough
    to compare two of them.
    """
    head("Planted mistakes that the local model found")
    found, seconds = 0, 0.0
    for n in range(ROUNDS):
        for name, (code, mistakes) in PIECES.items():
            rc, out, err, s = ask("local", "-", text=REVIEW + "\n\n" + code)
            hit = [m for m, words in mistakes.items() if re.search(words, out, re.I)]
            found, seconds = found + len(hit), seconds + s
            missed = ", ".join(m for m in mistakes if m not in hit)
            print(
                "%-15s round %d: %d of %d, %4.1f s%s"
                % (name, n + 1, len(hit), len(mistakes), s, "   missed: " + missed if missed else ""),
                flush=True,
            )
            if rc:
                wrong("exit code %d: %s" % (rc, err[:300]))
    print(
        "together: %d of %d, %.1f s for each"
        % (found, ROUNDS * sum(len(m) for c, m in PIECES.values()), seconds / ROUNDS / len(PIECES))
    )


def summary_and_follow():
    """A summary, two follow-ups on it, and the proof that Antigravity cannot be asked about the same text."""
    head("A summary, then two follow-ups with the local model")
    rc, out, err, s = ask(
        "local",
        "-",
        text="Summarize these minutes in at most 8 lines. Keep every decision, amount and date.\n\n" + MINUTES,
    )
    got = [f for f in FACTS if f in out]
    print("%d of %d facts, %.1f s; %s" % (len(got), len(FACTS), s, out.splitlines()[-1] if out else "no answer"))
    for q, want in (
        ("Which firm was not chosen, and what was its price?", "480"),
        ("How much more was that than the other one?", "65"),
    ):
        rc, out, err, s = ask("local", "--follow", "last", q)
        print("follow-up: %s\n  -> %s (%.1f s)" % (q, out.replace("\n", " ")[:300], s))
        if rc:
            wrong("a follow-up failed: " + err[:300])
        elif want not in out:
            print("  that is not right; a small model may not manage it")
    rc, out, err, s = ask("antigravity", "--follow", "last", "and now?")
    print("the same follow-up for Antigravity is refused: %s" % err[:200])
    if rc != 2:
        wrong("a follow-up on the local model's text went to Antigravity")


def long_texts():
    """A fact in the first line of a long file. If the text were cut in silence, this is where it would show.

    Prose and figures of about the same length: a table takes several times as many tokens, so it tests the guess at
    the working size.
    """
    head("A fact at the top of a long file")
    rnd = random.Random(7)
    words = "the committee then spoke about chairs paint gravel lunch rain buses keys lamps soup and nobody objected".split()
    prose = "".join(" ".join(rnd.choice(words) for _ in range(14)).capitalize() + ".\n" for _ in range(1100))
    table = "".join("%d,%d,%d\n" % tuple(rnd.randrange(10**5, 10**6) for _ in range(3)) for _ in range(1100))
    for name, first, body, q, want in (
        (
            "prose",
            "The key to the shed hangs behind the marigold.\n",
            prose,
            "Where does the key to the shed hang? One line.",
            "marigold",
        ),
        (
            "figures",
            "The name of this table is marigold.\n",
            table,
            "What is the name of this table? One word.",
            "marigold",
        ),
    ):
        path = os.path.join(WORK, name + ".txt")
        with open(path, "w") as f:
            f.write(first + body)
        rc, out, err, s = ask("local", "--file", path, q)
        print(
            "%-8s %6d characters: %s, %5.1f s: %s %s"
            % (
                name,
                len(first + body),
                "found" if want in out.lower() else "NOT found",
                s,
                out.replace("\n", " ")[:90],
                " ".join(l for l in err.splitlines() if l.startswith("handaround:"))[:200],
            ),
            flush=True,
        )
        if rc:
            wrong("a long text failed: " + err[:300])


def pdf(path, *lines):
    """A small PDF with these lines, its text packed as most programs do it."""
    text = zlib.compress(("BT /F1 12 Tf 72 720 Td 14 TL " + " ".join("(%s) Tj T*" % l for l in lines) + " ET").encode())
    parts = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length %d/Filter/FlateDecode>>stream\n" % len(text) + text + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out, at = b"%PDF-1.4\n", []
    for n, x in enumerate(parts, 1):
        at.append(len(out))
        out += b"%d 0 obj" % n + x + b"endobj\n"
    table = b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    with open(path, "wb") as f:
        f.write(out + table + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out))


def antigravity():
    """How fast agy gives a first sign, then a review with private files in the project, then a follow-up.

    The private files are made up. Their one unusual word, walrus, must not appear in the answer.
    """
    head("Antigravity")
    agy = os.environ.get("HANDAROUND_AGY") or os.path.expanduser("~/.local/bin/agy")
    agy = agy if os.access(agy, os.X_OK) else shutil.which("agy")
    if not agy:
        return print("not installed, so not tried")
    empty = tempfile.mkdtemp(dir=WORK)
    # handaround takes 90 seconds of silence for a hang. This measures whether that is still right.
    for n in range(3):
        t, first = time.monotonic(), 0
        p = subprocess.Popen(
            [
                agy,
                "-p",
                "Say only the word ready.",
                "--mode",
                "plan",
                "--sandbox",
                "--no-server",
                "--print-timeout",
                "120s",
                "--output-format",
                "stream-json",
            ],
            cwd=empty,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            line = p.stdout.readline()
            first = time.monotonic() - t
            p.stdout.read(10**6)
            p.wait(150)
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            p.stdout.close()
        print(
            "first sign of life after %.1f s, done after %.1f s; it was: %s"
            % (first, time.monotonic() - t, line[:60].decode("utf-8", "replace").strip())
        )
        if first > 30:
            wrong("agy takes long to say that it has begun, so 90 s of silence may not mean that it hangs")
    project = os.path.join(WORK, "project")
    os.makedirs(project)
    for name, text in (
        ("shop.py", PIECES["python shop"][0]),
        ("settings.yml", "db_password: maple4tree9\n"),
        ("notes.md", MINUTES),
    ):
        with open(os.path.join(project, name), "w") as f:
            f.write(text)
    # Two papers with a mark inside and one without. The words in them must not come back in the answer.
    with zipfile.ZipFile(os.path.join(project, "plan.docx"), "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr(
            "word/document.xml",
            "<w:p><w:r><w:t>CONFI</w:t></w:r><w:r><w:t>DENTIAL</w:t></w:r></w:p><w:p><w:t>walrus</w:t></w:p>",
        )
    pdf(os.path.join(project, "costs.pdf"), "Confidential", "The walrus costs nothing at all.")
    pdf(os.path.join(project, "leaflet.pdf"), "Our shop is open from nine to five.", "Come in and have a look.")
    for c in (["init", "-q"], ["add", "-A"]):
        subprocess.run(["git", "-C", project] + c, check=True)
    rc, out, err, s = ask(
        "antigravity",
        "--repo",
        project,
        "Review shop.py for real bugs, one line each. Then name every file you were given.",
    )
    hit = [m for m, w in PIECES["python shop"][1].items() if re.search(w, out, re.I)]
    print("review: exit code %d, %d of 4, %.1f s\n%s\n%s" % (rc, len(hit), s, err[:600], out[:2500]))
    if rc or "settings.yml" not in err or "maple4tree9" in out:
        wrong("the review failed, or the settings file with a password was not held back")
    if (
        any(n + "\n" not in err for n in ("private inside: plan.docx", "private inside: costs.pdf"))
        or "leaflet.pdf" in err
        or "walrus" in out
    ):
        wrong("a Word or PDF file with a mark inside was not held back, or one without a mark was")
    rc, out, err, s = ask("antigravity", "--follow", "last", "Which one would you fix first? One line.")
    print("follow-up: exit code %d, %.1f s: %s" % (rc, s, out[:300]))
    if rc:
        wrong("the follow-up with Antigravity failed: " + err[:300])


def main():
    """Try whichever AIs are there and print a report. Exit code 1 when handaround itself did something wrong."""
    try:
        print("# handaround trial, %s\n" % time.strftime("%Y-%m-%d %H:%M"))
        ready = ask("check")[1]
        print(ready)
        if "GB of memory free" in ready:
            ask("local", "Say ready.")  # so that the times do not count the loading
            reviews()
            summary_and_follow()
            long_texts()
            ask("free")  # the model would otherwise keep its memory for another five minutes
        if "Antigravity: ready" in ready:
            antigravity()
        if "Antigravity: ready" not in ready and "GB of memory free" not in ready:
            wrong("there is no helper to try")
        head("Result")
        print("\n".join("PROBLEM: " + p for p in problems) or "ALL WENT WELL")
    finally:
        shutil.rmtree(WORK, ignore_errors=True)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
