"""Runners: where the judge's commands run, and which guarantees hold there.

Each runner declares the guarantees it provides; a cell may require some (`requires:` in
the catalog), and the judge refuses to score it on a runner that lacks them rather than quietly
giving weaker evidence. Every verdict records the guarantees that held.

    network_isolated      the command cannot reach the network
    read_only_tree        the command cannot change the code it is judged on
    private_paths_hidden  only the candidate's tree is visible: not the scorer's private answers,
                          not the rest of the machine
    fresh_state           nothing a run writes survives into the next run
    resource_limits       memory and CPU are capped
    timing                'stable' when timings are comparable run to run, 'noisy' otherwise

Shipped: `podman` (the default: rootless, no daemon), `docker` (the same container path, for
machines that have Docker), and `none` (directly on this machine, with a private TMPDIR and HOME
per run, which is not isolation). `auto` picks Podman, then Docker, then none.

Future runners, not built: bubblewrap (unprivileged Linux namespaces, no images, the host's own
interpreter and packages; what Claude Code's Linux sandbox uses), gVisor (a user-space kernel),
Firecracker (micro-VMs), macOS's sandbox, and remote runners (a CI job, a Kubernetes Job).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path

from .errors import JudgeError

GUARANTEES = ("network_isolated", "read_only_tree", "private_paths_hidden", "fresh_state", "resource_limits")
CONTAINER_CAPS = {**{g: True for g in GUARANTEES}, "timing": "stable"}
RUNNERS = {
    "none": {**{g: False for g in GUARANTEES}, "timing": "stable"},
    "podman": CONTAINER_CAPS,
    "docker": CONTAINER_CAPS,
}
ENGINES = ("podman", "docker")  # auto's order
_AVAILABLE: dict[str, bool] = {}


def available(engine: str) -> bool:
    """Whether a container engine is installed and answering."""
    if engine not in _AVAILABLE:
        ok = False
        if shutil.which(engine):
            try:
                ok = subprocess.run([engine, "info"], capture_output=True, timeout=15).returncode == 0
            except (subprocess.TimeoutExpired, OSError):
                ok = False
        _AVAILABLE[engine] = ok
    return _AVAILABLE[engine]


def sandbox_mode(cfg: dict) -> str:
    want = cfg.get("sandbox", "auto")
    if want == "none":
        return "none"
    if want in ENGINES:
        if not available(want):
            raise RuntimeError(f"sandbox is set to {want}, but {want} is not available")
        return want
    if want != "auto":
        raise RuntimeError(f"unknown sandbox {want!r}; use auto, podman, docker or none")
    for engine in ENGINES:
        if available(engine):
            return engine
    return "none"


def capabilities(cfg: dict) -> dict:
    mode = sandbox_mode(cfg)
    return {"runner": mode, **RUNNERS[mode]}


def missing(cfg: dict, required: list[str]) -> list[str]:
    """The required guarantees this project's runner does not provide."""
    caps = capabilities(cfg)
    return [g for g in required if not caps.get(g)]


@dataclass
class Result:
    rc: int
    out: str
    err: str
    seconds: float
    metered: dict = field(default_factory=dict)   # the operator's meter's count of the run's model calls (serve.py)


def tree_root(cwd: Path) -> Path:
    """The top of the git worktree holding `cwd` (the candidate's or the base's whole tree), or `cwd`
    itself outside git. Containers mount this tree, so a target can use code shared with the rest of
    its repository; the scorer's private answers live outside it and stay hidden. Git is not asked: a folder with
    HEAD, objects/ and refs/ in it is a repository to git, whose `config` can name any folder of this machine as
    its tree. No commit can hold a `.git` (gitsafe.export refuses it), so the nearest one is the judge's own."""
    at = Path(cwd).resolve()
    return next((d for d in (at, *at.parents) if (d / ".git").exists()), at)


def run(cmd: str, cwd: Path, cfg: dict, *, stdin: str | None = None, env: dict | None = None,
        timeout: int = 300, private: bool = False, inputs: str | None = None) -> Result:
    """Run `cmd` in `cwd`. `private`: for code under test. In a container every run is fresh
    anyway; without one, the run gets its own empty TMPDIR and HOME, removed afterwards, so
    nothing it writes there reaches the next run. `inputs`: a directory outside the tree the run may
    read (MORPHOGEN_INPUTS); a container mounts it read-only at /inputs. What the operator serves
    (cfg["served"], serve.py: env values, services, the model gateway and its meter) is given to the run,
    a run whose output holds a secret value is refused (JudgeError) before any of its output leaves here,
    and the meter's count of the run's model calls comes back as Result.metered."""
    mode = sandbox_mode(cfg)
    env = {"PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    served = cfg.get("served")
    if inputs:
        env["MORPHOGEN_INPUTS"] = "/inputs" if mode in ("docker", "podman") else str(inputs)
    with (served.session(mode) if served and mode in ("docker", "podman") else nullcontext()) as ses:
        r = _run(cmd, cwd, cfg, mode, stdin, env, timeout, private, inputs, served,
                 ses.network if ses else None, ses.env_file if ses else None)
    if ses:
        r.metered = ses.metered
    if served:
        leaked = served.leaks(r.out, r.err, extra=ses.secrets if ses else None)
        if leaked:
            raise JudgeError(f"a run printed the value of {', '.join(leaked)} (as it is or encoded): refused, and "
                             "none of its output is kept")
    return r


def _run(cmd, cwd, cfg, mode, stdin, env, timeout, private, inputs, served, net, env_file) -> Result:
    scratch = None
    if mode in ("docker", "podman"):
        root = tree_root(cwd)
        inner = Path("/w") / Path(cwd).resolve().relative_to(root)
        mount = f"{root}:/w:ro" + (",Z" if mode == "podman" else "")  # Z: SELinux relabel for rootless Podman
        args = [mode, "run", "--rm", "-i", "--network", net or "none", "--memory", "1g", "--cpus", "1",
                "-v", mount, "-w", str(inner)]
        if inputs:
            args += ["-v", f"{inputs}:/inputs:ro" + (",z" if mode == "podman" else "")]
        if env_file:
            args += ["--env-file", str(env_file)]   # served values: never on a command line
        for k, v in env.items():
            args += ["-e", f"{k}={v}"]
        args += [cfg.get("sandbox_image", "python:3.12-slim"), "sh", "-c", cmd]
        full_env = None
    else:
        args = ["sh", "-c", cmd]
        full_env = {**os.environ, **(served.passed if served else {}), **env}
        if private:
            scratch = Path(tempfile.mkdtemp(prefix="morphogen-run-"))
            (scratch / "tmp").mkdir()
            (scratch / "home").mkdir()
            (scratch / "run").mkdir(mode=0o700)
            tmp = str(scratch / "tmp")
            full_env.update({"TMPDIR": tmp, "TEMP": tmp, "TMP": tmp, "HOME": str(scratch / "home"),
                             # with another HOME and the user's own runtime folder, a Podman that the command calls breaks the user's containers
                             "XDG_RUNTIME_DIR": str(scratch / "run")})
            for k in ("XDG_DATA_HOME", "XDG_CONFIG_HOME"):      # nor the user's own store beside another runtime folder
                full_env.pop(k, None)
    t0 = time.perf_counter()
    try:
        p = subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True,
                           timeout=timeout, env=full_env)
        return Result(p.returncode, p.stdout, p.stderr, time.perf_counter() - t0)
    except subprocess.TimeoutExpired:
        return Result(124, "", f"timed out after {timeout}s", time.perf_counter() - t0)
    finally:
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)
