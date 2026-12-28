"""The options for each part of a system, and looking for more (docs/options.md).

    morphogen options [PART]        # what could fill each part or role, its ranges, and where each option stands
    morphogen options find PART     # search public catalogs for options, and write each as a candidate entity file

An option is a Component with `spec.lifecycle: candidate` and `spec.morphogen.fills`, as the `catalog` skill writes it; `morphogen research
catalog` writes such files too. Nothing else keeps them. Where an option stands is read from the questions that try it and from the claims.

`find` sends the catalogs only words of the part: those of `spec.morphogen.search`, or for a kind of model that it knows a fixed phrase, or else
the words of the part's name and of the interfaces it provides. What comes back is data (catalogs.py).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import yaml

from . import backstage, catalogs, constrained, hopper, research as rs
from .project import local_config
from .questions import again_name

FILE = "catalog/options.yaml"       # where `find` writes; it only adds, so what a person writes there stays
STANDS = ("found", "in trial", "adopted", "turned down")
KINDS = ("component", "system", "domain", "airesource", "api", "resource")
MOST = 5                            # new options of one `find`
ENTRIES = 100                       # of one part, told
SHOWN = 500                         # options of a map, told
INTERVAL = 1.0                      # seconds between two requests to catalogs
LARGEST = 4_000_000                 # bytes of an answer
HEAD = ("# The options that `morphogen options find` found. Each fact has the words of its source under morphogen.dev/evidence.\n"
        "# It only adds to this file: what you change here stays, and an entry that you take out may be found again.\n")


class OptionsError(ValueError):
    pass


def _text(v, n: int = 300) -> str | None:
    return hopper.clean(v, n) or None if isinstance(v, (str, int, float)) else None


def _url(v) -> str | None:
    """Only an address of the web, without a password."""
    v = str(v or "")
    return v[:500] if re.match(r"https?://[^/\s@]+(/\S*)?$", v) else None


# ------------------------------------------------------------------ the map's parts and their options

def _map(root: Path) -> tuple[dict[str, dict], list[tuple[dict, list[str]]], list[str]]:
    """The parts and roles by id, the options with the ids that each fills, and the files read."""
    entities, files = backstage.read([backstage.ROOT], backstage.fs_reader(root))
    targets, options = {}, []
    for e in entities:
        kind, spec = str(e["kind"]).lower(), e.get("spec") or {}
        ns = str(e["metadata"].get("namespace") or "default").lower()
        fills = (spec.get("morphogen") or {}).get("fills") if isinstance(spec.get("morphogen"), dict) else None
        if fills or backstage._is_option(spec):
            if fills:
                options.append((e, [backstage.parse_ref(str(f), "component", ns) for f in ([fills] if isinstance(fills, str) else fills)]))
        elif kind in KINDS:
            targets[backstage.parse_ref(str(e["metadata"]["name"]), kind, ns)] = e
    return targets, options, files


def _stands(name: str, claims: set[str], fills: list[str], questions: dict[str, dict], lifecycle) -> tuple[str, list[dict]]:
    """Where an option stands, by the questions that try it, and what they say. An answer tries an option when it comes from one of its claims, or
    has its name and asks about a part that it fills."""
    at, told = set(), []
    if str(lifecycle or "").lower() != "candidate":
        at.add("adopted")
    for qname, s in sorted(questions.items()):
        if s.get("again_of") or (qname.endswith("-again") and any(again_name(n) == qname for n in questions if n != qname)):
            continue
        of = str(s.get("of") or "")
        for a in s.get("answers") or []:
            if not (a.get("claim") in claims or (a.get("name") == name and of in fills)):
                continue
            got = ((s.get("result") or {}).get("answers") or {}).get(a.get("name")) or {}
            put_in = (s.get("result") or {}).get("put_in") == a.get("name")
            second = questions.get(again_name(qname)) or {}
            again = ((second.get("result") or {}).get("answers") or {}).get(a.get("name")) or {}
            live = (s.get("live") or {}).get("result") if put_in else None
            if live == "worse":
                stand, words = "turned down", "worse in use"
            elif put_in and s.get("closed"):
                stand, words = "turned down", "its pull request was closed"
            elif put_in and s.get("pr") and not s.get("merged"):
                stand, words = "in trial", "it held twice and waits for a yes"
            elif put_in:
                stand, words = "adopted", "it held twice and was put in"
            elif got.get("result") == "fails":
                stand, words = "turned down", "it did not hold"
            elif got.get("result") == "holds" and again and again.get("result") != "holds":
                stand, words = "turned down", "it held once, and not when tried again"
            elif got.get("result") == "holds":
                stand, words = "in trial", "it held, and is not put in yet"
            elif got.get("result"):
                stand, words = "found", "its trial did not settle it"
            elif s.get("registered") or a.get("name") in ((s.get("trial") or {}).get("tries") or {}):
                stand, words = "in trial", "it has a trial and no result yet"
            else:
                stand, words = "found", "it is proposed"
            at.add(stand)
            told.append({"says": f"question {qname}: {words}", "url": None})
    # the best that is known: adopted beats a trial under way, which beats an old no
    return next((x for x in ("adopted", "in trial", "turned down") if x in at), "found"), told


def listing(root: str | Path, questions: dict[str, dict] | None = None) -> dict[str, list[dict]]:
    """{id of a part or role: its options}, computed from the files at `root`. `questions` adds what is known of them beyond the files there,
    as `maintain` knows it of its branches: {name: spec, with `pr`, `merged` and `closed` where there is a pull request}."""
    root = Path(root)
    targets, options, _ = _map(root)
    claims = hopper._claims(root)
    asked = {**hopper._questions(root), **(questions or {})}
    out: dict[str, list[dict]] = {}
    for e, fills in sorted(options, key=lambda x: str(x[0]["metadata"]["name"])):
        md, spec = e["metadata"], e.get("spec") or {}
        m, name = spec.get("morphogen") or {}, str(md["name"])
        ref = backstage.parse_ref(name, "component", str(md.get("namespace") or "default").lower())
        url = _url((m.get("docs") or {}).get("url") if isinstance(m.get("docs"), dict) else None)
        mine, says = set(), []
        for cname, d in sorted(claims.items()):
            try:
                s = d["spec"]
                about = backstage.parse_ref(s["about"], "component") == ref
                listed = d["_file"].relative_to(root).as_posix() in ((m.get("evaluation") or {}).get("evidence") or [])
                if about or listed:
                    mine.add(cname)
                    did = [a.get("status") for a in s.get("assessments") or []]
                    says.append({"says": _text(s["claim"]["statement"]) or cname, "url": _url(s["source"].get("url")),
                                 "no": "did-not-transfer" in did})
            except (KeyError, TypeError, ValueError, AttributeError):
                continue
        if result := _text((m.get("evaluation") or {}).get("result")):
            says.append({"says": f"measured: {result}", "url": None})
        for line in str((md.get("annotations") or {}).get("morphogen.dev/evidence") or "").splitlines():
            if q := re.fullmatch(r'\s*(stated|inferred|measured)\s*\|\s*(.+?)\s*\|\s*"(.+)"\s*', line):
                says.append({"says": f"{q[1]}: {hopper.clean(q[3], 200)}", "url": _url(q[2])})
        stands, told = _stands(name, mine, fills, asked, spec.get("lifecycle"))
        if stands == "found" and any(x.get("no") for x in says):
            stands = "turned down"
        entry = {"name": name, "about": _text(md.get("description"), 500), "url": url, "licence": _text(m.get("licence"), 60),
                 "version": _text(m.get("version"), 60), "date": _text(m.get("date"), 30), "stands": stands,
                 "evidence": [{"says": x["says"], "url": x["url"]} for x in [*told, *says]][:8]}
        for f in fills:
            out.setdefault(f, []).append(entry)
    return out


def starts(root: str | Path, part: str, names: list[str]) -> list[dict]:
    """The options of a part that these names say, in that order, each with all of its description: where one who builds it starts."""
    there = {str(e["metadata"]["name"]): e["metadata"] for e, fills in _map(Path(root))[1] if part in fills}
    if gone := [n for n in names if n not in there]:
        raise ValueError(f"not an option of {part} in the map: {', '.join(gone)}")
    return [{"name": n, "description": " ".join(str(there[n].get("description") or "").split())} for n in names]


def of_map(root: str | Path, questions: dict[str, dict] | None = None) -> tuple[dict[str, list[dict]], list[dict]]:
    """For map.json: the options by part, not more than SHOWN in all, and the roles, which are not parts of the system, each with its own."""
    root = Path(root)
    targets, _, _ = _map(root)
    left, got = SHOWN, {}
    for k, v in listing(root, questions).items():
        got[k] = v[:min(ENTRIES, left)]
        left -= len(got[k])
    roles = [{"id": i, "name": str(e["metadata"]["name"]), "about": _text(e["metadata"].get("description"), 500), "options": got.get(i, [])}
             for i, e in targets.items() if backstage._is_role(e.get("spec") or {})]
    return got, roles[:ENTRIES]


def target(root: str | Path, name: str) -> tuple[str, dict]:
    """The part or role that `name` names: its id, or a name that only one has."""
    targets = _map(Path(root))[0]
    want = name.lower()
    hits = [i for i in targets if i == want] or [i for i, e in targets.items() if str(e["metadata"]["name"]).lower() == want]
    if len(hits) > 1:     # a part before an interface or a resource of that name
        hits = [i for i in hits if i.startswith("component:")] or hits
    if len(hits) != 1:
        raise OptionsError(f"{name}: " + ("name one of " + ", ".join(hits) if hits else "no part or role of that name on the map"))
    return hits[0], targets[hits[0]]


# ------------------------------------------------------------------ what to search for

@dataclass
class Task:
    """A kind of model that is known by a part's words: where Hugging Face files it, and what to ask GitHub for."""
    pipelines: tuple[str, ...]
    phrases: tuple[str, ...]
    gguf: bool = False


TASKS = [(r"\bembed(ding|dings|der)?\b", ("feature-extraction", "sentence-similarity"), ("embeddings inference", "text embeddings")),
         (r"\brerank(er|ing)?\b", ("text-ranking",), ("reranker",)),
         (r"\bspeech.to.text\b|\btranscri\w+|\basr\b|\bstt\b|\bspeech recognition\b", ("automatic-speech-recognition",), ("speech recognition",)),
         (r"\btext.to.speech\b|\btts\b", ("text-to-speech",), ("text to speech",)),
         (r"\bocr\b", ("image-to-text",), ("ocr",)),
         (r"\bllm$|^(the )?(local )?(chat|language) model\b", ("text-generation",), ("llm inference",))]


@dataclass
class Need:
    phrases: list[str]
    task: Task | None
    catalogs: list[str]
    chosen: bool            # the words were chosen for it (`search:`, or a kind of model), not only taken from names


def _words(name: str) -> str:
    return " ".join(w for w in re.split(r"[^a-z0-9]+", str(name).lower()) if len(w) > 1 and not w.isdigit())[:80].strip()


def need(entity: dict) -> Need:
    """What the catalogs are asked for this part. The part's description is only looked at here, never sent."""
    md, spec = entity["metadata"], entity.get("spec") or {}
    m = spec.get("morphogen") or {}
    said = m.get("search") or []
    said = [said] if isinstance(said, str) else said
    own = [p for s in said if (p := " ".join(re.sub(r'[:"<>()]', " ", str(s)).split())[:80])][:3]
    first = re.sub(r"^\s*the role:\s*", "", str(md.get("description") or ""), flags=re.I).split(". ")[0].lower()
    name, kind = _words(md["name"]), str(spec.get("type") or "").lower()
    looked = [name, " ".join(own).lower(), first]
    task = next((Task(p, phrases, gguf=bool(re.search(r"llama\.cpp|gguf", str(md.get("description") or ""), re.I)))
                 for pattern, p, phrases in TASKS if any(re.search(pattern, x) for x in looked)), None)
    names = [name] if kind != "role" else []
    names += [_words(str(a).rsplit("/", 1)[-1]) for a in spec.get("providesApis") or []]
    phrases = own or (list(task.phrases) if task else list(dict.fromkeys(x for x in names or [name] if x))[:3])
    ask = ["huggingface"] if task else []
    ask += ["github"] + (["npm"] if kind == "library" else [])
    return Need(phrases, task, ask, bool(own or task))


# ------------------------------------------------------------------ find

FIT = """You choose which of the things that catalogs list could fill one part of a system: take its place or do its job there. Leave out what the
part is already, by its name or its description, what does another job, a list or a tutorial, what only shares a word with the part, and what the part's description says does not fit its conditions.
Answer with JSON and nothing else: {"keep": [{"id": "an id given"}]}
At most %d, the best first; none is a good answer."""


def _get(http: rs.Http):
    def get(url: str) -> tuple[int, str]:
        status, body = http.get(url, timeout=30)
        return status, body.decode("utf-8", "replace")
    return get


def _held(options: list[tuple[dict, list[str]]], ident: str) -> set[str]:
    out = set()
    for e, fills in options:
        docs = ((e.get("spec") or {}).get("morphogen") or {}).get("docs")
        if ident in fills and isinstance(docs, dict) and docs.get("url"):
            out.add(str(docs["url"]).rstrip("/").lower())
    return out


def _turns(lists: list[list]) -> list:
    """One of each in turn, so that no catalog, and no phrase, has all the places."""
    out, seen = [], set()
    for i in range(max(map(len, lists), default=0)):
        for x in (ls[i] for ls in lists if i < len(ls)):
            if x.url.lower() not in seen:
                seen.add(x.url.lower())
                out.append(x)
    return out


def _fit(ask, entity: dict, offered: list, most: int) -> list:
    md = entity["metadata"]
    says, data = hopper._fenced([{"id": c.url, "catalog": c.catalog, "what_it_is": c.about, "name": c.id, "licence": c.licence, "used": c.used} for c in offered])
    about = {"part": str(md["name"]), "description": hopper.clean(md.get("description"), 600), "type": (entity.get("spec") or {}).get("type")}
    got = ask("fit", FIT % most, f"The part: {json.dumps(about, ensure_ascii=False)}\n\nWhat the catalogs list. {says}\n{data}")
    by = {c.url: c for c in offered}
    return [by.pop(i) for x in hopper._list(got, "keep") if (i := str(x.get("id"))) in by][:most]


def find(root: str | Path, name: str, most: int = MOST, ask=None, http: rs.Http | None = None, skip: set[str] | None = None,
         write: bool = True) -> dict:
    """Searches the catalogs for options for `name`, and adds those that are new as candidate entities to FILE. `ask` is an author that says which
    of them fit (hopper.Asker); without one they are taken by plain rules, the most used first. `skip`: addresses not to offer."""
    root = Path(root)
    ident, entity = target(root, name)
    _, options, files = _map(root)
    wanted, notes = need(entity), []
    if not wanted.phrases:
        raise OptionsError(f"{name}: no words to search for; say some in spec.morphogen.search")
    get = _get(http or rs.Http(interval=INTERVAL, most=LARGEST))
    lists = []
    for catalog in wanted.catalogs:
        for phrase in wanted.phrases[:1] if catalog == "huggingface" else wanted.phrases:
            try:
                lists.append(catalogs.CATALOGS[catalog](phrase, wanted.task, get))
            except (catalogs.Unanswered, ValueError, TypeError, AttributeError, KeyError, RecursionError) as e:
                notes.append(f"{catalog}: {e}" if isinstance(e, catalogs.Unanswered) else f"{catalog}: its answer is not of the form ({type(e).__name__})")
    held = _held(options, ident) | {u.rstrip("/").lower() for u in skip or ()}
    offered = [c for c in _turns(lists) if c.url.rstrip("/").lower() not in held and c.facts]
    picked, by = offered[:most], "plain rules: in each catalog the most used first"
    if ask and offered:
        try:
            picked, by = _fit(ask, entity, offered[:4 * most], most), f"{ask.name}, of what the catalogs listed"
        except (constrained.Lost, ValueError) as e:
            notes.append(f"the author did not choose, so plain rules did: {hopper.clean(e, 200)}")
    for c in picked:
        catalogs.facts(c, get)
    new = [_entity(ident, entity, c) for c in picked]
    taken = {str(e["metadata"]["name"]).lower() for e, _ in options} | {str(e["metadata"]["name"]).lower() for e in _map(root)[0].values()}
    for e in new:
        base, n = e["metadata"]["name"], 2
        while e["metadata"]["name"] in taken:
            e["metadata"]["name"], n = f"{base[:60]}-{n}", n + 1
        taken.add(e["metadata"]["name"])
    wrote = _write(root, new, files) if new and write else []
    return {"part": ident, "asked": wanted.phrases, "catalogs": wanted.catalogs, "chosen_by": by, "listed": len(offered), "new": new, "wrote": wrote,
            "notes": notes}


def _entity(ident: str, part: dict, c) -> dict:
    spec = part.get("spec") or {}
    m: dict = {"fills": ident}
    m.update({k: v for k, v in (("licence", c.licence), ("version", c.version), ("date", c.date)) if v})
    m["docs"] = {"url": c.url}
    kind = "model" if c.catalog == "huggingface" else "library" if c.catalog == "npm" or str(spec.get("type")) == "library" else "service"
    return {"apiVersion": "backstage.io/v1alpha1", "kind": "Component",
            "metadata": {"name": rs.slug(c.name), "description": c.about,
                         "annotations": {"morphogen.dev/evidence": "".join(f'stated | {url} | "{said}"\n' for url, said in c.facts)}},
            "spec": {"type": kind, "lifecycle": "candidate", "owner": str(spec.get("owner") or "group:default/unknown"), "morphogen": m}}


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(str, lambda d, s: d.represent_scalar("tag:yaml.org,2002:str", s, style="|" if "\n" in s else None))


def _write(root: Path, new: list[dict], files: list[str]) -> list[str]:
    """Adds the entities to FILE, and names the file in the map where nothing reads it yet. Returns the files written."""
    f, top = root / FILE, root / backstage.ROOT
    if f.is_symlink() or f.parent.is_symlink() or top.is_symlink():
        raise OptionsError(f"{FILE} or {backstage.ROOT} is a link: it is not written to")
    f.parent.mkdir(exist_ok=True)
    had = f.read_text() if f.exists() else ""
    body = "---\n".join(yaml.dump(e, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=150) for e in new)
    f.write_text((had.rstrip("\n") + "\n---\n" if had.strip() else HEAD) + body)
    if FILE in files:
        return [FILE]
    kept = top.read_text().rstrip("\n")
    top.write_text(f"{kept}\n---\n# What could fill the parts and roles (morphogen options find).\napiVersion: backstage.io/v1alpha1\nkind: Location\n"
                   f"metadata: {{name: options}}\nspec: {{targets: [./{FILE}]}}\n")
    return [FILE, backstage.ROOT]


# ------------------------------------------------------------------ command line

def told(root: Path, name: str | None = None) -> str:
    """The list in words."""
    targets = _map(root)[0]
    got = listing(root)
    from . import sysmap        # which reads this module for the map
    ranges = {p["id"]: p["may_change"] for p in sysmap.read(root)["parts"]}
    only = target(root, name)[0] if name else None
    out, none = [], []
    for i, e in targets.items():
        kind = "role" if backstage._is_role(e.get("spec") or {}) else i.split(":")[0]
        options, may = got.get(i, []), ranges.get(i, [])
        if only and i != only:
            continue
        if not (options or may or only):
            if kind in ("component", "role", "airesource"):
                none.append(str(e["metadata"]["name"]))
            continue
        out.append(f"{e['metadata']['name']} ({kind})")
        if only and e["metadata"].get("description"):
            out.append(f"  now: {hopper.clean(e['metadata']['description'], 500)}")
        for c in may:
            has = c.get("choices") and ", ".join(map(str, c["choices"])) or c.get("range") and "{:g} to {:g}".format(*c["range"])
            out.append(f"  range   {c['name']} in {c['file']}: {has or 'anything'}; now {c.get('value')}" if c.get("name") else f"  may change {c['file']}")
        for o in options:
            facts = ", ".join(x for x in (o["licence"], o["version"], o["date"]) if x)
            out.append(f"  option  {o['name']} [{o['stands']}]{f'  {facts}' if facts else ''}{'  ' + o['url'] if o['url'] else ''}")
            if only:
                out += [f"          {o['about']}"] if o["about"] else []
                out += [f"          - {x['says']}{'  <' + x['url'] + '>' if x['url'] else ''}" for x in o["evidence"]]
        if only and not options:
            out.append("  no options yet: `morphogen options find` looks for some")
    if none:
        out.append("no options and no ranges: " + ", ".join(none))
    return "\n".join(out) or "the map has no part or role"


def main(argv: list[str], root: Path) -> int:
    ap = argparse.ArgumentParser(prog="morphogen options", description=__doc__.split("\n\n")[0])
    finds = argv[:1] == ["find"]
    if finds:
        ap.prog += " find"
        ap.add_argument("part")
        ap.add_argument("--max", type=int, default=MOST, help=f"new options at most (default {MOST})")
        ap.add_argument("--no-author", action="store_true", help="choose by plain rules, and ask no model")
        ap.add_argument("--dry-run", action="store_true", help="search and show, write nothing")
    else:
        ap.add_argument("part", nargs="?")
    a = ap.parse_args(argv[1:] if finds else argv)
    try:
        if not finds:
            print(told(root, a.part))
            return 0
        ask = None if a.no_author else author(local_config(root))
        r = find(root, a.part, max(1, min(a.max, 20)), ask, write=not a.dry_run)
    except (OptionsError, rs.ResearchError, backstage.CatalogError) as e:
        print(f"morphogen: {e}", file=sys.stderr)
        return 2
    print(f"{r['part']}: asked {', '.join(r['catalogs'])} for {', '.join(repr(p) for p in r['asked'])}; {r['listed']} new, chosen by {r['chosen_by']}")
    for e in r["new"]:
        m = e["spec"]["morphogen"]
        print(f"  {e['metadata']['name']}  {m.get('licence', 'no licence found')}  {m.get('version', '')}  {m.get('date', '')}  {m['docs']['url']}\n"
              f"      {e['metadata']['description'][:200]}")
    for n in r["notes"]:
        print(f"  note: {n}")
    print(f"written to {' and '.join(r['wrote'])}: read it, keep what fits, commit" if r["wrote"] else "nothing written")
    return 0


def author(config: dict):
    """The model that `maintain:` names to read papers, to choose with; None when there is none."""
    c = hopper.settings(config)
    return hopper.Asker(c, c["usd"], time.time() + c["minutes"] * 60) if c.get("author") else None
