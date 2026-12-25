"""The parts of a map that can be improved, and what each still lacks: what it is for, a goal that can be measured, what may change, and a trial.

A part is an entity with a `goal`, a `change` or a `no_trial` under `spec.morphogen` (the `map` skill, section 4). A whole whose parts are on the
map can have a goal too; what may change is then theirs to say. For a part that the judge measures (`run`), `better` and `run` are goal and trial.

    goal:
      measure: seconds to an answer, the median of a day    # what is counted, over what, and its unit
      better: lower
      target: 60       # a person's; without it, somebody has to be asked
      now: 57          # without it: not measured yet
    change: prompts/reader.md
    no_trial: 20 recorded questions with their right answers are needed    # as long as there is no questions/trials/PART.yaml

A number has to be in the entity's evidence, in a quote, or in its assumptions (`morphogen.dev/assumptions`, one a line, what was assumed and why), so
that none is made up without a word. A target that nobody knows is asked for (`morphogen.dev/questions`), or an assumption says so, beginning with
"No target": it can wait. A part of which there is no file yet needs no `change`, only a `no_trial` that says so. A program cannot see more than that:
whether the goal is the right one is for a person.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from . import backstage, quotes
from .project import Project, _glob_re
from .structure import Finding

ASSUMPTIONS = "morphogen.dev/assumptions"
NUMBER = re.compile(r"(?<![\w.,])-?\d+(?:[.,]\d+)*")
NO_TARGET = re.compile(r"no target\b", re.I)
ORDER = re.compile(r"(\d+)[.)]\s")


def _lines(entity: dict, annotation: str) -> list[str]:
    return [x for x in map(str.strip, str((entity["metadata"].get("annotations") or {}).get(annotation) or "").splitlines()) if x]


def _numbers(text: str) -> set[float]:
    """Every number written in `text`, a comma read both ways (1,250 and 0,5), and per cent as a share too."""
    out = set()
    for m in NUMBER.finditer(text):
        for s in (m[0].replace(",", ""), m[0].replace(".", "").replace(",", ".")):
            try:
                n = float(s)
            except ValueError:
                continue
            out |= {n, round(n / 100, 9)} if re.match(r"\s*(%|per ?cent)", text[m.end():]) else {n}
    return out


def ordered(questions: list[dict]) -> list[dict]:
    """The open questions as they are to be asked: by the number each begins with ("1. ..."), then those without one."""
    def place(q):
        m = ORDER.match(q["ask"])
        return int(m[1]) if m else float("inf")
    return sorted(questions, key=place)


def goals(root: str | Path, file: str = "catalog-info.yaml") -> dict[str, dict]:
    """The goal of each part of the map at `root` that has one, by the name that the project has for it."""
    if not (Path(root) / file).is_file():
        return {}
    out = {}
    for e in backstage.read([file], backstage.fs_reader(Path(root)))[0]:
        md, goal = e["metadata"], ((e.get("spec") or {}).get("morphogen") or {}).get("goal")
        if goal:
            out[backstage.ref_name(md["name"], str(e["kind"]).lower(), str(md.get("namespace") or "default").lower())] = goal
    return out


def _has(root: Path, path: str) -> bool:
    if not re.search(r"[*?]|/$", path):
        return (root / path).is_file()
    top = root / re.split(r"[*?]", path)[0].rpartition("/")[0]
    return any(f.is_file() and _glob_re(path).match(f.relative_to(root).as_posix()) for f in top.rglob("*"))


def check(file: str | Path) -> dict:
    """{parts: [{part, for, goal, change, trial, built, assumed, missing}], findings}: the parts of the catalog at `file`."""
    file = Path(file)
    root = file.parent
    project = Project.load(root, file.name)
    entities, _ = backstage.read([file.name], backstage.fs_reader(root))
    cells = project.doc.cells if project else {}
    inside = {project.resolve(c.in_) for c in cells.values() if c.in_}
    parts, findings = [], []
    for e in entities:
        kind, md = str(e["kind"]).lower(), e["metadata"]
        if kind not in backstage.CELL_KINDS:
            continue
        name = backstage.ref_name(md["name"], kind, str(md.get("namespace") or "default").lower())
        rules = (e.get("spec") or {}).get("morphogen") or {}
        cell, goal, none = cells.get(name), rules.get("goal"), rules.get("no_trial")
        if not cell or not (goal or none or project.changes[name]):
            continue
        lacks: list[tuple[str, str]] = []
        change, whole = [c["path"] for c in project.changes[name]], name in inside and not project.changes[name]
        if not md.get("description"):
            lacks.append(("part-no-purpose", "nothing says what it is for (`description`)"))

        assumed = _lines(e, ASSUMPTIONS)
        waits = next((x for x in assumed if NO_TARGET.match(x)), None)
        said = " ".join([m[3] for x in _lines(e, quotes.EVIDENCE) if (m := quotes.LINE.fullmatch(x))] + assumed)
        if goal:
            for k in ("target", "now"):
                if goal.get(k) is not None and float(goal[k]) not in _numbers(said):
                    lacks.append(("part-no-source", f"its goal's `{k}`, {goal[k]}, is in no quote of its evidence and in none of its assumptions"))
            if goal.get("target") is None and not waits and not _lines(e, quotes.QUESTIONS):
                lacks.append(("part-no-target", f"its goal has no `target`: ask for it ({quotes.QUESTIONS}), or, when that can wait, write "
                              f"\"No target: why\" into its assumptions ({ASSUMPTIONS}). Do not make one up"))
        elif not (cell.run and cell.better):
            lacks.append(("part-no-goal", "no `goal`: how anybody would see that it got better"))

        built = whole or any(_has(root, p) for p in change)
        if not change and not whole and not none:
            lacks.append(("part-no-change", "no `change`: what may change in it"))
        elif change and not built and not none:
            lacks.append(("part-no-file", f"`change` names no file that is there ({', '.join(change)}); if it is not built yet, say so in `no_trial`"))

        rel = f"questions/trials/{name.rsplit('/', 1)[-1]}.yaml"
        trial = rel if (root / rel).is_file() else "the judge's `run`" if cell.run else None
        if trial == rel:
            if none:
                lacks.append(("part-no-trial", f"`no_trial` is out of date: there is {rel}"))
            try:
                t = yaml.safe_load((root / rel).read_text())
            except yaml.YAMLError:
                t = None
            if isinstance(t, dict) and goal:        # what the trial leaves out is as in the goal
                t = {**{k: goal[k] for k in ("measure", "better") if k in goal}, **t}
            if not isinstance(t, dict) or not t.get("run") or not t.get("measure") or t.get("better") not in ("higher", "lower"):
                lacks.append(("part-no-trial", f"{rel} does not say `measure`, `better` and `run`"))
            elif goal and t["better"] != goal.get("better"):
                lacks.append(("part-no-trial", f"{rel} takes {t['better']} for better, and the goal {goal.get('better')}"))
        elif not trial and not none and not whole:
            lacks.append(("part-no-trial", f"no trial ({rel}), and `no_trial` does not say what one would need"))

        parts.append({"part": name, "for": md.get("description"),
                      "goal": {**{k: v for k, v in goal.items() if k != "kpi"}, "now": goal.get("now", "not measured yet"),
                               "target": goal.get("target", waits or "to be asked")} if goal else {"better": cell.better} if cell.better else None,
                      "change": change or ("in its parts" if whole else "no file yet" if none else None),
                      "trial": trial or (f"none: {none}" if none else "in its parts" if whole else None),
                      **({} if built else {"built": False}), "assumed": assumed, "missing": [m for _, m in lacks]})
        findings += [Finding("warning", k, name, m) for k, m in lacks]
    return {"parts": parts, "findings": findings}


def kpis(file: str | Path) -> dict:
    """The system layer's KPI file (system/lib/morphogen/kpi.ex) out of the goals that say how they are watched (`kpi`). A goal without a target
    has no limit to watch, and is left out."""
    file = Path(file)
    entities, _ = backstage.read([file.name], backstage.fs_reader(file.parent))
    Project.load(file.parent, file.name)      # refuses a goal that is not well formed
    out = []
    for e in entities:
        goal = (((e.get("spec") or {}).get("morphogen") or {}).get("goal")) or {}
        if goal.get("kpi") and goal.get("target") is not None:
            name = str(e["metadata"]["name"]).lower()
            out.append({"name": name, "about": name, **goal["kpi"], "threshold": {"gt" if goal["better"] == "lower" else "lt": goal["target"]}})
    return {"patterns": out}
