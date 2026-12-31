"""The research loop's questions (docs/research-loop.md, "Questions first"): what is broken or unclear here becomes a
question, each answer that could be right gets a prediction, a trial says beforehand what would settle it, and what came
out is kept, also when the answer was wrong or nothing was settled. No step here calls a model.

    python -I -m morphogen.questions ask      ROOT ITEM.json...        # a question from each work item (a KPI's breach)
    python -I -m morphogen.questions next     ROOT                     # what to try now, in order
    python -I -m morphogen.questions show     ROOT NAME                # the question and where it stands, in JSON
    python -I -m morphogen.questions try      ROOT PART                # does the part's trial work, on what is there now
    python -I -m morphogen.questions practice ROOT PART IDEAS.json     # many ideas, narrowed to an offer of two at most (morphogen/practice.py)
    python -I -m morphogen.questions propose  ROOT NAME OFFER.json     # changes to try, as patches within what the map lets change
    python -I -m morphogen.questions register ROOT NAME                # from here on the trial and its predictions are fixed
    python -I -m morphogen.questions run      ROOT NAME                # carry out the trial's commands, keep all they gave
    python -I -m morphogen.questions answer   ROOT NAME [--result F]   # what the trial's own rule makes of the runs
    python -I -m morphogen.questions scores   ROOT                     # how good the predictions were
    python -I -m morphogen.questions check    ROOT

A question is a file, ROOT/questions/NAME.yaml (schemas/question.v1.json); its runs are in ROOT/questions/runs/NAME/.
The judgement in between, which answers are worth a trial and what the trial is, is that of whoever asks: a person, or an
agent with the `research-loop` skill.

`try` and `run` execute the commands that a trial or a question names, in the sandbox that ROOT's morphogen.local.yaml names (`maintain:`, as sandbox.py
says). Where it names none they run in ROOT, as the user who calls this, and that is said. Read them first, as any script: they are for commands of
this project, never for code or a command out of a paper. What `answer` says is evidence, not a verdict:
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
import selectors
import signal
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import nullcontext
from pathlib import Path

import yaml

from . import security
from .files import shipped
from .parts import goals
from .project import Project, ProjectError, local_config
from .research import Loader, dump_yaml
from .sandbox import PATIENCE, Box, Sandbox, SandboxError, named as sandbox_named

SCHEMA = shipped("schemas/question.v1.json")
NAME = re.compile(r"^[a-z0-9]+([-_.][a-z0-9]+)*$")
KINDS = ("fix", "explain", "improve")      # the order they are tried in: what is broken before what could be better
FIXED = ("question", "kind", "worth", "answers", "trial")          # what `register` fixes
FEWEST = 5                                 # with fewer pairs than this an interval means nothing
DRAWS = 4000
MANY = 30                                  # with as many pairs, what is lost is judged by the end of its interval, not by its mean
LOG = 2000                                 # characters of what a command that fails wrote, told to whoever runs it, and never kept
MOST = 4 << 20                             # bytes of what a command writes, the last ones, that are looked at
T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228)      # Student's t for 95 %, by degrees of freedom from 1


class QuestionError(ValueError):
    pass


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def schema_errors(doc: dict) -> list[str]:
    from jsonschema import Draft202012Validator
    v = Draft202012Validator(json.loads(SCHEMA.read_text()))
    return [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
            for e in sorted(v.iter_errors(doc), key=lambda x: list(map(str, x.absolute_path)))]


def fingerprint(spec: dict) -> str:
    fixed = {k: spec.get(k) for k in FIXED} | {k: spec[k] for k in ("explore",) if k in spec}      # one that is older has the print it had
    return hashlib.sha256(json.dumps(fixed, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Questions:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.dir = self.root / "questions"
        if not self.root.is_dir():
            raise QuestionError(f"{self.root}: no such folder")

    def path(self, name: str) -> Path:
        if not NAME.fullmatch(name):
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

def named(item: dict, q: Questions | None = None) -> str:
    """The question a breach asks: the KPI's name and the minute it began. Until 2026-12-24 it was the day; a question in `q` that this
    breach asked then keeps that name."""
    def slug(text):
        return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    kpi, began = slug(str(item["kpi"]["name"])), str(item["began"])
    if q and (old := f"{kpi}-{slug(began[:10])}") and q.path(old).exists():
        if f"kpi.breach since {began}: " in q.read(old)["spec"]["asked"]["because"]:
            return old
    if len(kpi) > 40:       # a name has 63 characters at most, and `again` adds to it
        kpi = f"{kpi[:33].rstrip('-')}-{hashlib.sha256(kpi.encode()).hexdigest()[:6]}"
    return f"{kpi}-{slug(began[:10])}-{re.sub('[^0-9]', '', began[10:16]) or '0'}"


def _part(q: Questions, name: str) -> tuple[Project | None, str]:
    """The map, and the part of it that goes by this name, or "" when it has none that is measured or may change."""
    project = Project.load(q.root)
    part = project.resolve(name) if project else None
    return project, part if part and part in project.doc.cells else ""


def _ref(part: str) -> str:
    return part if ":" in part else f"component:default/{part}"


def _trial(q: Questions, f: Path, part: str) -> dict:
    """A part's own trial. What it does not say of `measure` and `better` is as in the part's goal. Its `practice`, a command for the author, and the
    `shares` of the cases that this can take (practice.py) are no part of a question, nor are the other `parts` that a change may touch (`_within`)."""
    t = yaml.load(f.read_text(), Loader)
    if not isinstance(t, dict) or not isinstance(t.get("run"), str):
        raise QuestionError(f"{f}: it names no command (`run`)")
    goal = goals(q.root).get(part, {})
    return {**{k: goal[k] for k in ("measure", "better") if k in goal}, **{k: v for k, v in t.items() if k not in ("practice", "shares", "parts")}}


def ask(q: Questions, item: dict, at: str | None = None) -> str | None:
    """A question from a work item that Morphogen's system layer writes when a KPI is breached (system/README.md). The same
    breach asks once: None when it is there."""
    if item.get("kind") != "kpi.breach":
        raise QuestionError(f"a work item of kind {item.get('kind')!r} is not one this reads (kpi.breach)")
    kpi, seen = item["kpi"], item["observed"]
    began = str(item["began"])
    name = named(item, q)
    if q.path(name).exists():
        return None
    limit = kpi["threshold"]
    try:
        of = _part(q, str((item.get("cell") or {}).get("name") or ""))[1]
    except ProjectError:        # a map that is not right is said by who works with it; what broke is asked all the same
        of = ""
    over = f"{seen['value']} where {json.dumps(limit)} counts as a breach, over {seen['events']} events"
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question",
             "metadata": {"name": name},
             "spec": {"question": f"Why is {kpi['name']} beyond its limit, and what puts it right?", "kind": "fix", **({"of": _ref(of)} if of else {}),
                      "asked": {"at": at or now(), "because": f"kpi.breach since {began}: {over}",
                                "evidence": {k: Path(str(v)).name if k == "ledger" else str(v)      # not where it is on this machine
                                             for k in ("ledger", "from", "to") if (v := item["evidence"].get(k))}}}})
    return name


def ask_person(q: Questions, text: str, because: str | None = None, kind: str = "improve", at: str | None = None, of: str | None = None,
               explore: list[str] | None = None) -> str | None:
    """A question that a person asks, in their words, named after them. None when it was asked before. `explore` (the schema says what it is) needs `of`."""
    text = " ".join(text.split())
    name = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if len(name) > 50:
        name = name[:51].rsplit("-", 1)[0][:50]
    if not name:
        raise QuestionError("a question has words")
    if q.path(name).exists():
        return None
    part = _part(q, of)[1] if of else ""
    if of and not part:
        raise QuestionError(f"{of!r} is not a part that the map lets change")
    if explore is not None and not part:
        raise QuestionError("to explore, say for which part")
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": name},
             "spec": {"question": text, "kind": kind, **({"of": _ref(part)} if part else {}), **({"explore": explore} if explore is not None else {}), "asked": {"at": at or now(), "because": because or "a person asked"}}})
    return name


FINDING = "security finding "      # how `asked.because` begins of a question that `morphogen security ask` wrote


def ask_finding(q: Questions, f: dict, at: str | None = None) -> tuple[str, bool]:
    """A question from a finding of security.py: its name, and whether it is new. The same finding asks once, whatever became of it."""
    part = str(f.get("of") or "").rsplit("/", 1)[-1]
    slug = re.sub(r"[^a-z0-9]+", "-", f"{f['kind']} {part}".lower()).strip("-")[:48].strip("-")
    name = f"{slug}-{hashlib.sha256(f['id'].encode()).hexdigest()[:8]}"
    if q.path(name).exists():
        return name, False
    what = f"{part or 'the system'}: {f['says']}"
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": name},
             "spec": {"question": f"{'What is true, and is it safe' if f['kind'].endswith('unknown') else 'What makes this safe'}? {what}",
                      "kind": "explain" if f["kind"].endswith("unknown") else "fix", **({"of": f["of"]} if f.get("of") else {}),
                      "asked": {"at": at or now(), "because": f"{FINDING}{f['id']}",
                                "evidence": {f"{i} {e['about']}".replace("_", " "): e["says"] for i, e in enumerate(f["evidence"], 1)}}}})
    return name, True


def for_a_person(s: dict) -> bool:
    """Whether a question came from a finding and has no trial yet. No part's own trial measures that, so no author is asked: what a person or
    `propose` offers is carried on like any other."""
    return str((s.get("asked") or {}).get("because", "")).startswith(FINDING) and not s.get("trial")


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


def rank(q: Questions, broken: list[str] | None = None) -> list[dict]:
    """What to try, in order. A trial that is under way first; then what is broken, what is not understood, what could be
    better; within these by what an answer is worth, times the chance that one of those tried is right, over the trial's
    hours. What has no trial or no worth comes after, since that is the next thing to find out. A file that cannot be read stops it,
    or is told in `broken` and passed over."""
    rows = []
    for name in q.names():
        try:
            s = q.read(name)["spec"]
        except (QuestionError, OSError, ValueError, yaml.YAMLError) as e:
            if broken is None:
                raise
            broken.append(str(e))
            continue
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


def _within(q: Questions, project: Project, part: str) -> list[str]:
    """The parts that an idea for this one may change: itself, and those that its trial names as `parts`. What is measured is one thing; what brings it
    about may lie in several places, and two changes that only help together are found nowhere else."""
    f = q.dir / "trials" / f"{part.rsplit('/', 1)[-1]}.yaml"
    more = (yaml.load(f.read_text(), Loader) or {}).get("parts") or [] if f.is_file() else []
    out = [part]
    for x in more if isinstance(more, list) else [more]:
        ref = project.resolve(str(x))
        if not ref or ref not in project.doc.cells:
            raise QuestionError(f"{f}: parts: {x!r} is not a part that the map lets change")
        out.append(ref)
    return list(dict.fromkeys(out))


def _patched(q: Questions, project: Project, part: str, patch: str, reverse: bool = False, new: bool = False) -> list[str]:
    """The files a patch changes (or `reverse`, taken out again), when it does so within what the map lets change in `part`, its ranges and
    choices too (or in the parts that its trial names beside it), changes none of what they `keep`, and brings no finding of `morphogen security`. It may only edit files that are there, unless `new`: then it may
    bring plain text files too, but none that git reads by its name. It is read as bytes, as git will: a carriage return in it is
    no new line."""
    if re.search(r"^(new file(?! mode 100(644|755)$)|deleted file|old mode|new mode|rename|copy|similarity|GIT binary|Binary files)\b", patch, re.M):
        raise QuestionError("a change only edits the text of files that are there" + (", or brings new ones" if new else ""))
    if not new and re.search(r"^new file", patch, re.M):
        raise QuestionError("a change only edits the text of files that are there")
    data, back = patch.encode(), ["-R"] if reverse else []
    r = subprocess.run(["git", "apply", *back, "--numstat", "-z", "-"], input=data, capture_output=True, cwd=q.root)
    files = sorted({os.fsdecode(x.split(b"\t", 2)[2]) for x in r.stdout.split(b"\0") if x.count(b"\t") >= 2})
    if r.returncode or not files:
        raise QuestionError(f"not a patch: {r.stderr.decode(errors='replace').strip()[-300:]}")
    parts = _within(q, project, part)
    with tempfile.TemporaryDirectory() as tmp:      # a patch is tried on copies, away from any repository
        trees = [Path(tmp) / x for x in ("base", "with")]
        for t in trees:
            t.mkdir()
        for rel in files:
            f = (q.root / rel).resolve()
            if new and not reverse and not os.path.lexists(q.root / rel):
                if not f.is_relative_to(q.root.resolve()) or any(x.lower().startswith(".git") for x in Path(rel).parts):
                    raise QuestionError(f"{rel}: not a place for a new file")
                continue
            if not f.is_relative_to(q.root.resolve()) or not f.is_file() or (q.root / rel).is_symlink():
                raise QuestionError(f"{rel}: no such file here")
            for t in trees:
                (t / rel).parent.mkdir(parents=True, exist_ok=True)
                (t / rel).write_bytes(f.read_bytes())
        r = subprocess.run(["git", "apply", *back, "-"], input=data, capture_output=True, cwd=trees[1],
                           env={"PATH": os.environ.get("PATH", ""), "GIT_CEILING_DIRECTORIES": tmp})
        if r.returncode:
            raise QuestionError(f"the patch does not apply: {r.stderr.decode(errors='replace').strip()[-300:]}")
        if gone := [rel for rel in files if not (trees[1] / rel).is_file() and not (new and reverse)]:
            raise QuestionError(f"{', '.join(gone)}: a change only edits files, and deletes none")
        files_there = [rel for rel in files if (trees[1] / rel).is_file()]        # what a change brought is gone when it is taken back
        if wrong := [f"{x}: outside what the cell may change" for x in files if not project.allows(parts, x)] or project.check_changes(parts, files_there, *trees) or _beyond(project, parts, files_there, *trees):
            raise QuestionError("; ".join(wrong))
        if not reverse and (new := security.brought(q.root, trees[1])):       # what is taken back was there before
            raise QuestionError("; ".join(new))
    return files


def _beyond(project: Project, parts: list[str], files: list[str], base: Path, new: Path) -> list[str]:
    """The settings in these files that were set beyond the range or choices the map gives them, or that it says to keep."""
    from .judge import _read_parameter      # so that a setting is read here as the judge reads it
    bad = []
    for e, keep in [(e, False) for p in parts for e in project.changes[p]] + [(e, True) for p in parts for e in project.keeps[p]]:
        if e["path"] not in files or not (keep or "range" in e or "choices" in e):
            continue
        what = f"{e['path']}: {e.get('name') or e.get('key')}"
        got = []
        for tree in (base, new):
            try:
                got.append(_read_parameter(tree, {**e, "file": e["path"]}))
            except (LookupError, SyntaxError, ValueError, yaml.YAMLError):
                got.append(LookupError)
        was, v = got
        if v == was and type(v) is type(was):
            continue
        if keep:
            bad.append(f"{what} is to be kept")
        elif "range" in e and (type(v) not in (int, float) or not e["range"][0] <= v <= e["range"][1]):
            bad.append(f"{what} is outside {e['range'][0]:g} to {e['range'][1]:g}")
        elif "choices" in e and v not in e["choices"]:
            bad.append(f"{what} is not one of {e['choices']}")
    return bad


def propose(q: Questions, name: str, offer: dict) -> list[str]:
    """Answers that are changes to one part of the map, each a patch: {"part": NAME, "answers": [{"name", "says", "p", "because",
    "by", "patch"}]}, and "worth" when the question has none. The trial is the part's own, `questions/trials/PART.yaml`: as a question's
    trial, with `run`, a command that takes `now` or the patch to try, in place of `now` and `tries`. So whoever has the idea says neither how it is
    measured nor when it holds."""
    doc = q.read(name)
    s = doc["spec"]
    said = {a["name"]: a for a in s.get("answers") or []}      # from a paper: said, with its chance, before anybody has made the change
    if s.get("registered") or s.get("trial") or any("claim" not in a or "change" in a for a in said.values()):
        raise QuestionError(f"{name}: it has its answers")
    try:
        project, part = _part(q, str(offer.get("part")))
    except ProjectError as e:
        raise QuestionError(str(e)) from None
    if not part:
        raise QuestionError(f"{offer.get('part')!r} is not a part that the map lets change")
    short = part.rsplit("/", 1)[-1]
    f = q.dir / "trials" / f"{short}.yaml"
    if not NAME.fullmatch(short) or not f.is_file():
        raise QuestionError(f"{f}: no trial for this part")
    trial = _trial(q, f, part)
    cmd = trial.pop("run")
    answers = [dict(a) for a in offer.get("answers") or []]
    if not answers or len({a.get("name") for a in answers}) != len(answers):
        raise QuestionError("no answers, or two of one name")
    if said and {a.get("name") for a in answers} != set(said):
        raise QuestionError(f"{name}: it has its answers, and what is offered has to make the change of each: {', '.join(said)}")
    answers = [{**a, **said.get(a.get("name"), {})} for a in answers]
    patches = {}
    for a in answers:
        if not NAME.fullmatch(str(a.get("name"))) or a["name"] in ("now", "again"):
            raise QuestionError(f"{a.get('name')!r}: not a name for an answer")
        patch = a.pop("patch", None)
        if not isinstance(patch, str):
            raise QuestionError(f"{a['name']}: no patch")
        try:
            _patched(q, project, part, patch, new="explore" in s)
        except QuestionError as e:
            raise QuestionError(f"{a['name']}: {e}") from None
        rel = f"questions/changes/{name}/{a['name']}.patch"
        patches[rel] = patch
        a["change"] = {"file": rel, "sha256": hashlib.sha256(patch.encode()).hexdigest()}
    s["of"] = _ref(part)      # what is changed, which may be another part than the one that broke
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


def again_name(name: str) -> str:
    return f"{name[:57].rstrip('-_.')}-again"


def again(q: Questions, name: str, answer: str) -> str:
    """A question that tries what held in `name` once more, by itself, with the same trial. What was chosen for its gain is flattered by it, and of many changes that do
    nothing some hold once; of those few hold twice."""
    s = q.read(name)["spec"]
    new = again_name(name)
    a = next(a for a in s["answers"] if a["name"] == answer)
    trial = {**s["trial"], "tries": {answer: s["trial"]["tries"][answer]}}
    if q.path(new).exists():
        if q.read(new)["spec"].get("trial") != trial:
            raise QuestionError(f"{new}: there is another question of that name")
        return new
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": new},
             "spec": {"question": f"Does {answer} hold once more, tried by itself?", "kind": s["kind"], **({"of": s["of"]} if "of" in s else {}),
                      "asked": {"at": now(), "because": f"It held in {name}, and was chosen for the gain it had there."},
                      "answers": [{**a, "p": 0.7, "because": "It held once. How often that comes back is not known yet, so this is a guess.",
                                   "by": "morphogen"}],
                      "trial": trial}})
    return new


def try_trial(q: Questions, part: str, sandbox: Sandbox | None = None) -> dict:
    """Runs a part's trial once on what is there now, before a question or an author is spent on it: its cases, and what the numbers are."""
    f = q.dir / "trials" / f"{part}.yaml"
    if not NAME.fullmatch(part) or not f.is_file():
        raise QuestionError(f"{f}: no trial for this part")
    try:
        t = _trial(q, f, _part(q, part)[1])
    except ProjectError as e:
        raise QuestionError(str(e)) from None
    cmd = t.pop("run")
    trial = {**t, "now": f"{cmd} now", "tries": {"a": cmd}}
    if errs := schema_errors({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": "a"},
                              "spec": {"question": "a", "kind": "improve", "asked": {"at": "a", "because": "a"}, "trial": trial}}):
        raise QuestionError(f"{f}: " + "; ".join(errs))
    with sandbox.open(q.root) if sandbox else nullcontext() as box:
        got = _once(trial["now"], q.root, t.get("timeout_s", 600), _keys(t), box)
    if "failed" in got:
        raise QuestionError(f"{cmd} now: {got['failed']}" + (f"\n{got['said']}" if got.get("said") else ""))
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


def _keys(t: dict) -> bool | tuple[str, ...]:
    """Where a trial's commands print what is measured, and what is kept (`_cases`)."""
    names = tuple({"cases": "cases", "keeps": "keeps", **t.get("reads", {})}[k] for k in ("cases", *(["keeps"] if "keeps" in t else [])))
    return names if "reads" in t else "keeps" in t


def _cases(out: str, keeps: bool | tuple[str, ...] = False) -> dict:
    """The last line that is JSON: {"cases": {"ID": number, ...}}, and "keeps" beside it, of the same cases, when the trial has that. `keeps` may be the
    names under which the two are printed instead; one number then stands for every case. What a case took (`ms`) and what it held (`memory_mb`) are
    taken along when they are there, and decide nothing here."""
    names = keeps if isinstance(keeps, tuple) else ("cases", "keeps")[:1 + keeps]

    def number(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    def numbers(c):
        return isinstance(c, dict) and c and all(map(number, c.values()))
    for line in reversed(out.strip().splitlines()):
        try:
            d = json.loads(line)
        except (ValueError, RecursionError):
            continue
        got = [d.get(k) for k in names] if isinstance(d, dict) else [None]
        try:
            if isinstance(keeps, tuple) and (ids := next((c for c in got if numbers(c)), None)):
                got = [dict.fromkeys(ids, c) if number(c) else c for c in got]
            if all(map(numbers, got)) and all(set(c) == set(got[0]) for c in got):
                return {**{k: {str(i): float(v) for i, v in c.items()} for k, c in zip(("cases", "keeps"), got)},
                        **{k: float(d[k]) for k in ("ms", "memory_mb") if number(d.get(k))}}
        except OverflowError:       # a whole number that is too large for one with a point
            pass
        break
    raise QuestionError(f'the last line of JSON is not {{"{names[0]}": {{"ID": number, ...}}'
                        + (f', "{names[1]}": the same}}' if len(names) > 1 else "}"))


def _once(cmd: str, cwd: Path, timeout: int, keeps: bool | tuple[str, ...] = False, box: Box | None = None, change: str | None = None) -> dict:
    """What one command measured, or why it `failed`; `said` is then what it wrote of it, which may be private: `run` does not keep it. It runs in `box`,
    which is given the file `change` too, or else in `cwd`. When it is over its time, or this program is told to end, all that it started is ended too."""
    def told(*_):
        raise SystemExit(143)
    main = threading.current_thread() is threading.main_thread()
    before = {s: signal.signal(s, told) for s in (signal.SIGTERM, signal.SIGHUP) if main and signal.getsignal(s) is not signal.SIG_IGN}
    try:
        return _measured(cmd, cwd, timeout, keeps, box, change)
    finally:
        for s, was in before.items():
            signal.signal(s, was if was is not None else signal.SIG_DFL)


def _wrote(p: subprocess.Popen, timeout: float, boxed: bool) -> tuple[float, list[str]]:
    """When it began, and what it wrote until its end, to its output and to its errors: the last MOST bytes of each, so that one that writes without end
    fills no memory here. A container says a first word when it is there; until then its time does not run, since an engine that is busy with
    something else can let it wait for longer than the command takes."""
    began = time.monotonic()
    end, got = began + (PATIENCE if boxed else timeout), {p.stdout: bytearray(), p.stderr: bytearray()}
    with selectors.DefaultSelector() as sel:
        for f in got:
            sel.register(f, selectors.EVENT_READ)
        while sel.get_map():
            left = end - time.monotonic()
            if left <= 0:
                if boxed:
                    raise SandboxError(f"sandbox: no container was there after {PATIENCE} s")
                raise subprocess.TimeoutExpired(p.args, timeout)
            for key, _ in sel.select(left):
                if not (more := os.read(key.fd, 65536)):
                    sel.unregister(key.fileobj)
                elif boxed:
                    began, boxed = time.monotonic(), False
                    end = began + timeout
                got[key.fileobj] += more
                del got[key.fileobj][:-MOST]
    p.wait(max(0.0, end - time.monotonic()))
    return began, [b.decode(errors="replace") for b in got.values()]


def _stop(p: subprocess.Popen, box: Box, name: str) -> None:
    """Ends the container, on which the engine's own program ends by itself: that one is not killed in the middle of its books, unless it does not end."""
    box.sandbox.end(name)
    for sign in (None, signal.SIGTERM, signal.SIGKILL):
        if sign:
            os.killpg(p.pid, sign)
        try:
            p.communicate(timeout=20)
            break
        except subprocess.TimeoutExpired:
            continue
    box.sandbox.end(name)       # it may have come only now


def _measured(cmd: str, cwd: Path, timeout: int, keeps: bool | tuple[str, ...], box: Box | None, change: str | None) -> dict:
    name, args = box.command(cmd, timeout, change) if box else ("", ["sh", "-c", cmd])
    p = subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    with p.stdout, p.stderr:
        try:
            t0, (out, err) = _wrote(p, timeout, bool(box))
        except BaseException as e:
            if box:
                _stop(p, box, name)
            else:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            if not isinstance(e, subprocess.TimeoutExpired):
                raise
            return {"seconds": timeout, "failed": f"no end in {timeout} s"}
    r = {"seconds": round(time.monotonic() - t0, 3)}
    if p.returncode:
        if box and p.returncode in (125, 126, 127):
            box.works()     # or else it was the sandbox that failed, and not what was tried
        said = "".join(c if c.isprintable() or c in "\n\t" else "?" for c in err.strip()[-LOG:])        # it may go to a terminal
        return {**r, "failed": f"exit {p.returncode}", "said": said}
    try:
        return {**r, **_cases(out, keeps)}
    except QuestionError as e:
        return {**r, "failed": str(e)}


def run(q: Questions, name: str, say=lambda *_: None, sandbox: Sandbox | None = None) -> Path:
    """Each round runs what is there now twice (`now`, `again`: how far two runs of one thing differ) and each answer once,
    in an order drawn anew each round, so that a machine that warms up or fills favours none. All of it is kept, after each
    command; a run that was cut off goes on from there when it is called again, in the same sandbox."""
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
    changes = {a["name"]: a["change"]["file"] for a in s.get("answers") or [] if "change" in a}
    order = random.Random(s["registered"]["sha256"])
    kept = kept or {"question": name, "registered": s["registered"]["sha256"], "began": now(), "ended": None, "rounds": []}
    d.mkdir(parents=True, exist_ok=True)
    f = there or d / f"{kept['began'].replace(':', '')}.json"

    def keep():
        new = f.with_suffix(".new")
        new.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
        new.replace(f)
    with sandbox.open(q.root) if sandbox else nullcontext() as box:
        its = {"engine": sandbox.engine, "image": box.image} if box else None
        if there and kept.get("sandbox") != its:
            raise QuestionError(f"{name}: its run began {'in ' + str(kept['sandbox']) if kept.get('sandbox') else 'without a sandbox'}, and numbers from two places are "
                                f"not compared: set that again, or remove {f} to begin anew")
        if its:
            kept["sandbox"] = its
        _rounds(t, arms, changes, order, kept, box, q.root, keep, say)
    kept["ended"] = now()
    keep()
    return f


def _rounds(t: dict, arms: dict, changes: dict, order: random.Random, kept: dict, box: Box | None, root: Path, keep, say) -> None:
    for i in range(t.get("rounds", 1)):
        names = sorted(arms)
        order.shuffle(names)
        if i == len(kept["rounds"]):
            kept["rounds"].append({"order": names, "arms": {}})
        got = kept["rounds"][i]["arms"]
        for arm in names:
            if arm in got:
                continue
            got[arm] = _once(arms[arm], root, t.get("timeout_s", 600), _keys(t), box, changes.get(arm))
            said = got[arm].pop("said", "")
            keep()
            say(f"round {i + 1} {arm}: {got[arm].get('failed') or str(len(got[arm]['cases'])) + ' cases'}, "
                f"{got[arm]['seconds']} s" + (f"\n{said}" if said else ""))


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


def _shared(rounds: list[dict], a: tuple[str, ...], b: str, what: str = "cases") -> float:
    """How far off the mean gain of `b` can be, at 95 %, through what a whole run shares: a warm machine, a busy hour. More cases do not
    show that, only more runs do: what is there now differs from itself in each round, and the gain differs from round to round. Both
    measure one spread (as in a table of runs by rounds, with 2 * rounds - 1 degrees of freedom), taken as the same for each command."""
    def mean(r, x):
        return statistics.fmean(r["arms"][x][what].values())
    gains = [mean(r, b) - (mean(r, "now") + mean(r, "again")) / 2 for r in rounds]
    middle, free = statistics.fmean(gains), 2 * len(rounds) - 1
    spread = (sum((mean(r, "now") - mean(r, "again")) ** 2 / 2 for r in rounds) + sum((g - middle) ** 2 / 1.5 for g in gains)) / free
    t = T95[free - 1] if free <= len(T95) else 1.96 + 2.372 / free + 2.82 / free ** 2
    return t * math.sqrt(spread * (1 + 1 / len(a)) / len(rounds))


def _gain(pairs: list[tuple[float, float]], better: str, relative: bool, shared: float = 0) -> dict:
    """How much better the second is than the first: the mean, or as a share of the first's mean, with a bootstrap 95 %
    interval over the pairs, or the one that is `shared` to either side, wherever that is wider."""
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
    gain = of(pairs)
    if relative:
        shared /= abs(statistics.fmean(x for x, _ in pairs))
    return {"gain": round(gain, 6), "from": round(min(draws[int(0.025 * len(draws))], gain - shared), 6),
            "to": round(max(draws[int(0.975 * len(draws)) - 1], gain + shared), 6), "pairs": len(pairs)}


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
    what is there now, and `holds` when the whole interval is above nothing and the gain is more than those two differ by. The interval is the wider
    of two: over the cases, and over the runs (`_shared`). One round is enough only for a gain many times the noise, three are the
    fewest that find an ordinary one. With `keeps`, an answer fails, whatever it gains, when it loses more of that in the mean than was allowed, or ends below the
    floor (`at_least`), which many small losses one after another cannot pass. With MANY cases it holds only when the end of the
    loss's interval is within both too; with fewer that end is told and does not decide, since few cases cannot show that nothing is lost. A
    question is answered once."""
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

    def compare(a, b, shared=True):
        both = (*a, b)
        bad = [r["arms"].get(x, {}).get("failed") or "not run" for r in rounds for x in both
               if "cases" not in r["arms"].get(x, {})]
        if bad:
            return {"failed": bad[0]}
        keys = {frozenset(r["arms"][x]["cases"]) for r in rounds for x in both}
        if len(keys) != 1:
            return {"failed": "the runs do not have the same cases"}
        g = _gain(_pairs(rounds, a, b), t["better"], relative, _shared(rounds, a, b) if shared else 0)
        if k := t.get("keeps"):
            if any("keeps" not in r["arms"][x] for r in rounds for x in both):
                return {"failed": "a run does not say what it keeps"}
            pairs = _pairs(rounds, a, b, "keeps")
            loss = _gain(pairs, "lower" if k["better"] == "higher" else "higher", False, _shared(rounds, a, b, "keeps") if shared else 0)
            g["loses"] = {**{n: loss["gain" if n == "mean" else n] for n in ("mean", "from", "to")},
                          "leaves": round(statistics.fmean(y for _, y in pairs), 6)}
        return g

    same = out["same"] = compare(("now",), "again", False)
    sound = "failed" not in same and (least is None or max(abs(same["from"]), abs(same["to"])) < least)
    if "failed" in same:
        out["unsound"] = f"what is there now could not be measured twice: {same['failed']}"
    elif not sound:
        out["unsound"] = "two runs of the same thing differ by as much as an answer had to gain"
    for a in t["tries"]:
        g = compare(("now", "again") if least is None else ("now",), a, "failed" not in same)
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
            if "loses" in g:
                k, loss = t["keeps"], g["loses"]
                up = 1 if k["better"] == "higher" else -1

                def under(lost):        # whether the floor is passed when so much is lost
                    return "at_least" in k and up * (loss["leaves"] + up * (loss["mean"] - lost)) < up * k["at_least"]
                if loss["mean"] > k["at_most_loss"]:
                    v, g["why"] = "fails", f"it loses {loss['mean']:.3g} of {k['measure']}"
                elif under(loss["mean"]):
                    v, g["why"] = "fails", f"it leaves {loss['leaves']:.3g} of {k['measure']}, and {k['at_least']:g} is the least"
                elif v == "holds" and g["pairs"] >= MANY and (loss["to"] > k["at_most_loss"] or under(loss["to"])):
                    v, g["why"] = "undecided", f"it may lose {loss['to']:.3g} of {k['measure']}, which is too much"
        out["answers"][a] = {"result": v, **g}
    doc = q.read(name)
    doc["spec"]["result"] = out
    q.write(doc)
    if any("claim" in a for a in s.get("answers") or []):
        from .hopper import record
        record(q, name)
    return out


# ------------------------------------------------------------------ scores, check

def scores(q: Questions, specs: list[dict] | None = None) -> dict:
    """How good the predictions were, over all answers that were tried and are not undecided: the Brier score (0 is perfect, 0.25 is
    what saying 0.5 of everything gives), and for each band how often those in it held."""
    seen = []
    for s in [q.read(n)["spec"] for n in q.names()] if specs is None else specs:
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
    for i in range(5):
        # 0.4 + 0.2 is a little more than 0.6, so each chance is put in one band by its fifth; 1 is in the last
        rows = [r for r in seen if min(int(r[0] * 5 + 1e-9), 4) == i]
        if rows:
            bands[f"{i / 5:.1f}-{(i + 1) / 5:.1f}"] = of(rows)
    return {**of(seen), "bands": bands, "by": {b: of([r for r in seen if r[2] == b]) for b in sorted({r[2] for r in seen})}}


def back(q: Questions, name: str) -> list[dict]:
    """What to tell those whose finding was tried here: whether it held, and by how much. Numbers and the measure's words, never the change or a case."""
    s = q.read(name)["spec"]
    done, t = (s.get("result") or {}).get("answers") or {}, s.get("trial") or {}
    return [{"entry": a["from"], "result": x["result"], **{k: x[k] for k in ("gain", "from", "to") if k in x}, "measure": t["measure"], "better": t["better"], "where": ""}
            for a in s.get("answers") or [] if "from" in a and (x := done.get(a["name"]))]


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


def _sandbox(root: Path) -> Sandbox | None:
    """The one that the operator names for `maintain`. By hand it can be left out, as on a machine that is there for this one run."""
    c = local_config(root).get("maintain") or {}
    if c.get("sandbox") is None:
        print("note: no sandbox is named (`sandbox`, under `maintain:` in morphogen.local.yaml), so this runs with all your rights", file=sys.stderr)
        return None
    return sandbox_named(c)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -I -m morphogen.questions", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("ask", "next", "show", "try", "practice", "propose", "register", "run", "answer", "back", "scores", "check"):
        s = sub.add_parser(n)
        s.add_argument("root", type=Path)
        if n == "ask":
            s.add_argument("items", type=Path, nargs="+")
        if n in ("show", "propose", "register", "run", "answer", "back"):
            s.add_argument("name")
        if n in ("try", "practice"):
            s.add_argument("part")
        if n == "practice":
            s.add_argument("ideas", type=Path)
            s.add_argument("--at-once", type=int, default=1, help="how many are tried beside each other, where that does not change what is measured")
            s.add_argument("--offer", type=Path, help="where to write what is left, for `propose`")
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
            t = try_trial(q, a.part, _sandbox(a.root))
            n = len(t["cases"])
            print(f"it works: {n} case{'s' * (n != 1)}, {statistics.fmean(t['cases'].values()):.4g} in the mean ({t['measure']}; {t['better']} is better), "
                  f"in {t['seconds']} s" + (f"\nbut with fewer than {FEWEST} cases no change can be shown to be better" if 1 < n < FEWEST else ""))
        elif a.cmd == "practice":
            from .practice import practice
            r = practice(q, a.part, json.loads(a.ideas.read_text()), lambda line: print(line, file=sys.stderr, flush=True), _sandbox(a.root), a.at_once)
            offer = r.pop("offer")
            if a.offer and offer["answers"]:
                a.offer.write_text(json.dumps(offer, indent=1, ensure_ascii=False) + "\n")
            print(json.dumps(r, indent=1, ensure_ascii=False))
        elif a.cmd == "propose":
            print("\n".join(propose(q, a.name, json.loads(a.offer.read_text()))))
        elif a.cmd == "next":
            for r in rank(q):
                print(f"{r['kind']:8}{r['state']:11}{'-' if r['score'] is None else r['score']:>8}  {r['name']}: "
                      f"{r['question']}" + (f"  (missing: {', '.join(r['missing'])})" if r["missing"] else ""))
        elif a.cmd == "register":
            print(register(q, a.name))
        elif a.cmd == "run":
            print(run(q, a.name, lambda line: print(line, flush=True), _sandbox(a.root)))
        elif a.cmd == "answer":
            print(json.dumps(answer(q, a.name, a.result), indent=1, ensure_ascii=False))
        elif a.cmd == "back":
            if not (found := back(q, a.name)):
                raise QuestionError(f"{a.name}: it has no result yet, or nothing in it was made from what others found")
            for x in found:
                print(json.dumps(x, ensure_ascii=False))
        elif a.cmd == "scores":
            print(json.dumps(scores(q), indent=1, ensure_ascii=False))
        elif a.cmd == "check":
            errs = check(q)
            for e in errs:
                print("ERROR", e)
            print("FAILED" if errs else f"{len(q.names())} questions, all checks pass")
            return 1 if errs else 0
    except (QuestionError, SandboxError, ProjectError, OSError, ValueError, KeyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
