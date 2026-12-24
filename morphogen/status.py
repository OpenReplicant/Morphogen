"""Where a project stands, and the next step: what `morphogen status` reports.

It reads; it never writes. The judge reads the rules from the base commit (the trunk: `main`, or morphogen.local.yaml's
`trunk`), so status compares the trunk with the working tree: a cell counts once it is on the trunk.
Each cell on the trunk is checked with the judge's own checks, so status and the judge agree on what
is ready. The next step follows the map skill's order: one cell first, measured, then improved.

A part needs no `run` for `morphogen maintain`: it is measured by its trial (`questions/trials/PART.yaml`). So `parts` says of each part of the
working tree which of the four things it still lacks (parts.py), and `questions` what a person is asked, in order.
"""

from __future__ import annotations

import os
import datetime
import subprocess
from pathlib import Path

from . import gitsafe, judge as judge_mod, parts, quotes
from .project import FILE, LOCAL, Project, ProjectError, local_path

CATALOG_NAMES = ("catalog-info.yaml", "catalog-info.yml")


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    return gitsafe.run(cwd, *args)


def _catalogs(repo: Path) -> list[str]:
    """Catalog files (`catalog-info.yaml`) in the checkout, tracked or not (ignored files excluded)."""
    p = _git(repo, "ls-files", "--cached", "--others", "--exclude-standard")
    files = p.stdout.splitlines() if p.returncode == 0 else []
    return sorted(f for f in files if Path(f).name in CATALOG_NAMES)


def _load(tree: Path) -> tuple[Project | None, str | None]:
    """The project on `tree`, or None; and a problem that stops it loading."""
    try:
        return Project.load(tree), None
    except ProjectError as e:
        return None, str(e)


def _cell_report(proj: Project, name: str, local: dict, tree: Path | None = None) -> dict:
    c = proj.doc.cells[name]
    out: dict = {"cell": name, "source": proj.sources.get(name, FILE),
                 **{k: v for k, v in (("owner", c.owner), ("lifecycle", c.lifecycle)) if v}}
    if c.lifecycle and proj.doc.autonomy.get(c.lifecycle) == "merge":
        out["autonomy"] = "merge: an agent may merge a pass"
    if not c.run:
        out["ready"] = False
        out["role"] = "container" if any(proj.resolve(x.in_ or "") == name for x in proj.doc.cells.values()) else "part"
        if proj.changes[name]:
            out["change"] = [c.change] if isinstance(c.change, str) else list(c.change)
            out["notes"] = ["no `run`, so the judge does not measure it; `morphogen maintain` works on it with its trial"]
        return out
    problems, notes = [], []
    lc = next((v for k, v in (local.get("cells") or {}).items() if proj.resolve(k) == name), None)
    try:
        spec = proj.spec(name, lc)
        judge_mod._check_spec(spec)
    except (ProjectError, judge_mod.JudgeError) as e:
        problems.append(str(e))
    if tree is not None:
        problems += proj.judged_by_own_change(name, proj.structure().scope(name), tree)
    has_children = any(proj.resolve(x.in_ or "") == name for x in proj.doc.cells.values() if x.in_)
    if not proj.changes[name]:
        if has_children:
            notes.append("no `change` of its own: it is the system its cells' changes are guarded against")
        else:
            problems.append("no `change`: nothing in it may change, so no candidate can pass")
    if not c.better:
        notes.append("no `better`: judged on wall_seconds lower")
    if not proj.structure().tests_for_cell(name) and not c.tests:
        notes.append("no tests: nothing says what it must keep doing")
    if c.score and not (lc or {}).get("private"):
        notes.append(f"its scorer has no held-out answers named in {LOCAL} (cells: {{{name}: {{private: PATH}}}})")
    elif c.score:
        v = int((lc or {}).get("verdicts", judge_mod.HELDOUT_VERDICTS))
        a = float((lc or {}).get("alpha", judge_mod.HELDOUT_ALPHA)) / v if v else 0.01
        notes.append(f"a verdict here runs at alpha {a:g}: its held-out cases must fall in at least "
                     f"{judge_mod.groups_needed(a)} groups (documents) that all win, or the judge refuses the set "
                     "as too small to pass (PLAN 8r)")
    out.update(ready=not problems, change=list(c.change) if isinstance(c.change, list) else [c.change] if c.change else [])
    if problems:
        out["problems"] = problems
    if notes:
        out["notes"] = notes
    return out


def _history(evidence, name: str) -> dict:
    """The judge's measurements and verdicts on a cell, the last verdict, and how old the newest
    evidence is (days), so stale evidence shows."""
    counts: dict = {"measurements": 0, "verdicts": 0, "passes": 0}
    newest = None
    for r in evidence.dump():
        subj = r.get("subject") or {}
        if r.get("by") != "judge" or name not in (subj.get("system"), (subj.get("path") or "").removeprefix("cell:")):
            continue
        if r.get("kind") == "measurement":
            counts["measurements"] += 1
        elif r.get("kind") == "verdict":
            counts["verdicts"] += 1
            counts["passes"] += r.get("verdict") == "pass"
            counts["last_verdict"] = {"verdict": r.get("verdict"), "at": r.get("at"),
                                      "candidate": (r.get("refs") or {}).get("candidate"),
                                      **({"gate": r["gate"]["decision"]} if r.get("gate") else {})}
        else:
            continue
        newest = r.get("at") or newest
    if newest:
        try:
            then = datetime.datetime.strptime(newest, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.UTC)
            counts["evidence_age_days"] = round((datetime.datetime.now(datetime.UTC) - then).total_seconds()
                                                / 86400, 1)
        except ValueError:
            pass
    return counts


def status(start: Path, cfg: dict | None = None, evidence=None) -> dict:
    """The project's sources, its cells on the trunk and in the working tree, what is missing, and
    the next step. `cfg` is load_config's result; `evidence` the project's log."""
    start = Path(start)
    out: dict = {"project": str(start)}
    p = _git(start, "rev-parse", "--show-toplevel")
    if p.returncode != 0:
        out["next"] = "this is not a git repository: `git init`, commit, and name the trunk `main`. " \
                      "The judge reads its rules from a commit."
        return out
    repo = Path(p.stdout.strip()).resolve()
    cfg = cfg or {}
    trunk = cfg.get("trunk", "main")
    local = cfg.get("local") or {}
    out.update(project=str(repo), trunk=trunk)

    work, work_problem = _load(repo)
    catalogs = _catalogs(repo)
    sources = {
        FILE: (repo / FILE).exists(),
        LOCAL: local_path(repo).exists(),
        "catalog": {"read": list(work.rule_files) if work else [], "found": catalogs},
    }
    out["sources"] = sources
    missing: list[str] = []
    if _git(repo, "ls-files", "--error-unmatch", LOCAL).returncode == 0:
        missing.append(f"{LOCAL} is committed: it holds held-out paths and the sandbox; remove it from git")
    elif sources[LOCAL] and _git(repo, "check-ignore", "-q", LOCAL).returncode != 0:
        missing.append(f"{LOCAL} is not in .gitignore: add it, so it is never committed")
    unread = [f for f in catalogs if f not in sources["catalog"]["read"]]
    if os.environ.get("MORPHOGEN_LOCAL") and (repo / LOCAL).exists():
        missing.append(f"a {LOCAL} in the checkout is ignored: MORPHOGEN_LOCAL names the operator's file "
                       f"({local_path(repo)}); someone with write access to the checkout may have put it there")
    if unread and work is not None:
        missing.append(f"catalog files Morphogen does not read: {', '.join(unread)} "
                       f"(name them as targets of a Location in {FILE})")

    base_sha = None
    if gitsafe.branch(repo, trunk):
        base_sha = judge_mod.resolve(repo, trunk)
    out["base"] = base_sha

    base, base_problem = None, None
    if base_sha:
        with judge_mod.worktrees(repo, [base_sha]) as (btree,):
            base, base_problem = _load(btree)
            cells = [_cell_report(base, n, local, btree) for n in base.doc.cells] if base else []
            errors = base.errors() if base else []
    else:
        cells, errors = [], []
    if evidence is not None:
        for c in cells:
            if c.get("ready"):
                c.update(_history(evidence, c["cell"]))
    out["cells"] = cells
    if errors:
        out["errors"] = errors
    if base_problem:
        out["errors"] = [base_problem]

    # the working tree against the trunk
    drafted = sorted(set(work.doc.cells) - set(base.doc.cells if base else ())) if work else []
    if drafted:
        out["drafted"] = drafted
    if work_problem:
        missing.append(f"the catalog in the working tree does not load: {work_problem}")
    elif work and work.errors():
        missing.append(f"the catalog in the working tree has errors: {'; '.join(work.errors())}")
    if base:
        untested = [i for i, spec in base.structure().interfaces.items() if not spec.tests]
        if untested:
            missing.append(f"interfaces without tests: {', '.join(sorted(untested))}")
    out["missing"] = missing
    if work:
        out["parts"] = parts.check(repo / FILE)["parts"]
        out["questions"] = parts.ordered(quotes.check(repo / FILE)["questions"])
    out["next"] = _next(out, work, base, catalogs, unread)
    return out


def _next(out: dict, work: Project | None, base: Project | None, catalogs: list[str], unread: list[str]) -> str:
    trunk = out["trunk"]
    if not out["base"]:
        return f"no commit on `{trunk}` yet: commit the project there first; the judge reads its rules from it"
    if out.get("errors"):
        return f"fix the structure on `{trunk}` (the judge refuses it until then): " + "; ".join(out["errors"])
    if base is None:
        if work is not None:
            return (f"the catalog ({FILE}) is drafted but not on `{trunk}`: commit it on a branch and open a pull "
                    "request; the operator merges it. Until then `probe` can practise against it; no verdict rests on it"
                + _still(out))
        if catalogs:
            return (f"{', '.join(catalogs)} is not the project's catalog root: the root is {FILE} at the repository "
                    "root (a Location may name this file as a target). Add `spec.morphogen` with a `goal` and `change` "
                    "to the one part to improve, and a trial (the map skill, sections 2 and 4)")
        return ("no catalog yet: ask the operator what to improve and how they would know it improved, then write "
                f"{FILE} with one Component whose `spec.morphogen` has a `goal` and `change`, and a trial (the map skill; "
                "`morphogen init` writes these for one file)")
    ready = [c for c in out["cells"] if c.get("ready")]
    if not ready:
        broken = [c for c in out["cells"] if c.get("problems")]
        if broken:
            c = broken[0]
            return f"cell {c['cell']} is not ready to judge: {c['problems'][0]}"
        return _maintained(out, trunk)
    if out.get("drafted"):
        return (f"cells drafted but not on `{trunk}`: {', '.join(out['drafted'])}; commit them on a branch for "
                "the operator to merge")
    if not any("measurements" in c for c in ready):
        c = ready[0]
        return f"measure cell:{c['cell']}, then change it on a branch, commit, and judge it"
    unmeasured = [c for c in ready if not c["measurements"] and not c["verdicts"]]
    if unmeasured:
        return f"measure cell:{unmeasured[0]['cell']} on `{trunk}`, to see where it stands"
    unjudged = [c for c in ready if not c["verdicts"] and c.get("change")]
    if unjudged:
        c = unjudged[0]
        return (f"improve cell:{c['cell']}: change it on a branch within its `change`, commit, and judge it; "
                "or tune it if its `change` has settings with ranges")
    return ("every cell on the trunk has a verdict; pick the next to improve, or map the cells around one "
            "a change could break (the map skill, step 2)")


def _still(out: dict) -> str:
    """What the parts lack and what is to be asked, for the end of a next step."""
    lacks = [f"{p['part']}: {m}" for p in out.get("parts", []) for m in p["missing"]]
    ask = out.get("questions") or []
    return (f". Still missing: {lacks[0]}" + (f" (and {len(lacks) - 1} more under `parts`)" if len(lacks) > 1 else "") if lacks else "") + (
        f". To ask a person, first: {ask[0]['ask']}" if ask else "")


def _maintained(out: dict, trunk: str) -> str:
    """The next step where the judge measures no cell: `morphogen maintain` needs none, only a part with a trial."""
    if out.get("drafted"):
        return f"parts drafted but not on `{trunk}`: {', '.join(out['drafted'])}; commit them on a branch for the operator to merge" + _still(out)
    known = out.get("parts", [])
    tried = [p["part"] for p in known if p["change"] and (p["trial"] or "").startswith("questions/")]
    if tried:
        name = tried[0].rsplit("/", 1)[-1]
        asked = any((Path(out["project"]) / "questions").glob("*.yaml"))
        return ("`morphogen maintain` carries the questions on, one at a time" if asked else
                f"`morphogen questions try . {name}` says whether its trial works; then `morphogen ask \"...\"` and `morphogen maintain`") + _still(out)
    if known:
        return "no part has a trial yet, and `morphogen maintain` begins with the first (the map skill, section 4)" + _still(out)
    return ("no part says what may change: give the part to improve a `goal` and `change` (the map skill), and a trial for `morphogen maintain`, "
            "or `run`, `better` and `tests` for the judge") + _still(out)
