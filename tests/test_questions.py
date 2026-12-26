"""The questions of the research loop (morphogen/questions.py): a breach asks once, what is broken comes first, a trial is
fixed before it runs, runs once, and is read by the rule that was fixed; what fails is kept, and the predictions are
scored. Nothing here touches the network or a model."""

import difflib
import json
import os
import random
import signal
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

from morphogen import questions as qs

ITEM = {"kind": "kpi.breach", "status": "breach", "began": "2026-12-23T18:03:13.000Z", "breaches": 1,
        "kpi": {"name": "slow-answers", "threshold": {"gt": 60}, "window_s": 86400},
        "observed": {"value": 220, "events": 1}, "evidence": {"ledger": "a.jsonl", "from": "x", "to": "y"}}


def emit(expr: str) -> str:
    """A command that prints cases: `i` is the case, `r` a number that differs from run to run."""
    return ("python3 -c \"import json,random; r=random.random; "
            f"print('noise'); print(json.dumps({{'cases': {{str(i): {expr} for i in range(12)}}}}))\"")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.q = qs.Questions(Path(self.tmp.name))

    def put(self, name="slow", kind="fix", p=0.7, now="10 + i + r() / 10", tries=None, worth=2.0, cost=1.0,
            holds_if={"at_least": 2}, better="lower", rounds=2, by="a person", **trial):
        tries = {"warm": "5 + i + r() / 10"} if tries is None else tries
        self.q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": name}, "spec": {
            "question": "Why?", "kind": kind, "asked": {"at": "2026-12-23", "because": "seen"},
            "worth": {"hours_a_month": worth, "because": "a guess"},
            "answers": [{"name": a, "says": "so", "p": p, "because": "of this", "by": by} for a in tries],
            "trial": {"measure": "s", "better": better, "now": emit(now), "tries": {a: emit(c) for a, c in tries.items()},
                      **({} if holds_if is None else {"holds_if": holds_if}), "rounds": rounds, "cost_hours": cost, **trial}}})
        return name

    def settle(self, name):
        qs.register(self.q, name)
        qs.run(self.q, name)
        return qs.answer(self.q, name)


class Asking(Base):
    def test_a_breach_asks_once(self):
        name = qs.ask(self.q, ITEM)
        self.assertEqual(name, "slow-answers-2026-12-23-1803")
        spec = self.q.read(name)["spec"]
        self.assertEqual(spec["kind"], "fix")
        self.assertEqual(spec["asked"]["evidence"]["ledger"], "a.jsonl")
        self.assertIsNone(qs.ask(self.q, {**ITEM, "breaches": 2}))
        with self.assertRaises(qs.QuestionError):
            qs.ask(self.q, {"kind": "something"})

    def test_a_person_asks_in_their_own_words(self):
        name = qs.ask_person(self.q, "Why is  the start slow?", kind="explain")
        self.assertEqual(name, "why-is-the-start-slow")
        spec = self.q.read(name)["spec"]
        self.assertEqual((spec["question"], spec["asked"]["because"]), ("Why is the start slow?", "a person asked"))
        self.assertIsNone(qs.ask_person(self.q, "why is the start slow"))
        long = qs.ask_person(self.q, "why " * 40)
        self.assertLessEqual(len(long), 50)
        self.assertEqual(qs.show(self.q, long)["state"], "open")
        with self.assertRaises(qs.QuestionError):
            qs.ask_person(self.q, "???")

    def test_what_is_broken_comes_first_then_what_an_answer_is_worth(self):
        self.put("better", kind="improve", worth=100)
        self.put("cheap-and-useless", worth=0.1, cost=0.1, p=0.5)
        self.put("worth-it", worth=20, cost=2, p=0.5)
        self.put("why", kind="explain")
        qs.ask(self.q, ITEM)
        self.assertEqual([r["name"] for r in qs.rank(self.q)],
                         ["worth-it", "cheap-and-useless", "slow-answers-2026-12-23-1803", "why", "better"])
        self.assertEqual(qs.rank(self.q)[2]["missing"], ["answers", "trial", "worth"])
        qs.register(self.q, "better")          # what is under way is finished first
        self.assertEqual(qs.rank(self.q)[0]["name"], "better")

    def test_a_name_has_the_minute_and_an_older_question_keeps_its_day(self):
        later = {**ITEM, "began": "2026-12-23T21:40:00.000Z"}
        old = "slow-answers-2026-12-23"
        self.put(old)
        doc = self.q.read(old)
        doc["spec"]["asked"]["because"] = f"kpi.breach since {ITEM['began']}: 220"
        self.q.write(doc)
        self.assertEqual((qs.named(ITEM, self.q), qs.ask(self.q, ITEM)), (old, None))
        self.assertEqual(qs.ask(self.q, later), "slow-answers-2026-12-23-2140")
        name = qs.ask(self.q, {**ITEM, "kpi": {**ITEM["kpi"], "name": "a very long name " * 9}})
        self.assertLessEqual(len(qs.again_name(name)), 63)

    def test_a_file_that_cannot_be_read_can_be_passed_over(self):
        self.put()
        (self.q.dir / "bad.yaml").write_text("a: [")
        with self.assertRaises(yaml.YAMLError):
            qs.rank(self.q)
        broken = []
        self.assertEqual(([r["name"] for r in qs.rank(self.q, broken)], len(broken)), (["slow"], 1))

    def test_where_a_ledger_is_on_this_machine_is_not_kept(self):
        name = qs.ask(self.q, {**ITEM, "evidence": {"ledger": "/srv/acme/ledger.jsonl", "from": "x"}})
        self.assertEqual(self.q.read(name)["spec"]["asked"]["evidence"], {"ledger": "ledger.jsonl", "from": "x"})

    def test_names_stay_in_the_folder(self):
        for name in ("../x", "a/b", "", "A", "a\n"):
            with self.assertRaises(qs.QuestionError):
                self.q.read(name)


class Proposing(Base):
    """An answer that is a change: a patch, within what the map lets change, tried by the part's own trial."""

    PATCH = "--- a/words.md\n+++ b/words.md\n@@ -1 +1 @@\n-long\n+short\n"

    def setUp(self):
        super().setUp()
        root = self.q.root
        (root / "catalog-info.yaml").write_text(yaml.safe_dump({
            "apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader"},
            "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": "words.md"}}}))
        (root / "words.md").write_text("long\n")
        (root / "other.md").write_text("long\n")
        (root / "questions/trials").mkdir(parents=True)
        (root / "questions/trials/reader.yaml").write_text(yaml.safe_dump(
            {"measure": "s", "better": "lower", "run": "sh t.sh", "rounds": 1, "cost_hours": 1}))
        (root / "t.sh").write_text("n=10; [ \"$1\" = now ] || n=5\n"
                                   "printf '{\"cases\": {\"1\": %s, \"2\": %s, \"3\": %s, \"4\": %s, \"5\": %s}}' $n $n $n $n $n\n")
        self.name = qs.ask(self.q, ITEM)

    def offer(self, patch=PATCH, part="reader", name="shorter"):
        return {"part": part, "answers": [{"name": name, "says": "so", "p": 0.5, "because": "of this", "by": "x", "patch": patch}]}

    def test_a_change_is_tried_by_the_parts_own_trial(self):
        self.assertEqual(qs.propose(self.q, self.name, self.offer()), [f"questions/changes/{self.name}/shorter.patch"])
        self.assertEqual((self.q.root / "words.md").read_text(), "long\n")
        s = qs.show(self.q, self.name)
        self.assertEqual((s["state"], s["trial"]["now"]), ("ready", "sh t.sh now"))
        self.assertEqual(self.settle(self.name)["answers"]["shorter"]["result"], "holds")
        with self.assertRaisesRegex(qs.QuestionError, "has its answers"):
            qs.propose(self.q, self.name, self.offer())

    def test_what_the_map_does_not_let_change_is_refused(self):
        new = "--- /dev/null\n+++ b/words2.md\n@@ -0,0 +1 @@\n+x\n"
        for patch, why in ((self.PATCH.replace("words", "other"), "other.md"), (self.PATCH + self.PATCH.replace("words", "other"), "other.md"),
                           (self.PATCH.replace("-long", "-else"), "does not apply"), ("hello", "not a patch"), (new, "no such file"),
                           (self.PATCH.replace("words.md", "../words.md"), "")):
            with self.assertRaisesRegex(qs.QuestionError, why):
                qs.propose(self.q, self.name, self.offer(patch))
        for bad in (self.offer(part="nothing"), self.offer(name="../x"), self.offer(name="now"), {"part": "reader", "answers": []}):
            with self.assertRaises(qs.QuestionError):
                qs.propose(self.q, self.name, bad)
        self.assertFalse((self.q.dir / "changes").exists())
        self.assertEqual(qs.show(self.q, self.name)["state"], "open")

    def goal(self, **goal):
        f = self.q.root / "catalog-info.yaml"
        e = yaml.safe_load(f.read_text())
        e["spec"]["morphogen"]["goal"] = goal
        f.write_text(yaml.safe_dump(e))

    def test_what_a_trial_leaves_out_is_as_in_the_goal(self):
        f = self.q.root / "questions/trials/reader.yaml"
        f.write_text(yaml.safe_dump({"run": "sh t.sh", "rounds": 1, "cost_hours": 1}))
        with self.assertRaisesRegex(qs.QuestionError, "measure"):
            qs.try_trial(self.q, "reader")
        self.goal(measure="seconds", better="lower", target=5)
        self.assertEqual({k: qs.try_trial(self.q, "reader")[k] for k in ("measure", "better")}, {"measure": "seconds", "better": "lower"})
        qs.propose(self.q, self.name, self.offer())
        t = qs.show(self.q, self.name)["trial"]
        self.assertEqual((t["measure"], t["better"]), ("seconds", "lower"))
        self.assertNotIn("target", t)

    def test_the_trials_own_measure_goes_before_the_goals(self):
        self.goal(measure="right answers in use", better="higher")
        got = qs.try_trial(self.q, "reader")
        self.assertEqual((got["measure"], got["better"]), ("s", "lower"))

    def test_a_breach_names_its_part_when_the_map_has_it(self):
        def of(cell):
            self.q.path(self.name).unlink()
            return qs.show(self.q, qs.ask(self.q, {**ITEM, "cell": cell})).get("of")
        self.assertEqual([of({"name": "reader"}), of({"name": "nobody"}), of(None)], ["component:default/reader", None, None])

    def test_a_change_to_another_part_than_the_one_that_broke_is_of_that_part(self):
        f = self.q.root / "catalog-info.yaml"
        e = yaml.safe_load(f.read_text())
        e2 = {**e, "metadata": {"name": "talker"}, "spec": {**e["spec"], "morphogen": {"change": "other.md"}}}
        f.write_text(yaml.safe_dump_all([e, e2]))
        self.q.path(self.name).unlink()
        qs.ask(self.q, {**ITEM, "cell": {"name": "talker"}})
        self.assertEqual(qs.show(self.q, self.name)["of"], "component:default/talker")
        qs.propose(self.q, self.name, self.offer())
        self.assertEqual(qs.show(self.q, self.name)["of"], "component:default/reader")

    def test_a_trial_is_tried_before_it_is_needed(self):
        self.assertEqual(len(qs.try_trial(self.q, "reader")["cases"]), 5)
        f = self.q.root / "questions/trials/reader.yaml"
        whole = f.read_text()
        for text, why in ((whole + "keeps: {measure: a, better: higher, at_most_loss: 0}\n", '"keeps"'), (whole + "round: 1\n", "round"),
                          (whole.replace("sh t.sh", "sh none.sh"), "exit"), ("better: lower\n", "no command")):
            f.write_text(text)
            with self.assertRaisesRegex(qs.QuestionError, why):
                qs.try_trial(self.q, "reader")
        self.assertFalse((self.q.dir / "runs").exists())

    def settings(self, *change, **more):
        (self.q.root / "catalog-info.yaml").write_text(yaml.safe_dump({
            "apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader"},
            "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": list(change), **more}}}))
        (self.q.root / "set.yaml").write_text("k: 1\nmode: slow\nsafe: true\n")

    def patched(self, old, new, file="set.yaml"):
        root = self.q.root
        text = (root / file).read_text()
        project = qs.Project.load(root)
        return qs._patched(self.q, project, project.resolve("reader"), "".join(difflib.unified_diff(
            text.splitlines(True), text.replace(old, new).splitlines(True), f"a/{file}", f"b/{file}")))

    def test_a_setting_stays_within_its_range_and_choices(self):
        self.settings("set.yaml:k in 0..10", "set.yaml:mode in [slow, fast]")
        for old, new, why in (("k: 1", "k: 10", None), ("mode: slow", "mode: fast", None), ("k: 1", "k: 999", "outside 0 to 10"), ("k: 1", "k: ten", "outside"),
                              ("k: 1", "k: true", "outside"), ("k: 1", "k: .nan", "outside"), ("mode: slow", "mode: off", "not one of"), ("k: 1", "# k", "outside"),
                              ("safe: true", "safe: false", "may change only")):
            if why:
                with self.assertRaisesRegex(qs.QuestionError, why):
                    self.patched(old, new)
            else:
                self.assertEqual(self.patched(old, new), ["set.yaml"])
        self.settings("set.yaml", keep="set.yaml:safe")
        self.assertEqual(self.patched("k: 1", "k: 999"), ["set.yaml"])
        with self.assertRaisesRegex(qs.QuestionError, "is to be kept"):
            self.patched("safe: true", "safe: false")

    def test_a_patch_deletes_no_file_and_can_be_taken_out(self):
        with self.assertRaisesRegex(qs.QuestionError, "deletes none"):
            qs.propose(self.q, self.name, self.offer("--- a/words.md\n+++ /dev/null\n@@ -1 +0,0 @@\n-long\n"))
        project = qs.Project.load(self.q.root)
        with self.assertRaisesRegex(qs.QuestionError, "does not apply"):
            qs._patched(self.q, project, project.resolve("reader"), self.PATCH, reverse=True)
        (self.q.root / "words.md").write_text("short\n")
        self.assertEqual(qs._patched(self.q, project, project.resolve("reader"), self.PATCH, reverse=True), ["words.md"])

    def test_a_new_file_only_where_one_explores_and_nowhere_else(self):
        (self.q.root / "catalog-info.yaml").write_text(yaml.safe_dump({
            "apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader"},
            "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": ["words.md", "way/**"]}}}))
        project = qs.Project.load(self.q.root)

        def patched(path, mode="100644", new=True, **kw):
            text = f"diff --git a/{path} b/{path}\nnew file mode {mode}\n--- /dev/null\n+++ b/{path}\n@@ -0,0 +1 @@\n+x\n"
            return qs._patched(self.q, project, project.resolve("reader"), text, new=new, **kw)
        self.assertEqual(patched("way/a/b.ex"), ["way/a/b.ex"])
        self.assertFalse((self.q.root / "way").exists())
        with self.assertRaisesRegex(qs.QuestionError, "only edits the text of files that are there"):
            patched("way/b.ex", new=False)
        (self.q.root / "out").symlink_to("/tmp")
        for path, why in (("new.md", "outside"), ("questions/trials/reader.yaml", "outside|no such|exists"), ("morphogen.local.yaml", "outside"), ("way/.gitattributes", "not a place"),
                          ("way/.git/hooks/pre-commit", "not a place|invalid path"), ("../way/x", "not a patch|not a place|invalid"), ("out/x", "not a place|outside")):
            with self.assertRaisesRegex(qs.QuestionError, why):
                patched(path)
        for mode in ("120000", "160000"):
            with self.assertRaisesRegex(qs.QuestionError, "or brings new ones"):
                patched("way/link", mode)
        (self.q.root / "way").mkdir()
        (self.q.root / "way/a.ex").write_text("mine\n")
        with self.assertRaisesRegex(qs.QuestionError, "does not apply"):        # it is there, and is not written over
            patched("way/a.ex")
        (self.q.root / "way/a.ex").write_text("x\n")
        self.assertEqual(patched("way/a.ex", reverse=True), ["way/a.ex"])       # and it can be taken out again
        with self.assertRaisesRegex(qs.QuestionError, "deletes none"):
            qs._patched(self.q, project, project.resolve("reader"), "--- a/way/a.ex\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n", new=True)

    def test_what_held_is_asked_once_more_by_itself(self):
        qs.propose(self.q, self.name, self.offer())
        self.settle(self.name)
        new = qs.again(self.q, self.name, "shorter")
        self.assertEqual((new, qs.again(self.q, self.name, "shorter")), (f"{self.name}-again", new))
        self.assertEqual(self.settle(new)["answers"]["shorter"]["result"], "holds")
        self.assertEqual(qs.check(self.q), [])
        self.put(qs.again_name("other"))
        doc = self.q.read(self.name)
        doc["metadata"]["name"] = "other"
        self.q.write(doc)
        with self.assertRaisesRegex(qs.QuestionError, "another question"):
            qs.again(self.q, "other", "shorter")

    def test_the_change_is_fixed_with_the_question(self):
        rel, = qs.propose(self.q, self.name, self.offer())
        qs.register(self.q, self.name)
        (self.q.root / rel).write_text(self.PATCH.replace("+short", "+other"))
        with self.assertRaisesRegex(qs.QuestionError, "not the change that was registered"):
            qs.run(self.q, self.name)
        self.assertTrue(qs.check(self.q))


class Fixed(Base):
    def test_nothing_runs_before_it_is_registered(self):
        self.put()
        with self.assertRaisesRegex(qs.QuestionError, "register it first"):
            qs.run(self.q, "slow")

    def test_what_was_registered_cannot_be_changed(self):
        self.put()
        qs.register(self.q, "slow")
        with self.assertRaisesRegex(qs.QuestionError, "registered at"):
            qs.register(self.q, "slow")
        f = self.q.path("slow")
        whole = f.read_text()
        for old, new in (("p: 0.7", "p: 0.99"), ("at_least: 2", "at_least: 1"), ("kind: fix", "kind: improve")):
            f.write_text(whole.replace(old, new))
            with self.assertRaisesRegex(qs.QuestionError, "changed since"):
                qs.run(self.q, "slow")
            self.assertTrue(qs.check(self.q))
        f.write_text(whole)
        self.assertEqual(qs.check(self.q), [])

    def test_it_runs_once_and_is_answered_once(self):
        self.put()
        self.settle("slow")
        with self.assertRaisesRegex(qs.QuestionError, "had its run"):
            qs.run(self.q, "slow")
        with self.assertRaisesRegex(qs.QuestionError, "answered at"):
            qs.answer(self.q, "slow")

    def test_a_prediction_after_the_run_is_refused(self):
        self.put()
        d = self.q.dir / "runs" / "slow"
        d.mkdir(parents=True)
        (d / "x.json").write_text("{}")
        with self.assertRaisesRegex(qs.QuestionError, "before them"):
            qs.register(self.q, "slow")
        self.assertTrue(qs.check(self.q))

    def test_a_run_of_something_else_does_not_count(self):
        self.put()
        qs.register(self.q, "slow")
        f = self.q.root / "r.json"
        f.write_text(json.dumps({"registered": "0" * 64, "rounds": [{}]}))
        with self.assertRaisesRegex(qs.QuestionError, "another registration"):
            qs.answer(self.q, "slow", f)

    def test_the_trial_tries_only_what_has_a_prediction(self):
        self.put()
        doc = self.q.read("slow")
        doc["spec"]["answers"][0]["name"] = "other"
        self.q.write(doc)
        with self.assertRaisesRegex(qs.QuestionError, "not among the answers"):
            qs.register(self.q, "slow")


class Answers(Base):
    def test_holds_fails_and_is_undecided(self):
        self.put(tries={"half": "5 + i + r() / 10", "nothing": "10 + i + r() / 10", "worse": "20 + i",
                        "near": "8 + i + (4 if i % 2 else -4)"})
        got = self.settle("slow")["answers"]
        self.assertEqual({k: v["result"] for k, v in got.items()},
                         {"half": "holds", "nothing": "fails", "worse": "fails", "near": "undecided"})
        self.assertAlmostEqual(got["half"]["gain"], 5, delta=0.2)
        self.assertEqual(self.q.read("slow")["spec"]["result"]["answers"], got)
        self.assertEqual(qs.rank(self.q), [])

    def test_any_gain_that_is_surely_one_holds_when_no_least_is_asked_for(self):
        self.put(holds_if=None, now="10 + i", tries={"a-little": "9.9 + i", "worse": "10.1 + i", "either": "10 + i + (1 if i % 2 else -1)"})
        got = self.settle("slow")["answers"]
        self.assertEqual({k: v["result"] for k, v in got.items()}, {"a-little": "holds", "worse": "fails", "either": "undecided"})

    def by_hand(self, rounds, **trial):
        """What the rule makes of these rounds, each {"now": ..., "again": ..., "warm": ...}: numbers, or cases with what they keep."""
        self.put(holds_if=None, **trial)
        doc = self.q.read("slow")
        del doc["spec"]["trial"]["now"]
        for k in ("registered", "result"):
            doc["spec"].pop(k, None)
        self.q.write(doc)
        sha = qs.register(self.q, "slow")
        f = self.q.root / "r.json"
        arm = lambda x: x if isinstance(x, dict) else {"cases": {str(i): x + i for i in range(6)}}
        f.write_text(json.dumps({"registered": sha, "rounds": [{"arms": {k: arm(v) for k, v in r.items()}} for r in rounds]}))
        return qs.answer(self.q, "slow", f)["answers"]["warm"]

    def test_a_gain_no_larger_than_two_runs_of_one_thing_differ_by_is_undecided(self):
        one = {"now": 10.5, "again": 8.5}               # their mean is 9.5; with one round a gain has to be many times what they differ by
        self.assertEqual([self.by_hand([{**one, "warm": 9.5 - g}])["result"] for g in (1, 5, 30, -30)], ["undecided", "undecided", "holds", "fails"])

    def test_what_a_whole_run_shares_is_no_gain(self):
        """Every case is faster in the run of the idea, and by as much in one of the two runs of what is there now."""
        rounds = [{"now": 10, "again": 12, "warm": 9.5}, {"now": 13, "again": 10, "warm": 11}, {"now": 11, "again": 12.5, "warm": 10}]
        got = self.by_hand(rounds)
        self.assertEqual(got["result"], "undecided")
        self.assertLess(got["from"], 0)
        self.assertEqual(self.by_hand([{**r, "warm": r["warm"] - 5} for r in rounds])["result"], "holds")

    def test_changes_that_do_nothing_seldom_hold(self):
        """Two of them, with noise in each case and in each run: in some 5 of 100 questions one holds, and hardly ever once more."""
        rng, n, once, twice = random.Random(3), 150, 0, 0

        def held(ideas):
            base = [100 + rng.gauss(0, 30) for _ in range(10)]

            def arm():
                shift = rng.gauss(0, 10)
                return {"cases": {str(i): b + shift + rng.gauss(0, 5) for i, b in enumerate(base)}}
            rounds = [{x: arm() for x in ("now", "again", "warm", *["other"] * (ideas - 1))} for _ in range(3)]
            swapped = [{**r, "warm": r.get("other")} for r in rounds] if ideas > 1 else []
            return any(self.by_hand(r)["result"] == "holds" for r in (rounds, swapped) if r)
        with mock.patch.object(qs, "DRAWS", 200):
            for _ in range(n):
                if held(2):
                    once += 1
                    twice += held(1)
        self.assertLessEqual(once, 0.1 * n)
        self.assertLessEqual(twice, 1)

    def test_what_is_lost_little_by_little_meets_a_floor(self):
        def rounds(now, idea, n=8):
            side = lambda ms, right: {"cases": {str(i): ms + i for i in range(n)}, "keeps": {str(i): r for i, r in enumerate(right(n))}}
            return [{"now": side(10, now), "again": side(10, now), "warm": side(5, idea)}]
        level = lambda v: lambda n: [v] * n
        keeps = {"measure": "right", "better": "higher", "at_most_loss": 0.02}
        self.assertEqual(self.by_hand(rounds(level(.81), level(.80)), keeps={**keeps, "at_least": .8})["result"], "holds")
        got = self.by_hand(rounds(level(.80), level(.79)), keeps={**keeps, "at_least": .8})
        self.assertEqual((got["result"], got["why"]), ("fails", "it leaves 0.79 of right, and 0.8 is the least"))
        self.assertEqual(self.by_hand(rounds(level(.20), level(.21)), keeps={**keeps, "better": "lower", "at_least": .2})["result"], "fails")

        some = lambda wrong: lambda n: [int(i >= wrong) for i in range(n)]
        few, many = (self.by_hand(rounds(level(1), some(1), n), keeps={**keeps, "at_most_loss": .15}) for n in (8, 40))
        self.assertEqual((few["result"], many["result"]), ("holds", "holds"))
        self.assertGreater(few["loses"]["to"], .15)                 # told, and with 8 cases no more can be asked
        many = self.by_hand(rounds(level(1), some(5), 40), keeps={**keeps, "at_most_loss": .15})
        self.assertEqual(many["result"], "undecided")
        self.assertIn("it may lose 0.2", many["why"])

    def test_higher_is_better_and_a_share(self):
        self.put(now="0.5", tries={"up": "0.7", "down": "0.3"}, better="higher", holds_if={"at_least_share": 0.2})
        got = self.settle("slow")["answers"]
        self.assertEqual((got["up"]["result"], got["up"]["gain"]), ("holds", 0.4))
        self.assertEqual(got["down"]["result"], "fails")

    def test_two_runs_of_one_thing_that_differ_say_nothing(self):
        self.put(now="100 * r()", tries={"warm": "0"}, rounds=1)
        out = self.settle("slow")
        self.assertIn("differ by as much", out["unsound"])
        self.assertEqual(out["answers"]["warm"]["result"], "undecided")
        self.assertEqual(qs.scores(self.q), {"settled": 0})

    def test_few_pairs_are_undecided_and_with_one_case_a_round_is_a_pair(self):
        one = "echo '{\"cases\": {\"a\": %d}}'"
        for rounds, want in ((3, "undecided"), (6, "holds")):
            name = self.put(f"one-{rounds}", rounds=rounds)
            doc = self.q.read(name)
            doc["spec"]["trial"].update(now=one % 10, tries={"warm": one % 5})
            self.q.write(doc)
            self.assertEqual(self.settle(name)["answers"]["warm"]["result"], want)

    def test_a_command_that_fails_is_kept_and_fails(self):
        self.put(timeout_s=20)
        doc = self.q.read("slow")
        doc["spec"]["trial"]["tries"]["warm"] = "echo no >&2; exit 3"
        self.q.write(doc)
        got = self.settle("slow")["answers"]["warm"]
        self.assertEqual((got["result"], got["failed"]), ("fails", "exit 3"))
        self.assertIn("exit 3", self.q.runs("slow")[0].read_text())

    def test_what_a_command_wrote_is_told_and_not_kept(self):
        self.put(rounds=1)
        doc = self.q.read("slow")
        doc["spec"]["trial"]["tries"]["warm"] = "echo a secret >&2; exit 3"
        self.q.write(doc)
        qs.register(self.q, "slow")
        said = []
        f = qs.run(self.q, "slow", said.append)
        self.assertIn("a secret", "".join(said))
        self.assertNotIn("a secret", f.read_text().replace(json.dumps(doc["spec"]["trial"]["tries"]["warm"]), ""))

    def test_a_command_that_hangs_is_ended_with_all_it_started(self):
        t0 = time.monotonic()
        got = qs._once("sleep 30 & sleep 30", self.q.root, 1)
        self.assertEqual(got["failed"], "no end in 1 s")
        self.assertLess(time.monotonic() - t0, 10)

    def test_what_is_not_cases_is_a_failure(self):
        for out in ("nothing", '{"cases": {}}', '{"cases": {"a": "1"}}', '{"cases": {"a": NaN}}', '{"cases": {"a": true}}', "[1]"):
            with self.assertRaises(qs.QuestionError):
                qs._cases(out)
        self.assertEqual(qs._cases('{"cases": {"a": 9}}\nx\n{"cases": {"a": 1}}\nbye'), {"cases": {"a": 1.0}})
        for out in ('{"cases": {"a": 1}}', '{"cases": {"a": 1}, "keeps": {"b": 1}}'):
            with self.assertRaises(qs.QuestionError):
                qs._cases(out, True)

    def test_what_is_faster_and_loses_right_answers_fails(self):
        def both(ms, right):
            return ("python3 -c \"import json; print(json.dumps({'cases': {str(i): %s for i in range(12)}, "
                    "'keeps': {str(i): %s for i in range(12)}}))\"" % (ms, right))
        self.put(tries={"good": "0", "wrong": "0", "silent": "5 + i"}, rounds=1,
                 keeps={"measure": "right answers", "better": "higher", "at_most_loss": 0.1})
        doc = self.q.read("slow")
        doc["spec"]["trial"]["now"] = both("10 + i", "1")
        doc["spec"]["trial"]["tries"].update(good=both("5 + i", "int(i > 0)"), wrong=both("1", "int(i > 2)"))
        self.q.write(doc)
        got = self.settle("slow")["answers"]
        self.assertEqual({k: v["result"] for k, v in got.items()}, {"good": "holds", "wrong": "fails", "silent": "fails"})
        self.assertAlmostEqual(got["good"]["loses"]["mean"], 1 / 12, places=5)
        self.assertIn("loses 0.25 of right answers", got["wrong"]["why"])

    def test_a_command_does_not_outlive_the_program_that_is_told_to_end(self):
        f = self.q.root / "pid"
        me = os.fork()
        if not me:
            try:
                qs._once(f"sleep 30 & echo $! > {f}; wait", self.q.root, 30)
            except SystemExit:
                os._exit(143)
            os._exit(0)
        until = time.monotonic() + 10
        while not (f.exists() and f.read_text().strip()) and time.monotonic() < until:
            time.sleep(0.02)
        os.kill(me, signal.SIGTERM)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(me, 0)[1]), 143)
        stat = Path("/proc", f.read_text().strip(), "stat")
        time.sleep(0.2)
        self.assertTrue(not stat.exists() or stat.read_text().split()[2] == "Z")

    def test_a_run_that_was_cut_off_goes_on(self):
        self.put(rounds=2)
        qs.register(self.q, "slow")
        once, done = qs._once, []

        def cut(*a):
            if len(done) == 4:
                raise KeyboardInterrupt
            done.append(a[0])
            return once(*a)
        qs._once = cut
        try:
            with self.assertRaises(KeyboardInterrupt):
                qs.run(self.q, "slow")
        finally:
            qs._once = once
        before = json.loads(self.q.runs("slow")[0].read_text())
        self.assertEqual([len(r["arms"]) for r in before["rounds"]], [3, 1])
        with self.assertRaisesRegex(qs.QuestionError, "not at its end"):
            qs.answer(self.q, "slow")
        qs.run(self.q, "slow")
        after = json.loads(self.q.runs("slow")[0].read_text())
        self.assertEqual(after["rounds"][0], before["rounds"][0])
        self.assertEqual([len(r["arms"]) for r in after["rounds"]], [3, 3])
        self.assertEqual(len(self.q.runs("slow")), 1)
        with self.assertRaisesRegex(qs.QuestionError, "had its run"):
            qs.run(self.q, "slow")

    def test_other_cases_cannot_be_compared(self):
        self.put()
        doc = self.q.read("slow")
        doc["spec"]["trial"]["tries"]["warm"] = "echo '{\"cases\": {\"0\": 1}}'"
        self.q.write(doc)
        self.assertIn("same cases", self.settle("slow")["answers"]["warm"]["failed"])

    def test_done_by_hand(self):
        self.put()
        doc = self.q.read("slow")
        del doc["spec"]["trial"]["now"]
        doc["spec"]["trial"]["tries"]["warm"] = "start it warm"
        self.q.write(doc)
        sha = qs.register(self.q, "slow")
        with self.assertRaisesRegex(qs.QuestionError, "by hand"):
            qs.run(self.q, "slow")
        arm = lambda x: {"cases": {str(i): x + i for i in range(6)}}
        f = self.q.root / "r.json"
        f.write_text(json.dumps({"registered": sha, "rounds": [{"arms": {"now": arm(9), "again": arm(9), "warm": arm(1)}}]}))
        self.assertEqual(qs.answer(self.q, "slow", f)["answers"]["warm"]["result"], "holds")


class Scores(Base):
    def test_the_predictions_are_scored_also_those_that_were_wrong(self):
        self.put("a", p=0.9, by="x")
        self.put("b", p=0.8, tries={"none": "10 + i"}, by="y")
        self.settle("a")
        self.settle("b")
        s = qs.scores(self.q)
        self.assertEqual((s["settled"], s["held"], s["said"], s["brier"]), (2, 1, 0.85, 0.325))
        self.assertEqual(s["bands"]["0.8-1.0"]["settled"], 2)
        self.assertEqual(s["by"]["y"]["brier"], 0.64)

    def test_each_chance_is_in_one_band(self):
        for i, p in enumerate((0.2, 0.4, 0.6, 0.8, 1.0)):
            self.put(f"q{i}", p=p)
            self.settle(f"q{i}")
        bands = qs.scores(self.q)["bands"]
        self.assertEqual({b: v["settled"] for b, v in bands.items()}, {"0.2-0.4": 1, "0.4-0.6": 1, "0.6-0.8": 1, "0.8-1.0": 2})


class Command(Base):
    def test_from_a_breach_to_an_answer(self):
        root = self.tmp.name
        f = Path(root) / "item.json"
        f.write_text(json.dumps(ITEM))
        self.assertEqual(qs.main(["ask", root, str(f)]), 0)
        self.put()
        for cmd in (["next", root], ["register", root, "slow"], ["run", root, "slow"], ["answer", root, "slow"],
                    ["scores", root], ["check", root]):
            self.assertEqual(qs.main(cmd), 0, cmd)
        self.assertEqual(qs.main(["run", root, "slow"]), 2)
        self.assertEqual(yaml.safe_load(self.q.path("slow").read_text())["spec"]["result"]["answers"]["warm"]["result"], "holds")


if __name__ == "__main__":
    unittest.main()
