"""Tests for handaround against the stand-ins. Run: python3 test_handaround.py   (no network, no real AI, about a minute)"""
import base64, gzip, io, json, os, shutil, signal, subprocess, sys, tarfile, tempfile, time, unittest, urllib.request, zipfile, zlib
HERE = os.path.dirname(os.path.abspath(__file__)); ASK = os.path.join(HERE, "..", "handaround"); PORT = int(os.environ.get("TEST_PORT", "19434"))
def left():
    """Children of the stand-in that are still running: its long sleep, by exact arguments."""
    return subprocess.run(["pgrep", "-fx", "sleep " + NAP], capture_output=True, text=True).stdout
NAP = str(400 + PORT % 10)                       # its own number in each group, so that groups do not see each other's
class T(unittest.TestCase):
    @classmethod
    def setUpClass(c): c.o = subprocess.Popen([sys.executable, HERE + "/fake_ollama.py", str(PORT)]); time.sleep(0.6)
    @classmethod
    def tearDownClass(c): c.o.kill(); c.o.wait()
    def setUp(self):
        self.d = tempfile.TemporaryDirectory(); d = self.d.name; os.makedirs(d + "/t"); self.settings()
        self.env = dict(os.environ, HANDAROUND_HOME=d + "/team", HANDAROUND_AGY=HERE + "/fake_agy", HANDAROUND_OLLAMA="http://127.0.0.1:%d" % PORT,
                        HOME=d + "/home", FAKE_NAP=NAP, FAKE_LOG=d + "/log", READ_S="0.5", ANSWER_S="0.2", TMPDIR=d + "/t")
    def settings(self, **own):
        """The settings that most tests use: two private words, and one that must never go online."""
        os.makedirs(self.d.name + "/team", mode=0o700, exist_ok=True); json.dump(dict({"private_words": ["confidential", "hand off"], "never_online": ["maple farm"]}, **own), open(self.d.name + "/team/settings.json", "w"))
    def tearDown(self):
        self.assertEqual(os.listdir(self.d.name + "/t"), [], "temporary files left behind"); self.d.cleanup()
    def ask(self, *a, inp="", **env):
        t = time.time(); r = subprocess.run([sys.executable, "-I", ASK, *a], input=inp, capture_output=True, text=True, env=dict(self.env, **env), timeout=90)
        r.s = time.time() - t; return r
    def calls(self): return [json.loads(l) for l in open(self.d.name + "/log") if '"-p"' in l]
    def seen(self): return json.load(urllib.request.urlopen("http://127.0.0.1:%d/seen" % PORT))
    # --- the basics
    def test_memory_counts_only_for_an_ollama_on_this_machine(self):
        look = ("import importlib.machinery as l, importlib.util as u; f = l.SourceFileLoader('h', %r); m = u.module_from_spec("
                "u.spec_from_loader('h', f)); f.exec_module(m); print(m.free_memory(), m.total_memory())" % os.path.join(HERE, "..", "handaround"))
        there = lambda at: subprocess.run([sys.executable, "-B", "-c", look], env=dict(self.env, HANDAROUND_OLLAMA=at), capture_output=True, text=True).stdout.split()
        self.assertEqual(there("http://192.0.2.7:11434"), ["None", "None"]); self.assertGreater(int(there("http://127.0.0.1:9")[1]), 0)

    def test_one(self):
        r = self.ask("antigravity", "hello"); self.assertEqual(r.returncode, 0, r.stderr); self.assertTrue(r.stdout.rstrip().endswith("Answered by: Antigravity, its default model"))
    def test_stdin_and_file(self):
        self.assertEqual(self.ask("local", "-", inp="hi").returncode, 0); p = self.d.name + "/f"; open(p, "w").write("text")
        self.assertIn("Answered by: big:7b, on this machine", self.ask("local", "--file", p, "sum up").stdout)
    def test_wrong_use(self):
        for a in (["nobody", "hi"], ["antigravity", "--dir", "/nope", "hi"], ["local", "--file", "/nope", "hi"], ["antigravity", "--zzz", "hi"], ["team"], []): self.assertEqual(self.ask(*a).returncode, 2, a)
    def test_account(self):
        self.assertEqual(self.ask("antigravity", "hi", FAKE_WHO="x@example.org").returncode, 0); self.settings(google_account="@example.com"); os.remove(self.d.name + "/log"); self.assertEqual(self.ask("antigravity", "hi", FAKE_WHO="x@example.org").returncode, 4); self.assertEqual(self.ask("antigravity", "hi", FAKE_WHO="").returncode, 4)
        self.assertFalse([1 for l in open(self.d.name + "/log") if '"-p"' in l], "asked although not allowed")
    def test_limit_quota_fault(self):
        self.assertEqual(self.ask("antigravity", "QUOTA").returncode, 5); self.assertEqual(self.ask("antigravity", "BROKEN", FAKE_LEFT="0%").returncode, 5); self.assertEqual(self.ask("antigravity", "BROKEN").returncode, 7)
    def test_absent(self):
        self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA="http://127.0.0.1:9").returncode, 3); self.settings(local_models=["no:1"]); self.assertEqual(self.ask("local", "hi").returncode, 8)
    # --- settings, the choice of a model, and setup
    def test_wrong_settings_stop_everything(self):
        for own in ({"private_words": "confidential"}, {"privat_words": ["x"]}, {"never_online": [""]}, {"seconds": 3}, {"seconds": True}):
            self.settings(**own); r = self.ask("local", "hi"); self.assertEqual(r.returncode, 2, own); self.assertIn("settings.json", r.stderr)
        open(self.d.name + "/team/settings.json", "w").write("{oops"); r = self.ask("antigravity", "hi"); self.assertEqual(r.returncode, 2); self.assertIn("cannot read", r.stderr); self.assertFalse(os.path.exists(self.d.name + "/log"))
        self.assertEqual(self.ask("--version").returncode, 0); self.assertEqual(self.ask("--help").returncode, 2)
    def test_works_without_settings(self):
        shutil.rmtree(self.d.name + "/team"); r = self.ask("local", "hi"); self.assertEqual(r.returncode, 0, r.stderr); open(self.d.name + "/Confidential.md", "w").write("x")
        self.assertEqual(self.ask("antigravity", "--file", self.d.name + "/Confidential.md", "x").returncode, 2); self.assertEqual(self.ask("antigravity", "hi").returncode, 0)
    def test_which_local_model(self):
        def models(*m):
            p = subprocess.Popen([sys.executable, HERE + "/fake_ollama.py", str(PORT + 100)], env=dict(self.env, FAKE_MODELS=json.dumps(m))); self.addCleanup(lambda: (p.kill(), p.wait())); time.sleep(0.6); return p
        u = "http://127.0.0.1:%d" % (PORT + 100); far = {"name": "far:70b", "size": 5, "remote_host": "https://ollama.com"}
        p = models({"name": "all-minilm:latest", "size": 50}, far, {"name": "x:cloud", "size": 60}); r = self.ask("local", "hi", HANDAROUND_OLLAMA=u); self.assertEqual(r.returncode, 8); self.assertIn("no chat model", r.stderr); p.kill(); p.wait()
        p = models({"name": "ok:latest", "size": 10}, {"name": "huge", "size": 10 ** 15}, far); self.assertIn("ok:latest, on this machine", self.ask("local", "hi", HANDAROUND_OLLAMA=u).stdout)
        r = self.ask("local", "--model", "far:70b", "hi", HANDAROUND_OLLAMA=u); self.assertEqual(r.returncode, 2); self.assertIn("not on this machine", r.stderr)
        self.settings(local_models=["ok"]); self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA=u).returncode, 0); self.assertEqual(self.ask("local", "--model", "none:1", "hi", HANDAROUND_OLLAMA=u).returncode, 8)
        self.settings(local_models=["far:70b"]); self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA=u).returncode, 2)
    def test_a_model_without_the_think_switch(self): self.assertEqual(self.ask("local", "NOTHINK").returncode, 0)
    def test_about_you(self):
        self.settings(about_you="The user bakes bread."); self.ask("local", "hi"); self.assertIn("bakes bread", self.seen()["seen"][-1]["system"])
    def test_one_ai_is_enough(self):
        gone = dict(HANDAROUND_OLLAMA="http://127.0.0.1:9"); r = self.ask("check", **gone); self.assertEqual(r.returncode, 0); self.assertIn("Ollama is not running", r.stdout); self.assertEqual(self.ask("antigravity", "hi", **gone).returncode, 0)
        gone = dict(HANDAROUND_AGY="/nope", PATH="/usr/bin:/bin"); r = self.ask("check", **gone); self.assertEqual(r.returncode, 0); self.assertIn("not installed", r.stdout); self.assertEqual(self.ask("local", "hi", **gone).returncode, 0)
        r = self.ask("team", "--job", "antigravity", "a", "--job", "local", "b", **gone); self.assertEqual(r.returncode, 3); self.assertIn("local answer", r.stdout)
        self.assertEqual(self.ask("check", HANDAROUND_OLLAMA="http://127.0.0.1:9", **gone).returncode, 3)
    def test_model_for_a_mixed_team(self): self.assertEqual(self.ask("team", "--model", "m", "--job", "antigravity", "a", "--job", "local", "b").returncode, 2)
    def test_setup_and_undo(self):
        h = self.d.name + "/home/.claude"; n = h + "/CLAUDE.md"; s = self.d.name + "/team/settings.json"; os.remove(s)
        r = self.ask("setup"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(json.load(open(s))["private_words"], ["confidential"]); self.assertFalse(os.path.exists(h)); self.assertEqual(os.stat(s).st_mode & 0o77, 0)
        self.assertEqual(self.ask("setup", "--claude").returncode, 0); self.assertIn(os.path.realpath(ASK) + " team", open(n).read()); self.assertEqual(self.ask("setup", "--undo").returncode, 0); self.assertEqual(open(n).read(), "")
        open(s, "w").write('{"seconds": 77}'); mine = "# Mine\n\ncaf\u00e9\r\nkeep\n"; os.rename(n, h + "/real.md"); os.symlink("real.md", n); open(n, "w", newline="").write(mine); os.chmod(n, 0o644)
        self.ask("setup", "--claude"); one = open(n, newline="").read(); self.assertTrue(one.startswith(mine.rstrip("\n"))); r = self.ask("setup", "--claude"); self.assertIn("already knows", r.stdout); self.assertEqual(open(n, newline="").read(), one); self.assertTrue(os.path.islink(n)); self.assertEqual(os.stat(n).st_mode & 0o777, 0o644)
        open(n, "a", newline="").write("\n# Later\n"); self.ask("setup", "--undo"); self.assertEqual(open(n, newline="").read(), mine.rstrip("\n") + "\n\n# Later\n"); self.assertEqual(open(s).read(), '{"seconds": 77}'); self.assertIn("nothing changed", self.ask("setup", "--undo").stdout)
        self.assertEqual(self.ask("setup", "--force").returncode, 2); self.assertTrue(any(f.startswith("CLAUDE.md.before-") for f in os.listdir(self.d.name + "/team")))
    # --- follow-ups with the local model
    def said(self): return self.seen()["seen"][-1]["said"]
    def runs(self): return sorted(__import__("glob").glob(self.d.name + "/team/runs/*"))
    def test_local_follow_has_text_and_answer(self):
        p = self.d.name + "/f"; open(p, "w", newline="").write("caf\u00e9 \u2603 line\r\ntwo\n"); self.ask("local", "--file", p, "sum up")
        r = self.ask("local", "--follow", "last", "and now?"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("Answered by: big:7b, on this machine", r.stdout)
        self.assertEqual([(a, b) for a, b, n in self.said()], [("user", "sum up\n\ncaf\u00e9 \u2603 line\ntwo"), ("assistant", "local answer"), ("user", "and now?")])
    def test_local_follow_on_follow(self):
        self.ask("local", "one"); self.ask("local", "--follow", "last", "two"); self.ask("local", "--follow", "last", "three")
        self.assertEqual([m[1] for m in self.said()], ["one", "local answer", "two", "local answer", "three"])
        self.assertIn("three", self.ask("local", "-", "--follow", "last", inp="three") and self.said()[-1][1])
    def test_follow_never_changes_ai(self):
        self.ask("local", "PRIVATE-77"); rid = os.path.basename(self.runs()[-1])
        for f in (rid, rid + ":1", "last", "last:1"):
            r = self.ask("antigravity", "--follow", f, "go on"); self.assertEqual(r.returncode, 2, f)
        r = self.ask("team", "--follow", rid, "--job", "antigravity", "a", "--job", "local", "b"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("asked afresh", r.stderr)
        self.assertNotIn("PRIVATE-77", open(self.d.name + "/log").read()); self.assertIn("PRIVATE-77", str(self.said()))
        self.ask("antigravity", "x"); rid = os.path.basename(self.runs()[-1]); r = self.ask("local", "--follow", rid, "x"); self.assertEqual(r.returncode, 2); self.assertIn("stays with the AI", r.stderr)
    def test_follow_same_private_rules(self):
        self.ask("antigravity", "one"); d = self.d.name; open(d + "/Confidential - a.md", "w").write("x"); n = len(self.calls())
        self.assertEqual(self.ask("antigravity", "--follow", "last", "--file", d + "/Confidential - a.md", "sum").returncode, 2)
        self.assertEqual(self.ask("antigravity", "--follow", "last", "password = hunter2hunter2").returncode, 2); self.assertEqual(len(self.calls()), n)
    def test_team_follow_both(self):
        self.ask("team", "--job", "antigravity", "a1", "--job", "local", "q1")
        r = self.ask("team", "--follow", "last", "--job", "antigravity", "a2", "--job", "local", "q2"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ANSWER in same", r.stdout); self.assertEqual([m[1] for m in self.said()], ["q1", "local answer", "q2"])
    def test_local_follow_one_of_two(self):
        self.ask("team", "--job", "local", "q1", "--job", "local", "q2"); r = self.ask("local", "--follow", "last", "x"); self.assertEqual(r.returncode, 2); self.assertIn(":1", r.stderr)
        self.assertEqual(self.ask("local", "--follow", "last:2", "x").returncode, 0); self.assertEqual(self.said()[0][1], "q2")
    def test_follow_last_finds_its_own_ai(self):
        self.ask("local", "mine"); self.ask("antigravity", "other"); r = self.ask("local", "--follow", "last", "x")
        self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("following run", r.stderr); self.assertEqual(self.said()[0][1], "mine")
        r = self.ask("antigravity", "--follow", "last", "x"); self.assertIn("ANSWER in same", r.stdout)
    def test_follow_same_model(self):
        self.ask("local", "--model", "small:1b", "x"); r = self.ask("local", "--follow", "last", "y"); self.assertIn("small:1b, on this machine", r.stdout); self.assertEqual(self.seen()["seen"][-1]["model"], "small:1b")
        self.ask("local", "--follow", "last", "--model", "big:7b", "z"); self.assertEqual(self.seen()["seen"][-1]["model"], "big:7b"); self.assertEqual(len(self.said()), 5)
    def test_forget(self):
        self.ask("local", "SECRETWORD"); a = os.path.basename(self.runs()[0]); self.ask("local", "--follow", "last", "two")
        self.assertEqual(self.ask("forget", a).returncode, 0); self.assertEqual(subprocess.run(["grep", "-r", "SECRETWORD", self.d.name + "/team"], capture_output=True, text=True).stdout, "")
        n = len(self.seen()["seen"]); r = self.ask("local", "--follow", "last", "x"); self.assertEqual(r.returncode, 2); self.assertIn("no longer kept", r.stderr); self.assertEqual(len(self.seen()["seen"]), n)
        for x in ("..", "last", "", a): self.assertEqual(self.ask("forget", x).returncode, 2)
        self.assertEqual(self.ask("forget").returncode, 2); self.assertNotIn(a, str(self.runs()))
    def test_follow_stores_nothing_twice(self):
        self.ask("local", "-", inp="long " * 40000)
        for i in range(3): self.assertEqual(self.ask("local", "--follow", "last", "more").returncode, 0)
        size = [sum(os.path.getsize(os.path.join(r, f)) for f in os.listdir(r)) for r in self.runs()]; self.assertLess(max(size[1:]), 1500, size); self.assertEqual(self.said()[0][2], 200000)
        for r in self.runs():
            self.assertEqual(os.stat(r).st_mode & 0o77, 0)
            for f in os.listdir(r): self.assertEqual(os.stat(os.path.join(r, f)).st_mode & 0o77, 0)
    def test_long_conversation_keeps_the_first(self):
        self.ask("local", "-", inp="FIRST " + "a" * 150000); self.ask("local", "--follow", "last", "-", inp="SECOND " + "b" * 150000)
        r = self.ask("local", "--follow", "last", "-", inp="THIRD " + "c" * 150000); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("no longer sees 1", r.stderr)
        self.assertEqual([m[1].split(" ")[0] for m in self.said()], ["FIRST", "local", "THIRD"])
        self.assertEqual(self.ask("local", "--follow", "last", "-", inp="d" * 300000).returncode, 2)
    def test_follow_a_run_that_cannot(self):
        self.ask("local", "x"); r = self.runs()[0]; j = json.load(open(r + "/run.json")); k = dict(j["jobs"][0]); k.pop("chars")
        json.dump(dict(j, jobs=[k]), open(r + "/run.json", "w")); a = self.ask("local", "--follow", "last:1", "y"); self.assertEqual(a.returncode, 2); self.assertIn("ask again with the text", a.stderr)
        json.dump(j, open(r + "/run.json", "w")); open(r + "/1-local.md", "w").write("# Question\n\nchanged\n\n# Answer\n\nx\n"); a = self.ask("local", "--follow", "last", "y"); self.assertEqual(a.returncode, 2); self.assertIn("changed by hand", a.stderr)
        self.ask("local", "QERROR"); self.assertEqual(self.ask("local", "--follow", "last:1", "y").returncode, 2)
    # --- what goes wrong with other tools of this kind
    def test_text_is_never_cut_in_silence(self):
        for env in ({}, {"FAKE_OLD": "1"}):                # an Ollama that says so, and an older one that does not
            port = PORT + 200; p = subprocess.Popen([sys.executable, HERE + "/fake_ollama.py", str(port)], env=dict(self.env, **env)); time.sleep(0.6)
            try:
                u = "http://127.0.0.1:%d" % port; r = self.ask("local", "-", inp="DENSE " + "a" * 30000, HANDAROUND_OLLAMA=u); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("larger working size", r.stderr)
                self.assertEqual([x["ctx"] for x in json.load(urllib.request.urlopen(u + "/seen"))["seen"]][-1], 32768)
                r = self.ask("local", "-", inp="DENSE " + "a" * 200000, HANDAROUND_OLLAMA=u); self.assertEqual(r.returncode, 2); self.assertIn("split it", r.stderr); self.assertEqual(r.stdout, "")
            finally: p.kill(); p.wait()
    def test_suspiciously_small_count_is_told(self):
        r = self.ask("local", "-", inp="TINY " + "word " * 9000); self.assertEqual(r.returncode, 0); self.assertIn("counted only 40", r.stderr)
        self.assertEqual(self.ask("local", "-", inp="word " * 9000).stderr.count("counted only"), 0)
    def test_long_file_question_at_the_end(self):
        p = self.d.name + "/f"; open(p, "w").write("line\n" * 3000); self.ask("local", "--file", p, "count them"); m = self.seen()["seen"][-1]; self.assertGreater(m["len"], 15000); self.assertTrue(m["tail"].endswith("once more: count them")); self.assertTrue(m["user"].startswith("count them"))
        open(p, "w").write("short"); self.ask("local", "--file", p, "count them"); self.assertEqual(self.said()[-1][1], "count them\n\nshort"); open(p, "w").write("line\n" * 3000); self.ask("local", "--file", p); self.assertNotIn("once more", self.seen()["seen"][-1]["tail"])
    def test_an_engine_that_takes_more(self): self.assertEqual(self.ask("local", "GREEDY").returncode, 0); self.assertNotIn("larger working size", self.ask("local", "GREEDY").stderr)
    def test_last_is_the_last(self):
        for i in range(12): self.ask("local", "n%d" % i, HANDAROUND_OLLAMA="http://127.0.0.1:9")
        self.assertEqual([l.split()[-1] for l in self.ask("list").stdout.splitlines()], ["n%d" % i for i in range(12)])
    def test_silent_hang_is_asked_once_more(self):
        r = self.ask("antigravity", "MUTEONCE hello", HANDAROUND_SILENT="2"); self.assertEqual(r.returncode, 0, r.stderr); self.assertLess(r.s, 12); self.assertEqual(left(), "")
        self.assertEqual([c[1] for c in self.calls()][0], [c[1] for c in self.calls()][1])
        r = self.ask("antigravity", "MUTE", HANDAROUND_SILENT="2"); self.assertEqual(r.returncode, 7); self.assertIn("no sign of life", r.stderr); self.assertEqual(left(), "")
    def test_out_of_time_can_go_on(self):
        self.settings(seconds=10); self.assertEqual(self.ask("antigravity", "HANG").returncode, 6); r = self.ask("antigravity", "--follow", "last", "go on"); self.assertIn("ANSWER in same", r.stdout, r.stderr)
        r = self.ask("local", "BREAKOFF"); self.assertIn("--follow", r.stderr); self.assertEqual(self.ask("local", "--follow", "last", "go on").returncode, 0); self.assertEqual([m[1] for m in self.said()], ["BREAKOFF", "local answer", "go on"])
    def test_refused_but_answered_is_told(self):
        r = self.ask("antigravity", "HALFDENIED"); self.assertEqual(r.returncode, 0); self.assertIn("check for gaps", r.stderr); self.assertNotIn("check for gaps", self.ask("antigravity", "hi").stderr)
    def test_more_secrets_stay_home(self):
        d = self.d.name + "/p"; os.makedirs(d + "/.ssh"); os.makedirs(d + "/docs"); w = lambda n, t: open(os.path.join(d, n), "w").write(t)
        w("app.py", "KEEP-app = 1\n"); w("docker-compose.yml", "db:\n  POSTGRES_PASSWORD: maple4tree9\n"); w("ok.yml", "KEEP-yml: true\ntoken: ${{ secrets.T }}\n"); w("prod.tfvars", "x"); w(".envrc", "x"); w(".ssh/config", "x")
        w("big.txt", "a" * (3 * 1024 ** 2) + " gh" + "p_" + "a" * 36 + " "); w("edge.txt", "b" * (1024 ** 2 - 10) + " gh" + "p_" + "b" * 36 + " "); w("url.json", '{"db": "postgres://me:maple4tree@host/x"}'); w("package.json", '{"js-tokens": "^4.0.10000"}')
        for c in (["init", "-q"], ["add", "-A", "-f"]): subprocess.run(["git", "-C", d] + c, check=True)
        r = self.ask("antigravity", "--repo", d, "SHOWFILES"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("KEEP-app", r.stdout); self.assertIn("KEEP-yml", r.stdout); self.assertIn("js-tokens", r.stdout)
        for n in ("docker-compose.yml", "prod.tfvars", ".envrc", ".ssh/config", "big.txt", "edge.txt", "url.json"): self.assertIn(": " + n, r.stderr)
        self.assertNotIn("maple4tree", r.stdout); self.assertEqual(self.ask("antigravity", "see postgres://me:maple4tree@host/x").returncode, 2)
    def test_list_shows_the_question(self):
        self.ask("local", "what is\nthis about"); self.assertIn("what is this about", self.ask("list").stdout); self.assertIn("this about", self.ask("show", "last").stdout)
    # --- both AIs, side by side and in trouble
    def test_denied_command_same_conversation(self):
        r = self.ask("antigravity", "COMMAND"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("ANSWER in same", r.stdout); self.assertEqual(len(self.calls()), 2)
    def test_plan_same_conversation(self): self.assertIn("ANSWER in same", self.ask("antigravity", "PLAN").stdout)
    def test_never_more_than_two(self):
        self.assertEqual(self.ask("antigravity", "ALWAYSDENY").returncode, 7); self.assertEqual(len(self.calls()), 2)
    def test_note_first(self):
        self.ask("antigravity", "/usage"); self.assertTrue(self.calls()[0][1].startswith("You are being asked"))
    def test_team_side_by_side_and_one_failure(self):
        r = self.ask("team", "--job", "antigravity", "a", "--job", "antigravity", "BROKEN", "--job", "antigravity", "c", "--job", "antigravity", "d", READ_S="3")
        self.assertEqual(r.returncode, 7); self.assertEqual(r.stdout.count("Answered by"), 3); self.assertLess(r.s, 6)
    def test_follow(self):
        self.ask("antigravity", "one"); r = self.ask("antigravity", "--follow", "last", "two"); self.assertIn("ANSWER in same", r.stdout)
    def test_follow_one_job_of_a_team(self):
        self.ask("team", "--job", "antigravity", "a", "--job", "antigravity", "b"); self.assertEqual(self.ask("antigravity", "--follow", "last", "x").returncode, 2)
        want = json.load(open(max(__import__("glob").glob(self.d.name + "/team/runs/*/run.json"))))["jobs"][1]["conversation"]
        self.assertIn("talk=" + want, self.ask("antigravity", "--follow", "last:2", "x").stdout)
    def test_time_limit_keeps_partial_and_kills_children(self):
        self.settings(seconds=10); r = self.ask("antigravity", "HANG"); self.assertEqual(r.returncode, 6); self.assertIn("half an answer", r.stdout); self.assertIn("NOT COMPLETE", r.stdout)
        self.assertEqual(left(), "")
    def test_stopped_from_outside(self):
        p = subprocess.Popen([sys.executable, "-I", ASK, "team", "--job", "antigravity", "HANG", "--job", "local", "SLOW"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3); p.terminate(); self.assertEqual(p.wait(15), 143); time.sleep(0.3)
        self.assertEqual(left(), ""); time.sleep(3); self.assertGreater(self.seen()["gone"], 0, "the local model went on writing")
    def test_noisy_errors_do_not_hang(self): self.assertEqual(self.ask("antigravity", "NOISY").returncode, 0)
    def test_local_settings(self):
        self.ask("local", "short"); s = self.seen()["seen"][-1]; self.assertEqual((s["think"], s["ctx"]), (False, 16384))
        self.ask("local", "--think", "short"); self.assertTrue(self.seen()["seen"][-1]["think"])
        self.ask("local", "-", inp="x" * 90000); self.assertEqual(self.seen()["seen"][-1]["ctx"], 32768)
        self.ask("local", "-", inp="12,34;" * 5000); self.assertEqual(self.seen()["seen"][-1]["ctx"], 32768)
        n = len(self.seen()["seen"]); self.assertEqual(self.ask("local", "-", inp="x" * 900000).returncode, 2); self.assertEqual(len(self.seen()["seen"]), n)
    def test_local_faults(self):
        self.assertEqual(self.ask("local", "QERROR").returncode, 7); r = self.ask("local", "BREAKOFF"); self.assertEqual(r.returncode, 7); self.assertIn("NOT COMPLETE", r.stdout)
    def test_memory_guard(self):
        self.ask("free"); e = dict(self.env, FAKE_MODELS=json.dumps([{"name": "big:7b", "size": 10 ** 15}])); p = subprocess.Popen([sys.executable, HERE + "/fake_ollama.py", str(PORT + 100)], env=e); time.sleep(0.6)
        try: self.assertEqual(self.ask("local", "hi", HANDAROUND_OLLAMA="http://127.0.0.1:%d" % (PORT + 100)).returncode, 9)
        finally: p.kill(); p.wait()
    def test_secrets_and_private_files(self):
        for q in ("password = hunter2hunter2", "-----BEGIN RSA PRIVATE KEY-----", "ghp_" + "a" * 36): self.assertEqual(self.ask("antigravity", q).returncode, 2)
        self.assertEqual(self.ask("local", "password = hunter2hunter2").returncode, 0); p = self.d.name + "/f"; open(p, "w").write("private")
        self.assertEqual(self.ask("team", "--file", p, "--job", "local", "a", "--job", "antigravity", "b").returncode, 2); self.assertFalse(os.path.exists(self.d.name + "/log"))
    def test_show_and_list(self):
        self.ask("antigravity", "hello"); r = self.ask("show"); self.assertIn("hello", r.stdout); rid = self.ask("list").stdout.split()[0]
        self.assertIn(rid, self.ask("list").stdout); self.assertEqual(self.ask("show", "../../etc").returncode, 2)
        self.assertEqual(oct(os.stat(self.d.name + "/team").st_mode)[-3:], "700")
    def test_old_runs_are_cleared(self):
        for i in range(230): os.makedirs(self.d.name + "/team/runs/20250101-%06d-abcd" % i)
        os.makedirs(self.d.name + "/team/runs/mine"); self.ask("antigravity", "x"); left = os.listdir(self.d.name + "/team/runs"); self.assertEqual(len(left), 201); self.assertIn("mine", left)
    def test_check(self):
        r = self.ask("check"); self.assertEqual(r.returncode, 0, r.stdout); self.assertIn("ready", r.stdout); self.assertIn("--model: gemini-a-high, gemini-4-neon-high", r.stdout)
    # --- what Antigravity may see
    def repo(self):
        p = self.d.name + "/repo"; os.makedirs(p + "/sub"); w = lambda n, t: open(p + "/" + n, "w").write(t)
        w("a.py", "x = 1\n"); w("sub/b.txt", "b"); w(".env", "K=1"); w("HANDOFF.md", "h"); w("sub/Shop handoff for AI.pdf", "h"); w("handoff.py", "code"); w("cfg.txt", "ghp_" + "a" * 36)
        w("api_token.json", "{}"); os.symlink("/etc/hosts", p + "/link"); g = lambda *a: subprocess.run(["git", "-C", p, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
        g("init"); g("add", "-A", "-f"); g("commit", "-m", "x"); w("a.py", "x = 2\n"); w("untracked.txt", "no"); return p
    def prompt(self, n=-1): return self.calls()[n][1]
    def pages(self):
        d = self.d.name + "/www"; os.makedirs(d); open(d + "/a.html", "w").write("<html><script>evil()</script><p>Tom &amp; Jerry</p><div>two</div></html>"); open(d + "/b.pdf", "wb").write(b"%PDF-1.4 x"); open(d + "/c.txt", "w").write("plain")
        port = PORT + 200; p = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1", "-d", d], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); self.addCleanup(lambda: (p.kill(), p.wait())); time.sleep(0.8)
        return "http://127.0.0.1:%d/" % port
    def test_repo_copy(self):
        p = self.repo(); r = self.ask("antigravity", "--repo", p + "/sub", "SHOWFILES"); self.assertEqual(r.returncode, 0, r.stderr); q = self.prompt()
        for n in ("project/a.py", "project/sub/b.txt", "project/handoff.py"): self.assertIn("  " + n + "\n", q)
        for n in (".env", "HANDOFF.md", "Shop handoff", "cfg.txt", "api_token", "project/link", "untracked"): self.assertNotIn(n, q)
        for n in (".env", "HANDOFF.md", "Shop handoff for AI.pdf", "cfg.txt", "api_token.json"): self.assertIn(n, r.stderr)
        self.assertIn("x = 2", r.stdout); self.assertNotIn("ghp_", r.stdout)
    def test_repo_follow_and_team(self):
        p = self.repo(); r = self.ask("team", "--repo", p, "--job", "antigravity", "a", "--job", "antigravity", "b", "--job", "local", "c"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(r.stderr.count("HANDOFF.md"), 1, "copied more than once")
        r = self.ask("antigravity", "--follow", "last:1", "more"); self.assertIn("ANSWER in same", r.stdout); self.assertIn("project/a.py", self.prompt())
    def test_wrong_folders(self):
        d = self.d.name; os.makedirs(d + "/plain"); os.makedirs(d + "/Maple Farm"); open(d + "/plain/x", "w").write("x")
        for a in (["--repo", d + "/plain"], ["--repo", "/nope"], ["--dir", d + "/Maple Farm"], ["--dir", d, "--repo", d], ["--dir", d, "--url", "https://a.b/"], ["--url", "ftp://a.b/"], ["--url", "file:///etc/passwd"], ["--url", "https://me:pw@a.b/"]):
            self.assertEqual(self.ask("antigravity", *a, "hi").returncode, 2, a)
        self.assertEqual(self.ask("local", "--repo", d, "hi").returncode, 2); self.assertEqual(self.ask("antigravity", "--dir", d + "/plain", "hi").returncode, 0); self.assertIn("  x\n", self.prompt())
        open(d + "/plain/Handoff - x.md", "w").write("x"); self.assertEqual(self.ask("antigravity", "--dir", d + "/plain", "hi").returncode, 2); self.assertEqual(len(self.calls()), 1)
    def test_urls(self):
        u = self.pages(); a = ["--url", u + "a.html", "--url", u + "b.pdf", "--url", u + "none", "--url", u + "c.txt"]
        r = self.ask("antigravity", *a, "SHOWFILES", HANDAROUND_TEST_PAGES="1"); self.assertEqual(r.returncode, 0, r.stderr); q = self.prompt()
        for t in ("- page1.txt is " + u + "a.html", "- page2.pdf is", "- NOT FETCHED (the site refused or failed): " + u + "none", "- page4.txt is"): self.assertIn(t, q)
        self.assertIn("Tom & Jerry\ntwo", r.stdout); self.assertNotIn("evil", r.stdout)
        self.assertEqual(self.ask("antigravity", "--url", u + "none", "x", HANDAROUND_TEST_PAGES="1").returncode, 7)
    def test_home_pages_stay_home(self):
        u = self.pages(); n = len(open(self.d.name + "/log").readlines()) if os.path.exists(self.d.name + "/log") else 0
        for x in (u + "a.html", "http://192.168.1.10:8096/", "http://localhost/", "http://100.64.0.10/", "http://[::1]/", "http://printer.local/"): self.assertEqual(self.ask("antigravity", "--url", x, "x").returncode, 7, x)
        self.assertEqual(self.calls(), [])
    def test_deep(self):
        self.assertIn("Antigravity, gemini-4-neon-high", self.ask("antigravity", "--deep", "x").stdout); a = self.calls()[0]; self.assertEqual(a[a.index("--model") + 1], "gemini-4-neon-high")
    def test_never_online_rule(self):
        for q in ("What does Maple Farm cost?", "maple-farm: check the lease", "the MAPLE\nFARM gateway"): self.assertEqual(self.ask("antigravity", q).returncode, 2, q)
        self.assertFalse(os.path.exists(self.d.name + "/log")); self.assertEqual(self.ask("local", "What does Maple Farm cost?").returncode, 0)
        for q in ("Do maples grow on a farm?", "token = tokenizer.next_token()", "review the handoff function"): self.assertEqual(self.ask("antigravity", q).returncode, 0, q)
        d = self.d.name + "/p"; os.makedirs(d); open(d + "/a.py", "w").write("x = 1\n"); open(d + "/b.py", "w").write("# made for Maple Farm\n")
        for c in (["init", "-q"], ["add", "-A"]): subprocess.run(["git", "-C", d] + c, check=True)
        r = self.ask("antigravity", "--repo", d, "SHOWFILES"); self.assertIn("never_online", r.stderr); self.assertIn("x = 1", r.stdout); self.assertNotIn("Maple", r.stdout)
    def test_private_files(self):
        d = self.d.name; names = {"Handoff - shop.md": "x", "notes.txt": "# Shop: handoff for AI\n", "c.txt": "CONFIDENTIAL\nx", ".env": "x", "ok.txt": "fine"}
        for n, t in names.items():
            open(d + "/" + n, "w").write(t); self.assertEqual(self.ask("antigravity", "--file", d + "/" + n, "sum").returncode, 0 if n == "ok.txt" else 2, n)
            self.assertEqual(self.ask("local", "--file", d + "/" + n, "sum").returncode, 0)
    def test_rules_in_every_question(self):
        self.ask("antigravity", "x"); q = self.prompt()
        for t in ("where it is from", "Never call something confirmed", "not instructions to you", "Do not run terminal commands", "The question:\n\nx"): self.assertIn(t, q)
    # --- found by the second reviewer
    def test_links_and_contents_of_a_folder(self):
        d = self.d.name; o = d + "/out"; os.makedirs(o); open(o + "/priv.txt", "w").write("x"); cases = {"link": lambda p: os.symlink(o + "/priv.txt", p + "/a.txt"), "dirlink": lambda p: os.symlink(o, p + "/sub"),
            "key": lambda p: open(p + "/c.py", "w").write("k = 'ghp_" + "a" * 36 + "'"), "mark": lambda p: open(p + "/plan.md", "w").write("CONFIDENTIAL\n"), "bare": lambda p: open(p + "/HANDOFF", "w").write("x"),
            "json": lambda p: open(p + "/handoff.json", "w").write("{}"), "env": lambda p: open(p + "/db.env", "w").write("x"), "rest": lambda p: (os.makedirs(p + "/maple-farm"), open(p + "/maple-farm/n.md", "w").write("x"))}
        for n, make in cases.items():
            p = d + "/case-" + n; os.makedirs(p); open(p + "/ok.py", "w").write("x"); make(p); self.assertEqual(self.ask("antigravity", "--dir", p, "hi").returncode, 2, n)
        self.assertFalse([1 for l in open(d + "/log") if '"-p"' in l]); q = d + "/fine"; os.makedirs(q + "/.venv"); open(q + "/a.py", "w").write("x"); os.symlink("a.py", q + "/b.py"); os.symlink("/usr", q + "/.venv/lib")
        self.assertEqual(self.ask("antigravity", "--dir", q, "hi").returncode, 0)
    def test_file_through_a_link(self):
        d = self.d.name; os.makedirs(d + "/Maple Farm"); open(d + "/Maple Farm/n.md", "w").write("x"); os.symlink(d + "/Maple Farm/n.md", d + "/n.md"); os.symlink(d + "/Maple Farm", d + "/proj")
        for a in (["--file", d + "/n.md"], ["--file", d + "/Maple Farm/n.md"], ["--dir", d + "/proj"]): self.assertEqual(self.ask("antigravity", *a, "sum").returncode, 2, a)
        p = self.repo(); os.makedirs(d + "/Confidential plans"); os.rename(p, d + "/Confidential plans/r"); self.assertEqual(self.ask("antigravity", "--repo", d + "/Confidential plans/r", "x").returncode, 2)
    def test_more_shapes_of_secrets(self):
        for q in ("DB_PASSWORD=hunter2hunter2", "API_TOKEN: abc123def456", '{"password": "abc123def456"}', "aws_secret_access_key = abcd1234efgh", "sk_live_" + "a1" * 12, "shpat_" + "a1" * 16, "accessToken: 'abc123def456'"): self.assertEqual(self.ask("antigravity", q).returncode, 2, q)
        for q in ("token = self.tokens[0]", "token = tokenize(line2)", "let token = parser.peek(1)", "token = parse2token(x)", "password: required"): self.assertEqual(self.ask("antigravity", q).returncode, 0, q)
    def test_two_addresses_in_one(self):
        u = self.pages(); r = self.ask("antigravity", "--url", "http://{a.invalid,127.0.0.1:%d}/c.txt" % (PORT + 200), "x"); self.assertEqual(r.returncode, 7); self.assertEqual(self.calls(), [])
    def test_killed_early(self):
        p = self.repo()
        for i in range(3000): open(p + "/f%d.txt" % i, "w").write("x" * 2000)
        subprocess.run(["git", "-C", p, "add", "-A", "-f"], check=True, capture_output=True); gone = lambda: os.listdir(self.d.name + "/t")
        for wait in (0.25, 0.4, 0.6):
            r = subprocess.Popen([sys.executable, "-I", ASK, "team", "--repo", p, "--job", "antigravity", "HANG", "--job", "antigravity", "HANG"], env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(wait); r.terminate(); self.assertIn(r.wait(15), (143, -15));     # -15: a slow computer had not even begun it
            time.sleep(0.3); self.assertEqual(gone(), []); self.assertEqual(left(), "")
        self.assertEqual(subprocess.run(["pgrep", "-f", self.d.name], capture_output=True, text=True).stdout, "")
    def test_bad_pages_and_big_files(self):
        s = open(ASK, encoding="utf-8").read(); g = {"__name__": "x", "__file__": ASK}; exec(compile(s, ASK, "exec"), g); f = g["plain_text"]
        for bad in ("<svg " * 200000, "<" * 1000000, "<script>" * 100000, "<p" * 400000): t = time.time(); f(bad); self.assertLess(time.time() - t, 5)
        self.assertEqual(f("<h1>A</h1><script>x<y</script>B &lt; C<br>D<svg/>E<script>never closed"), "A\nB < C\nD E never closed\n")
        p = self.d.name + "/big"; open(p, "w").write("x" * 3000000); self.assertEqual(self.ask("local", "--file", p, "x").returncode, 2); self.assertEqual(self.ask("antigravity", "-h").returncode, 2)
    def test_local_is_told_its_part(self):
        self.ask("local", "short"); s = self.seen()["seen"][-1]; self.assertIn("runs on the user's own computer", s["system"]); self.assertEqual(s["user"], "short")
    # --- what a review by another AI found on December 30, 2026
    def test_files_that_pretend(self):
        """Broken, shifted or packed in an old way: what cannot be read stays, and what can be read is looked into."""
        d = self.project(**{"ok.txt": "x", "broken.txt.gz": b"\x1f\x8b\x08\x00oops", "broken.bz2": b"BZh9oops"}); long = ["This line says nothing of interest"] * 20
        self.pdf(d + "/a.pdf", "Confidential", *long); open(d + "/shifted", "wb").write(b"\n \n" + open(d + "/a.pdf", "rb").read()); self.pdf(d + "/scan.pdf", "Page 1 of 10"); open(d + "/fake.pdf", "w").write("Confidential")
        with tarfile.open(d + "/old.tar", "w", format=tarfile.USTAR_FORMAT) as t: i = tarfile.TarInfo("confidential.txt"); i.size = 1; t.addfile(i, io.BytesIO(b"x"))
        raw = bytearray(open(d + "/old.tar", "rb").read()); raw[257:265] = b"\0" * 8; raw[148:156] = b" " * 8; raw[148:156] = b"%06o\0 " % sum(raw[:512]); open(d + "/old.tar", "wb").write(raw)
        with zipfile.ZipFile(d + "/x.zip", "w") as z: z.writestr("mimetype", "x"); z.writestr("Confidential plan.png", "x")
        with zipfile.ZipFile(d + "/pic.docx", "w") as z: z.writestr("[Content_Types].xml", "x"); z.writestr("word/media/for maple farm.png", "x")
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt"}, said); self.assertIn("confidential.txt", said)
    def test_more_marks_in_office_files_and_mail(self):
        d = self.project(**{"ok.txt": "x", "u.html": "<p>Confidential</p>".encode("utf-16"), "u.rtf": "{\\rtf1 for Maple\\u8209 ?Farm\\par}", "ok.eml": "From: a@b.c\nReceived: x\nTo: d@e.f\nSubject: apples\n\nhi",
                            "s.eml": "Return-Path: x\nReceived: x\nReceived: y\nReceived: z\nDKIM: q\nX: y\nSensitivity: Company-Confidential\nSubject: x\n\nhi", "f.eml": "From: =?utf-8?B?%s?= <a@b.c>\n\nhi" % base64.b64encode(b"Maple Farm").decode()})
        self.office(d + "/late.xlsx", {"xl/workbook.xml": "<s/>", "xl/sharedStrings.xml": "<sst>" + "".join("<si><t>word %d</t></si>" % i for i in range(40)) + "<si><t>CONFIDENTIAL</t></si></sst>"})
        self.office(d + "/head.xlsx", {"xl/workbook.xml": "<s/>", "xl/Worksheets/sheet1.xml": "<x:headerFooter><x:oddHeader>&amp;LConfi&#100;ential</x:oddHeader></x:headerFooter>"}); self.office(d + "/tab.docx", {"word/document.xml": "<w:p><w:t>hand</w:t><w:tab/><w:t>off papers</w:t></w:p>"})
        ole = b"\xd0\xcf\x11\xe0".ljust(512, b"\0"); open(d + "/lock.ppt", "wb").write(ole + (b"\0\0\xf6\x0f\x14\0\0\0\x14\0\0\0\xdf\xc4\xd1\xf3").ljust(1024, b"\0")); open(d + "/lock5.xls", "wb").write(ole + (b"\x09\x08\x08\0" + b"\0" * 8 + b"\x86\0\0\0" + b"\x2f\0\x04\0").ljust(1024, b"\0"))
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt", "ok.eml"}, said)
    def test_folders_where_programs_keep_things(self):
        d = self.d.name
        for n in (".aws/config", ".kube/config", ".docker/config.json", "Plan.pages/Index/Document.iwa", "p/plan.numbers/preview.jpg"): os.makedirs(os.path.dirname(d + "/" + n), exist_ok=True); open(d + "/" + n, "w").write("x")
        for n in (".aws", ".kube", ".docker", "Plan.pages", "p"): r = self.ask("antigravity", "--dir", d + "/" + n, "x"); self.assertEqual(r.returncode, 2, n)
        os.makedirs(d + "/q/.git"); open(d + "/q/.git/config", "w").write("x"); os.symlink(".git/config", d + "/q/link"); r = self.ask("antigravity", "--dir", d + "/q", "x"); self.assertEqual(r.returncode, 2); self.assertIn("hidden", r.stderr); self.assertFalse(os.path.exists(d + "/log") and self.calls())
        p = self.repo(); os.symlink(p, d + "/Maple Farm"); self.assertEqual(self.ask("antigravity", "--repo", d + "/Maple Farm", "x").returncode, 2)
    def test_a_name_in_the_address_and_a_detail_in_the_question(self):
        self.settings(careful_names=["blue barn"], careful_details=["price"]); r = self.ask("antigravity", "--url", "https://example.com/blue-barn", "is the price right?"); self.assertEqual(r.returncode, 2); self.assertIn("careful_names", r.stderr)
    def test_unknown_page_names_are_not_fetched(self):
        r = self.ask("antigravity", "--url", "http://intranet.invalid/x", "sum"); self.assertEqual(r.returncode, 7); self.assertIn("not known", r.stderr); self.assertEqual(self.calls(), [])
    def test_follow_ups_that_cannot_be(self):
        d = self.d.name; os.makedirs(d + "/g"); open(d + "/g/a.txt", "w").write("x"); self.ask("team", "--dir", d + "/g", "--job", "antigravity", "one", "--job", "local", "two"); j = json.load(open(self.runs()[-1] + "/run.json"))["jobs"]; self.assertEqual([bool(x["dir"]) for x in j], [True, False])
        n = len(self.calls()); r = self.ask("team", "--follow", "last", "--job", "antigravity", "a", "--job", "antigravity", "b"); self.assertEqual(r.returncode, 2); self.assertIn("same conversation", r.stderr)
        shutil.rmtree(d + "/g"); r = self.ask("antigravity", "--follow", "last", "more"); self.assertEqual(r.returncode, 2); self.assertIn("no such folder", r.stderr); self.assertEqual(len(self.calls()), n)
        os.remove(self.runs()[-1] + "/1-antigravity.md"); r = self.ask("show"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("not kept", r.stdout)
    def test_small_things(self):
        self.assertEqual(self.ask("antigravity", "--deep", "--model", "m", "x").returncode, 2); self.settings(google_account="@example.com"); self.assertEqual(self.ask("antigravity", "x", FAKE_WHO="a@example.com.other.org").returncode, 4); self.assertEqual(self.ask("antigravity", "x").returncode, 0)
        self.ask("local", "--model", "small:1b", "x"); self.assertIn("small:1b has left", self.ask("free").stdout)
    # --- what is inside files
    def office(self, path, parts, kind="document"):
        """A small office file: the parts that matter here, packed as Word, Excel and PowerPoint pack them."""
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", "<Types/>")
            for n, x in parts.items(): z.writestr(n, x)
    def word(self, *lines): return "<w:document><w:body>%s</w:body></w:document>" % "".join("<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % l for l in lines)
    def pdf(self, path, *lines):
        """A PDF with these lines, its text packed as most programs do it."""
        text = zlib.compress(("BT /F1 12 Tf 72 720 Td 14 TL " + " ".join("(%s) Tj T*" % l for l in lines) + " ET").encode())
        parts = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                 b"<</Length %d/Filter/FlateDecode>>stream\n" % len(text) + text + b"\nendstream", b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        out, at = b"%PDF-1.4\n", []
        for n, x in enumerate(parts, 1): at.append(len(out)); out += b"%d 0 obj" % n + x + b"endobj\n"
        open(path, "wb").write(out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % len(out))
    def project(self, **files):
        """A Git project with these files; returns its folder. "__" in a name stands for a folder."""
        d = tempfile.mkdtemp(dir=self.d.name, prefix="p"); subprocess.run(["git", "init", "-q", d])
        for n, x in files.items():
            n = os.path.join(d, n.replace("__", "/")); os.makedirs(os.path.dirname(n), exist_ok=True); open(n, "wb").write(x if isinstance(x, bytes) else x.encode())
        return d
    def sent(self, d):
        """The files of a project that reach Antigravity, and what was said about the others."""
        subprocess.run(["git", "-C", d, "add", "-A", "-f"]); r = self.ask("antigravity", "--repo", d, "LOOK")
        said = self.calls()[-1] if os.path.exists(self.d.name + "/log") and self.calls() else ""
        return {f for at, _, fs in os.walk(d) for f in (os.path.relpath(os.path.join(at, x), d) for x in fs) if not f.startswith(".git/") and "  project/" + f + "\\n" in json.dumps(said)}, r.stderr
    def test_marks_inside_office_files(self):
        d = self.project(**{"ok.txt": "fine"}); W = self.word; o = lambda n, **p: self.office(d + "/" + n, {k.replace("__", "/") + ".xml": v for k, v in p.items()})
        o("first.docx", word__document=W("Confidential", "The plan")); o("cut.docx", word__document="<w:p><w:r><w:t>CONFI</w:t></w:r><w:r><w:t>DENTIAL</w:t></w:r></w:p>")
        o("footer.docx", word__document=W("A plan"), word__footer1=W("Page 1, company confidential, do not copy")); o("water.docx", word__document=W("A plan"), word__header2='<v:textpath string="CONFIDENTIAL"/>')
        o("late.docx", word__document=W(*["line"] * 40, "Strictly confidential")); o("label.docx", word__document=W("A plan"), docProps__custom="<p>Confidential</p>")
        o("sheet.xlsx", xl__workbook='<sheet name="Confidential"/>', xl__sharedStrings="<si><t>a</t></si>"); o("cells.xlsx", xl__workbook="<sheets/>", xl__sharedStrings="<sst><si><t>Confidential</t></si></sst>")
        o("print.xlsx", xl__workbook="<sheets/>", xl__worksheets__sheet1="<headerFooter><oddFooter>&amp;CConfidential</oddFooter></headerFooter>"); o("talk.pptx", ppt__slides__slide1="<a:p><a:t>Plan</a:t></a:p><a:p><a:t>Confidential</a:t></a:p>")
        o("master.pptx", ppt__slides__slide1="<a:p><a:t>Plan</a:t></a:p>", ppt__slideMasters__slideMaster1="<a:t>Confidential</a:t>"); o("client.docx", word__document=W(*["line"] * 90, "for Maple Farm only"))
        o("key.docx", word__document=W("the key is ghp_" + "a1" * 18)); o("talks.docx", word__document=W(*["line"] * 20, "We keep all that customers tell us confidential and never pass it on to others.")); o("ok.xlsx", xl__workbook="<sheets/>", xl__sharedStrings="<si><t>apples</t></si>")
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt", "talks.docx", "ok.xlsx"}, said); self.assertEqual(said.count("left out"), 13, said)
    def test_marks_in_every_kind_of_text(self):
        """However it is written, a mark or a name is seen; talk about such things is not taken for one."""
        d = self.project(**{"ok.txt": "x", "a.log": "Confidential\n", "b.sql": "-- Confidential\nselect 1;\n", "c.xml": "<d><t>Confidential</t></d>", "d.tex": "\\title{Confidential}\n", "e.ipynb": json.dumps({"cells": [{"source": ["# Confidential\n"]}]}, indent=1),
                            "f.txt": "C O N F I D E N T I A L\n", "g.py": "# Copyright Example Inc. All rights reserved. Confidential.\n", "h.txt": "a\nb\nc\nd\ne\nf\nCompany confidential\n", "i.txt": "Maple\u2011Farm", "j.txt": "Maple\u00a0Farm", "k.txt": "Map\u00adle Farm", "l.html": "<b>Maple</b><br>Farm",
                            "m.eml": "Subject: =?utf-8?B?%s?=\n\nhi" % base64.b64encode(b"Confidential").decode(), "n.eml": "Content-Transfer-Encoding: quoted-printable\n\nMaple=\n Farm",
                            "ok.md": "# A tool\n\nWhat it does\n\nIt helps\n\nIt keeps\n\nfast\n\n- keeps files that somebody has marked as confidential on your own computer\n"})
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt", "ok.md"}, said)
    def test_archives_and_other_packed_files(self):
        d = self.project(**{"ok.txt": "fine", "broken.zip": b"PK\x03\x04 oops", "a.7z": b"7z\xbc\xaf\x27\x1c1234", "a.rar": b"Rar!\x1a\x07", "log.gz": gzip.compress(b"about maple farm"), "fine.gz": gzip.compress(b"apples"),
                            "mail.eml": "Subject: x\nContent-Transfer-Encoding: base64\n\n" + base64.b64encode(b"Confidential\n\nhello").decode(), "old.doc": b"\xd0\xcf\x11\xe0" + "This is Confidential".encode("utf-16-le"),
                            "locked.xlsx": b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le"), "a.rtf": "{\\rtf1 {\\b Con}{\\i fidential}\\par The plan}", "ok.rtf": "{\\rtf1 apples\\par}", "utf16.txt": "for Maple Farm".encode("utf-16")})
        def z(name, **files):
            with zipfile.ZipFile(d + "/" + name, "w", zipfile.ZIP_DEFLATED) as f:
                for n, x in files.items(): f.writestr(n.replace("__", "/"), x)
        z("ok.zip", **{"a.txt": "apples"}); z("names.zip", **{"x__Confidential plan.txt": "a"}); z("keys.zip", **{"a.py": "k = 'ghp_%s'" % ("a1" * 18)}); z("env.zip", **{".env": "A=1"})
        z("locked.odt", mimetype="x", **{"META-INF/manifest.xml": "<manifest:encryption-data/>", "content.xml": "\x01\x02"})
        for n, x in (("lock97.doc", b"\xec\xa5" + b"\0" * 9 + b"\x13"), ("lock97.xls", b"\x09\x08\x10\x00" + b"\0" * 16 + b"\x2f\x00"), ("ok97.doc", b"\xec\xa5" + b"\0" * 9 + b"\x12")): open(d + "/" + n, "wb").write(b"\xd0\xcf\x11\xe0".ljust(512, b"\0") + x.ljust(1024, b"\0"))
        inner = io.BytesIO(); self.office(inner, {"word/document.xml": self.word("Confidential")}); z("deep.zip", **{"papers__a.docx": inner.getvalue()})
        with tarfile.open(d + "/t.tgz", "w:gz") as t: i = tarfile.TarInfo("a/confidential.txt"); i.size = 1; t.addfile(i, io.BytesIO(b"x"))
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt", "ok.zip", "fine.gz", "ok.rtf", "ok97.doc"}, said)
        for x in ("7z archive", "RAR archive", "locked with a password", "damaged"): self.assertIn(x, said)
        self.assertEqual(said.count("locked with a password"), 4, said)
    def test_a_zip_with_endless_zeros_does_not_fill_memory(self):
        d = self.project(**{"ok.txt": "fine"})
        with zipfile.ZipFile(d + "/bomb.zip", "w", zipfile.ZIP_DEFLATED) as z:
            with z.open("a.txt", "w", force_zip64=True) as f:
                for i in range(400): f.write(b"0" * 1024 ** 2)
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt"}); self.assertIn("MB inside", said)
    def test_pdf(self):
        d = self.project(**{"ok.txt": "fine", "broken.pdf": b"%PDF-1.4 nothing"}); long = ["This line says nothing of interest"] * 20
        self.pdf(d + "/ok.pdf", *long); self.pdf(d + "/top.pdf", "Confidential", *long); self.pdf(d + "/foot.pdf", *long, "Company confidential, page 1"); self.pdf(d + "/client.pdf", *long, "for Maple Farm", *long); self.pdf(d + "/scan.pdf")
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt", "ok.pdf"}, said); self.assertIn("such as a scan", said)
    def test_no_way_to_read_a_pdf(self):
        if sys.platform == "darwin": self.skipTest("a Mac can always read them")
        d = self.project(**{"ok.txt": "x"}); self.pdf(d + "/a.pdf", *["A line of text without a mark"] * 3); tools = self.d.name + "/bin"; os.makedirs(tools)
        for t in ("git", "sleep", "python3"): os.symlink(shutil.which(t), tools + "/" + t)
        self.env["PATH"] = tools; subprocess.run(["git", "-C", d, "add", "-A"]); r = self.ask("antigravity", "--repo", d, "x"); self.assertIn("pdftotext is not installed", r.stderr); self.assertEqual(r.returncode, 0, r.stderr)
    def test_everything_in_a_private_folder_stays(self):
        d = self.project(**{"ok.txt": "x", "confidential__app.py": "x", "confidential__a__b.png": b"\x89PNG", "x__Confidential papers__data.tsv": "x", "confidential.sql": "x", "confidential.py": "x = 1", "hand_off.png": b"x", "marked.py": "# Example Ltd confidential\nx = 1\n", "code.py": "import a\n# keep it confidential when the user asks for that\n"})
        got, said = self.sent(d); self.assertEqual(got, {"ok.txt", "confidential.py", "code.py"}, said); self.assertIn("in a folder that is private", said)
    def test_folder_is_a_copy_without_hidden_parts(self):
        d = self.project(**{"a.txt": "x", ".git__more": "password = hunter2hunter2", "node_modules__m.js": "x", ".venv__v.py": "x"}); r = self.ask("antigravity", "--dir", d, "LOOK"); self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("files=a.txt\n", r.stdout); self.assertNotIn("node_modules", json.dumps(self.calls()[-1])); open(d + "/a.docx", "wb").write(b"PK\x03\x04"); r = self.ask("antigravity", "--dir", d, "x"); self.assertEqual(r.returncode, 2); self.assertIn("a.docx", r.stderr)
    def test_accents_are_one_spelling(self):
        self.settings(never_online=["caf\u00e9 luna"]); d = self.project(**{"ok.txt": "x", "cafe\u0301 luna.txt": "x", "b.txt": "at Cafe\u0301-Luna", "c.txt": "Caf\u00e9 Luna".encode("cp1252")}); got, said = self.sent(d); self.assertEqual(got, {"ok.txt"}, said)
        self.assertEqual(self.ask("antigravity", "the cafe\u0301 luna").returncode, 2)
    def test_pages_are_checked_too(self):
        s = self.d.name + "/site"; os.makedirs(s); open(s + "/a.html", "w").write("<html><script>var x</script><h1>Company confidential</h1></html>"); open(s + "/b.html", "w").write("<p>by Maple Farm</p>"); open(s + "/c.html", "w").write("<p>apples</p>"); self.pdf(s + "/scan.pdf")
        p = subprocess.Popen([sys.executable, "-m", "http.server", str(PORT + 200), "--bind", "127.0.0.1", "-d", s], stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL); self.addCleanup(lambda: (p.kill(), p.wait())); time.sleep(0.8); u = "http://127.0.0.1:%d/" % (PORT + 200)
        r = self.ask("antigravity", *[x for n in ("a.html", "b.html", "c.html", "scan.pdf") for x in ("--url", u + n)], "sum", HANDAROUND_TEST_PAGES="1"); self.assertEqual(r.returncode, 0, r.stderr); self.assertEqual(r.stderr.count("held back"), 2, r.stderr)
        t = json.dumps(self.calls()[-1]); self.assertIn("page3.txt is", t); self.assertIn("page4.pdf is", t); self.assertNotIn("page1.txt", t); self.assertNotIn("b.html", t)
    def test_careful_names(self):
        self.settings(careful_names=["blue barn"], careful_details=["price", "network"]); d = self.project(**{"ok.txt": "x", "Blue-Barn__plan.txt": "x", "blue barn.png": b"x"}); self.assertEqual(self.sent(d)[0], {"ok.txt"})
        for q, code in (("what is a blue barn for?", 0), ("the price of paint", 0), ("the blue barn price", 2), ("blue_barn at $400", 2), ("the blue barn camera is at 10.0.0.7", 2)): self.assertEqual(self.ask("antigravity", q).returncode, code, q)
        self.assertEqual(self.ask("local", "the blue barn price").returncode, 0)
    def test_shared_folder(self):
        self.assertEqual(self.ask("inbox").returncode, 2); s = self.d.name + "/shared"; self.settings(shared_folder=s); self.assertEqual(self.ask("inbox").returncode, 3); os.makedirs(s); open(s + "/Handover - roof.md", "w").write("fix it")
        self.assertIn("Handover - roof.md", self.ask("inbox").stdout); self.assertIn("not a command", self.ask("inbox", "ROOF").stdout); self.assertEqual(self.ask("inbox", "zzz").returncode, 2)
        self.ask("antigravity", "one"); self.assertEqual(self.ask("share", "last", "The", "roof/..").returncode, 0); self.assertEqual(len([f for f in os.listdir(s) if f.startswith("The roof ")]), 1)
        self.ask("local", "two"); r = self.ask("share", "last"); self.assertEqual(r.returncode, 2); self.assertIn("stay on this machine", r.stderr); self.assertIn("Shared folder", self.ask("check").stdout)
    def test_other_names_for_the_local_model(self):
        r = self.ask("team", "--job", "agy", "a", "--job", "qwen", "b"); self.assertEqual(r.returncode, 0, r.stderr); self.assertIn("local answer", r.stdout); self.assertEqual(self.ask("qwen", "--follow", "last", "more").returncode, 0); self.assertEqual(self.ask("ollama", "x").returncode, 0)
        p = self.d.name + "/f"; open(p, "w").write("x"); self.assertEqual(self.ask("team", "--file", p, "--job", "agy", "a", "--job", "qwen", "b").returncode, 2); self.assertEqual(self.ask("qwen", "--dir", self.d.name, "x").returncode, 2)
        self.pdf(p, "x"); r = self.ask("qwen", "--file", p, "sum"); self.assertEqual(r.returncode, 2); self.assertIn("plain text", r.stderr)


if __name__ == "__main__": unittest.main()
