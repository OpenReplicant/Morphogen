"""How `heatshrink` is measured, in a container: compressed size by size; it keeps when the original decoder gives the file back at three settings, in at most twice the time and no more memory.

    python3 questions/trials/heatshrink.py now | some.patch
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

IMAGE = "mgtest-pilot-heatshrink"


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

HEAP = r"""
#include <stdio.h>
#include <stdlib.h>
#include "heatshrink_encoder.h"
void *__real_malloc(size_t);
void *__wrap_malloc(size_t n) { fprintf(stderr, "%zu\n", n); return __real_malloc(n); }
int main(void) { return heatshrink_encoder_alloc(11, 4) == NULL; }
"""


def measure():
    for d in ("/before", "/after"):
        must("make heatshrink", d)
    must("make test")
    cases = sorted(f for f in pathlib.Path("/after/cases").iterdir())
    share, same = {}, {}
    for f in cases:
        same[f.name] = 1
        for options in ([], ["-w", "8", "-l", "4"], ["-w", "13", "-l", "6"]):
            must(["./heatshrink", "-e", *options, str(f), "/tmp/small"])
            if not options:
                share[f.name] = os.path.getsize("/tmp/small") / f.stat().st_size
            must(["/before/heatshrink", "-d", *options, "/tmp/small", "/tmp/back"])
            if pathlib.Path("/tmp/back").read_bytes() != f.read_bytes():
                same[f.name] = 0
    pathlib.Path("/tmp/all").write_bytes(b"".join(f.read_bytes() for f in cases) * 8)
    if seconds("/after") > 2 * seconds("/before") or memory("/after") > memory("/before"):
        same = dict.fromkeys(same, 0)       # too slow, or more memory
    return {"cases": share, "keeps": same}


def seconds(d):
    t = []
    for _ in range(5):
        began = time.perf_counter()
        must([f"{d}/heatshrink", "-e", "/tmp/all", "/tmp/small"])
        t.append(time.perf_counter() - began)
    return min(t)


def memory(d):
    pathlib.Path("/tmp/heap.c").write_text(HEAP)
    must(f"gcc -I. -Wl,--wrap=malloc -o /tmp/heap /tmp/heap.c heatshrink_encoder.c", d)
    return sum(map(int, must(["/tmp/heap"], d).stderr.split()))


if len(sys.argv) != 2:
    sys.exit(__doc__)
if sys.argv[1] == "inside":
    print(json.dumps(measure()))
else:
    with copy() as before, copy(None if sys.argv[1] == "now" else sys.argv[1]) as after:
        print(inside(before, after))
