"""How `pysbd` is measured, in a container: F1 of the sentence ends (cases/score.py); it keeps when no text is lost, in at most twice the time, and every test passes that did.

    python3 questions/trials/pysbd.py now | some.patch
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

IMAGE = "mgtest-pilot-pysbd"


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
    old = passed("/before")
    if gone := sorted(old - passed("/after")):
        sys.exit(f"tests fail that did not: {gone[:5]}")
    r = {}
    for d in ("/before", "/after"):
        r[d] = json.loads(must(["python3", "/trial.py", d], d).stdout)
    if r["/after"]["seconds"] > 2 * r["/before"]["seconds"]:
        r["/after"]["kept"] = dict.fromkeys(r["/after"]["kept"], 0)
    return {"cases": r["/after"]["f1"], "keeps": r["/after"]["kept"]}


def passed(d):
    said = sh("python3 -m pytest -q -p no:cacheprovider -rA tests", d).stdout.decode()
    return {line for line in said.splitlines() if line.startswith("PASSED ")}


def one(d):
    """F1 and whether no text is lost, for each case, by the pysbd in this folder."""
    sys.path[:0] = [d, d + "/cases"]
    import pysbd
    from score import f1
    segment = pysbd.Segmenter(language="en", clean=False).segment
    rows = {f.name: json.loads(f.read_text()) for f in sorted(pathlib.Path(d, "cases").glob("*.json"))}
    began = time.perf_counter()
    score = {k: f1(v, segment) for k, v in rows.items()}
    took = time.perf_counter() - began
    return {"f1": score, "seconds": took, "kept": {k: int(all("".join("".join(segment(r["text"])).split()) == "".join(r["text"].split()) for r in v)) for k, v in rows.items()}}


if len(sys.argv) != 2:
    sys.exit(__doc__)
if sys.argv[1] == "inside":
    print(json.dumps(measure()))
elif sys.argv[1] in ("/before", "/after"):
    print(json.dumps(one(sys.argv[1])))
else:
    with copy() as before, copy(None if sys.argv[1] == "now" else sys.argv[1]) as after:
        print(inside(before, after))
