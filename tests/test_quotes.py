"""A map's evidence: each quote looked up in the file it cites; what cannot be looked up is never called right."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

from morphogen import quotes

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'Orders are typed twice.\nThe crew has 3 vans.\nIt says "stop" twice.\nlimits: ["read", "recall"]\n'


class Evidence(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.top = Path(d.name)
        self.root = self.top / "project"
        (self.root / "notes").mkdir(parents=True)
        (self.root / "notes/call.md").write_text(SOURCE)
        (self.top / "outside.md").write_text(SOURCE)

    def check(self, *lines, **notes):
        entity = {"kind": "Component", "metadata": {"name": "orders", "annotations": {
            quotes.EVIDENCE: "\n".join(lines), **notes}}, "spec": {"type": "process"}}
        self.file = self.root / "catalog-info.yaml"
        self.file.write_text(yaml.safe_dump(entity))
        return quotes.check(self.file)

    def one(self, line):
        r = self.check(line)
        self.assertEqual(r["evidence"]["claims"], 1)
        return r["findings"][0].kind if r["findings"] else next(k for k in ("held", "unchecked") if r["evidence"][k])

    def test_words_that_are_there(self):
        for line in ('stated | notes/call.md:L1 | "Orders are typed twice."',
                     'stated | notes/call.md | "The crew has  3 vans."',
                     'inferred | notes/call.md:L1-L2 | "typed twice. The crew"',
                     'inferred | notes/call.md:L1-2 | "Orders are" "3 vans"',
                     'stated | notes/call.md:L3 | "It says "stop" twice."',
                     'stated | notes/call.md:L4 | "limits: ["read", "recall"]"'):
            self.assertEqual(self.one(line), "held", line)

    def test_words_that_are_not(self):
        for line, kind in (('stated | notes/call.md:L1 | "The crew has 4 vans."', "evidence-not-found"),
                           ('stated | notes/call.md | "Orders are" "typed once"', "evidence-not-found"),
                           ('stated | notes/call.md:L1 | "The crew has 3 vans."', "evidence-moved"),
                           ('stated | notes/call.md:L99 | "The crew has 3 vans."', "evidence-moved"),
                           ('stated | notes/gone.md:L1 | "Orders"', "evidence-no-source"),
                           ('stated | notes/gone.md | "Orders"', "evidence-no-source"),
                           ('stated | notes/call.md:L1', "evidence-format"),
                           ('guessed | notes/call.md:L1 | "Orders"', "evidence-format"),
                           ('stated | notes/call.md:L1 | ""', "evidence-format")):
            self.assertEqual(self.one(line), kind, line)

    def test_what_cannot_be_looked_up_is_not_called_right(self):
        (self.root / "link.md").symlink_to(self.top / "outside.md")
        for source in ("https://example.org/a.md", "operator, interview", "wc -l notes/call.md | sort", "a/b@0123abc:docs/x.md",
                       "../outside.md:L1", str(self.top / "outside.md"), "link.md:L1"):
            self.assertEqual(self.one(f'stated | {source} | "Orders are typed twice."'), "unchecked", source)

    def test_questions_and_the_command(self):
        r = self.check('stated | notes/call.md:L1 | "typed once"', **{quotes.QUESTIONS: "Who types them?\n\nWhy twice?"})
        self.assertEqual(r["questions"], [{"about": "orders", "ask": "Who types them?"}, {"about": "orders", "ask": "Why twice?"}])
        run = subprocess.run([sys.executable, "-m", "morphogen", "structure", "check", str(self.file)], cwd=ROOT,
                             capture_output=True, text=True)
        out = json.loads(run.stdout)
        self.assertEqual((run.returncode, out["evidence"]["claims"], len(out["questions"])), (0, 1, 2), run.stderr)
        self.assertIn("evidence-not-found", [f["kind"] for f in out["findings"]])


if __name__ == "__main__":
    unittest.main()
