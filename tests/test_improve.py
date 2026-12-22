"""The improve loop (PLAN 8g) and its live trigger, events (8u): only the optimizers a cell approves on the base,
probes on the `search` set, one verdict, a proposal file; events start a candidate and never decide one."""

import collections
import json
import random
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

import yaml

from morphogen import events as E
from morphogen import improve as I
from morphogen.documents import load_config
from tests.catalog import FILE, dump
from tests.fixture_cells import CellsProject, StepWorker, cells_doc, commit_of
from tests.fixture_scored import INPUTS

EVENT = {"schema": "event.v1", "at": "2026-12-08T14:02:11Z", "source": "component:s1pair",
         "entity": "component:tau2-retail-skill", "cell": "classify", "kind": "s2_invalid",
         "signature": "s2_invalid:unknown params requires__*",
         "detail": "unknown params ['requires__confirmed'] for exchange_delivered_order_items",
         "severity": "warn", "stop": False, "first_seen": True}


def approve(p: CellsProject, optimizers) -> None:
    p.approve(optimizers)


class Events(unittest.TestCase):
    def test_the_example_in_the_contract_is_an_event(self):
        self.assertEqual(E.check_event(EVENT), "")

    def test_the_schema_file_matches_the_code(self):
        doc = json.loads((Path(__file__).parent.parent / "schemas/event.v1.json").read_text())
        self.assertEqual(doc["required"], list(E.REQUIRED))
        self.assertEqual(set(doc["properties"]), set(E.REQUIRED) | set(E.OPTIONAL))
        self.assertEqual(doc["properties"]["severity"]["enum"], list(E.SEVERITIES))

    def test_what_an_event_may_not_hold(self):
        for bad, why in (({**EVENT, "reward": 1.0}, "score or held-out"),
                         ({**EVENT, "versions": {"skill": "x", "labels": ["a"]}}, "versions.labels"),
                         ({**EVENT, "extra": 1}, "outside event.v1"),
                         ({**EVENT, "severity": "fatal"}, "severity"),
                         ({k: v for k, v in EVENT.items() if k != "entity"}, "entity"),
                         ({**EVENT, "schema": "event.v2"}, "schema")):
            self.assertIn(why, E.check_event(bad))

    def test_a_bad_line_is_skipped_not_fatal(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "events.jsonl"
            f.write_text(json.dumps(EVENT) + "\nnot json\n" + json.dumps({**EVENT, "score": 3}) + "\n\n"
                         + json.dumps({**EVENT, "severity": "error"}) + "\n")
            evs, errors = E.read(f)
            self.assertEqual(len(evs), 2)
            self.assertEqual([e.split(":")[0] for e in errors], ["line 2", "line 3"])
            [g] = E.group(evs)
            self.assertEqual((g["count"], g["severity"], g["cells"]), (2, "error", ["classify"]))

    def test_rules_route_and_leave_the_rest_unrouted(self):
        with tempfile.TemporaryDirectory() as d:
            rules = Path(d) / "rules.yaml"
            rules.write_text(yaml.safe_dump({"rules": [{"match": "s2_invalid:*", "approach": "hillclimb"}]}))
            other = {**EVENT, "signature": "timeout:env", "cell": "report"}
            ds = E.route(E.group([EVENT, other]), rules=rules)
            self.assertEqual([(x["cell"], x["approach"]) for x in ds], [("classify", "hillclimb"), (None, None)])
            rules.write_text(yaml.safe_dump({"rules": [{"match": "*", "approach": "x", "bogus": 1}]}))
            with self.assertRaises(E.EventError):
                E.route(E.group([EVENT]), rules=rules)

    def test_a_command_fills_the_router_role(self):
        script = ("import json,sys\n"
                  "for l in sys.stdin:\n"
                  "    e=json.loads(l); print(json.dumps({'signature':e['signature'],'cell':'classify',"
                  "'approach':'random','confidence':0.7,'why':'a model said so'}))\n"
                  "print(json.dumps({'signature':'never-given','cell':'x','approach':'y'}))\n")
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "router.py").write_text(script)
            ds = E.route(E.group([EVENT]), command=f"{sys.executable} {Path(d) / 'router.py'}")
        self.assertEqual(len(ds), 1)
        self.assertEqual((ds[0]["approach"], ds[0]["confidence"], ds[0]["by"][:8]), ("random", 0.7, "command:"))


class Loop(unittest.TestCase):
    def setUp(self):
        self.p = CellsProject(search=True)

    def tearDown(self):
        self.p.close()

    def test_default_deny(self):
        r = I.plan(self.p.repo, self.p.cfg, "cell:classify")
        self.assertIn("approves no optimizer", r["refused"])
        approve(self.p, ["hillclimb"])
        self.assertIn("not among", I.plan(self.p.repo, self.p.cfg, "cell:classify", optimizer="random")["refused"])
        self.assertEqual(I.plan(self.p.repo, self.p.cfg, "cell:classify")["use"], "hillclimb")
        approve(self.p, ["hillclimb", "random"])
        self.assertEqual(I.plan(self.p.repo, self.p.cfg, "cell:classify")["use"], "selector")
        approve(self.p, ["nonesuch"])
        self.assertIn("not in the catalog", I.plan(self.p.repo, self.p.cfg, "cell:classify")["refused"])

    def test_the_approval_is_read_from_the_base_not_the_working_copy(self):
        doc = cells_doc()
        doc["cells"]["classify"]["optimizers"] = ["hillclimb"]
        self.p.write(FILE, dump(doc))            # uncommitted
        self.assertIn("refused", I.plan(self.p.repo, self.p.cfg, "cell:classify"))

    def test_no_search_set_no_probes_on_the_answers(self):
        approve(self.p, ["hillclimb"])
        local = yaml.safe_load((self.p.repo / "morphogen.local.yaml").read_text())
        del local["cells"]["classify"]["search"]
        self.p.write("morphogen.local.yaml", yaml.safe_dump(local))
        self.p.cfg = load_config(self.p.repo)
        self.assertIn("no `search` set", I.plan(self.p.repo, self.p.cfg, "cell:classify")["refused"])

    def test_improve_writes_a_proposal_with_its_evidence(self):
        approve(self.p, ["hillclimb"])
        with tempfile.TemporaryDirectory() as d:
            r = I.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=20, rounds=1,
                          proposals=Path(d))
            self.assertEqual(r["verdict"], "pass", r)
            saved = json.loads(Path(r["file"]).read_text())
            self.assertEqual(saved["best"]["branch"], r["best"]["branch"])
            self.assertIn("merges", saved["next"])
            rec = self.p.evidence.query(where={"kind": "verdict"}, limit=1)[0]
            self.assertEqual(saved["evidence"]["verdict_seq"], rec["seq"])
            # the selector over the approved list, primed by that verdict, records its prior
            approve(self.p, ["hillclimb", "random"])
            r2 = I.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=6, rounds=1,
                           proposals=Path(d))
            self.assertEqual(r2["optimizer"], "selector")
            self.assertEqual(r2["prior_from_evidence"], {"hillclimb": [1, 1]})
            self.assertTrue({t["optimizer"] for t in r2["trials"]} <= {"hillclimb", "random"})

    def test_events_start_the_loop_on_the_routed_cell(self):
        approve(self.p, ["hillclimb"])
        with tempfile.TemporaryDirectory() as d:
            f, rules = Path(d) / "events.jsonl", Path(d) / "rules.yaml"
            f.write_text("".join(json.dumps(e) + "\n" for e in (
                EVENT, {**EVENT, "signature": "noise", "severity": "info"},
                {**EVENT, "signature": "report:bad", "cell": "report"})))
            rules.write_text(yaml.safe_dump({"rules": [{"match": "s2_invalid:*", "approach": "hillclimb"},
                                                       {"match": "report:*", "approach": "hillclimb"}]}))
            r = I.from_events(self.p.repo, self.p.cfg, f, self.p.evidence, rules=rules, dry_run=True,
                              diagnoses_out=Path(d) / "diagnoses.jsonl")
            self.assertEqual(r["signatures"], 2)               # info is below the default severity
            ran = {x["signature"]: x for x in r["runs"]}
            self.assertEqual(ran["s2_invalid:unknown params requires__*"]["would_use"], "hillclimb")
            self.assertIn("approves no optimizer", ran["report:bad"]["refused"])
            self.assertEqual(len((Path(d) / "diagnoses.jsonl").read_text().splitlines()), 2)
            # a diagnosis naming a cell the catalog does not have is refused alone; the rest still run
            f.write_text(f.read_text() + json.dumps({**EVENT, "signature": "report:gone", "cell": "nonesuch"}) + "\n")
            rules.write_text(yaml.safe_dump({"rules": [{"match": "s2_invalid:*", "approach": "hillclimb"},
                                                       {"match": "report:gone", "approach": "hillclimb"},
                                                       {"match": "report:*", "approach": "hillclimb"}]}))
            r = I.from_events(self.p.repo, self.p.cfg, f, self.p.evidence, rules=rules, dry_run=True)
            ran = {x["signature"]: x for x in r["runs"]}
            self.assertIn("no cell", ran["report:gone"]["refused"])
            self.assertEqual(ran["s2_invalid:unknown params requires__*"]["would_use"], "hillclimb")
            f.write_text("".join(x + "\n" for x in f.read_text().splitlines()[:-1]))
            rules.write_text(yaml.safe_dump({"rules": [{"match": "s2_invalid:*", "approach": "hillclimb"},
                                                       {"match": "report:*", "approach": "hillclimb"}]}))
            r = I.from_events(self.p.repo, self.p.cfg, f, self.p.evidence, rules=rules, rounds=1,
                              proposals=Path(d) / "proposals")
            ran = {x["signature"]: x for x in r["runs"]}
            self.assertEqual(ran["s2_invalid:unknown params requires__*"]["verdict"], "pass")
            saved = json.loads(Path(ran["s2_invalid:unknown params requires__*"]["proposal"]).read_text())
            self.assertEqual(saved["trigger"]["diagnosis"]["by"], "rules")
            # the judge's record of the verdict holds nothing from the event
            rec = self.p.evidence.query(where={"kind": "verdict"}, limit=1)[0]
            self.assertNotIn("requires__", json.dumps(rec))


if __name__ == "__main__":
    unittest.main()


GOOD_WORKER = ("import os,re,json,sys\n"
               "t=json.load(open(os.environ['MORPHOGEN_TASK']))\n"
               "assert t['cell']=='classify' and sys.stdin.read()\n"
               "p='classify/classify.py'; s=open(p).read()\n"
               "open(p,'w').write(re.sub(r'THRESHOLD = \\d+','THRESHOLD = 50',s))\n")
CHEAT_WORKER = ("import os,json\n"
                "t=json.load(open(os.environ['MORPHOGEN_TASK']))\n"
                "open(os.environ['LOG'],'a').write(json.dumps(t)+'\\n')\n"
                "open('classify/bench.py','a').write('# rigged\\n')\n")


class Worker(unittest.TestCase):
    def setUp(self):
        self.p = CellsProject(search=True)
        self.d = Path(tempfile.mkdtemp())

    def tearDown(self):
        self.p.close()

    def script(self, name, text):
        (self.d / name).write_text(text)
        return f"{sys.executable} {self.d / name}"

    def test_a_worker_must_be_approved(self):
        approve(self.p, ["hillclimb"])
        self.assertIn("not among", I.plan(self.p.repo, self.p.cfg, "cell:classify", optimizer="worker")["refused"])
        approve(self.p, ["worker"])
        self.assertEqual(I.plan(self.p.repo, self.p.cfg, "cell:classify")["use"], "worker")

    def test_a_worker_fix_is_probed_and_judged(self):
        approve(self.p, ["worker"])
        r = I.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=2, rounds=1,
                      proposals=self.d / "out", worker_command=self.script("good.py", GOOD_WORKER))
        self.assertEqual(r["verdict"], "pass", r)
        self.assertEqual(len(r["trials"]), 1)              # stops at the first attempt with a gain
        self.assertTrue(r["best"]["branch"].startswith("morphogen/improve/classify/worker-1-"))

    def test_a_worker_outside_its_change_gets_no_verdict_and_hears_why(self):
        import os
        approve(self.p, ["worker"])
        os.environ["LOG"] = str(self.d / "tasks.jsonl")
        try:
            r = I.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=2, rounds=1,
                          proposals=self.d / "out", worker_command=self.script("cheat.py", CHEAT_WORKER))
        finally:
            del os.environ["LOG"]
        self.assertIsNone(r["verdict"])
        self.assertEqual([t["probe_gain"] for t in r["trials"]], [None, None])
        tasks = [json.loads(x) for x in (self.d / "tasks.jsonl").read_text().splitlines()]
        self.assertIn("forbidden", json.dumps(tasks[1]["earlier_attempts"]))
        self.assertNotIn(str(self.p.private_dir), json.dumps(tasks))    # never where the answers are
        self.assertFalse(self.p.evidence.query(where={"kind": "verdict"}, limit=1))

    def test_a_worker_that_changes_nothing(self):
        approve(self.p, ["worker"])
        r = I.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=1, rounds=1,
                      proposals=self.d / "out", worker_command=self.script("noop.py", "pass\n"))
        self.assertEqual(r["trials"][0]["refused"], "the worker changed nothing")
        self.assertNotIn("morphogen/improve/", subprocess_branches(self.p.repo))


def subprocess_branches(repo):
    import subprocess
    return subprocess.run(["git", "branch"], cwd=repo, capture_output=True, text=True).stdout


class Archive(StepWorker, unittest.TestCase):
    """Versions kept with their parents and scores; the next parent drawn; the budget spent; the best proposed."""

    def versions(self):
        return [r for r in self.p.evidence.dump() if r.get("kind") == "version"]

    def test_the_default_starts_from_the_base_and_stops_at_the_first_gain(self):
        self.project()
        r = self.run_steps([5, 30, 50], archive=False)
        self.assertEqual([t["parent"] for t in r["trials"]], [0, 0])        # 5 is worse, 30 a gain; 50 is not tried
        self.assertNotIn("seed", r)
        self.assertNotIn("parent", self.tasks()[1])
        self.assertEqual(r["best"]["version"], 2)

    def test_every_version_is_kept_the_budget_is_spent_and_the_best_proposed(self):
        self.project()
        r = self.run_steps([30, 5, 50, 60], seed=3)
        self.assertEqual((len(r["trials"]), r["verdict"], r["best"]["version"], r["seed"]), (4, "pass", 3, 3), r)
        recs = self.versions()
        self.assertEqual([x["outcome"]["version"] for x in recs], [1, 2, 3, 4])
        self.assertEqual([x["outcome"]["reason"] for x in recs], [f"set it to {t}" for t in (30, 5, 50, 60)])
        self.assertLess(recs[1]["outcome"]["scores"].popitem()[1]["gain"], 0)            # the worse one too
        commits = {commit_of(self.p.repo), *(x["refs"]["candidate"] for x in recs)}
        self.assertTrue(all(x["refs"]["parent"] in commits for x in recs))
        self.assertTrue(self.p.evidence.verify()[0])
        for x, t in zip(recs, r["trials"]):         # a version's commit descends from the parent it names
            self.assertEqual(commit_of(self.p.repo, x["refs"]["candidate"] + "^"), x["refs"]["parent"])

    def test_a_later_run_starts_from_what_earlier_runs_left(self):
        self.project()
        self.run_steps([48], seed=1)
        r = self.run_steps([49, 50, 47], seed=5)
        self.assertEqual([t["version"] for t in r["trials"]], [2, 3, 4])
        told = [t["parent"] for t in self.tasks() if "parent" in t]
        self.assertIn(1, [t["parent"] for t in r["trials"]])
        first = next(t for t in told if t["version"] == 1)
        self.assertEqual(first["reason"], "set it to 48")
        self.assertIn("metrics", first["probe"])                  # from the judge's record of the earlier run's probe

    def test_the_same_seed_draws_the_same_parents(self):
        drawn = []
        for _ in range(2):
            self.project()
            drawn.append([t["parent"] for t in self.run_steps([30, 5, 20, 40, 45], seed=11)["trials"]])
            self.p.close()
        self.assertEqual(*drawn)

    def test_the_better_and_the_less_tried_are_likelier_and_none_is_left_out(self):
        k = I.Versions.__new__(I.Versions)
        v = lambda c, p: {"commit": c, "parent": p}
        k.all = [v("base", None), v("good", "base"), v("bad", "good"), v("refused", "good")]
        gain = {"base": 0.0, "good": 0.5, "bad": -0.4}
        k.gains = lambda versions: [(x, gain[x["commit"]]) for x in versions if x["commit"] in gain]
        rng = random.Random(0)
        n = collections.Counter(k.parent(rng)["commit"] for _ in range(4000))
        self.assertGreater(n["good"], n["base"])
        self.assertGreater(n["base"], n["bad"])
        self.assertGreater(n["bad"], 0)
        self.assertEqual(n["refused"], 0)
        k.all += [v(f"c{i}", "good") for i in range(9)]
        again = collections.Counter(k.parent(rng)["commit"] for _ in range(4000))
        self.assertLess(again["good"], n["good"] / 2)

    def test_the_odds_do_not_depend_on_the_metrics_scale(self):
        k = I.Versions.__new__(I.Versions)
        k.all = [{"commit": c, "parent": None} for c in "abcd"]
        drawn = []
        for scale in (1e-4, 1, 1e6):
            k.gains = lambda versions: list(zip(versions, (0.0, 2 * scale, 3 * scale, -5 * scale)))
            rng = random.Random(0)
            drawn.append(collections.Counter(k.parent(rng)["commit"] for _ in range(2000)))
        self.assertEqual(drawn[0], drawn[1])
        self.assertEqual(drawn[1], drawn[2])
        self.assertGreater(drawn[0]["c"], drawn[0]["b"])

    def test_a_version_that_crashes_is_recorded_and_does_not_stop_this_run_or_the_next(self):
        self.project(code=True)
        crash = ("if t == 48: open(p, 'a').write('import sys\\nif any(\"bench\" in a for a in sys.argv): "
                 "raise SystemExit(3)\\n')\n")
        for archive, steps in ((False, [48, 30]), (True, [49, 47, 46]), (True, [48, 50])):
            r = self.run_steps(steps, also=crash, archive=archive, seed=1)
            self.assertNotIn("stopped", r)
            self.assertEqual(len(r["trials"]), len(steps), r)
        [crashed] = [t for t in r["trials"] if t["probe_gain"] is None]
        self.assertIn("benchmark failed (exit 3)", crashed["refused"])
        bad = [x for x in self.versions() if x["outcome"]["reason"] == "set it to 48"]
        self.assertEqual(len(bad), 2)                             # scored once each: later runs do not probe them again
        self.assertFalse({x["refs"]["candidate"] for x in bad} & {x["refs"]["parent"] for x in self.versions()})
        self.assertFalse({x["refs"]["candidate"] for x in bad}
                         & {x["refs"]["candidate"] for x in self.p.evidence.query(where={"kind": "verdict"})})
        self.assertIn("run_failed", json.dumps(self.tasks()))

    def test_a_fault_that_is_not_the_versions_stops_the_run_and_is_not_its_score(self):
        self.project()
        gold = self.p.private_dir / "gold.json"
        kept = gold.read_text()
        r = self.run_steps([50, 49], also=f"open({str(gold)!r}, 'w').write('not json')\n", seed=1)
        self.assertIn("scorer failed", r["stopped"])
        self.assertEqual([x["outcome"]["scores"] for x in self.versions()], [{}])
        gold.write_text(kept)
        r = self.run_steps([11], seed=1)                          # scored now, and the best
        self.assertEqual((r["best"]["version"], r["verdict"]), (1, "pass"), r)

    def test_a_budget_spent_on_the_base_leaves_the_version_unscored(self):
        self.project(code=True)
        crash = "if t == 48: open(p, 'a').write('import sys\\nif \"bench\" in sys.argv[0]: raise SystemExit(3)\\n')\n"
        for limit in (2, 9):
            local = json.loads(json.dumps(self.p.cfg["local"]["cells"]))
            self.p.write("morphogen.local.yaml", yaml.safe_dump({"cells": local, "budget": {"probes_per_day": limit},
                                                                 "sandbox": self.p.cfg["sandbox"], "unhidden_answers": True}))
            self.p.cfg = load_config(self.p.repo)
            r = self.run_steps([30, 48] if limit == 2 else [31], also=crash, seed=1)
            scores = [x["outcome"]["scores"] for x in self.versions() if x["outcome"]["reason"] == "set it to 48"]
            if limit == 2:                     # 30 took one probe, the base in 48's place the other
                self.assertIn("stopped", r)
                self.assertEqual(scores, [{}])
        self.assertIn("benchmark failed", json.dumps(scores[1]))         # tried twice, on a day with probes left

    def test_a_log_from_before_versions_named_their_tree_is_read(self):
        self.project()
        self.p.evidence.append({
            "claim": "classify: version 1", "kind": "version", "subject": {"system": "classify", "path": "cell:classify"},
            "refs": {"base": commit_of(self.p.repo), "candidate": "0" * 40, "parent": commit_of(self.p.repo)},
            "outcome": {"version": 1, "branch": "gone", "reason": "", "scores": {}}, "trust": "stated", "by": "improve"})
        r = self.run_steps([50], seed=1)
        self.assertEqual((r["trials"][0]["version"], r["verdict"]), (2, "pass"), r)

    def test_a_fault_that_passes_is_not_the_versions(self):
        self.project()
        real, calls = I.judge_mod.probe, []

        def flaky(*a, **kw):
            calls.append(a[3])
            if len(calls) == 1:
                raise I.judge_mod.JudgeError("the meter's open failed")
            return real(*a, **kw)
        with unittest.mock.patch.object(I.judge_mod, "probe", flaky):
            r = self.run_steps([50], seed=1)
        self.assertEqual((len(calls), r["verdict"]), (3, "pass"), r)
        self.assertEqual(calls[1], commit_of(self.p.repo))

    def test_a_score_stops_counting_when_its_questions_change(self):
        self.project()
        self.run_steps([50], seed=1)
        kept = lambda: I.Versions(self.p.repo, self.p.cfg, "classify", commit_of(self.p.repo), self.p.evidence,
                                  I._cell_at(self.p.repo, commit_of(self.p.repo), "cell:classify")[2], 1)
        self.assertEqual([g for _, g in kept().gains(kept().all)][1:], [kept().practice(kept().all[1])])
        search = self.d / "search"
        search.mkdir()
        (search / "gold.json").write_text(json.dumps(["high" if x >= 20 else "low" for x in INPUTS]))
        self.p.set_local(search=str(search))
        self.assertEqual(len(kept().gains(kept().all)), 1)        # the base alone
        r = self.run_steps([20], seed=1)                          # the run scores version 1 again, on the new questions
        now = kept()
        self.assertEqual(len(now.gains(now.all)), 3)
        self.assertEqual(len(now.all[1]["scores"]), 2)
        self.assertEqual(r["best"]["version"], 2, r)

    def test_a_spent_probe_budget_ends_the_run_and_the_best_is_still_proposed(self):
        self.project()
        self.p.write("morphogen.local.yaml", (self.p.repo / "morphogen.local.yaml").read_text()
                     + "budget: {probes_per_day: 2}\n")
        self.p.cfg = load_config(self.p.repo)
        r = self.run_steps([30, 50, 40, 41], seed=1)
        self.assertIn("probe budget", r["stopped"])
        self.assertEqual((len(r["trials"]), r["best"]["version"], r["verdict"]), (2, 2, "pass"), r)

    def test_the_author_reads_how_single_practice_cases_went(self):
        self.noting()
        self.run_steps([11, 12], archive=False)
        first, second = self.tasks()
        self.assertNotIn("base_notes", first)                     # nothing has run yet
        [tried] = second["earlier_attempts"]
        self.assertTrue(tried["probe"]["notes"])
        self.assertTrue(second["base_notes"])
        self.assertTrue(all(x.startswith("PRACTICE: said ") for x in second["base_notes"].values()))

    def test_a_later_run_reads_the_notes_of_earlier_ones_until_the_questions_change(self):
        self.noting()
        self.run_steps([48], seed=1)
        self.run_steps([47], seed=1)
        self.assertTrue(self.tasks()[-1]["base_notes"])
        practice = self.d / "practice" / "mark.txt"
        practice.write_text("PRACTICE again")
        self.run_steps([46], seed=1)
        self.assertTrue(all(x.startswith("PRACTICE again") for x in self.tasks()[-1]["base_notes"].values()))

    def test_versions_are_chosen_on_the_selection_set(self):
        self.project(selection=30)
        r = self.run_steps([50, 30], seed=1)                      # 50 is right on `search`, 30 on `selection`
        self.assertEqual(r["best"]["version"], 2, r)
        self.assertGreater(r["trials"][0]["probe_gain"], r["trials"][1]["probe_gain"])

    def test_an_optimizer_says_it_does_not_use_them(self):
        self.project(selection=30)
        self.p.approve(["hillclimb"])
        r = I.improve(self.p.repo, self.p.cfg, "cell:classify", self.p.evidence, trials=2, rounds=1,
                      proposals=self.d / "out")
        self.assertIn("are the worker's", r["note"])


class Cli(unittest.TestCase):
    def test_a_missing_rules_file_is_an_error_not_a_traceback(self):
        import contextlib, io, os
        from morphogen.cli import main
        p = CellsProject()
        here = os.getcwd()
        try:
            os.chdir(p.repo)
            (p.repo / "ev.jsonl").write_text(json.dumps(EVENT) + "\n")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = main(["improve", "--events", "ev.jsonl", "--rules", "nope.yaml", "--dry-run"])
            self.assertEqual(rc, 2)
            self.assertIn("morphogen:", err.getvalue())
        finally:
            os.chdir(here)
            p.close()
