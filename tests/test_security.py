"""What is unsafe (morphogen/security.py): the Rule of Two from the map alone, flaws from scanners' files as they were recorded (fixtures/security),
one report against another, and what becomes of a finding. Nothing here touches the network, a model or a scanner."""

import copy
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import yaml

from morphogen import questions as qs, security, sysmap
from morphogen.project import Project
from tests.test_maintain import Base as Maintained

RECORDED = Path(__file__).parent / "fixtures/security"
AGENT = "it reads the pages it finds\nit is given the person's notes\nit sends mail\nit has no way out\nask before each mail\n"
YES = {"untrusted_input": 'yes | agent.md | "reads the pages it finds"', "private_data": 'yes | agent.md | "given the person\'s notes"',
       "acts_outside": 'yes | agent.md | "sends mail"'}
NO_WAY_OUT = 'no | agent.md | "it has no way out"'


def part(name, says=None, kind="agent", inside=None):
    return {"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": name},
            "spec": {"type": kind, "owner": "us", **({"subcomponentOf": inside} if inside else {}), **({"morphogen": {"rule_of_two": says}} if says else {})}}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        (self.root / "agent.md").write_text(AGENT)

    def check(self, *entities, scans=()):
        (self.root / "catalog-info.yaml").write_text(yaml.safe_dump_all(entities))
        return security.check(self.root, scans)

    def ids(self, r):
        return [f["id"] for f in r["findings"]]

    def main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = security.main(list(argv), self.root)
        return code, out.getvalue() + err.getvalue()


class RuleOfTwo(Base):
    def test_all_three_is_a_finding_with_the_evidence_for_each(self):
        r = self.check(part("helper", YES))
        self.assertEqual(self.ids(r), ["rule-of-two:component:default/helper"])
        self.assertEqual([e["says"] for e in r["findings"][0]["evidence"]],
                         ['reads text that strangers can write (agent.md: "reads the pages it finds")',
                          'has private data (agent.md: "given the person\'s notes")', 'acts outside or changes something (agent.md: "sends mail")'])

    def test_two_are_enough(self):
        for gone in YES:
            r = self.check(part("helper", {**YES, gone: NO_WAY_OUT}))
            self.assertEqual((r["findings"], r["parts"][0]["stands"]), ([], "two at most"), gone)

    def test_what_is_not_said_or_not_shown_is_not_safe(self):
        self.assertEqual(self.ids(self.check(part("helper"))), ["rule-of-two-unknown:component:default/helper"])
        for no in (None, False, 'no | agent.md | "it never sends anything"', 'no | gone.md | "it has no way out"', 'no | https://example.com/x | "no way out"'):
            says = {**YES, "acts_outside": no}
            r = self.check(part("helper", {k: v for k, v in says.items() if v is not None}))
            self.assertEqual(self.ids(r), ["rule-of-two-unknown:component:default/helper"], no)
        # what nobody shows of a yes counts all the same
        r = self.check(part("helper", {**YES, "acts_outside": True, "private_data": 'yes | gone.md | "x"'}))
        self.assertEqual(self.ids(r), ["rule-of-two:component:default/helper"])

    def test_a_persons_yes_has_to_be_shown(self):
        r = self.check(part("helper", {**YES, "acts_outside": 'asks | agent.md | "ask before each mail"'}))
        self.assertEqual((r["findings"], r["parts"][0]["stands"]), ([], "a person says yes to what it does"))
        r = self.check(part("helper", {**YES, "acts_outside": 'asks | agent.md | "ask before anything"'}))
        self.assertEqual(self.ids(r), ["rule-of-two-unknown:component:default/helper"])

    def test_a_whole_has_what_its_parts_have(self):
        reader = {"untrusted_input": YES["untrusted_input"], "private_data": NO_WAY_OUT, "acts_outside": YES["acts_outside"]}
        whole = {"untrusted_input": NO_WAY_OUT, "private_data": YES["private_data"], "acts_outside": NO_WAY_OUT}
        r = self.check(part("helper", whole), part("web", reader, inside="component:helper"))
        self.assertEqual(self.ids(r), ["rule-of-two:component:default/helper"])
        self.assertIn("through web", r["findings"][0]["evidence"][0]["says"])
        # one part that asks a person says nothing of another that does not say whether it does
        asks = {**YES, "acts_outside": 'asks | agent.md | "ask before each mail"'}
        r = self.check(part("helper", asks), part("mail", {"untrusted_input": NO_WAY_OUT}, inside="component:helper", kind="service"))
        self.assertEqual(self.ids(r), ["rule-of-two-unknown:component:default/helper"])
        # parts that hold each other, which `structure check` refuses, do not hang it
        self.check(part("a", YES, inside="component:b"), part("b", inside="component:a"), part("c", inside="component:c"))

    def test_what_is_no_agent_is_told_and_is_no_finding(self):
        r = self.check(part("db", kind="database"), part("coder", YES, kind="service"), part("other", kind="service"))
        self.assertEqual((self.ids(r), r["not_said"]), (["rule-of-two:component:default/coder"], ["db", "other"]))
        self.assertIn("nothing is known of 2: db, other", security.told(r))

    def test_what_the_map_may_say(self):
        for bad in ({"acts_outside": "yes"}, {"untrusted_input": 'asks | agent.md | "x"'}, {"else": True}, {"private_data": "no | agent.md"}):
            with self.assertRaises(ValueError, msg=bad):
                self.check(part("helper", bad))
        # it gives a part no rules of a cell: the System's defaults are not for it
        system = {"apiVersion": "backstage.io/v1alpha1", "kind": "System", "metadata": {"name": "app"},
                  "spec": {"owner": "us", "morphogen": {"defaults": {"run": "true"}}}}
        helper = part("helper", YES)
        helper["spec"]["system"] = "app"
        self.check(system, helper)
        self.assertIsNone(Project.load(self.root).doc.cells["helper"].run)

    def test_the_schema_and_the_code_take_the_same(self):
        from jsonschema import Draft202012Validator
        from pydantic import ValidationError
        from morphogen.project import RuleOfTwo
        doc = json.loads((Path(__file__).resolve().parents[1] / "schemas/morphogen-spec.v1.json").read_text())
        for prop in security.PROPERTIES:
            for v in (True, False, YES[prop], NO_WAY_OUT, 'asks | a | "b"', "yes", "no | a", 'maybe | a | "b"', 3, 'yes |  | "b"', 'yes | a | ""'):
                try:
                    RuleOfTwo.model_validate({prop: v})
                    ok = True
                except ValidationError:
                    ok = False
                self.assertEqual(Draft202012Validator(doc).is_valid({"rule_of_two": {prop: v}}), ok, (prop, v))


class Flaws(Base):
    def scan(self, name, change=lambda d: None):
        d = json.loads((RECORDED / name).read_text())
        change(d["runs"][0])
        (self.root / name).write_text(json.dumps(d))
        return self.root / name

    def test_what_scanners_wrote_is_read(self):
        r = self.check(part("lib", kind="library"), scans=[("lib", RECORDED / "osv-scanner.sarif"), (None, RECORDED / "zizmor.sarif")])
        self.assertEqual(r["checks"], ["flaws:osv-scanner:component:default/lib", "flaws:zizmor", "rule-of-two"])
        self.assertEqual(self.ids(r), ["flaw:osv-scanner:CVE-2022-24713:component:default/lib:Cargo.lock",
                                       "flaw:zizmor:zizmor/excessive-permissions::.github/workflows/hackme.yml",
                                       "flaw:zizmor:zizmor/dangerous-triggers::.github/workflows/hackme.yml",
                                       "flaw:zizmor:zizmor/template-injection::.github/workflows/hackme.yml"])
        self.assertIn("Package 'regex@1.5.1' is vulnerable", r["findings"][0]["says"])
        self.assertNotIn("/path/to", json.dumps(r))        # where it is on the machine that was scanned is not told

    def test_a_file_that_shows_no_scan_is_not_clean(self):
        for change in (lambda r: r.pop("results"), lambda r: r["invocations"][0].update(executionSuccessful=False), lambda r: r.pop("tool"),
                       lambda r: r["results"].append(3)):
            with self.assertRaises(security.SecurityError):
                security.flaws(self.scan("zizmor.sarif", change), self.root)
        for text in ("", "[]", '{"version": "2.1.0", "runs": []}', '{"version": "1.0", "runs": [{}]}'):
            (self.root / "x").write_text(text)
            with self.assertRaises(security.SecurityError):
                security.flaws(self.root / "x", self.root)
        with self.assertRaises(security.SecurityError):
            self.check(part("lib"), scans=[("nowhere", RECORDED / "zizmor.sarif")])
        code, said = self.main("--flaws", str(self.root / "gone"))
        self.assertEqual(code, 2, said)

    def test_a_scan_that_warns_of_a_gap_and_ended_well_is_read(self):
        """In the form of Sobelow's SARIF, written by hand: its tests hold no recorded file."""
        (self.root / "s").write_text(json.dumps({"version": "2.1.0", "runs": [{
            "tool": {"driver": {"name": "Sobelow", "rules": []}}, "invocations": [{"executionSuccessful": True, "toolExecutionNotifications": [
                {"level": "warning", "message": {"text": "one file was not read"}}]}],
            "results": [{"ruleId": "SBLW022", "level": "error", "message": {"text": "Command Injection in `System.cmd`"}, "partialFingerprints": {
                "primaryLocationLineHash": "x"}, "locations": [{"physicalLocation": {"artifactLocation": {"uri": "lib/a.ex"}, "region": {"startLine": 3}}}]}]}]}))
        checks, found = security.flaws(self.root / "s", self.root)
        self.assertEqual((checks, [f["id"] for f in found]), (["flaws:sobelow"], ["flaw:sobelow:SBLW022::lib/a.ex"]))

    def test_what_is_no_flaw_and_what_is_passed_over(self):
        def change(run):
            run["results"][0]["kind"] = "pass"
            run["results"][1]["suppressions"] = [{"kind": "inSource"}]
            run["results"][2]["suppressions"] = [{"kind": "external", "status": "rejected"}]
        _, found = security.flaws(self.scan("zizmor.sarif", change), self.root)
        self.assertEqual([(f["id"].split(":")[2], f.get("passed_over")) for f in found], [("zizmor/dangerous-triggers", True), ("zizmor/template-injection", None)])


class Compared(Base):
    def test_a_new_finding_does_not_pass_and_an_old_one_does(self):
        safe = self.check(part("helper", {**YES, "acts_outside": NO_WAY_OUT}))
        unsafe = self.check(part("helper", YES))
        self.assertTrue(security.compare(safe, safe)["passes"])
        self.assertTrue(security.compare(unsafe, unsafe)["passes"])
        self.assertEqual(security.compare(unsafe, safe)["gone"], ["rule-of-two:component:default/helper"])
        r = security.compare(safe, unsafe)
        self.assertEqual((r["passes"], [f["kind"] for f in r["new"]]), (False, ["rule-of-two"]))

    def test_what_is_hidden_is_not_mended(self):
        unsafe, flawed = self.check(part("helper", YES)), self.check(part("helper", YES), scans=[(None, RECORDED / "zizmor.sarif")])
        # the evidence taken away; the part called something else than an agent; a scan left out
        self.assertFalse(security.compare(unsafe, self.check(part("helper")))["passes"])
        self.assertEqual(security.compare(unsafe, self.check(part("helper", kind="service")))["unchecked"], ["rule-of-two: helper"])
        self.assertEqual(security.compare(flawed, unsafe)["unchecked"], ["flaws:zizmor"])
        # one more of a flaw that is there already, and one that the file itself says to pass over
        more = copy.deepcopy(flawed)
        more["findings"].append({**flawed["findings"][-1], "passed_over": True})
        self.assertEqual(len(security.compare(flawed, more)["new"]), 1)
        for bad in ({}, [], {"version": 1, "findings": [], "checks": []}):
            with self.assertRaises(security.SecurityError):
                security.compare(unsafe, bad)

    def test_the_command(self):
        for name, says in (("before", {**YES, "acts_outside": NO_WAY_OUT}), ("after", YES)):
            self.check(part("helper", says))
            code, out = self.main("check", "--json")
            self.assertEqual(code, 0, out)
            (self.root / name).write_text(out)
        self.assertEqual(self.main("compare", str(self.root / "before"), str(self.root / "before"))[0], 0)
        self.assertEqual(self.main("compare", str(self.root / "before"), str(self.root / "after"))[0], 1)
        self.assertEqual(self.main("compare", str(self.root / "before"), str(self.root / "agent.md"))[0], 2)
        self.assertIn("1 finding, by rule-of-two", self.main()[1])


class Asked(Base):
    def test_a_finding_asks_once(self):
        self.check(part("helper", YES), part("other"))
        code, out = self.main("ask")
        self.assertEqual((code, out.count("asked: ")), (0, 2), out)
        self.assertEqual(self.main("ask")[1].count("asked before: "), 2)
        q = qs.Questions(self.root)
        kinds = {q.read(n)["spec"]["of"]: q.read(n)["spec"]["kind"] for n in q.names()}
        self.assertEqual(kinds, {"component:default/helper": "fix", "component:default/other": "explain"})
        self.assertEqual(qs.check(q), [])
        s = q.read(next(n for n in q.names() if "helper" in n))["spec"]
        self.assertEqual(s["asked"]["because"], "security finding rule-of-two:component:default/helper")
        self.assertIn("agent.md", s["asked"]["evidence"]["1 untrusted input"])


class Shown(Maintained):
    def test_the_map_has_it_and_no_author_is_asked(self):
        reader = {"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "mailer"},
                  "spec": {"type": "agent", "owner": "us", "morphogen": {"rule_of_two": YES}}}
        self.put({"catalog-info.yaml": (self.root / "catalog-info.yaml").read_text() + "\n---\n" + yaml.safe_dump(reader), "agent.md": AGENT})
        got = {p["name"]: p["security"] for p in sysmap.read(self.root)["parts"]}
        self.assertEqual([f["kind"] for f in got["mailer"]], ["rule-of-two"])
        self.assertEqual(got["reader"], [])
        name, new = qs.ask_finding(qs.Questions(self.root), security.check(self.root)["findings"][0])
        self.assertTrue(new)
        for f in self.work.glob("*.json"):       # no goal is missed: only the finding is there
            f.unlink()
        self.author("true")
        self.commit()
        self.assertIn("waits for you: it is a finding", self.step())
        self.assertEqual(self.lines("asked"), [])
        self.assertEqual(self.prs(), [])

    def test_a_change_that_takes_the_evidence_away_is_not_tried(self):
        rules = 'It is short.\nask before each mail\n'
        helper = {"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "mailer"},
                  "spec": {"type": "agent", "owner": "us", "morphogen": {"rule_of_two": {**YES, "acts_outside": 'asks | words.md:L2 | "ask before each mail"'}}}}
        self.put({"catalog-info.yaml": (self.root / "catalog-info.yaml").read_text() + "\n---\n" + yaml.safe_dump(helper), "agent.md": AGENT, "words.md": rules})
        self.commit()
        q = qs.Questions(self.root)
        name = qs.ask_person(q, "Can it be shorter?")

        def offer(text):
            self.put({"words.md": text})
            patch = self.git(self.root, "diff") + "\n"
            self.git(self.root, "checkout", "-q", "words.md")
            return {"part": "reader", "answers": [{"name": "x", "says": "x", "p": 0.5, "because": "x", "by": "x", "patch": patch}]}
        with self.assertRaisesRegex(qs.QuestionError, "brings a finding.*mailer.*does not say 'ask before each mail'"):
            qs.propose(q, name, offer("It is short.\n"))
        # the same words at another line are the same words
        self.assertEqual(len(qs.propose(q, name, offer("It is short.\nAnd clear.\nask before each mail\n"))), 1)


if __name__ == "__main__":
    unittest.main()
