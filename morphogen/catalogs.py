"""The catalogs that `morphogen options find` asks (docs/options.md): GitHub repositories, Hugging Face models and npm, each behind one function,
`search(phrase, task, get) -> candidates`, and for the facts that a search does not tell, GitHub releases, deps.dev and PyPI. PyPI has no search
API, so it is only asked about a package that deps.dev names.

What an answer holds is somebody else's text. It is cut, stripped and kept as words; only the fields named here are read, a source's address is built
here from a name of a checked form, and each fact comes with the piece of the answer that says it, cut out of what was fetched.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass, field

from .hopper import clean
from .quotes import find_quote

GITHUB = "https://api.github.com"
HUGGINGFACE = "https://huggingface.co"
NPM = "https://registry.npmjs.org"
DEPS = "https://api.deps.dev/v3"
PYPI = "https://pypi.org/pypi"
FOUND = 20              # of a search, that are looked at
OLD = 730               # days without a change, after which a repository is left out
REPO = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+")          # a repository's or a model's name
PACKAGE = re.compile(r"(@[a-z0-9~-][\w.~-]*/)?[a-z0-9~-][\w.~-]*", re.I)
POOR = re.compile(r"^awesome\b|\bawesome list\b|\bcurated list\b|\blist of\b|\bdeprecated\b|\bno longer maintained\b|\bnotebooks\b|\btutorials?\b|\bpapers\b|\bcourse\b", re.I)

Get = Callable[[str], "tuple[int, str]"]      # an address to (status, text)


class Unanswered(RuntimeError):
    pass


@dataclass
class Candidate:
    catalog: str
    id: str                 # the catalog's name for it
    name: str               # what it is called here
    url: str
    about: str
    used: int               # stars, or downloads: for the order within its catalog
    licence: str | None = None
    version: str | None = None
    date: str | None = None
    facts: list[tuple[str, str]] = field(default_factory=list)     # (the address fetched, the piece of its answer)


def _json(get: Get, url: str):
    status, text = get(url)
    if status != 200:
        raise Unanswered(f"{urllib.parse.urlsplit(url).netloc} " + (f"answered HTTP {status}" if status else "gave no answer"))
    try:
        return json.loads(text), text
    except (ValueError, RecursionError):
        raise Unanswered(f"{urllib.parse.urlsplit(url).netloc} gave no JSON") from None


def _items(text: str, key: str | None = None):
    """Each object of a list in a JSON text, the whole answer or its `key`, with its own piece of the text."""
    at = 0
    if key:
        m = re.search(rf'"{key}"\s*:\s*\[', text)
        at = m.end() if m else len(text)
    else:
        at = text.find("[") + 1 or len(text)
    decoder, gap = json.JSONDecoder(), re.compile(r"[\s,]*")
    while True:
        at = gap.match(text, at).end()
        if at >= len(text) or text[at] != "{":
            return
        item, end = decoder.raw_decode(text, at)
        yield item, text[at:end]
        at = end


def quote(text: str, key: str, value) -> str | None:
    """The piece of `text` that says `key` is `value`, as it stands there; a long one is cut at its end. None when it does not say so."""
    decoder = json.JSONDecoder()
    for m in re.finditer(rf'"{re.escape(key)}"\s*:\s*', text):
        try:
            got, end = decoder.raw_decode(text, m.end())
        except ValueError:
            continue
        if got == value and type(got) is type(value):
            return text[m.start():min(end, m.start() + 300)]
    return None


def _say(c: Candidate, url: str, text: str, piece: str | None) -> bool:
    """Keeps a fact, when the piece that says it is in what was fetched."""
    if piece and find_quote(piece, text)[0]:
        c.facts.append((url, " ".join("".join(x if x.isprintable() else " " for x in piece).split())))
        return True
    return False


def _day(value) -> str | None:
    m = re.match(r"\d{4}-\d{2}-\d{2}", str(value or ""))
    return m[0] if m else None


def _licence(value) -> str | None:
    value = str(value or "").strip()
    return value if re.fullmatch(r"[\w.+() -]{1,60}", value) and value.lower() not in ("noassertion", "other", "unknown", "non-standard") else None


def _version(value) -> str | None:
    value = str(value or "").strip()
    return value if re.fullmatch(r"[\w.+@/-]{1,60}", value) else None


def mentions(words: str, text: str) -> bool:
    """Whether each word is in the text as a word, one or many of it: a catalog's search also finds "embedded" for "embedding"."""
    return all(re.search(rf"(?<![a-z0-9]){re.escape(w.rstrip('s'))}(s|es)?(?![a-z0-9])", text.lower()) for w in words.lower().split())


# ------------------------------------------------------------------ search

def github(phrase: str, task, get: Get) -> list[Candidate]:
    """https://docs.github.com/en/rest/search/search#search-repositories, asked without a token: 10 searches a minute."""
    url = f"{GITHUB}/search/repositories?" + urllib.parse.urlencode({"q": f"{phrase} in:name,description,topics stars:>200 archived:false", "per_page": FOUND})
    _, text = _json(get, url)
    out, since = [], (dt.date.today() - dt.timedelta(days=OLD)).isoformat()
    for x, raw in _items(text, "items"):
        full, about = str(x.get("full_name") or ""), clean(x.get("description"), 300)
        topics = " ".join(t for t in x.get("topics") or [] if isinstance(t, str))
        if not REPO.fullmatch(full) or not about or x.get("archived") or x.get("fork") or str(x.get("pushed_at") or "") < since:
            continue
        if POOR.search(about) or POOR.search(full.split("/")[1]) or not mentions(phrase, f"{full} {about} {topics}"):
            continue
        stars = x.get("stargazers_count")
        c = Candidate("github", full, full.split("/")[1], f"https://github.com/{full}", about, stars if isinstance(stars, int) else 0)
        _say(c, url, text, quote(raw, "full_name", x.get("full_name")))
        _say(c, url, text, quote(raw, "description", x.get("description")))
        _say(c, url, text, quote(raw, "stargazers_count", stars))
        spdx = (x.get("license") or {}).get("spdx_id") if isinstance(x.get("license"), dict) else None
        if _licence(spdx) and _say(c, url, text, quote(raw, "spdx_id", spdx)):
            c.licence = spdx
        out.append(c)
    return sorted(out, key=lambda c: -c.used)


def huggingface(phrase: str, task, get: Get) -> list[Candidate]:
    """https://huggingface.co/docs/hub/api, `GET /api/models`, the most downloaded of the task's kind. Only for a task that is one of its kinds;
    where the part runs on llama.cpp, only GGUF files. Of one model's many conversions the most downloaded stands for all."""
    if not task or not task.pipelines:
        return []
    out: dict[str, Candidate] = {}
    for pipeline in task.pipelines:
        query = [("pipeline_tag", pipeline), ("sort", "downloads"), ("limit", FOUND), *([("filter", "gguf")] if task.gguf else []),
                 *(("expand[]", k) for k in ("downloads", "sha", "lastModified", "tags", "gated"))]
        url = f"{HUGGINGFACE}/api/models?" + urllib.parse.urlencode(query)
        _, text = _json(get, url)
        for x, raw in _items(text):
            ident, loads = str(x.get("id") or ""), x.get("downloads")
            tags = [t for t in x.get("tags") or [] if isinstance(t, str)]
            if not REPO.fullmatch(ident) or x.get("gated") or not isinstance(loads, int) or loads < 1000:
                continue
            base = next((t.rsplit(":", 1)[1] for t in tags if t.startswith("base_model:quantized:")), ident)
            key = re.sub(r"[-_.]gguf$", "", base.rsplit("/", 1)[-1], flags=re.I).lower()
            if key in out and out[key].used >= loads:
                continue
            about = f"A {pipeline} model on Hugging Face{', in GGUF files' if task.gguf else ''}{f', converted from {base}' if base != ident else ''}."
            c = Candidate("huggingface", ident, key, f"{HUGGINGFACE}/{ident}", clean(about, 300), loads)
            _say(c, url, text, quote(raw, "id", x.get("id")))
            _say(c, url, text, quote(raw, "downloads", loads))
            tag = next((t for t in tags if t.startswith("license:")), None)
            if tag and _licence(tag[8:]) and _say(c, url, text, json.dumps(tag) if json.dumps(tag) in raw else None):
                c.licence = tag[8:]
            sha = x.get("sha")
            if _version(sha) and _say(c, url, text, quote(raw, "sha", sha)):
                c.version = sha[:12]
            if _day(x.get("lastModified")) and _say(c, url, text, quote(raw, "lastModified", x.get("lastModified"))):
                c.date = _day(x["lastModified"])
            out[key] = c
    return sorted(out.values(), key=lambda c: -c.used)


def npm(phrase: str, task, get: Get) -> list[Candidate]:
    """https://github.com/npm/registry/blob/main/docs/REGISTRY-API.md, `GET /-/v1/search`."""
    url = f"{NPM}/-/v1/search?" + urllib.parse.urlencode({"text": phrase, "size": FOUND})
    _, text = _json(get, url)
    out = []
    for x, raw in _items(text, "objects"):
        p = x.get("package") if isinstance(x.get("package"), dict) else {}
        name, about = str(p.get("name") or ""), clean(p.get("description"), 300)
        loads = (x.get("downloads") or {}).get("monthly") if isinstance(x.get("downloads"), dict) else None
        words = " ".join(k for k in p.get("keywords") or [] if isinstance(k, str))
        if not PACKAGE.fullmatch(name) or not about or POOR.search(about) or not isinstance(loads, int) or loads < 1000 \
                or not mentions(phrase, f"{name} {about} {words}"):
            continue
        c = Candidate("npm", name, name, f"https://www.npmjs.com/package/{name}", about, loads)
        _say(c, url, text, quote(raw, "name", p.get("name")))
        _say(c, url, text, quote(raw, "description", p.get("description")))
        _say(c, url, text, quote(raw, "monthly", loads))
        if _licence(p.get("license")) and _say(c, url, text, quote(raw, "license", p.get("license"))):
            c.licence = p["license"]
        if _version(p.get("version")) and _say(c, url, text, quote(raw, "version", p.get("version"))):
            c.version = p["version"]
        if _day(p.get("date")) and _say(c, url, text, quote(raw, "date", p.get("date"))):
            c.date = _day(p["date"])
        out.append(c)
    return sorted(out, key=lambda c: -c.used)


CATALOGS = {"github": github, "huggingface": huggingface, "npm": npm}


# ------------------------------------------------------------------ what the search did not tell

def facts(c: Candidate, get: Get) -> None:
    """The licence, the version and its day of a repository, where they can be had: its latest release, else the package of its name that
    deps.dev ties to it (https://docs.deps.dev/api/v3/), for PyPI as PyPI tells it (https://docs.pypi.org/api/json/). What cannot be had is left out."""
    if c.catalog != "github":
        return
    project = urllib.parse.quote(f"github.com/{c.id.lower()}", safe="")
    if not c.licence:
        try:
            url = f"{DEPS}/projects/{project}"
            got, text = _json(get, url)
            if _licence(got.get("license")) and _say(c, url, text, quote(text, "license", got["license"])):
                c.licence = got["license"]
        except Unanswered:
            pass
    try:
        url = f"{GITHUB}/repos/{c.id}/releases/latest"
        got, text = _json(get, url)
        if _version(got.get("tag_name")) and _say(c, url, text, quote(text, "tag_name", got["tag_name"])):
            c.version = got["tag_name"]
            if _day(got.get("published_at")) and _say(c, url, text, quote(text, "published_at", got["published_at"])):
                c.date = _day(got["published_at"])
            return
    except Unanswered:
        pass
    try:
        _package(c, project, get)
    except Unanswered:
        pass


def _package(c: Candidate, project: str, get: Get) -> None:
    got, _ = _json(get, f"{DEPS}/projects/{project}:packageversions")

    def plain(s):
        return re.sub(r"[-_.]+", "-", s.lower())
    keys = (v.get("versionKey") or {} for v in got.get("versions") or [] if v.get("relationType") == "SOURCE_REPO")
    found = next(((k["system"], k["name"]) for k in keys
                  if k.get("system") in ("PYPI", "NPM") and PACKAGE.fullmatch(str(k.get("name"))) and plain(k["name"]) == plain(c.name)), None)
    if not found:
        return
    system, name = found
    if system == "PYPI":
        url = f"{PYPI}/{urllib.parse.quote(name, safe='')}/json"
        got, text = _json(get, url)
        info = got.get("info") or {}
        if _version(info.get("version")) and _say(c, url, text, quote(text, "version", info["version"])):
            c.version = info["version"]
            sent = next((f.get("upload_time_iso_8601") for f in got.get("urls") or []), None)
            if _day(sent) and _say(c, url, text, quote(text, "upload_time_iso_8601", sent)):
                c.date = _day(sent)
        if not c.licence:
            key = "license_expression" if info.get("license_expression") else "license"
            if _licence(info.get(key)) and _say(c, url, text, quote(text, key, info[key])):
                c.licence = info[key]
        return
    url = f"{DEPS}/systems/npm/packages/{urllib.parse.quote(name, safe='')}"
    got, text = _json(get, url)
    for v, raw in _items(text, "versions"):
        number = (v.get("versionKey") or {}).get("version")
        if v.get("isDefault") and _version(number) and _say(c, url, text, quote(raw, "version", number)):
            c.version = number
            if _day(v.get("publishedAt")) and _say(c, url, text, quote(raw, "publishedAt", v["publishedAt"])):
                c.date = _day(v["publishedAt"])
