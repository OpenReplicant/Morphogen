"""Many ideas narrowed by a part's practice (morphogen/practice.py): the weak ones stop early, the good ones are put together one at a time, and
what is left is an offer that `propose` takes. No model, no network."""

import difflib
import json
import tempfile
import unittest
from pathlib import Path

import yaml

from morphogen import questions as qs
from morphogen.practice import before, practice, together

WORDS = "".join(f"{w}: 0\n" for w in "abcdef")
# twelve cases; `a` helps all, `b` helps all and hardly beside `a`, `c` helps on top, `d` harms, `e` helps and takes too long
SCORE = """import json, os, subprocess, sys
text = open("words.md").read()
if sys.argv[1] != "now":
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        open(t + "/words.md", "w").write(text)
        subprocess.run(["git", "apply", "--include=words.md", os.path.abspath(sys.argv[1])], cwd=t, check=True, env={**os.environ, "GIT_CEILING_DIRECTORIES": "/"})
        text = open(t + "/words.md").read()
v = {l[0]: float(l[2:]) for l in text.splitlines()}
n = round(12 * float(os.environ["MORPHOGEN_SHARE"]))
open("log", "a").write(f"{n}\\n")
gain = max(3 * v["a"], 2 * v["b"]) + v["c"] - v["d"] + 4 * v["e"]
print(json.dumps({"cases": {str(i): i + gain for i in range(n)}, "keeps": {str(i): 100 * v["e"] for i in range(n)}}))
"""


def patch(**new) -> str:
    text = "".join(f"{w}: {new.get(w, 0)}\n" for w in "abcdef")
    return "".join(difflib.unified_diff(WORDS.splitlines(True), text.splitlines(True), "a/words.md", "b/words.md"))


class Practice(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.q = qs.Questions(self.root)
        (self.root / "catalog-info.yaml").write_text(yaml.safe_dump({
            "apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader"},
            "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": "words.md"}}}))
        (self.root / "words.md").write_text(WORDS)
        (self.root / "score.py").write_text(SCORE)
        self.trial()

    def trial(self, **more):
        (self.root / "questions/trials").mkdir(parents=True, exist_ok=True)
        (self.root / "questions/trials/reader.yaml").write_text(yaml.safe_dump({
            "measure": "points", "better": "higher", "run": "MORPHOGEN_SHARE=1 python3 score.py", "practice": "python3 score.py", "shares": [0.25, 1], "rounds": 1, "cost_hours": 1,
            "keeps": {"measure": "seconds", "better": "lower", "at_most_loss": 1}, **more}))

    def ideas(self, **patches):
        return {"part": "reader", "answers": [{"name": n, "says": f"{n} it is", "p": 0.5, "because": "of this", "by": "x", "patch": p} for n, p in patches.items()]}

    def test_weak_ones_stop_and_good_ones_are_put_together(self):
        r = practice(self.q, "reader", self.ideas(harm=patch(d=1), first=patch(a=1), second=patch(b=1), third=patch(c=1), slow=patch(e=1), idle=patch(f=1), worse=patch(d=2)), at_once=3)
        self.assertEqual((r["together"], r["offered"], r["becomes"] - r["now"]), (["first", "third"], ["together", "first"], 4))
        t = r["tried"]
        self.assertEqual((t["slow"]["gains"]["0.25"], "seconds" in t["slow"]["out"]), (4, True))       # its limit counts on all cases
        self.assertEqual((t["harm"]["out"], t["harm"]["gains"]), ("stopped at 0.25 of the cases", {"0.25": -1}))
        self.assertIn("+0 on top", t["second"]["out"])
        self.assertEqual(json.loads((self.root / r["kept_in"] / "tried.json").read_text())["tried"], t)
        self.assertEqual({x["says"]: x["result"] for x in before(["reader"], self.root / "questions")}["idle it is"], "stopped at 0.25 of the cases")
        ran = (self.root / "log").read_text().split()
        self.assertEqual((ran.count("3"), ran.count("12")), (8, 8))        # now and seven on three cases; now, again, the four that were left and two on top on all

        # and what is left goes to the trial as any offer does
        name = qs.ask_person(self.q, "Can the reader do better?")
        qs.propose(self.q, name, {**r["offer"], "worth": {"hours_a_month": 1, "because": "x"}})
        qs.register(self.q, name)
        qs.run(self.q, name)
        self.assertEqual({n: a["result"] for n, a in qs.answer(self.q, name)["answers"].items()}, {"together": "holds", "first": "holds"})

    def test_an_idea_may_change_several_parts_where_the_trial_says_so(self):
        both = patch(a=1) + "--- a/other.md\n+++ b/other.md\n@@ -1 +1 @@\n-old\n+new\n"
        (self.root / "other.md").write_text("old\n")
        f = self.root / "catalog-info.yaml"
        f.write_text(f.read_text() + "---\n" + yaml.safe_dump({"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "writer"},
                                                               "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": "other.md"}}}))
        self.assertIn("outside what the cell may change", practice(self.q, "reader", self.ideas(both=both))["tried"]["both"]["out"])
        self.trial(parts=["writer"])
        r = practice(self.q, "reader", self.ideas(both=both))
        self.assertEqual(r["offered"], ["both"])
        name = qs.ask_person(self.q, "Do both together help?")
        qs.propose(self.q, name, r["offer"])
        self.assertNotIn("parts", self.q.read(name)["spec"]["trial"])
        self.trial(parts=["nobody"])
        with self.assertRaisesRegex(qs.QuestionError, "nobody"):
            practice(self.q, "reader", self.ideas(both=both))

    def test_nothing_better_offers_nothing(self):
        r = practice(self.q, "reader", self.ideas(harm=patch(d=1), idle=patch(f=1)))
        self.assertEqual((r["offer"]["answers"], r["together"]), ([], []))
        self.assertEqual(r["tried"]["idle"]["out"], "no better than what is there now")

    def test_one_that_is_refused_or_fails_does_not_stop_the_others(self):
        bad = patch(a=1).replace("words.md", "score.py")
        r = practice(self.q, "reader", self.ideas(outside=bad, broken=patch(a="x"), good=patch(a=1)))
        self.assertIn("refused", r["tried"]["outside"]["out"])
        self.assertIn("failed", r["tried"]["broken"]["out"])
        self.assertEqual(r["offered"], ["good"])

    def test_it_needs_a_practice_and_shares_that_end_with_all(self):
        self.trial(shares=[0.5])
        with self.assertRaisesRegex(qs.QuestionError, "shares"):
            practice(self.q, "reader", self.ideas(good=patch(a=1)))
        self.trial(practice=None)
        with self.assertRaisesRegex(qs.QuestionError, "names no `practice`"):
            practice(self.q, "reader", self.ideas(good=patch(a=1)))

    def test_lines_beside_each_other_go_together_and_the_same_line_does_not(self):
        both = together(self.root, [patch(a=1), patch(b=2), patch(f=3)])
        self.assertEqual([x for x in both.splitlines() if x[:1] == "+" and x[:3] != "+++"], ["+a: 1", "+b: 2", "+f: 3"])
        self.assertIsNone(together(self.root, [patch(a=1), patch(a=2)]))

    def test_two_that_only_add_at_one_place_stand_one_after_the_other(self):
        def adds(what):
            return f"--- a/words.md\n+++ b/words.md\n@@ -3,2 +3,3 @@\n c: 0\n+{what}\n d: 0\n"
        both = together(self.root, [adds("x: 1"), adds("y: 1"), patch(a=1)])
        self.assertEqual([x for x in both.splitlines() if x[:1] in "+-" and x[:3] not in ("+++", "---")], ["-a: 0", "+a: 1", "+x: 1", "+y: 1"])
        self.assertIsNone(together(self.root, [patch(c=1, d=1), adds("x: 1"), patch(c=2)]))


if __name__ == "__main__":
    unittest.main()
