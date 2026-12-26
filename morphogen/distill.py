"""One decision of a skill, handed to something cheaper, step by step (docs/distill.md). The program knows the steps and what each has to show; it says the
next one, and refuses what comes before its time. What needs judgement (which decision, which cases, what to try) is for whoever is led: an agent with the
`distill` skill, or a person. No step here calls a model.

    morphogen distill new     ROOT NAME [--skill DIR]   # ROOT/distill/NAME.yaml, with the decision from the skill's system1/decisions.json
    morphogen distill next    ROOT NAME [--new N]       # the step it is at, what is missing, and the command that comes then
    morphogen distill measure ROOT NAME WHICH           # `now`, or a candidate, on the practice cases
    morphogen distill trial   ROOT NAME                 # the best candidate, as a question on the held-out cases, fixed
    morphogen distill check   ROOT                      # every file: its shape, and that nothing that was fixed has changed

The steps: 1 decision, 2 examples, 3 now, 4 candidates, 5 choice, 6 trial, 7 in use. The trial itself is one of `morphogen questions`, which runs it once and
reads it by the rule fixed before. `measure` executes commands that the file names, in the sandbox that morphogen.local.yaml names, or else with all your rights.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import statistics
import sys
from contextlib import nullcontext
from pathlib import Path

import yaml

from . import questions as qs
from .files import shipped
from .research import Loader, dump_yaml
from .sandbox import Sandbox, SandboxError

SCHEMA = shipped("schemas/distillation.v1.json")
STEPS = ("decision", "examples", "now", "candidates", "choice", "trial", "in use")
SAME = ("question", "input", "allowedAnswers", "right_when")        # as in a skill's decisions.json
KINDS = 2                       # so many kinds of candidates at least, or the first idea is the choice
SAY = {
    "decision.question": "one question, answered for one case at a time",
    "decision.input": "the fields it is given",
    "decision.allowedAnswers": "all that may be answered",
    "decision.right_when": "how anyone could know afterwards that an answer was right",
    "decision.wrong_costs": "what a wrong answer costs, and whom",
    "decision.at_most_ms": "the longest that the answer to one case may take, in ms",
    "decision.at_most_loss": "how much of the mean score may be lost for the time that is won, 0 to 1",
    "measure.what": "what a score of 0 to 1 means, higher being better",
    "examples.practice.file": "the cases to work with",
    "examples.held_out.file": "other cases, for the trial alone; nobody who names or makes a candidate reads them",
    "examples.labels_from": "written, person, system2 or public",
    "examples.source": "the set or who gave the labels, and the licence",
    "now.kind": "what answers today; `nothing` is one of them",
    "now.run": "the command that measures it: {cases} stands for the file of cases, {set} for its name without the ending",
    "trial.p": "the chance that the choice holds on the held-out cases, said before",
    "trial.because": "why",
    "trial.by": "who says so: a person, or a model by its name",
    "trial.cost_hours": "how long the trial takes",
    "in_use.share": "the share of its answers that is checked again, chosen without looking at the score",
    "in_use.by": "who checks them",
    "in_use.again_after": "after how many new examples the ladder is tried again",
}


class DistillError(ValueError):
    pass


def _sha(data: str | bytes) -> str:
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def _get(spec: dict, path: str):
    for k in path.split("."):
        spec = spec.get(k) if isinstance(spec, dict) else None
    return spec


class Distillation:
    def __init__(self, root: Path, name: str):
        self.root, self.name = Path(root), name
        if not qs.NAME.fullmatch(name) or len(name) > 50:
            raise DistillError(f"{name}: a name has at most 50 lowercase letters, digits and - _ . between them")
        self.file = self.root / "distill" / f"{name}.yaml"

    def read(self) -> dict:
        if not self.file.is_file():
            raise DistillError(f"{self.file}: no such decision; `morphogen distill new` begins one")
        self.doc = yaml.load(self.file.read_text(), Loader)
        self._shape()
        return self.doc["spec"]

    def _shape(self) -> None:
        from jsonschema import Draft202012Validator
        errs = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}"
                for e in Draft202012Validator(json.loads(SCHEMA.read_text())).iter_errors(self.doc)]
        if not errs and self.doc["metadata"]["name"] != self.name:
            errs = [f"metadata/name: {self.doc['metadata']['name']} is not the file's name"]
        if not errs:
            names = [c["name"] for c in self.doc["spec"].get("candidates", [])]
            errs = [f"candidates: two are named {n}" for n in sorted({n for n in names if names.count(n) > 1})]
        if errs:
            raise DistillError(f"{self.file}: " + "; ".join(sorted(errs)))

    def write(self) -> None:
        self._shape()
        self.file.parent.mkdir(exist_ok=True)
        self.file.write_text(dump_yaml(self.doc))

    def path(self, file: str) -> Path:
        p = Path(file).expanduser()
        return p if p.is_absolute() else (self.root / p).resolve()


# ------------------------------------------------------------------ the examples

def _cases(d: Distillation, which: str) -> dict[str, dict]:
    """The cases of one of the two files, by id. What is wrong with a held-out one is told by its id alone, never by what it says."""
    ex = d.doc["spec"]["examples"]
    f = d.path(ex[which]["file"])
    if not f.is_file():
        raise DistillError(f"examples.{which}: {ex[which]['file']} is not here")
    text = f.read_text()
    try:
        rows = json.loads(text) if text.lstrip().startswith("[") else [json.loads(x) for x in text.splitlines() if x.strip()]
    except ValueError:
        raise DistillError(f"examples.{which}: neither a list nor lines of JSON") from None
    key, right = ex.get("id", "id"), ex.get("answer", "output")
    if not all(isinstance(r, dict) and r.get(key) not in (None, "") for r in rows):
        raise DistillError(f"examples.{which}: a case without `{key}`")
    out = {str(r[key]): r for r in rows}
    if len(out) != len(rows):
        raise DistillError(f"examples.{which}: two cases have one `{key}`")
    if len(out) < qs.FEWEST:
        raise DistillError(f"examples.{which}: {len(out)} cases; {qs.FEWEST} at least, and some 100 to see a gain of a few in 100")
    if bare := [i for i, r in out.items() if r.get(right) in (None, "", [])]:
        raise DistillError(f"examples.{which}: {len(bare)} cases do not say what is right (`{right}`), such as {bare[0]}")
    if not ex.get("whole_task"):
        allowed = d.doc["spec"]["decision"]["allowedAnswers"]
        seen = {json.dumps(r[right]) for r in out.values()}
        if odd := seen - {json.dumps(a) for a in allowed}:
            raise DistillError(f"examples.{which}: {', '.join(sorted(odd))} is not an allowed answer")
        if gone := [a for a in allowed if json.dumps(a) not in seen]:
            raise DistillError(f"examples.{which}: no case where {', '.join(map(str, gone))} is right; every answer is in both files")
    return out


def _examples(d: Distillation) -> dict[str, dict[str, dict]]:
    ex = d.doc["spec"]["examples"]
    both = {w: _cases(d, w) for w in ("practice", "held_out")}
    skip = {ex.get("id", "id"), ex.get("answer", "output"), "source"}

    def says(r):        # the same case under another name is the same case
        return re.sub(r"\s+", " ", json.dumps({k: v for k, v in r.items() if k not in skip}, sort_keys=True, ensure_ascii=False).lower())
    known = {says(r): i for i, r in both["practice"].items()}
    for i, r in both["held_out"].items():
        if (twin := i if i in both["practice"] else known.get(says(r))) is not None:
            raise DistillError(f"examples: the case {twin} is in both files; what was practised on cannot tell")
    return both


def _files(d: Distillation) -> dict[str, str]:
    return {w: _sha(d.path(d.doc["spec"]["examples"][w]["file"]).read_bytes()) for w in ("practice", "held_out")}


def _said(s: dict) -> str:
    """What is fixed with the first measurement: a goal that moves is no goal."""
    return _sha(json.dumps({k: s.get(k) for k in ("decision", "examples", "measure")}, sort_keys=True, ensure_ascii=False))


def _kept(d: Distillation) -> None:
    s = d.doc["spec"]
    if not (fixed := s.get("fixed")):
        return
    if _said(s) != fixed["sha256"]:
        raise DistillError(f"{d.name}: the decision, the examples or the measure changed since they were fixed at {fixed['at']}; that is a new file")
    for w in ("practice", "held_out"):
        f = d.path(s["examples"][w]["file"])
        if not f.is_file():
            raise DistillError(f"examples.{w}: {s['examples'][w]['file']} is not here")
        if _sha(f.read_bytes()) != fixed[w]:
            raise DistillError(f"examples.{w}: {s['examples'][w]['file']} changed since it was fixed at {fixed['at']}; other cases are a new file")


# ------------------------------------------------------------------ the commands

def _filled(d: Distillation, cmd: str, which: str) -> str:
    f = d.path(d.doc["spec"]["examples"][which]["file"])
    return cmd.replace("{cases}", shlex.quote(str(f))).replace("{set}", shlex.quote(f.stem))


def _honest(d: Distillation) -> None:
    """No command may name the held-out cases itself, and each says where its cases go: or it would measure the same ones in the trial as before it."""
    s = d.doc["spec"]
    held = d.path(s["examples"]["held_out"]["file"])
    same = held.stem == d.path(s["examples"]["practice"]["file"]).stem
    entries = [("now", s.get("now") or {})] + [(c["name"], c) for c in s.get("candidates", [])]
    for who, c in entries:
        for k in ("run", "make"):
            if k not in c:
                continue
            if held.name in c[k] or re.search(rf"(?<![\w.-]){re.escape(held.stem)}(?![\w/-])", c[k].replace("{cases}", "")):
                raise DistillError(f"{who}.{k}: it names the held-out cases ({held.name}), which are for the trial alone")
        if "run" in c and "{cases}" not in c["run"] and "{set}" not in c["run"]:
            raise DistillError(f"{who}.run: it has neither {{cases}} nor {{set}}, so it would measure the same cases in the trial")
        if same and "{set}" in c.get("run", ""):
            raise DistillError(f"{who}.run: both files are called {held.stem}, so {{set}} does not tell them apart; use {{cases}}")
        if c.get("kind") == "tuned-specialist" and "make" not in c:
            raise DistillError(f"{who}.make: the command that tunes it")


def _fresh(c: dict) -> bool:
    return (c.get("measured") or {}).get("of") == _sha(c.get("run", ""))


def choose(s: dict) -> tuple[dict | None, dict[str, str]]:
    """The best candidate by the practice cases, and why each of the others is not. `better`: the highest score within the time. `cheaper`: the fastest that
    keeps the answers. That one of several looks best is partly luck; the trial tells how much."""
    d, now = s["decision"], s["now"]["measured"]
    cheaper, keeps = d.get("aim") == "cheaper", (s.get("measure") or {}).get("keeps")
    fit, why = [], {}
    for c in s["candidates"]:
        m = c["measured"]
        if m["ms"] > d["at_most_ms"]:
            why[c["name"]] = f"{m['ms']:g} ms, and {d['at_most_ms']:g} is the most"
        elif keeps and (m["keeps"] - now["keeps"]) * (1 if keeps["better"] == "lower" else -1) > keeps["at_most_loss"]:
            why[c["name"]] = f"it loses too much of {keeps['measure']}"
        elif cheaper and m["score"] < now["score"] - d["at_most_loss"]:
            why[c["name"]] = f"{m['score']:.3f}, and what answers now has {now['score']:.3f}"
        elif cheaper and m["ms"] >= now["ms"]:
            why[c["name"]] = f"{m['ms']:g} ms, no faster than now"
        elif not cheaper and m["score"] <= now["score"]:
            why[c["name"]] = f"{m['score']:.3f}, no better than now ({now['score']:.3f})"
        else:
            fit.append(c)
    fit.sort(key=lambda c: (c["measured"]["ms"], -c["measured"]["score"]) if cheaper else (-c["measured"]["score"], c["measured"]["ms"]))
    for c in fit[1:]:
        why[c["name"]] = f"{fit[0]['name']} is {'faster' if cheaper else 'better, or as good and faster'}"
    return (fit[0] if fit else None), why


# ------------------------------------------------------------------ where it stands

def outcome(d: Distillation) -> tuple[str, str]:
    """What came of the trial: `waiting` with the command that comes next, or `holds`, `fails` or `undecided`, with why."""
    s, q = d.doc["spec"], qs.Questions(d.root)
    t = s["trial"]
    name, choice = t["question"], t["choice"]
    a = qs._registered(q, name)
    runs = q.runs(name)
    if not runs or not json.loads(runs[0].read_text()).get("ended"):
        return "waiting", f"morphogen questions run {shlex.quote(str(d.root))} {name}"
    if not a.get("result"):
        return "waiting", f"morphogen questions answer {shlex.quote(str(d.root))} {name}"
    got = a["result"]["answers"][choice]
    rounds = json.loads(runs[0].read_text())["rounds"]
    arms = [r["arms"][x] for r in rounds for x in ("now", choice) if "cases" in r["arms"].get(x, {})]
    held = set(_cases(d, "held_out"))
    if any(set(x["cases"]) != held for x in arms):
        return "fails", "the commands did not measure the held-out cases, or not all of them"
    if got["result"] == "holds":
        slow = [r["arms"][choice].get("ms") for r in rounds]
        if None in slow:
            return "fails", "it did not say how long a case took"
        if (ms := statistics.median(slow)) > s["decision"]["at_most_ms"]:
            return "fails", f"it took {ms:g} ms for a case, and {s['decision']['at_most_ms']:g} is the most"
    return got["result"], got.get("why") or got.get("failed") or a["result"].get("unsound") or f"gain {got.get('gain'):g}, {got.get('from'):g} to {got.get('to'):g}"


def where(d: Distillation, new: int | None = None) -> dict:
    """The first step that has not shown what it must: {"step", "name", "missing": [...], "then", "notes": [...]}."""
    s, root = d.doc["spec"], shlex.quote(str(d.root))
    cmd = f"morphogen distill {{}} {root} {d.name}"
    done: list[str] = []

    def at(n, missing=(), then=None, notes=()):
        return {"decision": d.name, "step": n, "name": STEPS[n - 1], "missing": list(missing), "then": then, "notes": [*done, *notes]}

    def lacks(*paths):
        return [f"{p}: {SAY[p]}" for p in paths if _get(s, p) in (None, "", [])]
    dec = s["decision"]
    need = lacks(*(f"decision.{k}" for k in (*SAME, "wrong_costs", "at_most_ms")), "measure.what")
    if dec.get("aim") == "cheaper":
        need += lacks("decision.at_most_loss")
        if (s.get("measure") or {}).get("keeps"):
            need.append("measure.keeps: not with the aim `cheaper`, where the answers are what is kept")
    if need:
        return at(1, need, cmd.format("next"))
    _of_skill(d)
    if need := lacks("examples.practice.file", "examples.held_out.file", "examples.labels_from", "examples.source"):
        return at(2, need, cmd.format("next"))
    if not s.get("fixed"):
        try:
            _examples(d)
        except DistillError as e:
            return at(2, [str(e)], cmd.format("next"))
    _kept(d)
    _honest(d)
    if need := lacks("now.kind", "now.run"):
        return at(3, need, cmd.format("measure") + " now")
    trial = s.get("trial") or {}
    if "question" not in trial:
        if not _fresh(s["now"]):
            return at(3, ["now.measured: it was not measured, or its command changed since"], cmd.format("measure") + " now",
                      [] if s.get("fixed") else ["this fixes the decision, the measure and the examples"])
        m = s["now"]["measured"]
        done.append(f"now ({s['now']['kind']}): {m['score']:.3f}, {m['ms']:g} ms, {m['cases']} practice cases")
        cs = s.get("candidates") or []
        done += [f"{c['name']} ({c['kind']}): {c['measured']['score']:.3f}, {c['measured']['ms']:g} ms" + (f", {c['measured']['memory_mb']:g} MB" if "memory_mb" in c["measured"] else "")
                 for c in cs if _fresh(c)]
        if len({c["kind"] for c in cs}) < KINDS:
            return at(4, [f"candidates: {len({c['kind'] for c in cs})} kinds, {KINDS} at least (rule, nearest-case, specialist, tuned-specialist, decision-model, language-model)"],
                      cmd.format("next"), ["begin with a small model that was already trained for this kind of question; tune that one"])
        if stale := [c for c in cs if not _fresh(c)]:
            return at(4, [f"{c['name']}.measured: it was not measured, or its command changed since" for c in stale], cmd.format("measure") + f" {stale[0]['name']}",
                      [f"make it first, if that is not done: {stale[0]['make']}"] if "make" in stale[0] else [])
        best, why = choose(s)
        said = [f"not {n}: {w}" for n, w in why.items()]
        if not best:
            return at(5, ["nothing beats what answers now, so that stays; another candidate may (`candidates`)"], cmd.format("next"), said)
        done += said + [f"the choice: {best['name']}"]
        need = lacks("trial.p", "trial.because", "trial.by", "trial.cost_hours")
        return at(6, need, cmd.format("next" if need else "trial"))
    state, why = outcome(d)
    if state == "waiting":
        return at(6, ["its run on the held-out cases, once"], why)
    done.append(f"{trial['choice']} on the held-out cases: {state} ({why})")
    if state != "holds":
        return {**at(6, [], None, ["what answers now stays, and this file with it. Another try is a new file, with held-out cases that nobody has tried on"]), "ended": True}
    if need := lacks("in_use.share", "in_use.by", "in_use.again_after"):
        return at(7, need, cmd.format("next"))
    u = s["in_use"]
    done.append(f"{u['share']:.0%} of its answers checked again by {u['by']}")
    if new is not None and new >= u["again_after"]:
        return at(7, [f"{new} new examples, and {u['again_after']} are enough to try the ladder again: a new file, some of them held out"], f"morphogen distill new {root} NAME")
    return {**at(7, [], None, [f"tried again after {u['again_after']} new examples (`next --new N` tells)"]), "ended": True}


def _until(d: Distillation, step: int) -> None:
    """Refuses a command whose step has not come."""
    w = where(d)
    if w["step"] < step:
        raise DistillError(f"{d.name}: step {step} ({STEPS[step - 1]}) waits for step {w['step']} ({w['name']}): " + "; ".join(w["missing"]))


# ------------------------------------------------------------------ new, measure, trial, check

def _skill(folder: Path, name: str) -> dict:
    f = folder / "system1" / "decisions.json"
    if not f.is_file():
        raise DistillError(f"{f}: no such file")
    said = json.loads(f.read_text())
    if name not in said:
        raise DistillError(f"{f}: no decision {name}; it has {', '.join(said) or 'none'}")
    return {k: said[name][k] for k in SAME if k in said[name]}


def _of_skill(d: Distillation) -> None:
    dec = d.doc["spec"]["decision"]
    if "skill" in dec and (of := _skill(d.path(dec["skill"]), d.name)) != {k: dec[k] for k in of}:
        raise DistillError(f"{d.name}: not as {dec['skill']} has it now")


def new(root: Path, name: str, skill: str | None = None) -> Path:
    d = Distillation(root, name)
    if d.file.exists():
        raise DistillError(f"{d.file}: it is there; `next` says where it stands")
    if not d.root.is_dir():
        raise DistillError(f"{d.root}: no such folder")
    dec = {**_skill(d.path(skill), name), "skill": skill} if skill else {}
    d.doc = {"apiVersion": "morphogen.dev/v1alpha1", "kind": "Distillation", "metadata": {"name": name}, "spec": {"decision": dec}}
    d.write()
    return d.file


def measure(d: Distillation, which: str, sandbox: Sandbox | None = None) -> dict:
    """Runs one command on the practice cases and keeps what it gave: the mean score, what a case took, what it held in memory."""
    s = d.read()
    _until(d, 3 if which == "now" else 4)
    if "question" in (s.get("trial") or {}):
        raise DistillError(f"{d.name}: its trial is fixed; another candidate is for a new file")
    c = s["now"] if which == "now" else next((c for c in s.get("candidates") or [] if c["name"] == which), None)
    if c is None:
        raise DistillError(f"{which}: neither `now` nor a candidate of {d.name}")
    both, m = _examples(d), s["measure"]
    if "fixed" not in s:
        s["fixed"] = {"at": qs.now(), "sha256": _said(s), **_files(d)}
    with sandbox.open(d.root) if sandbox else nullcontext() as box:
        got = qs._once(_filled(d, c["run"], "practice"), d.root, m.get("timeout_s", 600), "keeps" in m, box)
    if "failed" in got:
        raise DistillError(f"{which}: {got['failed']}" + (f"\n{got['said']}" if got.get("said") else ""))
    if set(got["cases"]) & set(both["held_out"]):
        raise DistillError(f"{which}: it measured held-out cases, which are for the trial alone; nothing of it was kept")
    if set(got["cases"]) != set(both["practice"]):
        raise DistillError(f"{which}: {len(got['cases'])} cases, which are not the {len(both['practice'])} of the practice file")
    if not all(0 <= v <= 1 for v in got["cases"].values()):
        raise DistillError(f"{which}: a score is from 0 to 1")
    if got.get("ms", -1) < 0:
        raise DistillError(f'{which}: it does not say what a case took: {{"cases": {{"ID": score}}, "ms": number}}')
    c["measured"] = {"at": qs.now(), "of": _sha(c["run"]), "score": round(statistics.fmean(got["cases"].values()), 6), "cases": len(got["cases"]), "ms": got["ms"],
                     **({"memory_mb": got["memory_mb"]} if "memory_mb" in got else {}),
                     **({"keeps": round(statistics.fmean(got["keeps"].values()), 6)} if "keeps" in m else {})}
    d.write()
    return c["measured"]


def trial(d: Distillation) -> str:
    """The choice against what answers now, on the held-out cases, as a question that is registered at once: from here on nothing of it changes."""
    s = d.read()
    _until(d, 6)
    t = s.get("trial") or {}
    if "question" in t:
        raise DistillError(f"{d.name}: its trial is {t['question']}; the held-out cases are for one")
    if missing := where(d)["missing"]:
        raise DistillError(f"{d.name}: " + "; ".join(missing))
    for f in sorted((d.root / "distill").glob("*.yaml")):
        other = yaml.load(f.read_text(), Loader)["spec"] if f != d.file else {}
        if "question" in (other.get("trial") or {}) and (other.get("fixed") or {}).get("held_out") == s["fixed"]["held_out"] and other["decision"]["question"] == s["decision"]["question"]:
            raise DistillError(f"{d.name}: {f.stem} had its trial on these held-out cases; another try needs others")
    best, _ = choose(s)
    dec, m, q = s["decision"], s["measure"], qs.Questions(d.root)
    cheaper, name = dec.get("aim") == "cheaper", f"distill-{d.name}"
    if q.path(name).exists():
        raise DistillError(f"{q.path(name)}: there is a question of that name")
    how = {"measure": "ms for a case", "better": "lower", "reads": {"cases": "ms", "keeps": "cases"},
           "keeps": {"measure": m["what"], "better": "higher", "at_most_loss": dec["at_most_loss"]}} if cheaper else \
        {"measure": m["what"], "better": "higher", **({"keeps": m["keeps"]} if "keeps" in m else {})}
    q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": name}, "spec": {
        "question": f"Does {best['name']} answer \"{dec['question']}\" {'as well as what answers now, in less time' if cheaper else 'better than what answers now'}?",
        "kind": "improve", "asked": {"at": qs.now(), "because": f"it was the best of {len(s['candidates'])} on {s['now']['measured']['cases']} practice cases (distill/{d.name}.yaml)"},
        "answers": [{"name": best["name"], "says": f"a {best['kind']} can take over from: {s['now']['kind']}", "p": t["p"], "because": t["because"], "by": t["by"]}],
        "trial": {**how, "now": _filled(d, s["now"]["run"], "held_out"), "tries": {best["name"]: _filled(d, best["run"], "held_out")},
                  "rounds": t.get("rounds", 3 if cheaper else 1), "timeout_s": m.get("timeout_s", 600), "cost_hours": t["cost_hours"]}}})
    qs.register(q, name)
    s["trial"] = {**t, "question": name, "choice": best["name"], "at": qs.now()}
    d.write()
    return name


def check(root: Path) -> tuple[list[str], int]:
    errs, files = [], sorted((Path(root) / "distill").glob("*.yaml"))
    for f in files:
        try:
            d = Distillation(root, f.stem)
            d.read()
            where(d)
        except (ValueError, KeyError, OSError, yaml.YAMLError) as e:
            errs.append(str(e) if str(e).startswith((f.stem, str(f))) else f"{f.stem}: {e}")
    return errs, len(files)


def told(w: dict) -> str:
    lines = [f"{w['decision']}: step {w['step']} of {len(STEPS)}, {w['name']}" + (" (nothing to do)" if w.get("ended") else "")]
    lines += [f"  {n}" for n in w["notes"]] + [f"  missing: {m}" for m in w["missing"]]
    return "\n".join(lines + ([f"  then: {w['then']}"] if w["then"] else []))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="morphogen distill", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("new", "next", "measure", "trial", "check"):
        p = sub.add_parser(n)
        p.add_argument("root", type=Path)
        if n != "check":
            p.add_argument("name")
        if n == "new":
            p.add_argument("--skill", metavar="DIR", help="a skill's folder, from ROOT; NAME is then one of its decisions")
        if n == "next":
            p.add_argument("--new", type=int, metavar="N", help="how many new examples there are since the trial")
            p.add_argument("--json", action="store_true")
        if n == "measure":
            p.add_argument("which", help="`now`, or a candidate's name")
    a = ap.parse_args(argv)
    try:
        if a.cmd == "check":
            errs, n = check(a.root)
            for e in errs:
                print("ERROR", e)
            print("FAILED" if errs else f"{n} decisions, all checks pass")
            return 1 if errs else 0
        if a.cmd == "new":
            print(new(a.root, a.name, a.skill))
        d = Distillation(a.root, a.name)
        if a.cmd == "measure":
            print(json.dumps(measure(d, a.which, qs._sandbox(a.root))))
        elif a.cmd == "trial":
            print(f"questions/{trial(d)}.yaml")
        d.read()
        w = where(d, getattr(a, "new", None))
        print(json.dumps(w, ensure_ascii=False) if getattr(a, "json", False) else told(w))
    except (ValueError, SandboxError, KeyError, OSError, yaml.YAMLError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
