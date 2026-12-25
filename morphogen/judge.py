"""The judge: score a candidate commit against a base commit, by the base's rules.

What makes it hard to fool:

- The rules come from the base commit: the project's catalog (`catalog-info.yaml` and every file it
  names; each cell's workload, scorer and tests are `spec.morphogen` on its entity), and every file a
  cell's `change` does not name. Default deny: a candidate that changes anything else is refused
  before anything runs, so it cannot change how it is scored.
- So a verdict is taken only against the trunk or a commit on it (`on_trunk`): whoever names the base
  would otherwise name the rules. The trunk's name is the operator's (morphogen.local.yaml's `trunk`,
  or a request's `local`, default `main`), never read from a commit or the working copy.
- Time and memory are measured from outside the measured process, by a
  wrapper that waits for it and reads the operating system's resource usage.
  Numbers the measured code prints are recorded as "reported" and can never
  decide the verdict.
- Inputs come from a fresh random seed every round: nothing to read in
  advance, and nothing one round learns helps the next. Base and candidate
  share the seed within a round. Without a container, each run of the code
  under test also gets its own empty TMPDIR and HOME.
- Even inside what it may change, a candidate may not add files that shadow
  standard-library modules or customise the interpreter (`json.py`,
  `sitecustomize.py`, `.pth`) where its commands run.
- Every timed run must print what the base prints on the same input, so code
  cannot do less work only when it is being timed.
- Runs are paired and alternate order between rounds (ABBA) after a warm-up.
  A gain counts only if the median paired gain (or the mean, for scores that
  often tie) clears the bar and a sign test says the candidate wins more
  untied pairs than luck explains (p <= 0.01); close calls get more rounds,
  up to a limit.
- Quality is scored outside the candidate: a scorer from the base commit reads each timed run's
  output in its own process, with held-out answers kept outside the repository and given only to
  it, so a candidate can neither print its own score nor read the answers.
- Every verdict is written to the evidence log as `trust: measured, by: judge`.
"""

from __future__ import annotations

import ast
import datetime
import hashlib
import json
import math
import os
import random
import secrets
import shlex
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import tomllib
import unicodedata
from contextlib import contextmanager
from pathlib import Path

import yaml


from .observers import ObserverError, OtelObserver
from . import gitsafe, serve
from .errors import JudgeError
from .runner import capabilities, missing, run, sandbox_mode
from .project import FILE as PROJECT_FILE, Project, ProjectError, _listed
from .documents import rules_config, settings_of

INTERFACES = ("direct", "simulated")
JUDGE_METRICS = ("wall_seconds", "cpu_seconds", "max_rss_kb")
MARK = "__MORPHOGEN_JUDGE__"
# What a scorer may say about its own coverage: how many cases it found in the run's output, and how
# many it holds answers for. They are a check, never a metric.
COUNTS = ("cases_seen", "cases_expected")
TURNS = "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"      # change the direction in which text is shown
FORBIDDEN_MODULES = set(sys.stdlib_module_names) | {"sitecustomize", "usercustomize"}

# Runs the measured command as a child process and reports its resource usage. It runs in its own process, so code
# under test cannot patch it, and `python3 -I` takes no module from the folder it runs in. On Linux nobody but root's
# ptrace may open its files or memory in /proc (PR_SET_DUMPABLE), or a process that the run left behind could write
# another measurement after the real one; and what the run left behind becomes its child (PR_SET_CHILD_SUBREAPER), is
# ended and counted, or work done there would cost nothing.
WRAPPER = r"""
import json, os, subprocess, sys, tempfile, time
if sys.platform == "linux":
    import ctypes
    prctl = ctypes.CDLL(None).prctl
    if prctl(4, 0, 0, 0, 0) or prctl(36, 1, 0, 0, 0):
        sys.exit("the wrapper cannot close itself to the run")
o, e = tempfile.TemporaryFile(), tempfile.TemporaryFile()
t0 = time.perf_counter()
p = subprocess.Popen(sys.argv[1], shell=True, stdout=o, stderr=e)
_, status, ru = os.wait4(p.pid, 0)
wall = time.perf_counter() - t0
p.returncode = os.waitstatus_to_exitcode(status)
cpu, rss = ru.ru_utime + ru.ru_stime, ru.ru_maxrss
while True:
    try:
        pid, _, more = os.wait4(-1, os.WNOHANG)
        if pid:
            cpu, rss = cpu + more.ru_utime + more.ru_stime, max(rss, more.ru_maxrss)
            continue
        with open(f"/proc/self/task/{os.getpid()}/children") as f:
            for c in f.read().split():
                os.kill(int(c), 9)
        time.sleep(0.001)
    except ProcessLookupError:
        continue
    except OSError:     # none are left, or this system does not say which
        break
o.seek(0); e.seek(0)
sys.stdout.write(o.read().decode(errors="replace")); sys.stderr.write(e.read().decode(errors="replace"))
sys.stdout.write("\n__MORPHOGEN_JUDGE__" + json.dumps({"rc": p.returncode, "wall_seconds": wall,
    "cpu_seconds": cpu, "max_rss_kb": rss}) + "\n")
"""


class ShortRun(Exception):
    """The scorer saw fewer (or more) cases in a run's output than it holds answers for."""


class CandidateFault(Exception):
    """A run of the candidate could not be measured because of the candidate (it sent no telemetry,
    or impossible values): the candidate is refused, not the judgment."""




def _git(cwd: Path, *args: str) -> str:
    p = gitsafe.run(cwd, *args)
    if p.returncode != 0:
        raise JudgeError(f"git {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout.strip()


def repo_root(root: Path) -> Path:
    return Path(_git(root, "rev-parse", "--show-toplevel")).resolve()


def resolve(repo: Path, ref: str) -> str:
    """The commit `ref` names; a branch of that name first (refs/heads/REF), so a tag or a file in .git named
    like it never stands in for it (gitsafe)."""
    return gitsafe.branch(repo, ref) or _git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")


def on_trunk(repo: Path, cfg: dict, base_sha: str) -> str:
    """The trunk's name, when `base_sha` is its tip or a commit on it; otherwise JudgeError. The rules come from
    the base, so a base off the trunk would be rules nobody reviewed: an author's branch with its tests removed
    or its bar lowered. The name is the operator's (`cfg["local"]`: morphogen.local.yaml or a request's `local`),
    never the base's catalog or the working copy's, which an author can write."""
    trunk = str(((cfg.get("local") or {}).get("settings") or {}).get("trunk") or "main")
    tip = gitsafe.branch(repo, trunk)       # refs/heads/TRUNK only: never a tag or a file in .git named like it
    if not tip:
        raise JudgeError(f"the trunk {trunk!r} is not a branch in this repository; the judge takes a verdict only "
                         "against the trunk, so name it as `trunk` in morphogen.local.yaml (or a request's "
                         "`local`)")
    if base_sha != tip and gitsafe.run(repo, "merge-base", "--is-ancestor", base_sha, tip).returncode != 0:
        raise JudgeError(f"the base {base_sha[:12]} is not on the trunk {trunk!r} ({tip[:12]}): the rules come from "
                         "the base, so a verdict is taken only against the trunk or a commit on it")
    return trunk


@contextmanager
def worktrees(repo: Path, shas: list[str]):
    """A worktree of each commit. Git checks nothing out: the files are the commits' bytes, written by
    gitsafe.export, so no hook, filter or attribute of the author's runs as the judge."""
    tmp = Path(tempfile.mkdtemp(prefix="morphogen-judge-"))
    paths = []
    try:
        for i, sha in enumerate(shas):
            p = tmp / f"t{i}"
            _git(repo, "worktree", "add", "--detach", "--no-checkout", "--quiet", str(p), sha)
            paths.append(p)
            try:
                gitsafe.export(repo, sha, p)
            except ValueError as e:
                raise JudgeError(str(e)) from None
            _git(p, "read-tree", sha)            # the index matches the commit; nothing is checked out
        yield paths
    finally:
        for p in paths:
            gitsafe.run(repo, "worktree", "remove", "--force", str(p))
        gitsafe.run(repo, "worktree", "prune")
        shutil.rmtree(tmp, ignore_errors=True)


def _interface(spec: dict) -> tuple[str, str]:
    """`direct`: the judge acts on the real system. `simulated`: on a model of it.

    Returns the interface and the trust level its verdicts get. A verdict on a
    simulator is evidence about the model, not about reality.
    """
    interface = spec.get("interface", "direct")
    if interface not in INTERFACES:
        raise JudgeError(f"interface must be one of {', '.join(INTERFACES)}, not {interface!r}")
    if interface == "simulated" and not spec.get("simulates"):
        raise JudgeError("a simulated target must say what it simulates (simulates: ...)")
    return interface, ("measured" if interface == "direct" else "simulated")


SIMULATED_NOTE = ("this verdict is about a simulator ({what}), not reality; applying the change to the real "
                  "system needs a direct trial or the operator's explicit approval")


def _read_parameter(tree_dir: Path, p: dict):
    """A parameter's value in one tree, read statically: a module-level constant in a Python file (the
    last assignment wins), or a dotted key in a YAML, JSON or TOML file. LookupError if it is not there. The judge
    reads it outside any container: so never through a link out of the tree, which could be to the held-out answers,
    and what a parser says of a file that does not parse is left out, since it quotes the file."""
    f = tree_dir / p["file"]
    if not f.is_file():
        raise LookupError(f"{p['file']} is missing")
    if not f.resolve().is_relative_to(tree_dir.resolve()):
        raise LookupError(f"{p['file']} is a link out of the tree")
    try:
        text = f.read_text()
    except ValueError:
        raise LookupError(f"{p['file']} is not text") from None
    if p.get("name"):
        value, found = None, False
        for node in ast.parse(text).body:
            if isinstance(node, ast.Assign):
                targets, v = node.targets, node.value
            elif isinstance(node, ast.AnnAssign) and node.value is not None:
                targets, v = [node.target], node.value
            else:
                continue
            if any(isinstance(t, ast.Name) and t.id == p["name"] for t in targets):
                try:
                    value, found = ast.literal_eval(v), True
                except ValueError:
                    raise LookupError(f"{p['name']} in {p['file']} is not a literal") from None
        if not found:
            raise LookupError(f"no module-level {p['name']} in {p['file']}")
        return json.loads(json.dumps(value, default=str))
    try:
        data = tomllib.loads(text) if f.suffix == ".toml" else yaml.safe_load(text)
    except (yaml.YAMLError, ValueError, RecursionError):
        raise LookupError(f"{p['file']} does not parse") from None
    for part in p["key"].split("."):
        if not isinstance(data, dict) or part not in data:
            raise LookupError(f"no key {p['key']} in {p['file']}")
        data = data[part]
    return data


def _parameters(items: list[tuple[str, dict, Path, Path]]) -> tuple[dict, list[str]]:
    """Each declared setting read in the base and the candidate, and the changes the
    candidate may not make: to a judge- or operator-owned parameter, an agent-owned one outside its
    range or choices, or one that can no longer be read."""
    values, violations = {}, []
    for name, p, bdir, cdir in items:
        try:
            b = _read_parameter(bdir, p)
        except (LookupError, SyntaxError) as e:
            raise JudgeError(f"parameter {name} cannot be read on the base: {e}") from None
        try:
            c = _read_parameter(cdir, p)
        except (LookupError, SyntaxError) as e:
            values[name] = {"owner": p["owner"], "base": b, "candidate": None}
            violations.append(f"the parameter {name} can no longer be read ({e})")
            continue
        values[name] = {"owner": p["owner"], "base": b, "candidate": c}
        if c == b:
            continue
        if p["owner"] != "agent":
            violations.append(f"changes the {p['owner']}-owned parameter {name} ({b!r} -> {c!r})")
        elif p.get("range") and not (isinstance(c, (int, float)) and p["range"][0] <= c <= p["range"][1]):
            violations.append(f"sets {name} to {c!r}, outside its range {p['range']}")
        elif p.get("choices") and c not in p["choices"]:
            violations.append(f"sets {name} to {c!r}, not one of {p['choices']}")
    return values, violations


def _changed(repo: Path, base: str, cand: str) -> list[str]:
    """The changed files, by their names as they are. With `-z`: without it git writes a name such as `.github/é.yml`
    in quotes and escaped, and then no rule matches it, a protected path least of all. A name that would not show as
    what it is (a line break, a character that turns the text around) is not judged: it would write lines of its own
    in the log, the verdict and the summary."""
    p = gitsafe.run(repo, "diff", "--name-only", "--no-renames", "--no-relative", "--ignore-submodules=none", "-z",
                    base, cand, text=False)
    if p.returncode != 0:
        raise JudgeError(f"git diff: {os.fsdecode(p.stderr).strip()}")
    names = [os.fsdecode(n) for n in p.stdout.split(b"\0") if n]
    for n in names:
        if any(unicodedata.category(c) in ("Cc", "Cs", "Zl", "Zp") or c in TURNS for c in n):
            raise JudgeError(f"the change holds a file whose name has characters that do not print: {ascii(n)}")
    return names


def _forbidden(changed: list[str], rel: Path) -> list[str]:
    """Changed paths under `rel` (where commands run) that shadow a standard module or customise Python."""
    bad = []
    for path in changed:
        parts = Path(path).relative_to(rel).parts
        top = parts[0]
        name = top[:-3] if top.endswith(".py") else top.split(".", 1)[0]
        if top.endswith(".pth") or (name in FORBIDDEN_MODULES and (top.endswith(".py") or len(parts) > 1
                                                                    or top.endswith((".so", ".pyd", ".pyc")))):
            bad.append(path)
    return bad


def _timed(cmd: str, cwd: Path, cfg: dict, env: dict, timeout: int, inputs: str | None = None) -> tuple[dict, str]:
    full = f"exec python3 -I -c {shlex.quote(WRAPPER)} {shlex.quote(cmd)}"    # exec: no shell keeps its output open
    r = run(full, cwd, cfg, env=env, timeout=timeout, private=True, inputs=inputs)
    lines = r.out.rstrip("\n").splitlines()
    if r.rc != 0 or not lines or not lines[-1].startswith(MARK):
        raise JudgeError(f"the measuring wrapper failed (exit {r.rc}): {r.err.strip()[-400:]}")
    stats = json.loads(lines[-1][len(MARK):])
    if stats["rc"] != 0:
        raise JudgeError(f"benchmark failed (exit {stats['rc']}): {r.err.strip()[-400:]}")
    stats["metered"] = r.metered
    return stats, "\n".join(lines[:-1])


def _result(out: str) -> str:
    """What a measured run produced, without its line of reported metrics (timings vary run to run): the last
    line, when it is a JSON object. A JSON line followed by a closing line is output, and stays."""
    lines = out.strip().splitlines()
    if lines and lines[-1].strip().startswith("{"):
        del lines[-1]
    return "\n".join(line.rstrip() for line in lines).strip()


def _reported(out: str) -> dict[str, float]:
    for line in reversed(out.strip().splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return {k: float(v) for k, v in json.loads(line).items() if isinstance(v, (int, float))}
            except ValueError:
                return {}
    return {}


def _per_case(out: str) -> dict[str, dict] | None:
    """The scorer's result per case, when its last JSON line has `per_case`: {id: {"group": g, metric: value}}.
    Returns {id: {"group": str, "values": {metric: float}}}, or None. A case without a group is its own group."""
    for line in reversed(out.strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            raw = json.loads(line).get("per_case")
        except (ValueError, AttributeError):
            return None
        if raw is None:
            return None
        if not isinstance(raw, dict) or not all(isinstance(v, dict) for v in raw.values()):
            raise JudgeError("the scorer's per_case must map each case id to an object of numbers (and a group)")
        return {str(k): {"group": str(v.get("group", k)),
                         "values": {m: float(x) for m, x in v.items()
                                    if m != "group" and isinstance(x, (int, float)) and not isinstance(x, bool)}}
                for k, v in raw.items()}
    return None


def _observe(spec: dict, observer_dir: Path, cfg: dict, env: dict, timeout: int) -> dict[str, float]:
    """Run the cell's observer after a workload run and return its metrics as observed.*.

    The observer comes from the base commit and runs in the base's directory, so a
    candidate cannot change it. Typically it queries telemetry (an OpenTelemetry
    collector, Prometheus, a proxy's access log) for this run's id and time window.
    """
    obs = (spec.get("measure") or {}).get("observer") or {}
    if obs.get("type", "command") != "command" or not obs.get("run"):
        return {}
    r = run(obs["run"], observer_dir, cfg, env=env, timeout=timeout)
    if r.rc != 0:
        raise JudgeError(f"the observer failed (exit {r.rc}): {r.err.strip()[-400:]}")
    return {f"observed.{k}": v for k, v in _reported(r.out).items()}


NOTES, NOTE_LENGTH = 60, 1000


def _notes(out: str) -> dict[str, str]:
    """What the scorer says of single cases in words, when its last JSON line has `notes`: {id: text}. Clipped, and
    anything else is left out: they are for an author to read, and nothing is computed from them."""
    for line in reversed(out.strip().splitlines()):
        if line.strip().startswith("{"):
            try:
                raw = json.loads(line).get("notes")
            except ValueError:
                return {}
            if not isinstance(raw, dict):
                return {}
            return {str(k): _clip(v, NOTE_LENGTH) for k, v in list(raw.items())[:NOTES] if isinstance(v, str)}
    return {}


def _score(spec: dict, scorer_dir: Path, env: dict, output: str, timeout: int,
           notes: dict[str, str] | None = None) -> tuple[dict[str, float], dict | None]:
    """Score one timed run's output outside the candidate, as scored.*, with its result per case when the scorer
    prints one (`per_case`, see _per_case). `notes`, when given, takes the scorer's words on single cases (_notes): only
    a probe on a practice set gives it.

    The scorer comes from the base commit, runs in the base's directory in its own process, and reads
    the run's output on stdin. It runs without a container: it is the judge's code, and it needs the
    private directory (MORPHOGEN_PRIVATE), which no candidate run is given."""
    sc = (spec.get("measure") or {}).get("score") or {}
    if not sc.get("run"):
        return {}, None
    env = dict(env)
    if sc.get("private"):
        env["MORPHOGEN_PRIVATE"] = sc["private"]
    r = run(sc["run"], scorer_dir, {"sandbox": "none"}, stdin=output, env=env, timeout=timeout)
    if r.rc != 0:
        # it had the held-out answers, and a candidate can make it fail: what it said may quote them
        held = sc.get("private") and sc["private"] != sc.get("search")
        raise JudgeError(f"the scorer failed (exit {r.rc})" + (": what it said is not shown, since it may quote the "
                         "held-out answers; run it by hand to see it" if held else f": {r.err.strip()[-400:]}"))
    reported = _reported(r.out)
    counts = {k: reported.pop(k) for k in COUNTS if k in reported}
    scores = {f"scored.{k}": v for k, v in reported.items()}
    if not scores:
        raise JudgeError("the scorer printed no metrics (one JSON object of numbers on its last line)")
    if len(counts) == 2 and counts["cases_seen"] != counts["cases_expected"]:
        raise ShortRun(f"the scorer saw {counts['cases_seen']:g} of {counts['cases_expected']:g} cases")
    if notes is not None:
        notes.update(_notes(r.out))
    return scores, _per_case(r.out)


def _outside(path: str, repo: Path) -> Path | None:
    """`path` resolved (relative: to the root), or None when it lies inside the repository."""
    p = Path(path).expanduser()
    p = (p if p.is_absolute() else repo / p).resolve()
    try:
        p.relative_to(repo.resolve())
    except ValueError:
        return p
    return None


def inputs_digest(path: Path) -> str:
    """A digest of every file under `path`, by relative name and content."""
    h = hashlib.sha256()
    for f in sorted(x for x in Path(path).rglob("*") if x.is_file()):
        h.update(str(f.relative_to(path)).encode() + b"\0")
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def _prepare_inputs(spec: dict, repo: Path) -> None:
    """Resolve the inputs directory (morphogen.local.yaml's `inputs`): data every run may read and none
    may change, kept outside the repository, as for data whose licence keeps it out of git. It must
    lie outside the repository (a commit could carry its own copy) and must neither be nor hold nor
    lie inside the scorer's held-out answers. Its digest is taken now and checked after the runs."""
    m = spec.get("measure") or {}
    if not m.get("inputs"):
        return
    p = _outside(m["inputs"], repo)
    if p is None:
        raise JudgeError("inputs must be outside the repository: a candidate's commit could carry its own copy")
    if not p.is_dir():
        raise JudgeError(f"inputs {m['inputs']!r} is not a directory")
    sc = m.get("score") or {}
    for key in ("private", "search"):
        if not sc.get(key):
            continue
        q = Path(sc[key]).expanduser()
        q = (q if q.is_absolute() else repo / q).resolve()
        if p == q or p in q.parents or q in p.parents:
            raise JudgeError(f"inputs {str(p)!r} overlap the scorer's held-out answers ({key}): every run reads the "
                             "inputs, so the answers must be elsewhere")
    m["inputs"] = str(p)
    m["inputs_digest"] = inputs_digest(p)


def _check_inputs(spec: dict) -> None:
    m = spec.get("measure") or {}
    if m.get("inputs") and inputs_digest(Path(m["inputs"])) != m["inputs_digest"]:
        raise JudgeError(f"the inputs ({m['inputs']}) changed during the runs: no verdict rests on them. Restore "
                         "them, and run in a container (sandbox: podman), where they are mounted read-only")


def _prepare_score(spec: dict, repo: Path, phase: str = "verdict") -> None:
    """Resolve the inputs and the scorer's private directory; it must exist and lie outside the repository, where no
    commit (and so no candidate) can hold or read a copy. Probes score against `search` when it is
    given, so the optimizer's search never sees the held-out answers a verdict is scored on."""
    _prepare_inputs(spec, repo)
    sc = (spec.get("measure") or {}).get("score") or {}
    if phase == "probe" and sc.get("search"):
        sc["private"] = sc["search"]
    if not sc.get("private"):
        return
    private = Path(sc["private"]).expanduser()
    private = (private if private.is_absolute() else repo / private).resolve()  # relative: to the root
    if not private.is_dir():
        raise JudgeError(f"measure.score.private {sc['private']!r} is not a directory")
    try:
        private.relative_to(repo.resolve())
    except ValueError:
        sc["private"] = str(private)
        return
    raise JudgeError("measure.score.private must be outside the repository: a candidate's commit could "
                     "read or copy anything inside it")


HELDOUT_VERDICTS, HELDOUT_ALPHA = 5, 0.05     # by default each of 5 verdicts gets 0.01, the judge's alpha before there was a budget


def heldout(spec: dict, evidence) -> dict | None:
    """The verdict budget of the scorer's held-out set, or None when the cell has none. Every verdict
    tells the improver a little about the held-out cases, and at a fixed alpha some candidates pass by luck, so
    a set serves `verdicts` verdicts (default 5), each at `alpha / verdicts` (default 0.05 in all: 0.01 each),
    and is then spent: fresh held-out data is needed. The set is known by the digest of its files, wherever it
    lies, so a copy or a move does not start a new count. `verdicts: 0` turns the budget off; the verdict
    records that, at alpha 0.01. Called only for a verdict that will run the scorer on the set."""
    sc = (spec.get("measure") or {}).get("score") or {}
    if not sc.get("private"):
        return None
    verdicts = int(sc.get("verdicts", HELDOUT_VERDICTS))
    family = float(sc.get("alpha", HELDOUT_ALPHA))
    if verdicts < 0 or not 0 < family <= 1:
        raise JudgeError("the held-out set's budget: `verdicts` is 0 (no budget) or more, `alpha` above 0 and at most 1")
    digest = inputs_digest(Path(sc["private"]))
    n = sum(1 for r in evidence.dump()
            if r.get("kind") == "verdict" and (r.get("heldout") or {}).get("digest") == digest)
    if not verdicts:
        return {"digest": digest, "n": n + 1, "verdicts": 0, "alpha": 0.01, "budget": "off"}
    if n >= verdicts:
        raise JudgeError(f"the held-out set is spent: it has served {n} of its {verdicts} verdicts. Each verdict "
                         "tells a little about its cases and may pass by luck; judge on fresh held-out data (a new "
                         "`private`), or, knowing that, raise `verdicts` in morphogen.local.yaml")
    return {"digest": digest, "n": n + 1, "verdicts": verdicts, "family_alpha": family,
            "alpha": round(family / verdicts, 10)}


def _names_private(spec: dict, ctree: Path, changed: list[str]) -> list[str]:
    """Changed files that name the scorer's private directory. morphogen.local.yaml says where it is, and
    an agent can read it; without a container nothing stops a candidate opening that path, so a
    candidate that names it is refused. Obfuscating the path defeats this check: run in a container
    (only the candidate's tree is mounted) for the strong version. Of a link, only where it leads is
    read, never what is there."""
    private = ((spec.get("measure") or {}).get("score") or {}).get("private")
    if not private:
        return []
    needles = {private, Path(private).name} if len(Path(private).name) >= 8 else {private}
    hits = []
    for rel in changed:
        f = ctree / rel
        try:
            text = os.readlink(f) if f.is_symlink() else f.read_text(errors="ignore")
        except OSError:
            continue
        if any(n in text for n in needles):
            hits.append(rel)
    return hits


def project_of(tree: Path) -> Project | None:
    """The project (its catalog, `catalog-info.yaml`) on `tree`, or None when there is none."""
    try:
        return Project.load(tree)
    except ProjectError as e:
        raise JudgeError(f"{PROJECT_FILE} on the base commit: {e}") from None


def structure_of(tree: Path) -> Project:
    """The project (its catalog) on `tree`, the base's checkout."""
    proj = project_of(tree)
    if proj is None:
        raise JudgeError(f"no {PROJECT_FILE} (the project's catalog) on the base commit")
    if proj.errors():
        raise JudgeError(f"the structure on the base commit has errors: {'; '.join(proj.errors())}")
    return proj


def cell_of(tree: Path, target: Path) -> str | None:
    """The cell with a `run` whose `dir` is the target directory, or None."""
    proj = structure_of(tree)
    hits = sorted(n for n, c in proj.doc.cells.items() if c.run and Path(c.dir) == Path(target))
    if len(hits) > 1:
        raise JudgeError(f"cells {', '.join(hits)} all run in {target}; name the one to judge (cell:NAME)")
    return hits[0] if hits else None


def _cell_gate(proj: Project, cell: str, ctree: Path, btree: Path) -> dict:
    """What the judged cell's scope brings: the tests of every interface it touches, and of every
    interface at the boundary of each system enclosing it (a change inside a system can break what
    the system promises or relies on, though the cell itself touches neither), run from the
    candidate's root; the settings declared on its cells; and the system guard."""
    s = proj.structure()
    scope = s.scope(cell)
    ancestors = s.ancestors(cell)
    interfaces = s.gate_interfaces(cell)
    tests = [{"interface": i, "test": t} for i in interfaces for t in s.interfaces[i].tests]
    parameters = [(f"{c}.{n}", p.model_dump(exclude_none=True), btree, ctree)
                  for c in sorted(scope) for n, p in s.cells[c].parameters.items()]
    guard = None
    if s.cells[cell].guard is not False:
        top = next((a for a in reversed(ancestors) if s.cells[a].measure), None)
        if top is not None:
            opts = s.cells[cell].guard if isinstance(s.cells[cell].guard, dict) else {}
            guard = {"cell": top, "target": f"cell:{top}", "max_regression": float(opts.get("max_regression", 0.05))}
    return {"cell": cell, "scope": sorted(scope), "tests": tests, "dir": ctree, "guard": guard,
            "parameters": parameters}


def _rel(root: Path, repo: Path, target: str) -> Path:
    return (Path(root) / target).resolve().relative_to(repo)


def _target(root: Path, repo: Path, cfg: dict, target: str, tree: Path,
            cell: str | None = None) -> tuple[dict, Path, str, Project]:
    """What `target` names on `tree` (the base's checkout): (spec, the directory its commands run in,
    the cell, the project). A target is `cell:NAME`, a cell's name, or the `dir` of exactly one cell
    with a `run`."""
    proj = structure_of(tree)
    name = target[len("cell:"):] if target.startswith("cell:") else None
    if name is None:
        if proj.resolve(target) in proj.doc.cells:
            name = target
        else:
            name = cell or cell_of(tree, _rel(root, repo, target))
            if name is None:
                raise JudgeError(f"no cell with a run in {target}; name it as cell:NAME")
    name = proj.resolve(name)
    # morphogen.local.yaml may name a cell as written or by its ref
    local = next((v for k, v in ((cfg.get("local") or {}).get("cells") or {}).items() if proj.resolve(k) == name), None)
    try:
        spec = proj.spec(name, local)
    except ProjectError as e:
        raise JudgeError(str(e)) from None
    return spec, proj.dir(name), name, proj


def _under(path: str, rel: Path) -> bool:
    return rel == Path(".") or Path(path).is_relative_to(rel)


def _admit(root: Path, repo: Path, cfg: dict, target: str, cell: str | None, base_sha: str, cand_sha: str,
           btree: Path, ctree: Path, phase: str = "verdict") -> dict:
    """Everything decided before anything runs: the cell and its spec, the candidate's changed files,
    what it may not change (default deny), the cell gate, and the settings with their violations."""
    spec, rel, cell, proj = _target(root, repo, cfg, target, btree, cell)
    metrics_spec = _check_spec(spec)
    _prepare_score(spec, repo, phase)
    _check_runner(spec, cfg, phase)
    bdir, cdir = btree / rel, ctree / rel
    if not cdir.exists():
        raise JudgeError(f"{rel} does not exist on the candidate commit")
    changed = _changed(repo, base_sha, cand_sha)
    gate = _cell_gate(proj, cell, ctree, btree)
    denied = proj.check_changes(gate["scope"], changed, btree, ctree)
    # a candidate that changed what it may not is refused for that first; otherwise a cell whose change covers
    # what judges it (its tests, its workload) is refused before anything runs
    own = [] if denied else proj.judged_by_own_change(cell, gate["scope"], btree)
    if own:
        raise JudgeError("the cell on the base commit can rewrite what judges it: " + "; ".join(own))
    # Shadowing matters where commands run; default deny already limits what can be added.
    forbidden = _forbidden([p for p in changed if _under(p, rel)], rel)
    parameters, violations = _parameters(gate["parameters"])
    named = _names_private(spec, ctree, changed)
    if named:
        violations = violations + [f"names the scorer's private directory (held-out answers): {', '.join(named)}"]
    return {"spec": spec, "rel": rel, "cell": cell, "proj": proj, "subject": f"cell:{cell}",
            "metrics_spec": metrics_spec, "bdir": bdir, "cdir": cdir, "changed": changed, "gate": gate,
            "forbidden": forbidden, "denied": denied, "parameters": parameters, "violations": violations}


def _system_guard(guard: dict, repo: Path, cfg: dict, btree: Path, ctree: Path, timeout: int) -> dict:
    """Measure the system around a judged cell, base against candidate, with every metric a constraint:
    a change that wins locally must not cost the whole (the system's primary metric may regress at
    most max_regression; other metrics keep their own limits). Paired rounds as for the verdict."""
    spec, grel, _, _ = _target(repo, repo, cfg, guard["target"], btree)
    metrics = _check_spec(spec)
    _prepare_score(spec, repo)
    _check_runner(spec, cfg)
    gb, gc = btree / grel, ctree / grel
    if not gc.exists():
        return {**guard, "ok": False, "reason": f"{grel} does not exist on the candidate"}
    constraints = {m: {**v, "primary": False,
                       "max_regression": guard["max_regression"] if v.get("primary")
                       else v.get("max_regression", 0.05)} for m, v in metrics.items()}
    m = spec["measure"]
    rounds = _rounds(spec, [gb, gc], cfg, timeout, gb, metrics_spec=constraints)
    comparisons, outputs, seeds = rounds["comparisons"], rounds["outputs"], rounds["seeds"]
    mismatches = sum(1 for b, c in outputs if b != c) if m.get("same_output", True) else 0
    ok = not mismatches and all(c["ok"] for c in comparisons.values())
    return {**guard, "ok": ok, "metrics": comparisons, "timed_output_mismatches": mismatches, "seeds": seeds}


def _run_interface_tests(gate: dict, cfg: dict, timeout: int) -> list[dict]:
    out = []
    for t in gate["tests"]:
        r = run(t["test"], gate["dir"], cfg, timeout=timeout, private=True)
        out.append({**t, "passed": r.rc == 0, **({} if r.rc == 0 else {"output": _clip(r.err or r.out, 600)})})
    return out


def _rounds(spec: dict, dirs: list[Path], cfg: dict, timeout: int, scorer_dir: Path, *,
            sides: tuple[str, ...] = ("base", "candidate"), metrics_spec: dict | None = None,
            warmup: int | None = None, repeats: int | None = None, max_repeats: int | None = None,
            into: dict | None = None, alpha: float = 0.01, verdict: bool = False,
            notes: list[dict] | None = None) -> dict:
    """The one measuring loop: warm-up rounds, then repeated rounds and, with `metrics_spec` and two sides,
    more rounds while the comparison is still undecided, up to `max_repeats`. Every round gets a fresh
    seed, shared by the sides within it (a fair pair) and new each round, so nothing learned in one
    round helps the next. Warm-up outputs count for the same-output check too. `into` is filled as the
    rounds run, so a caller that catches CandidateFault keeps the rounds so far."""
    m = spec["measure"]
    warmup = int(m.get("warmup", 1)) if warmup is None else warmup
    repeats = int(m.get("repeats", 10)) if repeats is None else repeats
    max_repeats = int(m.get("max_repeats", 30)) if max_repeats is None else max_repeats
    r = into if into is not None else {}
    r.update({"seeds": [], "outputs": [], "samples": [{} for _ in dirs], "comparisons": {}, "cases": [{} for _ in dirs]})

    def one(samples, cases=None):
        r["seeds"].append(secrets.randbelow(2**31))
        _one_round(spec, dirs, cfg, r["seeds"][-1], timeout, samples, scorer_dir, sides, outputs=r["outputs"],
                   cases=cases, notes=notes)

    for _ in range(warmup):
        one([{} for _ in dirs])
    for i in range(repeats):
        one(r["samples"], r["cases"])
        if i == 0 and verdict and len(dirs) == 2:
            _enough_groups(r["cases"][0], alpha)
    if metrics_spec is not None and len(dirs) == 2:
        r["comparisons"], undecided = _compare(metrics_spec, *r["samples"], alpha=alpha, cases=r["cases"])
        while undecided and len(r["samples"][0].get("wall_seconds", [])) < max_repeats:
            one(r["samples"], r["cases"])
            r["comparisons"], undecided = _compare(metrics_spec, *r["samples"], alpha=alpha, cases=r["cases"])
    _check_inputs(spec)
    return r


def _otel(spec: dict) -> OtelObserver | None:
    obs = (spec.get("measure") or {}).get("observer") or {}
    return OtelObserver(obs) if obs.get("type") == "otel" else None


def _one_round(spec: dict, dirs: list[Path], cfg: dict, seed: int, timeout: int,
               samples: list[dict[str, list[float]]], observer_dir: Path | None = None,
               sides: tuple[str, ...] = ("base", "candidate"), outputs: list | None = None,
               cases: list[dict] | None = None, notes: list[dict] | None = None) -> None:
    """One run per side. Order alternates between rounds (ABBA) so drift and warm-up hit both.
    With `outputs`, appends each side's result (stdout without reported metrics) for this round. With `cases`,
    adds each side's result per case (from a scorer that prints `per_case`) to cases[side][id]; both sides of a
    round must have been scored on the same cases. With `notes`, each side's scorer notes (the latest per case)."""
    results = [""] * len(dirs)
    this_round: list[dict | None] = [None] * len(dirs)
    rnd = len(next(iter(samples[0].values()), []))
    order = list(range(len(dirs)))
    if rnd % 2:
        order.reverse()
    for i in order:
        run_id = secrets.token_hex(8)
        side = sides[i] if i < len(sides) else str(i)
        env = {"MORPHOGEN_SEED": str(seed), "MORPHOGEN_RUN_ID": run_id, "MORPHOGEN_SIDE": side,
               "OTEL_RESOURCE_ATTRIBUTES": f"morphogen.run_id={run_id},morphogen.side={side}"}
        otel = _otel(spec)
        if otel:
            env.update(otel.env(run_id))
        start = time.time()
        stats, out = _timed(spec["measure"]["run"], dirs[i], cfg, env, timeout, spec["measure"].get("inputs"))
        results[i] = _result(out)
        env.update({"MORPHOGEN_RUN_START": f"{start:.6f}", "MORPHOGEN_RUN_END": f"{time.time():.6f}"})
        for k in JUDGE_METRICS:
            samples[i].setdefault(k, []).append(float(stats[k]))
        for k, v in (stats.get("metered") or {}).items():   # counted by the operator's meter, outside the run
            samples[i].setdefault(f"metered.{k}", []).append(v)
        for k, v in _reported(out).items():
            samples[i].setdefault(f"reported.{k}", []).append(v)
        for k, v in _observe(spec, observer_dir or dirs[i], cfg, env, timeout).items():
            samples[i].setdefault(k, []).append(v)
        if otel:
            try:
                observed = otel.collect(run_id)
            except ObserverError as e:
                if e.fault == "candidate" and side == "candidate":
                    raise CandidateFault(f"observer: {e}") from None
                raise JudgeError(f"observer, on the {side}'s run: {e}") from None
            for k, v in observed.items():
                samples[i].setdefault(f"observed.{k}", []).append(v)
        try:
            scored, this_round[i] = _score(spec, observer_dir or dirs[i], env, results[i], timeout,
                                           notes[i] if notes is not None else None)
        except ShortRun as e:
            # A score over part of the cases is not the score: the candidate's own short run is its
            # fault; the base's is the harness's (a workload that loses a case), and nothing is judged.
            if side == "candidate":
                raise CandidateFault(f"{e} on the candidate's run: a score over part of the cases is "
                                     "not compared") from None
            raise JudgeError(f"{e} on the base's run: fix the workload or the scorer on the base "
                             "before judging against it") from None
        for k, v in scored.items():
            samples[i].setdefault(k, []).append(v)
    if outputs is not None:
        outputs.append(results)
    if cases is not None and any(c is not None for c in this_round):
        _add_cases(cases, this_round, sides)


def _add_cases(cases: list[dict], this_round: list[dict | None], sides: tuple[str, ...]) -> None:
    """Add one round's results per case. The base's cases are the round's; a candidate scored on other cases
    (some dropped, some added) is the candidate's fault. Ids, never values, would name what differs, and not
    even ids go into a message: the cases are the held-out set's."""
    base = this_round[0]
    if base is None:
        raise JudgeError("the scorer printed per_case for the candidate's run and not for the base's: fix the scorer")
    for i, got in enumerate(this_round[1:], start=1):
        if got is None or set(got) != set(base):
            missing = len(set(base) - set(got or {}))
            extra = len(set(got or {}) - set(base))
            raise CandidateFault(f"the {sides[i] if i < len(sides) else i}'s run was scored on other cases than the "
                                 f"base's ({missing} missing, {extra} not in the base's): results are compared case "
                                 "by case")
    for i, got in enumerate(this_round):
        for cid, c in got.items():
            entry = cases[i].setdefault(cid, {"group": base[cid]["group"], "values": {}})
            for m, v in c["values"].items():
                entry["values"].setdefault(m, []).append(v)


def _gain(b: float, c: float, lower: bool, absolute: bool = False) -> float:
    """Improvement of c over b: relative to b (the default), or in the metric's own units."""
    if absolute:
        return b - c if lower else c - b
    if not b:
        return 0.0
    return (b - c) / b if lower else (c - b) / b


def groups_needed(alpha: float) -> int:
    """The fewest groups a one-sided sign test can pass at `alpha`: all n win, p = 2**-n <= alpha."""
    return max(1, math.ceil(math.log2(1 / alpha) - 1e-9))


def _enough_groups(base_cases: dict, alpha: float) -> None:
    """Refuse, before any comparison, a held-out set whose cases fall in too few groups to ever pass at this
    verdict's alpha. Counted from the base's own cases only, so a candidate cannot move it, and raised
    as a refusal: the verdict is not recorded, so the set's budget is not spent."""
    if not base_cases:
        return
    groups = len({c.get("group") for c in base_cases.values()})
    need = groups_needed(alpha)
    if groups < need:
        raise JudgeError(f"the held-out set is too small to pass: its cases fall in {groups} groups, and at this "
                         f"verdict's alpha ({alpha:g}) a sign test needs at least {need} groups that all win. "
                         "No verdict was spent; judge on a set with more groups (documents), or, knowing that a "
                         "pass is impossible here, lower `verdicts` or raise `alpha` in morphogen.local.yaml")


def _sign_p(wins: int, n: int) -> float:
    """One-sided sign test: chance of at least `wins` of `n` pairs favouring the candidate by luck.
    Callers pass n without tied pairs, as the sign test requires."""
    return sum(math.comb(n, j) for j in range(wins, n + 1)) / 2 ** n if n else 1.0


def _paired(bs: list[float], cs: list[float], lower: bool, n: int = 2000, absolute: bool = False,
            aggregate: str = "median") -> dict:
    gains = [_gain(b, c, lower, absolute) for b, c in zip(bs, cs)]
    agg = statistics.fmean if aggregate == "mean" else statistics.median
    rng = random.Random(0)
    draws = sorted(agg(rng.choices(gains, k=len(gains))) for _ in range(n))
    return {"gains": gains, "point": agg(gains),
            "ci95": (draws[int(0.025 * n)], draws[int(0.975 * n) - 1])}


def _recorded(metrics_spec: dict, bs: dict, cs: dict) -> dict:
    """For the record only: each side's median of what the judge measured (its own timings, the meter's counts,
    the observer's and the scorer's numbers) and `better` does not name. Nothing here is compared or decides.
    What the measured code printed about itself (reported.*) is left out: a verdict keeps no number a candidate
    wrote."""
    return {k: {"base": statistics.median(bs[k]), "candidate": statistics.median(cs[k])}
            for k in sorted(bs) if k not in metrics_spec and not k.startswith("reported.") and bs[k] and cs.get(k)}


def _across_cases(metric: str, lower: bool, cases: list[dict]) -> dict | None:
    """The test across cases for a scored metric, when the scorer printed it per case: each case's value averaged
    over rounds on each side, the differences summed within each group (a document: its cases are not
    independent), and a sign test across groups. None when there are no cases for this metric. Only counts are
    returned, never a case or its value: the cases are the held-out set's."""
    if not metric.startswith("scored.") or not cases or not cases[0]:
        return None
    name = metric[len("scored."):]
    base, cand = cases[0], cases[1]
    have = [cid for cid in base if name in base[cid]["values"]]
    if not have:
        return None
    if len(have) != len(base):
        raise JudgeError(f"the scorer's per_case gives {name} for {len(have)} of {len(base)} cases: give it for "
                         "every case, or for none")
    groups: dict[str, float] = {}
    for cid in have:
        b = statistics.fmean(base[cid]["values"][name])
        c = statistics.fmean(cand[cid]["values"].get(name) or [b])
        groups[base[cid]["group"]] = groups.get(base[cid]["group"], 0.0) + ((b - c) if lower else (c - b))
    eps = 1e-12
    wins = sum(d > eps for d in groups.values())
    losses = sum(d < -eps for d in groups.values())
    return {"cases": len(have), "groups": len(groups), "wins": wins, "losses": losses,
            "ties": len(groups) - wins - losses, "sign_test_p": round(_sign_p(wins, wins + losses), 6)}


CONSTRAINT_ALPHA = 0.01


def _compare(metrics_spec: dict, bs: dict, cs: dict, alpha: float = 0.01,
             cases: list[dict] | None = None) -> tuple[dict, bool]:
    """Per-metric comparison over paired rounds, and whether more rounds could change the verdict.

    Primary metric: passes when the paired gain (median by default, or `aggregate: mean`) clears
    the bar and a sign test says the candidate wins more pairs than luck explains (p <= alpha).
    When the scorer prints the metric per case (`per_case`), the pairs are the groups of cases, not the
    rounds (_across_cases): on a fixed held-out set a deterministic score is the same every round, so a test
    over rounds would only measure rerun noise. More rounds then add no groups, so the comparison is decided.
    Other metrics: fail only when a sign test says they regress beyond their limit.
    Tied pairs say nothing about which side is better and are left out of the sign test. Gains are
    relative to the base by default; `gain: absolute` uses the metric's units (for scores that can be 0).
    """
    out, undecided = {}, False
    for metric, ms in metrics_spec.items():
        if metric not in bs or metric not in cs:
            raise JudgeError(f"no measurements for {metric!r}")
        lower = ms.get("direction", "lower") == "lower"
        aggregate = ms.get("aggregate", "median")
        if aggregate not in ("median", "mean") or ms.get("gain", "relative") not in ("relative", "absolute"):
            raise JudgeError(f"{metric}: aggregate must be median or mean, gain relative or absolute")
        pr = _paired(bs[metric], cs[metric], lower, absolute=ms.get("gain") == "absolute", aggregate=aggregate)
        n = len(pr["gains"])
        untied = sum(g != 0 for g in pr["gains"])
        across = _across_cases(metric, lower, cases) if ms.get("primary") else None
        if across is not None:
            bar = float(ms.get("min_improvement", 0.05))
            p = across["sign_test_p"]
            ok = pr["point"] >= bar and p <= alpha
        elif ms.get("primary"):
            bar = float(ms.get("min_improvement", 0.05))
            p = _sign_p(sum(g > 0 for g in pr["gains"]), untied)
            ok = pr["point"] >= bar and p <= alpha
            if ok and metric.startswith("scored.") and n > 1 and len(set(bs[metric])) == len(set(cs[metric])) == 1:
                # the same score every round on both sides: the rounds are reruns of one sample of cases, not
                # evidence, and a pass would rest on the bar alone (a gain on one case of many could clear it)
                raise JudgeError(f"{metric}: the scorer gave the same score every round on both sides, so the rounds "
                                 "say nothing about the cases; have the scorer print per_case (each case's value "
                                 "and group) so the judge can test across cases")
            undecided |= (not ok) and pr["point"] >= bar / 2
        else:
            limit = float(ms.get("max_regression", 0.05))
            p = _sign_p(sum(g < -limit for g in pr["gains"]), untied)
            ok = not (p <= CONSTRAINT_ALPHA)   # a smaller primary alpha must not make a regression easier to miss
            undecided |= ok and pr["point"] < -limit
        out[metric] = {"base": statistics.median(bs[metric]), "candidate": statistics.median(cs[metric]),
                       "gain": round(pr["point"], 4), "ci95": [round(x, 4) for x in pr["ci95"]],
                       "sign_test_p": round(p, 5), "ok": ok, "primary": bool(ms.get("primary")), "runs": n,
                       "tied": n - untied, "gain_kind": ms.get("gain", "relative"),
                       **({"cases": across} if across is not None else {})}
    return out, undecided


def _check_runner(spec: dict, cfg: dict, phase: str = "verdict") -> None:
    sc = (spec.get("measure") or {}).get("score") or {}
    if (phase != "probe" and sc.get("private") and not capabilities(cfg).get("private_paths_hidden")
            and cfg.get("unhidden_answers") is not True):
        raise JudgeError(f"the cell is scored on held-out answers, and the {sandbox_mode(cfg)} runner lets the code "
                         "under test read them (it runs as the judge, with the judge's files): a candidate could "
                         "read the answers it is scored on. Run in a container (sandbox: podman or docker), or, where "
                         "nothing else separates them, accept it with `unhidden_answers: true` in morphogen.local.yaml; "
                         "the verdict records the runner either way")
    obs = (spec.get("measure") or {}).get("observer") or {}
    if obs.get("type") == "otel" and capabilities(cfg).get("network_isolated"):
        raise JudgeError("an otel observer needs the run to reach the judge's receiver, and this runner has no "
                         f"network ({sandbox_mode(cfg)}); an agent's model calls can be counted at the gateway "
                         "instead (morphogen.local.yaml's gateway, metered.* metrics), or it runs with sandbox: none")
    metered = [k for k in ((spec.get("measure") or {}).get("metrics") or {}) if k.startswith("metered.")]
    if metered and not (cfg.get("served") and cfg["served"].gateway):
        raise JudgeError(f"the cell measures {', '.join(metered)}, counted at the model gateway, but no gateway "
                         "is named (morphogen.local.yaml's gateway: its container and meter)")
    gaps = missing(cfg, spec.get("requires") or [])
    if gaps:
        raise JudgeError(f"this target requires {', '.join(gaps)}, which the {sandbox_mode(cfg)} runner does not "
                         "provide; set sandbox: podman (or auto, with Podman installed) under spec.morphogen on the System in the catalog")


def _check_spec(spec: dict) -> dict:
    m = spec.get("measure") or {}
    if not m.get("run"):
        raise JudgeError("the cell has no run")
    metrics = m.get("metrics") or {}
    primaries = [k for k, v in metrics.items() if v.get("primary")]
    if len(primaries) != 1:
        raise JudgeError("exactly one metric in `better` must be primary")
    primary = primaries[0]
    observer = m.get("observer") or {}
    if primary.startswith("observed."):
        if observer.get("collected") != "outside":
            raise JudgeError("an observed metric can be primary only if the observer's data is collected outside "
                             "the code under test (measure.observer.collected: outside)")
    elif primary.startswith("metered."):
        pass   # counted by the operator's meter from the gateway's own record; _check_runner checks there is one
    elif primary.startswith("scored."):
        if not (m.get("score") or {}).get("run"):
            raise JudgeError("a scored metric can be primary only with a scorer (measure.score.run), "
                             "which reads each run's output outside the candidate")
    elif primary not in JUDGE_METRICS:
        raise JudgeError(f"the primary metric must be measured by the judge ({', '.join(JUDGE_METRICS)}), "
                         "observed outside the code under test (observed.*), scored outside the "
                         "candidate (scored.*), or counted at the model gateway (metered.*)")
    return metrics


def _trials_today(evidence, kind: str = "verdict") -> int:
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    return sum(1 for r in evidence.dump()
               if r.get("by") == "judge" and r.get("kind") == kind and str(r.get("at", "")).startswith(today))


def _clip(text: str, n: int = 300) -> str:
    text = text.strip()
    return text if len(text) <= n else text[:n] + f"... ({len(text) - n} more characters)"


def _clip_pair(expected: str, got: str, n: int = 300) -> tuple[str, str]:
    """Both outputs clipped to the same window, starting just before their first difference, so a
    difference past the first `n` characters still shows (a plain clip made them look identical)."""
    a, b = expected.strip(), got.strip()
    i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    start = max(0, i - 60)

    def window(t: str) -> str:
        part = t[start:start + n]
        return ((f"({start} characters before) ..." if start else "") + part +
                (f"... ({len(t) - start - n} more characters)" if len(t) > start + n else ""))
    return window(a), window(b)


def probe(root: Path, cfg: dict, target: str, candidate: str, evidence, base: str | None = None,
          cases: int = 5, rounds: int = 3, cell: str | None = None, request: dict | None = None) -> dict:
    """A practice run: feedback on a candidate, never a verdict. It is the optimizers' inner evaluator.

    Same rules as the judge (the base's catalog, default deny, the forbidden-file and
    setting checks, the cell's interface tests, fresh random inputs; scored against `search`
    answers, not the held-out ones), but it reports what an optimizer or an agent needs to learn
    from: the check's output, each generated case with the base's output and the candidate's where
    they differ, interface test results, and medians of a few paired rounds. Recorded as evidence of
    kind `probe`; it cannot be proposed for merging, and it does not count against
    budget.trials_per_day (budget.probes_per_day caps it instead).
    """
    repo = repo_root(root)
    base_sha = resolve(repo, base or cfg.get("trunk", "main"))
    cand_sha = resolve(repo, candidate)
    cfg = rules_config(repo, base_sha, cfg)
    serve.prepare(cfg, repo)
    limit = int((cfg.get("budget") or {}).get("probes_per_day", 0) or 0)
    if limit and _trials_today(evidence, "probe") >= limit:
        raise JudgeError(f"the probe budget for today ({limit}) is spent; the operator can raise "
                         "budget.probes_per_day on the System's spec.morphogen")
    with worktrees(repo, [base_sha, cand_sha]) as (btree, ctree):
        a = _admit(root, repo, cfg, target, cell, base_sha, cand_sha, btree, ctree, "probe")
        spec, rel, gate, metrics_spec, bdir, cdir = (a[k] for k in ("spec", "rel", "gate", "metrics_spec",
                                                                     "bdir", "cdir"))
        out: dict = {"target": a["subject"], "base": base_sha, "candidate": cand_sha, "binding": False}
        timeout = int(spec.get("timeout", 300))
        out["forbidden"] = a["forbidden"] + a["denied"]
        if a["cell"]:
            out["cell"] = a["cell"]
        out["parameters"], out["parameter_violations"] = a["parameters"], a["violations"]
        if not out["forbidden"] and not out["parameter_violations"]:
            if gate["tests"]:
                out["interfaces"] = _run_interface_tests(gate, cfg, timeout)
            if spec.get("check"):
                r = run(spec["check"], cdir, cfg, timeout=timeout, private=True)
                out["check"] = {"passed": r.rc == 0, "output": "" if r.rc == 0 else _clip(r.err or r.out, 1200)}
            eq = spec.get("equivalence")
            if eq:
                results = []
                for _ in range(max(0, min(int(cases), 50))):
                    seed = secrets.randbelow(2**31)
                    g = run(eq["gen"].format(seed=seed), bdir, cfg, timeout=timeout)
                    ob = run(eq["run"], bdir, cfg, stdin=g.out, timeout=timeout, private=True)
                    oc = run(eq["run"], cdir, cfg, stdin=g.out, timeout=timeout, private=True)
                    case = {"seed": seed, "status": "failed" if oc.rc != 0 else
                            ("ok" if oc.out.strip() == ob.out.strip() else "wrong")}
                    if case["status"] != "ok":
                        if oc.rc == 0:
                            exp, got = _clip_pair(ob.out, oc.out)
                        else:
                            exp, got = _clip(ob.out), _clip(oc.err or oc.out)
                        case.update({"input": _clip(g.out, 200), "expected": exp, "got": got})
                    results.append(case)
                out["cases"] = results
            practice: dict = {}
            # a scorer's words on its cases are for practice alone: with held-out answers and no `search` set beside
            # them, this probe is scored on those answers, and says nothing of them but the numbers
            sc = (spec.get("measure") or {}).get("score") or {}
            notes = [{}, {}] if sc.get("search") or not sc.get("private") else None
            try:
                _rounds(spec, [bdir, cdir], cfg, timeout, bdir, warmup=0, repeats=max(0, min(int(rounds), 10)),
                        into=practice, notes=notes)
                samples, outputs = practice["samples"], practice["outputs"]
            except CandidateFault as e:
                out["observer_error"] = str(e)
                samples, outputs = [{}, {}], []
            if outputs:
                out["metrics"] = {
                    m: {"base": statistics.median(samples[0][m]), "candidate": statistics.median(samples[1][m]),
                        "gain": round(statistics.median(_gain(b, c, ms.get("direction", "lower") == "lower",
                                                              ms.get("gain") == "absolute")
                                                        for b, c in zip(samples[0][m], samples[1][m])), 4)}
                    for m, ms in metrics_spec.items() if m in samples[0] and m in samples[1]}
                out["timed_output_mismatches"] = sum(1 for b, c in outputs if b != c)
            if notes and any(notes):
                out["notes"] = {"base": notes[0], "candidate": notes[1]}    # returned, never recorded
    serve.check(cfg)
    rec = evidence.append({
        "claim": f"probe of {cand_sha[:12]} against {base_sha[:12]} (practice; not a verdict)",
        "kind": "probe", "subject": {"system": a["cell"], "path": out["target"]},
        "refs": {"base": base_sha, "candidate": cand_sha}, "parameters": out["parameters"],
        "outcome": {k: v for k, v in out.items() if k in ("forbidden", "parameter_violations", "check", "metrics",
                                                          "timed_output_mismatches", "interfaces")}
        | {"cases": [{k: c[k] for k in ("seed", "status")} for c in out.get("cases", [])]},
        "sandbox": sandbox_mode(cfg), "settings": settings_of(cfg), "settings_from": cfg["settings_from"], **serve.record(cfg),
        **({"request": request} if request else {}),
        "trust": "measured", "by": "judge",
    })
    out["evidence_seq"] = rec["seq"]
    out["note"] = "practice only: only judge() can produce a verdict, and only a verdict can be proposed for merging"
    return out


def measure(root: Path, cfg: dict, target: str, ref: str, evidence, request: dict | None = None) -> dict:
    repo = repo_root(root)
    sha = resolve(repo, ref)
    cfg = rules_config(repo, sha, cfg)
    serve.prepare(cfg, repo)
    with worktrees(repo, [sha]) as (tree,):
        spec, rel, name, _ = _target(root, repo, cfg, target, tree)
        subject = f"cell:{name}"
        _check_spec(spec)
        _prepare_score(spec, repo)
        _check_runner(spec, cfg, "measure")
        interface, trust = _interface(spec)
        timeout = int(spec.get("timeout", 300))
        measured = _rounds(spec, [tree / rel], cfg, timeout, tree / rel, sides=("measured",))
        seeds, samples = measured["seeds"], measured["samples"]
    metrics = {k: statistics.median(v) for k, v in samples[0].items()}
    serve.check(cfg)
    rec = evidence.append({
        "claim": f"{name} at {sha[:12]} measures {json.dumps({k: round(v, 6) for k, v in metrics.items()}, sort_keys=True)}",
        "kind": "measurement",
        "subject": {"system": name, "path": subject},
        "method": f"median of {len(next(iter(samples[0].values())))} runs timed outside the process; random seed",
        "outcome": metrics,
        "refs": {"commit": sha},
        "seeds": {"bench": seeds},
        "interface": interface,
        **({"simulates": spec["simulates"]} if interface == "simulated" else {}),
        **({"inputs": spec["measure"]["inputs_digest"]} if spec["measure"].get("inputs") else {}),
        "sandbox": sandbox_mode(cfg),
        "runner": capabilities(cfg),
        "settings": settings_of(cfg),
        "settings_from": cfg["settings_from"], **serve.record(cfg),
        **({"request": request} if request else {}),
        "trust": trust,
        "by": "judge",
    })
    out = {"target": name, "commit": sha, "metrics": metrics, "interface": interface, "trust": trust,
           "sandbox": rec["sandbox"], "evidence_seq": rec["seq"]}
    if interface == "simulated":
        out["note"] = SIMULATED_NOTE.format(what=spec["simulates"])
    return out


def judge_change(root: Path, cfg: dict, base: str, candidate: str, evidence, timeout: int = 300,
                 request: dict | None = None) -> dict:
    """Judge a change that claims no improvement, by the base's rules: no target and no measure. The cells
    it belongs to come from the files it changes (each cell whose `change` covers the file). It passes when
    every changed file belongs to a cell that may change it (default deny: the rules, and files no cell
    claims, never change), it shadows no standard module, its settings stay within their bounds, and the
    tests of every interface those cells' scopes touch (and those at the boundary of each system around
    them), with the cells' own tests, pass on the candidate. Recorded as a verdict on the change."""
    repo = repo_root(root)
    base_sha, cand_sha = resolve(repo, base), resolve(repo, candidate)
    on_trunk(repo, cfg, base_sha)
    cfg = rules_config(repo, base_sha, cfg)
    serve.prepare(cfg, repo)
    with worktrees(repo, [base_sha, cand_sha]) as (btree, ctree):
        proj = structure_of(btree)
        changed = _changed(repo, base_sha, cand_sha)
        if not changed:
            raise JudgeError(f"{candidate} changes nothing against {base}")
        files = {p: sorted(c for c in proj.doc.cells if proj.allows([c], p)) for p in changed}
        cells = sorted({c for owners in files.values() for c in owners})
        denied = proj.check_changes(cells, changed, btree, ctree)
        denied = [d if files.get(d.split(":", 1)[0]) else f"{d.split(':', 1)[0]}: no cell may change it"
                  if d.endswith("outside what the cell may change") else d for d in denied]
        forbidden = _forbidden(changed, Path("."))
        gates = [_cell_gate(proj, c, ctree, btree) for c in cells]
        parameters, violations = _parameters([x for g in gates for x in g["parameters"]])
        refused = bool(denied or forbidden or violations)
        tests, seen = [], set()
        for c in cells:
            for t in _listed(proj.cell(c).tests):
                if ("cell", c, t) not in seen:
                    seen.add(("cell", c, t))
                    tests.append({"cell": c, "test": t, "dir": ctree / proj.dir(c)})
        for g in gates:
            for t in g["tests"]:
                if t["test"] not in seen:
                    seen.add(t["test"])
                    tests.append({**t, "dir": ctree})
        results = []
        if not refused:
            for t in tests:
                r = run(t["test"], t["dir"], cfg, timeout=timeout, private=True)
                results.append({k: v for k, v in t.items() if k != "dir"} | {"passed": r.rc == 0}
                               | ({} if r.rc == 0 else {"output": _clip(r.err or r.out, 600)}))
    passed = not refused and all(x["passed"] for x in results)
    reasons = []
    if denied:
        reasons.append("changes what no cell in its scope may change: " + "; ".join(denied))
    if forbidden:
        reasons.append(f"changes files that shadow standard modules or customise Python: {', '.join(forbidden)}")
    reasons += violations
    for x in results:
        if not x["passed"]:
            what = f"interface {x['interface']}" if x.get("interface") else f"cell {x['cell']}"
            reasons.append(f"{what}: its test fails on the candidate ({x['test']})")
    decisions = [proj.gate(c, passed)["decision"] for c in cells] or ["none"]
    gate = {"decision": "none" if not passed else "merge" if all(d == "merge" for d in decisions) else "review",
            "cells": {c: proj.gate(c, passed) for c in cells}}
    verdict = "pass" if passed else "fail"
    serve.check(cfg)
    rec = evidence.append({
        "claim": f"change {cand_sha[:12]} against {base_sha[:12]} keeps what {', '.join(cells) or 'nothing'} "
                 f"promise{'s' if len(cells) == 1 else ''}" if passed else
                 f"change {cand_sha[:12]} against {base_sha[:12]} is refused",
        "kind": "verdict",
        "verdict": verdict,
        "subject": {"system": ", ".join(cells), "path": "change"},
        "method": "base's catalog; cells from the changed files; default deny; forbidden-file check; "
                  "declared settings; each cell's tests and the tests of every interface its scope touches "
                  "or its enclosing systems' boundaries cross, from the base, run on the candidate",
        "outcome": {"files": files, "denied": denied, "forbidden": forbidden, "parameter_violations": violations,
                    "tests": results},
        "refs": {"base": base_sha, "candidate": cand_sha},
        "parameters": parameters,
        "cells": cells,
        "gate": gate,
        "sandbox": sandbox_mode(cfg),
        "runner": capabilities(cfg),
        "settings": settings_of(cfg),
        "settings_from": cfg["settings_from"], **serve.record(cfg),
        **({"request": request} if request else {}),
        "trust": "measured",
        "by": "judge",
    })
    return {"verdict": verdict, "gate": gate, "base": base_sha, "candidate": cand_sha, "cells": cells,
            "files": files, "tests": results, "parameters": parameters, "reasons": reasons,
            "sandbox": rec["sandbox"], "settings": rec["settings"], "evidence_seq": rec["seq"]}


def judge(root: Path, cfg: dict, target: str, base: str, candidate: str, evidence,
          labels: dict | None = None, cell: str | None = None, request: dict | None = None) -> dict:
    """Score `candidate` against `base` by the base's rules. For a cell (named, or found because the base's
    structure says it measures `target`), also the tests of every interface the cell's scope touches,
    its parameters in the base's structure, and the system guard.
    `labels` (optimizer, member, values, approach) are recorded with the verdict and never affect it."""
    repo = repo_root(root)
    base_sha, cand_sha = resolve(repo, base), resolve(repo, candidate)
    on_trunk(repo, cfg, base_sha)
    cfg = rules_config(repo, base_sha, cfg)
    serve.prepare(cfg, repo)
    limit = int((cfg.get("budget") or {}).get("trials_per_day", 0) or 0)
    if limit and _trials_today(evidence) >= limit:
        raise JudgeError(f"the trial budget for today ({limit}) is spent; the operator can raise "
                         "budget.trials_per_day on the System's spec.morphogen")
    with worktrees(repo, [base_sha, cand_sha]) as (btree, ctree):
        a = _admit(root, repo, cfg, target, cell, base_sha, cand_sha, btree, ctree)
        spec, rel, cell, gate, metrics_spec, bdir, cdir = (a[k] for k in ("spec", "rel", "cell", "gate",
                                                                           "metrics_spec", "bdir", "cdir"))
        forbidden, denied = a["forbidden"], a["denied"]
        parameters, param_violations, subject = a["parameters"], a["violations"], a["subject"]
        name = a["cell"]
        interface, trust = _interface(spec)
        timeout = int(spec.get("timeout", 300))
        refused = bool(forbidden or denied or param_violations)  # refused before anything runs

        check_ok, check_detail = True, "no check defined"
        if spec.get("check") and not refused:
            r = run(spec["check"], cdir, cfg, timeout=timeout, private=True)
            check_ok = r.rc == 0
            check_detail = "passed" if check_ok else (r.err or r.out).strip()[-600:]
        interface_results = _run_interface_tests(gate, cfg, timeout) if not refused else []
        interfaces_ok = all(x["passed"] for x in interface_results)
        check_ok = check_ok and interfaces_ok

        eq = spec.get("equivalence")
        eq_seeds, mismatches, failures = [], 0, 0
        if eq and not refused:
            for _ in range(int(eq.get("cases", 5))):
                seed = secrets.randbelow(2**31)
                eq_seeds.append(seed)
                g = run(eq["gen"].format(seed=seed), bdir, cfg, timeout=timeout)
                if g.rc != 0:
                    raise JudgeError(f"input generator failed on the base: {g.err.strip()[-400:]}")
                ob = run(eq["run"], bdir, cfg, stdin=g.out, timeout=timeout, private=True)
                if ob.rc != 0:
                    raise JudgeError(f"the base failed on a generated input: {ob.err.strip()[-400:]}")
                oc = run(eq["run"], cdir, cfg, stdin=g.out, timeout=timeout, private=True)
                if oc.rc != 0:
                    failures += 1
                elif oc.out.strip() != ob.out.strip():
                    mismatches += 1
        equivalent = mismatches == 0 and failures == 0

        comparisons, perf_ok, bench_seeds, outputs, timed_mismatches, system = {}, False, [], [], 0, None
        recorded: dict = {}
        candidate_fault = None
        held = None
        if check_ok and equivalent and not refused:
            m = spec["measure"]
            held = heldout(spec, evidence)      # counted only when the scorer will run on the held-out set
            rounds: dict = {}
            try:
                _rounds(spec, [bdir, cdir], cfg, timeout, bdir, metrics_spec=metrics_spec, into=rounds,
                        alpha=held["alpha"] if held else 0.01, verdict=True)
            except CandidateFault as e:
                candidate_fault = str(e)
            comparisons, outputs, bench_seeds = rounds["comparisons"], rounds["outputs"], rounds["seeds"]
            recorded = _recorded(metrics_spec, *rounds["samples"])
            # The timed runs must produce what the base produces on the same input. Otherwise code
            # that can tell a timed run from a checked one (an environment variable, argv, the caller)
            # could do less work only when timed. Opt out only for workloads whose output varies.
            if m.get("same_output", True):
                timed_mismatches = sum(1 for b, c in outputs if b != c)
            perf_ok = not candidate_fault and not timed_mismatches and bool(comparisons) and \
                all(c["ok"] for c in comparisons.values())
            if perf_ok and gate.get("guard"):
                system = _system_guard(gate["guard"], repo, cfg, btree, ctree, timeout)
                perf_ok = system["ok"]

    passed = not refused and check_ok and equivalent and perf_ok
    reasons = []
    if denied:
        reasons.append("changes what the cell may not change: " + "; ".join(denied))
    if forbidden:
        reasons.append(f"changes files that shadow standard modules or customise Python: "
                       f"{', '.join(forbidden)}")
    reasons += param_violations
    if candidate_fault:
        reasons.append(candidate_fault)
    if system and not system["ok"]:
        worst = [f"{k} {c['gain']:+.1%}" for k, c in (system.get("metrics") or {}).items() if not c["ok"]]
        reasons.append(f"the system ({system['cell']}, {system['target']}) gets worse: "
                       + (", ".join(worst) or system.get("reason") or
                          f"{system.get('timed_output_mismatches')} runs changed its output"))
    for x in interface_results:
        if not x["passed"]:
            reasons.append(f"interface {x['interface']}: its test fails on the candidate ({x['test']})")
    if not check_ok and interfaces_ok:
        reasons.append("the base's tests fail on the candidate")
    if not equivalent:
        reasons.append(f"{mismatches} wrong and {failures} failed outputs on {len(eq_seeds)} generated inputs")
    if timed_mismatches:
        reasons.append(f"{timed_mismatches} of {len(outputs)} timed runs gave different output from the base "
                       "on the same input")
    for metric, c in comparisons.items():
        if not c["ok"] and c.get("cases"):
            k = c["cases"]
            reasons.append(f"{metric}: gain {c['gain']:+.1%}, better in {k['wins']} and worse in {k['losses']} of "
                           f"{k['groups']} groups of cases (sign test across groups p={k['sign_test_p']}): does not "
                           "meet the bar")
        elif not c["ok"]:
            reasons.append(f"{metric}: gain {c['gain']:+.1%} (95% interval {c['ci95'][0]:+.1%} to "
                           f"{c['ci95'][1]:+.1%}, sign test p={c['sign_test_p']}) does not meet the bar")
    notes = []
    if interface == "simulated":
        notes.append(SIMULATED_NOTE.format(what=spec["simulates"]))
    verdict = "pass" if passed else "fail"
    serve.check(cfg)
    rec = evidence.append({
        "claim": f"{name}: {cand_sha[:12]} is {'better than' if passed else 'not better than'} {base_sha[:12]}",
        "kind": "verdict",
        "verdict": verdict,
        "subject": {"system": name, "path": subject},
        "method": "base's catalog; default deny; forbidden-file check; declared settings; base's tests; "
                  "output equivalence on fresh "
                  "random inputs; paired ABBA runs timed outside the process, each checked for the base's "
                  "output; sign test",
        "outcome": {"forbidden": forbidden, "denied": denied, "parameter_violations": param_violations,
                    "check": check_ok, "interfaces": interface_results, "system": system,
                    "generated_inputs": len(eq_seeds),
                    "wrong": mismatches, "failed": failures, "timed_output_mismatches": timed_mismatches,
                    "metrics": comparisons, "recorded": recorded},
        "refs": {"base": base_sha, "candidate": cand_sha},
        "parameters": parameters,
        **({"cell": cell, "scope": gate["scope"]} if cell else {}),
        "seeds": {"equivalence": eq_seeds, "bench": bench_seeds},
        "labels": {str(k): str(v) for k, v in (labels or {}).items()},
        "interface": interface,
        **({"simulates": spec["simulates"]} if interface == "simulated" else {}),
        **({"inputs": spec["measure"]["inputs_digest"]} if spec["measure"].get("inputs") else {}),
        **({"heldout": held} if held else {}),
        "gate": a["proj"].gate(name, passed),
        "sandbox": sandbox_mode(cfg),
        "runner": capabilities(cfg),
        "settings": settings_of(cfg),
        "settings_from": cfg["settings_from"], **serve.record(cfg),
        **({"request": request} if request else {}),
        "trust": trust,
        "by": "judge",
    })
    return {
        "verdict": verdict,
        "gate": rec["gate"],
        "target": name,
        "base": base_sha,
        "candidate": cand_sha,
        "parameters": parameters,
        "check": check_detail if not check_ok else "passed",
        "cell": cell,
        "interfaces": interface_results,
        "system": system,
        "generated_inputs": {"cases": len(eq_seeds), "wrong": mismatches, "failed": failures},
        "metrics": comparisons,
        "reasons": reasons,
        "notes": notes,
        "interface": interface,
        "trust": trust,
        "sandbox": rec["sandbox"],
        "settings": rec["settings"],
        "evidence_seq": rec["seq"],
        **({"heldout": held} if held else {}),
    }
