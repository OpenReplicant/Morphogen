"""One decision handed to something cheaper (morphogen/distill.py): the program says the step, and refuses what comes before its time, cases that are in
both files, files that changed, and any look at the held-out cases before the trial. Nothing here touches the network or a model."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from morphogen import cli, distill
from morphogen import questions as qs

# answers by a word in the text; WORDS decides how well, MS how long it says it took
RUN = """import json, sys
rows = [json.loads(x) for x in open(sys.argv[1])]
words, ms = sys.argv[2].split(","), float(sys.argv[3])
print(json.dumps({"cases": {r["id"]: float(("yes" if any(w in r["text"] for w in words) else "no") == r["output"]) for r in rows}, "ms": ms, "memory_mb": 9}))
"""
DECISION = {"question": "Does it ask for a refund?", "input": ["text"], "allowedAnswers": ["yes", "no"], "right_when": "a refund was made"}


def rows(prefix, n=40):
    kinds = ("refund", "yes"), ("money back", "yes"), ("hello", "no"), ("thanks", "no")
    return [{"id": f"{prefix}{i}", "text": f"{prefix} {i} {kinds[i % 4][0]}", "output": kinds[i % 4][1]} for i in range(n)]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "run.py").write_text(RUN)
        self.put("practice", rows("p"))
        self.put("kept", rows("k"))
        self.d = distill.Distillation(self.root, "refund")

    def put(self, name, cases):
        (self.root / f"{name}.jsonl").write_text("".join(json.dumps(c) + "\n" for c in cases))

    def cmd(self, words, ms=5):
        return f"python3 run.py {{cases}} '{words}' {ms}"

    def write(self, **more):
        spec = {"decision": {**DECISION, "wrong_costs": "a mail", "at_most_ms": 100}, "measure": {"what": "right answers"},
                "examples": {"practice": {"file": "practice.jsonl"}, "held_out": {"file": "kept.jsonl"}, "labels_from": "written", "source": "this test"},
                "now": {"kind": "rule", "run": self.cmd("nothing")},
                "candidates": [{"name": "word", "kind": "rule", "run": self.cmd("refund")},
                               {"name": "both", "kind": "specialist", "run": self.cmd("refund,money", 20)}],
                "trial": {"p": 0.8, "because": "clear", "by": "a person", "cost_hours": 0.01}}
        for k, v in more.items():
            spec[k] = {**spec[k], **v} if isinstance(v, dict) and k in spec else v
        self.d.doc = {"apiVersion": "morphogen.dev/v1alpha1", "kind": "Distillation", "metadata": {"name": "refund"}, "spec": {k: v for k, v in spec.items() if v is not None}}
        self.d.write()

    def edit(self, fn):
        doc = yaml.safe_load(self.d.file.read_text())
        fn(doc["spec"])
        self.d.file.write_text(yaml.safe_dump(doc))

    def at(self, new=None):
        self.d.read()
        return distill.where(self.d, new)

    def refused(self, words, fn, *a):
        with self.assertRaisesRegex(ValueError, words):
            fn(*a)

    def measured(self, *which):
        for w in which or ("now", "word", "both"):
            distill.measure(self.d, w)

    def tried(self):
        name = distill.trial(self.d)
        q = qs.Questions(self.root)
        qs.run(q, name)
        return qs.answer(q, name)


class Way(Base):
    def test_from_the_decision_to_use(self):
        self.write()
        w = self.at()
        self.assertEqual((w["step"], w["then"]), (3, f"morphogen distill measure {self.root} refund now"))
        self.measured("now")
        self.assertEqual((self.at()["step"], self.at()["then"].split()[-1]), (4, "word"))
        self.measured("word", "both")
        s = self.d.read()
        self.assertEqual(s["candidates"][1]["measured"]["score"], 1.0)
        self.assertEqual(s["candidates"][1]["measured"]["memory_mb"], 9)
        self.assertEqual(distill.choose(s)[0]["name"], "both")
        self.assertEqual((self.at()["step"], self.at()["missing"]), (6, []))
        name = distill.trial(self.d)
        self.assertEqual(name, "distill-refund")
        self.assertIn("questions run", self.at()["then"])
        q = qs.Questions(self.root)
        self.assertIn("kept.jsonl", q.read(name)["spec"]["trial"]["now"])
        qs.run(q, name)
        self.assertIn("questions answer", self.at()["then"])
        self.assertEqual(qs.answer(q, name)["answers"]["both"]["result"], "holds")
        w = self.at()
        self.assertEqual((w["step"], len(w["missing"])), (7, 3))
        self.edit(lambda s: s.update(in_use={"share": 0.05, "by": "a person", "again_after": 200}))
        self.assertTrue(self.at(199)["ended"])
        self.assertIn("200 are enough", self.at(200)["missing"][0])
        self.assertEqual(distill.check(self.root), ([], 1))

    def test_each_step_names_what_it_lacks(self):
        self.assertEqual(distill.new(self.root, "refund"), self.d.file)
        self.assertEqual([m.split(":")[0] for m in self.at()["missing"]],
                         ["decision.question", "decision.input", "decision.allowedAnswers", "decision.right_when", "decision.wrong_costs", "decision.at_most_ms", "measure.what"])
        self.refused("it is there", distill.new, self.root, "refund")
        self.write(examples=None)
        self.assertEqual(self.at()["step"], 2)
        self.write(now=None)
        self.assertEqual((self.at()["step"], len(self.at()["missing"])), (3, 2))

    def test_the_decision_of_a_skill(self):
        f = self.root / "skills/desk/system1/decisions.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps({"refund": DECISION}))
        self.refused("no decision other; it has refund", distill.new, self.root, "other", "skills/desk")
        distill.new(self.root, "refund", "skills/desk")
        self.assertEqual(self.d.read()["decision"], {**DECISION, "skill": "skills/desk"})
        self.edit(lambda s: s["decision"].update(wrong_costs="x", at_most_ms=9) or s.update(measure={"what": "x"}))
        self.assertEqual(self.at()["step"], 2)
        f.write_text(json.dumps({"refund": {**DECISION, "question": "Another?"}}))
        self.refused("not as skills/desk has it now", self.at)

    def test_a_whole_task_needs_no_answer_of_the_list(self):
        for n in ("practice", "kept"):
            self.put(n, [{"id": r["id"], "text": r["text"], "needs": ["a"]} for r in rows(n)])
        self.write(examples={"answer": "needs", "whole_task": True})
        self.assertEqual(self.at()["step"], 3)
        self.write(examples={"answer": "gives", "whole_task": True})
        self.assertIn("do not say what is right", self.at()["missing"][0])


class Refusals(Base):
    def test_a_step_is_not_skipped(self):
        self.write()
        self.refused("waits for step 3", distill.measure, self.d, "word")
        self.refused("waits for step 3", distill.trial, self.d)
        self.measured("now", "word")
        self.refused("both.measured", distill.trial, self.d)
        self.write(decision={"at_most_ms": 100}, examples=None)
        self.refused("waits for step 2", distill.measure, self.d, "now")

    def test_one_kind_is_too_few(self):
        self.write(candidates=[{"name": "a", "kind": "rule", "run": self.cmd("a")}, {"name": "b", "kind": "rule", "run": self.cmd("b")}])
        self.measured("now", "a", "b")
        self.assertIn("1 kinds, 2 at least", self.at()["missing"][0])

    def test_a_case_in_both_files(self):
        self.put("kept", [*rows("k"), rows("p")[3]])
        self.write()
        self.assertIn("the case p3 is in both files", self.at()["missing"][0])
        self.put("kept", [*rows("k"), {**rows("p")[3], "id": "z", "text": "P 3  Thanks"}])
        self.assertIn("the case p3 is in both files", self.at()["missing"][0])
        self.refused("both files", distill.measure, self.d, "now")

    def test_an_answer_that_no_case_has(self):
        self.put("kept", [r for r in rows("k") if r["output"] == "yes"])
        self.write()
        self.assertIn("held_out: no case where no is right", self.at()["missing"][0])
        self.put("kept", [{**r, "output": "maybe"} for r in rows("k")])
        self.assertIn('"maybe" is not an allowed answer', self.at()["missing"][0])

    def test_what_was_fixed_and_changed(self):
        self.write()
        self.measured("now")
        self.put("kept", rows("k", 44))
        self.refused("examples.held_out: kept.jsonl changed", self.at)
        self.refused("changed", distill.measure, self.d, "word")
        self.assertEqual(len(distill.check(self.root)[0]), 1)
        self.put("kept", rows("k"))
        self.edit(lambda s: s["decision"].update(at_most_ms=1000))
        self.refused("changed since they were fixed", self.at)

    def test_a_look_at_the_held_out_cases(self):
        for bad in ("cat kept.jsonl; " + self.cmd("a"), "SET=kept " + self.cmd("a")):
            self.write(candidates=[{"name": "a", "kind": "rule", "run": bad}])
            self.refused("a.run: it names the held-out cases", self.at)
        self.write(candidates=[{"name": "a", "kind": "tuned-specialist", "run": self.cmd("a"), "make": "train kept.jsonl"}])
        self.refused("a.make: it names the held-out cases", self.at)
        self.write(now={"run": "python3 run.py practice.jsonl a 1"})
        self.refused("neither {cases} nor {set}", self.at)
        # by another way: what came out tells
        (self.root / "sly.sh").write_text("python3 run.py k*.jsonl refund 1  # {cases}")
        self.write(now={"run": "sh sly.sh {cases}"})
        self.refused("measured held-out cases", distill.measure, self.d, "now")
        self.assertNotIn("measured", self.d.read()["now"])

    def test_a_command_that_changed_is_measured_anew(self):
        self.write()
        self.measured()
        self.edit(lambda s: s["candidates"][0].update(run=self.cmd("money")))
        self.assertIn("word.measured", self.at()["missing"][0])
        self.edit(lambda s: s["now"].update(run=self.cmd("hello")))
        self.assertEqual(self.at()["step"], 3)

    def test_what_a_command_has_to_print(self):
        for out, words in (('{"cases": {"p1": 1}, "ms": 1}', "1 cases, which are not the 40"), ("nothing", "last line of JSON"),
                           (json.dumps({"cases": {r["id"]: 2 for r in rows("p")}, "ms": 1}), "from 0 to 1"),
                           (json.dumps({"cases": {r["id"]: 1 for r in rows("p")}}), "what a case took")):
            self.write(now={"run": f"echo '{out}' # {{cases}}"})
            self.refused(words, distill.measure, self.d, "now")


class Choice(Base):
    def test_nothing_beats_now(self):
        self.write(now={"run": self.cmd("refund,money")})
        self.measured()
        w = self.at()
        self.assertEqual(w["step"], 5)
        self.assertIn("nothing beats what answers now", w["missing"][0])
        self.refused("waits for step 5", distill.trial, self.d)

    def test_the_best_is_too_slow(self):
        self.write(decision={"at_most_ms": 10})
        self.measured()
        best, why = distill.choose(self.d.read())
        self.assertEqual(best["name"], "word")
        self.assertIn("10 is the most", why["both"])

    def test_cheaper_keeps_the_answers(self):
        self.write(decision={"aim": "cheaper"})
        self.assertIn("at_most_loss", self.at()["missing"][0])
        self.write(decision={"aim": "cheaper", "at_most_loss": 0.05}, now={"kind": "language-model", "run": self.cmd("refund,money", 90)})
        self.measured()
        best, why = distill.choose(self.d.read())
        self.assertEqual(best["name"], "both")
        self.assertIn("what answers now has 1.000", why["word"])
        got = self.tried()["answers"]["both"]
        self.assertEqual((got["result"], got["gain"], got["loses"]["mean"]), ("holds", 70, 0))
        self.assertEqual(self.at()["step"], 7)


class Trial(Base):
    def test_one_that_fails_is_kept_and_not_repeated(self):
        self.put("kept", [{**r, "output": "no" if r["output"] == "yes" else "yes"} for r in rows("k")])
        self.write()
        self.measured()
        self.assertEqual(self.tried()["answers"]["both"]["result"], "fails")
        w = self.at()
        self.assertTrue(w["ended"])
        self.assertIn("what answers now stays", w["notes"][-1])
        self.refused("held-out cases are for one", distill.trial, self.d)
        self.refused("its trial is fixed", distill.measure, self.d, "word")
        # and not under another name
        first, self.d = self.d, distill.Distillation(self.root, "refund-2")
        self.d.doc = yaml.safe_load(first.file.read_text())
        self.d.doc["metadata"]["name"] = "refund-2"
        for k in ("question", "choice", "at"):
            del self.d.doc["spec"]["trial"][k]
        self.d.write()
        self.refused("refund had its trial on these held-out cases", distill.trial, self.d)

    def test_a_choice_that_is_slow_there_has_not_held(self):
        (self.root / "slow.py").write_text(RUN.replace('"ms": ms', '"ms": 999 if "kept" in sys.argv[1] else ms'))
        self.write(candidates=[{"name": "both", "kind": "specialist", "run": "python3 slow.py {cases} refund,money 5"},
                               {"name": "word", "kind": "rule", "run": self.cmd("refund")}])
        self.measured()
        self.assertEqual(self.tried()["answers"]["both"]["result"], "holds")
        self.assertIn("fails (it took 999 ms", " ".join(self.at()["notes"]))

    def test_the_trial_has_to_measure_the_held_out_cases(self):
        (self.root / "same.sh").write_text("python3 run.py p*.jsonl refund,money 5")
        self.write(candidates=[{"name": "both", "kind": "specialist", "run": "sh same.sh {cases}"}, {"name": "word", "kind": "rule", "run": self.cmd("refund")}])
        self.measured()
        distill.trial(self.d)
        q = qs.Questions(self.root)
        qs.run(q, "distill-refund")
        self.assertEqual(qs.answer(q, "distill-refund")["answers"]["both"]["result"], "fails")
        self.assertTrue(self.at()["ended"])


class Command(Base):
    def said(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["distill", *args])
        return code, out.getvalue(), err.getvalue()

    def test_the_command_line(self):
        root = str(self.root)
        code, out, _ = self.said("new", root, "refund")
        self.assertEqual(code, 0)
        self.assertIn("step 1 of 7, decision", out)
        self.write()
        self.assertEqual(json.loads(self.said("next", root, "refund", "--json")[1])["step"], 3)
        code, out, _ = self.said("measure", root, "refund", "now")
        self.assertEqual(code, 0)
        self.assertIn('"score": 0.5', out)
        self.assertIn("then: morphogen distill measure", out)
        code, _, err = self.said("trial", root, "refund")
        self.assertEqual(code, 2)
        self.assertIn("waits for step 4", err)
        self.assertIn("1 decisions, all checks pass", self.said("check", root)[1])
        self.assertEqual(self.said("next", root, "Bad Name")[0], 2)


class Reads(unittest.TestCase):
    def test_a_trial_names_what_is_measured(self):
        t = {"reads": {"cases": "ms", "keeps": "cases"}, "keeps": {}}
        self.assertEqual(qs._cases('{"cases": {"a": 1, "b": 0}, "ms": 7}', qs._keys(t)),
                         {"cases": {"a": 7.0, "b": 7.0}, "keeps": {"a": 1.0, "b": 0.0}, "ms": 7.0})
        self.assertEqual((qs._keys({}), qs._keys({"keeps": {}})), (False, True))
        with self.assertRaises(qs.QuestionError):
            qs._cases('{"cases": 1, "ms": 7}', qs._keys(t))


if __name__ == "__main__":
    unittest.main()
