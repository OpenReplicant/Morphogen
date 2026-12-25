"""What is unsafe in a system, as findings (docs/security.md).

    morphogen security [check] [--flaws [PART=]FILE]... [--json]     # the Rule of Two, from the map alone; and what scanners found
    morphogen security compare BEFORE.json AFTER.json                # exit 1 when AFTER has a finding that BEFORE has not, or checked less
    morphogen security ask [--flaws [PART=]FILE]...                  # a question for each finding (questions/NAME.yaml)

**The Rule of Two** (Meta, https://ai.meta.com/blog/practical-ai-agent-security/): as long as nothing stops injected instructions for certain, an
agent has at most two of these in one session, or a person says yes to what it does. An entity says which it has, with its evidence:

    spec:
      type: agent
      morphogen:
        rule_of_two:
          untrusted_input: yes | deploy/agent.md | "read the pages that the search finds"      # text that strangers can write
          private_data: no | deploy/compose.yaml | "Neither is on the network of the database"
          acts_outside: asks | deploy/agent.json | "ask before send_mail"                        # `asks`: a person says yes each time

Each quote is looked up in the file it names (quotes.py). A `no`, and an `asks`, count only when the quote is there: what nobody shows is not known, and
not known is not safe. What a part has, the part that holds it (`subcomponentOf`) has too. The System itself is not asked: it has all three.
A program sees that the words are in the file, not that they mean what is claimed: read them.

**Known flaws** are read from files in SARIF 2.1.0 (OASIS), which OSV-Scanner, zizmor and Sobelow all write. This runs no scanner and asks nobody.

It decides nothing and changes nothing but, with `ask`, the questions. The judge does not use it. `morphogen questions propose` refuses a change that
brings a finding of the Rule of Two (`brought`), as when it takes out the words that show why a part is safe.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
from collections import Counter
from pathlib import Path

from . import backstage, quotes
from .project import Project, ProjectError

RULE = "rule-of-two"
PROPERTIES = {"untrusted_input": "reads text that strangers can write", "private_data": "has private data",
              "acts_outside": "acts outside or changes something"}
RANK = ("no", "asks", "?", "yes")       # of a whole and its parts, the last of these that one has: what is not known hides behind nothing
AGENTS = ("agent",)                     # types that a model steers: one that says nothing is a finding. Of any other it is only told
LARGEST = 50_000_000                    # bytes of a scanner's file
SHOWN = 100                             # findings told of one part in map.json


class SecurityError(ValueError):
    pass


def _line(text, n: int = 300) -> str:
    """Words of a file, on one line, without control characters."""
    text = " ".join("".join(c if c.isprintable() else " " for c in str(text)).split())
    return text if len(text) <= n else text[:n - 1] + "…"


# ------------------------------------------------------------------ the Rule of Two

def _said(root: Path, value, over: Path | None = None) -> dict:
    """{is: yes | asks | no | ?, source, quote, why}: what an entity says of one property, as far as its evidence holds."""
    if value is None:
        return {"is": "?", "why": "it does not say"}
    if value is True:
        return {"is": "yes", "why": "no evidence is given"}
    if value is False:
        return {"is": "?", "why": "it says no, without evidence"}
    m = re.fullmatch(r'\s*(yes|no|asks)\s*\|\s*(.+?)\s*\|\s*"(.+)"\s*', value, re.S)
    if not m:       # the schema refuses it before
        return {"is": "?", "why": "it is not `yes | FILE | \"QUOTE\"`"}
    lines = quotes.LINES.fullmatch(m[2])
    if over and (over / (lines[1] if lines else m[2])).resolve().is_relative_to(over) and (over / (lines[1] if lines else m[2])).is_file():
        root = over
    kind, why = quotes._look(root, m[2], m[3])
    got = {"is": m[1], "source": m[2], "quote": _line(m[3])}
    if kind in ("held", "evidence-moved"):      # it is still said, at another line
        return got
    why = why or f"{m[2]} is not a file here, so the quote was not looked up"
    return {**got, "why": why} if m[1] == "yes" else {**got, "is": "?", "why": f"it says {m[1]}, but {why}"}


def _worst(a: dict, b: dict) -> dict:
    return b if RANK.index(b["is"]) > RANK.index(a["is"]) else a


def rule_of_two(root: Path, entities: list[dict], over: Path | None = None) -> dict:
    """{findings, parts, not_said}: each Component that is an agent or says something, what it has, and what follows; the others by name. A file that is in
    the folder `over` is read there."""
    found, held = {}, {}
    for e in entities:
        kind, spec = str(e["kind"]).lower(), e.get("spec") or {}
        if kind not in ("component", "airesource") or backstage._is_option(spec) or backstage._is_role(spec):
            continue
        ns = str(e["metadata"].get("namespace") or "default").lower()
        ident = backstage.parse_ref(str(e["metadata"]["name"]), kind, ns)
        rules = (spec.get("morphogen") or {}).get("rule_of_two") or {}
        found[ident] = {"name": backstage.ref_name(str(e["metadata"]["name"]), kind, ns), "says": bool(rules),
                        "agent": str(spec.get("type") or "").lower() in AGENTS, "own": {p: _said(root, rules.get(p), over) for p in PROPERTIES}}
        if spec.get("subcomponentOf"):
            held.setdefault(backstage.parse_ref(str(spec["subcomponentOf"]), "component", ns), []).append(ident)

    def has(ident: str, prop: str, seen: frozenset = frozenset()) -> dict:
        got = found[ident]["own"][prop]
        for i in held.get(ident, []):
            if i not in seen and i != ident:
                theirs = has(i, prop, seen | {ident})
                got = _worst(got, {"through": found[i]["name"], **theirs})
        return got

    findings, parts, silent = [], [], []
    for ident, p in found.items():
        have = {k: has(ident, k) for k in PROPERTIES}
        states = [h["is"] for h in have.values()]
        if not p["agent"] and not p["says"] and "yes" not in states and "asks" not in states:
            silent.append(p["name"])
            continue
        safe = "no" in states or "asks" in states
        kind = None if safe else RULE if "?" not in states else f"{RULE}-unknown"
        stands = ("a person says yes to what it does" if "no" not in states and safe else "two at most" if safe
                  else "all three" if kind == RULE else "not known")
        parts.append({"part": p["name"], "id": ident, "has": have, "stands": stands})
        if kind:
            says = ("It reads text that strangers can write, has private data, and acts outside or changes something, without a person's yes: "
                    "somebody else's words could make it do so." if kind == RULE else
                    "Whether it has all three of the Rule of Two is not known: " + "; ".join(
                        f"{k} ({_line(have[k]['why'], 200)})" for k in PROPERTIES if have[k]["is"] == "?") + ".")
            findings.append({"id": f"{kind}:{ident}", "check": RULE, "kind": kind, "of": ident, "says": says,
                             "evidence": [{"about": k, "says": _evidence(k, h)} for k, h in have.items()]})
    return {"findings": findings, "parts": parts, "not_said": sorted(silent)}


def _evidence(prop: str, h: dict) -> str:
    through = f", through {h['through']}" if h.get("through") else ""
    words = {"yes": PROPERTIES[prop], "asks": f"{PROPERTIES[prop]}, after a person's yes", "no": f"not: {PROPERTIES[prop]}",
             "?": f"not known: {PROPERTIES[prop]}"}[h["is"]]
    return f"{words}{through}" + (f' ({h["source"]}: "{h["quote"]}")' if h.get("quote") else "") + (f"; {h['why']}" if h.get("why") else "")


# ------------------------------------------------------------------ known flaws

def _where(uri: str, root: Path) -> str:
    """A file that a scanner names, without where it is on this machine."""
    p = urllib.parse.unquote(re.sub(r"^file:(//[^/]*)?(?=/)", "", str(uri)))
    if p.startswith("/"):
        full = Path(p)
        p = full.relative_to(root.resolve()).as_posix() if full.is_relative_to(root.resolve()) else full.name
    return _line(re.sub(r"^(\./)+", "", p), 200)


def flaws(file: Path, root: Path, part: str | None = None) -> tuple[list[str], list[dict]]:
    """The checks that a SARIF file holds, and a finding for each flaw. A file that does not show a scan which ended well is an error, not a clean one.
    A flaw that the scanned files say to pass over is told all the same (`passed_over`), so that a change cannot silence what it brings."""
    if file.stat().st_size > LARGEST:
        raise SecurityError(f"{file}: over {LARGEST} bytes")
    try:
        doc = json.loads(file.read_text())
        if not isinstance(doc, dict) or doc.get("version") != "2.1.0" or not isinstance(doc.get("runs"), list) or not doc["runs"]:
            raise SecurityError(f"{file}: not SARIF 2.1.0 with a run in it")
        checks, findings = [], []
        for run in doc["runs"]:
            tool = _line(run["tool"]["driver"]["name"], 60).lower()
            if not isinstance(run.get("results"), list):        # "must be present (but may be empty) if a log file represents an actual scan"
                raise SecurityError(f"{file}: {tool} gives no `results`, so it did not scan")
            if any(i.get("executionSuccessful") is not True for i in run.get("invocations") or []):
                raise SecurityError(f"{file}: {tool} says that its scan did not end well")
            checks.append(f"flaws:{tool}" + (f":{part}" if part else ""))
            for r in run["results"]:
                if r.get("kind", "fail") in ("pass", "notApplicable", "informational") or r.get("level") == "none" or r.get("baselineState") == "absent":
                    continue
                rule = _line(r.get("ruleId") or (r.get("rule") or {}).get("id") or "no rule", 120)
                at = (((r.get("locations") or [{}])[0].get("physicalLocation") or {}).get("artifactLocation") or {}).get("uri", "")
                where = _where(at, root)
                quiet = [s for s in r.get("suppressions") or [] if s.get("status", "accepted") == "accepted"]
                findings.append({"id": f"flaw:{tool}:{rule}:{part or ''}:{where}", "check": checks[-1], "kind": "flaw", "of": part,
                                 "says": _line((r.get("message") or {}).get("text") or rule), "level": r.get("level", "warning"),
                                 **({"passed_over": True} if quiet else {}),
                                 "evidence": [{"about": "flaw", "says": f"{tool} {rule}" + (f" in {where}" if where else "")}]})
        return checks, findings
    except (KeyError, TypeError, AttributeError, IndexError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise SecurityError(f"{file}: not SARIF that can be read ({type(e).__name__}: {e})") from None


# ------------------------------------------------------------------ the whole, and one against another

def check(root: str | Path, scans: list[tuple[str | None, Path]] = ()) -> dict:
    """The findings in the system at `root`. `scans` are SARIF files, each with the part of the map that was scanned, or None."""
    root = Path(root)
    project = Project.load(root)        # refuses a map that is not well formed
    if project is None:
        raise SecurityError(f"there is no {backstage.ROOT}")
    entities, _ = backstage.read([backstage.ROOT], backstage.fs_reader(root))
    got = rule_of_two(root.resolve(), entities)
    known = {backstage.parse_ref(str(e["metadata"]["name"]), str(e["kind"]).lower(), str(e["metadata"].get("namespace") or "default").lower()) for e in entities}
    checks, findings = [RULE], got["findings"]
    for part, file in scans:
        if part and (part := backstage.parse_ref(part, "component")) not in known:
            raise SecurityError(f"{part} is not on the map")
        c, f = flaws(Path(file), root, part)
        checks += c
        findings += f
    return {"version": 1, "checks": sorted(set(checks)), "findings": findings, "parts": got["parts"], "not_said": got["not_said"]}


def compare(before: dict, after: dict) -> dict:
    """{passes, new, gone, unchecked}: what `after` has and `before` has not, by the findings' ids and how often each is there. It passes when nothing is
    new and all that was checked before was checked again: a check that is left out finds nothing."""
    for d in (before, after):
        if not isinstance(d, dict) or d.get("version") != 1 or not isinstance(d.get("findings"), list) or not isinstance(d.get("checks"), list) or not d["checks"]:
            raise SecurityError("not a report of `morphogen security check --json`")
    a, b = (Counter(f["id"] for f in d["findings"]) for d in (before, after))
    new, left = [], b - a
    for f in after["findings"]:
        if left[f["id"]] > 0:
            left[f["id"]] -= 1
            new.append(f)
    silent = {p["part"] for p in before.get("parts", [])} & set(after.get("not_said", []))       # a part that said something, and now says nothing
    unchecked = sorted(set(before["checks"]) - set(after["checks"])) + sorted(f"{RULE}: {p}" for p in silent)
    return {"passes": not new and not unchecked, "new": new, "gone": sorted((a - b).elements()), "unchecked": unchecked}


def brought(root: str | Path, changed: Path) -> list[str]:
    """What the Rule of Two finds once the files in the folder `changed` are in place of those at `root`, and does not find now."""
    root, entities = Path(root).resolve(), backstage.read([backstage.ROOT], backstage.fs_reader(Path(root)))[0]
    before, after = ({f["id"]: f["says"] for f in rule_of_two(root, entities, over)["findings"]} for over in (None, changed.resolve()))
    return [f"it brings a finding of `morphogen security`: {i.rsplit('/', 1)[-1]}: {says}" for i, says in after.items() if i not in before]


def by_part(root: str | Path, entities: list[dict]) -> dict[str, list[dict]]:
    """For map.json: what the Rule of Two finds, by the id of the part."""
    out: dict[str, list[dict]] = {}
    for f in rule_of_two(Path(root).resolve(), entities)["findings"]:
        out.setdefault(f["of"], []).append({"kind": f["kind"], "says": f["says"], "evidence": [e["says"] for e in f["evidence"]]})
    return {k: v[:SHOWN] for k, v in out.items()}


# ------------------------------------------------------------------ the command

def told(r: dict) -> str:
    out = []
    for f in r["findings"]:
        out.append(f"{f['kind']}{' (passed over in the files)' if f.get('passed_over') else ''}  {(f['of'] or 'the system').rsplit('/', 1)[-1]}: {f['says']}")
        out += [f"    {e['says']}" for e in f["evidence"]]
    for p in r["parts"]:
        if p["stands"] not in ("all three", "not known"):
            out.append(f"{p['stands']}  {p['part']}")
            out += [f"    {_evidence(k, h)}" for k, h in p["has"].items()]
    if r["not_said"]:
        out.append(f"Not agents by their type, and saying nothing, so nothing is known of {len(r['not_said'])}: {', '.join(r['not_said'])}. "
                   "If a model decides in one of them, say `rule_of_two` on it.")
    n = len(r["findings"])
    return "\n".join([*out, f"{n} finding{'s' * (n != 1)}, by {', '.join(r['checks'])}"])


def _scan(text: str) -> tuple[str | None, Path]:
    part, sep, file = text.partition("=")
    return (part, Path(file)) if sep else (None, Path(text))


def main(argv: list[str], root: Path) -> int:
    ap = argparse.ArgumentParser(prog="morphogen security", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    for name, about in (("check", "what is unsafe, by the map and by scanners' files"), ("ask", "a question for each finding, written into questions/")):
        s = sub.add_parser(name, help=about)
        s.add_argument("--flaws", action="append", default=[], metavar="[PART=]FILE", help="what a scanner found, in SARIF 2.1.0")
        if name == "check":
            s.add_argument("--json", action="store_true", help="the whole report, for `compare`")
    c = sub.add_parser("compare", help="exit 1 when the second report has a finding that the first has not, or checked less")
    c.add_argument("before", type=Path)
    c.add_argument("after", type=Path)
    a = ap.parse_args(argv if argv[:1] and not argv[0].startswith("--") or argv[:1] in (["--help"],) else ["check", *argv])
    try:
        if a.cmd == "compare":
            r = compare(*(json.loads(f.read_text()) for f in (a.before, a.after)))
            print(json.dumps(r, indent=1, ensure_ascii=False))
            return 0 if r["passes"] else 1
        r = check(root, [_scan(x) for x in a.flaws])
        if a.cmd == "ask":
            from . import questions as qs
            q = qs.Questions(root)
            names = [(f, qs.ask_finding(q, f)) for f in r["findings"]]
            print("\n".join(f"{'asked' if new else 'asked before'}: {name}" for _, (name, new) in names) or "nothing is found, so nothing is asked")
            return 0
        print(json.dumps(r, indent=1, ensure_ascii=False) if a.json else told(r))
        return 0
    except (SecurityError, ProjectError, backstage.CatalogError, OSError, ValueError, KeyError) as e:
        print(f"morphogen: {e}", file=sys.stderr)
        return 2
