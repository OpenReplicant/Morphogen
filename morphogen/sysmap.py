"""The system's map as one JSON document, for a page that draws it without reading YAML (system/README.md has its form). Never used by the judge."""

from __future__ import annotations

import math
import re
from pathlib import Path

from . import backstage, options, security
from .judge import _read_parameter
from .project import Project, parse_change

KINDS = {"system": "System", "component": "Component", "api": "API", "resource": "Resource", "domain": "Domain", "airesource": "AIResource"}
SECRET = re.compile(r"key|token|passw(or)?d|secret|credential|(^|/)\.env", re.I)
PARTS, LINKS, ENTRIES, TEXT = 500, 2000, 100, 2000      # so much of a very large map is told, and no more


def cut(text, n: int = TEXT) -> str:
    """Words from a file, not longer than `n`, and no password in an address."""
    text = re.sub(r"(\w://)[^/\s]*@", r"\1", str(text).strip())
    return text if len(text) <= n else text[:n - 1] + "…"


def _safe(v, depth: int = 0):
    """A setting's value, bounded, with nothing under a name that could be a secret's."""
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, (dict, list)) and depth > 3:
        return None
    if isinstance(v, dict):
        return {cut(k, 100): None if SECRET.search(str(k)) else _safe(x, depth + 1) for k, x in list(v.items())[:50]}
    if isinstance(v, list):
        return [_safe(x, depth + 1) for x in v[:50]]
    return cut(v, 500)


def _value(root: Path, e: dict):
    """What a setting is now; None when it cannot be read, or could be a secret."""
    f = (root / e["path"]).resolve()
    if SECRET.search(f"{e.get('name') or e.get('key')}") or SECRET.search(e["path"]) or not f.is_relative_to(root.resolve()):
        return None
    try:
        return _safe(_read_parameter(root, {**e, "file": e["path"]}))
    except Exception:           # a file or a setting that is not there, or not readable
        return None


def _why(text: str, name: str, entries: list) -> list[str | None]:
    """For each `change` entry of the entity `name`, the comment lines right above it. An entry right after one of a setting of the same last
    name shares its comment (`a.remind`, then `b.remind`)."""
    lines = [x.strip() for x in text.splitlines()]
    own = re.compile(rf"""name:\s*["']?{re.escape(name)}["']?\s*([,}}#]|$)""")
    start = next((i for i, x in enumerate(lines) if own.search(x)), len(lines))
    out, before = [], (None, None)
    for raw in entries:
        at = next((i for i in range(start, len(lines))
                   if re.sub(r"^(-|change:)\s*", "", lines[i]).strip("\"'") == raw), None)
        why, last = None, str(raw).partition(" in ")[0].rsplit(".", 1)[-1]
        if at is not None:
            above = []
            while at - len(above) - 1 > start and lines[at - len(above) - 1].startswith("#"):
                above.append(lines[at - len(above) - 1].lstrip("# "))
            why = cut(" ".join(reversed(above))) if above else before[1] if last == before[0] else None
        out.append(why)
        before = (last, why)
    return out


def _may_change(root: Path, e: dict, entries: list[dict]) -> list[dict]:
    raw = ((e.get("spec") or {}).get("morphogen") or {}).get("change")
    raw = [raw] if isinstance(raw, str) else raw or []
    whys = {}
    if raw:
        for r, why in zip(raw, _why((root / e["_file"]).read_text(), str(e["metadata"]["name"]), raw)):
            c = parse_change(r)
            whys[(c["path"], c.get("name") or c.get("key"))] = why
    out = []
    for c in entries[:ENTRIES]:
        key = c.get("name") or c.get("key")
        if not key:
            out.append({"file": c["path"]})
            continue
        out.append({"name": key.rsplit(".", 1)[-1], "file": c["path"], "key": key, "value": _value(root, c), "range": c.get("range"),
                    "choices": _safe(c.get("choices")), "why": whys.get((c["path"], key))})
    return out


def _goals(rules: dict) -> list[dict]:
    """The entity's `goal`, and for a part that the judge measures, its `better`."""
    out = []
    if goal := rules.get("goal"):
        bound = {"lower": "at most", "higher": "at least"}[goal["better"]]
        out.append({"says": cut(goal["measure"]), "target": None if goal.get("target") is None else f"{bound} {goal['target']:g}"})
    if better := rules.get("better"):
        out.append({"says": cut(better if isinstance(better, str) else ", ".join(map(str, better))), "target": None})
    return out


def read(root: str | Path, questions: dict | None = None) -> dict:
    """{system, parts, links, roles} of the catalog at `root`. Options and roles are not parts of the system: each part and each role has its
    options (options.py), told with what `questions` adds to the files. Raises when there is no map to read."""
    root = Path(root)
    project = Project.load(root)
    if project is None:
        raise ValueError("there is no catalog-info.yaml")
    entities, _ = backstage.read([backstage.ROOT], backstage.fs_reader(root))
    found = {}      # id -> (entity, kind, namespace)
    for e in entities:
        kind, spec = str(e["kind"]).lower(), e.get("spec") or {}
        if kind in KINDS and not backstage._is_option(spec) and not backstage._is_role(spec):
            ns = str(e["metadata"].get("namespace") or "default").lower()
            found[backstage.parse_ref(str(e["metadata"]["name"]), kind, ns)] = (e, kind, ns)
    found = dict(list(found.items())[:PARTS])

    def ref(value, kind: str, ns: str) -> str:
        return backstage.parse_ref(str(value), kind, ns)

    parts, provides = [], {}
    for i, (e, kind, ns) in found.items():
        md, spec = e["metadata"], e.get("spec") or {}
        up = [("subcomponentOf", "component"), ("system", "system"), ("domain", "domain"), ("subdomainOf", "domain")]
        parent = next((ref(spec[f], k, ns) for f, k in up if spec.get(f)), None)
        name = backstage.ref_name(str(md["name"]), kind, ns)
        cell = project.doc.cells.get(name) if kind in backstage.CELL_KINDS else None
        trial = bool(cell) and (bool(cell.run) or (root / "questions/trials" / f"{name.rsplit('/', 1)[-1]}.yaml").is_file())
        parts.append({"id": i, "name": str(md["name"]), "title": cut(md.get("title") or md["name"], 200), "kind": KINDS[kind],
                      "type": spec.get("type") and cut(spec["type"], 100), "about": md.get("description") and cut(md["description"]),
                      "parent": parent if parent in found else None, "lifecycle": spec.get("lifecycle") and cut(spec["lifecycle"], 100),
                      "owner": spec.get("owner") and ref(spec["owner"], "group", ns),
                      "goals": _goals(spec.get("morphogen") or {}),
                      "may_change": _may_change(root, e, project.changes[name]) if cell else [], "trial": trial})
        for a in spec.get("providesApis") or []:
            provides.setdefault(ref(a, "api", ns), []).append(i)

    links = {}
    for i, (e, kind, ns) in found.items():
        spec = e.get("spec") or {}
        for a in spec.get("consumesApis") or []:
            api = ref(a, "api", ns)
            # an API that no part provides is outside: the link ends at the API itself
            for to, through in [(p, api) for p in provides.get(api, [])] or ([(api, None)] if api in found else []):
                links[(i, to, "uses", through)] = None
        for d in spec.get("dependsOn") or []:
            if (to := ref(d, "component", ns)) in found:
                links[(i, to, "needs", None)] = None

    got, roles = options.of_map(root, questions)
    unsafe = security.by_part(root, entities)
    for p in parts:
        p["options"] = got.get(p["id"], [])
        p["security"] = [{"kind": f["kind"], "says": cut(f["says"]), "evidence": [cut(e, 500) for e in f["evidence"]]} for f in unsafe.get(p["id"], [])]

    systems = sorted((p for p in parts if p["kind"] == "System"),        # the one with the project's settings, else the outermost
                     key=lambda p: (not set(found[p["id"]][0].get("spec", {}).get("morphogen") or {}) & set(backstage.SETTINGS),
                                    p["parent"] is not None))
    return {"system": {k: systems[0][k] for k in ("name", "title", "about")} if systems else None, "parts": parts,
            "links": [dict(zip(("from", "to", "kind", "through"), x)) for x in list(links)[:LINKS]], "roles": roles}
