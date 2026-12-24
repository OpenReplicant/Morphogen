"""How `gron` is measured, in a container: seconds of `gron FILE`, the quickest of 5, without building and starting the container; it keeps when the output is the same with four sets of options, and ungron's.

    python3 questions/trials/gron.py now | some.patch
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

IMAGE = "mgtest-pilot-gron"


def copy(patch=None):
    """What is committed, in a folder of its own: what git does not hold is not there."""
    folder = tempfile.TemporaryDirectory()
    subprocess.run(["git", "clone", "-q", "--shared", ".", folder.name], check=True)
    if patch:
        subprocess.run(["git", "apply", str(pathlib.Path(patch).resolve())], cwd=folder.name, check=True)
    return folder


def inside(before, after):
    """This same file, run in the toolbox without a network: /before is what is there now, /after has the change."""
    r = subprocess.run(["podman", "run", "--rm", "--network", "none", "--cap-drop", "all", "--memory", "2g", "--cpus", "2", "--timeout", "500",
                        "-v", f"{before}:/before", "-v", f"{after}:/after", "-v", f"{pathlib.Path(__file__).resolve()}:/trial.py:ro", "-w", "/after", IMAGE,
                        "python3", "/trial.py", "inside"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        sys.exit(r.stderr[-1500:])
    return r.stdout


def sh(cmd, cwd="/after", **kw):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), cwd=cwd, capture_output=True, **kw)
    return r


def must(cmd, cwd="/after"):
    r = sh(cmd, cwd)
    if r.returncode:
        sys.exit(f"{cmd}: {(r.stdout + r.stderr).decode(errors='replace')[-1200:]}")
    return r

def measure():
    for d in ("/before", "/after"):
        must("go build -o /tmp%s ." % d, d)
    must("go test .")
    cases = sorted(pathlib.Path("/after/cases").glob("*.json"))
    seconds, same = {}, {}
    for f in cases:
        t = []
        for _ in range(5):
            with open("/dev/null", "wb") as null:
                began = time.perf_counter()
                subprocess.run(["/tmp/after", str(f)], stdout=null, check=True)
                t.append(time.perf_counter() - began)
        seconds[f.name] = min(t)
        same[f.name] = int(all(out("/tmp/before", f, o) == out("/tmp/after", f, o) for o in ([], ["-c"], ["-j"], ["-s"])))
    back = [sh([g, "-u"], input=sh([g, "cases/tree-pretty.json"]).stdout).stdout for g in ("/tmp/before", "/tmp/after")]
    if back[0] != back[1]:
        same = dict.fromkeys(same, 0)
    return {"cases": seconds, "keeps": same}


def out(g, f, options):
    r = sh([g, *options, str(f)])
    return r.returncode, r.stdout


if len(sys.argv) != 2:
    sys.exit(__doc__)
if sys.argv[1] == "inside":
    print(json.dumps(measure()))
else:
    with copy() as before, copy(None if sys.argv[1] == "now" else sys.argv[1]) as after:
        print(inside(before, after))
