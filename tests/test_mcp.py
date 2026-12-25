"""The MCP server: its tools, what an agent may and may not write, and a real stdio session."""

import asyncio
import json
import os
import sys
import unittest
from pathlib import Path

from morphogen import mcp_server
from tests.fixture import CLASSIFY, ScoredProject

ROOT = Path(__file__).resolve().parents[1]

TOOLS = {
    "structure_check": ["file"], "structure_scope": ["cell", "file"], "structure_render": ["file"],
    "measure": ["target", "ref"], "probe": ["target", "candidate", "base", "cases", "rounds"],
    "judge": ["target", "candidate", "base", "labels"], "judge_change": ["candidate", "base"],
    "tune": ["target", "optimizer", "steps", "trials", "rounds", "base", "seed"],
    "improve": ["target", "optimizer", "trials", "rounds", "base", "archive", "seed"],
    "evidence_query": ["contains", "by", "limit"],
    "evidence_note": ["claim", "source", "trust", "supports", "challenges"], "evidence_verify": ["against"],
    "optimizers_list": [], "status": [],
}


def call(name, args):
    r = asyncio.run(mcp_server.server.call_tool(name, args))
    return json.loads(r.content[0].text)


class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = ScoredProject()
        cls.old = os.environ.get("MORPHOGEN_PROJECT")
        os.environ["MORPHOGEN_PROJECT"] = str(cls.p.repo)

    @classmethod
    def tearDownClass(cls):
        if cls.old is None:
            os.environ.pop("MORPHOGEN_PROJECT", None)
        else:
            os.environ["MORPHOGEN_PROJECT"] = cls.old
        cls.p.close()

    def test_the_tools_and_their_parameters(self):
        tools = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
        self.assertEqual(set(tools), set(TOOLS))
        for name, params in TOOLS.items():
            have = set((tools[name].input_schema or {}).get("properties", {}))
            self.assertEqual(have, set(params), name)

    def test_judge_through_the_server(self):
        branch = self.p.branch("t50-mcp", {"classify.py": CLASSIFY.replace("THRESHOLD = 10", "THRESHOLD = 50")})
        r = call("judge", {"target": self.p.target, "candidate": branch})
        self.assertEqual(r["verdict"], "pass", r)
        self.assertEqual(call("evidence_verify", {})["chain"], "intact")

    def test_an_agent_cannot_write_measured_evidence(self):
        self.assertIn("error", call("evidence_note", {"claim": "it is faster", "trust": "measured"}))
        self.assertIn("error", call("evidence_note", {"claim": "docs say so", "trust": "stated"}))
        rec = call("evidence_note", {"claim": "docs say so", "trust": "stated", "source": "https://example.org"})
        self.assertEqual((rec["by"], rec["trust"]), ("agent", "stated"))

    def test_status_through_the_server(self):
        s = call("status", {})
        self.assertEqual([c["cell"] for c in s["cells"] if c.get("ready")], ["classify"])
        self.assertIn("next", s)

    def test_structure_check_says_what_each_part_lacks(self):
        r = call("structure_check", {})
        self.assertEqual([p["part"] for p in r["parts"]], ["classify"])
        self.assertEqual(r["questions"], [])

    def test_errors_come_back_as_results(self):
        self.assertIn("error", call("structure_check", {"file": "missing.yaml"}))
        self.assertIn("error", call("judge", {"target": "nowhere", "candidate": "main"}))


class Stdio(unittest.TestCase):
    def test_a_client_lists_the_tools_over_stdio(self):
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        async def run():
            params = StdioServerParameters(command=sys.executable, args=["-m", "morphogen.mcp_server"],
                                           cwd=str(ROOT), env={**os.environ, "MORPHOGEN_PROJECT": str(ROOT)})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    return [t.name for t in (await session.list_tools()).tools]

        self.assertEqual(set(asyncio.run(run())), set(TOOLS))


class HttpTest(unittest.TestCase):
    def test_http_flag_parses_and_the_streamable_app_answers_initialize(self):
        from starlette.testclient import TestClient
        self.assertEqual(mcp_server.parse_http("8801"), ("127.0.0.1", 8801))
        self.assertEqual(mcp_server.parse_http("0.0.0.0:9"), ("0.0.0.0", 9))
        with self.assertRaises(ValueError):
            mcp_server.parse_http("nope")
        hdr = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
        body = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
        with TestClient(mcp_server.server.streamable_http_app(), base_url="http://127.0.0.1:8801") as c:
            r = c.post("/mcp", json=body, headers=hdr)
        self.assertEqual(r.status_code, 200)
        self.assertIn("morphogen", r.text)


class OnlySomeTools(unittest.TestCase):
    """--tools: an operator serves an agent the tools it may call, and no others (Substrate's agent reaches the judge's
    HTTP port itself, so a verdict tool that is only 'ask' in its settings can still be called)."""

    def run_server(self, *args):
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        async def run():
            params = StdioServerParameters(command=sys.executable, args=["-m", "morphogen.mcp_server", *args],
                                           cwd=str(ROOT), env={**os.environ, "MORPHOGEN_PROJECT": str(ROOT)})
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    names = [t.name for t in (await session.list_tools()).tools]
                    judged = await session.call_tool("judge", {"target": "cell:x", "candidate": "x"})
                    return names, judged

        return asyncio.run(run())

    def test_a_tool_left_out_is_neither_listed_nor_called(self):
        names, judged = self.run_server("--tools", "status,structure_check")
        self.assertEqual(set(names), {"status", "structure_check"})
        self.assertTrue(judged.is_error, judged)
        self.assertNotIn("verdict", judged.content[0].text)

    def test_an_unknown_tool_name_stops_the_server(self):
        r = __import__("subprocess").run([sys.executable, "-m", "morphogen.mcp_server", "--tools", "status,jugde"],
                                         cwd=str(ROOT), capture_output=True, text=True, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("no tool named 'jugde'", r.stderr)


if __name__ == "__main__":
    unittest.main()
