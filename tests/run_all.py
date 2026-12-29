"""Every test, in eight groups side by side. Run: python3 tests/run_all.py   (no network, no real AI, about a minute)"""
import os, re, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); os.chdir(H)
names = ["T." + n for n in re.findall(r"def (test_\w+)", open("test_handaround.py").read())]
runs = [subprocess.Popen([sys.executable, "-B", "-W", "ignore", "test_handaround.py"] + names[g::8], env=dict(os.environ, TEST_PORT=str(19434 + g)),
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for g in range(8)]
bad = 0
for r in runs:
    out = r.communicate()[0]; bad += bool(r.returncode)
    if r.returncode: print(out[-4000:])
print("%d tests, %s" % (len(names), "all passed" if not bad else "%d groups FAILED" % bad)); sys.exit(bool(bad))
