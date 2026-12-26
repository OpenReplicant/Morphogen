"""Improve a system one measured change at a time. Start with `morphogen init` (docs/start.md).

    morphogen init FILE --run CMD --cases GLOB     # what `maintain` needs, written into this repository; again: what is missing
    morphogen ask "WHY IS IT SLOW?"                # a question of yours
    morphogen maintain                             # from a question to a pull request
    morphogen questions next|show|check|... ROOT   # the questions, one step at a time (morphogen/questions.py)
    morphogen research day ROOT                    # new papers, their claims, and tests of them here (morphogen/hopper.py)
    morphogen distill next ROOT NAME               # one decision of a skill, handed to something cheaper step by step (morphogen/distill.py)
    morphogen options [PART]                       # what could fill each part, and its ranges; `options find PART` looks for more
    morphogen security [check|compare|ask]         # what is unsafe: the Rule of Two on the map, and what scanners found (docs/security.md)
    morphogen status
    morphogen structure check|scope|render|kpis FILE [CELL] [--observed FILE]
    morphogen measure TARGET [--ref main]
    morphogen judge TARGET CANDIDATE [--base main]
    morphogen request FILE          # one document: what to judge, and the operator's local settings
    morphogen pr --base B --head H --sandbox docker --out FILE   # a pull request, as the GitHub judge runs it
    morphogen tune TARGET [--optimizer NAME] [--steps N] [--trials N]
    morphogen improve TARGET [--optimizer NAME] | --events FILE [--rules FILE] [--router CMD] [--dry-run]
    morphogen optimizers
    morphogen evidence [--verify] [--limit N] [--by judge]
    morphogen site init [ROOT] [--repo OWNER/NAME] [--system system:default/NAME]   # a starter research site config
    morphogen site build --config FILE --out DIR [--base /prefix]                  # the static research site

TARGET is `cell:NAME` for a cell with a `run` in the catalog (`spec.morphogen.run` on its entity) (or the cell's name, or its `dir`).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import judge as judge_mod
from . import parts, quotes
from .documents import DocumentError, load_config
from .evidence import Evidence
from .files import version
from .optimize import CATALOG, catalog, make, prior_from_evidence, tune
from .render import mermaid
from .project import ProjectError
from .structure import Structure, StructureError, compare


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, default=str))


def _root() -> Path:
    return judge_mod.repo_root(Path.cwd())


def _target(root: Path, cfg: dict, target: str) -> tuple[str, str | None]:
    """A target is passed through: the judge resolves cell:NAME, a cell's name or its dir on the base."""
    return target, None


def _union(intended: Structure, observed: Structure) -> Structure:
    """Both layers in one structure, so the overlay can mark what each lacks."""
    data = intended.doc.model_dump(exclude_none=True)
    for cid, cell in observed.doc.model_dump(exclude_none=True).get("cells", {}).items():
        mine = data.setdefault("cells", {}).setdefault(cid, {})
        for k, v in cell.items():
            mine[k] = sorted(set(mine.get(k, [])) | set(v)) if isinstance(v, list) else mine.get(k, v)
    for iid, spec in observed.doc.model_dump(exclude_none=True).get("interfaces", {}).items():
        data.setdefault("interfaces", {}).setdefault(iid, spec)
    return Structure.from_dict(data, f"{intended.source} + {observed.source}")


def cmd_status(a) -> int:
    from .status import status
    start = Path.cwd()
    try:
        root = _root()
    except judge_mod.JudgeError:
        _print(status(start))
        return 0
    _print(status(root, load_config(root), Evidence.for_project(root)))
    return 0


def cmd_structure(a) -> int:
    s = Structure.load(a.file)
    if a.action == "check":
        quoted = quotes.check(a.file)
        findings = s.check() + quoted.pop("findings")
        quoted["questions"] = parts.ordered(quoted["questions"])
        _print({"findings": [f.__dict__ for f in findings], "parts": parts.check(a.file)["parts"], "coverage": s.coverage(), **quoted,
                "sources": s.origins})
        return 1 if any(f.severity == "error" for f in findings) else 0
    if a.action == "kpis":
        _print(parts.kpis(a.file))
        return 0
    if a.action == "scope":
        if not a.cell:
            raise KeyError("scope needs a cell")
        cells = sorted(s.scope(a.cell))
        _print({"cell": a.cell, "scope": cells, "touched": s.touched(cells), "boundary": s.boundary(cells),
                "tests": s.tests_for_cell(a.cell), "neighbours": s.neighbours(a.cell)})
        return 0
    if a.observed:
        o = Structure.load(a.observed)
        sys.stdout.write(mermaid(_union(s, o), compare(s, o)))
    else:
        sys.stdout.write(mermaid(s))
    return 0


def cmd_measure(a) -> int:
    root = _root()
    cfg = load_config(root)
    target, _ = _target(root, cfg, a.target)
    _print(judge_mod.measure(root, cfg, target, a.ref, Evidence.for_project(root)))
    return 0


def cmd_judge(a) -> int:
    root = _root()
    cfg = load_config(root)
    target, cell = _target(root, cfg, a.target)
    r = judge_mod.judge(root, cfg, target, a.base, a.candidate, Evidence.for_project(root), cell=cell)
    _print(r)
    return 0 if r["verdict"] == "pass" else 1


def cmd_change(a) -> int:
    root = _root()
    r = judge_mod.judge_change(root, load_config(root), a.base, a.candidate, Evidence.for_project(root))
    _print(r)
    return 0 if r["verdict"] == "pass" else 1


def cmd_request(a) -> int:
    from .request import run as run_request
    r = run_request(Path(a.file))
    _print(r)
    return 0 if r.get("verdict", "pass") == "pass" else 1


def cmd_pr(a) -> int:
    from .pullrequest import main as pr_main
    return pr_main(a)


def cmd_intake(a) -> int:
    from . import intake
    if a.action == "doctor":
        from . import doctor
        if a.side == "judge":
            checks = doctor.judge_side(a.name, Path(a.home) if a.home else None)
        else:
            if not a.judge:
                raise SystemExit("morphogen intake doctor NAME --judge USER (or --side judge, as the judge)")
            checks = doctor.author_side(a.name, a.judge, Path(a.home) if a.home else None,
                                        Path(a.script) if a.script else doctor.SCRIPT)
        r = doctor.report(checks)
        _print(r)
        return 0 if r["ok"] else 1
    home = Path(a.home) if a.home else Path.home()
    if a.action == "advance":
        _print(intake.advance(home, a.name, sys.stdin.buffer))
        return 0
    r = intake.judge(home, a.name, sys.stdin.buffer)
    _print(r)
    return 0 if r.get("verdict", "pass") == "pass" else 1


def cmd_tune(a) -> int:
    root = _root()
    cfg = load_config(root)
    (target, cell), ev = _target(root, cfg, a.target), Evidence.for_project(root)
    options = {"trials": a.trials, "seed": a.seed, "steps": a.steps}
    if a.optimizer == "selector":
        options["prior"] = prior_from_evidence(ev, target)
    opt = make(a.optimizer, **options)
    r = tune(root, cfg, target, opt, ev, base=a.base, rounds=a.rounds, max_trials=a.trials, cell=cell,
             prior=options.get("prior"))
    _print(r)
    return 0 if r.get("verdict") == "pass" else 1


def cmd_improve(a) -> int:
    from . import improve as im
    root = _root()
    cfg, ev = load_config(root), Evidence.for_project(root)
    proposals = Path(a.proposals) if a.proposals else None
    if a.events:
        if a.target:
            print("morphogen: give a target or --events, not both", file=sys.stderr)
            return 2
        r = im.from_events(root, cfg, Path(a.events), ev, rules=Path(a.rules) if a.rules else None,
                           router=a.router, base=a.base, trials=a.trials, rounds=a.rounds,
                           min_confidence=a.min_confidence, min_severity=a.min_severity, dry_run=a.dry_run,
                           proposals=proposals, diagnoses_out=Path(a.diagnoses) if a.diagnoses else None,
                           worker_command=a.worker, archive=a.archive, seed=a.seed)
        _print(r)
        return 0
    if not a.target:
        print("morphogen: improve needs a target (cell:NAME) or --events FILE", file=sys.stderr)
        return 2
    if a.dry_run:
        _print(im.plan(root, cfg, a.target, a.base, a.optimizer))
        return 0
    r = im.improve(root, cfg, a.target, ev, base=a.base, optimizer=a.optimizer, trials=a.trials, rounds=a.rounds,
                   proposals=proposals, worker_command=a.worker, archive=a.archive, seed=a.seed)
    _print(r)
    return 0 if r.get("verdict") == "pass" else 1


def cmd_init(a) -> int:
    from . import start
    print(start.init(_root(), a.change, a.run, a.cases, a.part))
    return 0


def cmd_ask(a) -> int:
    from . import start
    print(start.ask(_root(), a.question, a.because, a.kind))
    return 0


def cmd_questions(a) -> int:
    from . import questions
    if a.args[:1] in ([], ["-h"], ["--help"]):
        print(questions.__doc__.split("\n\n")[1].replace("python -I -m morphogen.questions", "morphogen questions")
              + "\n\nROOT is the folder of the system, `.` for this one.")
        return 0 if a.args else 2
    return questions.main(a.args)


def cmd_research(a) -> int:
    from . import research
    return research.main(a.args or ["--help"])


def cmd_distill(a) -> int:
    from . import distill
    return distill.main(a.args or ["--help"])


def cmd_options(a) -> int:
    from . import options
    return options.main(a.args, _root())


def cmd_security(a) -> int:
    from . import security
    return security.main(a.args, _root())


def cmd_maintain(a) -> int:
    from . import maintain, start
    if need := start.missing(_root()):
        print("morphogen: maintain needs\n" + "\n".join(f"  - {x}" for x in need), file=sys.stderr)
        return 2
    return maintain.loop(_root(), a.every, lambda s: print(s, flush=True))


def cmd_optimizers(a) -> int:
    _print(catalog())
    return 0


def cmd_evidence(a) -> int:
    ev = Evidence.for_project(_root())
    if a.export:
        _print({"exported": ev.export(Path(a.export)), "to": a.export, "head": ev.head()})
        return 0
    if a.head:
        _print(ev.head())
        return 0
    if a.verify or a.against:
        r = ev.report(a.against)
        _print(r)
        return 0 if ev.intact(r) else 1
    _print(ev.query(by=a.by, limit=a.limit))
    return 0


def cmd_site(a) -> int:
    from . import site
    try:
        if a.action == "init":
            _print(site.init(a.root, repo=a.repo, system=a.system, title=a.title, owner=a.owner, config=a.config_name,
                             content=a.content, force=a.force))
        else:
            if not a.config or not a.out:
                print("morphogen: site build needs --config and --out", file=sys.stderr)
                return 2
            print(f"Built {site.build(a.config, a.out, a.base or '', install=a.install)}")
    except site.SiteError as e:
        print(f"morphogen: {e}", file=sys.stderr)
        return 2
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="morphogen", description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", action="version", version=version())
    sub = ap.add_subparsers(dest="command", required=True, metavar="COMMAND")

    ini = sub.add_parser("init", help="start here: write the least that maintain needs, with comments, and say what is missing; overwrites nothing")
    ini.add_argument("change", nargs="?", metavar="FILE", help="what a change may touch: a file, a pattern, or a setting (settings.yaml:model.temperature)")
    ini.add_argument("--run", metavar="CMD", help="the command to time, with {case} where the case's file goes; left out: a trial for you to fill in")
    ini.add_argument("--cases", metavar="GLOB", help="the case files, five at least, as 'cases/*.txt'")
    ini.add_argument("--part", metavar="NAME", help="what the map calls it (default: the file's name)")
    ini.set_defaults(fn=cmd_init)

    ak = sub.add_parser("ask", help="ask a question of your own, for maintain to carry on")
    ak.add_argument("question")
    ak.add_argument("--because", metavar="TEXT", help="what you saw")
    ak.add_argument("--kind", choices=["fix", "explain", "improve"], default="improve", help="what is broken goes first (default: improve)")
    ak.set_defaults(fn=cmd_ask)

    qu = sub.add_parser("questions", add_help=False, help="the questions, one step at a time: next, show, propose, register, run, answer, scores, check")
    qu.add_argument("args", nargs=argparse.REMAINDER)
    qu.set_defaults(fn=cmd_questions)
    rs = sub.add_parser("research", add_help=False, help="papers: `day ROOT` watches arXiv, reads a few, checks their claims and writes tests; "
                        "and its single steps (morphogen/research.py)")
    rs.set_defaults(fn=cmd_research)

    di = sub.add_parser("distill", add_help=False, help="hands one decision of a skill to something cheaper: `next` says the step, and what it needs")
    di.set_defaults(fn=cmd_distill)

    opt = sub.add_parser("options", add_help=False, help="what could fill each part or role, and its ranges; `find PART` searches public catalogs "
                         "for more (docs/options.md)")
    opt.set_defaults(fn=cmd_options)

    sec = sub.add_parser("security", add_help=False, help="what is unsafe: the Rule of Two on the map, and what scanners found; `compare` two reports; "
                         "`ask` a question for each finding (docs/security.md)")
    sec.set_defaults(fn=cmd_security)

    sa = sub.add_parser("status", help="where the project stands: sources, cells on the trunk, what is missing, the next step")
    sa.set_defaults(fn=cmd_status)

    st = sub.add_parser("structure", help="check, scope or render a system structure; kpis: the KPI file out of its goals")
    st.add_argument("action", choices=["check", "scope", "render", "kpis"])
    st.add_argument("file")
    st.add_argument("cell", nargs="?", help="for scope: the cell whose scope to report")
    st.add_argument("--observed", help="for render: an observed structure to overlay")
    st.set_defaults(fn=cmd_structure)

    me = sub.add_parser("measure", help="measure a target at a commit")
    me.add_argument("target")
    me.add_argument("--ref", default="main")
    me.set_defaults(fn=cmd_measure)

    ju = sub.add_parser("judge", help="score a candidate commit against a base, by the base's rules")
    ju.add_argument("target")
    ju.add_argument("candidate")
    ju.add_argument("--base", default="main")
    ju.set_defaults(fn=cmd_judge)

    ch = sub.add_parser("change", help="judge a change that claims no improvement: the cells its files belong "
                        "to, default deny, and the tests of every interface those cells touch, by the base's rules")
    ch.add_argument("candidate")
    ch.add_argument("--base", default="main")
    ch.set_defaults(fn=cmd_change)

    rq = sub.add_parser("request", help="do what a request file asks (judge, change, probe or measure): the rules "
                        "from the base commit, the local settings from the request; the verdict records its digest")
    rq.add_argument("file", help="a request/v1 document, outside the repository")
    rq.set_defaults(fn=cmd_request)

    pr = sub.add_parser("pr", help="judge a pull request without a person at the keyboard (the GitHub judge): "
                        "not judged, refused, or a request to the judge; the verdict document always written to --out")
    pr.add_argument("--base", required=True, help="the base: where the rules come from")
    pr.add_argument("--head", required=True, help="the pull request's head commit")
    pr.add_argument("--sandbox", required=True, choices=["podman", "docker", "none"],
                    help="where candidates run; none only with --unsandboxed")
    pr.add_argument("--local", help="the operator's morphogen.local.yaml, outside the repository (held-out answers, "
                    "inputs, env, services); relative paths in it are read from its directory")
    pr.add_argument("--target", help="what to judge (cell:NAME); else a `morphogen-target:` line in --body-env, "
                    "else the change is judged as one that claims no improvement")
    pr.add_argument("--body-env", help="an environment variable holding the pull request's description")
    pr.add_argument("--protect", action="append", help="a glob no pull request may change (repeatable)")
    pr.add_argument("--label", action="append", help="KEY=VALUE recorded with the verdict, never deciding it")
    pr.add_argument("--pull", action="store_true", help="pull the sandbox image before any run")
    pr.add_argument("--unsandboxed", action="store_true", help="allow --sandbox none (tests and local trials only)")
    pr.add_argument("--out", required=True, help="where to write the pr-verdict/v1 document")
    pr.set_defaults(fn=cmd_pr)

    it = sub.add_parser("intake", help="the judge held by another user: judge the candidate bundled on standard "
                        "input by a request that user keeps, or (the owner's) advance its base")
    it.add_argument("action", choices=["judge", "advance", "doctor"],
                    help="doctor: check the setup from this side (--side author, the default, or judge)")
    it.add_argument("name", help="the request's name: HOME/requests/NAME.yaml on the judge's side")
    it.add_argument("--home", help="the judge's home (default: the home of the user running this)")
    it.add_argument("--side", choices=["author", "judge"], default="author", help="doctor: which side this runs as")
    it.add_argument("--judge", help="doctor, as the author: the judge's user name")
    it.add_argument("--script", help="doctor, as the author: the intake script (default /usr/local/bin/morphogen-intake)")
    it.set_defaults(fn=cmd_intake)

    tu = sub.add_parser("tune", help="search a cell's bounded settings; judge the best")
    tu.add_argument("target")
    tu.add_argument("--optimizer", choices=sorted(CATALOG), default="selector",
                    help="from the catalog (morphogen optimizers); default: selector, which chooses among the others")
    tu.add_argument("--steps", type=int, default=5, help="grid: values per numeric range")
    tu.add_argument("--trials", type=int, default=20, help="most proposals to try")
    tu.add_argument("--seed", type=int, default=None, help="random: the seed")
    tu.add_argument("--rounds", type=int, default=2, help="probe rounds per proposal")
    tu.add_argument("--base", default="main")
    tu.set_defaults(fn=cmd_tune)

    im = sub.add_parser("improve", help="the improve loop on a cell: only the optimizers the cell approves "
                        "(`optimizers:`, from the base), probes on its `search` set, one verdict on the best, a "
                        "proposal file; or, with --events, for each signature a router maps to a cell")
    im.add_argument("target", nargs="?", help="cell:NAME")
    im.add_argument("--optimizer", help="one of the cell's approved optimizers (default: the only one, or the "
                    "selector over them)")
    im.add_argument("--worker", help="the worker approach's command (edits files in its working directory; the task "
                    "on stdin and in $MORPHOGEN_TASK); default: claude -p --model sonnet with file tools only")
    im.add_argument("--archive", action="store_true", help="the worker approach: start each attempt from an earlier "
                    "version (the better, and the less tried, the likelier), spend all of --trials, and send the best "
                    "to the judge; default: every attempt from the base, stopping at the first gain")
    im.add_argument("--seed", type=int, default=None, help="with --archive: the seed of the choice of versions "
                    "(default: drawn, and written in the proposal)")
    im.add_argument("--events", help="an event.v1 JSON Lines file a component writes (the live trigger)")
    im.add_argument("--rules", help="with --events: the rules router (YAML: rules: [{match, cell, approach}])")
    im.add_argument("--router", help="with --events: a command that reads events on stdin and writes "
                    "diagnosis.v1 lines; gets what the rules leave unrouted")
    im.add_argument("--min-confidence", type=float, default=0.5)
    im.add_argument("--min-severity", choices=["info", "warn", "error"], default="warn")
    im.add_argument("--diagnoses", help="with --events: write the router's diagnoses here (JSON Lines)")
    im.add_argument("--proposals", help="where proposal files go (default: beside the evidence log)")
    im.add_argument("--dry-run", action="store_true", help="decide what would run, run nothing")
    im.add_argument("--trials", type=int, default=20)
    im.add_argument("--rounds", type=int, default=2)
    im.add_argument("--base", default="main")
    im.set_defaults(fn=cmd_improve)

    ma = sub.add_parser("maintain", help="carry the system's questions on, one at a time, from a missed target to a pull request; "
                        "settings: `maintain:` in morphogen.local.yaml")
    ma.add_argument("--every", type=float, default=None, metavar="MINUTES", help="go on by itself, a step each so many minutes (default: one step)")
    ma.set_defaults(fn=cmd_maintain)

    op = sub.add_parser("optimizers", help="list the optimizer catalog")
    op.set_defaults(fn=cmd_optimizers)

    ev = sub.add_parser("evidence", help="read or verify the evidence log")
    ev.add_argument("--verify", action="store_true", help="check the chain, the JSON Lines file and any anchors")
    ev.add_argument("--against", action="append", metavar="ANCHOR",
                    help="SEQ:HASH, or a JSON Lines copy of the log, kept where the log's writer cannot rewrite it")
    ev.add_argument("--head", action="store_true", help="the latest record's seq and hash: the anchor to keep")
    ev.add_argument("--export", metavar="FILE", help="write the whole log as JSON Lines in seq order")
    ev.add_argument("--limit", type=int, default=20)
    ev.add_argument("--by")
    ev.set_defaults(fn=cmd_evidence)


    si = sub.add_parser("site", help="the research site: init writes a starter config and content folder into a "
                        "research project; build makes the static site from a config (site/README.md)")
    si.add_argument("action", choices=["init", "build"])
    si.add_argument("root", nargs="?", default=".", help="for init: the research project (catalog-info.yaml, "
                    "claims/, research/); default: here")
    si.add_argument("--config", help="for build: the site's config file")
    si.add_argument("--out", help="for build: the folder to write the HTML into")
    si.add_argument("--base", help="for build: the path the site is served under, e.g. /research (default: "
                    "relative links, which work under any path)")
    si.add_argument("--install", action="store_true", help="for build: run npm ci in site/ first if needed")
    si.add_argument("--repo", help="for init: OWNER/NAME for steering issues (default: the origin remote)")
    si.add_argument("--system", help="for init: the System to assess against (default: catalog-info.yaml's)")
    si.add_argument("--title", help="for init: the site's title")
    si.add_argument("--owner", help="for init: whose research it is (default: the repo's owner)")
    si.add_argument("--config-name", default="site.toml", help="for init: the config file, in ROOT")
    si.add_argument("--content", default="site", help="for init: the content folder, in ROOT")
    si.add_argument("--force", action="store_true", help="for init: replace existing files")
    si.set_defaults(fn=cmd_site)

    argv = sys.argv[1:] if argv is None else argv
    # what comes after `questions` is its own, --help too, which argparse would take for this parser's
    own = {"questions": cmd_questions, "research": cmd_research, "distill": cmd_distill, "options": cmd_options, "security": cmd_security}.get(argv[0] if argv else "")
    a = argparse.Namespace(fn=own, args=argv[1:]) if own else ap.parse_args(argv)
    try:
        return a.fn(a)
    except (StructureError, DocumentError, ProjectError, judge_mod.JudgeError, KeyError, LookupError, OSError,
            ValueError) as e:
        print(f"morphogen: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
