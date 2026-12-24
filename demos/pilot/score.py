"""Scores trees on the hidden cases:   python3 -I score.py LAB NAME OUT.json LABEL=FOLDER...      (LAB: what prepare.sh made)

Each tree is built and run in containers of its own. The original is always in it, twice, so that one sees how far two runs of one thing differ. What
takes time is measured in ROUNDS rounds, in an order drawn anew each time. The rule is in docs/pilot-2026-12-24.md."""

import json
import os
import pathlib
import random
import shutil
import statistics
import subprocess
import sys
import tempfile

HERE, ROUNDS = pathlib.Path(__file__).resolve().parent, 7
BETTER = {"gron": "lower", "heatshrink": "lower", "pysbd": "higher"}


def gain(name, old, new):
    """By how much of the original's mean the new one's is better, and between what for 95 of 100 draws of the cases."""
    keys, sign = sorted(old), 1 if BETTER[name] == "higher" else -1
    mean = statistics.fmean

    def of(ks):
        return sign * (mean(new[k] for k in ks) - mean(old[k] for k in ks)) / mean(old[k] for k in ks)
    rng = random.Random(0)
    draws = sorted(of(rng.choices(keys, k=len(keys))) for _ in range(4000))
    return {"gain": of(keys), "from": draws[100], "to": draws[3899]}


def main(lab, name, out, *trees):
    lab = pathlib.Path(lab).resolve()
    trees = {"original": lab / "src" / name, "original-again": lab / "src" / name, **{k: pathlib.Path(v).resolve() for k, v in (t.split("=", 1) for t in trees)}}
    res = {k: {} for k in trees}
    with tempfile.TemporaryDirectory(dir=lab) as tmp:
        tmp = pathlib.Path(tmp)
        for k, src in trees.items():
            shutil.copytree(src, tmp / k / "tree", ignore=shutil.ignore_patterns(".git", "cases", ".morphogen"))
            (tmp / k / "made").mkdir()

        def inside(k, what):
            mounts = [f"{tmp / k / 'tree'}:/tree", f"{tmp / k / 'made'}:/made", f"{tmp / 'original/made'}:/orig:ro", f"{lab / 'src' / name}:/orig-tree:ro", f"{HERE}:/pilot:ro",
                      *([f"{lab / 'cases' / name / 'hidden'}:/cases:ro"] if what != "build" else [])]
            r = subprocess.run([HERE / "box", f"python3 -I /pilot/inside.py {name} {what}"], capture_output=True, text=True, cwd=tmp / k / "made",
                               env={**os.environ, "BOX_IMAGE": f"mgtest-pilot-{name}", "BOX_MORE": " ".join(f"-v {m}" for m in mounts), "BOX_TIMEOUT": "3000"})
            if r.returncode:
                return {"failed": r.stderr[-800:]}
            return json.loads(r.stdout.splitlines()[-1])
        for k in trees:
            res[k] = {"build": inside(k, "build")}
            res[k].update({"check": inside(k, "check"), "times": []} if res[k]["build"].get("builds") else {})
        up = [k for k in trees if "check" in res[k]]
        for _ in range(ROUNDS):
            for k in random.sample(up, len(up)):
                res[k]["times"].append(inside(k, "time"))
    old = res["original"]
    for k in up:
        r = res[k]
        if any("failed" in x for x in (r["check"], *r["times"])):
            r["wrong"] = ["it does not run"]
            continue
        r["seconds"] = {c: statistics.median(t["cases"][c] for t in r["times"]) for c in r["times"][0]["cases"]}
        cases = r["seconds"] if name == "gron" else r["check"]["cases"]
        r["mean"] = statistics.fmean(cases.values())
        r.update(gain(name, old["seconds"] if name == "gron" else old["check"]["cases"], cases))
        r["slower"] = sum(r["seconds"].values()) / sum(old["seconds"].values())
        wrong = [f"{x}: other output" for x, v in r["check"].get("same", {}).items() if v != old["check"]["same"][x]]
        wrong += [f"does not come back: {x}" for x in r["check"].get("bad", [])]
        if r["check"].get("lost", 0) > old["check"].get("lost", 0):
            wrong.append(f"loses text in {r['check']['lost']} of {r['check']['tried']}, the original in {old['check']['lost']}")
        if name != "gron" and r["slower"] > 2:
            wrong.append(f"takes {r['slower']:.1f} times as long")
        if name == "heatshrink" and r["check"]["heap"] + r["check"]["static"] > old["check"]["heap"] + old["check"]["static"] + 256:
            wrong.append(f"needs {r['check']['heap'] + r['check']['static']} bytes, the original {old['check']['heap'] + old['check']['static']}")
        if name == "pysbd":
            wrong += [f"test fails: {t}" for t in old["build"]["passed"] if t not in r["build"]["passed"]]
        elif not r["build"]["tests"]:
            wrong.append("its tests fail")
        r["wrong"] = wrong
    pathlib.Path(out).write_text(json.dumps(res, indent=1) + "\n")
    print(f"{'':28} {'mean':>9} {'gain':>8}  95 %                time  wrong")
    for k, r in res.items():
        if "gain" in r:
            print(f"{k:28} {r['mean']:9.4f} {100 * r['gain']:+7.2f}%  {100 * r['from']:+7.2f} to {100 * r['to']:+7.2f}  {r['slower']:5.2f}  {len(r['wrong'])} {'; '.join(r['wrong'][:3])}")
        else:
            print(f"{k:28} {r.get('wrong') or r['build']}")


main(*sys.argv[1:])
