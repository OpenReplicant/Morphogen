"""The first run (docs/start.md): `morphogen init` writes the least that `morphogen maintain` needs into a git repository, each file with
comments that say what it is for, and says what is still missing. It never overwrites a file, so it can be called again to look."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path, PurePosixPath

import yaml

from . import questions as qs, sandbox
from .project import FILE, LOCAL, Project, _glob_re, local_config, parse_change

ENGINE_DOCS = {"podman": "https://podman.io/docs/installation", "docker": "https://docs.docker.com/engine/install/"}
DOC = "https://github.com/OpenReplicant/Morphogen/blob/main/docs/start.md"
IGNORED = (LOCAL, ".morphogen/")
IMAGE = "docker.io/library/python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e"

ENTITY = """\
apiVersion: backstage.io/v1alpha1
kind: Component
metadata:
  name: {part}
spec:
  type: library
  lifecycle: experimental
  owner: user:default/me        # who decides about it
  morphogen:
    # The only thing a change to this part may touch: a file, a pattern (prompts/*.md), or one setting (settings.yaml:model.temperature).
    change: {change}
    # What it should reach, which the author is told. A trial that does not say its own `measure` and `better` takes these.
    # goal: {{measure: "seconds to an answer, the median of a day", better: lower, target: 2}}
"""

CATALOG = """\
# The map: the parts of this system, as Backstage entities (https://backstage.io/docs/features/software-catalog/descriptor-format).
# One part is enough to begin. Morphogen changes nothing that is not named here.
""" + ENTITY

TRIAL = """\
# How a change to `{part}` is judged. Every change that is tried runs through this, and nobody who proposes a change can alter it.
measure: {measure}      # what the numbers are, in words
better: lower                  # or higher
# The command. Morphogen adds `now`, or the patch to try.
run: python3 questions/trials/{part}.py
rounds: 5                      # each round measures what is there now twice, and each change once
timeout_s: 600                 # for one such measurement
cost_hours: 0.1                # a guess; it only orders the questions
# What must not get worse while the measure gets better. Take it out here if the script prints no "keeps".
keeps: {{measure: share of cases with the same output as now, better: higher, at_most_loss: 0}}
"""

SCRIPT = '''\
"""How `{part}` is measured. Morphogen calls it in the top folder of the repository:

    python3 questions/trials/{part}.py now              # what is committed
    python3 questions/trials/{part}.py some.patch       # the same, with a change put in

The last line it prints is JSON, a number for each case, always for the same cases:

    {{"cases": {{"a": 0.8, "b": 1.1}}, "keeps": {{"a": 1, "b": 1}}}}

This one takes the seconds of a command, and "keeps" is 1 where the output is the same as without the change. Measure what you like instead,
such as right answers: only that last line counts, and any language will do. All that RUN starts is in the seconds: a program that has to be built first
is built by BUILD, and the start of a container can be most of the time.

In the sandbox (`sandbox` in morphogen.local.yaml) it is given the committed files and no .git, and MORPHOGEN_WITH names the folder where the change
is put in already. There each of the two copies is run by a user of its own, who can write to that copy and to /tmp, but not read the other one or what
this script was given, nor write its answer. With `sandbox: none` the changed code runs on this machine, with your rights.
"""

import json
import os
import pathlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

RUN = {run}          # the command for one case; {{case}} is the case's file
CASES = {cases}      # the case files, five at least; "" when the command needs none
BUILD = ""          # a command to run first in each of the two folders, such as "make"; it is not timed


def copy(user, patch=None):
    """What is committed, in a folder of its own: what git does not hold is not there. In the sandbox it is given to `user`."""
    folder = tempfile.TemporaryDirectory()
    if "MORPHOGEN_SANDBOX" in os.environ:
        shutil.copytree(os.environ["MORPHOGEN_WITH"] if patch else ".", folder.name, symlinks=True, dirs_exist_ok=True)
        if os.getuid() == 0:
            subprocess.run(["chown", "-R", f"{{user}}:{{user}}", folder.name], check=True)
    else:
        subprocess.run(["git", "clone", "-q", "--shared", ".", folder.name], check=True)
        if patch:
            subprocess.run(["git", "apply", str(pathlib.Path(patch).resolve())], cwd=folder.name, check=True)
    if BUILD:
        r = shell(BUILD, folder.name)
        if r.returncode:
            sys.exit(f"{{BUILD}}: exit {{r.returncode}}: {{(r.stdout + r.stderr).decode(errors='replace')[-300:]}}")
    return folder


def shell(command, folder):
    """Runs a command in the folder, as the user that the folder belongs to."""
    owner = os.stat(folder).st_uid
    other = {{"user": owner, "group": owner, "extra_groups": []}} if owner != os.getuid() else {{}}
    return subprocess.run(command, shell=True, cwd=folder, capture_output=True, stdin=subprocess.DEVNULL, **other)


def run(folder, case):
    began = time.perf_counter()
    r = shell(RUN.replace("{{case}}", shlex.quote(case)), folder)
    if r.returncode:
        sys.exit(f"{{case or RUN}}: exit {{r.returncode}}: {{r.stderr.decode(errors='replace')[-300:]}}")
    return time.perf_counter() - began, r.stdout


def main(what):
    if not RUN:
        sys.exit("say in questions/trials/{part}.py how one case is run (RUN, CASES)")
    with copy(65533) as before, copy(65534, None if what == "now" else what) as after:
        cases = sorted(str(f.relative_to(before)) for f in pathlib.Path(before).glob(CASES)) if CASES else [""]
        if not cases:
            sys.exit(f"no committed file matches {{CASES}}")
        seconds, same = {{}}, {{}}
        for case in cases:
            _, expected = run(before, case)
            seconds[case or "all"], got = run(after, case)
            same[case or "all"] = int(got == expected)
    print(json.dumps({{"cases": seconds, "keeps": same}}))


if len(sys.argv) != 2:
    sys.exit(__doc__)
main(sys.argv[1])
'''

SETTINGS = """\
maintain:
  # Who has the ideas: `claude` is Claude Code (2.1.248 or later), on your subscription; it is sent the files of this repository. Or a command of
  # yours. Left out: nobody is asked.
  author: claude
  # How it works. `coding-harness`: it finds its own way, and may build, run and measure in the sandbox below. `constrained-harness`: for a small
  # model (`author: model`, with `author_url`), which is asked one narrow question at a time: docs/start.md.
  author_way: coding-harness
  author_model: sonnet
  # author_usd: 3      # what one idea may cost at list price, as Claude Code counts it (harness only)
  # ideas: 1           # changes to try for a question
  # Who is asked when the author is stuck: the settings of a second author, such as {{author: claude, author_model: opus}}. docs/start.md
  # escalate:
  author_every_h: 24   # for a goal that is missed it is not asked again sooner (0: at each step); a question of yours does not wait
  # Folders and files of this repository that the author is not given: here the cases, so that no change is made to fit them. Add whatever else would
  # give the answers away, or is not for its eyes. It has to be here beside an author, and each has to exist; [] hides nothing.
  hide: {hide}
  # Where a trial runs. It runs each change before you have seen it. In a container of `podman` or `docker` that reaches the committed files and
  # nothing else of yours, and no network. `none` runs it on this machine with all your rights; take out `author_way` then.
  sandbox: {engine}
  # What the trial needs has to be in the image: python3 for its script, and what runs your program. It is fetched when it is not there.
  sandbox_image: {image}
  # Left out, these hold: sandbox_network: none, sandbox_memory: 2g, sandbox_processes: 256
  # Whether a change that you merged helps in use, by a command that measures it there; `morphogen/maintain.py` says what it has to print. Left out,
  # nobody looks.
  # live: sh scripts/live.sh
"""

LOCAL_FILE = """\
# Your settings for Morphogen on this machine. Never committed (.gitignore), so no change can alter them.
""" + SETTINGS


class StartError(ValueError):
    pass


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True).stdout.strip()


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:50].strip("-")


def _flow(x) -> str:
    """A value on one line of YAML."""
    return yaml.safe_dump(x, default_flow_style=True, width=10**6).removesuffix("\n...\n").strip()


def init(root: Path, change: str | None = None, run: str | None = None, cases: str | None = None, part: str | None = None) -> str:
    root = Path(root)
    lines, mapped = [], (root / FILE).exists()
    project = Project.load(root)
    mine = [n for n in (project.doc.cells if project else {}) if project.changes[n]]
    trials = [f.stem for f in sorted((root / "questions/trials").glob("*.yaml"))]
    if change:
        entry = parse_change(change)
        files = [f for f in _git(root, "ls-files").splitlines() if _glob_re(entry["path"]).match(f)]
        if not files:
            raise StartError(f"{change}: no file that git holds; commit it first" if (root / entry["path"]).exists() else
                             f"{change}: no such file here (from {root})")
        part = _slug(part or PurePosixPath(entry["path"].rstrip("/*")).stem) or _slug(root.resolve().name) or "part"
        found = _git(root, "ls-files", "--", f":(glob){cases}").splitlines() if cases else []
        if cases and not found:
            raise StartError(f"--cases {cases}: git holds no such file")
        if cases and run and "{case}" not in run:
            raise StartError("--run says where the case goes: --run 'my-command {case}'")
        if run and "{case}" in run and not cases:
            raise StartError("--run has a {case}: say which files are the cases, as in --cases 'cases/*.txt'")
        say = {"part": part, "change": _flow(change)}
        if not mapped:
            lines.append(_write(root / FILE, CATALOG.format(**say), root, f"the map: one part, `{part}`, and what may change in it"))
        elif part not in {n.rsplit("/", 1)[-1] for n in mine}:
            lines.append(f"kept   {FILE}: it is yours. Add this to it (or `morphogen:` to the entity that is this part):\n\n---\n{ENTITY.format(**say)}")
        lines.append(_write(root / f"questions/trials/{part}.yaml", TRIAL.format(
            part=part, measure=_flow("seconds for a case" if cases else "seconds")), root, "how a change is judged"))
        lines.append(_write(root / f"questions/trials/{part}.py", SCRIPT.format(
            part=part, run=json.dumps(run or ""), cases=json.dumps(cases or "")), root, "the trial: a number for each case"))
        # a folder of cases as a whole, unless it is the top one or holds what may change: then each case
        shared = {f: PurePosixPath(f).parent for f in found}
        shared = {f for f, d in shared.items() if str(d) == "." or any(PurePosixPath(x).is_relative_to(d) for x in files)}
        settings = {"hide": _flow(sorted({f if f in shared else str(PurePosixPath(f).parent) for f in found}))}
        # the one that is there; without either Podman, which is then asked for: that nothing protects them is for the operator to say
        settings |= {"engine": next((e for e in sandbox.ENGINES if sandbox.available(e)), "podman"), "image": IMAGE}
        base = _base(root)
        extra = "" if base == "main" else f"  base: {_flow(base)}   # the branch that changes are for\n"
        if (root / LOCAL).exists() and "maintain" not in (yaml.safe_load((root / LOCAL).read_text()) or {}):
            lines.append(f"kept   {LOCAL}: it is yours. Add this to it:\n\n{SETTINGS.format(**settings)}{extra}")
        else:
            lines.append(_write(root / LOCAL, LOCAL_FILE.format(**settings) + extra, root, "your settings, on this machine only"))
        if new := [x for x in IGNORED if subprocess.run(["git", "check-ignore", "-q", x], cwd=root).returncode]:
            f = root / ".gitignore"
            old = f.read_text() if f.exists() else ""
            f.write_text(old + ("\n" if old and not old.endswith("\n") else "") + "\n".join(new) + "\n")
            lines.append(f"added  to .gitignore: {', '.join(new)}")
        if 1 < len(found) < qs.FEWEST:
            lines.append(f"note   only {len(found)} cases: with fewer than {qs.FEWEST} no change can be shown to be better")
    elif not mine or not trials:
        raise StartError("say which file it may change, how one case is run, and which files are the cases:\n"
                         "    morphogen init count.py --run 'python3 count.py {case}' --cases 'cases/*.txt'\n"
                         f"Without --run it writes a trial for you to fill in. The whole way: {DOC}")
    return "\n".join(lines + ["", *_next(root, part or trials[0])]).strip()


def _write(f: Path, text: str, root: Path, what: str) -> str:
    rel = f.relative_to(root)
    if f.exists():
        return f"kept   {rel}: it was there"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)
    return f"wrote  {rel}: {what}"


def _base(root: Path) -> str:
    """The branch that pull requests are for: the remote's default, else main, else the one checked out."""
    return (_git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/")
            or ("main" if _git(root, "branch", "--list", "main") else _git(root, "branch", "--show-current")) or "main")


def missing(root: Path) -> list[str]:
    """What `morphogen maintain` cannot do without, and what puts it right."""
    out = []
    if not _git(root, "remote", "get-url", "origin"):
        out.append("a remote named origin, on GitHub, where the pull requests go: gh repo create --private --source . --push")
    if not shutil.which("gh"):
        out.append("gh, which opens the pull requests: https://cli.github.com, then gh auth login")
    return out


def _next(root: Path, part: str) -> list[str]:
    """What is still to do, in order."""
    need = missing(root)
    if shutil.which("gh") and subprocess.run(["gh", "auth", "status"], capture_output=True).returncode:
        need.append("an account for gh: gh auth login")
    for k in ("user.name", "user.email"):
        if not _git(root, "config", k):
            need.append(f"who you are, for git: git config --global {k} ...")
    c = local_config(root).get("maintain") or {}
    author = shlex.split(c.get("author") or "")
    if not author:
        need.append(f"who has the ideas: `author` under `maintain:` in {LOCAL}")
    for a in (c, c.get("escalate") or {}):
        if a.get("author") == "model" and a.get("author_key") and not os.environ.get(a["author_key"]):
            need.append(f"the model's key, in the variable {a['author_key']}, where `morphogen maintain` runs")
    if author and author != ["model"] and not shutil.which(author[0]):
        need.append(f"the author: there is no program {author[0]} here ({LOCAL}, `author`)")
    if not c.get("trials"):
        if not (engine := c.get("sandbox")):
            need.append(f"where a trial runs: `sandbox` under `maintain:` in {LOCAL}: podman or docker, with a sandbox_image, or none, with all your rights")
        elif engine == "none" and c.get("author_way") == "coding-harness":
            need.append(f"with `sandbox: none`, take out `author_way` in {LOCAL}: a coding harness runs what it tries, which needs a sandbox")
        elif why := sandbox.misplaced(engine):
            need.append(why)
        elif engine in sandbox.ENGINES and not sandbox.available(engine):
            need.append(f"{engine}, which runs the trials apart from your machine: {ENGINE_DOCS[engine]}. Or say `sandbox: none` in {LOCAL}, and take out `author_way`: a change that "
                        "you have not seen then runs with all your rights")
    project = Project.load(root)
    if not project or not project.changes.get(project.resolve(part)):
        need.append(f"a part named {part}, with what may change in it, in {FILE}")
    script, base = f"questions/trials/{part}.py", c.get("base", "main")
    if (root / script).exists() and '\nRUN = "" ' in (root / script).read_text():
        need.append(f"how one case is run: RUN and CASES in {script}")
    asked = qs.Questions(root).names()
    new = [f for f in (FILE, ".gitignore", "questions") if (root / f).exists() and _git(root, "status", "--porcelain", "--", f)]
    steps = [f"git add {' '.join(new)} && git commit -m 'Morphogen: a map and a trial'"] if new else []
    steps.append(f"morphogen questions try . {part}      # does the trial work, on what is there now")
    if not asked:
        steps.append(f'morphogen ask "How can {part} be faster?"')
    if not asked or new or _git(root, "diff", "--name-only", f"origin/{base}", "--", FILE, "questions"):
        steps.append(f"{'' if asked else 'git add questions && git commit -m ' + repr('A question') + ' && '}git push origin {base}"
                     "      # maintain reads what is on origin")
    steps.append("morphogen maintain")
    return ([*("Missing:", *(f"  - {x}" for x in need)), ""] if need else []) + ["Next:"] + [f"  {i}. {x}" for i, x in enumerate(steps, 1)]


def ask(root: Path, text: str, because: str | None, kind: str, of: str | None = None, explore: list[str] | None = None) -> str:
    q = qs.Questions(root)
    name = qs.ask_person(q, text, because, kind, of=of, explore=explore)
    if not name:
        return "asked before; `morphogen questions next .` lists what is open"
    base = (local_config(root).get("maintain") or {}).get("base", "main")
    return (f"wrote  questions/{name}.yaml\n\nNext:\n  1. git add questions && git commit -m 'A question' && git push origin {base}"
            "      # maintain reads what is on origin\n  2. morphogen maintain")
