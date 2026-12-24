"""The research loop's questions (docs/research-loop.md, "Questions first"): what is broken or unclear here becomes a
question, each answer that could be right gets a prediction, a trial says beforehand what would settle it, and what came
out is kept, also when the answer was wrong or nothing was settled. No step here calls a model.

    python -I -m morphogen.questions ask      ROOT ITEM.json...        # a question from each work item (a KPI's breach)
    python -I -m morphogen.questions next     ROOT                     # what to try now, in order
    python -I -m morphogen.questions show     ROOT NAME                # the question and where it stands, in JSON
    python -I -m morphogen.questions try      ROOT PART                # does the part's trial work, on what is there now
    python -I -m morphogen.questions propose  ROOT NAME OFFER.json     # changes to try, as patches within what the map lets change
    python -I -m morphogen.questions register ROOT NAME                # from here on the trial and its predictions are fixed
    python -I -m morphogen.questions run      ROOT NAME                # carry out the trial's commands, keep all they gave
    python -I -m morphogen.questions answer   ROOT NAME [--result F]   # what the trial's own rule makes of the runs
    python -I -m morphogen.questions scores   ROOT                     # how good the predictions were
    python -I -m morphogen.questions check    ROOT

A question is a file, ROOT/questions/NAME.yaml (schemas/question.v1.json); its runs are in ROOT/questions/runs/NAME/.
The judgement in between, which answers are worth a trial and what the trial is, is that of whoever asks: a person, or an
agent with the `research-loop` skill.

`run` executes the commands a question names, in ROOT, as the user who calls it. Read them first, as any script: they are
for commands of this project, never for code or a command out of a paper. What `answer` says is evidence, not a verdict:
nothing is merged on it, and the judge does not read it.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

from .files import shipped
from .project import Project, ProjectError
from .research import Loader, dump_yaml

SCHEMA = shipped("schemas/question.v1.json")
NAME = re.compile(r"^[a-z0-9]+([-_.][a-z0-9]+)*$")
KINDS = ("fix", "explain", "improve")      # the order they are tried in: what is broken before what could be better
FIXED = ("question", "kind", "worth", "answers", "trial")          # what `register` fixes
FEWEST = 5                                 # with fewer pairs than this an interval means nothing
DRAWS = 4000


class QuestionError(ValueError):
    pass


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def schema_errors(doc: dict) -> list[str]:
    from jsonschema import Draft202012Validator   # mcp's dependency, pinned in uv.lock
    v = Draft202012Validator(json.loads(SCHEMA.read_text()))
    return [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
            for e in sorted(v.iter_errors(doc), key=lambda x: list(map(str, x.absolute_path)))]


def fingerprint(spec: dict) -> str:
    fixed = {k: spec.get(k) for k in FIXED}
    return hashlib.sha256(json.dumps(fixed, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Questions:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / "questions"
        if not self.root.is_dir():
            raise QuestionError(f"{self.root}: no such folder")

    def path(self, name: str) -> Path:
        if not NAME.match(name):
            raise QuestionError(f"{name}: a name has lowercase letters, digits and - _ . between them")
        return self.dir / f"{name}.yaml"

    def read(self, name: str) -> dict:
        f = self.path(name)
        if not f.exists():
            raise QuestionError(f"{f}: no such question")
        doc = yaml.load(f.read_text(), Loader)
        errs = schema_errors(doc)
        if doc and not errs and doc["metadata"]["name"] != name:
            errs = [f"metadata/name: {doc['metadata']['name']} is not the file's name"]
        if errs:
            raise QuestionError(f"{f}: " + "; ".join(errs))
        return doc

    def write(self, doc: dict) -> None:
        errs = schema_errors(doc)
        if errs:
            raise QuestionError(f"{doc.get('metadata', {}).get('name')}: " + "; ".join(errs))
        self.dir.mkdir(exist_ok=True)
        self.path(doc["metadata"]["name"]).write_text(dump_yaml(doc))

    def names(self) -> list[str]:
        return sorted(f.stem for f in self.dir.glob("*.yaml"))

    def runs(self, name: str) -> list[Path]:
        return sorted((self.dir / "runs" / name).glob("*.json"))


# ------------------------------------------------------------------ ask

def named(item: dict) -> str:
    """The question a breach asks: the KPI's name and the day it began."""
    return re.sub(r"[^a-z0-9]+", "-", f"{item['kpi']['name']}-{str(item['began'])[:10]}".lower()).strip("-")


def ask(q: Questions, item: dict, at: str | None = None) -> str | None:
    """A question from a work item that Morphogen's system layer writes when a KPI is breached (system/README.md). The same
    breach asks once: None when it is there."""
    if item.get("kind") != "kpi.breach":
        raise QuestionError(f"a work item of kind {item.get('kind')!r} is not one this reads (kpi.breach)")
    kpi, seen = item["kpi"], item["observed"]
    began = str(item["began"])
    name = named(item)
    if q.path(name).exists():
        return None
    limit = kpi["threshold"]
    over = f"{seen['value']} where {json.dumps(limit)} counts as a breach, over {seen['events']} events"
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question",
             "metadata": {"name": name},
             "spec": {"question": f"Why is {kpi['name']} beyond its limit, and what puts it right?", "kind": "fix",
                      "asked": {"at": at or now(), "because": f"kpi.breach since {began}: {over}",
                                "evidence": {k: item["evidence"][k] for k in ("ledger", "from", "to")
                                             if item["evidence"].get(k)}}}})
    return name


def ask_person(q: Questions, text: str, because: str | None = None, kind: str = "improve", at: str | None = None) -> str | None:
    """A question that a person asks, in their words, named after them. None when it was asked before."""
    text = " ".join(text.split())
    name = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(name) > 50:
        name = name[:51].rsplit("-", 1)[0][:50]
    if not name:
        raise QuestionError("a question has words")
    if q.path(name).exists():
        return None
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": name},
             "spec": {"question": text, "kind": kind, "asked": {"at": at or now(), "because": because or "a person asked"}}})
    return name


# ------------------------------------------------------------------ next

def state(spec: dict) -> str:
    if spec.get("result"):
        return "answered"
    if spec.get("registered"):
        return "registered"
    return "ready" if spec.get("trial") and any(tried(spec)) else "open"


def tried(spec: dict) -> list[dict]:
    """The answers that the trial tries."""
    names = (spec.get("trial") or {}).get("tries") or {}
    return [a for a in spec.get("answers") or [] if a["name"] in names]


def rank(q: Questions) -> list[dict]:
    """What to try, in order. A trial that is under way first; then what is broken, what is not understood, what could be
    better; within these by what an answer is worth, times the chance that one of those tried is right, over the trial's
    hours. What has no trial or no worth comes after, since that is the next thing to find out."""
    rows = []
    for name in q.names():
        s = q.read(name)["spec"]
        st = state(s)
        if st == "answered":
            continue
        worth, cost = (s.get("worth") or {}).get("hours_a_month"), (s.get("trial") or {}).get("cost_hours")
        p = 1 - math.prod(1 - a["p"] for a in tried(s)) if tried(s) else None
        score = round(worth * p / cost, 3) if worth is not None and p is not None and cost else None
        missing = [n for n, v in (("answers", s.get("answers")), ("trial", s.get("trial")), ("worth", s.get("worth")))
                   if not v]
        rows.append({"name": name, "kind": s["kind"], "state": st, "score": score, "worth": worth, "p": p, "cost": cost,
                     "missing": missing, "question": s["question"]})
    rows.sort(key=lambda r: (r["state"] != "registered", KINDS.index(r["kind"]), r["score"] is None, -(r["score"] or 0),
                             r["name"]))
    return rows


# ------------------------------------------------------------------ show, propose

def show(q: Questions, name: str) -> dict:
    """For a program that carries a question on: what the file says, where it stands, and its runs."""
    s = q.read(name)["spec"]
    return {"name": name, "state": state(s), "runs": [str(f.relative_to(q.root)) for f in q.runs(name)], **s}


def _patched(q: Questions, project: Project, part: str, patch: str) -> list[str]:
    """The files a patch changes, when it does so within what the map lets change in `part`. It may only edit files that are there."""
    if re.search(r"^(new file|deleted file|old mode|new mode|rename|copy|similarity|GIT binary|Binary files)\b", patch, re.M):
        raise QuestionError("a change only edits the text of files that are there")
    r = subprocess.run(["git", "apply", "--numstat", "-z", "-"], input=patch, capture_output=True, text=True, cwd=q.root)
    files = sorted({x.split("\t", 2)[2] for x in r.stdout.split("\0") if x.count("\t") >= 2})
    if r.returncode or not files:
        raise QuestionError(f"not a patch: {r.stderr.strip()[-300:]}")
    with tempfile.TemporaryDirectory() as tmp:      # a patch is tried on copies, away from any repository
        trees = [Path(tmp) / x for x in ("base", "with")]
        for rel in files:
            f = (q.root / rel).resolve()
            if not f.is_relative_to(q.root.resolve()) or not f.is_file() or (q.root / rel).is_symlink():
                raise QuestionError(f"{rel}: no such file here")
            for t in trees:
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_bytes(f.read_bytes())
        r = subprocess.run(["git", "apply", "-"], input=patch, capture_output=True, text=True, cwd=trees[1],
                           env={"PATH": os.environ.get("PATH", ""), "GIT_CEILING_DIRECTORIES": tmp})
        if r.returncode:
            raise QuestionError(f"the patch does not apply: {r.stderr.strip()[-300:]}")
        if wrong := project.check_changes([part], files, *trees):
            raise QuestionError("; ".join(wrong))
    return files


def propose(q: Questions, name: str, offer: dict) -> list[str]:
    """Answers that are changes to one part of the map, each a patch: {"part": NAME, "answers": [{"name", "says", "p", "because",
    "by", "patch"}]}, and "worth" when the question has none. The trial is the part's own, `questions/trials/PART.yaml`: as a question's
    trial, with `run`, a command that takes `now` or the patch to try, in place of `now` and `tries`. So whoever has the idea says neither how it is
    measured nor when it holds."""
    doc = q.read(name)
    s = doc["spec"]
    if s.get("registered") or s.get("answers") or s.get("trial"):
        raise QuestionError(f"{name}: it has its answers")
    try:
        project = Project.load(q.root)
        part = project.resolve(str(offer.get("part"))) if project else None
    except ProjectError as e:
        raise QuestionError(str(e)) from None
    if not part or part not in project.doc.cells:
        raise QuestionError(f"{offer.get('part')!r} is not a part that the map lets change")
    short = part.rsplit("/", 1)[-1]
    f = q.dir / "trials" / f"{short}.yaml"
    if not NAME.match(short) or not f.is_file():
        raise QuestionError(f"{f}: no trial for this part")
    trial = yaml.load(f.read_text(), Loader)
    cmd = trial.pop("run")
    answers = [dict(a) for a in offer.get("answers") or []]
    if not answers or len({a.get("name") for a in answers}) != len(answers):
        raise QuestionError("no answers, or two of one name")
    patches = {}
    for a in answers:
        if not NAME.match(str(a.get("name"))) or a["name"] in ("now", "again"):
            raise QuestionError(f"{a.get('name')!r}: not a name for an answer")
        patch = a.pop("patch", None)
        if not isinstance(patch, str):
            raise QuestionError(f"{a['name']}: no patch")
        try:
            _patched(q, project, part, patch)
        except QuestionError as e:
            raise QuestionError(f"{a['name']}: {e}") from None
        rel = f"questions/changes/{name}/{a['name']}.patch"
        patches[rel] = patch
        a["change"] = {"file": rel, "sha256": hashlib.sha256(patch.encode()).hexdigest()}
    s.setdefault("of", part if ":" in part else f"component:default/{part}")
    if offer.get("worth"):
        s.setdefault("worth", offer["worth"])
    s["answers"] = answers
    s["trial"] = {**trial, "now": f"{cmd} now", "tries": {a["name"]: f"{cmd} {a['change']['file']}" for a in answers}}
    if errs := schema_errors(doc):
        raise QuestionError(f"{name}: " + "; ".join(errs))
    for rel, patch in patches.items():
        (q.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (q.root / rel).write_bytes(patch.encode())
    q.write(doc)
    return list(patches)


def try_trial(q: Questions, part: str) -> dict:
    """Runs a part's trial once on what is there now, before a question or an author is spent on it: its cases, and what the numbers are."""
    f = q.dir / "trials" / f"{part}.yaml"
    if not NAME.match(part) or not f.is_file():
        raise QuestionError(f"{f}: no trial for this part")
    t = yaml.load(f.read_text(), Loader)
    if not isinstance(t, dict) or not isinstance(t.get("run"), str):
        raise QuestionError(f"{f}: it names no command (`run`)")
    cmd = t.pop("run")
    trial = {**t, "now": f"{cmd} now", "tries": {"a": cmd}}
    if errs := schema_errors({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": "a"},
                              "spec": {"question": "a", "kind": "improve", "asked": {"at": "a", "because": "a"}, "trial": trial}}):
        raise QuestionError(f"{f}: " + "; ".join(errs))
    got = _once(trial["now"], q.root, t.get("timeout_s", 600), "keeps" in t)
    if "failed" in got:
        raise QuestionError(f"{cmd} now: {got['failed']}")
    return {**got, "measure": t["measure"], "better": t["better"]}


# ------------------------------------------------------------------ register, run

def register(q: Questions, name: str, at: str | None = None) -> str:
    """From here on the question, its answers with their predictions, and the trial are fixed: `run` and `answer` refuse a
    file in which they are changed."""
    doc = q.read(name)
    s = doc["spec"]
    if s.get("registered"):
        raise QuestionError(f"{name}: registered at {s['registered']['at']}; what is to be changed is a new question")
    if q.runs(name):
        raise QuestionError(f"{name}: there are runs, and a prediction is made before them")
    t = s.get("trial")
    if not t:
        raise QuestionError(f"{name}: no trial")
    known = {a["name"] for a in s.get("answers") or []}
    if len(known) != len(s.get("answers") or []):
        raise QuestionError(f"{name}: two answers have one name")
    if set(t["tries"]) - known:
        raise QuestionError(f"{name}: the trial tries what is not among the answers: {sorted(set(t['tries']) - known)}")
    s["registered"] = {"at": at or now(), "sha256": fingerprint(s)}
    q.write(doc)
    return s["registered"]["sha256"]


def _registered(q: Questions, name: str) -> dict:
    s = q.read(name)["spec"]
    if not s.get("registered"):
        raise QuestionError(f"{name}: register it first, so that what would settle it is said before it is seen")
    if fingerprint(s) != s["registered"]["sha256"]:
        raise QuestionError(f"{name}: changed since it was registered at {s['registered']['at']}")
    for a in s.get("answers") or []:
        if c := a.get("change"):
            f = q.root / c["file"]
            if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != c["sha256"]:
                raise QuestionError(f"{name}: {c['file']} is not the change that was registered")
    return s


def _cases(out: str, keeps: bool = False) -> dict[str, dict[str, float]]:
    """The last line that is JSON: {"cases": {"ID": number, ...}}, and "keeps" beside it, of the same cases, when the trial has that."""
    def numbers(c):
        return isinstance(c, dict) and c and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                                                 for v in c.values())
    for line in reversed(out.strip().splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        got = [d.get(k) for k in (("cases", "keeps") if keeps else ("cases",))] if isinstance(d, dict) else [None]
        if all(map(numbers, got)) and all(set(c) == set(got[0]) for c in got):
            return {k: {str(i): float(v) for i, v in c.items()} for k, c in zip(("cases", "keeps"), got)}
        break
    raise QuestionError('the last line of JSON is not {"cases": {"ID": number, ...}'
                        + (', "keeps": the same}' if keeps else "}"))


def _once(cmd: str, cwd: Path, timeout: int, keeps: bool = False) -> dict:
    t0 = time.monotonic()
    try:
        r = subprocess.run(["sh", "-c", cmd], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           timeout=timeout)
        out = {"seconds": round(time.monotonic() - t0, 3)}
        if r.returncode:
            return {**out, "failed": f"exit {r.returncode}: {r.stderr.strip()[-400:]}"}
        try:
            return {**out, **_cases(r.stdout, keeps)}
        except QuestionError as e:
            return {**out, "failed": str(e)}
    except subprocess.TimeoutExpired:
        return {"seconds": round(time.monotonic() - t0, 3), "failed": f"no end in {timeout} s"}


def run(q: Questions, name: str, say=lambda *_: None) -> Path:
    """Each round runs what is there now twice (`now`, `again`: how far two runs of one thing differ) and each answer once,
    in an order drawn anew each round, so that a machine that warms up or fills favours none. All of it is kept, after each
    command; a run that was cut off goes on from there when it is called again."""
    s = _registered(q, name)
    d = q.dir / "runs" / name
    there = next(iter(q.runs(name)), None)
    kept = json.loads(there.read_text()) if there else None
    if kept and (kept.get("ended") or kept.get("registered") != s["registered"]["sha256"]):
        raise QuestionError(f"{name}: it had its run. To run until something holds would find something in the end; "
                            "ask anew, with more rounds or more cases")
    t = s["trial"]
    if not t.get("now"):
        raise QuestionError(f"{name}: the trial names no command (`now`); do it by hand and give its result to `answer`")
    arms = {"now": t["now"], "again": t["now"], **t["tries"]}
    order = random.Random(s["registered"]["sha256"])
    kept = kept or {"question": name, "registered": s["registered"]["sha256"], "began": now(), "ended": None, "rounds": []}
    d.mkdir(parents=True, exist_ok=True)
    f = there or d / f"{kept['began'].replace(':', '')}.json"

    def keep():
        new = f.with_suffix(".new")
        new.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
        new.replace(f)
    for i in range(t.get("rounds", 1)):
        names = sorted(arms)
        order.shuffle(names)
        if i == len(kept["rounds"]):
            kept["rounds"].append({"order": names, "arms": {}})
        got = kept["rounds"][i]["arms"]
        for arm in names:
            if arm in got:
                continue
            got[arm] = _once(arms[arm], q.root, t.get("timeout_s", 600), "keeps" in t)
            keep()
            say(f"round {i + 1} {arm}: {got[arm].get('failed') or str(len(got[arm]['cases'])) + ' cases'}, "
                f"{got[arm]['seconds']} s")
    kept["ended"] = now()
    keep()
    return f


# ------------------------------------------------------------------ answer

def _pairs(rounds: list[dict], a: tuple[str, ...], b: str, what: str = "cases") -> list[tuple[float, float]]:
    """Each case's mean over the rounds, in both; of the first, over all the runs named. With one case, each round is a pair."""
    seen: dict[str, tuple[list, list]] = {}
    for r in rounds:
        ca, cb = [r["arms"][x][what] for x in a], r["arms"][b][what]
        for k in cb:
            x, y = seen.setdefault(k, ([], []))
            x.append(statistics.fmean(c[k] for c in ca))
            y.append(cb[k])
    if len(seen) == 1:
        (x, y), = seen.values()
        return list(zip(x, y))
    return [(statistics.fmean(x), statistics.fmean(y)) for x, y in seen.values()]


def _gain(pairs: list[tuple[float, float]], better: str, relative: bool) -> dict:
    """How much better the second is than the first: the mean, or as a share of the first's mean, with a bootstrap 95 %
    interval over the pairs."""
    sign = -1 if better == "lower" else 1

    def of(ps):
        a, b = statistics.fmean(x for x, _ in ps), statistics.fmean(y for _, y in ps)
        d = sign * (b - a)
        return d / abs(a) if relative else d
    if relative and statistics.fmean(x for x, _ in pairs) == 0:
        raise QuestionError("what is there now measures 0, so a share of it means nothing: use `at_least`")
    rng = random.Random(0)
    draws = []
    for _ in range(DRAWS):
        ps = rng.choices(pairs, k=len(pairs))
        if not relative or statistics.fmean(x for x, _ in ps) != 0:
            draws.append(of(ps))
    draws.sort()
    return {"gain": round(of(pairs), 6), "from": round(draws[int(0.025 * len(draws))], 6),
            "to": round(draws[int(0.975 * len(draws)) - 1], 6), "pairs": len(pairs)}


def _load(f: Path, sha: str) -> list[dict]:
    d = json.loads(f.read_text())
    if d.get("registered") != sha:
        raise QuestionError(f"{f}: a run of another registration")
    if not d.get("rounds"):
        raise QuestionError(f"{f}: no rounds")
    if d.get("ended", True) is None:
        raise QuestionError(f"{f}: not at its end; call `run` again")
    return d["rounds"]


def answer(q: Questions, name: str, result: Path | None = None, at: str | None = None) -> dict:
    """By the rule that was registered: an answer `holds` when the whole interval of its gain is at least what was asked
    for, `fails` when all of it is below, and else is `undecided`. When two runs of the same thing differ by as much as was
    asked for, or one of them fails, the trial says nothing about any. When no least gain was asked for, an answer is compared with both runs of
    what is there now, and `holds` when the whole interval is above nothing and the gain is more than those two differ by. With `keeps`, an answer that loses more of that, in the mean, than was
    allowed fails, whatever it gains; the interval of the loss is told, since few cases cannot show that nothing is lost. A question is
    answered once."""
    s = _registered(q, name)
    if s.get("result"):
        raise QuestionError(f"{name}: answered at {s['result']['at']}")
    t, sha = s["trial"], s["registered"]["sha256"]
    f = result or next(iter(q.runs(name)), None)
    if not f:
        raise QuestionError(f"{name}: no run")
    rounds = _load(Path(f), sha)
    asked = t.get("holds_if") or {}
    relative = "at_least_share" in asked
    least = next(iter(asked.values()), None)
    out: dict = {"at": at or now(), "run": Path(f).name, "rounds": len(rounds), "answers": {}}

    def compare(a, b):
        both = (*a, b)
        bad = [r["arms"].get(x, {}).get("failed") or "not run" for r in rounds for x in both
               if "cases" not in r["arms"].get(x, {})]
        if bad:
            return {"failed": bad[0]}
        keys = {frozenset(r["arms"][x]["cases"]) for r in rounds for x in both}
        if len(keys) != 1:
            return {"failed": "the runs do not have the same cases"}
        g = _gain(_pairs(rounds, a, b), t["better"], relative)
        if k := t.get("keeps"):
            if any("keeps" not in r["arms"][x] for r in rounds for x in both):
                return {"failed": "a run does not say what it keeps"}
            loss = _gain(_pairs(rounds, a, b, "keeps"), "lower" if k["better"] == "higher" else "higher", False)
            g["loses"] = {n: loss["gain" if n == "mean" else n] for n in ("mean", "from", "to")}
        return g

    same = out["same"] = compare(("now",), "again")
    sound = "failed" not in same and (least is None or max(abs(same["from"]), abs(same["to"])) < least)
    if "failed" in same:
        out["unsound"] = f"what is there now could not be measured twice: {same['failed']}"
    elif not sound:
        out["unsound"] = "two runs of the same thing differ by as much as an answer had to gain"
    for a in t["tries"]:
        g = compare(("now", "again") if least is None else ("now",), a)
        if not sound:
            v = "undecided"
        elif "failed" in g:
            v = "fails"
        elif g["pairs"] < FEWEST:
            v = "undecided"
            g["why"] = f"{g['pairs']} pairs; {FEWEST} at least"
        else:
            if least is None:
                v = "holds" if g["from"] > 0 else "fails" if g["to"] <= 0 else "undecided"
                if v == "holds" and g["gain"] <= abs(same["gain"]):
                    v, g["why"] = "undecided", "two runs of the same thing differ by as much"
            else:
                v = "holds" if g["from"] >= least else "fails" if g["to"] < least else "undecided"
            if "loses" in g and g["loses"]["mean"] > t["keeps"]["at_most_loss"]:
                v, g["why"] = "fails", f"it loses {g['loses']['mean']:.3g} of {t['keeps']['measure']}"
        out["answers"][a] = {"result": v, **g}
    doc = q.read(name)
    doc["spec"]["result"] = out
    q.write(doc)
    return out


# ------------------------------------------------------------------ scores, check

def scores(q: Questions) -> dict:
    """How good the predictions were, over all answers that were tried and are not undecided: the Brier score (0 is perfect, 0.25 is
    what saying 0.5 of everything gives), and for each band how often those in it held."""
    seen = []
    for name in q.names():
        s = q.read(name)["spec"]
        found = (s.get("result") or {}).get("answers") or {}
        seen += [(a["p"], found[a["name"]]["result"] == "holds", a["by"]) for a in tried(s)
                 if found.get(a["name"], {}).get("result") in ("holds", "fails")]
    if not seen:
        return {"settled": 0}

    def of(rows):
        return {"settled": len(rows), "held": sum(h for _, h, _ in rows),
                "said": round(statistics.fmean(p for p, _, _ in rows), 3),
                "brier": round(statistics.fmean((p - h) ** 2 for p, h, _ in rows), 3)}
    bands = {}
    for lo in (0, 0.2, 0.4, 0.6, 0.8):
        rows = [r for r in seen if lo <= r[0] < lo + 0.2 or (lo == 0.8 and r[0] == 1)]
        if rows:
            bands[f"{lo:.1f}-{lo + 0.2:.1f}"] = of(rows)
    return {**of(seen), "bands": bands, "by": {b: of([r for r in seen if r[2] == b]) for b in sorted({r[2] for r in seen})}}


def check(q: Questions) -> list[str]:
    errs = []
    for name in q.names():
        try:
            s = q.read(name)["spec"]
            if s.get("registered"):
                _registered(q, name)
            elif q.runs(name) or s.get("result"):
                errs.append(f"{name}: runs or results of a question that was not registered")
            for f in q.runs(name):
                _load(f, (s.get("registered") or {}).get("sha256"))
        except (QuestionError, ValueError, yaml.YAMLError) as e:
            errs.append(str(e))
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -I -m morphogen.questions", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("ask", "next", "show", "try", "propose", "register", "run", "answer", "scores", "check"):
        s = sub.add_parser(n)
        s.add_argument("root", type=Path)
        if n == "ask":
            s.add_argument("items", type=Path, nargs="+")
        if n in ("show", "propose", "register", "run", "answer"):
            s.add_argument("name")
        if n == "try":
            s.add_argument("part")
        if n == "next":
            s.add_argument("--json", action="store_true")
        if n == "propose":
            s.add_argument("offer", type=Path)
        if n == "answer":
            s.add_argument("--result", type=Path, help="the result of a trial done by hand, in the shape `run` keeps")
    a = ap.parse_args(argv)
    try:
        q = Questions(a.root)
        if a.cmd == "ask":
            for f in a.items:
                name = ask(q, json.loads(f.read_text()))
                print(f"{f}: {'asked: ' + name if name else 'asked before'}")
        elif a.cmd == "next" and a.json:
            print(json.dumps(rank(q), ensure_ascii=False))
        elif a.cmd == "show":
            print(json.dumps(show(q, a.name), ensure_ascii=False))
        elif a.cmd == "try":
            t = try_trial(q, a.part)
            n = len(t["cases"])
            print(f"it works: {n} case{'s' * (n != 1)}, {statistics.fmean(t['cases'].values()):.4g} in the mean ({t['measure']}; {t['better']} is better), "
                  f"in {t['seconds']} s" + (f"\nbut with fewer than {FEWEST} cases no change can be shown to be better" if 1 < n < FEWEST else ""))
        elif a.cmd == "propose":
            print("\n".join(propose(q, a.name, json.loads(a.offer.read_text()))))
        elif a.cmd == "next":
            for r in rank(q):
                print(f"{r['kind']:8}{r['state']:11}{'-' if r['score'] is None else r['score']:>8}  {r['name']}: "
                      f"{r['question']}" + (f"  (missing: {', '.join(r['missing'])})" if r["missing"] else ""))
        elif a.cmd == "register":
            print(register(q, a.name))
        elif a.cmd == "run":
            print(run(q, a.name, print))
        elif a.cmd == "answer":
            print(json.dumps(answer(q, a.name, a.result), indent=1, ensure_ascii=False))
        elif a.cmd == "scores":
            print(json.dumps(scores(q), indent=1, ensure_ascii=False))
        elif a.cmd == "check":
            errs = check(q)
            for e in errs:
                print("ERROR", e)
            print("FAILED" if errs else f"{len(q.names())} questions, all checks pass")
            return 1 if errs else 0
    except (QuestionError, OSError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
