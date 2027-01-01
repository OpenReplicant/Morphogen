"""Many ideas for one part, narrowed by the part's own practice before a trial is spent on any: weak ones are stopped early, and the good
ones are put together, one at a time, each kept only if it adds something.

    morphogen questions practice ROOT PART IDEAS.json [--at-once 2] [--offer OFFER.json]

IDEAS.json is an offer as `questions propose` takes it: {"part": PART, "answers": [{"name", "says", "p", "because", "by", "patch"}]}, as many as
there are: other settings, a feature, a step done in another way. The part's trial (questions/trials/PART.yaml) names the `practice`, a command that
takes `now` or a patch, on cases that the trial does not count, and may name its `shares`:

    practice: RECALL_SET=practice sh questions/trials/recall.sh
    shares: [0.3, 1]        # the command takes this share of its cases, always the same first ones, from the environment: MORPHOGEN_SHARE

1. All ideas are tried on the smallest share, beside what is there now. The better half goes on to the next one, up to all cases. What must not
   get worse (`keeps`) counts on all cases only: in the first real use a share of 20 questions threw out an idea that was within its limit on 50.
2. What was better there on its own is put together: the best one first, then the next best on top of it, and so on. Each stays only
   if the whole gets better by more than two runs of one thing differ and in more cases than chance would bring (`across`), and what must not get worse is
   still within its limit.
3. What comes out is an offer again, with two answers at most: all that stayed, and the best one alone. If the gain does not show across the cases, there is none.

**It decides nothing.** The best of many looks better than it is, so the numbers here only choose what is worth a trial; the trial has other cases, and
its rule is fixed before it runs. All that was tried is kept in ROOT/questions/practice/PART/TIME/, also what failed, and `maintain` tells it to its authors.

Who has the ideas does not matter: a person, a paper, an agent that is asked for twenty. `maintain` does all of this by itself with `ideas: 6`. An idea may change several
parts at once where the trial says so (`parts: [OTHER, ...]`): what is measured stays one thing, however much is changed to get there.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from statistics import fmean

import yaml

from .constrained import across
from .project import ProjectError
from .questions import NAME, QuestionError, Questions, _keys, _once, _part, _patched, _trial, _within, now
from .research import Loader
from .sandbox import Sandbox


def _both(base: Path, ours: Path, theirs: Path) -> str | None:
    """Three versions of one file joined. Where both only add lines at one place, ours come first; None when both change what was there."""
    r = subprocess.run(["git", "merge-file", "-p", "--diff3", "--marker-size=40", str(ours), str(base), str(theirs)], capture_output=True)
    out, at = [], None
    for line in r.stdout.decode().splitlines(keepends=True):
        if line.startswith("<" * 40):
            at = "ours"
        elif at and line.startswith("|" * 40):
            at = "base"
        elif at and line.startswith("=" * 40):
            at = "theirs"
        elif at and line.startswith(">" * 40):
            at = None
        elif at == "base":
            return None
        else:
            out.append(line)
    return "".join(out) if r.returncode < 128 else None


def together(root: Path, patches: list[str]) -> str | None:
    """One patch that does what these do, one after the other; None when two of them change the same lines. Lines beside each other are not the same
    lines, and where two only add at one place, the earlier one's come first. Whether they go together in what they do, the practice shows."""
    with tempfile.TemporaryDirectory() as tmp:
        base, ours = Path(tmp, "base"), Path(tmp, "ours")

        def git(*args, data=b"", at=ours):
            return subprocess.run(["git", "-c", "user.name=x", "-c", "user.email=x", "-c", "core.autocrlf=false", *args], cwd=at, input=data, capture_output=True,
                                  env={**os.environ, "GIT_CEILING_DIRECTORIES": tmp})

        def files(p):
            r = git("apply", "--numstat", "-z", "-", data=p.encode())
            return {os.fsdecode(x.split(b"\t", 2)[2]) for x in r.stdout.split(b"\0") if x.count(b"\t") >= 2}
        for d in (base, ours):
            d.mkdir()
        for d in (base, ours):
            for rel in {f for p in patches for f in files(p) if (root / f).is_file()}:
                (d / rel).parent.mkdir(parents=True, exist_ok=True)
                (d / rel).write_bytes((root / rel).read_bytes())
        git("init", "-q")
        git("add", "-A", "-f")
        git("commit", "-q", "--allow-empty", "-m", "x")
        for i, p in enumerate(patches):
            takes_out = all(any(line.startswith("-") for line in hunk.splitlines()[1:]) for hunk in p.split("\n@@ ")[1:])
            if any(git("apply", *how, "-", data=p.encode()).returncode == 0 for how in ([], ["-C1"], *([["-C0"]] if takes_out else []))):
                continue
            theirs = Path(tmp, f"theirs{i}")
            shutil.copytree(base, theirs)
            if git("apply", "-", data=p.encode(), at=theirs).returncode:
                return None
            for rel in files(p):
                if not all((d / rel).is_file() for d in (base, ours, theirs)) or (new := _both(base / rel, ours / rel, theirs / rel)) is None:
                    return None
                (ours / rel).write_bytes(new.encode())
        git("add", "-A", "-f")
        return git("diff", "--cached", "--no-color", "--no-ext-diff").stdout.decode()


def before(parts, *folders: Path) -> list[dict]:
    """What earlier practice came to for these parts, in the words that `maintain` gives an author."""
    there = [json.loads(f.read_text()) for d in folders for f in d.rglob("tried.json")]
    return [{"practice": d["at"], "says": t["says"], "gains": t["gains"], "result": t.get("out") or ("was offered" if d["offered"] else "a little better, but not across the cases")}
            for d in sorted(there, key=lambda d: d["at"]) if d["part"] in parts for t in d["tried"].values()]


def _shows(gains: list[float]) -> bool:
    """Whether a gain shows across the cases; a practice that gives one number cannot tell."""
    return len(gains) < 2 or across(gains)


def _command(cmd: str, share: float, what: str) -> str:
    return f"export MORPHOGEN_SHARE={share:g}; {cmd} {what}"


def practice(q: Questions, part: str, offer: dict, say=lambda *_: None, sandbox: Sandbox | None = None, at_once: int = 1, folder: Path | None = None) -> dict:
    """The offer that is left, and all that was tried: {"offer": {...}, "tried": {...}, "kept_in": PATH}. `folder`: where in the project to keep it."""
    try:
        project, ref = _part(q, part)
    except ProjectError as e:
        raise QuestionError(str(e)) from None
    if not ref:
        raise QuestionError(f"{part!r} is not a part that the map lets change")
    short = ref.rsplit("/", 1)[-1]
    f = q.dir / "trials" / f"{short}.yaml"
    if not NAME.fullmatch(short) or not f.is_file():
        raise QuestionError(f"{f}: no trial for this part")
    t = _trial(q, f, ref)
    own = yaml.load(f.read_text(), Loader)
    cmd, shares = own.get("practice"), own.get("shares") or [1]
    if not isinstance(cmd, str):
        raise QuestionError(f"{f}: it names no `practice`, so there is nothing to try ideas on but the trial itself")
    if not all(isinstance(s, (int, float)) and 0 < s <= 1 for s in shares) or sorted(set(shares)) != shares or shares[-1] != 1:
        raise QuestionError(f"{f}: `shares` go up to 1, as [0.3, 1]")
    ideas = offer.get("answers") or []
    if not ideas or len({a.get("name") for a in ideas}) != len(ideas):
        raise QuestionError("no ideas, or two of one name")
    _within(q, project, ref)        # a mistake there is of the trial's file, not of each idea
    tried, good = {}, {}
    for a in ideas:
        name = str(a.get("name"))
        if not NAME.fullmatch(name) or name in ("now", "again", "together"):
            raise QuestionError(f"{name!r}: not a name for an idea")
        tried[name] = {"says": a.get("says"), "by": a.get("by"), "gains": {}}
        try:        # one that is refused does not stop the others: they may be from different authors
            if not isinstance(a.get("patch"), str):
                raise QuestionError("no patch")
            _patched(q, project, ref, a["patch"])
            good[name] = a
        except QuestionError as e:
            tried[name]["out"] = f"refused: {e}"
            say(f"{name}: refused: {e}")
    at = now()
    d, n = folder or q.dir / "practice" / short / at.replace(":", ""), 1
    while d.exists():       # two within one second
        d, n = d.with_name(f"{d.name.split('_')[0]}_{n}"), n + 1
    d.mkdir(parents=True)
    sign, keep = 1 if t["better"] == "higher" else -1, t.get("keeps")

    def put(name: str, patch: str) -> str:
        (d / f"{name}.patch").write_bytes(patch.encode())
        return (d / f"{name}.patch").relative_to(q.root).as_posix()

    with sandbox.open(q.root) if sandbox else nullcontext() as box, ThreadPoolExecutor(max(1, at_once)) as pool:
        def measured(what: dict[str, str | None], share: float) -> dict[str, dict]:
            jobs = {n: pool.submit(_once, _command(cmd, share, rel or "now"), q.root, t.get("timeout_s", 600), _keys(t), box, rel) for n, rel in what.items()}
            return {n: j.result() for n, j in jobs.items()}

        def gains(new: dict, old: dict) -> list[float]:
            return [sign * (new["cases"][c] - old["cases"][c]) for c in old["cases"]]

        def wrong(new: dict, base: dict, share: float = 1) -> str:
            """Why it is out whatever it gained."""
            if "failed" in new:
                return f"failed: {new['failed']}"
            if set(new["cases"]) != set(base["cases"]):
                return "other cases than what is there now"
            if keep and share == 1 and (lost := (1 if keep["better"] == "higher" else -1) * (fmean(base["keeps"].values()) - fmean(new["keeps"].values()))) > keep.get("at_most_loss", 0):
                return f"{keep['measure']}: {lost:.4g} worse"
            return ""

        rel = {n: put(n, a["patch"]) for n, a in good.items()}
        left, got, base, apart = list(good), {}, {}, 0.0
        for share in shares:
            got = measured({"now": None, **({"again": None} if share == 1 else {}), **{n: rel[n] for n in left}}, share)
            base = got.pop("now")
            if "failed" in base:
                raise QuestionError(f"the practice does not work on what is there now: {base['failed']}" + (f"\n{base['said']}" if base.get("said") else ""))
            if share == 1:
                if "failed" in (again := got.pop("again")) or set(again["cases"]) != set(base["cases"]):
                    raise QuestionError("two runs of what is there now do not give the same cases")
                apart = abs(fmean(again["cases"].values()) - fmean(base["cases"].values()))
            for n in list(left):
                if why := wrong(got[n], base, share):
                    tried[n]["out"] = why
                    left.remove(n)
                else:
                    tried[n]["gains"][f"{share:g}"] = round(fmean(gains(got[n], base)), 6)
            left.sort(key=lambda n: (-tried[n]["gains"][f"{share:g}"], -float(good[n].get("p") or 0)))
            say(f"{share:g} of the cases ({len(base['cases'])}), {fmean(base['cases'].values()):.4g} now: " + ", ".join(f"{n} {tried[n]['gains'][f'{share:g}']:+.4g}" for n in left))
            if share < 1:
                for n in left[math.ceil(len(left) / 2):]:
                    tried[n]["out"] = f"stopped at {share:g} of the cases"
                left = left[:math.ceil(len(left) / 2)]
        for n in [n for n in left if tried[n]["gains"]["1"] <= apart]:
            tried[n]["out"] = "no better than what is there now"
            left.remove(n)

        stack, patch, best = left[:1], good[left[0]]["patch"] if left else "", got[left[0]] if left else base
        for n in left[1:]:
            both = together(q.root, [good[m]["patch"] for m in [*stack, n]])
            try:
                if both is None:
                    raise QuestionError("changes the same lines as " + " or ".join(stack))
                _patched(q, project, ref, both)
                new = measured({n: put("-".join(["with", hashlib.sha256(both.encode()).hexdigest()[:8]]), both)}, 1)[n]
                if why := wrong(new, base):
                    raise QuestionError(why)
                if (more := fmean(gains(new, best))) <= apart or not _shows(gains(new, best)):
                    raise QuestionError(f"{more:+.4g} on top of the others" + (", which may be chance" if more > apart else ""))
                stack, patch, best = [*stack, n], both, new
                tried[n]["on_top"] = round(more, 6)
                say(f"{n} on top: {more:+.4g}")
            except QuestionError as e:
                tried[n]["out"] = f"good alone, not kept: {e}"
                say(f"{n}: {tried[n]['out']}")

    answers, how = [], f"{fmean(base['cases'].values()):.4g} became {fmean(best['cases'].values()):.4g} in practice, on {len(base['cases'])} cases"
    if stack and _shows(gains(best, base)):
        if len(stack) > 1:
            answers.append({"name": "together", "says": " And: ".join(str(good[n]["says"]) for n in stack), "p": good[stack[0]]["p"], "by": good[stack[0]]["by"],
                            "because": f"{', '.join(stack)}, each better alone and each adding to the others: {how}", "patch": patch})
        if _shows(gains(got[stack[0]], base)):
            answers.append({k: good[stack[0]][k] for k in ("name", "says", "p", "because", "by", "patch")})
    elif stack:
        say(f"nothing to offer: {how}, but that does not show across the cases")
    out = {"part": short, "at": at, "practice": cmd, "now": round(fmean(base["cases"].values()), 6), "together": stack, "becomes": round(fmean(best["cases"].values()), 6),
           "tried": tried, "offered": [a["name"] for a in answers]}
    (d / "tried.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    return {**out, "offer": {"part": part, "answers": answers}, "kept_in": d.relative_to(q.root).as_posix()}
