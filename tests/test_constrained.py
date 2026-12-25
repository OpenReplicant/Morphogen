"""The constrained harness (morphogen/constrained.py), with a stand-in for the model's server: what is asked, what is done with bad answers, and that
only what helps in practice stays."""

import io
import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import yaml

from morphogen import bench, constrained as co

IDEA = {"cause": "it waits", "change": "wait less", "name": "Less waiting!", "against": "it may miss", "chance": 70}


def block(old, new):
    return f"Here it is:\n<<<<<<< OLD\n{old}\n=======\n{new}\n>>>>>>> NEW\n"


class Server(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.server.asked.append((body, self.headers.get("authorization")))
        said = self.server.said.pop(0) if self.server.said else {}
        if isinstance(said, int):
            self.send_response(said)
            self.send_header("location", "/v1/elsewhere")
            self.end_headers()
            self.wfile.write(str(self.headers).encode())
            return
        if isinstance(said, tuple):
            said, thought = "", said[0]
        else:
            thought = None
        out = json.dumps({"choices": [{"finish_reason": "length" if thought else "stop", "message": {"reasoning_content": thought, "content": said if isinstance(said, str) else json.dumps(said)}}]}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class Edits(unittest.TestCase):
    TEXT = "a = 1\nb = 2\nif b:\n    a = 1\n"

    def test_blocks_are_put_in(self):
        self.assertEqual(co.edited(self.TEXT, block("b = 2", "b = 3\nc = 4")), "a = 1\nb = 3\nc = 4\nif b:\n    a = 1\n")
        self.assertEqual(co.edited(self.TEXT, block("b = 2  ", "b = 3")), "a = 1\nb = 3\nif b:\n    a = 1\n")
        self.assertEqual(co.edited(self.TEXT, block("a = 1\nb = 2", "b = 2") + block("if b:", "if not b:")), "b = 2\nif not b:\n    a = 1\n")
        self.assertEqual(co.edited(self.TEXT, "<<<<<<< OLD\nb = 2\n=======\n>>>>>>> NEW"), "a = 1\nif b:\n    a = 1\n")

    def test_a_line_that_is_part_of_another_is_told_from_it(self):
        self.assertEqual(co.edited(self.TEXT, block("a = 1", "a = 2")), "a = 2\nb = 2\nif b:\n    a = 1\n")
        with self.assertRaisesRegex(ValueError, "2 times"):
            co.edited("x\ny\nx\n", block("x", "z"))

    def test_what_does_not_fit_is_said(self):
        for said, why in (("b = 3", "no block"), (block("z = 1", "z"), "not even once"), (block("= 2", "= 3"), "not even once"), (block("    a = 2", "x"), "not even once"), (block(" ", "x"), "OLD is empty"),
                          (block("c", "d"), "not even once")):
            with self.subTest(said), self.assertRaisesRegex(ValueError, why):
                co.edited(self.TEXT, said)

    def test_a_long_file_comes_in_pieces_of_whole_lines(self):
        text = "".join(f"line {i} {'x' * 90}\n" for i in range(1000))
        w = co.windows(text)
        self.assertEqual((w[0][0], w[-1][1]), (0, 1000))
        self.assertTrue(all(a[1] == b[0] for a, b in zip(w, w[1:])))
        self.assertTrue(all(sum(map(len, text.splitlines(True)[a:b])) <= co.SHOWN for a, b in w))
        self.assertEqual(co.windows(""), [(0, 0)])


class Way(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t = Path(tmp.name)
        self.put(["slow.py"])
        (self.t / "slow.py").write_text("wait = 9\nprint(wait)\n")
        (self.t / "other.py").write_text("x = 1\n")
        self.server = HTTPServer(("127.0.0.1", 0), Server)
        self.server.asked, self.server.said = [], []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def put(self, change):
        (self.t / "catalog-info.yaml").write_text(yaml.safe_dump({"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "slow"},
            "spec": {"type": "library", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": change}}}))

    def work(self, *said, practice=None, adviser=None, advised=False, until=60, **task):
        self.server.said = list(said)
        task = {"question": "How can it be faster?", "parts": {"slow": ["slow.py"]}, "measured": {"slow": {"measure": "seconds", "better": "lower"}},
                **({"practice": {"slow": "measure"}} if practice else {}), **task}
        self.kept = self.t / "asked.jsonl"
        self.kept.unlink(missing_ok=True)
        log = co.Log(self.kept)
        model = co.Model({"url": f"http://127.0.0.1:{self.server.server_port}/v1", "model": "small", "key": "K", "request": {"reasoning_effort": "low"}},
                         time.time() + until, log)
        def execute(c, cmd, t):
            self.assertNotEqual(Path(c["work"]), self.t)
            out = practice((Path(c["work"]) / "slow.py").read_text(), *([Path(c["work"])] if practice.__code__.co_argcount == 2 else []))
            return (*out, 1.0) if isinstance(out, tuple) else (out, 0, 1.0)
        with mock.patch.object(bench, "execute", side_effect=execute), redirect_stderr(io.StringIO()):
            return co.Author(task, self.t, model, {"a": 1} if practice else None,
                             adviser and co.model_of(adviser, time.time() + until, log), advised).work()

    def enterContext(self, cm):
        got = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        return got

    def run(self, result=None):
        with mock.patch.dict(os.environ, {"K": "secret"}):
            return super().run(result)

    def test_without_practice_the_first_edit_that_fits_is_the_answer(self):
        got = self.work(IDEA, "I would write 3", block("wait = 9", "wait = 3"))
        self.assertEqual((self.t / "slow.py").read_text(), "wait = 3\nprint(wait)\n")
        self.assertEqual((got["part"], got["name"], got["says"], got["p"]), ("slow", "less-waiting", "wait less", 0.7))
        bodies = [b for b, _ in self.server.asked]
        self.assertEqual({k for _, k in self.server.asked}, {"Bearer secret"})
        self.assertEqual(bodies[0]["reasoning_effort"], "low")
        self.assertIn("wait = 9", bodies[0]["messages"][0]["content"])
        self.assertEqual(len({b["messages"][0]["content"] for b in bodies}), 1)         # the same words first, for a server that keeps them
        self.assertIn("could not be used: there is no block", bodies[2]["messages"][1]["content"])

    def test_only_what_helps_in_practice_stays(self):
        def practice(text):
            n = int(text.split()[2])
            return ("Traceback: broken", 1) if n == 0 else 'x\n{"cases": {"a": %d, "b": %d}}\n' % (n, n)
        more = lambda name, n, of=9: [{**IDEA, "change": name}, block(f"wait = {of}", f"wait = {n}")]
        got = self.work(*more("longer", 12), *more("none", 0), "no block", "no block", "no block", *more("half", 5), *more("less", 2, 5), *more("same", "2 ", 2), 500, practice=practice)
        self.assertEqual((self.t / "slow.py").read_text(), "wait = 2\nprint(wait)\n")
        self.assertEqual(got["says"], "half less")
        self.assertIn("In practice 9 became 2", got["because"])
        last = self.server.asked[11][0]["messages"][1]["content"]
        for said in ("longer -> not better: 9 became 12", "none -> it failed: Traceback: broken", "half -> better: 9 became 5"):
            self.assertIn(said, last)

    def test_a_gain_has_to_show_across_the_cases_whatever_its_size(self):
        self.assertTrue(co.across([1e-9] * 2 + [0.0] * 38))         # two better, none worse
        self.assertTrue(co.across([1.0] * 2))
        self.assertFalse(co.across([5.0] + [0.0] * 39))             # one case alone, however large
        self.assertFalse(co.across([5.0, -0.1, 0.0]))               # some worse, and too few to draw from
        self.assertTrue(co.across([1e-9] * 12 + [-1e-9] * 2 + [0.0] * 26))
        self.assertFalse(co.across([1.0] * 6 + [-1.0] * 4))
        self.assertFalse(co.across([9.0] + [-0.01] * 5 + [0.01] * 6))

    @staticmethod
    def by_case(text):
        return json.dumps({"cases": dict(zip("abc", {9: (9, 9, 9), 5: (1, 9, 9), 3: (1, 8, 9)}[int(text.split()[2])]))})

    def test_small_gains_add_up_until_they_show_across_the_cases(self):
        got = self.work(IDEA, block("wait = 9", "wait = 5"), {**IDEA, "change": "two"}, block("wait = 5", "wait = 3"), 500, practice=self.by_case)
        self.assertEqual(((self.t / "slow.py").read_text(), got["says"]), ("wait = 3\nprint(wait)\n", "wait less two"))
        self.assertIn("better in 1 of 3 cases and worse in 0", self.server.asked[2][0]["messages"][1]["content"])

    def test_what_helps_one_case_alone_is_not_offered(self):
        with self.assertRaises(co.Lost):
            self.work(IDEA, block("wait = 9", "wait = 5"), 500, practice=self.by_case)

    def test_one_number_for_all_is_said_to_be_one(self):
        self.work(IDEA, block("wait = 9", "wait = 3"), 500, practice=self.SAME)
        self.assertIn("wait = 3", (self.t / "slow.py").read_text())
        self.assertIn("one number", [x for x in map(json.loads, self.kept.read_text().splitlines()) if x["kind"] == "note"][0]["why"])

    def test_what_was_asked_is_kept_with_what_came_of_it(self):
        self.put(["*.py"])
        self.work({"file": "none.py"}, {"file": "slow.py"}, IDEA, block("wait = 9", "wait = 12"), {"file": "slow.py"}, {**IDEA, "change": "half"},
                  block("wait = 9", "wait = 4"), 500, practice=lambda t: '{"cases": {"a": %s}}' % t.split()[2])
        got = [json.loads(x) for x in self.kept.read_text().splitlines()]
        asked = [x for x in got if x["kind"] == "asked"]
        self.assertEqual([(x["n"], x["step"], x["used"]) for x in asked],
                         [(1, "file", False), (2, "file", True), (3, "idea", True), (4, "edit", True), (5, "file", True), (6, "idea", True), (7, "edit", True), (8, "file", False)])
        self.assertEqual((asked[0]["options"], json.loads(asked[1]["said"])), (["other.py", "slow.py"], {"file": "slow.py"}))
        self.assertIn("How can it be faster?", asked[0]["system"])
        self.assertEqual([(x["asked"], x["better"]) for x in got if x["kind"] == "tried"], [([1, 4], False), ([5, 7], True)])
        self.assertEqual(got[-1]["answer"], "less-waiting")
        self.assertNotIn("secret", self.kept.read_text())

    def test_a_slip_is_put_right(self):
        def practice(text):
            return ("NameError: wiat", 1) if "wiat" in text else '{"cases": {"a": %s}}' % text.split()[2]
        self.work(IDEA, block("print(wait)", "print(wiat)"), block("wait = 9\nprint(wiat)", "wait = 4\nprint(wait)"), 500, practice=practice)
        self.assertEqual((self.t / "slow.py").read_text(), "wait = 4\nprint(wait)\n")
        said = self.server.asked[2][0]["messages"]
        self.assertIn("NameError: wiat", said[1]["content"])
        self.assertIn("print(wiat)", said[0]["content"])

    def test_fewer_cases_or_a_failure_after_the_numbers_are_no_gain(self):
        for less in ('{"cases": {"a": 1}, "keeps": {"a": 1, "b": 1}}', '{"cases": {"a": 1, "b": 1}}', ('{"cases": {"a": 1, "b": 1}, "keeps": {"a": 1, "b": 1}}', 1)):
            with self.subTest(less), self.assertRaises(co.Lost):
                self.setUp()
                self.work(IDEA, block("wait = 9", "wait = 1"), 500, practice=lambda t: less if "1" in t else '{"cases": {"a": 1, "b": 9}, "keeps": {"a": 1, "b": 1}}')

    def test_what_the_practice_leaves_behind_is_gone(self):
        self.put(["*.py"])
        (self.t / "far.txt").write_text("mine")

        def practice(text, d):
            (d / "slow.py").unlink()
            (d / "slow.py").symlink_to(self.t / "far.txt")
            (d / "new.py").write_text("x")
            return '{"cases": {"a": 1}}'
        with self.assertRaises(co.Lost):
            self.work({"file": "slow.py"}, IDEA, block("wait = 9", "wait = 1"), {"file": "new.py"}, 500, practice=lambda t, d: '{"cases": {"a": 1}}' if practice(t, d) else "")
        self.assertEqual(((self.t / "far.txt").read_text(), (self.t / "slow.py").is_symlink(), (self.t / "new.py").exists()), ("mine", False, False))
        self.assertIn("one of what was asked", json.loads(self.kept.read_text().splitlines()[-2])["why"])

    def test_small_losses_do_not_add_up(self):
        def practice(text):
            n = int(text.split()[2])
            return json.dumps({"cases": {"a": n}, "keeps": {"a": 1 - (9 - n) / 100}})
        self.work(IDEA, block("wait = 9", "wait = 7"), {**IDEA, "change": "more"}, block("wait = 7", "wait = 5"), 500, practice=practice,
                  measured={"slow": {"measure": "s", "better": "lower", "keeps": {"measure": "right", "better": "higher", "at_most_loss": 0.025}}})
        self.assertIn("wait = 7", (self.t / "slow.py").read_text())

    def test_an_answer_of_the_wrong_kind_is_asked_for_again(self):
        got = self.work({**IDEA, "chance": "70"}, {**IDEA, "change": ["a"]}, IDEA, block("wait = 9", "wait = 3"))
        self.assertEqual(got["p"], 0.7)

    def test_what_must_not_get_worse(self):
        def practice(text):
            n = int(text.split()[2])
            return json.dumps({"cases": {"a": n}, "keeps": {"a": int(n > 4)}})
        with self.assertRaisesRegex(co.Lost, "what must not get worse went from 1 to 0"):
            self.work(IDEA, block("wait = 9", "wait = 1"), 500, practice=practice,
                      measured={"slow": {"measure": "s", "better": "lower", "keeps": {"measure": "right", "better": "higher", "at_most_loss": 0}}})
        self.assertEqual((self.t / "slow.py").read_text(), "wait = 9\nprint(wait)\n")

    def test_the_file_is_chosen_from_those_the_map_names(self):
        self.put(["*.py"])
        self.work({"file": "catalog-info.yaml"}, {"file": "other.py"}, IDEA, block("x = 1", "x = 2"))
        self.assertEqual((self.t / "other.py").read_text(), "x = 2\n")
        self.assertEqual(self.server.asked[0][0]["response_format"]["json_schema"]["schema"]["properties"]["file"]["enum"], ["other.py", "slow.py"])

    def test_a_setting_keeps_to_its_range(self):
        self.put(["set.json:wait in 1..9"])
        (self.t / "set.json").write_text('{\n  "wait": 5,\n  "other": 1\n}\n')
        self.work(IDEA, block('  "wait": 5,', '  "wait": 50,'), block('  "other": 1', '  "other": 2'), block('  "wait": 5,', '  "wait": 2,'))
        self.assertEqual(json.loads((self.t / "set.json").read_text()), {"wait": 2, "other": 1})
        said = [b["messages"][1]["content"] for b, _ in self.server.asked]
        self.assertIn("outside 1 to 9", said[2])
        self.assertIn("may change only in", said[3])

    def test_a_server_that_fails_or_a_key_that_is_missing(self):
        with self.assertRaisesRegex(co.Lost, "server: 500"):
            self.work(500)
        self.server.asked.clear()
        with self.assertRaisesRegex(co.Lost, "server: 302") as e:
            self.work(302)
        self.assertEqual(len(self.server.asked), 1)
        self.assertNotIn("secret", str(e.exception))
        with mock.patch.dict(os.environ, {"K": ""}), self.assertRaisesRegex(co.Lost, "variable K"):
            self.work()

    def test_what_was_thought_when_it_was_cut_off_is_not_lost(self):
        self.work(("the wait is the thing",), IDEA, block("wait = 9", "wait = 3"))
        self.assertIn("how far your thinking came:\n...the wait is the thing", self.server.asked[1][0]["messages"][1]["content"])

    def claude(self, *said, body=""):
        (self.t / "bin").mkdir()
        f = self.t / "bin/claude"
        for i, x in enumerate(said, 1):
            (self.t / f"bin/said{i}").write_text(json.dumps({"result": f"Here: {json.dumps(x)}", "total_cost_usd": 0.4, "usage": {"output_tokens": 7}}))
        f.write_text(f'#!/bin/sh\necho "$@" >> {self.t}/bin/args\nn=$(wc -l < {self.t}/bin/args)\ncat > {self.t}/bin/task$n\nls -A > {self.t}/bin/files\n{body or f"cat {self.t}/bin/said$n"}\n')
        f.chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {"PATH": f"{self.t}/bin:{os.environ['PATH']}"}))
        return {"claude": "opus", "usd": 1}

    SAME = staticmethod(lambda t: '{"cases": {"a": %s}}' % t.split()[2])

    def test_when_stuck_the_stronger_one_has_the_ideas_and_the_small_one_writes_them(self):
        miss = [IDEA, block("wait = 9", "wait = 12")]
        got = self.work(*miss * co.IDEAS, block("wait = 9", "wait = 1"), practice=self.SAME, adviser=self.claude({**IDEA, "change": "wait once"}))
        self.assertEqual((self.t / "slow.py").read_text(), "wait = 1\nprint(wait)\n")
        self.assertEqual((got["says"], got["ideas_by"]), ("wait once", "claude opus"))
        task = (self.t / "bin/task1").read_text()
        for said in ("wait = 9", "not better: 9 became 12", "A small model", "JSON of this schema"):
            self.assertIn(said, task)
        self.assertEqual((self.t / "bin/files").read_text(), "")
        self.assertNotIn("wait", (self.t / "bin/args").read_text())
        kept = [json.loads(x) for x in self.kept.read_text().splitlines()]
        self.assertEqual([x for x in kept if x["kind"] == "escalated"][0]["why"], f"{co.IDEAS} ideas in a row did not help")
        self.assertEqual([(x["n"], x.get("usd")) for x in kept if x.get("model") == "claude opus"][0], (2 * co.IDEAS + 1, 0.4))

    def test_no_stronger_one_is_asked_when_the_small_one_found_something(self):
        miss = [IDEA, block("wait = 5", "wait = 12")]
        got = self.work(IDEA, block("wait = 9", "wait = 5"), *miss * co.IDEAS, practice=self.SAME, adviser=self.claude(IDEA))
        self.assertNotIn("ideas_by", got)
        self.assertFalse((self.t / "bin/args").exists())

    def test_the_stronger_one_is_asked_first_after_a_change_that_did_not_hold(self):
        got = self.work(block("wait = 9", "wait = 1"), adviser=self.claude(IDEA), advised=True)
        self.assertEqual(got["ideas_by"], "claude opus")

    def test_the_stronger_one_may_be_a_model_too(self):
        up = {"url": f"http://127.0.0.1:{self.server.server_port}/v1", "model": "big"}
        got = self.work(IDEA, block("wait = 9", "wait = 1"), adviser=up, advised=True)
        self.assertEqual((got["ideas_by"], [b["model"] for b, _ in self.server.asked], self.server.asked[0][1]), ("big", ["big", "small"], None))

    def test_the_money_and_what_goes_wrong(self):
        miss = [IDEA, IDEA, IDEA]
        with self.assertRaisesRegex(co.Stuck, "money for it is spent"):
            self.work(*[block("wait = 9", "wait = 12")] * 9, practice=self.SAME, adviser=self.claude(*miss), advised=True)
        self.assertEqual(len((self.t / "bin/args").read_text().splitlines()), 3)
        (self.t / "bin/claude").write_text("#!/bin/sh\necho 'Not logged in' >&2; exit 1\n")
        with self.assertRaisesRegex(co.Lost, "Not logged in") as e:
            self.work(practice=self.SAME, adviser={"claude": "opus"}, advised=True)
        self.assertNotIsInstance(e.exception, co.Stuck)

    def test_time_over_is_stuck_and_a_dead_server_is_not(self):
        with self.assertRaises(co.Stuck):
            self.work(until=4)
        with self.assertRaises(co.Lost) as e:
            self.work(500)
        self.assertNotIsInstance(e.exception, co.Stuck)

    def test_a_thought_in_front_is_no_answer(self):
        self.work("<think>{\"cause\": 1}</think>" + json.dumps(IDEA), block("wait = 9", "wait = 3"))
        self.assertIn("wait = 3", (self.t / "slow.py").read_text())


if __name__ == "__main__":
    unittest.main()
