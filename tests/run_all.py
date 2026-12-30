"""Run every test, in eight groups side by side: python3 tests/run_all.py

No network, no real AI, about a minute. Exit code 0 when all pass, otherwise 1, with the end of what failed.

Most of a test's time is waiting for the pretend AIs, so groups side by side save most of it. Each group gets a port of
its own for its pretend Ollama: two groups on one port would see each other's questions.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
GROUPS = 8
FIRST_PORT = 19434  # the tests also use the ports 100 and 200 above their own, so keep these free as well


def main():
    """Start the groups, wait for all of them, and return the exit code."""
    with open(os.path.join(HERE, "test_handaround.py"), encoding="utf-8") as f:
        names = ["T." + name for name in re.findall(r"def (test_\w+)", f.read())]
    groups = [
        subprocess.Popen(
            # ResourceWarning as an error: a file that a test forgets to close is a leak like any other. -B leaves no
            # __pycache__ behind in the project.
            [sys.executable, "-B", "-W", "error::ResourceWarning", "test_handaround.py"] + names[g::GROUPS],
            cwd=HERE,
            env=dict(os.environ, TEST_PORT=str(FIRST_PORT + g)),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        for g in range(GROUPS)
    ]
    failed = 0
    for group in groups:
        said = group.communicate()[0]  # reads to the end and closes the pipe
        # A warning in a destructor cannot raise, Python only prints it. So it is looked for here.
        if group.returncode or "ResourceWarning" in said:
            failed += 1
            print(said[-4000:])
    print("%d tests, %s" % (len(names), "%d groups FAILED" % failed if failed else "all passed"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
