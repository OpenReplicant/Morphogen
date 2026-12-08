"""The drop-in improve loop (PLAN 8g): `morphogen improve cell:NAME`.

One cell, by the base's rules: only the optimizers the cell approves (`optimizers:` on the cell, read from the
base commit, default deny), probes scored on the `search` set and never on the held-out answers, one verdict on
the best through the judge, and a proposal file with its evidence. Merging stays a person's.

The trigger is a request, or an events file (PLAN 8u): the router's diagnoses name a cell and an approach, and a
diagnosis whose approach the cell approves starts this loop. An event can start a candidate, never decide one.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import tempfile
import time
from pathlib import Path

from . import events as events_mod
from . import judge as judge_mod
from .optimize import CATALOG, diagnostics, make, prior_from_evidence, tune

WORKER = "worker"   # the approach that is not an optimizer: an agent edits the cell's files (see `worker`)
from .project import FILE, Project, ProjectError, git_reader, read_catalog


def _cell_at(repo: Path, base_sha: str, target: str) -> tuple[str, list[str], Project]:
    """The cell `target` names on the base, and the optimizers it approves there."""
    try:
        proj = Project.from_parts(*read_catalog(git_reader(repo, base_sha), [FILE]))
    except (ProjectError, OSError) as e:
        raise judge_mod.JudgeError(f"the catalog on the base: {e}") from None
    name = proj.resolve(target[len("cell:"):] if target.startswith("cell:") else target)
    if name not in proj.doc.cells:
        raise judge_mod.JudgeError(f"no cell {target!r} on the base")
    c = proj.doc.cells[name]
    return name, [c.optimizers] if isinstance(c.optimizers, str) else list(c.optimizers), proj


def _local_cell(cfg: dict, name: str, proj: Project) -> dict:
    """morphogen.local.yaml's entry for the cell, named as written or by its ref (as the judge reads it)."""
    cells = (cfg.get("local") or {}).get("cells") or {}
    return next((v for k, v in cells.items() if proj.resolve(k) == name), None) or {}


def plan(repo: Path, cfg: dict, target: str, base: str = "main", optimizer: str | None = None) -> dict:
    """What `improve` would do, decided before anything runs: the cell, its approved optimizers, the one to use
    (or the selector over them), or why it refuses."""
    base_sha = judge_mod.resolve(repo, base)
    name, approved, proj = _cell_at(repo, base_sha, target)
    out = {"cell": name, "base": base_sha, "approved": approved}
    if not approved:
        return {**out, "refused": f"cell {name} approves no optimizer: add `optimizers:` to its spec.morphogen "
                                  "(names from `morphogen optimizers`) on the trunk"}
    unknown = [n for n in approved if n not in CATALOG and n != WORKER]
    if unknown:
        return {**out, "refused": f"cell {name} approves {unknown}, not in the catalog"}
    if optimizer and optimizer not in approved:
        return {**out, "refused": f"{optimizer} is not among the optimizers cell {name} approves ({approved})"}
    local = _local_cell(cfg, name, proj)
    if local.get("private") and not local.get("search"):
        return {**out, "refused": f"cell {name} has held-out answers (`private`) but no `search` set in "
                                  "morphogen.local.yaml: probes would score on the answers a verdict is scored on"}
    if optimizer == WORKER or approved == [WORKER]:
        return {**out, "use": WORKER, "members": [WORKER]}
    usable = [n for n in ([optimizer] if optimizer else approved) if n != WORKER and CATALOG[n].available()
              and CATALOG[n].kind != "meta"]
    if not usable:
        return {**out, "refused": f"none of {approved} is available here (see `morphogen optimizers`)"}
    return {**out, "use": usable[0] if len(usable) == 1 else "selector", "members": usable}


def improve(repo: Path, cfg: dict, target: str, evidence, base: str = "main", optimizer: str | None = None,
            trials: int = 20, rounds: int = 2, trigger: dict | None = None, proposals: Path | None = None,
            worker_command: str | None = None) -> dict:
    """Run the loop on one cell; write the proposal file. Returns the proposal. With the worker approach,
    `trials` is the number of attempts."""
    p = plan(repo, cfg, target, base, optimizer)
    proposal = {"schema": "improve-proposal.v1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "target": f"cell:{p['cell']}", "base": p["base"], "approved": p["approved"]}
    if trigger:
        proposal["trigger"] = trigger
    if "refused" in p:
        proposal["refused"] = p["refused"]
        return _write(proposal, proposals, repo)
    if p["use"] == WORKER:
        r = worker(repo, cfg, p["cell"], p["base"], evidence, worker_command, attempts=trials, rounds=rounds,
                   trigger=trigger)
        proposal.update({"optimizer": WORKER, "members": [WORKER], "trials": r["trials"], "verdict": r.get("verdict")})
        if "note" in r:
            proposal["note"] = r["note"]
        if r.get("best"):
            proposal["best"] = r["best"]
            proposal["evidence"] = {"verdict_seq": (r.get("judge") or {}).get("evidence_seq")}
            proposal["next"] = (f"a person reviews and merges {r['best']['branch']}" if r["verdict"] == "pass"
                                else "nothing to merge: the judge did not pass the best probe")
        return _write(proposal, proposals, repo)
    prior = prior_from_evidence(evidence, f"cell:{p['cell']}") if p["use"] == "selector" else None
    opt = make(p["use"], trials=trials, members=p["members"], prior=prior) if p["use"] == "selector" \
        else make(p["use"], trials=trials)
    r = tune(repo, cfg, f"cell:{p['cell']}", opt, evidence, base=p["base"], rounds=rounds, max_trials=trials,
             cell=p["cell"], prior=prior)
    proposal.update({"optimizer": p["use"], "members": p["members"], "trials": r["trials"],
                     "verdict": r.get("verdict")})
    for k in ("prior_from_evidence", "note"):
        if k in r:
            proposal[k] = r[k]
    if r.get("best"):
        j = r.get("judge") or {}
        proposal["best"] = {k: r["best"][k] for k in ("branch", "probe_gain", "optimizer")}
        proposal["evidence"] = {"verdict_seq": j.get("evidence_seq")}
        proposal["next"] = (f"a person reviews and merges {r['best']['branch']}" if r["verdict"] == "pass"
                            else "nothing to merge: the judge did not pass the best probe")
    return _write(proposal, proposals, repo)


# --- the worker: an agent that edits the cell's files


DEFAULT_WORKER = ("claude -p --model sonnet --permission-mode acceptEdits --tools Read,Edit,Write,Glob,Grep "
                  "--strict-mcp-config --no-session-persistence")


def task_for(proj: Project, name: str, trigger: dict | None, history: list[dict]) -> dict:
    """What the worker is told: the cell's objective and what it may change, why it was started, and what the
    probes said of earlier attempts. Never where the held-out answers or the search set are, and no scores of the
    judge's: only the probe's diagnostics, as every optimizer gets."""
    c = proj.doc.cells[name]
    listed = lambda v: [v] if isinstance(v, str) else list(v)
    t = {"schema": "worker-task.v1", "cell": name, "description": c.description or "",
         "change": listed(c.change), "keep": listed(c.keep), "tests": listed(c.tests), "run": c.run}
    if trigger:
        d = trigger.get("diagnosis") or {}
        t["why"] = {k: d[k] for k in ("signature", "why", "count", "severity") if k in d}
        if trigger.get("details"):
            t["why"]["details"] = trigger["details"][:5]
    if history:
        t["earlier_attempts"] = history[-3:]
    return t


def prompt_of(task: dict) -> str:
    return ("You are fixing one cell of a software system, in the repository checked out in this directory.\n"
            "Edit only files that the `change` globs below match, and never a setting `keep` names. Do not edit "
            "tests. You cannot run anything; read the code, make the smallest change that fixes the problem, "
            "and stop. A separate judge will measure your change on cases you cannot see.\n\n"
            "The task, as JSON:\n" + json.dumps(task, indent=1))


def worker(repo: Path, cfg: dict, name: str, base_sha: str, evidence, command: str | None = None,
           attempts: int = 1, rounds: int = 2, trigger: dict | None = None, timeout: int = 1800) -> dict:
    """Up to `attempts` candidates written by an agent: each in a fresh checkout of the base, given the task on
    standard input (and as $MORPHOGEN_TASK, a file outside the checkout), committed on a branch, probed; the
    probe's diagnostics go into the next attempt's task. The best probe with a gain goes to the judge once.
    `command` is any program that edits the files in its working directory; default: Claude Code (sonnet),
    file tools only. Like every optimizer it never holds the evaluator."""
    proj = Project.from_parts(*read_catalog(git_reader(repo, base_sha), [FILE]))
    subject = f"cell:{name}"
    metrics = judge_mod._check_spec(proj.spec(name, _local_cell(cfg, name, proj)))
    primary = next(k for k, v in metrics.items() if v.get("primary"))
    trials, history = [], []
    cmd = shlex.split(command or DEFAULT_WORKER)
    for i in range(1, attempts + 1):
        task = task_for(proj, name, trigger, history)
        branch = f"morphogen/improve/{name}/worker-{i}-{base_sha[:7]}"
        with tempfile.TemporaryDirectory(prefix="morphogen-worker-") as tmp:
            work, tf = Path(tmp) / "w", Path(tmp) / "task.json"
            tf.write_text(json.dumps(task, indent=1))
            _git(repo, "worktree", "add", "--quiet", "-B", branch, str(work), base_sha)
            try:
                try:
                    r = subprocess.run(cmd, cwd=work, input=prompt_of(task), capture_output=True, text=True,
                                       timeout=timeout, env={**os.environ, "MORPHOGEN_TASK": str(tf)})
                    failed = "" if r.returncode == 0 else f"the worker exited {r.returncode}: {(r.stderr or r.stdout)[-300:]}"
                except (OSError, subprocess.TimeoutExpired) as e:
                    failed = f"the worker did not run: {e}"
                _git(work, "add", "-A")
                changed = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=work).returncode != 0
                if changed:
                    _git(work, "commit", "--quiet", "-m", f"improve {name} (worker, attempt {i})")
            finally:
                subprocess.run(["git", "worktree", "remove", "--force", str(work)], cwd=repo, capture_output=True)
        if failed or not changed:
            why = failed or "the worker changed nothing"
            trials.append({"branch": "", "probe_gain": None, "optimizer": WORKER, "refused": why})
            history.append({"attempt": i, "result": why})
            subprocess.run(["git", "branch", "-D", branch], cwd=repo, capture_output=True)
            continue
        pr = judge_mod.probe(repo, cfg, subject, branch, evidence, base=base_sha, cases=1, rounds=rounds, cell=name)
        ok = not (pr.get("forbidden") or pr.get("parameter_violations")) and \
            (pr.get("check") or {"passed": True}).get("passed", True) and \
            all(x["passed"] for x in pr.get("interfaces", []))
        gain = (pr.get("metrics") or {}).get(primary, {}).get("gain") if ok else None
        trials.append({"branch": branch, "probe_gain": gain, "optimizer": WORKER})
        history.append({"attempt": i, "probe": diagnostics(pr), "probe_gain": gain})
        if gain is not None and gain > 0:
            break
    out = {"trials": trials}
    scored = [t for t in trials if t["probe_gain"] is not None]
    best = max(scored, key=lambda t: t["probe_gain"], default=None)
    if best is None or best["probe_gain"] <= 0:
        out.update({"verdict": None, "note": "no attempt improved on the base in probes; nothing sent to the judge"})
        return out
    v = judge_mod.judge(repo, cfg, subject, base_sha, best["branch"], evidence, {"optimizer": WORKER}, cell=name)
    out.update({"best": best, "verdict": v["verdict"], "judge": v})
    return out


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _write(proposal: dict, where: Path | None, repo: Path) -> dict:
    from .evidence import default_path
    d = Path(where) if where else default_path(repo).parent / "proposals"
    d.mkdir(parents=True, exist_ok=True)
    stamp = proposal["at"].replace(":", "").replace("-", "")
    f = d / f"{stamp}-{proposal['target'].split(':', 1)[1]}.json"
    n = 1
    while f.exists():
        n += 1
        f = d / f"{stamp}-{proposal['target'].split(':', 1)[1]}-{n}.json"
    f.write_text(json.dumps(proposal, indent=2, sort_keys=True) + "\n")
    proposal["file"] = str(f)
    return proposal


def from_events(repo: Path, cfg: dict, events_file: Path, evidence, rules: Path | None = None,
                router: str | None = None, base: str = "main", trials: int = 20, rounds: int = 2,
                min_confidence: float = 0.5, min_severity: str = "warn", dry_run: bool = False,
                proposals: Path | None = None, diagnoses_out: Path | None = None,
                worker_command: str | None = None) -> dict:
    """The events trigger: read, group by signature, route, and run `improve` for each diagnosis that names
    a cell and an approach the cell approves, at or above `min_confidence` and `min_severity`."""
    evs, errors = events_mod.read(events_file)
    groups = [g for g in events_mod.group(evs)
              if events_mod.SEVERITIES.index(g["severity"]) >= events_mod.SEVERITIES.index(min_severity)]
    diags = events_mod.route(groups, rules, router)
    if diagnoses_out:
        Path(diagnoses_out).write_text("".join(json.dumps(d, sort_keys=True) + "\n" for d in diags))
    runs = []
    for d in diags:
        if not d["cell"] or not d["approach"]:
            runs.append({"signature": d["signature"], "skipped": d["why"] or "unrouted"})
            continue
        if d["confidence"] < min_confidence:
            runs.append({"signature": d["signature"], "skipped": f"confidence {d['confidence']} < {min_confidence}"})
            continue
        optimizer = None if d["approach"] == "any" else d["approach"]
        try:
            run = _one(repo, cfg, d, evs, events_file, evidence, base, optimizer, trials, rounds, dry_run,
                       proposals, worker_command)
        except (judge_mod.JudgeError, ProjectError, LookupError) as e:   # one bad diagnosis never stops the rest
            run = {"signature": d["signature"], "cell": d["cell"], "refused": str(e)}
        runs.append(run)
    return {"events": len(evs), "refused_lines": errors, "signatures": len(groups), "diagnoses": diags,
            "runs": runs}


def _one(repo, cfg, d, evs, events_file, evidence, base, optimizer, trials, rounds, dry_run, proposals,
         worker_command) -> dict:
    if dry_run:
        p = plan(repo, cfg, d["cell"], base, optimizer)
        return {"signature": d["signature"], "cell": p["cell"],
                **({"refused": p["refused"]} if "refused" in p else {"would_use": p["use"]})}
    details = [e["detail"] for e in evs if e["signature"] == d["signature"] and e.get("detail")]
    trigger = {"events": str(events_file), "diagnosis": d, "details": details[:5]}
    r = improve(repo, cfg, d["cell"], evidence, base, optimizer, trials, rounds, trigger, proposals,
                worker_command=worker_command)
    return {"signature": d["signature"], "cell": d["cell"], "proposal": r["file"],
            **({"refused": r["refused"]} if "refused" in r else {"verdict": r.get("verdict")})}
