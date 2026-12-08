"""Live events (PLAN 8u): what a component's own monitor saw in use, read as one optional trigger for the
improve loop (8g), and the router role that turns them into diagnoses.

Files only. A component appends `event.v1` lines (docs/contract.md "Events") to a file it owns; Morphogen
reads it and never imports or calls the component. The judge never reads events, and an event can start a
candidate, never decide one: nothing here reaches a verdict except the choice of which cell to improve and
with which approved optimizer.

The router is a role with an interface, not a part: events in, diagnoses out (`diagnosis.v1`, one JSON object
per line), so any option can fill it. Two are here: `rules` (a YAML file mapping signatures to a cell and an
approach, System 1) and `command` (any program that reads events as JSON Lines on standard input and writes
diagnoses as JSON Lines on standard output: a model diagnoser, or a self-compiling cascade). Neither is the
default; with no router, every signature is reported as unrouted.
"""

from __future__ import annotations

import fnmatch
import json
import shlex
import subprocess
from pathlib import Path
from typing import Any

import yaml

EVENT = "event.v1"
DIAGNOSIS = "diagnosis.v1"
REQUIRED = ("schema", "at", "source", "entity", "signature", "kind", "severity")
OPTIONAL = ("cell", "versions", "run", "detail", "stop", "first_seen")
SEVERITIES = ("info", "warn", "error")
# Keys that would carry a score or held-out data into an event, at any depth: refused.
FORBIDDEN = {"reward", "goal_met", "label", "labels", "gold", "answer", "answers", "expected", "score", "scores",
             "held_out", "heldout", "private", "verdict"}


class EventError(ValueError):
    pass


def _forbidden(v: Any, path: str = "") -> list[str]:
    if isinstance(v, dict):
        out = []
        for k, x in v.items():
            here = f"{path}.{k}" if path else str(k)
            if str(k).lower() in FORBIDDEN:
                out.append(here)
            out += _forbidden(x, here)
        return out
    if isinstance(v, list):
        return [p for i, x in enumerate(v) for p in _forbidden(x, f"{path}[{i}]")]
    return []


def check_event(e: Any) -> str:
    """Why `e` is not an `event.v1` record, or "" when it is."""
    if not isinstance(e, dict):
        return "an event is a JSON object"
    if e.get("schema") != EVENT:
        return f"schema is {e.get('schema')!r}, not {EVENT!r}"
    missing = [k for k in REQUIRED if not isinstance(e.get(k), str) or not e[k]]
    if missing:
        return "missing or empty: " + ", ".join(missing)
    bad = _forbidden(e)
    if bad:
        return "a score or held-out data has no place in an event: " + ", ".join(bad)
    extra = sorted(set(e) - set(REQUIRED) - set(OPTIONAL))
    if extra:
        return "fields outside event.v1: " + ", ".join(extra)
    if e["severity"] not in SEVERITIES:
        return f"severity {e['severity']!r} is not one of {list(SEVERITIES)}"
    for k, t in (("cell", str), ("versions", dict), ("run", str), ("detail", str), ("stop", bool),
                 ("first_seen", bool)):
        if k in e and not isinstance(e[k], t):
            return f"{k} is {type(e[k]).__name__}, not {t.__name__}"
    return ""


def read(path: Path) -> tuple[list[dict], list[str]]:
    """The valid events in a JSON Lines file, and one line per line refused (a refused line is skipped, never
    fatal: the component owns the file, and one bad line must not hide the rest)."""
    events, errors = [], []
    for n, line in enumerate(Path(path).read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except json.JSONDecodeError as x:
            errors.append(f"line {n}: not JSON ({x.msg})")
            continue
        why = check_event(e)
        if why:
            errors.append(f"line {n}: {why}")
        else:
            events.append(e)
    return events, errors


def group(events: list[dict]) -> list[dict]:
    """One entry per signature, in order of first appearance: the signature, how many events, the worst
    severity, the cells events named, and the first event (what a router sees of it)."""
    out: dict[str, dict] = {}
    for e in events:
        g = out.setdefault(e["signature"], {"signature": e["signature"], "count": 0, "severity": "info",
                                            "cells": [], "first": e})
        g["count"] += 1
        if SEVERITIES.index(e["severity"]) > SEVERITIES.index(g["severity"]):
            g["severity"] = e["severity"]
        if e.get("cell") and e["cell"] not in g["cells"]:
            g["cells"].append(e["cell"])
    return list(out.values())


# --- the router role


def load_rules(path: Path) -> list[dict]:
    """A rules file: `rules:`, a list of {match, cell?, approach, confidence?}. `match` is a glob on the
    signature; `cell` defaults to the cell the events name (when they name exactly one)."""
    doc = yaml.safe_load(Path(path).read_text()) or {}
    rules = doc.get("rules") if isinstance(doc, dict) else None
    if not isinstance(rules, list):
        raise EventError(f"{path}: a mapping with `rules:`, a list")
    for i, r in enumerate(rules):
        if not isinstance(r, dict) or not isinstance(r.get("match"), str) or not isinstance(r.get("approach"), str):
            raise EventError(f"{path}: rule {i} needs `match` (a glob on the signature) and `approach`")
        extra = set(r) - {"match", "cell", "approach", "confidence", "note"}
        if extra:
            raise EventError(f"{path}: rule {i}: unknown fields {sorted(extra)}")
    return rules


def by_rules(groups: list[dict], rules: list[dict]) -> list[dict]:
    """System 1: the first rule whose glob matches the signature; unmatched signatures are unrouted."""
    out = []
    for g in groups:
        r = next((r for r in rules if fnmatch.fnmatchcase(g["signature"], r["match"])), None)
        if r is None:
            out.append(diagnosis(g, None, None, 0.0, "rules", "no rule matches"))
            continue
        cell = r.get("cell") or (g["cells"][0] if len(g["cells"]) == 1 else None)
        why = "" if cell else "the rule names no cell and the events name " + (
            "none" if not g["cells"] else "more than one")
        out.append(diagnosis(g, cell, r["approach"], float(r.get("confidence", 1.0)), "rules",
                             why or r.get("note", f"rule {r['match']!r}")))
    return out


def by_command(groups: list[dict], cmd: str, timeout: int = 600) -> list[dict]:
    """Any router as a program: the first event of each signature (with its count) as JSON Lines on standard
    input, diagnoses as JSON Lines on standard output. Diagnoses for signatures it was not given are dropped."""
    lines = "".join(json.dumps({**g["first"], "count": g["count"]}) + "\n" for g in groups)
    r = subprocess.run(shlex.split(cmd), input=lines, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise EventError(f"router {cmd!r} exited {r.returncode}: {r.stderr.strip()[:500]}")
    known = {g["signature"]: g for g in groups}
    out = []
    for line in r.stdout.splitlines():
        if not line.strip():
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            raise EventError(f"router {cmd!r} wrote a line that is not JSON: {line[:200]!r}") from None
        g = known.get(d.get("signature")) if isinstance(d, dict) else None
        if g is None:
            continue
        conf = d.get("confidence", 0.0)
        out.append(diagnosis(g, d.get("cell") if isinstance(d.get("cell"), str) else None,
                             d.get("approach") if isinstance(d.get("approach"), str) else None,
                             float(conf) if isinstance(conf, (int, float)) else 0.0, f"command:{cmd}",
                             str(d.get("why", ""))[:500]))
    seen = {d["signature"] for d in out}
    out += [diagnosis(g, None, None, 0.0, f"command:{cmd}", "the router gave no diagnosis")
            for g in groups if g["signature"] not in seen]
    return out


def diagnosis(g: dict, cell: str | None, approach: str | None, confidence: float, by: str, why: str) -> dict:
    return {"schema": DIAGNOSIS, "signature": g["signature"], "count": g["count"], "severity": g["severity"],
            "cell": cell, "approach": approach, "confidence": confidence, "by": by, "why": why}


def route(groups: list[dict], rules: Path | None = None, command: str | None = None) -> list[dict]:
    """Rules first (System 1); what they leave unrouted goes to the command (System 2) when one is given."""
    if rules is None and command is None:
        return [diagnosis(g, None, None, 0.0, "none", "no router given") for g in groups]
    out = by_rules(groups, load_rules(rules)) if rules else []
    if command:
        routed = {d["signature"] for d in out if d["cell"] and d["approach"]}
        rest = [g for g in groups if g["signature"] not in routed]
        if rest:
            again = {d["signature"]: d for d in by_command(rest, command)}
            out = [again.get(d["signature"], d) for d in out] if out else list(again.values())
    return out
