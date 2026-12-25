"""What each part of a map still lacks (morphogen/parts.py), and the two maps in demos/intake, checked with the commands. Offline."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from morphogen import parts
from morphogen.start import IMAGE
from tests.test_first_run import Base

ROOT = Path(__file__).resolve().parents[1]
DEMOS = ROOT / "demos/intake"
# it reads "Inv. R 2416" and "2416" as well as "R2416"
AUTHOR = r"""#!/bin/sh
cat > /dev/null; ls -A > "$SEEN/files"
[ -e "$SEEN/second" ] && { echo "nothing more"; exit 0; }
touch "$SEEN/second"
sed 's/if inv\["number"\] in line\["text"\]:/if inv["number"][1:] in line["text"]:/' match.py > new && mv new match.py
echo '{"part": "matcher", "name": "number-without-r", "says": "Many write the number without its R", "p": 0.8, "because": "The texts show it."}'
"""


class Lacks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "reader.md").write_text("x")

    def check(self, trial=None, notes=None, description="finds things", **rules):
        e = {"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader", "annotations": {
            f"morphogen.dev/{k}": v for k, v in (notes or {}).items()}, **({"description": description} if description else {})},
            "spec": {"type": "library", "lifecycle": "experimental", "owner": "me", "morphogen": rules}}
        (self.root / "catalog-info.yaml").write_text(yaml.safe_dump(e))
        shutil.rmtree(self.root / "questions", ignore_errors=True)
        if trial:
            (self.root / "questions/trials").mkdir(parents=True)
            (self.root / "questions/trials/reader.yaml").write_text(yaml.safe_dump(trial))
        return parts.check(self.root / "catalog-info.yaml")

    def kinds(self, *a, **kw):
        return sorted(f.kind for f in self.check(*a, **kw)["findings"])

    GOAL = {"measure": "seconds", "better": "lower", "target": 60, "now": 57.5}
    TRIAL = {"measure": "seconds", "better": "lower", "run": "sh x"}
    SAID = {"evidence": 'measured | sh all.sh | "median 57.5 s"', "assumptions": "A minute is 60 seconds."}

    def test_nothing_is_missing(self):
        r = self.check(self.TRIAL, self.SAID, goal=self.GOAL, change="reader.md")
        self.assertEqual(r["findings"], [])
        [p] = r["parts"]
        self.assertEqual((p["trial"], p["goal"]["now"], p["missing"]), ("questions/trials/reader.yaml", 57.5, []))

    def test_a_trial_that_leaves_its_measure_to_the_goal(self):
        self.assertEqual(self.kinds({"run": "sh x"}, self.SAID, goal=self.GOAL, change="reader.md"), [])
        self.assertIn("part-no-trial", self.kinds({"run": "sh x"}, self.SAID, change="reader.md"))

    def test_each_of_the_four(self):
        self.assertEqual(self.kinds(description=None, change="reader.md"), ["part-no-goal", "part-no-purpose", "part-no-trial"])
        self.assertEqual(self.kinds(self.TRIAL, self.SAID, goal=self.GOAL), ["part-no-change"])
        self.assertEqual(self.kinds(self.TRIAL, self.SAID, goal=self.GOAL, change="raeder.md"), ["part-no-file"])
        for change in ({"change": "new/**"}, {}):       # not built, or people working by hand: there is no file yet
            self.assertEqual(self.kinds(None, self.SAID, goal=self.GOAL, no_trial="not built", **change), [])

    def test_a_number_that_nobody_said(self):
        self.assertEqual(self.kinds(self.TRIAL, goal=self.GOAL, change="reader.md"), ["part-no-source"] * 2)
        no_target = {"measure": "seconds", "better": "lower"}
        self.assertEqual(self.kinds(self.TRIAL, goal=no_target, change="reader.md"), ["part-no-target"])
        self.assertEqual(self.kinds(self.TRIAL, {"questions": "How long may it take?"}, goal=no_target, change="reader.md"), [])
        r = self.check(self.TRIAL, {"assumptions": "Many.\nNo target: she named a time, not how often. It can wait."}, goal=no_target, change="reader.md")
        self.assertEqual((r["findings"], r["parts"][0]["goal"]["target"]), ([], "No target: she named a time, not how often. It can wait."))
        self.assertEqual(self.kinds(self.TRIAL, {"assumptions": "She has no target."}, goal=no_target, change="reader.md"), ["part-no-target"])
        # the line that is cited is no source
        self.assertEqual(self.kinds(self.TRIAL, {"evidence": 'stated | a.md:L60 | "fast"', "questions": "?"},
                                    goal={**no_target, "target": 60}, change="reader.md"), ["part-no-source"])

    def test_numbers_as_people_write_them(self):
        for text, n in (("15 % against 21 %", 0.15), ("5 percent", 0.05), ("1,250 a year", 1250), ("0,5 s", 0.5), ("1.250,75 euro", 1250.75), ("-3 degrees", -3)):
            self.assertIn(n, parts._numbers(text), text)
        self.assertEqual(parts._numbers("R2416 is one"), set())

    def test_a_trial_that_does_not_fit(self):
        for trial, none in (({**self.TRIAL, "better": "higher"}, None), ({"measure": "seconds", "better": "lower"}, None), (self.TRIAL, "there is none")):
            self.assertEqual(self.kinds(trial, self.SAID, goal=self.GOAL, change="reader.md", **({"no_trial": none} if none else {})), ["part-no-trial"])

    def test_the_kpi_file_takes_its_limit_from_the_goal(self):
        kpi = {"select": {"field": "kind", "eq": "cell.request"}, "aggregate": {"op": "p50", "field": "duration_us"}, "window_s": 86400, "hold_s": 0}
        self.check(goal={**self.GOAL, "kpi": kpi}, change="reader.md")
        self.assertEqual(parts.kpis(self.root / "catalog-info.yaml"), {"patterns": [{"name": "reader", "about": "reader", **kpi, "threshold": {"gt": 60}}]})
        self.check(goal={"measure": "x", "better": "higher", "target": 0.9, "kpi": {**kpi, "about": "assistant"}}, change="reader.md")
        [p] = parts.kpis(self.root / "catalog-info.yaml")["patterns"]
        self.assertEqual((p["about"], p["threshold"]), ("assistant", {"lt": 0.9}))
        self.check(goal={"measure": "x", "better": "higher", "kpi": kpi}, change="reader.md")
        self.assertEqual(parts.kpis(self.root / "catalog-info.yaml"), {"patterns": []})


class Demos(Base):
    def json(self, cmd, cwd):
        return json.loads(self.sh(cmd, cwd))

    def repo(self, name):
        d = self.t / name
        shutil.copytree(DEMOS / name, d, ignore=shutil.ignore_patterns("__pycache__"))
        self.sh("git init -q -b main && git add . && git commit -q -m x", d)
        return d

    def test_both_maps_have_all_four_things_and_few_questions_in_order(self):
        for name, own in (("booking", {"bookings", "reminders", "job-finder", "booking-page"}), ("payments", {"matcher"})):
            r = self.json("morphogen structure check catalog-info.yaml", DEMOS / name)
            self.assertEqual({f["kind"] for f in r["findings"]}, {"untested"}, r["findings"])
            self.assertEqual({p["part"] for p in r["parts"]}, own)
            self.assertEqual([m for p in r["parts"] for m in p["missing"]], [])
            asks = [q["ask"] for q in r["questions"]]
            self.assertEqual([a.split(".")[0] for a in asks], [str(i) for i in range(1, len(asks) + 1)])
            self.assertLessEqual(len(asks), 5)
            self.assertEqual(r["evidence"]["claims"], r["evidence"]["held"] + r["evidence"]["unchecked"])

    def test_what_is_not_built_has_no_trial_and_status_says_what_to_ask(self):
        s = self.json("morphogen status", self.repo("booking"))
        self.assertIn("no part has a trial yet", s["next"])
        self.assertIn("1. How many of this year's booked repairs", s["next"])

    def test_maintain_goes_from_the_map_to_a_pull_request(self):
        d = self.repo("payments")
        s = self.json("morphogen status", d)
        self.assertIn("morphogen questions try . matcher", s["next"])
        self.assertIn("9 cases, 0.7302 in the mean", self.sh("morphogen questions try . matcher", d))      # the map's `now`
        author = self.t / "bin/author"
        author.write_text(AUTHOR.replace("$SEEN", str(self.seen)))
        author.chmod(0o755)
        (d / "morphogen.local.yaml").write_text(f'maintain: {{author: author, ideas: 1, hide: [months], sandbox: podman, sandbox_image: "{IMAGE}"}}\n')
        self.sh("printf 'morphogen.local.yaml\\n.morphogen/\\n' > .gitignore && gh repo create && morphogen ask 'How can more payments find their invoice?'"
                " && git add . && git commit -q -m x && git push -q origin main", d)
        self.assertIn("carries the questions on", self.json("morphogen status", d)["next"])
        said = []
        for _ in range(5):
            said.append(self.sh("morphogen maintain", d))
            if "https://forge/pr/1" in said[-1]:
                break
        self.assertIn("a change held: https://forge/pr/1", said[-1], said)
        self.assertNotIn("months", (self.seen / "files").read_text().split())


    def test_what_is_relied_on_is_no_interface_without_tests(self):
        r = self.json("morphogen structure check catalog-info.yaml", DEMOS / "booking")
        self.assertEqual(r["coverage"]["untested"], ["booking", "job", "reminder"])
        self.assertIn("resource:price-list", r["sources"])


class Questions(Base):
    def test_help(self):
        self.assertIn("morphogen questions try ", self.sh("morphogen questions --help", self.t))
        self.assertIn("usage", self.sh("morphogen questions try --help", self.t))


class Init(Base):
    def test_status_asks_no_run_of_what_maintain_measures(self):
        d = self.project()
        self.sh("morphogen init suggest.py --run 'python3 suggest.py {case}' --cases 'cases/*.txt' && git add . && git commit -q -m x", d)
        s = json.loads(self.sh("morphogen status", d))
        self.assertIn("morphogen questions try . suggest", s["next"])
        self.assertNotIn("has a `run`", s["next"])


if __name__ == "__main__":
    unittest.main()
