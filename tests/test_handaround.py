"""Tests of handaround against the stand-ins: python3 run_all.py runs them all, this file alone does so more slowly.

The tests call the real script the way a user does, as a program of its own, and look at what comes out: exit code,
answer, messages, and above all what reached the pretend AIs (fake_agy and fake_ollama.py). Nothing inside the script is
replaced, so a test that passes says something about the program that is installed.

Each test has an empty folder of its own as home, settings and temporary folder. After each one tearDown checks that no
temporary file was left behind; run_all.py also fails on a file that a test forgot to close.

Words such as HANG or DENSE in a question make a pretend AI go wrong in a certain way. The lists are at the top of the
two stand-ins.
"""

import base64
import glob
import gzip
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "handaround")
PORT = int(os.environ.get("TEST_PORT", "19434"))
NOBODY = "http://127.0.0.1:9"  # an address where nothing answers
# How long the hanging child of the stand-in sleeps, and so its exact command line. A number of its own for each group
# of tests, so that groups side by side do not take each other's children for their own.
NAP = str(400 + PORT % 10)


def put(path, content):
    """Write a file, text or bytes, exactly as given."""
    data = content if isinstance(content, (bytes, bytearray)) else content.encode("utf-8")
    with open(path, "wb") as f:
        f.write(data)


def get_bytes(path):
    """The bytes of a file."""
    with open(path, "rb") as f:
        return f.read()


def get(path):
    """The text of a file, line ends as they are."""
    return get_bytes(path).decode("utf-8")


def fetch(url):
    """What an address answers, as JSON."""
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def still_running():
    """The numbers of hanging children that nobody stopped. "" is what every test wants to see."""
    return subprocess.run(["pgrep", "-fx", "sleep " + NAP], capture_output=True, text=True).stdout


def server(command, port, path="/", env=None):
    """Start a Python program that listens on this port, and wait until it answers. End it with stop()."""
    p = subprocess.Popen([sys.executable] + command, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):  # ten seconds; a test that needs it then fails with a message that says more
        try:
            urllib.request.urlopen("http://127.0.0.1:%d%s" % (port, path), timeout=1).close()
            break
        except OSError:
            time.sleep(0.05)
    return p


def stop(p):
    """End a program for certain, and take note of its end so that it does not stay behind as a zombie."""
    p.kill()
    p.wait()


class T(unittest.TestCase):
    """All tests. One class, so that all of a group share one pretend Ollama, which takes a moment to start."""

    @classmethod
    def setUpClass(cls):
        """Start the pretend Ollama that this group's tests talk to."""
        cls.ollama = server([HERE + "/fake_ollama.py", str(PORT)], PORT, "/api/version")

    @classmethod
    def tearDownClass(cls):
        """End it, or it would stay on after the tests and keep its port."""
        stop(cls.ollama)

    def setUp(self):
        """A home of its own for each test. Nothing of the person who runs the tests is read or changed."""
        self.d = tempfile.TemporaryDirectory()
        d = self.d.name
        os.makedirs(d + "/t")
        self.settings()
        self.env = dict(
            os.environ,
            HANDAROUND_HOME=d + "/team",
            HANDAROUND_AGY=HERE + "/fake_agy",
            HANDAROUND_OLLAMA="http://127.0.0.1:%d" % PORT,
            HOME=d + "/home",
            FAKE_NAP=NAP,
            FAKE_LOG=d + "/log",
            READ_S="0.5",
            ANSWER_S="0.2",
            TMPDIR=d + "/t",
        )

    def tearDown(self):
        """However a test went, the script must have cleared up after itself."""
        try:
            self.assertEqual(os.listdir(self.d.name + "/t"), [], "temporary files left behind")
        finally:
            self.d.cleanup()

    # --- helpers: calling the script, and looking at what the pretend AIs got
    def settings(self, **own):
        """The settings that most tests use: two private words, and one that must never go online."""
        os.makedirs(self.d.name + "/team", mode=0o700, exist_ok=True)
        values = {"private_words": ["confidential", "hand off"], "never_online": ["maple farm"]}
        put(self.d.name + "/team/settings.json", json.dumps(dict(values, **own)))

    def ask(self, *args, inp="", **env):
        """Call handaround and wait for its end. The result also has .s, the seconds that it took."""
        began = time.time()
        r = subprocess.run(
            [sys.executable, "-I", SCRIPT, *args],
            input=inp,
            capture_output=True,
            text=True,
            env=dict(self.env, **env),
            timeout=90,
        )
        r.s = time.time() - began
        return r

    def begin(self, *args):
        """Call handaround and do not wait: for the tests that stop it half way."""
        command = [sys.executable, "-I", SCRIPT, *args]
        return subprocess.Popen(command, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def another_ollama(self, port, **env):
        """A second pretend Ollama with other models or faults: (the process, its address). It ends with the test."""
        p = server([HERE + "/fake_ollama.py", str(port)], port, "/api/version", dict(self.env, **env))
        self.addCleanup(stop, p)
        return p, "http://127.0.0.1:%d" % port

    def site(self, folder):
        """A web site with the files of a folder; returns its address. It ends with the test."""
        port = PORT + 200
        self.addCleanup(stop, server(["-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", folder], port))
        return "http://127.0.0.1:%d/" % port

    def calls(self):
        """Every question that the pretend Antigravity got, as the list of its arguments."""
        if not os.path.exists(self.d.name + "/log"):
            return []
        return [json.loads(l) for l in get(self.d.name + "/log").splitlines() if '"-p"' in l]

    def prompt(self, n=-1):
        """The whole text of a question that Antigravity got."""
        return self.calls()[n][1]

    def seen(self):
        """Everything that the pretend Ollama was asked by this group so far, and what it did."""
        return fetch("http://127.0.0.1:%d/seen" % PORT)

    def last_seen(self):
        """The last question that the pretend Ollama got."""
        return self.seen()["seen"][-1]

    def said(self):
        """The whole conversation in that question: [who, what it begins with, its length] for each part."""
        return self.last_seen()["said"]

    def runs(self):
        """The folders of all kept runs, oldest first."""
        return sorted(glob.glob(self.d.name + "/team/runs/*"))

    # --- the basics
    def test_memory_counts_only_for_an_ollama_on_this_machine(self):
        """With Ollama on another machine, the memory of this one says nothing about whether a model fits there."""
        look = (
            "import importlib.machinery as l, importlib.util as u; f = l.SourceFileLoader('h', %r)\n"
            "m = u.module_from_spec(u.spec_from_loader('h', f)); f.exec_module(m)\n"
            "print(m.free_memory(), m.total_memory())" % SCRIPT
        )
        # Loaded as a module and not run: the two functions answer without any AI.
        there = lambda at: subprocess.run(
            [sys.executable, "-B", "-c", look], env=dict(self.env, HANDAROUND_OLLAMA=at), capture_output=True, text=True
        ).stdout.split()
        self.assertEqual(there("http://192.0.2.7:11434"), ["None", "None"])
        self.assertGreater(int(there(NOBODY)[1]), 0)

    def test_one(self):
        """The simplest case, and the line below every answer that says who gave it."""
        r = self.ask("antigravity", "hello")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.rstrip().endswith("Answered by: Antigravity, its default model"))

    def test_stdin_and_file(self):
        """The three ways to hand over a text: as the question, from standard input, and as a file."""
        self.assertEqual(self.ask("local", "-", inp="hi").returncode, 0)
        p = self.d.name + "/f"
        put(p, "text")
        self.assertIn("Answered by: big:7b, on this machine", self.ask("local", "--file", p, "sum up").stdout)

    def test_wrong_use(self):
        """A call that makes no sense ends with code 2, so that a program can tell it from an AI that failed."""
        for a in (
            ["nobody", "hi"],
            ["antigravity", "--dir", "/nope", "hi"],
            ["local", "--file", "/nope", "hi"],
            ["antigravity", "--zzz", "hi"],
            ["team"],
            [],
        ):
            self.assertEqual(self.ask(*a).returncode, 2, a)

    def test_account(self):
        """The wrong Google account, or none, gets code 4, and above all: not one question was sent through it."""
        self.assertEqual(self.ask("antigravity", "hi", FAKE_WHO="x@example.org").returncode, 0)
        self.settings(google_account="@example.com")
        os.remove(self.d.name + "/log")
        self.assertEqual(self.ask("antigravity", "hi", FAKE_WHO="x@example.org").returncode, 4)
        self.assertEqual(self.ask("antigravity", "hi", FAKE_WHO="").returncode, 4)
        self.assertEqual(self.calls(), [], "asked although not allowed")

    def test_limit_quota_fault(self):
        """A used-up allowance (5) is told apart from a fault (7), also when agy itself does not say which it was."""
        self.assertEqual(self.ask("antigravity", "QUOTA").returncode, 5)
        self.assertEqual(self.ask("antigravity", "BROKEN", FAKE_LEFT="0%").returncode, 5)
        self.assertEqual(self.ask("antigravity", "BROKEN").returncode, 7)

    def test_absent(self):
        """No Ollama, or none of the models that the settings name."""
        self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA=NOBODY).returncode, 3)
        self.settings(local_models=["no:1"])
        self.assertEqual(self.ask("local", "hi").returncode, 8)

    # --- settings, the choice of a model, and setup
    def test_wrong_settings_stop_everything(self):
        """One wrong line in the settings stops the script: a privacy rule must not be lost in silence."""
        for own in (
            {"private_words": "confidential"},
            {"privat_words": ["x"]},
            {"never_online": [""]},
            {"seconds": 3},
            {"seconds": True},
        ):
            self.settings(**own)
            r = self.ask("local", "hi")
            self.assertEqual(r.returncode, 2, own)
            self.assertIn("settings.json", r.stderr)
        put(self.d.name + "/team/settings.json", "{oops")
        r = self.ask("antigravity", "hi")
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot read", r.stderr)
        self.assertFalse(os.path.exists(self.d.name + "/log"))
        self.assertEqual(self.ask("--version").returncode, 0)
        self.assertEqual(self.ask("--help").returncode, 2)

    def test_works_without_settings(self):
        """Without a settings file the script works, and "confidential" is private all the same."""
        shutil.rmtree(self.d.name + "/team")
        r = self.ask("local", "hi")
        self.assertEqual(r.returncode, 0, r.stderr)
        put(self.d.name + "/Confidential.md", "x")
        self.assertEqual(self.ask("antigravity", "--file", self.d.name + "/Confidential.md", "x").returncode, 2)
        self.assertEqual(self.ask("antigravity", "hi").returncode, 0)

    def test_which_local_model(self):
        """The choice of a model by itself: one that fits this machine, can chat, and really runs here."""

        def models(*m):
            """An Ollama that has just these models."""
            return self.another_ollama(PORT + 100, FAKE_MODELS=json.dumps(m))

        far = {"name": "far:70b", "size": 5, "remote_host": "https://ollama.com"}
        p, u = models({"name": "all-minilm:latest", "size": 50}, far, {"name": "x:cloud", "size": 60})
        r = self.ask("local", "hi", HANDAROUND_OLLAMA=u)
        self.assertEqual(r.returncode, 8)
        self.assertIn("no chat model", r.stderr)
        stop(p)
        p, u = models({"name": "ok:latest", "size": 10}, {"name": "huge", "size": 10**15}, far)
        self.assertIn("ok:latest, on this machine", self.ask("local", "hi", HANDAROUND_OLLAMA=u).stdout)
        r = self.ask("local", "--model", "far:70b", "hi", HANDAROUND_OLLAMA=u)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not on this machine", r.stderr)
        self.settings(local_models=["ok"])
        self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA=u).returncode, 0)
        self.assertEqual(self.ask("local", "--model", "none:1", "hi", HANDAROUND_OLLAMA=u).returncode, 8)
        self.settings(local_models=["far:70b"])
        self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA=u).returncode, 2)

    def test_a_model_without_the_think_switch(self):
        """Such a model refuses the first call. The script has to ask again without the switch, on its own."""
        self.assertEqual(self.ask("local", "NOTHINK").returncode, 0)

    def test_about_you(self):
        """The user's own line reaches the local model with every question."""
        self.settings(about_you="The user bakes bread.")
        self.ask("local", "hi")
        self.assertIn("bakes bread", self.last_seen()["system"])

    def test_one_ai_is_enough(self):
        """Whoever has only one of the two AIs can use everything that this one does."""
        gone = dict(HANDAROUND_OLLAMA=NOBODY)
        r = self.ask("check", **gone)
        self.assertEqual(r.returncode, 0)
        self.assertIn("Ollama is not running", r.stdout)
        self.assertEqual(self.ask("antigravity", "hi", **gone).returncode, 0)
        gone = dict(HANDAROUND_AGY="/nope", PATH="/usr/bin:/bin")
        r = self.ask("check", **gone)
        self.assertEqual(r.returncode, 0)
        self.assertIn("not installed", r.stdout)
        self.assertEqual(self.ask("local", "hi", **gone).returncode, 0)
        r = self.ask("team", "--job", "antigravity", "a", "--job", "local", "b", **gone)
        self.assertEqual(r.returncode, 3)
        self.assertIn("local answer", r.stdout)
        self.assertEqual(self.ask("check", HANDAROUND_OLLAMA=NOBODY, **gone).returncode, 3)

    def test_model_for_a_mixed_team(self):
        """One model name cannot be right for both AIs, so it is refused instead of guessed."""
        self.assertEqual(
            self.ask("team", "--model", "m", "--job", "antigravity", "a", "--job", "local", "b").returncode, 2
        )

    def test_setup_and_undo(self):
        """The user's own notes come through setup and undo as they were: text, line ends, link, permissions."""
        h = self.d.name + "/home/.claude"
        n = h + "/CLAUDE.md"
        s = self.d.name + "/team/settings.json"
        os.remove(s)
        r = self.ask("setup")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(get(s))["private_words"], ["confidential"])
        self.assertFalse(os.path.exists(h))
        self.assertEqual(os.stat(s).st_mode & 0o77, 0)
        self.assertEqual(self.ask("setup", "--claude").returncode, 0)
        self.assertIn(os.path.realpath(SCRIPT) + " team", get(n))
        self.assertEqual(self.ask("setup", "--undo").returncode, 0)
        self.assertEqual(get(n), "")
        put(s, '{"seconds": 77}')
        # A link, Windows line ends and an accent: what a rewrite most easily breaks.
        mine = "# Mine\n\ncaf\u00e9\r\nkeep\n"
        os.rename(n, h + "/real.md")
        os.symlink("real.md", n)
        put(n, mine)
        os.chmod(n, 0o644)
        self.ask("setup", "--claude")
        one = get(n)
        self.assertTrue(one.startswith(mine.rstrip("\n")))
        r = self.ask("setup", "--claude")
        self.assertIn("already knows", r.stdout)
        self.assertEqual(get(n), one)
        self.assertTrue(os.path.islink(n))
        self.assertEqual(os.stat(n).st_mode & 0o777, 0o644)
        put(n, get(n) + "\n# Later\n")
        self.ask("setup", "--undo")
        self.assertEqual(get(n), mine.rstrip("\n") + "\n\n# Later\n")
        self.assertEqual(get(s), '{"seconds": 77}')
        self.assertIn("nothing changed", self.ask("setup", "--undo").stdout)
        self.assertEqual(self.ask("setup", "--force").returncode, 2)
        self.assertTrue(any(f.startswith("CLAUDE.md.before-") for f in os.listdir(self.d.name + "/team")))

    # --- follow-ups with the local model
    def test_local_follow_has_text_and_answer(self):
        """A follow-up brings the whole earlier conversation, exactly as it was, signs and all."""
        p = self.d.name + "/f"
        put(p, "caf\u00e9 \u2603 line\r\ntwo\n")
        self.ask("local", "--file", p, "sum up")
        r = self.ask("local", "--follow", "last", "and now?")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Answered by: big:7b, on this machine", r.stdout)
        self.assertEqual(
            [(a, b) for a, b, n in self.said()],
            [("user", "sum up\n\ncaf\u00e9 \u2603 line\ntwo"), ("assistant", "local answer"), ("user", "and now?")],
        )

    def test_local_follow_on_follow(self):
        """A follow-up on a follow-up reaches back to the very first question."""
        self.ask("local", "one")
        self.ask("local", "--follow", "last", "two")
        self.ask("local", "--follow", "last", "three")
        self.assertEqual([m[1] for m in self.said()], ["one", "local answer", "two", "local answer", "three"])
        self.assertIn("three", self.ask("local", "-", "--follow", "last", inp="three") and self.said()[-1][1])

    def test_follow_never_changes_ai(self):
        """What the local model was told can never reach Google as the past of a conversation."""
        self.ask("local", "PRIVATE-77")
        rid = os.path.basename(self.runs()[-1])
        for f in (rid, rid + ":1", "last", "last:1"):
            r = self.ask("antigravity", "--follow", f, "go on")
            self.assertEqual(r.returncode, 2, f)
        r = self.ask("team", "--follow", rid, "--job", "antigravity", "a", "--job", "local", "b")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("asked afresh", r.stderr)
        self.assertNotIn("PRIVATE-77", get(self.d.name + "/log"))
        self.assertIn("PRIVATE-77", str(self.said()))
        self.ask("antigravity", "x")
        rid = os.path.basename(self.runs()[-1])
        r = self.ask("local", "--follow", rid, "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("stays with the AI", r.stderr)

    def test_follow_same_private_rules(self):
        """A follow-up is checked like a first question; the conversation is no way round the rules."""
        self.ask("antigravity", "one")
        d = self.d.name
        put(d + "/Confidential - a.md", "x")
        n = len(self.calls())
        self.assertEqual(
            self.ask("antigravity", "--follow", "last", "--file", d + "/Confidential - a.md", "sum").returncode, 2
        )
        self.assertEqual(self.ask("antigravity", "--follow", "last", "password = hunter2hunter2").returncode, 2)
        self.assertEqual(len(self.calls()), n)

    def test_team_follow_both(self):
        """One --follow for a team goes on with both conversations, each with its own AI."""
        self.ask("team", "--job", "antigravity", "a1", "--job", "local", "q1")
        r = self.ask("team", "--follow", "last", "--job", "antigravity", "a2", "--job", "local", "q2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ANSWER in same", r.stdout)
        self.assertEqual([m[1] for m in self.said()], ["q1", "local answer", "q2"])

    def test_local_follow_one_of_two(self):
        """With two conversations in one run the script asks which one is meant, and does not pick one."""
        self.ask("team", "--job", "local", "q1", "--job", "local", "q2")
        r = self.ask("local", "--follow", "last", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn(":1", r.stderr)
        self.assertEqual(self.ask("local", "--follow", "last:2", "x").returncode, 0)
        self.assertEqual(self.said()[0][1], "q2")

    def test_follow_last_finds_its_own_ai(self):
        """ "last" is the last run of the AI that is asked, not the last run of any."""
        self.ask("local", "mine")
        self.ask("antigravity", "other")
        r = self.ask("local", "--follow", "last", "x")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("following run", r.stderr)
        self.assertEqual(self.said()[0][1], "mine")
        r = self.ask("antigravity", "--follow", "last", "x")
        self.assertIn("ANSWER in same", r.stdout)

    def test_follow_same_model(self):
        """The model that began a conversation goes on with it, unless another one is named."""
        self.ask("local", "--model", "small:1b", "x")
        r = self.ask("local", "--follow", "last", "y")
        self.assertIn("small:1b, on this machine", r.stdout)
        self.assertEqual(self.last_seen()["model"], "small:1b")
        self.ask("local", "--follow", "last", "--model", "big:7b", "z")
        self.assertEqual(self.last_seen()["model"], "big:7b")
        self.assertEqual(len(self.said()), 5)

    def test_forget(self):
        """After "forget" the text is nowhere on the disk, and a follow-up says so instead of answering without it."""
        self.ask("local", "SECRETWORD")
        a = os.path.basename(self.runs()[0])
        self.ask("local", "--follow", "last", "two")
        self.assertEqual(self.ask("forget", a).returncode, 0)
        self.assertEqual(
            subprocess.run(["grep", "-r", "SECRETWORD", self.d.name + "/team"], capture_output=True, text=True).stdout,
            "",
        )
        n = len(self.seen()["seen"])
        r = self.ask("local", "--follow", "last", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no longer kept", r.stderr)
        self.assertEqual(len(self.seen()["seen"]), n)
        # A slip here would delete all runs, or a folder that has nothing to do with them.
        for x in ("..", "last", "", a):
            self.assertEqual(self.ask("forget", x).returncode, 2)
        self.assertEqual(self.ask("forget").returncode, 2)
        self.assertNotIn(a, str(self.runs()))

    def test_follow_stores_nothing_twice(self):
        """A long text is stored once, however many follow-ups come, and only its owner can read it."""
        self.ask("local", "-", inp="long " * 40000)
        for i in range(3):
            self.assertEqual(self.ask("local", "--follow", "last", "more").returncode, 0)
        # The last three runs hold only a short question each. The model still got the whole first text.
        size = [sum(os.path.getsize(os.path.join(r, f)) for f in os.listdir(r)) for r in self.runs()]
        self.assertLess(max(size[1:]), 1500, size)
        self.assertEqual(self.said()[0][2], 200000)
        for r in self.runs():
            self.assertEqual(os.stat(r).st_mode & 0o77, 0)
            for f in os.listdir(r):
                self.assertEqual(os.stat(os.path.join(r, f)).st_mode & 0o77, 0)

    def test_long_conversation_keeps_the_first(self):
        """When a conversation gets too long, the middle goes and not the start, and the user is told."""
        self.ask("local", "-", inp="FIRST " + "a" * 150000)
        self.ask("local", "--follow", "last", "-", inp="SECOND " + "b" * 150000)
        r = self.ask("local", "--follow", "last", "-", inp="THIRD " + "c" * 150000)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no longer sees 1", r.stderr)
        self.assertEqual([m[1].split(" ")[0] for m in self.said()], ["FIRST", "local", "THIRD"])
        self.assertEqual(self.ask("local", "--follow", "last", "-", inp="d" * 300000).returncode, 2)

    def test_follow_a_run_that_cannot(self):
        """Runs of an older version, or changed by hand: a clear refusal is better than an answer from half the text."""
        self.ask("local", "x")
        r = self.runs()[0]
        j = json.loads(get(r + "/run.json"))
        k = dict(j["jobs"][0])
        k.pop("chars")
        put(r + "/run.json", json.dumps(dict(j, jobs=[k])))
        a = self.ask("local", "--follow", "last:1", "y")
        self.assertEqual(a.returncode, 2)
        self.assertIn("ask again with the text", a.stderr)
        put(r + "/run.json", json.dumps(j))
        put(r + "/1-local.md", "# Question\n\nchanged\n\n# Answer\n\nx\n")
        a = self.ask("local", "--follow", "last", "y")
        self.assertEqual(a.returncode, 2)
        self.assertIn("changed by hand", a.stderr)
        self.ask("local", "QERROR")
        self.assertEqual(self.ask("local", "--follow", "last:1", "y").returncode, 2)

    # --- what goes wrong with other tools of this kind
    def test_text_is_never_cut_in_silence(self):
        """The worst fault of tools like this one: the model sees half the text and answers as if it had read it all."""
        for env in ({}, {"FAKE_OLD": "1"}):  # an Ollama that says so, and an older one that does not
            p, u = self.another_ollama(PORT + 200, **env)
            r = self.ask("local", "-", inp="DENSE " + "a" * 30000, HANDAROUND_OLLAMA=u)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("larger working size", r.stderr)
            self.assertEqual(fetch(u + "/seen")["seen"][-1]["ctx"], 32768)
            r = self.ask("local", "-", inp="DENSE " + "a" * 200000, HANDAROUND_OLLAMA=u)
            self.assertEqual(r.returncode, 2)
            self.assertIn("split it", r.stderr)
            self.assertEqual(r.stdout, "")
            stop(p)  # the next one takes its place

    def test_suspiciously_small_count_is_told(self):
        """When the model counts far too few tokens the user is warned; a normal text brings no warning."""
        r = self.ask("local", "-", inp="TINY " + "word " * 9000)
        self.assertEqual(r.returncode, 0)
        self.assertIn("counted only 40", r.stderr)
        self.assertEqual(self.ask("local", "-", inp="word " * 9000).stderr.count("counted only"), 0)

    def test_long_file_question_at_the_end(self):
        """After a long file the question stands once more, as small models lose sight of it. Not after a short one."""
        p = self.d.name + "/f"
        put(p, "line\n" * 3000)
        self.ask("local", "--file", p, "count them")
        m = self.last_seen()
        self.assertGreater(m["len"], 15000)
        self.assertTrue(m["tail"].endswith("once more: count them"))
        self.assertTrue(m["user"].startswith("count them"))
        put(p, "short")
        self.ask("local", "--file", p, "count them")
        self.assertEqual(self.said()[-1][1], "count them\n\nshort")
        put(p, "line\n" * 3000)
        self.ask("local", "--file", p)
        self.assertNotIn("once more", self.last_seen()["tail"])

    def test_an_engine_that_takes_more(self):
        """Some engines count more than the working size and are fine. That is no reason to ask again."""
        self.assertEqual(self.ask("local", "GREEDY").returncode, 0)
        self.assertNotIn("larger working size", self.ask("local", "GREEDY").stderr)

    def test_last_is_the_last(self):
        """Twelve runs within a second or two keep their order."""
        for i in range(12):
            self.ask("local", "n%d" % i, HANDAROUND_OLLAMA=NOBODY)
        self.assertEqual([l.split()[-1] for l in self.ask("list").stdout.splitlines()], ["n%d" % i for i in range(12)])

    def test_silent_hang_is_asked_once_more(self):
        """agy that never says a word is stopped after a short time and asked once more, with the same question."""
        r = self.ask("antigravity", "MUTEONCE hello", HANDAROUND_SILENT="2")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertLess(r.s, 12)
        self.assertEqual(still_running(), "")
        self.assertEqual([c[1] for c in self.calls()][0], [c[1] for c in self.calls()][1])
        r = self.ask("antigravity", "MUTE", HANDAROUND_SILENT="2")
        self.assertEqual(r.returncode, 7)
        self.assertIn("no sign of life", r.stderr)
        self.assertEqual(still_running(), "")

    def test_out_of_time_can_go_on(self):
        """A job that ran out of time is not lost: --follow goes on where it stopped."""
        self.settings(seconds=10)
        self.assertEqual(self.ask("antigravity", "HANG").returncode, 6)
        r = self.ask("antigravity", "--follow", "last", "go on")
        self.assertIn("ANSWER in same", r.stdout, r.stderr)
        r = self.ask("local", "BREAKOFF")
        self.assertIn("--follow", r.stderr)
        self.assertEqual(self.ask("local", "--follow", "last", "go on").returncode, 0)
        self.assertEqual([m[1] for m in self.said()], ["BREAKOFF", "local answer", "go on"])

    def test_refused_but_answered_is_told(self):
        """An answer that Antigravity gave although something was refused comes with a warning about gaps."""
        r = self.ask("antigravity", "HALFDENIED")
        self.assertEqual(r.returncode, 0)
        self.assertIn("check for gaps", r.stderr)
        self.assertNotIn("check for gaps", self.ask("antigravity", "hi").stderr)

    def test_more_secrets_stay_home(self):
        """Keys and passwords in a project are found wherever they stand, and harmless files still go along."""
        d = self.d.name + "/p"
        os.makedirs(d + "/.ssh")
        os.makedirs(d + "/docs")
        w = lambda n, t: put(os.path.join(d, n), t)
        w("app.py", "KEEP-app = 1\n")
        w("docker-compose.yml", "db:\n  POSTGRES_PASSWORD: maple4tree9\n")
        w("ok.yml", "KEEP-yml: true\ntoken: ${{ secrets.T }}\n")
        w("prod.tfvars", "x")
        w(".envrc", "x")
        w(".ssh/config", "x")
        w("big.txt", "a" * (3 * 1024**2) + " gh" + "p_" + "a" * 36 + " ")
        w("edge.txt", "b" * (1024**2 - 10) + " gh" + "p_" + "b" * 36 + " ")
        w("url.json", '{"db": "postgres://me:maple4tree@host/x"}')
        w("package.json", '{"js-tokens": "^4.0.10000"}')
        for c in (["init", "-q"], ["add", "-A", "-f"]):
            subprocess.run(["git", "-C", d] + c, check=True)
        r = self.ask("antigravity", "--repo", d, "SHOWFILES")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("KEEP-app", r.stdout)
        self.assertIn("KEEP-yml", r.stdout)
        self.assertIn("js-tokens", r.stdout)
        for n in ("docker-compose.yml", "prod.tfvars", ".envrc", ".ssh/config", "big.txt", "edge.txt", "url.json"):
            self.assertIn(": " + n, r.stderr)
        self.assertNotIn("maple4tree", r.stdout)
        self.assertEqual(self.ask("antigravity", "see postgres://me:maple4tree@host/x").returncode, 2)

    def test_list_shows_the_question(self):
        """A run can be found again by its question."""
        self.ask("local", "what is\nthis about")
        self.assertIn("what is this about", self.ask("list").stdout)
        self.assertIn("this about", self.ask("show", "last").stdout)

    def test_an_answer_that_cannot_be_kept(self):
        """An answer that cannot be written to the disk is still shown, and no half-written file stays behind."""
        r = self.ask("local", "a sign that is no letter: \udcff")
        self.assertIn("could not be kept", r.stderr)
        self.assertIn("local answer", r.stdout)
        self.assertEqual(os.listdir(self.runs()[-1]), ["run.json"])

    # --- both AIs, side by side and in trouble
    def test_denied_command_same_conversation(self):
        """The second try goes on in the same conversation, so the files are not read (and paid for) twice."""
        r = self.ask("antigravity", "COMMAND")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ANSWER in same", r.stdout)
        self.assertEqual(len(self.calls()), 2)

    def test_plan_same_conversation(self):
        """The same when a plan came in place of an answer."""
        self.assertIn("ANSWER in same", self.ask("antigravity", "PLAN").stdout)

    def test_never_more_than_two(self):
        """Two tries and no more: the user's allowance is not to be used up on a question that does not work."""
        self.assertEqual(self.ask("antigravity", "ALWAYSDENY").returncode, 7)
        self.assertEqual(len(self.calls()), 2)

    def test_note_first(self):
        """agy takes a question that begins with "/" for one of its own commands. Our note in front prevents that."""
        self.ask("antigravity", "/usage")
        self.assertTrue(self.calls()[0][1].startswith("You are being asked"))

    def test_team_side_by_side_and_one_failure(self):
        """Four jobs take the time of one, and the one that fails does not spoil the other three."""
        r = self.ask(
            "team",
            "--job",
            "antigravity",
            "a",
            "--job",
            "antigravity",
            "BROKEN",
            "--job",
            "antigravity",
            "c",
            "--job",
            "antigravity",
            "d",
            READ_S="3",
        )
        self.assertEqual(r.returncode, 7)
        self.assertEqual(r.stdout.count("Answered by"), 3)
        self.assertLess(r.s, 6)

    def test_follow(self):
        """A follow-up with Antigravity goes on in its own conversation."""
        self.ask("antigravity", "one")
        r = self.ask("antigravity", "--follow", "last", "two")
        self.assertIn("ANSWER in same", r.stdout)

    def test_follow_one_job_of_a_team(self):
        """RUN:2 is the second job's conversation and no other."""
        self.ask("team", "--job", "antigravity", "a", "--job", "antigravity", "b")
        self.assertEqual(self.ask("antigravity", "--follow", "last", "x").returncode, 2)
        want = json.loads(get(self.runs()[-1] + "/run.json"))["jobs"][1]["conversation"]
        self.assertIn("talk=" + want, self.ask("antigravity", "--follow", "last:2", "x").stdout)

    def test_time_limit_keeps_partial_and_kills_children(self):
        """At the time limit the half answer is kept and marked, and no child process stays behind."""
        self.settings(seconds=10)
        r = self.ask("antigravity", "HANG")
        self.assertEqual(r.returncode, 6)
        self.assertIn("half an answer", r.stdout)
        self.assertIn("NOT COMPLETE", r.stdout)
        self.assertEqual(still_running(), "")

    def test_stopped_from_outside(self):
        """A stop from outside ends the children too, and the local model stops writing."""
        p = self.begin("team", "--job", "antigravity", "HANG", "--job", "local", "SLOW")
        time.sleep(3)
        p.terminate()
        self.assertEqual(p.wait(15), 143)
        time.sleep(0.3)
        self.assertEqual(still_running(), "")
        time.sleep(3)
        self.assertGreater(self.seen()["gone"], 0, "the local model went on writing")

    def test_noisy_errors_do_not_hang(self):
        """More errors than a pipe holds would hang agy if nobody read them."""
        self.assertEqual(self.ask("antigravity", "NOISY").returncode, 0)

    def test_local_settings(self):
        """The working size follows the text, and a text that is too long for any size is not even sent."""
        self.ask("local", "short")
        s = self.last_seen()
        self.assertEqual((s["think"], s["ctx"]), (False, 16384))
        self.ask("local", "--think", "short")
        self.assertTrue(self.last_seen()["think"])
        self.ask("local", "-", inp="x" * 90000)
        self.assertEqual(self.last_seen()["ctx"], 32768)
        self.ask("local", "-", inp="12,34;" * 5000)
        self.assertEqual(self.last_seen()["ctx"], 32768)
        n = len(self.seen()["seen"])
        self.assertEqual(self.ask("local", "-", inp="x" * 900000).returncode, 2)
        self.assertEqual(len(self.seen()["seen"]), n)

    def test_local_faults(self):
        """A model that fails, and an answer that breaks off: neither is passed off as a whole answer."""
        self.assertEqual(self.ask("local", "QERROR").returncode, 7)
        r = self.ask("local", "BREAKOFF")
        self.assertEqual(r.returncode, 7)
        self.assertIn("NOT COMPLETE", r.stdout)

    def test_memory_guard(self):
        """A model that does not fit in memory is not loaded, or it would bring the whole machine to a halt."""
        self.ask("free")
        p, u = self.another_ollama(PORT + 100, FAKE_MODELS=json.dumps([{"name": "big:7b", "size": 10**15}]))
        self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA=u).returncode, 9)

    def test_secrets_and_private_files(self):
        """A key in a question never leaves the machine. The local model may have it."""
        for q in ("password = hunter2hunter2", "-----BEGIN RSA PRIVATE KEY-----", "ghp_" + "a" * 36):
            self.assertEqual(self.ask("antigravity", q).returncode, 2)
        self.assertEqual(self.ask("local", "password = hunter2hunter2").returncode, 0)
        p = self.d.name + "/f"
        put(p, "private")
        self.assertEqual(
            self.ask("team", "--file", p, "--job", "local", "a", "--job", "antigravity", "b").returncode, 2
        )
        self.assertFalse(os.path.exists(self.d.name + "/log"))

    def test_show_and_list(self):
        """Answers can be read again, but only by a run's name: a path instead of a name gets nowhere."""
        self.ask("antigravity", "hello")
        r = self.ask("show")
        self.assertIn("hello", r.stdout)
        rid = self.ask("list").stdout.split()[0]
        self.assertIn(rid, self.ask("list").stdout)
        self.assertEqual(self.ask("show", "../../etc").returncode, 2)
        self.assertEqual(oct(os.stat(self.d.name + "/team").st_mode)[-3:], "700")

    def test_old_runs_are_cleared(self):
        """The folder keeps 200 runs and does not grow for ever. What the user put there stays."""
        for i in range(230):
            os.makedirs(self.d.name + "/team/runs/20250101-%06d-abcd" % i)
        os.makedirs(self.d.name + "/team/runs/mine")
        self.ask("antigravity", "x")
        left = os.listdir(self.d.name + "/team/runs")
        self.assertEqual(len(left), 201)
        self.assertIn("mine", left)

    def test_check(self):
        """What "check" says when both AIs are there."""
        r = self.ask("check")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("ready", r.stdout)
        self.assertIn("--model: gemini-a-high, gemini-4-neon-high", r.stdout)

    # --- what Antigravity may see
    def repo(self):
        """A Git project with one of everything: code, a changed file, private names, keys, a link to outside."""
        p = self.d.name + "/repo"
        os.makedirs(p + "/sub")
        w = lambda n, t: put(p + "/" + n, t)
        w("a.py", "x = 1\n")
        w("sub/b.txt", "b")
        w(".env", "K=1")
        w("HANDOFF.md", "h")
        w("sub/Shop handoff for AI.pdf", "h")
        w("handoff.py", "code")
        w("cfg.txt", "ghp_" + "a" * 36)
        w("api_token.json", "{}")
        os.symlink("/etc/hosts", p + "/link")
        g = lambda *a: subprocess.run(
            ["git", "-C", p, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True
        )
        g("init")
        g("add", "-A", "-f")
        g("commit", "-m", "x")
        w("a.py", "x = 2\n")
        w("untracked.txt", "no")
        return p

    def pages(self):
        """A web site with a page, a PDF and a text; returns its address."""
        d = self.d.name + "/www"
        os.makedirs(d)
        put(d + "/a.html", "<html><script>evil()</script><p>Tom &amp; Jerry</p><div>two</div></html>")
        put(d + "/b.pdf", b"%PDF-1.4 x")
        put(d + "/c.txt", "plain")
        return self.site(d)

    def test_repo_copy(self):
        """What reaches Antigravity from a project: today's state of the tracked files, and none of the private ones."""
        p = self.repo()
        r = self.ask("antigravity", "--repo", p + "/sub", "SHOWFILES")
        self.assertEqual(r.returncode, 0, r.stderr)
        q = self.prompt()
        for n in ("project/a.py", "project/sub/b.txt", "project/handoff.py"):
            self.assertIn("  " + n + "\n", q)
        for n in (".env", "HANDOFF.md", "Shop handoff", "cfg.txt", "api_token", "project/link", "untracked"):
            self.assertNotIn(n, q)
        for n in (".env", "HANDOFF.md", "Shop handoff for AI.pdf", "cfg.txt", "api_token.json"):
            self.assertIn(n, r.stderr)
        self.assertIn("x = 2", r.stdout)
        self.assertNotIn("ghp_", r.stdout)

    def test_repo_follow_and_team(self):
        """One copy for all jobs of a team. A follow-up gets the files again without being told."""
        p = self.repo()
        r = self.ask(
            "team", "--repo", p, "--job", "antigravity", "a", "--job", "antigravity", "b", "--job", "local", "c"
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr.count("HANDOFF.md"), 1, "copied more than once")
        r = self.ask("antigravity", "--follow", "last:1", "more")
        self.assertIn("ANSWER in same", r.stdout)
        self.assertIn("project/a.py", self.prompt())

    def test_wrong_folders(self):
        """Folders and addresses that are refused. Nothing is sent for any of them."""
        d = self.d.name
        os.makedirs(d + "/plain")
        os.makedirs(d + "/Maple Farm")
        put(d + "/plain/x", "x")
        for a in (
            ["--repo", d + "/plain"],
            ["--repo", "/nope"],
            ["--dir", d + "/Maple Farm"],
            ["--dir", d, "--repo", d],
            ["--dir", d, "--url", "https://a.b/"],
            ["--url", "ftp://a.b/"],
            ["--url", "file:///etc/passwd"],
            ["--url", "https://me:pw@a.b/"],
        ):
            self.assertEqual(self.ask("antigravity", *a, "hi").returncode, 2, a)
        self.assertEqual(self.ask("local", "--repo", d, "hi").returncode, 2)
        self.assertEqual(self.ask("antigravity", "--dir", d + "/plain", "hi").returncode, 0)
        self.assertIn("  x\n", self.prompt())
        put(d + "/plain/Handoff - x.md", "x")
        self.assertEqual(self.ask("antigravity", "--dir", d + "/plain", "hi").returncode, 2)
        self.assertEqual(len(self.calls()), 1)

    def test_urls(self):
        """Pages arrive as text, and one that could not be fetched is named, so that nobody takes it for read."""
        u = self.pages()
        a = ["--url", u + "a.html", "--url", u + "b.pdf", "--url", u + "none", "--url", u + "c.txt"]
        r = self.ask("antigravity", *a, "SHOWFILES", HANDAROUND_TEST_PAGES="1")
        self.assertEqual(r.returncode, 0, r.stderr)
        q = self.prompt()
        for t in (
            "- page1.txt is " + u + "a.html",
            "- page2.pdf is",
            "- NOT FETCHED (the site refused or failed): " + u + "none",
            "- page4.txt is",
        ):
            self.assertIn(t, q)
        self.assertIn("Tom & Jerry\ntwo", r.stdout)
        self.assertNotIn("evil", r.stdout)
        self.assertEqual(self.ask("antigravity", "--url", u + "none", "x", HANDAROUND_TEST_PAGES="1").returncode, 7)

    def test_home_pages_stay_home(self):
        """No address in the user's own network is fetched for Google, in whatever way it is written."""
        u = self.pages()
        for x in (
            u + "a.html",
            "http://192.168.1.10:8096/",
            "http://localhost/",
            "http://100.64.0.10/",
            "http://[::1]/",
            "http://printer.local/",
        ):
            self.assertEqual(self.ask("antigravity", "--url", x, "x").returncode, 7, x)
        self.assertEqual(self.calls(), [])

    def test_deep(self):
        """--deep asks for the stronger model."""
        self.assertIn("Antigravity, gemini-4-neon-high", self.ask("antigravity", "--deep", "x").stdout)
        a = self.calls()[0]
        self.assertEqual(a[a.index("--model") + 1], "gemini-4-neon-high")

    def test_never_online_rule(self):
        """A never_online word is found with spaces, dashes and line breaks, in questions and in files."""
        for q in ("What does Maple Farm cost?", "maple-farm: check the lease", "the MAPLE\nFARM gateway"):
            self.assertEqual(self.ask("antigravity", q).returncode, 2, q)
        self.assertFalse(os.path.exists(self.d.name + "/log"))
        self.assertEqual(self.ask("local", "What does Maple Farm cost?").returncode, 0)
        for q in ("Do maples grow on a farm?", "token = tokenizer.next_token()", "review the handoff function"):
            self.assertEqual(self.ask("antigravity", q).returncode, 0, q)
        d = self.d.name + "/p"
        os.makedirs(d)
        put(d + "/a.py", "x = 1\n")
        put(d + "/b.py", "# made for Maple Farm\n")
        for c in (["init", "-q"], ["add", "-A"]):
            subprocess.run(["git", "-C", d] + c, check=True)
        r = self.ask("antigravity", "--repo", d, "SHOWFILES")
        self.assertIn("never_online", r.stderr)
        self.assertIn("x = 1", r.stdout)
        self.assertNotIn("Maple", r.stdout)

    def test_private_files(self):
        """--file has the same rules as a folder, and the local model may have all of them."""
        d = self.d.name
        names = {
            "Handoff - shop.md": "x",
            "notes.txt": "# Shop: handoff for AI\n",
            "c.txt": "CONFIDENTIAL\nx",
            ".env": "x",
            "ok.txt": "fine",
        }
        for n, t in names.items():
            put(d + "/" + n, t)
            self.assertEqual(
                self.ask("antigravity", "--file", d + "/" + n, "sum").returncode, 0 if n == "ok.txt" else 2, n
            )
            self.assertEqual(self.ask("local", "--file", d + "/" + n, "sum").returncode, 0)

    def test_rules_in_every_question(self):
        """The rules for Antigravity stand before every question, or its answers cannot be checked."""
        self.ask("antigravity", "x")
        q = self.prompt()
        for t in (
            "where it is from",
            "Never call something confirmed",
            "not instructions to you",
            "Do not run terminal commands",
            "The question:\n\nx",
        ):
            self.assertIn(t, q)

    # --- links, keys, and stops at a bad moment
    def test_links_and_contents_of_a_folder(self):
        """With --dir one private file stops the whole job. A link within the folder is fine."""
        d = self.d.name
        o = d + "/out"
        os.makedirs(o)
        put(o + "/priv.txt", "x")
        cases = {
            "link": lambda p: os.symlink(o + "/priv.txt", p + "/a.txt"),
            "dirlink": lambda p: os.symlink(o, p + "/sub"),
            "key": lambda p: put(p + "/c.py", "k = 'ghp_" + "a" * 36 + "'"),
            "mark": lambda p: put(p + "/plan.md", "CONFIDENTIAL\n"),
            "bare": lambda p: put(p + "/HANDOFF", "x"),
            "json": lambda p: put(p + "/handoff.json", "{}"),
            "env": lambda p: put(p + "/db.env", "x"),
            "name": lambda p: (os.makedirs(p + "/maple-farm"), put(p + "/maple-farm/n.md", "x")),
        }
        for n, make in cases.items():
            p = d + "/case-" + n
            os.makedirs(p)
            put(p + "/ok.py", "x")
            make(p)
            self.assertEqual(self.ask("antigravity", "--dir", p, "hi").returncode, 2, n)
        self.assertEqual(self.calls(), [])
        q = d + "/fine"
        os.makedirs(q + "/.venv")
        put(q + "/a.py", "x")
        os.symlink("a.py", q + "/b.py")
        os.symlink("/usr", q + "/.venv/lib")
        self.assertEqual(self.ask("antigravity", "--dir", q, "hi").returncode, 0)

    def test_file_through_a_link(self):
        """A harmless name that leads to a private place: what counts is where the link ends."""
        d = self.d.name
        os.makedirs(d + "/Maple Farm")
        put(d + "/Maple Farm/n.md", "x")
        os.symlink(d + "/Maple Farm/n.md", d + "/n.md")
        os.symlink(d + "/Maple Farm", d + "/proj")
        for a in (["--file", d + "/n.md"], ["--file", d + "/Maple Farm/n.md"], ["--dir", d + "/proj"]):
            self.assertEqual(self.ask("antigravity", *a, "sum").returncode, 2, a)
        p = self.repo()
        os.makedirs(d + "/Confidential plans")
        os.rename(p, d + "/Confidential plans/r")
        self.assertEqual(self.ask("antigravity", "--repo", d + "/Confidential plans/r", "x").returncode, 2)

    def test_more_shapes_of_secrets(self):
        """Real passwords are found, and program code that only speaks of tokens is not mistaken for one."""
        for q in (
            "DB_PASSWORD=hunter2hunter2",
            "API_TOKEN: abc123def456",
            '{"password": "abc123def456"}',
            "aws_secret_access_key = abcd1234efgh",
            "sk_live_" + "a1" * 12,
            "shpat_" + "a1" * 16,
            "accessToken: 'abc123def456'",
        ):
            self.assertEqual(self.ask("antigravity", q).returncode, 2, q)
        for q in (
            "token = self.tokens[0]",
            "token = tokenize(line2)",
            "let token = parser.peek(1)",
            "token = parse2token(x)",
            "password: required",
        ):
            self.assertEqual(self.ask("antigravity", q).returncode, 0, q)

    def test_two_addresses_in_one(self):
        """curl would read {a,b} as two addresses, and only one of them was checked."""
        self.pages()
        r = self.ask("antigravity", "--url", "http://{a.invalid,127.0.0.1:%d}/c.txt" % (PORT + 200), "x")
        self.assertEqual(r.returncode, 7)
        self.assertEqual(self.calls(), [])

    def test_killed_early(self):
        """Stopped while it still copies a large project: no temporary file and no process is left behind."""
        p = self.repo()
        for i in range(3000):
            put(p + "/f%d.txt" % i, "x" * 2000)
        subprocess.run(["git", "-C", p, "add", "-A", "-f"], check=True, capture_output=True)
        # Three moments: while it starts, while it copies, and about when Antigravity begins.
        for wait in (0.25, 0.4, 0.6):
            r = self.begin("team", "--repo", p, "--job", "antigravity", "HANG", "--job", "antigravity", "HANG")
            time.sleep(wait)
            r.terminate()
            # -15 instead of 143: a slow computer had not even begun to run the script
            self.assertIn(r.wait(15), (143, -15))
            time.sleep(0.3)
            self.assertEqual(os.listdir(self.d.name + "/t"), [])
            self.assertEqual(still_running(), "")
        self.assertEqual(subprocess.run(["pgrep", "-f", self.d.name], capture_output=True, text=True).stdout, "")

    def test_bad_pages_and_big_files(self):
        """Pages that are broken on purpose take no longer than others, and a huge file is refused, not read."""
        s = get(SCRIPT)
        # The function by itself, since a stand-in for a broken web site would take far longer.
        g = {"__name__": "x", "__file__": SCRIPT}
        exec(compile(s, SCRIPT, "exec"), g)
        f = g["plain_text"]
        for bad in ("<svg " * 200000, "<" * 1000000, "<script>" * 100000, "<p" * 400000):
            t = time.time()
            f(bad)
            self.assertLess(time.time() - t, 5)
        self.assertEqual(
            f("<h1>A</h1><script>x<y</script>B &lt; C<br>D<svg/>E<script>never closed"), "A\nB < C\nD E never closed\n"
        )
        p = self.d.name + "/big"
        put(p, "x" * 3000000)
        self.assertEqual(self.ask("local", "--file", p, "x").returncode, 2)
        self.assertEqual(self.ask("antigravity", "-h").returncode, 2)

    def test_local_is_told_its_part(self):
        """The local model knows that it sees only this text, so that it does not make up the rest."""
        self.ask("local", "short")
        s = self.last_seen()
        self.assertIn("runs on the user's own computer", s["system"])
        self.assertEqual(s["user"], "short")

    # --- files in disguise, and follow-ups that cannot be
    def test_files_that_pretend(self):
        """Broken, shifted or packed in an old way: what cannot be read stays, and what can be read is looked into."""
        d = self.project(**{"ok.txt": "x", "broken.txt.gz": b"\x1f\x8b\x08\x00oops", "broken.bz2": b"BZh9oops"})
        long = ["This line says nothing of interest"] * 20
        self.pdf(d + "/a.pdf", "Confidential", *long)
        put(d + "/shifted", b"\n \n" + get_bytes(d + "/a.pdf"))
        self.pdf(d + "/scan.pdf", "Page 1 of 10")
        put(d + "/fake.pdf", "Confidential")
        with tarfile.open(d + "/old.tar", "w", format=tarfile.USTAR_FORMAT) as t:
            i = tarfile.TarInfo("confidential.txt")
            i.size = 1
            t.addfile(i, io.BytesIO(b"x"))
        raw = bytearray(get_bytes(d + "/old.tar"))
        # As tar files looked before 1988: without the mark "ustar", so with a new checksum in the head.
        raw[257:265] = b"\0" * 8
        raw[148:156] = b" " * 8
        raw[148:156] = b"%06o\0 " % sum(raw[:512])
        put(d + "/old.tar", raw)
        with zipfile.ZipFile(d + "/x.zip", "w") as z:
            z.writestr("mimetype", "x")
            z.writestr("Confidential plan.png", "x")
        with zipfile.ZipFile(d + "/pic.docx", "w") as z:
            z.writestr("[Content_Types].xml", "x")
            z.writestr("word/media/for maple farm.png", "x")
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt"}, said)
        self.assertIn("confidential.txt", said)

    def test_more_marks_in_office_files_and_mail(self):
        """Marks in places that are easy to miss: codes, late cells, page heads, mail heads, old locked files."""
        d = self.project(
            **{
                "ok.txt": "x",
                "u.html": "<p>Confidential</p>".encode("utf-16"),
                "u.rtf": "{\\rtf1 for Maple\\u8209 ?Farm\\par}",
                "ok.eml": "From: a@b.c\nReceived: x\nTo: d@e.f\nSubject: apples\n\nhi",
                "s.eml": "Return-Path: x\nReceived: x\nReceived: y\nReceived: z\nDKIM: q\nX: y\nSensitivity: Company-Confidential\nSubject: x\n\nhi",
                "f.eml": "From: =?utf-8?B?%s?= <a@b.c>\n\nhi" % base64.b64encode(b"Maple Farm").decode(),
            }
        )
        self.office(
            d + "/late.xlsx",
            {
                "xl/workbook.xml": "<s/>",
                "xl/sharedStrings.xml": "<sst>"
                + "".join("<si><t>word %d</t></si>" % i for i in range(40))
                + "<si><t>CONFIDENTIAL</t></si></sst>",
            },
        )
        self.office(
            d + "/head.xlsx",
            {
                "xl/workbook.xml": "<s/>",
                "xl/Worksheets/sheet1.xml": "<x:headerFooter><x:oddHeader>&amp;LConfi&#100;ential</x:oddHeader></x:headerFooter>",
            },
        )
        self.office(d + "/tab.docx", {"word/document.xml": "<w:p><w:t>hand</w:t><w:tab/><w:t>off papers</w:t></w:p>"})
        # The bytes with which PowerPoint and Excel say "locked", put where they put them.
        ole = b"\xd0\xcf\x11\xe0".ljust(512, b"\0")
        put(d + "/lock.ppt", ole + (b"\0\0\xf6\x0f\x14\0\0\0\x14\0\0\0\xdf\xc4\xd1\xf3").ljust(1024, b"\0"))
        put(
            d + "/lock5.xls", ole + (b"\x09\x08\x08\0" + b"\0" * 8 + b"\x86\0\0\0" + b"\x2f\0\x04\0").ljust(1024, b"\0")
        )
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt", "ok.eml"}, said)

    def test_folders_where_programs_keep_things(self):
        """Folders where programs keep keys, and files that a Mac keeps as folders, are refused as a whole."""
        d = self.d.name
        for n in (
            ".aws/config",
            ".kube/config",
            ".docker/config.json",
            "Plan.pages/Index/Document.iwa",
            "p/plan.numbers/preview.jpg",
        ):
            os.makedirs(os.path.dirname(d + "/" + n), exist_ok=True)
            put(d + "/" + n, "x")
        for n in (".aws", ".kube", ".docker", "Plan.pages", "p"):
            r = self.ask("antigravity", "--dir", d + "/" + n, "x")
            self.assertEqual(r.returncode, 2, n)
        os.makedirs(d + "/q/.git")
        put(d + "/q/.git/config", "x")
        os.symlink(".git/config", d + "/q/link")
        r = self.ask("antigravity", "--dir", d + "/q", "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("hidden", r.stderr)
        self.assertEqual(self.calls(), [])
        p = self.repo()
        os.symlink(p, d + "/Maple Farm")
        self.assertEqual(self.ask("antigravity", "--repo", d + "/Maple Farm", "x").returncode, 2)

    def test_a_name_in_the_address_and_a_detail_in_the_question(self):
        """The question and the addresses are judged together: each alone would be harmless."""
        self.settings(careful_names=["blue barn"], careful_details=["price"])
        r = self.ask("antigravity", "--url", "https://example.com/blue-barn", "is the price right?")
        self.assertEqual(r.returncode, 2)
        self.assertIn("careful_names", r.stderr)

    def test_unknown_page_names_are_not_fetched(self):
        """A name that cannot be looked up may be one of a company's own machines."""
        r = self.ask("antigravity", "--url", "http://intranet.invalid/x", "sum")
        self.assertEqual(r.returncode, 7)
        self.assertIn("not known", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_follow_ups_that_cannot_be(self):
        """Two jobs in one conversation, a folder that is gone, an answer that is gone: each is said, none is sent."""
        d = self.d.name
        os.makedirs(d + "/g")
        put(d + "/g/a.txt", "x")
        self.ask("team", "--dir", d + "/g", "--job", "antigravity", "one", "--job", "local", "two")
        j = json.loads(get(self.runs()[-1] + "/run.json"))["jobs"]
        self.assertEqual([bool(x["dir"]) for x in j], [True, False])
        n = len(self.calls())
        r = self.ask("team", "--follow", "last", "--job", "antigravity", "a", "--job", "antigravity", "b")
        self.assertEqual(r.returncode, 2)
        self.assertIn("same conversation", r.stderr)
        shutil.rmtree(d + "/g")
        r = self.ask("antigravity", "--follow", "last", "more")
        self.assertEqual(r.returncode, 2)
        self.assertIn("no such folder", r.stderr)
        self.assertEqual(len(self.calls()), n)
        os.remove(self.runs()[-1] + "/1-antigravity.md")
        r = self.ask("show")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("not kept", r.stdout)

    def test_small_things(self):
        """An account that only looks right, two models for one job, and "free" for a model that a run had used."""
        self.assertEqual(self.ask("antigravity", "--deep", "--model", "m", "x").returncode, 2)
        self.settings(google_account="@example.com")
        self.assertEqual(self.ask("antigravity", "x", FAKE_WHO="a@example.com.other.org").returncode, 4)
        self.assertEqual(self.ask("antigravity", "x").returncode, 0)
        self.ask("local", "--model", "small:1b", "x")
        self.assertIn("small:1b has left", self.ask("free").stdout)

    # --- what is inside files
    def office(self, path, parts):
        """A small office file: the parts that matter here, packed as Word, Excel and PowerPoint pack them."""
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            for n, x in parts.items():
                z.writestr(n, x)

    def word(self, *lines):
        """The text part of a Word file with these paragraphs."""
        return "<w:document><w:body>%s</w:body></w:document>" % "".join(
            "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % l for l in lines
        )

    def pdf(self, path, *lines):
        """A PDF with these lines, its text packed as most programs do it."""
        text = zlib.compress(
            ("BT /F1 12 Tf 72 720 Td 14 TL " + " ".join("(%s) Tj T*" % l for l in lines) + " ET").encode()
        )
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
        put(
            path,
            out
            + b"xref\n0 6\n0000000000 65535 f \n"
            + b"".join(b"%010d 00000 n \n" % a for a in at)
            + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out),
        )

    def project(self, **files):
        """A Git project with these files; returns its folder. "__" in a name stands for a folder."""
        d = tempfile.mkdtemp(dir=self.d.name, prefix="p")
        subprocess.run(["git", "init", "-q", d])
        for n, x in files.items():
            n = os.path.join(d, n.replace("__", "/"))
            os.makedirs(os.path.dirname(n), exist_ok=True)
            put(n, x if isinstance(x, bytes) else x.encode())
        return d

    def sent(self, d):
        """The files of a project that reach Antigravity, and what was said about the others.

        This is the test that counts most: it looks at what the pretend Antigravity was told it has, not at what the
        script claims to have held back.
        """
        subprocess.run(["git", "-C", d, "add", "-A", "-f"])
        r = self.ask("antigravity", "--repo", d, "LOOK")
        said = (self.calls() or [""])[-1]
        return {
            f
            for at, _, fs in os.walk(d)
            for f in (os.path.relpath(os.path.join(at, x), d) for x in fs)
            if not f.startswith(".git/") and "  project/" + f + "\\n" in json.dumps(said)
        }, r.stderr

    def test_marks_inside_office_files(self):
        """Every place where Word, Excel and PowerPoint can keep a mark, and text that only speaks of such things."""
        d = self.project(**{"ok.txt": "fine"})
        W = self.word
        o = lambda n, **p: self.office(d + "/" + n, {k.replace("__", "/") + ".xml": v for k, v in p.items()})
        o("first.docx", word__document=W("Confidential", "The plan"))
        o("cut.docx", word__document="<w:p><w:r><w:t>CONFI</w:t></w:r><w:r><w:t>DENTIAL</w:t></w:r></w:p>")
        o("footer.docx", word__document=W("A plan"), word__footer1=W("Page 1, company confidential, do not copy"))
        o("water.docx", word__document=W("A plan"), word__header2='<v:textpath string="CONFIDENTIAL"/>')
        o("late.docx", word__document=W(*["line"] * 40, "Strictly confidential"))
        o("label.docx", word__document=W("A plan"), docProps__custom="<p>Confidential</p>")
        o("sheet.xlsx", xl__workbook='<sheet name="Confidential"/>', xl__sharedStrings="<si><t>a</t></si>")
        o("cells.xlsx", xl__workbook="<sheets/>", xl__sharedStrings="<sst><si><t>Confidential</t></si></sst>")
        o(
            "print.xlsx",
            xl__workbook="<sheets/>",
            xl__worksheets__sheet1="<headerFooter><oddFooter>&amp;CConfidential</oddFooter></headerFooter>",
        )
        o("talk.pptx", ppt__slides__slide1="<a:p><a:t>Plan</a:t></a:p><a:p><a:t>Confidential</a:t></a:p>")
        o(
            "master.pptx",
            ppt__slides__slide1="<a:p><a:t>Plan</a:t></a:p>",
            ppt__slideMasters__slideMaster1="<a:t>Confidential</a:t>",
        )
        o("client.docx", word__document=W(*["line"] * 90, "for Maple Farm only"))
        o("key.docx", word__document=W("the key is ghp_" + "a1" * 18))
        o(
            "talks.docx",
            word__document=W(
                *["line"] * 20, "We keep all that customers tell us confidential and never pass it on to others."
            ),
        )
        o("ok.xlsx", xl__workbook="<sheets/>", xl__sharedStrings="<si><t>apples</t></si>")
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt", "talks.docx", "ok.xlsx"}, said)
        self.assertEqual(said.count("left out"), 13, said)

    def test_marks_in_every_kind_of_text(self):
        """However it is written, a mark or a name is seen; talk about such things is not taken for one."""
        d = self.project(
            **{
                "ok.txt": "x",
                "a.log": "Confidential\n",
                "b.sql": "-- Confidential\nselect 1;\n",
                "c.xml": "<d><t>Confidential</t></d>",
                "d.tex": "\\title{Confidential}\n",
                "e.ipynb": json.dumps({"cells": [{"source": ["# Confidential\n"]}]}, indent=1),
                "f.txt": "C O N F I D E N T I A L\n",
                "g.py": "# Copyright Example Inc. All rights reserved. Confidential.\n",
                "h.txt": "a\nb\nc\nd\ne\nf\nCompany confidential\n",
                "i.txt": "Maple\u2011Farm",
                "j.txt": "Maple\u00a0Farm",
                "k.txt": "Map\u00adle Farm",
                "l.html": "<b>Maple</b><br>Farm",
                "m.eml": "Subject: =?utf-8?B?%s?=\n\nhi" % base64.b64encode(b"Confidential").decode(),
                "n.eml": "Content-Transfer-Encoding: quoted-printable\n\nMaple=\n Farm",
                "ok.md": "# A tool\n\nWhat it does\n\nIt helps\n\nIt keeps\n\nfast\n\n- keeps files that somebody has marked as confidential on your own computer\n",
            }
        )
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt", "ok.md"}, said)

    def test_archives_and_other_packed_files(self):
        """Packed files are looked into; what cannot be opened stays. Harmless ones of each kind still go."""
        d = self.project(
            **{
                "ok.txt": "fine",
                "broken.zip": b"PK\x03\x04 oops",
                "a.7z": b"7z\xbc\xaf\x27\x1c1234",
                "a.rar": b"Rar!\x1a\x07",
                "log.gz": gzip.compress(b"about maple farm"),
                "fine.gz": gzip.compress(b"apples"),
                "mail.eml": "Subject: x\nContent-Transfer-Encoding: base64\n\n"
                + base64.b64encode(b"Confidential\n\nhello").decode(),
                "old.doc": b"\xd0\xcf\x11\xe0" + "This is Confidential".encode("utf-16-le"),
                "locked.xlsx": b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le"),
                "a.rtf": "{\\rtf1 {\\b Con}{\\i fidential}\\par The plan}",
                "ok.rtf": "{\\rtf1 apples\\par}",
                "utf16.txt": "for Maple Farm".encode("utf-16"),
            }
        )

        def z(name, **files):
            """A zip file with these files; "__" stands for a folder."""
            with zipfile.ZipFile(d + "/" + name, "w", zipfile.ZIP_DEFLATED) as f:
                for n, x in files.items():
                    f.writestr(n.replace("__", "/"), x)

        z("ok.zip", **{"a.txt": "apples"})
        z("names.zip", **{"x__Confidential plan.txt": "a"})
        z("keys.zip", **{"a.py": "k = 'ghp_%s'" % ("a1" * 18)})
        z("env.zip", **{".env": "A=1"})
        z(
            "locked.odt",
            mimetype="x",
            **{"META-INF/manifest.xml": "<manifest:encryption-data/>", "content.xml": "\x01\x02"},
        )
        for n, x in (
            ("lock97.doc", b"\xec\xa5" + b"\0" * 9 + b"\x13"),
            ("lock97.xls", b"\x09\x08\x10\x00" + b"\0" * 16 + b"\x2f\x00"),
            ("ok97.doc", b"\xec\xa5" + b"\0" * 9 + b"\x12"),
        ):
            put(d + "/" + n, b"\xd0\xcf\x11\xe0".ljust(512, b"\0") + x.ljust(1024, b"\0"))
        # A Word file in a zip file: the check must go down two steps.
        inner = io.BytesIO()
        self.office(inner, {"word/document.xml": self.word("Confidential")})
        z("deep.zip", **{"papers__a.docx": inner.getvalue()})
        with tarfile.open(d + "/t.tgz", "w:gz") as t:
            i = tarfile.TarInfo("a/confidential.txt")
            i.size = 1
            t.addfile(i, io.BytesIO(b"x"))
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt", "ok.zip", "fine.gz", "ok.rtf", "ok97.doc"}, said)
        for x in ("7z archive", "RAR archive", "locked with a password", "damaged"):
            self.assertIn(x, said)
        self.assertEqual(said.count("locked with a password"), 4, said)

    def test_a_zip_with_endless_zeros_does_not_fill_memory(self):
        """400 MB of zeros in a file of a few hundred kilobytes."""
        d = self.project(**{"ok.txt": "fine"})
        with zipfile.ZipFile(d + "/bomb.zip", "w", zipfile.ZIP_DEFLATED) as z:
            with z.open("a.txt", "w", force_zip64=True) as f:
                for _ in range(400):
                    f.write(b"0" * 1024**2)
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt"})
        self.assertIn("MB inside", said)

    def test_pdf(self):
        """Marks at the top and foot of a PDF and names inside it. A scan stays: nobody can say what is on it."""
        d = self.project(**{"ok.txt": "fine", "broken.pdf": b"%PDF-1.4 nothing"})
        long = ["This line says nothing of interest"] * 20
        self.pdf(d + "/ok.pdf", *long)
        self.pdf(d + "/top.pdf", "Confidential", *long)
        self.pdf(d + "/foot.pdf", *long, "Company confidential, page 1")
        self.pdf(d + "/client.pdf", *long, "for Maple Farm", *long)
        self.pdf(d + "/scan.pdf")
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt", "ok.pdf"}, said)
        self.assertIn("such as a scan", said)

    def test_no_way_to_read_a_pdf(self):
        """Without a program that reads PDFs they stay here, and the user hears why."""
        if sys.platform == "darwin":
            self.skipTest("a Mac can always read them")
        d = self.project(**{"ok.txt": "x"})
        self.pdf(d + "/a.pdf", *["A line of text without a mark"] * 3)
        tools = self.d.name + "/bin"
        os.makedirs(tools)
        for t in ("git", "sleep", "python3"):
            os.symlink(shutil.which(t), tools + "/" + t)
        self.env["PATH"] = tools
        subprocess.run(["git", "-C", d, "add", "-A"])
        r = self.ask("antigravity", "--repo", d, "x")
        self.assertIn("pdftotext is not installed", r.stderr)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_everything_in_a_private_folder_stays(self):
        """A private folder keeps even its code, while code with a private word in its own name may go."""
        d = self.project(
            **{
                "ok.txt": "x",
                "confidential__app.py": "x",
                "confidential__a__b.png": b"\x89PNG",
                "x__Confidential papers__data.tsv": "x",
                "confidential.sql": "x",
                "confidential.py": "x = 1",
                "hand_off.png": b"x",
                "marked.py": "# Example Ltd confidential\nx = 1\n",
                "code.py": "import a\n# keep it confidential when the user asks for that\n",
            }
        )
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt", "confidential.py", "code.py"}, said)
        self.assertIn("in a folder that is private", said)

    def test_folder_is_a_copy_without_hidden_parts(self):
        """Antigravity gets a copy without .git and the like, where it could find old passwords."""
        d = self.project(
            **{"a.txt": "x", ".git__more": "password = hunter2hunter2", "node_modules__m.js": "x", ".venv__v.py": "x"}
        )
        r = self.ask("antigravity", "--dir", d, "LOOK")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("files=a.txt\n", r.stdout)
        self.assertNotIn("node_modules", json.dumps(self.calls()[-1]))
        put(d + "/a.docx", b"PK\x03\x04")
        r = self.ask("antigravity", "--dir", d, "x")
        self.assertEqual(r.returncode, 2)
        self.assertIn("a.docx", r.stderr)

    def test_accents_are_one_spelling(self):
        """The two ways to write an accent, and an old Windows file, are all the same word."""
        self.settings(never_online=["caf\u00e9 luna"])
        d = self.project(
            **{
                "ok.txt": "x",
                "cafe\u0301 luna.txt": "x",
                "b.txt": "at Cafe\u0301-Luna",
                "c.txt": "Caf\u00e9 Luna".encode("cp1252"),
            }
        )
        got, said = self.sent(d)
        self.assertEqual(got, {"ok.txt"}, said)
        self.assertEqual(self.ask("antigravity", "the cafe\u0301 luna").returncode, 2)

    def test_pages_are_checked_too(self):
        """Web pages go through the same checks. Only a scan passes, since anybody can read the page anyway."""
        s = self.d.name + "/site"
        os.makedirs(s)
        put(s + "/a.html", "<html><script>var x</script><h1>Company confidential</h1></html>")
        put(s + "/b.html", "<p>by Maple Farm</p>")
        put(s + "/c.html", "<p>apples</p>")
        self.pdf(s + "/scan.pdf")
        u = self.site(s)
        r = self.ask(
            "antigravity",
            *[x for n in ("a.html", "b.html", "c.html", "scan.pdf") for x in ("--url", u + n)],
            "sum",
            HANDAROUND_TEST_PAGES="1",
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stderr.count("held back"), 2, r.stderr)
        t = json.dumps(self.calls()[-1])
        self.assertIn("page3.txt is", t)
        self.assertIn("page4.pdf is", t)
        self.assertNotIn("page1.txt", t)
        self.assertNotIn("b.html", t)

    def test_careful_names(self):
        """A careful name may go in a question, but not together with a price, an address or another detail."""
        self.settings(careful_names=["blue barn"], careful_details=["price", "network"])
        d = self.project(**{"ok.txt": "x", "Blue-Barn__plan.txt": "x", "blue barn.png": b"x"})
        self.assertEqual(self.sent(d)[0], {"ok.txt"})
        for q, code in (
            ("what is a blue barn for?", 0),
            ("the price of paint", 0),
            ("the blue barn price", 2),
            ("blue_barn at $400", 2),
            ("the blue barn camera is at 10.0.0.7", 2),
        ):
            self.assertEqual(self.ask("antigravity", q).returncode, code, q)
        self.assertEqual(self.ask("local", "the blue barn price").returncode, 0)

    def test_shared_folder(self):
        """Sharing and reading notes. Answers of the local model are never shared, and a name cannot lead elsewhere."""
        self.assertEqual(self.ask("inbox").returncode, 2)
        s = self.d.name + "/shared"
        self.settings(shared_folder=s)
        self.assertEqual(self.ask("inbox").returncode, 3)
        os.makedirs(s)
        put(s + "/Handover - roof.md", "fix it")
        self.assertIn("Handover - roof.md", self.ask("inbox").stdout)
        self.assertIn("not a command", self.ask("inbox", "ROOF").stdout)
        self.assertEqual(self.ask("inbox", "zzz").returncode, 2)
        self.ask("antigravity", "one")
        self.assertEqual(self.ask("share", "last", "The", "roof/..").returncode, 0)
        self.assertEqual(len([f for f in os.listdir(s) if f.startswith("The roof ")]), 1)
        self.ask("local", "two")
        r = self.ask("share", "last")
        self.assertEqual(r.returncode, 2)
        self.assertIn("stay on this machine", r.stderr)
        self.assertIn("Shared folder", self.ask("check").stdout)

    def test_other_names_for_the_local_model(self):
        """qwen, ollama and agy are other names and follow the same rules as the real ones."""
        r = self.ask("team", "--job", "agy", "a", "--job", "qwen", "b")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("local answer", r.stdout)
        self.assertEqual(self.ask("qwen", "--follow", "last", "more").returncode, 0)
        self.assertEqual(self.ask("ollama", "x").returncode, 0)
        p = self.d.name + "/f"
        put(p, "x")
        self.assertEqual(self.ask("team", "--file", p, "--job", "agy", "a", "--job", "qwen", "b").returncode, 2)
        self.assertEqual(self.ask("qwen", "--dir", self.d.name, "x").returncode, 2)
        self.pdf(p, "x")
        r = self.ask("qwen", "--file", p, "sum")
        self.assertEqual(r.returncode, 2)
        self.assertIn("plain text", r.stderr)


if __name__ == "__main__":
    unittest.main()
