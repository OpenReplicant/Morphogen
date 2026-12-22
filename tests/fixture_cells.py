"""The classifier in the cell format: one catalog with the cells, their `change`, `run`,
`better` and `tests`, and the interfaces; the held-out answers named in an uncommitted
morphogen.local.yaml."""

import json
import os
import shutil
import sys
import tempfile
import unittest.mock
from pathlib import Path

import yaml

from morphogen.documents import load_config
from morphogen.evidence import Evidence
from tests.catalog import FILE, dump
from tests.fixture import SANDBOX, git, judge_mod
from tests.fixture_scored import (CLASSIFY, CLASSIFY_BENCH, CLASSIFY_SCORE, CLASSIFY_SCORE_NOTES, CLASSIFY_TEST,
                                  CONTRACT_TEST, GOLD, INPUTS)

CELLS_CONTRACT = CONTRACT_TEST.replace("targets/classify", "classify")


def cells_doc(code: bool = False) -> dict:
    """`code`: the classifier's whole file may change, except LIMIT; otherwise only THRESHOLD, in 0..100."""
    classify = {
        "in": "app",
        "dir": "classify",
        "change": "classify/classify.py" if code else "classify/classify.py#THRESHOLD in 0..100",
        "run": "python bench.py",
        "better": {"accuracy": {"higher": True, "min": 0.05, "gain": "absolute", "aggregate": "mean"}},
        "score": "python score.py",
        "tests": "python -m unittest -q test_classify",
        "rounds": {"warmup": 0, "repeats": 4, "max_repeats": 8},
        "timeout": 60,
        "provides": "labels",
    }
    if code:
        classify["keep"] = "classify/classify.py#LIMIT"
    return {
        "sandbox": SANDBOX,
        "budget": {"trials_per_day": 0},
        "cells": {"app": {}, "classify": classify, "report": {"in": "app", "consumes": "labels"}},
        "interfaces": {"labels": "python -m unittest -q contracts.test_labels"},
    }


class CellsProject:
    """A git repository on main with the classifier described in its catalog."""

    target = "cell:classify"

    def __init__(self, code: bool = False, search: bool = False, selection: int | None = None):
        """`selection`: a second set for the improve loop to choose on, whose right threshold is this one."""
        self.tmp, self.code = Path(tempfile.mkdtemp()), code
        self.repo = self.tmp / "proj"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.com")
        git(self.repo, "config", "user.name", "test")
        self.private_dir = Path(tempfile.mkdtemp(prefix="morphogen-private-"))
        (self.private_dir / "gold.json").write_text(json.dumps(GOLD))
        files = {
            "classify/classify.py": CLASSIFY + ("LIMIT = 100\n" if code else ""),
            "classify/bench.py": CLASSIFY_BENCH,
            "classify/score.py": CLASSIFY_SCORE,
            "classify/test_classify.py": CLASSIFY_TEST,
            "classify/inputs.json": json.dumps(INPUTS),
            "contracts/__init__.py": "",
            "contracts/test_labels.py": CELLS_CONTRACT,
            FILE: dump(cells_doc(code)),
        }
        for rel, text in files.items():
            self.write(rel, text)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "base")
        local = {"cells": {"classify": {"private": str(self.private_dir)}}}
        if search:
            local["cells"]["classify"]["search"] = str(self.private_dir)
        self.selection_dir = Path(tempfile.mkdtemp(prefix="morphogen-selection-"))
        if selection is not None:
            (self.selection_dir / "gold.json").write_text(json.dumps(["high" if x >= selection else "low" for x in INPUTS]))
            local["cells"]["classify"]["selection"] = str(self.selection_dir)
        if SANDBOX == "none":
            local["unhidden_answers"] = True   # no container here: runs can read the answers (judge._check_runner)
        self.write("morphogen.local.yaml", yaml.safe_dump(local))   # never committed
        (self.repo / ".git" / "info" / "exclude").write_text("morphogen.local.yaml\n")
        self.cfg = load_config(self.repo)
        self.evidence = Evidence.for_project(self.repo)

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def branch(self, name, files=None, delete=(), links=None):
        """Commit a candidate: `files` and `delete` are repository paths; `links` maps a path to a
        symlink target."""
        git(self.repo, "checkout", "-q", "-B", name, "main")
        for rel, text in (files or {}).items():
            self.write(rel, text)
        for rel in delete:
            (self.repo / rel).unlink()
        for rel, to in (links or {}).items():
            p = self.repo / rel
            if p.exists() or p.is_symlink():
                p.unlink()
            p.symlink_to(to)
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", name)
        git(self.repo, "checkout", "-q", "main")
        return name

    def judge(self, candidate, target=None):
        return judge_mod.judge(self.repo, self.cfg, target or self.target, "main", candidate, self.evidence)

    def change(self, candidate):
        """A change that claims no improvement, judged by the base's rules (judge.judge_change)."""
        return judge_mod.judge_change(self.repo, self.cfg, "main", candidate, self.evidence)

    def set_local(self, **cell):
        """Change the cell's entry in morphogen.local.yaml, as the operator would."""
        local = yaml.safe_load((self.repo / "morphogen.local.yaml").read_text())
        local["cells"]["classify"].update(cell)
        self.write("morphogen.local.yaml", yaml.safe_dump(local))
        self.cfg = load_config(self.repo)

    def approve(self, optimizers):
        """Commit `optimizers:` on the classify cell to main (the base the loop reads)."""
        doc = cells_doc(self.code)
        doc["cells"]["classify"]["optimizers"] = optimizers
        self.write(FILE, dump(doc))
        git(self.repo, "add", FILE)
        git(self.repo, "commit", "-q", "-m", "approve optimizers")
        self.cfg = load_config(self.repo)

    def close(self):
        shutil.rmtree(self.selection_dir, ignore_errors=True)
        shutil.rmtree(self.tmp, ignore_errors=True)
        shutil.rmtree(self.private_dir, ignore_errors=True)


def commit_of(repo, ref="main") -> str:
    return judge_mod.resolve(repo, ref)


# An agent for the improve loop's worker approach: it keeps the task it was given in $STEPS_DIR/tasks.jsonl and sets
# THRESHOLD to the next number of $STEPS_DIR/steps.json. $STEPS_DIR/also.py, when there, runs too (what a cheat adds).
STEP_WORKER = '''import json, os, re
d = os.environ["STEPS_DIR"]
task = json.load(open(os.environ["MORPHOGEN_TASK"]))
open(d + "/tasks.jsonl", "a").write(json.dumps(task) + "\\n")
steps = json.load(open(d + "/steps.json"))
t = steps.pop(0)
json.dump(steps, open(d + "/steps.json", "w"))
p = "classify/classify.py"
s = open(p).read()
open(p, "w").write(re.sub(r"THRESHOLD = \\d+", f"THRESHOLD = {t}", s))
if os.path.exists(d + "/also.py"):
    exec(open(d + "/also.py").read())
print(f"set it to {t}")
'''


class StepWorker:
    """For a TestCase: the improve loop on the classifier, with the agent above."""

    def project(self, **kw):
        self.p = CellsProject(search=True, **kw)
        self.addCleanup(self.p.close)
        self.p.approve(["worker"])
        self.d = Path(tempfile.mkdtemp(prefix="morphogen-steps-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "worker.py").write_text(STEP_WORKER)
        return self.p

    def noting(self, **kw):
        """A project whose scorer writes notes, each naming its question set: PRACTICE, CHOICE or HELDOUT."""
        p = self.project(**kw)
        practice = self.d / "practice"
        shutil.copytree(p.private_dir, practice)
        for d, mark in ((practice, "PRACTICE"), (p.selection_dir, "CHOICE"), (p.private_dir, "HELDOUT")):
            (d / "mark.txt").write_text(mark)
        # practice asks something else than the held-out answers do
        gold = json.loads((practice / "gold.json").read_text())
        (practice / "gold.json").write_text(json.dumps(gold[:-1] + ["low"]))
        p.set_local(search=str(practice))
        p.write("classify/score.py", CLASSIFY_SCORE_NOTES)
        git(p.repo, "commit", "-qam", "a scorer with notes")
        return p

    def run_steps(self, steps, also="", archive=True, **kw):
        from morphogen import improve
        (self.d / "steps.json").write_text(json.dumps(steps))
        (self.d / "also.py").write_text(also)
        with unittest.mock.patch.dict(os.environ, {"STEPS_DIR": str(self.d)}):
            return improve.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=len(steps), rounds=1,
                                   proposals=self.d / "out", archive=archive,
                                   worker_command=f"{sys.executable} {self.d / 'worker.py'}", **kw)

    def tasks(self):
        return [json.loads(x) for x in (self.d / "tasks.jsonl").read_text().splitlines()]
