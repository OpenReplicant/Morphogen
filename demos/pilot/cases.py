"""The cases of the pilot. `files OUT` picks files in the Go image for the compressor; `draw FOLDER` deals all cases out, by a fixed seed, into
FOLDER/cases/NAME/visible (both sides get them) and FOLDER/cases/NAME/hidden (nobody does)."""

import json
import os
import pathlib
import random
import re
import shutil
import sys

SEED = 20261224


def files(out):
    """36 files of 2 to 200 kB: two of an extension and at most two of a folder, so that no kind makes up all of it."""
    found = {}
    for top in ("/usr/local/go", "/usr/lib", "/usr/share", "/usr/bin", "/etc"):
        for d, _, names in os.walk(top):
            for n in names:
                f = pathlib.Path(d, n)
                if not f.is_symlink() and f.is_file() and 2000 <= f.stat().st_size <= 200_000:
                    found.setdefault(f.suffix if len(f.suffix) < 7 else "", []).append(str(f))
    rng = random.Random(SEED)
    kinds = sorted(k for k, v in found.items() if len(v) >= 4)
    rng.shuffle(kinds)
    picked, folders = [], {}
    for k in kinds:
        two = [f for f in rng.sample(sorted(found[k]), len(found[k])) if folders.get(os.path.dirname(f), 0) < 2][:2]
        if len(two) == 2 and len(picked) < 36:
            picked += two
            for f in two:
                folders[os.path.dirname(f)] = folders.get(os.path.dirname(f), 0) + 1
    for i, f in enumerate(picked):
        shutil.copyfile(f, f"{out}/{i:02d}{pathlib.Path(f).suffix or '.bin'}")
    pathlib.Path(out, "list").write_text("\n".join(picked) + "\n")


def paragraphs(conllu):
    """Per document its paragraphs, each the list of its sentences with the space after each as it was."""
    docs, sent, glue = {}, None, " "
    for line in conllu.read_text().splitlines():
        if m := re.match(r"# newdoc id = (.*)", line):
            docs[m[1]] = pars = []
        elif line.startswith("# newpar"):
            pars.append([])
        elif m := re.match(r"# text = (.*)", line):
            if not pars:
                pars.append([])
            pars[-1].append([m[1], " "])
        elif re.match(r"\d+(-\d+)?\t", line) and "SpaceAfter=No" in line.split("\t")[9]:
            last = pars[-1][-1]
            last[1] = "" if last[0].endswith(line.split("\t")[1]) else " "
        elif re.match(r"\d+\t", line):
            pars[-1][-1][1] = " "
    return docs


def ewt(src, out, groups):
    docs = paragraphs(src)
    genres = {}
    for d, pars in docs.items():
        genres.setdefault(d.split("-")[0], []).extend(p for p in pars if p)
    total = sum(len(v) for v in genres.values())
    for g, pars in sorted(genres.items()):
        n = max(1, round(groups * len(pars) / total))
        for i in range(n):
            mine = pars[len(pars) * i // n:len(pars) * (i + 1) // n]
            rows = [{"text": "".join(t + (s if j < len(p) - 1 else "") for j, (t, s) in enumerate(p)), "sentences": [t for t, _ in p]} for p in mine]
            (out / f"{g}-{i + 1:02d}.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False) + "\n")


def draw(top):
    top = pathlib.Path(top)
    if (top / "cases").exists():
        shutil.rmtree(top / "cases")
    rng = random.Random(SEED)
    for name, src, visible in (("gron", "json", 8), ("heatshrink", "files", 12)):
        all_ = sorted(f for f in (top / "data" / src).iterdir() if f.name != "list")
        seen = set(rng.sample(all_, visible))
        for f in all_:
            d = top / "cases" / name / ("visible" if f in seen else "hidden")
            d.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, d / f.name)
    for part, split, groups in (("visible", "dev", 20), ("hidden", "test", 40)):
        d = top / "cases/pysbd" / part
        d.mkdir(parents=True)
        ewt(top / f"data/ewt/{split}.conllu", d, groups)
    for d in sorted(top.glob("cases/*/*")):
        print(d.relative_to(top), len(list(d.iterdir())), "cases,", sum(f.stat().st_size for f in d.iterdir()) // 1000, "kB")


{"files": files, "draw": draw}[sys.argv[1]](sys.argv[2])
