"""The drop-in improve loop (PLAN 8g): `morphogen improve cell:NAME`.

One cell, by the base's rules: only the optimizers the cell approves (`optimizers:` on the cell, read from the
base commit, default deny), probes scored on the `search` set and never on the held-out answers, one verdict on
the best through the judge, and a proposal file with its evidence. Merging stays a person's.

The trigger is a request, or an events file (PLAN 8u): the router's diagnoses name a cell and an approach, and a
diagnosis whose approach the cell approves starts this loop. An event can start a candidate, never decide one.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from . import events as events_mod
from . import judge as judge_mod
from .optimize import CATALOG, make, prior_from_evidence, tune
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
    unknown = [n for n in approved if n not in CATALOG]
    if unknown:
        return {**out, "refused": f"cell {name} approves {unknown}, not in the catalog"}
    if optimizer and optimizer not in approved:
        return {**out, "refused": f"{optimizer} is not among the optimizers cell {name} approves ({approved})"}
    usable = [n for n in ([optimizer] if optimizer else approved) if CATALOG[n].available()
              and CATALOG[n].kind != "meta"]
    if not usable:
        return {**out, "refused": f"none of {approved} is available here (see `morphogen optimizers`)"}
    local = _local_cell(cfg, name, proj)
    if local.get("private") and not local.get("search"):
        return {**out, "refused": f"cell {name} has held-out answers (`private`) but no `search` set in "
                                  "morphogen.local.yaml: probes would score on the answers a verdict is scored on"}
    return {**out, "use": usable[0] if len(usable) == 1 else "selector", "members": usable}


def improve(repo: Path, cfg: dict, target: str, evidence, base: str = "main", optimizer: str | None = None,
            trials: int = 20, rounds: int = 2, trigger: dict | None = None, proposals: Path | None = None) -> dict:
    """Run the loop on one cell; write the proposal file. Returns the proposal."""
    p = plan(repo, cfg, target, base, optimizer)
    proposal = {"schema": "improve-proposal.v1", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "target": f"cell:{p['cell']}", "base": p["base"], "approved": p["approved"]}
    if trigger:
        proposal["trigger"] = trigger
    if "refused" in p:
        proposal["refused"] = p["refused"]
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
                proposals: Path | None = None, diagnoses_out: Path | None = None) -> dict:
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
        if dry_run:
            p = plan(repo, cfg, d["cell"], base, optimizer)
            runs.append({"signature": d["signature"], "cell": p["cell"],
                         **({"refused": p["refused"]} if "refused" in p else {"would_use": p["use"]})})
            continue
        trigger = {"events": str(events_file), "diagnosis": d}
        r = improve(repo, cfg, d["cell"], evidence, base, optimizer, trials, rounds, trigger, proposals)
        runs.append({"signature": d["signature"], "cell": d["cell"], "proposal": r["file"],
                     **({"refused": r["refused"]} if "refused" in r else {"verdict": r.get("verdict")})})
    return {"events": len(evs), "refused_lines": errors, "signatures": len(groups), "diagnoses": diags,
            "runs": runs}
