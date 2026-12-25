"""Where a trial runs when it runs here: in a container for each command, so that a change that nobody has seen yet reaches nothing of the
operator's. The settings are the operator's, under `maintain:` in morphogen.local.yaml:

    sandbox: podman            # or docker; or none: every trial runs with all the operator's rights. It has to be said, nothing is assumed
    sandbox_image: IMAGE       # with `sh`, and all that the trial needs; best pinned as NAME@sha256:...
    sandbox_network: none      # what holds when it is left out; or a network of the engine's
    sandbox_memory: 2g         # for all that a command starts, and for what it writes to /tmp, which is in memory
    sandbox_processes: 256     # at most, at one time

What a command finds there: the committed files, read-only, in the folder it starts in, without .git and of `questions/` only `trials/` and the
one patch it was given; the same files with that patch put in, in the folder that MORPHOGEN_WITH names; an empty /tmp to write to; and no
variable of the operator's. MORPHOGEN_SANDBOX says which engine it is. Its time is the trial's `timeout_s`.

It is root there, with the rights to give files to another user, to become one and to end what that one runs, and none else of root's. So the trial's script can run
the change as somebody who cannot read the files the script was given, nor write the script's answer for it (`questions/trials/PART.py`, as
`morphogen init` writes it, does). A script that does not leaves the change free to do both: docs/start.md says what a trial has to do.

A container shares the machine's kernel: this is no wall against a hole in that. `runner.py` is the judge's own, and not used for this: it has no limit on
processes, and what it starts goes on when its time is over.
"""

from __future__ import annotations

import hashlib
import os
import pwd
import re
import secrets
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .runner import ENGINES, available as answers

SETTINGS = ("sandbox", "sandbox_image", "sandbox_network", "sandbox_memory", "sandbox_processes")
PREFIX = "morphogen-trial-"         # of the containers' names
LABEL = "morphogen.trial"
PATIENCE = 300                      # seconds for a call of the engine: while it builds or fetches something else, every other call waits
UNSAID = ("maintain: say in `sandbox` where a trial runs, since it runs a change before you have seen it: `podman` or `docker`, with a `sandbox_image` "
          "that has what the trial needs, or `none`, with all your rights on this machine")


def hosts(f: Path) -> Path:
    """For a container's /etc/hosts: an engine would give its own, with the names in this machine's."""
    f.write_text("127.0.0.1 localhost\n::1 localhost\n")
    f.chmod(0o644)
    return f


class SandboxError(RuntimeError):
    """The sandbox itself does not work, which says nothing about what was to run in it."""


def misplaced(engine: str) -> str:
    """Why Podman must not even be called here, or "". It keeps its images in HOME, and what is mounted in XDG_RUNTIME_DIR. With another HOME and the
    same runtime folder it opens a second store, and both write one mountpoints.json. On 2026-12-24 a test that set HOME did that (4.9.3), and at that
    second Podman lost the file systems of all the containers that the user had running. So both are the user's own, or neither."""
    uid = os.getuid()
    if engine != "podman" or not uid:
        return ""
    own, home = pwd.getpwuid(uid).pw_dir, os.environ.get("HOME", "")
    runs = f"/run/user/{uid}"
    data = os.path.realpath(os.environ.get("XDG_DATA_HOME") or own)         # it may be set for good, but not to a folder that is there for a while
    mine = os.path.realpath(home) == os.path.realpath(own) and not data.startswith(os.path.realpath(tempfile.gettempdir()) + "/")
    if not os.path.isdir(runs) or mine == (os.environ.get("XDG_RUNTIME_DIR", runs).rstrip("/") == runs):
        return ""
    return (f"HOME, XDG_DATA_HOME and XDG_RUNTIME_DIR have to be this user's own ({own}, {runs}), or all others: as they are, Podman would disturb the "
            "containers that this user has running")


def available(engine: str) -> bool:
    return not misplaced(engine) and answers(engine)


@dataclass(frozen=True)
class Sandbox:
    engine: str
    image: str
    network: str = "none"
    memory: str = "2g"
    processes: int = 256

    def _call(self, *args: str, timeout: int = PATIENCE) -> subprocess.CompletedProcess:
        try:
            return subprocess.run([self.engine, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=timeout)
        except FileNotFoundError:
            raise SandboxError(f"maintain: sandbox is {self.engine}, and there is no program {self.engine} here. Install it; or say `sandbox: none`: "
                               "a change is then run with all your rights, before you have seen it") from None
        except (OSError, subprocess.TimeoutExpired) as e:
            raise SandboxError(f"sandbox: {self.engine} {args[0]}: {'no end in ' + str(timeout) + ' s' if isinstance(e, subprocess.TimeoutExpired) else e}") from None

    def ready(self) -> str:
        """The image's id. It is fetched when it is not there, so that this is not in what a trial measures."""
        if why := misplaced(self.engine):
            raise SandboxError(f"sandbox: {why}")
        look = ("image", "inspect", "--format", "{{.Id}}", self.image)
        r = self._call(*look)
        if r.returncode:
            if (got := self._call("pull", "-q", self.image, timeout=1800)).returncode:
                raise SandboxError(f"sandbox: {self.engine} has no image {self.image} and cannot fetch it: {(got.stderr or got.stdout).strip()[-400:]}")
            r = self._call(*look)
        if r.returncode or not r.stdout.strip():
            raise SandboxError(f"sandbox: {self.engine} image inspect: {r.stderr.strip()[-400:]}")
        return r.stdout.split()[0]

    def start(self, name: str, label: str, timeout: int, user: str = "0:0") -> list[str]:
        """What starts a container that reaches nothing, up to its mounts, its variables and its command."""
        args = [self.engine, "run", "--rm", "--name", name, "--label", label, "--pull", "never", "--log-driver", "none",
                "--network", self.network, "--memory", self.memory, "--memory-swap", self.memory, "--pids-limit", str(self.processes),
                "--read-only", "--tmpfs", "/tmp:rw,exec,nosuid,nodev,mode=1777", "--security-opt", "no-new-privileges", "--user", user, "--cap-drop", "all"]
        if self.engine == "podman":     # it would pass on the operator's proxy, with its password; and it ends by itself if this program is killed
            args += ["--http-proxy=false", "--image-volume", "ignore", "--timeout", str(int(timeout) + 60)]
        return args

    @staticmethod
    def _of(root: Path) -> str:
        return f"{LABEL}={hashlib.sha256(str(Path(root).resolve()).encode()).hexdigest()[:16]}"

    def sweep(self, root: Path) -> None:
        """Ends what a program that was killed left running for this folder. Only for one who knows that nobody else runs trials there."""
        r = self._call("ps", "-aq", "--filter", f"label={self._of(root)}")
        if r.returncode:
            raise SandboxError(f"sandbox: {self.engine} ps: {r.stderr.strip()[-400:]}")
        for c in r.stdout.split():
            self.end(c)

    def end(self, name: str) -> None:
        self._call("rm", "-f", "-v", *(("-t", "0") if self.engine == "podman" else ()), name)

    @contextmanager
    def open(self, root: Path) -> Iterator[Box]:
        """For the commands of one trial, which are given what is committed in `root` now."""
        image = self.ready()
        with tempfile.TemporaryDirectory(prefix=PREFIX) as tmp:
            yield Box(self, Path(root), Path(tmp).resolve(), image)


class Box:
    def __init__(self, sandbox: Sandbox, root: Path, tmp: Path, image: str):
        self.sandbox, self.root, self.tmp, self.image = sandbox, root, tmp, image
        self.at, self.changed = tmp / "now", {}
        top = Path(self._git(root, "rev-parse", "--show-toplevel").strip())
        self.sub = root.resolve().relative_to(top.resolve())
        self.at.mkdir()
        index = {"GIT_INDEX_FILE": str(tmp / "index")}
        self._git(top, "read-tree", "HEAD", env=index)
        self._git(top, "checkout-index", "-a", "-q", f"--prefix={self.at}/", env=index)
        asked = self.at / self.sub / "questions"        # other questions, and what came of them, are not for a change to see
        if asked.exists():
            shutil.rmtree(asked)
        if (root / "questions/trials").is_dir():        # as it is now: a trial that is being written is tried before it is committed
            shutil.copytree(root / "questions/trials", asked / "trials", symlinks=True)
        self._readable(self.at)
        hosts(tmp / "hosts")

    @staticmethod
    def _git(cwd: Path, *args: str, env: dict | None = None, **kw) -> str:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace", env={**os.environ, **(env or {})}, **kw)
        if r.returncode:
            raise SandboxError(f"sandbox: a trial is given what is committed: git {args[0]}: {r.stderr.strip()[-300:]}")
        return r.stdout

    @staticmethod
    def _readable(d: Path) -> None:
        """All may read the files, and only root may enter the folder: so a script can give a copy to a user who cannot see the rest."""
        subprocess.run(["chmod", "-R", "a+rX", str(d)], check=True)
        d.chmod(0o700)

    def _with(self, change: str) -> Path:
        """The files with this patch put in, made here, since the image needs no git."""
        if change not in self.changed:
            d = self.tmp / f"with{len(self.changed)}"
            shutil.copytree(self.at, d, symlinks=True)
            self._git(d / self.sub, "apply", str((self.root / change).resolve()), env={"GIT_CEILING_DIRECTORIES": str(self.tmp)})
            self._readable(d)
            self.changed[change] = d
        return self.changed[change]

    def command(self, cmd: str, timeout: int, change: str | None = None) -> tuple[str, list[str]]:
        """The name of a new container, and what starts it. It writes an empty line first, to say that it is there."""
        s, name = self.sandbox, PREFIX + secrets.token_hex(6)
        shutil.rmtree(self.at / self.sub / "questions/changes", ignore_errors=True)
        mounts = [(self.at, "/w"), (self.tmp / "hosts", "/etc/hosts")]
        # Python's images come without compiled modules, and nothing can be written beside them: each start would compile them again
        env = {"HOME": "/tmp", "PYTHONPYCACHEPREFIX": "/tmp/pycache", "MORPHOGEN_SANDBOX": s.engine}
        if change:
            mounts.append((self._with(change), "/with"))
            env["MORPHOGEN_WITH"] = str(Path("/with") / self.sub)
            f = self.at / self.sub / change
            f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.root / change, f)
        args = s.start(name, s._of(self.root), timeout)
        for cap in ("CHOWN", "SETUID", "SETGID", "KILL", "DAC_OVERRIDE"):        # the last to read the operator's files, where root is not the operator (Docker)
            args += ["--cap-add", cap]
        for here, there in mounts:
            args += ["-v", f"{here}:{there}:ro,Z"]
        for k, v in env.items():
            args += ["-e", f"{k}={v}"]
        return name, [*args, "-w", str(Path("/w") / self.sub), "--entrypoint", "sh", self.image, "-c", f"echo >&2; {cmd}"]

    def works(self) -> None:
        """Whether a container starts at all, asked when one gave an exit code that is the engine's own too."""
        name, args = self.command("true", PATIENCE)
        try:
            r = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=PATIENCE)
        except (OSError, subprocess.TimeoutExpired) as e:
            self.sandbox.end(name)
            raise SandboxError(f"sandbox: no container starts: {type(e).__name__}") from None
        if r.returncode:
            raise SandboxError(f"sandbox: no container starts: {r.stderr.strip()[-400:]}")


def named(c: dict) -> Sandbox | None:
    """The sandbox that the settings under `maintain:` name; None when they say `none`. Not to say it is an error."""
    engine = c.get("sandbox")
    if engine is None:
        raise SandboxError(UNSAID)
    if engine == "none":
        return None
    if engine not in ENGINES:
        raise SandboxError(f"maintain: sandbox is {' or '.join(ENGINES)}, or none, and not {engine!r}")
    image = c.get("sandbox_image")
    if not isinstance(image, str) or not re.fullmatch(r"\w\S*", image):
        raise SandboxError("maintain: `sandbox_image` names the image that has what the trial needs, such as docker.io/library/python:3.13-alpine")
    s = Sandbox(engine, image, c.get("sandbox_network", "none"), c.get("sandbox_memory", "2g"), c.get("sandbox_processes", 256))
    if not isinstance(s.network, str) or not re.fullmatch(r"\w\S*", s.network):
        raise SandboxError("maintain: sandbox_network is `none`, or the name of a network")
    if not re.fullmatch(r"[1-9]\d*[bkmg]", str(s.memory)):
        raise SandboxError("maintain: sandbox_memory is a number with b, k, m or g after it, such as 2g")
    if type(s.processes) is not int or s.processes < 1:
        raise SandboxError("maintain: sandbox_processes is a whole number, 1 at least")
    return s
