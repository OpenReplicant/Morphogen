"""The improve loop (PLAN 8g) and its live trigger, events (8u): only the optimizers a cell approves on the base,
probes on the `search` set, one verdict, a proposal file; events start a candidate and never decide one."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from morphogen import events as E
from morphogen import improve as I
from morphogen.documents import load_config
from tests.catalog import FILE, dump
from tests.fixture import git
from tests.fixture_cells import CellsProject, cells_doc

EVENT = {"schema": "event.v1", "at": "2026-12-08T14:02:11Z", "source": "component:s1pair",
         "entity": "component:tau2-retail-skill", "cell": "classify", "kind": "s2_invalid",
         "signature": "s2_invalid:unknown params requires__*",
         "detail": "unknown params ['requires__confirmed'] for exchange_delivered_order_items",
         "severity": "warn", "stop": False, "first_seen": True}


def approve(p: CellsProject, optimizers) -> None:
    """Commit `optimizers:` on the classify cell to main (the base the loop reads)."""
    doc = cells_doc()
    doc["cells"]["classify"]["optimizers"] = optimizers
    p.write(FILE, dump(doc))
    git(p.repo, "add", FILE)
    git(p.repo, "commit", "-q", "-m", "approve optimizers")
    p.cfg = load_config(p.repo)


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
