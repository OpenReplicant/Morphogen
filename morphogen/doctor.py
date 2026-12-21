"""`morphogen intake doctor`: is the intake set up so the author's side cannot reach the judge's (PLAN 8f)?

Each side sees only its own half of the boundary, so the doctor runs on both:

    morphogen intake doctor NAME --judge morphogen-judge      # as the author: what can I reach?
    sudo -u morphogen-judge morphogen intake doctor NAME --side judge   # as the judge, run by the owner

The author's side checks that the judge is another user whose home it can neither read, enter nor write; that
the intake script is root's, unwritable, and runs only `intake judge`; and what sudo lets it run as the judge
(only that script, with no password). The judge's side checks its home's mode, the request, its clone (on
the base branch, clean), the held-out paths, that Morphogen runs from an install the author cannot write,
and rootless Podman with the sandbox image, the service images and the gateway in the judge's own store.

It only reads and reports. Creating the user, the sudoers rule and the script stays the owner's: they need
root. A check is ok (true), failed (false: the boundary does not hold), or unknown (null: it could not be
checked from this side, and the detail says what to check by hand).
"""

from __future__ import annotations

import os
import pwd
import stat
import subprocess
from pathlib import Path
from typing import Callable

import yaml

SCRIPT = Path("/usr/local/bin/morphogen-intake")


def _check(name: str, ok: bool | None, detail: str) -> dict:
    return {"check": name, "ok": ok, "detail": detail}


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(cmd, 127, "", str(e))


# --- the author's side

def sudo_rules(listing: str, judge: str, script: Path) -> list[dict]:
    """What `sudo -n -l` says the author may run, judged against the one rule the intake needs. Its rule lines
    read `(RUNAS[ : GROUP]) [NOPASSWD:] CMD [ARGS], CMD`; the door may restrict its argument (a name pattern)."""
    door, open_, asking = [], [], []
    for x in (line.strip() for line in listing.splitlines()):
        if not x.startswith("("):
            continue
        runas, _, rest = x[1:].partition(")")
        user = runas.split(":")[0].strip()
        if user not in ("ALL", judge):
            continue
        nopass = "NOPASSWD:" in rest
        for c in (c.strip() for c in rest.replace("NOPASSWD:", "").replace("PASSWD:", "").split(",")):
            if not c:
                continue
            if c.split()[0] == str(script) and user == judge:
                (door if nopass else asking).append(x)
            else:
                (open_ if nopass else asking).append(x)
    checks = [
        _check("sudo lets the author run the intake script as the judge, with no password", bool(door),
               door[0] if door else f"add: AUTHOR ALL=({judge}) NOPASSWD: {script} ^[a-z0-9][a-z0-9-]*$"),
        _check("sudo lets the author run nothing else as the judge without a password", not open_,
               "; ".join(sorted(set(open_))) + ": an agent working as the author can act as the judge"
               if open_ else "nothing else without a password"),
    ]
    if asking:
        checks.append(_check("sudo rules that ask for the password", None,
                             "; ".join(sorted(set(asking))) + ": an agent working as the author can use them while "
                             "sudo has the password cached. Make sudo ask every time for this user "
                             "(Defaults:AUTHOR timestamp_timeout=0), or run the agent as a user of its own"))
    return checks


def author_side(name: str, judge: str, home: Path | None = None, script: Path = SCRIPT,
                sudo_list: Callable[[], subprocess.CompletedProcess] | None = None) -> list[dict]:
    checks = []
    try:
        pw = pwd.getpwnam(judge)
    except KeyError:
        return [_check("the judge is a user on this machine", False, f"no user {judge!r}: the owner creates it")]
    checks.append(_check("the judge is another user", pw.pw_uid != os.getuid(),
                         f"{judge} is uid {pw.pw_uid}; you are uid {os.getuid()}"))
    home = Path(home or pw.pw_dir)
    enter, read, write = (os.access(home, m) for m in (os.X_OK, os.R_OK, os.W_OK))
    checks.append(_check("the author cannot enter or list the judge's home", not (enter or read),
                         f"{home}: " + ("you can " + " and ".join(w for w, v in (("enter", enter), ("list", read)) if v)
                                        if enter or read else "closed to you")))
    checks.append(_check("the author cannot write the judge's home", not write, f"{home}"))
    if enter:
        for rel in (f"requests/{name}.yaml", "private", "projects"):
            p = home / rel
            if p.exists() and os.access(p, os.R_OK):
                checks.append(_check(f"the author cannot read {rel}", False, f"{p} is readable to you"))
    checks += _script(script)
    r = (sudo_list or (lambda: _run(["sudo", "-n", "-l"])))()
    if r.returncode != 0:
        checks.append(_check("what sudo lets the author run", None,
                             f"sudo -n -l needs a password here; run `sudo -l` and confirm the only rule naming "
                             f"{judge} is NOPASSWD: {script}"))
    else:
        checks += sudo_rules(r.stdout, judge, script)
    return checks


def _script(script: Path) -> list[dict]:
    if not script.is_file():
        return [_check("the intake script exists", False,
                       f"{script}: the owner writes it (root-owned, mode 755): exec JUDGE_VENV/bin/morphogen intake "
                       "judge \"$1\"")]
    st = script.stat()
    parent = script.parent.stat()
    text = script.read_text(errors="replace")
    loose = st.st_mode & (stat.S_IWGRP | stat.S_IWOTH) or parent.st_mode & (stat.S_IWGRP | stat.S_IWOTH)
    return [
        _check("the intake script is root's and nobody else can change it",
               st.st_uid == 0 and parent.st_uid == 0 and not loose and not os.access(script, os.W_OK)
               and not os.access(script.parent, os.W_OK),
               f"{script}: owner uid {st.st_uid}, mode {oct(st.st_mode & 0o777)}; its directory owner uid "
               f"{parent.st_uid}, mode {oct(parent.st_mode & 0o777)}"),
        _check("the intake script runs only `intake judge`",
               "intake judge" in text and "advance" not in text and "doctor" not in text,
               "it must not reach `intake advance`, which is the owner's"),
    ]


# --- the judge's side

def _mode_closed(p: Path) -> bool:
    return not (p.stat().st_mode & 0o077)


def judge_side(name: str, home: Path | None = None, run: Callable = _run) -> list[dict]:
    from . import intake
    from .request import Request
    home = Path(home or Path.home())
    checks = [
        _check("this runs as the judge, in its own home", home.stat().st_uid == os.getuid(),
               f"{home} is uid {home.stat().st_uid}'s; you are uid {os.getuid()}"),
        _check("the judge's home is closed to everyone else", _mode_closed(home),
               f"{home}: mode {oct(home.stat().st_mode & 0o777)} (want 700)"),
    ]
    try:
        data, repo = intake._request(home, name)
        req = Request.model_validate({**data, "candidate": None})
    except Exception as e:                      # the request is the judge's: say what is wrong with it
        return checks + [_check("the request reads", False, str(e))]
    checks.append(_check("the request reads", True, str(home / "requests" / f"{name}.yaml")))
    base = req.base
    branch = intake._git(repo, "symbolic-ref", "--short", "HEAD", check=False).stdout.strip()
    dirty = intake._git(repo, "status", "--porcelain", check=False).stdout.strip()
    checks.append(_check("the judge's clone is on its base branch and holds commits only",
                         branch == base and not dirty,
                         f"{repo}: on {branch or '(detached)'}, base {base}" + ("; it has changes" if dirty else "")))
    local = req.local
    for cell, c in ((local.cells if local else {}) or {}).items():
        for key in ("private", "search", "selection", "inputs"):
            v = getattr(c, key)
            if not v:
                continue
            p = Path(v)
            if not p.exists():
                checks.append(_check(f"{cell}'s {key} exists", False, f"{p}"))
                continue
            inside = p.resolve().is_relative_to(home.resolve())
            ok = inside or (key == "inputs") or (p.stat().st_uid == os.getuid() and _mode_closed(p))
            checks.append(_check(f"{cell}'s {key} is the judge's alone", ok,
                                 f"{p}: " + ("inside the judge's home" if inside else
                                             f"owner uid {p.stat().st_uid}, mode {oct(p.stat().st_mode & 0o777)}"
                                             + ("; inputs may be shared" if key == "inputs" else ""))))
    if local is None or not local.cells:
        checks.append(_check("the request names the held-out answers", False,
                             "local.cells.CELL.private: without it the scorer has no answers"))
    checks += _install()
    checks += _sandbox(local, run)
    return checks


def _writable_by_others(f: Path) -> bool:
    """Writable by anyone but its owner: by others, or by a group with members besides the owner (a user's own
    private group, as umask 002 leaves files, does not count)."""
    import grp
    st = f.stat()
    if st.st_mode & stat.S_IWOTH:
        return True
    if not st.st_mode & stat.S_IWGRP:
        return False
    try:
        owner = pwd.getpwuid(st.st_uid)
        g = grp.getgrgid(st.st_gid)
    except KeyError:
        return True
    return not (st.st_gid == owner.pw_gid and set(g.gr_mem) <= {owner.pw_name})


def _install() -> list[dict]:
    import morphogen
    pkg = Path(morphogen.__file__).resolve().parent
    files = [pkg, *pkg.glob("*.py")]
    bad = [f for f in files if f.stat().st_uid not in (0, os.getuid()) or _writable_by_others(f)]
    return [_check("Morphogen runs from an install the author cannot change", not bad,
                   f"{pkg}" + (f": {', '.join(str(b) for b in bad[:3])} belong to another user or are writable "
                               "by others" if bad else ""))]


def _sandbox(local, run) -> list[dict]:
    mode = (local.sandbox if local else None) or "auto"
    if mode not in ("podman", "auto"):
        return [_check("the sandbox", None if mode == "docker" else False,
                       f"sandbox {mode}: the doctor checks rootless Podman; set sandbox: podman")]
    r = run(["podman", "info", "--format", "{{.Host.Security.Rootless}}"])
    if r.returncode != 0:
        return [_check("rootless Podman runs for the judge", False, (r.stderr or r.stdout).strip()[-200:]
                       or "podman did not run")]
    out = [_check("rootless Podman runs for the judge", r.stdout.strip() == "true", f"rootless: {r.stdout.strip()}")]
    image = (local.sandbox_image if local else None) or "docker.io/library/python:3.12-slim"
    have = run(["podman", "image", "exists", image]).returncode == 0
    out.append(_check("the sandbox image is in the judge's store", have,
                      image + ("" if have else f": podman pull {image}, as the judge")))
    if "@sha256:" not in image:
        out.append(_check("the sandbox image is pinned by digest", None,
                          f"{image} is a tag; for verdicts you will cite, set sandbox_image to IMAGE@sha256:..."))
    for svc, spec in ((local.services if local else None) or {}).items():
        img = str(spec.get("image", ""))
        ok = bool(img) and run(["podman", "image", "exists", img]).returncode == 0
        out.append(_check(f"service {svc}'s image is in the judge's store", ok, img or "no image named"))
    gw = (local.gateway if local else None) or {}
    if gw.get("container"):
        ok = run(["podman", "container", "exists", str(gw["container"])]).returncode == 0
        out.append(_check("the model gateway runs under the judge", ok, str(gw["container"])))
    return out


def report(checks: list[dict]) -> dict:
    failed = [c["check"] for c in checks if c["ok"] is False]
    unknown = [c["check"] for c in checks if c["ok"] is None]
    return {"ok": not failed, "failed": failed, "check_by_hand": unknown, "checks": checks}
