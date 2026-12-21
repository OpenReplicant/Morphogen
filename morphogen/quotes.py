"""Quotes and their sources: whether the words a claim quotes are in the source it cites.

A map's entity carries its claims in the `morphogen.dev/evidence` annotation, one a line, `trust | source | "quote"`,
and what is still to be asked in `morphogen.dev/questions`, one a line. `check` looks each quote up in the project's
files, so a map does not rest on words nobody wrote. What it cannot look up here (a web page, a command, another
repository) is counted, never called right. The judge does not use this: a quote decides no verdict.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path

from . import backstage
from .structure import Finding

EVIDENCE = "morphogen.dev/evidence"
QUESTIONS = "morphogen.dev/questions"
LINE = re.compile(r'(stated|inferred|measured)\s*\|\s*(.+?)\s*\|\s*"(.+)"')
LINES = re.compile(r"(.+):L(\d+)(?:-L?(\d+))?")
FILE = re.compile(r"[^\s@:|]+\.\w+")      # what reads as a file's path, so a missing one is a finding

_SAME = {"‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'", "“": '"', "”": '"',
         "„": '"', "″": '"', "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
         "―": "-", "−": "-", " ": " ", " ": " ", " ": " ", " ": " "}
_DROP = {"­", "​", "‌", "‍", "⁠", "﻿"}


def _norm_map(s: str) -> tuple[str, list[int]]:
    """`s` normalised for matching (NFKC; curly quotes, dashes and odd spaces made plain; soft hyphens and zero-width
    characters dropped; runs of whitespace made one space), with the index in `s` of every character kept."""
    out, where, space = [], [], False
    for i, ch in enumerate(s):
        for c in unicodedata.normalize("NFKC", ch):
            c = _SAME.get(c, c)
            if c in _DROP:
                continue
            if c.isspace():
                space = bool(out)
                continue
            if space:
                out.append(" ")
                where.append(i)
                space = False
            out.append(c)
            where.append(i)
    return "".join(out), where


def normalize(s: str) -> str:
    return _norm_map(s)[0]


def find_quote(quote: str, text: str, anchors: list[tuple[int, int, str]] | None = None) -> tuple[bool, str | None]:
    """Whether `quote` occurs in `text`, both normalised (normalize), and the innermost anchor around its start."""
    q = normalize(quote)
    if not q:
        return False, None
    t, where = _norm_map(text)
    i = t.find(q)
    if i < 0:
        return False, None
    start, end = where[i], where[i + len(q) - 1]
    best = None
    for a, b, ident in anchors or []:
        if a <= start and end < b and (best is None or b - a < best[1] - best[0]):
            best = (a, b, ident)
    return True, best[2] if best else None


def _look(root: Path, source: str, quote: str) -> tuple[str, str]:
    """(kind, detail): `held`, `unchecked`, or the finding's kind."""
    m = LINES.fullmatch(source)
    rel, first = (m[1], int(m[2])) if m else (source, None)
    if "://" in rel or "@" in rel:
        return "unchecked", ""
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        return "unchecked", ""      # nothing outside the project is read
    if not path.is_file():
        if first or FILE.fullmatch(rel):
            return "evidence-no-source", f"no file {rel!r} in the project (a web source starts with https://)"
        return "unchecked", ""
    text = path.read_text(errors="replace")
    pieces = [quote, *([] if '" "' not in quote else [quote.split('" "')])]

    def has(where: str) -> bool:
        return any(all(find_quote(q, where)[0] for q in ([p] if isinstance(p, str) else p)) for p in pieces)

    if first is None:
        return ("held", "") if has(text) else ("evidence-not-found", f"{source} does not say {quote[:80]!r}")
    if has("\n".join(text.splitlines()[first - 1:int(m[3] or first)])):
        return "held", ""
    if has(text):
        return "evidence-moved", f"{rel} says {quote[:80]!r}, but not at the lines cited ({source})"
    return "evidence-not-found", f"{source} does not say {quote[:80]!r}"


def check(file: str | Path) -> dict:
    """The claims and open questions of the catalog at `file`, each quote looked up from that file's folder:
    {findings, evidence: {claims, held, unchecked}, questions: [{about, ask}]}."""
    file = Path(file)
    root = file.parent.resolve()
    entities, _ = backstage.read([file.name], backstage.fs_reader(root))
    findings, questions, count = [], [], {"claims": 0, "held": 0, "unchecked": 0}
    for e in entities:
        notes = e["metadata"].get("annotations") or {}
        about = str(e["metadata"]["name"])
        for line in filter(None, map(str.strip, str(notes.get(EVIDENCE) or "").splitlines())):
            count["claims"] += 1
            m = LINE.fullmatch(line)
            kind, detail = _look(root, m[2], m[3]) if m else (
                "evidence-format", f'write trust | source | "quote", trust being stated, inferred or measured: {line[:80]!r}')
            if kind in count:
                count[kind] += 1
            else:
                findings.append(Finding("warning", kind, about, detail))
        questions += [{"about": about, "ask": q} for q in
                      filter(None, map(str.strip, str(notes.get(QUESTIONS) or "").splitlines()))]
    return {"findings": findings, "evidence": count, "questions": questions}
