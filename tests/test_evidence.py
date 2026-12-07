"""The evidence log's file for a mapper, its export, and anchors (PLAN 8o, docs/contract.md)."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from morphogen.evidence import Evidence, canonical


def rec(claim):
    return {"claim": claim, "by": "judge", "trust": "measured", "kind": "verdict", "verdict": "pass"}


class TheFile(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="morphogen-ev-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        self.ev = Evidence(self.d / "evidence.db")

    def lines(self):
        return self.ev.file.read_text().splitlines()

    def test_every_record_is_a_line_in_seq_order(self):
        for c in ("a", "b", "c"):
            self.ev.append(rec(c))
        self.assertEqual(self.ev.file, self.d / "evidence.jsonl")
        self.assertEqual(self.lines(), [canonical(r) for r in self.ev.dump()])
        self.assertEqual([json.loads(x)["seq"] for x in self.lines()], [1, 2, 3])
        self.assertEqual(self.ev.file_status(), {"file": "matches"})

    def test_the_export_is_the_file(self):
        for c in ("a", "b"):
            self.ev.append(rec(c))
        out = self.d / "export.jsonl"
        self.assertEqual(self.ev.export(out), 2)
        self.assertEqual(out.read_text(), self.ev.file.read_text())

    def test_a_lost_file_catches_up(self):
        self.ev.append(rec("a"))
        self.ev.file.unlink()
        self.assertEqual(self.ev.file_status(), {"file": "missing"})
        self.ev.append(rec("b"))
        self.assertEqual(len(self.lines()), 2)
        self.assertEqual(self.ev.file_status(), {"file": "matches"})

    def test_the_head_and_its_anchor(self):
        self.assertIsNone(self.ev.head())
        self.ev.append(rec("a"))
        r = self.ev.append(rec("b"))
        self.assertEqual(self.ev.head(), {"seq": 2, "hash": r["hash"]})
        self.assertIsNone(self.ev.verify_against(self.ev.anchors(f"2:{r['hash']}")))
        self.assertEqual(self.ev.verify_against(self.ev.anchors(f"2:{'0' * 64}")), 2)
        self.assertEqual(self.ev.verify_against([(3, r["hash"])]), 3)   # an anchor beyond the log: dropped
        with self.assertRaises(ValueError):
            self.ev.anchors("2:short")


class FromTheCommandLine(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="morphogen-ev-repo-"))
        self.addCleanup(shutil.rmtree, self.repo, True)
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)

    def cli(self, *args):
        return subprocess.run([sys.executable, "-m", "morphogen", "evidence", *args], cwd=self.repo,
                              capture_output=True, text=True)

    def test_the_operator_names_the_file(self):
        shared = Path(tempfile.mkdtemp(prefix="morphogen-ev-shared-"))
        self.addCleanup(shutil.rmtree, shared, True)
        (self.repo / "morphogen.local.yaml").write_text(f"evidence_file: {shared / 'verdicts.jsonl'}\n")
        Evidence.for_project(self.repo).append(rec("a"))
        self.assertEqual(len((shared / "verdicts.jsonl").read_text().splitlines()), 1)

    def test_head_export_and_verify_against(self):
        ev = Evidence.for_project(self.repo)
        ev.append(rec("a"))
        ev.append(rec("b"))
        head = json.loads(self.cli("--head").stdout)
        self.assertEqual(head["seq"], 2)
        out = self.repo.parent / f"{self.repo.name}-copy.jsonl"
        self.addCleanup(out.unlink, True)
        r = self.cli("--export", str(out))
        self.assertEqual(json.loads(r.stdout)["exported"], 2, r.stderr)
        r = self.cli("--verify", "--against", f"{head['seq']}:{head['hash']}", "--against", str(out))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        report = json.loads(r.stdout)
        self.assertEqual((report["chain"], report["anchors"], report["file"]), ("intact", "agree", "matches"))
        r = self.cli("--verify", "--against", f"2:{'f' * 64}")
        self.assertEqual(r.returncode, 1)
        self.assertIn("record 2", json.loads(r.stdout)["anchors"])


if __name__ == "__main__":
    unittest.main()
