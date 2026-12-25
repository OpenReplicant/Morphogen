"""The author's workbench (morphogen/bench.py): what its one tool may reach. With MORPHOGEN_TEST_SANDBOX=podman or docker, in the engine itself."""

import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from morphogen import bench
from morphogen.sandbox import Sandbox
from morphogen.start import IMAGE

ENGINE = os.environ.get("MORPHOGEN_TEST_SANDBOX", "none")
ROOT = Path(__file__).resolve().parents[1]


class Bench(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name).resolve()
        for d in ("work", "home", "bin"):
            (self.t / d).mkdir()

    def settings(self, engine="podman", image=IMAGE, **kw):
        return bench.settings(Sandbox(engine, image, **kw), image, "morphogen.trial=test", self.t / "work", self.t / "home")

    def engine(self, body):
        f = self.t / "bin/podman"
        f.write_text(f'#!/bin/sh\necho "$@" >> {self.t}/calls\n{body}\n')
        f.chmod(0o755)
        p = mock.patch.dict(os.environ, {"PATH": f"{self.t}/bin:{os.environ['PATH']}"})
        p.start()
        self.addCleanup(p.stop)

    def test_only_the_copy_and_a_home_are_given(self):
        self.engine("echo built; exit 3")
        got = bench.run(self.settings(), "make", 5)
        self.assertTrue(got.startswith("built\n"), got)
        self.assertIn("[exit 3, ", got)
        call = (self.t / "calls").read_text()
        for said in ("--network none", "--cap-drop all", "--read-only", "no-new-privileges", "--memory 2g", "--pids-limit 256", "--http-proxy=false"):
            self.assertIn(said, call)
        self.assertEqual([x for x in call.split() if ":/" in x and "tmp" not in x.split(":")[1]],
                         [f"{self.t}/work:/src:Z", f"{self.t}/home:/home/author:Z", f"{self.t}/hosts:/etc/hosts:ro,Z"])
        self.assertEqual((self.t / "hosts").read_text(), "127.0.0.1 localhost\n::1 localhost\n")

    def test_a_command_without_an_end_is_stopped_with_what_it_said(self):
        self.engine('[ "$1" = run ] || exit 0; echo so far; exec sleep 30')
        got = bench.run(self.settings(), "x", 1)
        self.assertIn("so far", got)
        self.assertIn("no end in 1 s", got)
        self.assertRegex((self.t / "calls").read_text(), r"(?m)^rm -f -v -t 0 morphogen-trial-")

    def test_no_more_is_held_than_a_beginning_and_an_end(self):
        self.engine("echo first; head -c 9000000 /dev/zero | tr '\\0' x; echo; echo last")
        out, code, _ = bench.execute(self.settings(), "x", 20)
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("first\n") and out.endswith("x\nlast\n"))
        self.assertLess(len(out), 3 * bench.KEPT + 100)

    def test_much_output_is_cut_in_the_middle(self):
        got = bench.shown("a" * 30_000 + "z")
        self.assertLess(len(got), bench.SHOWN + 100)
        self.assertTrue(got.startswith("a") and got.endswith("z") and "10001 characters left out" in got)

    def test_a_harness_finds_the_tool(self):
        self.engine("echo hello")
        (self.t / "bench.json").write_text(json.dumps(self.settings()))

        async def use():
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            env = {"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT)}
            async with stdio_client(StdioServerParameters(command=sys.executable, args=["-m", "morphogen.bench", str(self.t / "bench.json")], env=env)) as (r, w):
                async with ClientSession(r, w) as s:
                    await s.initialize()
                    names = [t.name for t in (await s.list_tools()).tools]
                    return names, (await s.call_tool("run", {"command": "x"})).content[0].text
        names, said = asyncio.run(use())
        self.assertEqual(names, ["run"])
        self.assertIn("hello", said)

    @unittest.skipUnless(ENGINE in ("podman", "docker"), "needs a container engine (MORPHOGEN_TEST_SANDBOX=podman)")
    def test_in_the_engine_itself(self):
        c = self.settings(ENGINE)
        c["image"] = Sandbox(ENGINE, IMAGE).ready()
        (self.t / "work/a").write_text("1\n")
        got = bench.run(c, "echo 2 >> a; echo x > built; echo y > ~/kept; ls /; cat /etc/hosts; id -u; env", 60)
        self.assertIn("[exit 0, ", got)
        self.assertNotIn(os.path.expanduser("~"), got)
        self.assertEqual((self.t / "work/a").read_text(), "1\n2\n")
        self.assertEqual((self.t / "work/built").stat().st_uid, os.getuid())
        self.assertIn("y", bench.run(c, "cat ~/kept", 60))
        self.assertNotIn("[exit 0, ", bench.run(c, "wget -T 3 -q -O- http://1.1.1.1", 60))
        self.assertNotIn("[exit 0, ", bench.run(c, "echo x > /etc/x", 60))


if __name__ == "__main__":
    unittest.main()
