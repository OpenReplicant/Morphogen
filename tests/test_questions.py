"""The questions of the research loop (morphogen/questions.py): a breach asks once, what is broken comes first, a trial is
fixed before it runs, runs once, and is read by the rule that was fixed; what fails is kept, and the predictions are
scored. Nothing here touches the network or a model."""

import json
import tempfile
import unittest
from pathlib import Path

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
        self.assertEqual(name, "slow-answers-2026-12-23")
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
                         ["worth-it", "cheap-and-useless", "slow-answers-2026-12-23", "why", "better"])
        self.assertEqual(qs.rank(self.q)[2]["missing"], ["answers", "trial", "worth"])
        qs.register(self.q, "better")          # what is under way is finished first
        self.assertEqual(qs.rank(self.q)[0]["name"], "better")

    def test_names_stay_in_the_folder(self):
        for name in ("../x", "a/b", "", "A"):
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

    def test_a_gain_no_larger_than_two_runs_of_one_thing_differ_by_is_undecided(self):
        self.put(holds_if=None)
        doc = self.q.read("slow")
        del doc["spec"]["trial"]["now"]
        self.q.write(doc)
        sha = qs.register(self.q, "slow")
        arm = lambda x: {"cases": {str(i): x + i for i in range(6)}}
        for warm, want in ((8.5, "undecided"), (7.5, "holds")):      # against the mean of the two, 9.5
            f = self.q.root / "r.json"
            f.write_text(json.dumps({"registered": sha, "rounds": [{"arms": {"now": arm(10.5), "again": arm(8.5), "warm": arm(warm - 0.5)}}]}))
            doc = self.q.read("slow")
            doc["spec"].pop("result", None)
            self.q.write(doc)
            self.assertEqual(qs.answer(self.q, "slow", f)["answers"]["warm"]["result"], want)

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
        self.assertEqual((got["result"], got["failed"]), ("fails", "exit 3: no"))
        self.assertIn("exit 3", self.q.runs("slow")[0].read_text())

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
