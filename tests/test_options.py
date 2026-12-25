"""The options of each part and the search for more (morphogen/options.py, catalogs.py), on answers recorded from the catalogs and cut small
(fixtures/options). Nothing here touches the network or a model."""

import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import yaml

from morphogen import catalogs, constrained, maintain, options, quotes, research as rs, sysmap
from morphogen.project import Project
from tests.test_maintain import Base

RECORDED = Path(__file__).parent / "fixtures/options"


def recorded(name: str) -> str:
    return (RECORDED / name).read_text()


ANSWERS = {      # the start of an address -> what was answered
    "https://api.github.com/search/repositories": recorded("github_search.json"),
    "https://api.github.com/repos/huggingface/text-embeddings-inference/releases/latest": recorded("github_release.json"),
    "https://huggingface.co/api/models?pipeline_tag=feature-extraction": recorded("hf_feature.json"),
    "https://huggingface.co/api/models?pipeline_tag=sentence-similarity": recorded("hf_sentence.json"),
    "https://registry.npmjs.org/-/v1/search": recorded("npm_search.json"),
}


class Answer:
    def __init__(self, body: bytes):
        self.status, self.body = 200, body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=None):
        return self.body[:n]


class Catalogs:
    """Stands in for urlopen: the recorded answers, 404 for any other address; `asked` holds the addresses."""

    def __init__(self, answers=None):
        self.answers, self.asked = ANSWERS if answers is None else answers, []

    def __call__(self, req, timeout=None):
        url = req.full_url
        self.asked.append(url)
        for start, body in self.answers.items():
            if url.startswith(start):
                return Answer(body.encode())
        raise urllib.error.HTTPError(url, 404, "no", {}, None)


def entity(kind, name, spec, **metadata):
    return {"apiVersion": "backstage.io/v1alpha1", "kind": kind, "metadata": {"name": name, **metadata}, "spec": spec}


def part(name, about="", kind="service", **morphogen):
    spec = {"type": kind, "lifecycle": "experimental", "owner": "group:default/us", **({"morphogen": morphogen} if morphogen else {})}
    return entity("Component", name, spec, **({"description": about} if about else {}))


def option(name, fills, lifecycle="candidate", annotations=None, **morphogen):
    return entity("Component", name, {"type": "library", "lifecycle": lifecycle, "owner": "us", "morphogen": {"fills": fills, **morphogen}},
                  description=f"{name}.", **({"annotations": annotations} if annotations else {}))


EMBEDDER = part("embedder", "Qwen3 embedding on llama.cpp, for PRIVATE_DIR of someone. Secret plans.")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(mock.patch.object(catalogs, "OLD", 10 ** 5))     # the recorded days get old
        self.map(EMBEDDER)

    def map(self, *entities):
        (self.root / "catalog-info.yaml").write_text(yaml.safe_dump_all(entities))

    def write(self, path, text):
        (self.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.root / path).write_text(text)

    def find(self, name="embedder", answers=None, **kw):
        self.web = Catalogs(answers)
        return options.find(self.root, name, http=rs.Http(interval=0, opener=self.web, most=options.LARGEST), **kw)

    def found(self):
        return {e["metadata"]["name"]: e for e in yaml.safe_load_all((self.root / options.FILE).read_text())}


class Words(Case):
    def test_only_words_of_the_part_are_sent(self):
        self.find()
        sent = [urllib.parse.unquote_plus(u) for u in self.web.asked]
        self.assertFalse([u for u in sent for word in ("Qwen", "PRIVATE", "Secret", "someone") if word in u])
        self.assertIn("q=embeddings inference in:", sent[2])

    def test_what_is_asked_and_where(self):
        def need(*a, **kw):
            n = options.need(part(*a, **kw))
            return n.phrases, n.catalogs, n.chosen
        self.assertEqual(need("local-llm", "The chat model on llama.cpp"), (["llm inference"], ["huggingface", "github"], True))
        self.assertEqual(need("llm-relay", "The end of the way to a model server")[::2], (["llm relay"], False))
        self.assertEqual(need("parser", "Reads YAML", "library"), (["parser"], ["github", "npm"], False))
        self.assertEqual(need("memory", "The role: keep what was said.", "role", search="agent memory"), (["agent memory"], ["github"], True))
        self.assertEqual(need("x", search=['user:me "a:b" <c>'])[0], ["user me a b c"])
        self.assertEqual(need("embedded-thing", "Runs on an embedded board")[0], ["embedded thing"])
        self.assertTrue(options.need(EMBEDDER).task.gguf)


class Find(Case):
    def test_it_writes_candidates_with_a_quote_for_each_fact(self):
        r = self.find(most=10)
        self.assertEqual(r["wrote"], [options.FILE, "catalog-info.yaml"])
        got = self.found()
        self.assertEqual(sorted(got), ["embeddinggemma-2", "inference", "mxbai-embed-large-v1", "nomic-embed-text-v1-5", "text-embeddings-inference"])
        tei = got["text-embeddings-inference"]["spec"]
        self.assertEqual((tei["lifecycle"], tei["morphogen"]), ("candidate", {
            "fills": "component:default/embedder", "licence": "Apache-2.0", "version": json.loads(recorded("github_release.json"))["tag_name"],
            "date": json.loads(recorded("github_release.json"))["published_at"][:10],
            "docs": {"url": "https://github.com/huggingface/text-embeddings-inference"}}))
        mxbai = got["mxbai-embed-large-v1"]["spec"]["morphogen"]
        self.assertEqual((mxbai["licence"], len(mxbai["version"]), mxbai["docs"]["url"]),
                         ("apache-2.0", 12, "https://huggingface.co/mixedbread-ai/mxbai-embed-large-v1"))
        for e in got.values():
            lines = e["metadata"]["annotations"]["morphogen.dev/evidence"].splitlines()
            self.assertGreaterEqual(len(lines), 2)
            for line in lines:      # each quote is in what was fetched from the address beside it
                m = quotes.LINE.fullmatch(line)
                body = next(b for start, b in ANSWERS.items() if m[2].startswith(start))
                self.assertIn(m[3], body)
        self.assertEqual(len(Project.load(self.root).doc.cells), 1)        # an option is never a cell
        self.assertFalse([f for f in quotes.check(self.root / "catalog-info.yaml")["findings"]])

    def test_again_adds_nothing_and_keeps_what_was_changed(self):
        self.find(most=10)
        self.write(options.FILE, (self.root / options.FILE).read_text() + "# mine\n")
        before = (self.root / options.FILE).read_text(), (self.root / "catalog-info.yaml").read_text()
        r = self.find(most=10)
        self.assertEqual((r["new"], r["wrote"]), ([], []))
        self.assertEqual(before, ((self.root / options.FILE).read_text(), (self.root / "catalog-info.yaml").read_text()))

    def test_more_goes_to_the_same_file_with_one_location(self):
        self.find(most=1)
        self.find(most=1)
        self.assertEqual(len(self.found()), 2)
        self.assertEqual((self.root / "catalog-info.yaml").read_text().count("kind: Location"), 1)
        self.assertEqual(len(options.listing(self.root)["component:default/embedder"]), 2)

    def test_the_author_that_maintain_names_has_time_to_answer(self):
        """Its end is a time of the clock that constrained.py reads: with another one, no real model was ever asked."""
        ask = options.author({"maintain": {"author": "claude"}})
        out = json.dumps({"result": json.dumps({"keep": []}), "total_cost_usd": 0.01})
        with mock.patch.object(options.constrained.subprocess, "run", return_value=mock.Mock(stdout=out, stderr="", returncode=0)) as run:
            self.assertEqual(ask("fit", "the instructions", "the data"), {"keep": []})
        self.assertGreater(run.call_args.kwargs["timeout"], 60)

    def test_the_author_chooses_only_of_what_was_listed(self):
        class Ask:
            name = "stand-in"

            def __call__(self, step, system, text):
                self.text = text
                return {"keep": [{"id": "https://evil.example/x"}, {"id": "https://github.com/huggingface/text-embeddings-inference"}, {"id": 7}]}
        r = self.find(ask=Ask())
        self.assertEqual([e["metadata"]["name"] for e in r["new"]], ["text-embeddings-inference"])
        self.assertIn("stand-in", r["chosen_by"])

        def away(*a):
            raise constrained.Lost("no answer")
        away.name = "stand-in"
        self.map(EMBEDDER)
        (self.root / options.FILE).unlink()
        r = self.find(ask=away, most=2)
        self.assertEqual(len(r["new"]), 2)
        self.assertIn("plain rules", r["notes"][-1])

    def test_a_hostile_answer_is_only_words(self):
        bad = json.loads(recorded("github_search.json"))["items"][1]
        items = [dict(bad, full_name="a/b\nkind: System"), dict(bad, full_name="x/awesome", description="Awesome list of embeddings inference"),
                 dict(bad, full_name="x/old", archived=True),
                 dict(bad, full_name="x/y", description='embeddings inference <script>alert(1)</script>\n---\nkind: System " | "quoted',
                      license={"spdx_id": "MIT\nowner: me"})]
        r = self.find(answers={"https://api.github.com/search/": json.dumps({"items": items}), "https://huggingface.co/": "{"})
        self.assertEqual([e["metadata"]["name"] for e in r["new"]], ["y"])
        e = self.found()["y"]
        self.assertNotIn("<script>", e["metadata"]["description"])
        self.assertNotIn("\n", e["metadata"]["description"])
        self.assertNotIn("licence", e["spec"]["morphogen"])
        self.assertEqual([x["kind"] for x in yaml.safe_load_all((self.root / options.FILE).read_text())], ["Component"])

    def test_no_answer_or_too_much_is_a_note(self):
        r = self.find(answers={"https://api.github.com/search/": " " * (options.LARGEST + 1)})
        self.assertEqual((r["new"], r["wrote"]), ([], []))
        self.assertEqual(sorted({n.split(":")[0] for n in r["notes"]}), ["github", "huggingface"])
        self.assertFalse((self.root / "catalog").exists())

    def test_npm_for_a_library(self):
        self.map(part("vectors", kind="library", search="text embeddings"))
        r = self.find("vectors", answers={"https://registry.npmjs.org/": recorded("npm_search.json")})
        self.assertTrue(r["new"])
        m = r["new"][0]["spec"]["morphogen"]
        self.assertEqual(m["licence"], "MIT")
        self.assertTrue(m["version"] and m["date"] and m["docs"]["url"].startswith("https://www.npmjs.com/package/"))

    def test_without_a_release_the_package_of_its_name_tells(self):
        web = Catalogs({"https://api.deps.dev/v3/projects/github.com%2Fmichaelfeil%2Finfinity:": recorded("deps_versions.json"),
                        "https://api.deps.dev/v3/projects/": recorded("deps_project.json"), "https://pypi.org/pypi/infinity-emb/json": recorded("pypi.json")})
        c = catalogs.Candidate("github", "michaelfeil/infinity", "infinity-emb", "https://github.com/michaelfeil/infinity", "x", 1)
        catalogs.facts(c, options._get(rs.Http(interval=0, opener=web)))
        self.assertEqual((c.licence, c.version, c.date), ("MIT", "0.0.80", "2026-11-09"))
        self.assertEqual({urllib.parse.urlsplit(u).netloc for u, _ in c.facts}, {"api.deps.dev", "pypi.org"})

    def test_a_link_is_not_written_through(self):
        (self.root / "elsewhere").write_text("")
        (self.root / "catalog").mkdir()
        (self.root / options.FILE).symlink_to(self.root / "elsewhere")
        with self.assertRaises(options.OptionsError):
            self.find()
        self.assertEqual((self.root / "elsewhere").read_text(), "")


def question(name, of, answers, **spec):
    return yaml.safe_dump({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": name},
                           "spec": {"question": "Better?", "kind": "improve", "of": of, "asked": {"at": "2026-12-24T00:00:00Z", "because": "x"},
                                    "answers": [{"name": a, "says": a, "p": 0.5, "because": "y", "by": "z"} for a in answers], **spec}})


def result(**answers):
    put_in = answers.pop("put_in", None)
    return {"at": "2026-12-24T00:00:00Z", "run": "r", "answers": {k: {"result": v} for k, v in answers.items()}, **({"put_in": put_in} if put_in else {})}


class List(Case):
    def setUp(self):
        super().setUp()
        embed = "component:default/embedder"
        self.map(part("embedder", "Vectors."), part("memory", "The role: keep.", "role"), part("lone"),
                 *(option(n, "embedder", docs={"url": f"https://x.example/{n}"}) for n in ("new", "trial", "good", "bad", "once")),
                 option("taken", "embedder", lifecycle="experimental"),
                 option("recall", "component:default/memory", licence="MIT", version="2", docs={"url": "javascript:alert(1)"},
                        annotations={"morphogen.dev/evidence": 'stated | https://x.example | "it recalls"'}))
        self.write("questions/q-trial.yaml", question("q-trial", embed, ["trial"], registered={"at": "x", "sha256": "0" * 64}))
        self.write("questions/q-good.yaml", question("q-good", embed, ["good"], result=result(good="holds", put_in="good")))
        self.write("questions/q-bad.yaml", question("q-bad", embed, ["bad"], result=result(bad="fails")))
        self.write("questions/q-once.yaml", question("q-once", embed, ["once"], result=result(once="holds")))
        self.write("questions/q-once-again.yaml", question("q-once-again", embed, ["once"], result=result(once="fails")))
        self.write("questions/q-other.yaml", question("q-other", "component:default/lone", ["new"], result=result(new="holds")))

    def test_where_each_option_stands(self):
        got = options.listing(self.root)
        self.assertEqual({o["name"]: o["stands"] for o in got["component:default/embedder"]},
                         {"new": "found", "trial": "in trial", "good": "adopted", "bad": "turned down", "once": "turned down", "taken": "adopted"})
        recall = got["component:default/memory"][0]
        self.assertEqual((recall["licence"], recall["version"], recall["url"]), ("MIT", "2", None))
        self.assertEqual(recall["evidence"], [{"says": "stated: it recalls", "url": "https://x.example"}])

    def test_what_maintain_knows_of_a_branch(self):
        waits = {"q-new": {"of": "component:default/embedder", "answers": [{"name": "new"}], "result": result(new="holds", put_in="new"),
                           "pr": "https://forge/pr/1", "merged": False, "closed": False}}
        stands = lambda q: next(o["stands"] for o in options.listing(self.root, q)["component:default/embedder"] if o["name"] == "new")  # noqa: E731
        self.assertEqual(stands(waits), "in trial")
        self.assertEqual(stands({"q-new": dict(waits["q-new"], closed=True)}), "turned down")
        self.assertEqual(stands({"q-new": dict(waits["q-new"], merged=True)}), "adopted")

    def test_in_the_map_and_in_words(self):
        got = sysmap.read(self.root)
        parts = {p["name"]: p for p in got["parts"]}
        self.assertEqual((len(parts["embedder"]["options"]), parts["lone"]["options"]), (6, []))
        self.assertEqual([(r["name"], [o["name"] for o in r["options"]]) for r in got["roles"]], [("memory", ["recall"])])
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(options.main([], self.root), 0)
            self.assertEqual(options.main(["memory"], self.root), 0)
        for says in ("option  good [adopted]", "no options and no ranges: lone", "stated: it recalls  <https://x.example>"):
            self.assertIn(says, out.getvalue())


class Daily(Base):
    """`maintain` with `options: true`."""

    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(catalogs, "OLD", 10 ** 5), mock.patch.object(options, "INTERVAL", 0)):
            self.enterContext(p)
        self.web = Catalogs()
        self.enterContext(mock.patch("urllib.request.urlopen", self.web))
        self.enterContext(mock.patch.object(rs, "today", lambda: self.day))
        self.day = "2026-12-24"
        self.put({"catalog-info.yaml": yaml.safe_dump_all([part("embedder", "Embedding."), part("plain")])})
        self.commit()
        for f in self.work.glob("*.json"):
            f.unlink()

    def look(self, **settings):
        return self.step(options=True, author=None, **settings)

    def test_one_pull_request_a_day_and_none_while_one_waits(self):
        said = self.look()
        self.assertIn("options: 5 found for embedder: https://forge/pr/1", said)
        branch = "maintain/options-embedder-2026-12-24"
        self.assertEqual(sorted(self.changed(branch)), ["catalog-info.yaml", options.FILE])
        self.assertIn("https://huggingface.co/mixedbread-ai/mxbai-embed-large-v1", self.prs()[0]["body"])
        asked = len(self.web.asked)
        self.assertNotIn("options:", self.look())
        self.day = "2027-02-01"
        self.assertNotIn("options:", self.look())      # the pull request waits
        self.assertEqual((len(self.web.asked), len(self.prs())), (asked, 1))
        self.close()
        self.day = "2027-02-02"
        self.assertIn("none found for embedder", self.look())      # what was closed is not offered again
        self.assertEqual(len(self.prs()), 1)

    def test_off_unless_named_and_true_or_false(self):
        self.step(author=None)
        self.assertEqual(self.web.asked, [])
        with self.assertRaises(maintain.MaintainError):
            self.maintain(options="yes")


if __name__ == "__main__":
    unittest.main()
