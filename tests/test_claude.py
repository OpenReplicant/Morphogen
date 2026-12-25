"""The command line of every place that starts Claude Code (morphogen/claude.py), with a stand-in for `claude`: the flags that
keep it from acting, or bound what it may do, are written out here in full."""

import json
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from morphogen import constrained, hopper, improve, optimize
from tests import test_maintain

CLAUDE = f"""#!{sys.executable}
import json, os, sys
open(os.environ["SEEN"] + "/argv", "a").write(json.dumps(sys.argv[1:]) + "\\n")
sys.stdin.read()
open("words.md", "w").write("short\\n")     # an author changes something, or `maintain` takes it for stuck
print(json.dumps({{"result": "ok", "total_cost_usd": 0}}) if "--output-format" in sys.argv else {test_maintain.says()!r})
"""
# what every call has: a print of one run, the model, the tools it has, no MCP servers of the operator's, and no saved session
ALONE = ["--strict-mcp-config", "--no-session-persistence"]
WORKER = ["-p", "--model", "sonnet", "--permission-mode", "acceptEdits", "--tools", "Read,Edit,Write,Glob,Grep", *ALONE]


class CommandLines(test_maintain.Base):
    def setUp(self):
        super().setUp()
        self.script("bin/claude", CLAUDE)

    def argv(self) -> list[str]:
        [line] = self.lines("argv")
        (self.seen / "argv").unlink()
        return json.loads(line)

    def test_one_question_without_a_tool(self):
        c = {"claude": "opus", "usd": 1}
        constrained.Claude(c, time.time() + 60)._send("s", "t", None)
        self.assertEqual(self.argv(), ["-p", "--model", "opus", "--restricted", "--tools", "", *ALONE,
                                       "--output-format", "json", "--max-budget-usd", "1.00"])

    def test_the_reader_of_papers(self):
        hopper._Claude({"claude": "sonnet", "usd": 2}, time.time() + 60)._send("the rules", "t", None)
        self.assertEqual(self.argv(), ["-p", "--model", "sonnet", "--safe-mode", "--system-prompt", "the rules", "--restricted", "--tools", "",
                                       *ALONE, "--output-format", "json", "--max-budget-usd", "2.00"])

    def test_the_proposer_of_texts(self):
        optimize.ClaudeCLI()("p")
        self.assertEqual(self.argv(), ["-p", "--model", "sonnet", "--tools", "", *ALONE, "--output-format", "json",
                                       "--system-prompt", optimize.ClaudeCLI.SYSTEM])

    def test_the_worker(self):
        self.assertEqual(shlex.split(improve.DEFAULT_WORKER), ["claude", *WORKER])
        repo = self.root
        start = self.git(repo, "rev-parse", "HEAD")
        improve._attempt(repo, start, "work", shlex.split(improve.DEFAULT_WORKER), {"cell": "reader", "change": [], "keep": [], "tests": [], "run": "",
                                                                                     "description": ""}, 60, "m")
        self.assertEqual(self.argv(), WORKER)

    def test_the_author_of_a_change(self):
        for i, (more, model, extra) in enumerate((({}, "sonnet", []), ({"author_model": "opus"}, "opus", []))):
            m = self.maintain(author="claude", dir=str(self.t / f"o{i}"), **more)
            m.dir.mkdir()
            m._sync()
            m._idea({"question": "a", "asked": {}}, {"reader": ["words.md"]}, [])
            self.assertEqual(self.argv(), [*WORKER[:2], model, *WORKER[3:], "--restricted", *extra])

    def test_the_author_with_the_workbench(self):
        self.script("bin/podman", test_maintain.ENGINE)
        m = self.maintain(**test_maintain.Maintaining.BOX, author="claude", author_usd=7, dir=str(self.t / "o"))
        m.dir.mkdir()
        m._sync()
        m._idea({"question": "a", "asked": {}}, {"reader": ["words.md"]}, [])
        got = self.argv()
        at = got.index("--mcp-config") + 1
        self.assertTrue(got[at].endswith("/mcp.json"), got[at])
        got[at] = "MCP.json"
        self.assertEqual(got, [*WORKER, "--restricted", "--mcp-config", "MCP.json", "--allowedTools", "mcp__bench__run", "--max-budget-usd", "7"])


if __name__ == "__main__":
    unittest.main()
