"""Git, run by the judge in a repository whose author it judges.

The author can write anything in the repository's `.git`: hooks, `.git/config`, `.git/info/attributes`, files named
like refs. Git runs some of it on its own: a `post-checkout` hook on `worktree add`, `core.fsmonitor` on any command
that reads the index, a smudge filter (a command in `.git/config`, picked by an attribute) on every checkout. Any of
those would be the author's code running as the judge, next to the held-out answers. Replace refs, grafts and a
commit-graph file can rewrite what a commit holds or descends from, so they are off too. And a bare name like `main` is
looked up as `.git/main`, `refs/main` and `refs/tags/main` before `refs/heads/main`, so a file or a tag would choose the
commit the judge reads its rules from.

So the judge runs git here with hooks and the file monitor off, never checks a tree out through git (`export` writes
the committed bytes itself: no filter, no attribute, no hook), and names a branch by its full ref (`branch`).
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

HEX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# what the author's .git/config cannot override: a -c on the command line comes last
SAFE = ("-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
        "-c", "core.commitGraph=false", "-c", "protocol.allow=never", "-c", "core.sshCommand=false")


def run(cwd: Path, *args: str, check: bool = False, text: bool = True, input=None) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1",
           "GIT_GRAFT_FILE": "/dev/null"}
    for k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
              "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_EXTERNAL_DIFF"):
        env.pop(k, None)
    return subprocess.run(["git", *SAFE, *args], cwd=cwd, capture_output=True, text=text, check=check, input=input,
                          env=env)


def branch(repo: Path, name: str) -> str | None:
    """The commit at the branch `name` (refs/heads/NAME), or None: never a tag, a file in .git or another ref
    of that name. A full commit id names that commit (git takes a full id before any ref)."""
    if HEX.fullmatch(name):
        r = run(repo, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}")
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() == name else None
    if name.startswith("refs/"):
        return None
    r = run(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}^{{commit}}")
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def _safe_rel(path: bytes) -> Path:
    parts = path.split(b"/")
    for p in parts:
        if p in (b"", b".", b"..") or p.lower() == b".git" or b"\0" in p:
            raise ValueError(f"the commit holds a path the judge does not write: {path!r}")
    return Path(os.fsdecode(path))


def export(repo: Path, sha: str, dest: Path) -> None:
    """Write the tree of `sha` into `dest` as committed: the bytes of each blob, the executable bit and symlinks,
    with no filter, attribute or hook of the repository's applied. Submodules are left as empty folders."""
    ls = run(repo, "ls-tree", "-r", "-z", "--full-tree", sha, text=False)
    if ls.returncode != 0:
        raise ValueError(f"git ls-tree {sha}: {ls.stderr.decode(errors='replace').strip()}")
    entries = []
    for rec in ls.stdout.split(b"\0"):
        if not rec:
            continue
        meta, _, path = rec.partition(b"\t")
        mode, kind, obj = meta.split(b" ")
        entries.append((mode.decode(), kind.decode(), obj.decode(), _safe_rel(path)))
    blobs = [e for e in entries if e[1] == "blob"]
    data = _blobs(repo, [e[2] for e in blobs])
    root = Path(dest).resolve()
    links = []
    for mode, kind, obj, rel in entries:
        target = root / rel
        _real_parents(root, rel)
        if kind == "commit":
            target.mkdir(parents=True, exist_ok=True)
            continue
        if kind != "blob":
            continue
        if mode == "120000":
            links.append((target, data[obj]))      # last, so no file is written through a link
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        _real_parents(root, rel)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0),
                     0o755 if mode == "100755" else 0o644)
        with os.fdopen(fd, "wb") as w:
            w.write(data[obj])
    for target, dest_bytes in links:
        target.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(os.fsdecode(dest_bytes), target)


def _real_parents(root: Path, rel: Path) -> None:
    p = root
    for part in rel.parts[:-1]:
        p = p / part
        if p.is_symlink() or (p.exists() and not p.is_dir()):
            raise ValueError(f"the commit holds a path under a link or a file: {rel}")


def _blobs(repo: Path, shas: list[str]) -> dict[str, bytes]:
    want = list(dict.fromkeys(shas))
    if not want:
        return {}
    r = run(repo, "cat-file", "--batch", text=False, input=("\n".join(want) + "\n").encode())
    if r.returncode != 0:
        raise ValueError(f"git cat-file: {r.stderr.decode(errors='replace').strip()}")
    out, buf, i = {}, r.stdout, 0
    for sha in want:
        nl = buf.index(b"\n", i)
        head = buf[i:nl].split(b" ")
        if len(head) != 3 or head[1] != b"blob":
            raise ValueError(f"git cat-file: {sha} is not a blob")
        size = int(head[2])
        out[sha] = buf[nl + 1:nl + 1 + size]
        i = nl + 1 + size + 1
    return out


__all__ = ["SAFE", "run", "branch", "export"]
