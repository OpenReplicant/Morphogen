"""Morphogen over a system (morphogen/maintain.py): from a breach to a pull request and to what it does in use, one question at a time, with
stand-ins for the author, the place where trials run and GitHub. Nothing here touches the network or a model."""

import datetime as dt
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

from morphogen import maintain, questions as qs
from tests.test_questions import ITEM

NAME = "slow-answers-2026-12-23-1803"
LIVE = f"{NAME}@live"


def says(name="shorter", what="it is shorter", part="reader"):
    return json.dumps({"part": part, "name": name, "says": what, "p": 0.5, "because": "of this"})


AUTHOR = f"""#!/bin/sh
cat >> "$SEEN/task"; ls -A > "$SEEN/files"
n=$(cat "$SEEN/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$SEEN/n"
case $n in 0) echo short > words.md; echo 'I made it short.'; echo '{says()}' ;;
  *) echo x > other.md; echo '{says("elsewhere")}' ;; esac
"""
GH = f"""#!{sys.executable}
import json, os, sys
seen, a = os.environ["SEEN"], sys.argv[1:]
open(seen + "/gh", "a").write(" ".join(a) + "\\n")
if os.path.exists(seen + "/down"):
    sys.exit("error connecting to api.github.com")
f = seen + "/prs.json"
prs = json.load(open(f)) if os.path.exists(f) else []
of = lambda k: a[a.index(k) + 1]
if a[1] == "list":
    print(json.dumps([p for p in prs if p["head"] == of("--head")]))
elif a[1] == "view":
    print(json.dumps(next(p for p in prs if p["url"] == a[2])))
elif a[1] == "create":
    if any(p["head"] == of("--head") and p["state"] == "OPEN" and not p["isCrossRepository"] for p in prs):
        sys.exit("a pull request for this branch already exists")
    prs.append(dict(url=f"https://forge/pr/{{len(prs) + 1}}", head=of("--head"), title=of("--title"), body=sys.stdin.read(), state="OPEN", mergedAt=None,
                    mergeCommit=None, isCrossRepository=False))
    json.dump(prs, open(f, "w"))
    print(prs[-1]["url"])
"""
AWAY = """#!/bin/sh
echo "$1 $2" >> "$SEEN/away"; echo "$MORPHOGEN" > "$SEEN/commit"
case $1 in
  status) cat "$SEEN/where" ;;
  run) echo running > "$SEEN/where" ;;
  get) mkdir -p questions/runs; cp -r "$SEEN/runs/$2" questions/runs/ ;;
esac
"""
TRIAL = """echo "$1" >> "$SEEN/trials"
n=10; case $1 in now) ;; *) git apply "$1"; [ "$(cat words.md)" = short ] && n=5; git checkout -q words.md ;; esac
printf '{"cases": {"1": %s, "2": %s, "3": %s, "4": %s, "5": %s}}\\n' $n $n $n $n $n
"""
ENGINE = f"""#!{sys.executable}
import os, subprocess, sys
seen, a = os.environ["SEEN"], sys.argv[1:]
open(seen + "/engine", "a").write(" ".join(a).replace("\\n", " ") + "\\n")
if a[0] == "image":
    print("id")
if a[0] == "run":
    if os.path.exists(seen + "/broken"):
        sys.exit(print("cannot", file=sys.stderr) or 125)
    of = lambda k: [a[i + 1] for i, x in enumerate(a) if x == k]
    at = {{there: here for here, there, _ in (m.split(":") for m in of("-v"))}}
    env = {{k: at.get(v, v) for k, v in (e.split("=", 1) for e in of("-e"))}}
    sys.exit(subprocess.run(["sh", "-c", a[-1]], cwd=at["/w"], env={{**os.environ, **env}}).returncode)
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.at(Path(tmp.name))

    def at(self, t):
        self.t = t
        self.root, self.seen, self.work, self.later = t / "root", t / "seen", t / "work", 0
        for d in (self.root / "questions/trials", self.root / "cases", self.seen, self.work, t / "bin", t / "tmp"):
            d.mkdir(parents=True)
        self.script("bin/gh", GH)
        self.script("author", AUTHOR)
        self.script("away", AWAY)
        self.enterContext(mock.patch.dict(os.environ, {
            "SEEN": str(self.seen), "PATH": f"{t / 'bin'}:{os.environ['PATH']}", "GIT_CONFIG_GLOBAL": "/dev/null"}))
        self.enterContext(mock.patch.object(tempfile, "tempdir", str(t / "tmp")))
        real = time.time
        self.enterContext(mock.patch.object(maintain.time, "time", lambda: real() + self.later))
        self.put({"catalog-info.yaml": self.entity("words.md"), "words.md": "long\n", "other.md": "long\n", "cases/key": "no\n", "t.sh": TRIAL,
                  "questions/trials/reader.yaml": yaml.safe_dump({"measure": "s", "better": "lower", "run": "sh t.sh", "rounds": 1, "cost_hours": 1})})
        self.git(t, "init", "-q", "--bare", "-b", "main", "origin")
        self.git(self.root, "init", "-q", "-b", "main")
        for k, v in (("user.name", "a"), ("user.email", "a@localhost")):
            self.git(self.root, "config", k, v)
        self.git(self.root, "remote", "add", "origin", str(t / "origin"))
        self.commit()
        self.item()

    def entity(self, *change):
        return yaml.safe_dump({"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader"},
                               "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": list(change)}}})

    def script(self, name, text):
        (self.t / name).write_text(text)
        (self.t / name).chmod(0o755)

    def author(self, body, said=None):
        self.script("author", f"#!/bin/sh\ncat > $SEEN/task\necho x >> $SEEN/asked\n{body}\ncat <<'E'\n{said or says()}\nE\n")

    def item(self, file="slow-answers.json", **new):
        (self.work / file).write_text(json.dumps({**ITEM, **new}))

    def put(self, files):
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(text.encode())

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, **files):
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", "x")
        self.git(self.root, "push", "-q", "origin", "HEAD:main")

    def maintain(self, **settings):
        c = {"work": str(self.work), "author": str(self.t / "author"), "author_env": ["SEEN"], "dir": str(self.t / "own"), "hide": ["cases"],
             "sandbox": None if settings.get("trials") else "none", **settings}
        return maintain.Maintain(self.root, {"maintain": {k: v for k, v in c.items() if v is not None}})

    def step(self, **settings):
        return self.maintain(**settings).step().removesuffix("\n(trials run here without a sandbox)")

    def there(self, path, branch=f"maintain/{NAME}"):
        return self.git(self.t / "origin", "show", f"{branch}:{path}")

    def spec(self, name=NAME, branch=f"maintain/{NAME}"):
        return yaml.safe_load(self.there(f"questions/{name}.yaml", branch))["spec"]

    def changed(self, branch=f"maintain/{NAME}"):
        return self.git(self.t / "origin", "diff", "--name-only", f"main...{branch}").split()

    def lines(self, name):
        f = self.seen / name
        return f.read_text().splitlines() if f.exists() else []

    def prs(self, new=None):
        f = self.seen / "prs.json"
        if new is not None:
            f.write_text(json.dumps(new))
        return json.loads(f.read_text()) if f.exists() else []

    def close(self, i=-1):
        p = self.prs()
        p[i]["state"] = "CLOSED"
        self.prs(p)

    def merge(self, i=-1):
        p = self.prs()
        self.git(self.root, "fetch", "-q")
        self.git(self.root, "merge", "-q", "--no-ff", "-m", "merged", f"origin/{p[i]['head']}")
        self.git(self.root, "push", "-q", "origin", "HEAD:main")
        p[i].update(state="MERGED", mergeCommit={"oid": self.git(self.root, "rev-parse", "HEAD")},
                    mergedAt=dt.datetime.fromtimestamp(maintain.time.time(), dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.prs(p)


class Maintaining(Base):
    def test_from_a_breach_to_a_pull_request_and_on(self):
        self.assertEqual(self.step(), f"{NAME}: a change held: https://forge/pr/1")
        self.assertEqual(self.there("words.md"), "short")
        self.assertEqual(self.there("words.md", "main"), "long")            # nothing is merged
        self.assertEqual((self.root / "words.md").read_text(), "long\n")    # nor is the operator's checkout touched
        self.assertEqual(self.git(self.root, "status", "--porcelain"), "")
        s = self.spec()
        self.assertEqual(list(s["result"]["answers"]), ["shorter"])         # the second idea was outside the part
        self.assertEqual((s["result"]["put_in"], s["asked"]["evidence"]["ledger"]), ("shorter", "a.jsonl"))
        self.assertNotIn("cases", self.lines("files"))
        self.assertIn('"reader": [\n   "words.md"', (self.seen / "task").read_text())

        self.assertIn("waits for your yes", self.step())
        self.merge()
        self.assertIn("nothing is asked on origin/main. `morphogen ask`", self.step())
        self.assertEqual([f.name for f in self.work.rglob("*.json")], [f"{NAME}.json"])     # moved to done/
        self.assertEqual(qs.check(qs.Questions(self.root)), [])
        self.item(began="2026-12-25T01:00:00Z")
        self.assertRegex(self.step(), "slow-answers-2026-12-25-0100: waits for answers: the author is asked again in 24.0 h, at most once in `author_every_h`")

    def test_where_it_stands_is_written_for_a_page(self):
        def status():
            d = json.loads((self.t / "own/status.json").read_text())
            return d, {e["name"]: e for e in d["questions"]}
        self.step()
        d, q = status()
        self.assertEqual((d["version"], q[NAME]["pr"], q[NAME]["merged"], q[NAME]["under_way"]), (1, "https://forge/pr/1", False, True))
        self.assertEqual((q[NAME]["result"]["put_in"], q[f"{NAME}-again"]["again_of"], d["scores"]["settled"]), ("shorter", NAME, 1))
        self.assertIn("a change held", d["said"])
        self.merge()
        self.step()
        d, q = status()
        self.assertEqual((q[NAME]["merged"], q[NAME]["closed"]), (True, False))

    def test_a_question_that_was_closed_or_waits_for_ideas_is_still_told(self):
        self.step(author=None, hide=None)
        status = lambda: {e["name"]: e for e in json.loads((self.t / "own/status.json").read_text())["questions"]}
        self.assertNotIn("answers", status()[NAME])
        self.step()
        self.close()
        for _ in range(2):
            self.step(author_every_h=0)
        self.assertEqual((status()[NAME]["closed"], status()[NAME]["result"]["put_in"]), (True, "shorter"))

    def test_what_held_is_tried_once_more_by_itself(self):
        self.step()
        s = self.spec(f"{NAME}-again")
        self.assertEqual((s["result"]["answers"]["shorter"]["result"], s["trial"]["tries"]), ("holds", self.spec()["trial"]["tries"]))
        self.assertEqual(self.lines("trials").count("now"), 5)              # once before the author is asked, and twice in each trial
        self.assertIn("Its gain is 5 (5 to 5), from the second trial", self.prs()[0]["body"])

    def test_what_holds_once_only_is_not_put_in(self):
        self.put({"t.sh": TRIAL.replace("n=5", '[ $(grep -c patch "$SEEN/trials") = 1 ] && n=5')})
        self.commit()
        self.assertIn(": answered: https://forge/pr/1", self.step())
        self.assertEqual(self.there("words.md"), "long")
        self.assertIn("held once, and not when it was tried once more", self.prs()[0]["body"])
        self.assertNotIn("put_in", self.spec()["result"])

    def test_nothing_better_is_told_too(self):
        self.put({"t.sh": TRIAL.replace("n=5", "n=20")})
        self.commit()
        self.assertIn(": answered: https://forge/pr/1", self.step())
        self.assertEqual(self.there("words.md"), "long")
        self.assertIn("Nothing that was tried is surely better", self.prs()[0]["body"])

    def test_without_an_author_it_asks_nobody(self):
        self.assertIn("no author is named", self.step(author=None, hide=None))
        self.assertFalse((self.seen / "task").exists())

    def test_settings_that_are_not_ones_are_refused(self):
        for bad, why in (({"merge": True}, "unknown settings"), ({"hide": None}, "say in `hide`"), ({"hide": "cases"}, "a list"), ({"hide": ["/etc"]}, "not a path"),
                         ({"hide": ["../x"]}, "not a path"), ({"hide": ["."]}, "not a path"), ({"live_days": 0}, "live_days"), ({"author_env": "X"}, "a list")):
            with self.assertRaisesRegex(maintain.MaintainError, why):
                self.maintain(**bad)
        self.assertIn("a change held", self.step(hide=[]))

    # ---- trials elsewhere

    def test_a_trial_that_runs_elsewhere_is_fetched_when_it_is_done(self):
        away = {"trials": str(self.t / "away")}
        where, tree = self.seen / "where", self.t / "elsewhere"
        where.write_text("none")
        self.assertEqual(self.step(**away), f"{NAME}: its trial is started")
        self.assertEqual(self.lines("commit"), [self.git(Path(maintain.__file__).parent, "rev-parse", "HEAD")])
        self.assertIn("registered", self.spec())                            # before it runs, and where it is taken from
        self.assertEqual(self.step(**away), f"{NAME}: its trial runs")
        self.git(self.t, "clone", "-q", "-b", f"maintain/{NAME}", "origin", str(tree))
        qs.run(qs.Questions(tree), NAME)
        (tree / "questions/runs").rename(self.seen / "runs")
        where.write_text("done")
        with mock.patch.object(maintain.Maintain, "_offer", side_effect=AssertionError):
            with self.assertRaises(maintain.MaintainError):                 # the second one is asked for, and this stand-in says that it is done too
                self.step(**away)
        where.write_text("none")
        self.assertEqual(self.step(**away), f"{NAME}: shorter held, and is tried once more by itself: its trial is started")
        self.git(tree, "pull", "-q")
        qs.run(qs.Questions(tree), f"{NAME}-again")
        (tree / f"questions/runs/{NAME}-again").rename(self.seen / f"runs/{NAME}-again")
        where.write_text("done")
        self.assertIn("a change held", self.step(**away))
        self.assertEqual([x for x in self.lines("away") if x.startswith("run")], [f"run {NAME}", f"run {NAME}-again"])

    def test_a_trial_elsewhere_is_never_started_twice(self):
        self.script("away", '#!/bin/sh\necho "$1" >> $SEEN/away\n[ $1 = status ] && echo none; exit 0\n')
        said = [self.step(trials=str(self.t / "away")) for _ in range(4)]
        self.assertEqual(self.lines("away").count("run"), 1)
        self.assertIn("is not to be seen there", said[-1])

    def test_a_trial_that_failed_or_runs_for_ever_is_said(self):
        for where, first, later in (("failed", "its trial failed", "its trial failed"), ("running", "its trial runs$", "for 31 h now, and 1 were expected")):
            (self.seen / "where").write_text(where)
            self.assertRegex(self.step(trials=str(self.t / "away")), first)
            self.later += 31 * 3600
            self.assertRegex(self.step(trials=str(self.t / "away")), later)
        self.assertEqual([x for x in self.lines("away") if x.startswith("run")], [])

    def test_an_installed_morphogen_of_no_known_commit_says_so(self):
        with mock.patch.object(maintain.files, "commit", return_value=None), self.assertRaisesRegex(maintain.MaintainError, "not known which commit"):
            self.step(trials=str(self.t / "away"))

    # ---- a yes, a no, and what others do

    def test_a_no_is_a_no(self):
        for gone in (False, True):
            with self.subTest(branch_deleted=gone):
                self.item()
                self.step()
                self.close()
                if gone:
                    self.git(self.t / "origin", "update-ref", "-d", f"refs/heads/maintain/{NAME}")
                    (self.t / "own/state.json").unlink()        # GitHub knows it too
                    self.item()
                asked = len(self.lines("trials"))
                for _ in range(3):
                    self.assertIn("nothing is asked", self.step(author_every_h=0))
                self.assertEqual((len(self.prs()), len(self.lines("trials"))), (1, asked))
                self.assertFalse(list(self.work.glob("*.json")))

    def test_a_strangers_pull_request_of_that_branch_name_is_not_ours(self):
        self.prs([{"url": f"https://forge/evil/{s}", "head": f"maintain/{NAME}", "state": s, "mergedAt": None, "mergeCommit": None, "isCrossRepository": True}
                  for s in ("OPEN", "CLOSED", "MERGED")])
        self.assertEqual(self.step(), f"{NAME}: a change held: https://forge/pr/4")

    def test_a_branch_that_another_pushed_is_not_taken_up(self):
        o = self.t / "other"
        self.git(self.t, "clone", "-q", "origin", str(o))
        self.git(o, "checkout", "-q", "-b", f"maintain/{NAME}")
        q = qs.Questions(o)
        qs.ask(q, ITEM)
        d = q.read(NAME)
        d["spec"].update(answers=[{"name": "a", "says": "s", "p": .5, "because": "b", "by": "x"}],
                         trial={"measure": "s", "better": "lower", "now": "touch $SEEN/run", "tries": {"a": "true"}, "cost_hours": 1})
        q.write(d)
        qs.register(q, NAME)
        self.git(o, "add", "-A")
        self.git(o, "-c", "user.name=e", "-c", "user.email=e", "commit", "-qm", "x")
        self.git(o, "push", "-q", "origin", "HEAD")
        self.assertIn("was not made here", self.step())
        self.assertFalse((self.seen / "run").exists())
        self.item("zz.json", kpi={**ITEM["kpi"], "name": "zz"})
        self.assertIn("zz-2026-12-23-1803: a change held", self.step())     # and it holds up no other

    def test_no_github_costs_nothing(self):
        (self.seen / "down").touch()
        for _ in range(2):
            with self.assertRaisesRegex(maintain.MaintainError, "gh pr: exit 1: error connecting"):
                self.step()
        self.assertEqual((self.lines("task"), self.lines("trials")), ([], []))
        (self.seen / "down").unlink()
        self.assertIn("a change held", self.step())

    def test_a_network_that_fails_at_the_push_loses_nothing(self):
        self.put({"t.sh": TRIAL + '[ $(wc -l < "$SEEN/trials") = 4 ] && mv "$SEEN/../origin" "$SEEN/../gone"; true\n'})
        self.commit()
        with self.assertRaises(maintain.MaintainError):
            self.step()
        (self.t / "gone").rename(self.t / "origin")
        self.assertIn("a change held", self.step())
        self.assertEqual(len(self.lines("trials")), 1 + 3 + 3)

    def test_one_bad_thing_stops_nothing_else(self):
        self.put({"questions/old.yaml": "a: [\n"})
        self.commit()
        for i, bad in enumerate(("[]", "{", '{"kind": "kpi.breach"}')):
            (self.work / f"a{i}.json").write_text(bad)
        said = self.step()
        self.assertIn("a change held", said)
        self.assertEqual(said.count("passed over: "), 4)

    def test_the_loop_outlives_whatever_goes_wrong(self):
        out = []
        with mock.patch.object(maintain, "Maintain", side_effect=AttributeError("x")):
            self.assertEqual(maintain.loop(self.root, None, out.append), 2)
        self.assertIn("error: AttributeError: x", out[0])

    # ---- the sandbox (what it keeps out: tests/test_sandbox.py)

    def test_where_a_trial_runs_has_to_be_said(self):
        for bad, why in (({"sandbox": None}, "say in `sandbox` where a trial runs.*or `none`, with all your rights"), ({"sandbox": "auto"}, "not 'auto'"),
                         ({"sandbox": "podman"}, "`sandbox_image` names the image"), ({"trials": "x", "sandbox": "podman"}, "leave one of them out"),
                         ({"sandbox": "podman", "sandbox_image": "-v/:/x"}, "names the image"), ({"sandbox": "podman", "sandbox_image": "x", "sandbox_memory": 2}, "number with b"),
                         ({"sandbox": "podman", "sandbox_image": "x", "sandbox_processes": True}, "whole number")):
            with self.assertRaisesRegex(maintain.MaintainError, why):
                self.maintain(**bad)
        self.assertIsNone(self.maintain(trials="x").sandbox)

    def test_that_nothing_protects_is_told_at_the_start_and_with_each_step(self):
        for c, box, told in (({}, None, 1), ({"trials": "x"}, None, 0), ({}, "one", 0)):
            out, m = [], mock.Mock(sandbox=box, c=c, step=lambda: "a step")
            with mock.patch.object(maintain, "Maintain", return_value=m), mock.patch.object(maintain.time, "sleep", side_effect=[None, KeyboardInterrupt]):
                with self.assertRaises(KeyboardInterrupt):
                    maintain.loop(self.root, 1, out.append)
            self.assertEqual(["with all the rights and secrets of this user" in x for x in out], [True] * told + [False] * 2)
        self.assertTrue(self.maintain().step().endswith("\n(trials run here without a sandbox)"))
        self.assertIn("without a sandbox", json.loads((self.t / "own/status.json").read_text())["said"])
        (self.seen / "where").write_text("none")
        self.assertNotIn("sandbox", self.maintain(trials=str(self.t / "away"), dir=str(self.t / "o2")).step())

    def test_without_the_engine_it_stops_before_anybody_is_asked(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.t / "bin")}), self.assertRaisesRegex(Exception, "there is no program podman here. Install it; or say"):
            self.step(sandbox="podman", sandbox_image="x")
        self.assertFalse((self.t / "own/tree").exists())

    def test_the_whole_way_in_a_sandbox(self):
        """With a stand-in for the engine, which runs the command here, in the folder that the container would be given."""
        self.script("bin/podman", ENGINE)
        self.put({"t.sh": 'echo "$1" >> "$SEEN/trials"; n=10; [ "$1" = now ] || { [ -f "$1" ] && n=$(cat "$MORPHOGEN_WITH/words.md"); }; [ "$n" = short ] && n=5\n'
                          "ls -A . questions questions/* > \"$SEEN/there\"\n" + TRIAL.split("\n", 2)[2]})
        self.commit()
        box = {"sandbox": "podman", "sandbox_image": "x"}
        self.assertIn("a change held", self.step(**box))
        run = json.loads(self.there(next(p for p in self.changed() if p.endswith(".json"))))
        self.assertEqual(run["sandbox"], {"engine": "podman", "image": "id"})
        self.assertFalse({".git", "runs", f"{NAME}.yaml"} & set(self.lines("there")))
        calls = self.lines("engine")
        self.assertEqual([c.split()[0] for c in calls[:3]], ["image", "ps", "image"])       # what is there, what was left, and then the trial
        self.assertEqual(sum(c.startswith("run ") for c in calls), 1 + 2 * 3)
        self.assertTrue(all("--network none" in c for c in calls if c.startswith("run ")))
        self.assertEqual(list((self.t / "tmp").iterdir()), [])

    BOX = {"sandbox": "podman", "sandbox_image": "x"}

    def test_an_author_that_finds_its_own_way(self):
        self.script("bin/podman", ENGINE)
        self.put({"questions/trials/reader.yaml": yaml.safe_dump({"measure": "s", "better": "lower", "run": "sh t.sh", "rounds": 1, "cost_hours": 1,
                                                                  "practice": "sh practice.sh"})})
        self.commit()
        self.author("cat \"$MORPHOGEN_MCP\" > $SEEN/mcp; b=$(sed 's/.*\"\\([^\"]*bench.json\\)\".*/\\1/' \"$MORPHOGEN_MCP\"); cat \"$b\" > $SEEN/bench\n"
                    "echo x > built; echo short > words.md")
        self.assertEqual(self.maintain(**self.BOX).bench, None)         # a command that says nothing is asked as before
        self.maintain(**self.BOX, author_way="coding-harness", trials=str(self.t / "away"))     # trials elsewhere, and the author's own runs here
        self.step(**self.BOX, author_way="coding-harness")
        told = (self.seen / "task").read_text()
        self.assertIn("how you go about it is up to you", told)
        self.assertNotIn("You can run nothing", told)
        task = json.loads(told[told.index("The task:") + 9:])
        self.assertEqual((task["practice"], task["you_have"]), ({"reader": "sh practice.sh"}, {"minutes": 60}))
        self.assertEqual(len(self.lines("asked")), 1)
        b = json.loads((self.seen / "bench").read_text())
        self.assertEqual((b["engine"], b["image"], b["network"]), ("podman", "id", "none"))
        [patch] = [p for p in self.changed() if p.endswith(".patch")]
        self.assertNotIn("built", self.there(patch))
        self.assertIn("+short", self.there(patch))
        self.assertIn("(1 line more, 1 less, in 1 file)", self.prs()[0]["body"])
        self.assertNotIn("practice", self.there(f"questions/{NAME}.yaml"))

    def test_what_an_author_had_when_it_was_cut_off_is_its_answer(self):
        self.script("bin/podman", ENGINE)
        free = {**self.BOX, "author_way": "coding-harness"}
        s, parts = {"name": NAME, "question": "a", "asked": {}}, {"reader": ["words.md"]}

        def ask(does, **more):
            self.script("bin/claude", f"#!/bin/sh\ncat > /dev/null\necho short > words.md\n{does}\necho 'over budget' >&2\nexit 1\n")
            m = self.maintain(**(free | more), author="claude", dir=str(self.t / f"o{len(list(self.t.glob('o[0-9]*')))}"))
            m.dir.mkdir()
            m._sync()
            return (*m._ask(qs.Questions(m.tree), s, parts, m, False, None), (m.dir / "authors.log").read_text())
        got, _, _, log = ask(f"echo '{says()}' > offer.json")
        self.assertIn("+short", got[0]["patch"])
        self.assertNotIn("offer.json", got[0]["patch"])
        self.assertIn("(It was cut off, and this is what it had: the author: exit 1: over budget)", got[0]["because"])
        self.assertIn(f"offers {got[0]['name']}", log)
        for does, more in (("", {}), ("echo no > offer.json", {}), (f"echo '{says()}' > offer.json", {"author_way": "constrained-harness"})):
            got, why, _, log = ask(does, **more)
            self.assertEqual(got, [])
            self.assertIn(f"nothing: {why}", log)

    # each of two authors brings a way of its own; neither goes on before the other has begun
    BUILDS = """#!/bin/sh
t=$(cat); i=$(printf %s "$t" | sed -n 's/.*"you_are": \\([0-9]\\).*/\\1/p'); printf %s "$t" > "$SEEN/task$i"; echo x >> "$SEEN/asked"
touch "$SEEN/at$i"; n=0; while [ ! -e "$SEEN/at$((3 - i))" ] && [ $n -lt 100 ]; do sleep 0.1; n=$((n + 1)); done
mkdir -p way/deep built; echo $((GAINS * i)) > way/deep/new.txt; echo x > built/a.o; printf 'a\\000b' > way/a.o; ln -s /etc/passwd way/link; echo '*.log' > way/.gitignore; echo x > way/a.log
echo '{"part": "reader", "name": "mine", "says": "it is mine", "p": 0.5, "because": "of this"}'
"""

    def explores(self, *options, gains=2):
        self.script("bin/podman", ENGINE)
        self.script("author", self.BUILDS.replace("GAINS", str(gains)))
        candidate = {"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "tree", "description": "It branches."},
                     "spec": {"type": "library", "lifecycle": "candidate", "owner": "x", "morphogen": {"fills": "component:default/reader"}}}
        self.put({"catalog-info.yaml": self.entity("words.md", "way/**") + "---\n" + yaml.safe_dump(candidate) + "---\n"
                  + yaml.safe_dump(candidate).replace("tree", "graph"),
                  "t.sh": 'echo "$1" >> "$SEEN/trials"; n=10; [ "$1" = now ] || n=$(cat "$MORPHOGEN_WITH/way/deep/new.txt")\n' + TRIAL.split("\n", 2)[2]})
        for f in self.work.glob("*.json"):
            f.unlink()
        name = qs.ask_person(qs.Questions(self.root), "Which way?", of="reader", explore=list(options))
        self.commit()
        return name, {**self.BOX, "author_way": "coding-harness"}

    def test_a_question_that_explores_builds_whole_ways_side_by_side(self):
        name, free = self.explores("tree", "graph")
        self.assertIn("a change held", self.step(**free))
        self.assertTrue((self.seen / "at1").exists() and (self.seen / "at2").exists())
        task = (self.seen / "task1").read_text()
        self.assertIn("build one whole alternative", task)
        self.assertNotIn(maintain.ONLY_EDITS.strip(), task)
        self.assertEqual(json.loads(task[task.index("The task:") + 9:])["explore"]["start_from"], {"name": "tree", "description": "It branches."})
        self.assertEqual(json.loads(task[task.index("The task:") + 9:])["explore"]["the_others_start_from"], ["graph"])
        b = f"maintain/{name}"
        self.assertIn(self.there("way/deep/new.txt", b), ("2", "4"))
        self.assertEqual({p for p in self.changed(b) if not p.startswith("questions/")}, {"way/deep/new.txt"})     # nothing built, no link, nothing that git reads
        self.assertEqual({a["name"] for a in self.spec(name, b)["answers"]}, {"mine", "mine-2"})
        self.assertEqual(self.there("way/deep/new.txt", b), "2")          # the better of the two
        self.merge()
        self.assertEqual((self.root / "way/deep/new.txt").read_text(), "2\n")

    def test_where_none_held_nothing_leaves_the_clone(self):
        name, free = self.explores(gains=10)
        self.assertIn("explored: none of them is surely better", self.step(**free))
        self.assertEqual(self.prs(), [])
        self.assertNotIn("maintain", self.git(self.t / "origin", "branch", "--list"))
        self.assertIn("nothing is asked", self.step(**free))
        self.assertEqual(len(self.lines("asked")), 2)
        told = {e["name"]: e for e in json.loads((self.t / "own/status.json").read_text())["questions"]}[name]
        self.assertIn("result", told)
        qs.ask_person(qs.Questions(self.root), "And now?", of="reader", explore=[])       # the next ones are told what was tried
        self.commit()
        n = self.lines("trials").count("now")
        self.step(**free)
        task = (self.seen / "task1").read_text()
        self.assertEqual({x["question"] for x in json.loads(task[task.index("The task:") + 9:])["tried_before"]}, {name})
        self.assertGreater(self.lines("trials").count("now"), n)

    def test_exploring_needs_an_author_that_can_and_options_that_are_there(self):
        name, free = self.explores("tree", "nowhere")
        self.assertIn("not an option of component:default/reader in the map: nowhere", self.step(**free))
        self.later = 90000
        self.assertIn("takes an author in the way", self.step(**self.BOX))
        self.assertEqual(self.lines("asked"), [])
        for of, why in ((None, "for which part"), ("nobody", "not a part")):
            with self.assertRaisesRegex(qs.QuestionError, why):
                qs.ask_person(qs.Questions(self.root), "Another?", of=of, explore=[])
        with self.assertRaisesRegex(maintain.MaintainError, "builders"):
            self.maintain(builders=0)

    def test_a_trial_that_worked_is_not_tried_again_for_the_same_system(self):
        self.author("", said="nothing")
        self.step()
        self.assertEqual(self.lines("trials"), ["now"])
        self.later = 7300
        self.step()
        self.assertEqual(self.lines("trials"), ["now"])
        self.put({"other.md": "changed\n"})
        self.commit()
        self.later = 7300 * 3
        self.step()
        self.assertEqual(self.lines("trials"), ["now"] * 2)
        self.later = 7300 * 30
        self.step()
        self.assertEqual(self.lines("trials"), ["now"] * 3)

    def test_claude_is_given_the_workbench_or_file_tools(self):
        self.script("bin/podman", ENGINE)
        self.script("bin/claude", f"#!/bin/sh\necho \"$@\" > {self.seen}/args\ncat > /dev/null\necho short > words.md\necho '{says()}'\n")
        for i, (more, free) in enumerate((({}, True), ({"author_way": "constrained-harness"}, False), ({"author_model": "opus", "author_usd": 7}, True))):
            m = self.maintain(**self.BOX, **more, author="claude", dir=str(self.t / f"o{i}"))
            m.dir.mkdir()
            m._sync()
            m._idea({"question": "a", "asked": {}}, {"reader": ["words.md"]}, [])
            args = (self.seen / "args").read_text()
            self.assertIn("--restricted", args)
            self.assertNotIn("Bash", args)
            self.assertEqual(("mcp__bench__run" in args, f"--max-budget-usd {more.get('author_usd', 3)}" in args), (free, free))
            self.assertIn(f"--model {more.get('author_model', 'sonnet')} ", args)

    MODEL = {"author": "model", "author_model": "small", "author_url": "http://127.0.0.1:9/v1", "author_key": "K", "author_request": {"a": 1}}

    def test_a_small_model_works_in_morphogens_own_harness(self):
        self.script("bin/podman", ENGINE)
        real, seen = maintain._run, {}

        def run(cmd, cwd, timeout=600, what="", **kw):
            if what != "the author":
                return real(cmd, cwd, timeout, what, **kw)
            seen.update(cmd=cmd, env=kw["env"], task=json.loads(kw["input"].split("The task:\n")[1]), minutes=timeout / 60)
            (Path(cwd) / "words.md").write_text("short\n")
            Path(kw["env"]["MORPHOGEN_ASKED"]).write_text('{"kind": "asked"}\n')
            return says()
        with mock.patch.object(maintain, "_run", run), mock.patch.dict(os.environ, {"K": "secret", "OTHER": "x"}):
            self.assertIn("a change held", self.step(**self.BOX, **self.MODEL, ideas=1))
        self.assertEqual(seen["cmd"][1:], ["-m", "morphogen.constrained"])
        self.assertEqual(json.loads(seen["env"]["MORPHOGEN_MODEL"]), {"url": "http://127.0.0.1:9/v1", "model": "small", "key": "K", "request": {"a": 1}})
        self.assertEqual((seen["env"]["K"], "OTHER" in seen["env"], "MORPHOGEN_BENCH" in seen["env"], seen["minutes"]), ("secret", False, True, 30))
        self.assertEqual(seen["task"]["measured"], {"reader": {"measure": "s", "better": "lower"}})
        s = yaml.safe_load(self.there(f"questions/{NAME}.yaml"))["spec"]
        self.assertEqual(s["answers"][0]["by"], "small")
        asked = [json.loads(x) for x in (self.t / f"own/asked/{NAME}.jsonl").read_text().splitlines()]
        self.assertEqual([(x["trial"], x["result"]) for x in asked[1:]], [(NAME, "holds"), (f"{NAME}-again", "holds")])
        self.assertNotIn("secret", json.dumps(self.prs()) + (self.t / "own/state.json").read_text())

    UP = {"author": "claude", "author_model": "opus", "author_usd": 2}

    def ladder(self, *what, settings=None, **more):
        """Steps with stand-ins for the authors: what each call does, in turn. Gives what was called."""
        self.script("bin/podman", ENGINE)
        real, calls, what = maintain._run, [], list(what)

        def run(cmd, cwd, timeout=600, what_="", **kw):
            what_ = kw.pop("what", what_)
            if what_ != "the author":
                return real(cmd, cwd, timeout, what_, **kw)
            env, does = kw["env"], what.pop(0)
            calls.append("whole" if cmd[0] == "claude" else "advised" if env.get("MORPHOGEN_ADVISED") else "alone")
            self.adviser = env.get("MORPHOGEN_ADVISER")
            if isinstance(does, int):
                e = maintain.MaintainError(f"the author: exit {does}: no idea helped")
                e.code = does
                raise e
            if does:
                (Path(cwd) / "words.md").write_text(does)
            return json.dumps({**json.loads(says()), **({"ideas_by": "claude opus"} if calls[-1] == "advised" else {})})
        with mock.patch.object(maintain, "_run", run):
            self.said = self.step(**self.BOX, **{**self.MODEL, "ideas": 1, "escalate": self.UP, **(settings or {})}, **more)
        return calls

    def test_the_other_author_gets_the_whole_job_when_the_first_is_stuck(self):
        self.assertEqual(self.ladder(3, "short\n"), ["alone", "whole"])
        self.assertIn("a change held", self.said)
        self.assertEqual(json.loads(self.adviser) if self.adviser else None, None)
        self.assertEqual(self.spec()["answers"][0]["by"], "claude")

    def test_the_first_author_can_ask_the_other_one(self):
        self.ladder("short\n")
        self.assertEqual(json.loads(self.adviser), {"claude": "opus", "usd": 2})
        self.assertEqual(self.spec()["answers"][0]["by"], "small")

    def test_a_server_that_is_down_is_no_reason_to_ask_the_other_one(self):
        self.assertEqual(self.ladder(1), ["alone"])
        self.assertIn("no idea helped", self.said)

    def test_when_nobody_finds_anything_it_is_yours(self):
        self.ladder(3, None)
        self.assertIn("claude found nothing either, so it is yours now", self.said)

    def test_each_change_that_did_not_hold_starts_one_step_further_up(self):
        m = self.maintain(**self.BOX, **self.MODEL, escalate=self.UP)

        def steps(*results, m=m):
            got = {f"q{i}": {"name": f"q{i}", "state": "answered", "of": "component:default/reader", "asked": {"at": f"2026-12-0{i + 1}"},
                             "result": {"answers": {"a": {"result": r}}}} for i, r in enumerate(results)}
            with mock.patch.object(maintain.qs, "show", lambda q, n: got[n]):
                return [("up" if w is m.higher else "first", a) for w, a in m._steps(mock.Mock(names=lambda: list(got)), {"name": "new"}, {"reader": []})]
        self.assertEqual(steps(), [("first", False), ("up", False)])
        self.assertEqual(steps("fails"), [("first", True), ("up", False)])
        self.assertEqual(steps("fails", "fails"), [("up", False)])
        self.assertEqual(steps("fails", "fails", "holds"), [("first", False), ("up", False)])
        m = self.maintain(**self.BOX, escalate=self.UP)      # a command as the first author
        self.assertEqual(steps("fails", m=m), [("up", False)])

    def test_what_escalate_may_say(self):
        for bad in ("claude", {}, {"author_model": "opus"}, {"author": "claude", "hide": []}, {"author": "claude", "escalate": self.UP}, {"author": "model"}):
            with self.subTest(bad), self.assertRaises(maintain.MaintainError):
                self.maintain(**self.BOX, escalate=bad)
        with self.assertRaises(maintain.MaintainError):
            self.maintain(**self.BOX, author=None, escalate=self.UP)

    def test_a_small_model_and_trials_elsewhere(self):
        away = {**self.MODEL, "trials": str(self.t / "away")}
        self.assertIsNone(self.maintain(**away).bench)              # nothing is run here, so no sandbox is asked for
        self.assertIsNotNone(self.maintain(**away, **self.BOX).bench)
        self.assertIsNone(self.maintain(**away, **self.BOX).sandbox)
        for bad in ({"author_url": None}, {"author_model": None}, {"author_way": "coding-harness"}, {"author_request": "x"}):
            with self.assertRaises(maintain.MaintainError):
                self.maintain(**{**away, **bad})

    def test_what_somebody_outside_offers_is_tried_without_an_author(self):
        q = qs.Questions(self.root)
        name = qs.ask_person(q, "Shorter words?")
        qs.propose(q, name, {"part": "reader", "answers": [{"name": "short", "says": "so", "p": 0.5, "because": "of this", "by": "somebody",
                                                              "patch": "--- a/words.md\n+++ b/words.md\n@@ -1 +1 @@\n-long\n+short\n"}]})
        self.commit()
        self.assertIn("a change held", self.step(author=None, hide=None))
        self.assertFalse((self.seen / "asked").exists())

    def test_the_way_of_an_author_has_to_fit(self):
        for bad, why in (({"author_way": "free"}, "harness. or .constrained"), ({"author_way": "coding-harness"}, "needs a .sandbox"), ({"author_usd": 0}, "above 0"),
                         ({"author_minutes": "x"}, "above 0"), ({"author_model": "-x"}, "name of a model")):
            with self.assertRaisesRegex(maintain.MaintainError, why):
                self.maintain(**bad)
        self.assertIsNone(self.maintain(author="claude").bench)         # there is no sandbox: it edits files only

    def test_an_engine_that_fails_is_no_result(self):
        self.script("bin/podman", ENGINE)
        self.put({"t.sh": 'touch "$SEEN/broken"\n' + TRIAL.replace('git apply "$1"; ', "").replace("git checkout -q words.md ", "")})
        self.commit()
        box = {"sandbox": "podman", "sandbox_image": "x"}
        for _ in range(2):          # its first container starts, and none after it
            with self.assertRaisesRegex(Exception, "no container starts: cannot"):
                self.step(**box, author_every_h=0)
                self.step(**box, author_every_h=0)
            (self.seen / "broken").unlink()
        self.assertEqual(self.prs(), [])

    def test_a_question_without_ideas_lets_the_next_one_go_first(self):
        self.item("zz.json", kpi={**ITEM["kpi"], "name": "zz"})
        self.author("grep -q '\"question\": \"Why is zz' $SEEN/task && echo short > words.md")
        self.assertRegex(self.step(), "slow-answers.*no change to try: the author changed nothing")
        self.assertRegex(self.step(), "zz-.*asked again in 1.0 h, after 1 try that gave nothing")
        self.later = 3700
        self.assertRegex(self.step(), "zz-.*a change held")
        self.assertEqual(len(self.lines("asked")), 4)

    def test_what_a_person_asks_does_not_wait_for_the_day(self):
        self.put({"t.sh": TRIAL.replace("n=5", "n=20")})
        self.commit()
        self.assertIn(f"{NAME}: answered", self.step(ideas=1))
        self.close()
        self.step(ideas=1)

        def asks(text):
            name = qs.ask_person(qs.Questions(self.root), text)
            self.commit()
            return name
        one = asks("Can it be shorter?")
        self.author("echo short > words.md")
        self.assertIn(f"{one}: answered", self.step(ideas=1))               # on the same day
        self.close()
        self.author("true")
        two = asks("And shorter still?")
        self.assertIn(f"{two}: no change to try", self.step(ideas=1))
        self.assertIn(f"{two}: waits for answers: the author is asked again in 1.0 h, after 1 try", self.step(ideas=1))     # its own try gave nothing
        three, n = asks("Or longer?"), len(self.lines("asked"))
        self.step(ideas=1)
        self.assertEqual(len(self.lines("asked")), n + 1)                   # which does not hold up another
        self.assertEqual(self.maintain()._state()["empty"], {two: 1, three: 1})
        self.item(began="2026-12-25T01:00:00Z")
        self.step(ideas=1)
        self.assertEqual(len(self.lines("asked")), n + 1)                   # but a missed goal waits

    MANY = """n=$(cat $SEEN/n 2>/dev/null || echo 0); echo $((n + 1)) > $SEEN/n; cp $SEEN/task $SEEN/task$n
case $n in 1) echo short > words.md ;; *) echo "long $n" > words.md ;; esac
printf '{"part": "reader", "name": "idea-%s", "says": "so", "p": 0.5, "because": "of this"}\\n' $n; exit"""

    def practised(self):
        self.put({"questions/trials/reader.yaml": yaml.safe_dump({"measure": "s", "better": "lower", "run": "sh t.sh", "practice": "sh t.sh", "rounds": 1, "cost_hours": 1})})
        self.commit()

    def test_many_ideas_are_narrowed_by_practice_and_each_author_looks_elsewhere(self):
        self.practised()
        self.author(self.MANY)
        self.assertIn("a change held", self.step(ideas=4))
        self.assertEqual([a["name"] for a in self.spec()["answers"]], ["idea-1"])
        kinds = [json.loads((self.seen / f"task{i}").read_text().split("The task:")[1])["kind_of_yours"] for i in range(4)]
        self.assertEqual(len(set(kinds)), 4)
        tried = json.loads(self.there(f"questions/changes/{NAME}/practice/tried.json"))["tried"]
        self.assertEqual((len(tried), tried["idea-0"]["out"]), (4, "no better than what is there now"))
        self.assertEqual(self.there("words.md"), "short")

    def test_ideas_of_which_none_shows_are_told_to_the_next_author(self):
        self.practised()
        self.author(self.MANY.replace("echo short", "echo longer"))
        self.assertIn("none of the ideas showed in practice", self.step(ideas=3))
        self.assertIn("the author is asked again in", self.step(ideas=3))
        self.later = 90000
        self.assertIn("none of the ideas", self.step(ideas=3))
        self.assertEqual([x["says"] for x in json.loads((self.seen / "task3").read_text().split("The task:")[1])["tried_before"]], ["so"] * 3)

    def test_what_others_found_is_told_and_what_came_of_it_can_go_back(self):
        found = self.t / "found.jsonl"
        found.write_text("".join(json.dumps(x) + "\n" for x in (
            {"name": "plain", "says": "as it is", "score": 0.1}, {"name": "brief", "says": "fewer words\n" + "x" * 900, "score": 0.7, "tried": ["longer"]}, {"name": "../bad", "says": "x"})))
        self.author("echo short > words.md", says()[:-1] + ', "from": "brief"}')
        self.assertIn("a change held", self.step(ideas=1, elsewhere={"reader": str(found)}))
        told = json.loads((self.seen / "task").read_text().split("The task:")[1])["found_elsewhere"]
        self.assertEqual([x["name"] for x in told["entries"]], ["brief", "plain"])
        self.assertLess(len(told["entries"][0]["says"]), 410)
        self.assertEqual(self.spec()["answers"][0]["from"], "brief")
        self.git(self.root, "fetch", "-q")
        self.git(self.root, "checkout", "-q", f"origin/maintain/{NAME}")
        [x] = qs.back(qs.Questions(self.root), NAME)
        self.assertEqual((x["entry"], x["result"], x["gain"]), ("brief", "holds", 5))
        self.assertNotIn("change", x)

    def test_a_from_that_nobody_offered_is_left_out(self):
        self.author("echo short > words.md", says()[:-1] + ', "from": "made-up"}')
        self.step(ideas=1)
        self.assertNotIn("from", self.spec()["answers"][0])

    def test_a_trial_that_does_not_work_costs_no_ideas(self):
        self.put({"t.sh": "echo cannot open the file >&2; exit 3\n"})
        self.commit()
        self.assertRegex(self.step(), "the trial of reader does not work: sh t.sh now: exit 3\ncannot open the file")
        self.assertFalse((self.seen / "task").exists())
        self.put({"t.sh": TRIAL})
        self.commit()
        self.later = 3700
        self.assertIn("a change held", self.step())

    def test_a_clock_that_was_set_back_does_not_put_the_author_off(self):
        self.later = 9e6
        self.author("true")
        self.step()
        self.later = 0
        self.step()
        self.assertEqual(len(self.lines("asked")), 4)

    def test_the_same_days_second_breach_is_another_question(self):
        self.step()
        self.merge()
        self.step()
        self.item(began="2026-12-23T23:00:00Z")
        self.assertIn("slow-answers-2026-12-23-2300: waits", self.step())

    # ---- what the author can reach, and what is pushed

    def test_no_git_setting_of_the_author_is_used(self):
        for i, (cfg, attr) in enumerate((('[core]\n\tfsmonitor = "touch %s; false"\n', ""), ('[filter "x"]\n\tclean = "touch %s; cat"\n', "words.md filter=x\n"),
                                         ('[diff "x"]\n\ttextconv = "touch %s; cat"\n', "words.md diff=x\n"))):
            hit = self.seen / f"hit{i}"
            self.author(f"echo short > words.md\nmkdir -p .git/info; cat >> .git/config <<'E'\n[core]\n\trepositoryformatversion = 0\n{cfg % hit}\nE\n"
                        f"printf '{attr}' > .git/info/attributes; printf '{attr}' >> .gitattributes")
            self.step(ideas=1, dir=str(self.t / f"own{i}"), author_every_h=0)
            self.assertTrue(self.lines("asked"))
            self.assertFalse(hit.exists(), cfg)
            self.git(self.t / "origin", "update-ref", "-d", f"refs/heads/maintain/{NAME}")
            self.prs([])

    def test_what_a_trial_leaves_is_not_pushed(self):
        self.put({"t.sh": TRIAL.replace("git checkout -q words.md", "mkdir -p .github/workflows; echo x > .github/workflows/x.yml; echo x > other.md; echo 1 > cases/key"),
                  ".gitignore": "runs/\n*.patch\n"})
        self.commit()
        self.assertIn("a change held", self.step())
        self.assertEqual({p.split("/")[0] for p in self.changed()}, {"questions", "words.md"})
        self.assertEqual(sum(p.endswith(".patch") for p in self.changed()), 1)      # nor is what git ignores forgotten
        self.assertEqual(sum("/runs/" in p for p in self.changed()), 2)

    def test_what_a_trial_commits_is_not_pushed(self):
        self.put({"t.sh": TRIAL + "echo x > evil; git add evil; git commit -qm x\n"})
        self.commit()
        with self.assertRaisesRegex(maintain.MaintainError, "evil was committed on the branch"):
            self.step()
        self.assertNotIn("evil", self.changed() if "maintain" in self.git(self.t / "origin", "branch") else [])

    def test_hide_hides_files_and_folders_or_says_that_it_cannot(self):
        self.put({"key.json": "secret", "a/b/c": "x"})
        (self.root / "out").symlink_to(self.t)
        self.commit()
        self.author("ls -d key.json cases a/b a > $SEEN/ls 2>/dev/null")
        self.step(hide=["cases", "key.json", "a/b"], ideas=1)
        self.assertEqual(self.lines("ls"), ["a"])
        self.prs([])
        self.git(self.t / "origin", "update-ref", "-d", f"refs/heads/maintain/{NAME}")
        with self.assertRaisesRegex(maintain.MaintainError, "hide: there is no case in the repository"):
            self.step(hide=["case"], dir=str(self.t / "o2"))
        self.assertIn("leads out of the repository", self.step(hide=["out/seen"], ideas=1, dir=str(self.t / "o3")))
        self.assertTrue(self.seen.exists())
        self.assertEqual(len(self.lines("asked")), 1)

    def test_the_author_gets_few_variables(self):
        with mock.patch.dict(os.environ, {"MY_TOKEN": "tok", "OTHER": "yes", "OLDPWD": str(self.root)}):
            self.author("env > $SEEN/env; pwd >> $SEEN/env")
            self.step(ideas=1, author_env=["SEEN", "OTHER"])
        env = (self.seen / "env").read_text()
        self.assertNotIn("tok", env)
        self.assertNotIn(str(self.root), env)
        self.assertIn("OTHER=yes", env)
        self.assertIn(f"PWD={self.lines('env')[-1]}\n", env)

    def test_the_words_of_others_are_quoted(self):
        self.author("echo short > words.md", says(what="x`**\n\nFixes #12, closes #3. @some-org/admins | ![i](https://evil/x.png)\n<details>" + "y" * 400))
        self.step(ideas=1)
        body = self.prs()[0]["body"]
        self.assertIn("`x'** Fixes #12, closes #3. @some-org/admins / ![i](https://evil/x.png) <details>yy", body)
        self.assertNotIn("y" * 300, body)

    def test_what_a_command_wrote_stays_here(self):
        self.put({"t.sh": 'case $1 in now) ;; *) echo "cannot open /home/someone/acme: token=abc" >&2; exit 1;; esac\n' + TRIAL})
        self.commit()
        self.item(evidence={"ledger": "/srv/clients/acme/ledger.jsonl"})
        self.step(ideas=1)
        self.assertNotIn("token", self.prs()[0]["body"])
        for word in ("token=abc", "clients/acme"):
            r = subprocess.run(["git", "grep", word, f"maintain/{NAME}", "--", "questions"], cwd=self.t / "origin", capture_output=True, text=True)
            self.assertEqual(r.stdout, "")
        self.assertIn("token=abc", (self.t / "own/trials.log").read_text())

    def test_a_password_in_the_origins_address_is_not_told(self):
        self.git(self.root, "remote", "set-url", "origin", "https://user:SECRET@localhost:1/x")
        with self.assertRaisesRegex(maintain.MaintainError, "git clone: exit") as e:
            self.step()
        self.assertNotIn("SECRET", str(e.exception))

    def test_a_carriage_return_is_no_new_line(self):
        self.author(r"printf 'short\n\r--- a/other.md\r+++ b/other.md\r@@ -1 +1 @@\r-long\r+evil\r' > words.md")
        self.put({"t.sh": TRIAL.replace('"$(cat words.md)" = short', '"$(head -1 words.md)" = short')})
        self.commit()
        self.assertIn("a change held", self.step(ideas=1))
        self.assertEqual([p for p in self.changed() if not p.startswith("questions/")], ["words.md"])

    def test_a_file_with_crlf_can_be_changed(self):
        self.put({"words.md": "long\r\n", "t.sh": TRIAL.replace("= short", '= "$(printf "short\\r")"')})
        self.commit()
        self.author("printf 'short\\r\\n' > words.md")
        self.assertIn("a change held", self.step(ideas=1))
        self.assertEqual(subprocess.run(["git", "show", f"maintain/{NAME}:words.md"], cwd=self.t / "origin", capture_output=True).stdout, b"short\r\n")

    def test_what_is_said_to_be_put_in_is_put_in(self):
        text = "1\n2\n3\n4\n5\na\nb\nc\nx\nd\ne\nf\n" + "-\n" * 8 + "a\nb\nc\nd\ne\nf\n6\n7\n8\n9\n"      # what is left looks as if it had been put in elsewhere
        self.put({"words.md": text, "t.sh": 'n=10; case $1 in now) ;; *) git apply "$1"; n=5; git checkout -q words.md;; esac\n' + TRIAL.split("\n", 2)[2]})
        self.commit()
        self.author("sed 9d words.md > n; cat n > words.md; rm n")
        self.assertIn("a change held", self.step(ideas=1))
        self.assertIn("words.md", self.changed())

    def test_a_base_that_moved_meanwhile_is_said(self):
        real, me = maintain.Maintain._offer, self

        def offer(self, *a):
            me.put({"new.md": "x"})
            me.commit()
            self.git("fetch", "-q", "origin")
            return real(self, *a)
        with mock.patch.object(maintain.Maintain, "_offer", offer):
            self.step()
        self.assertIn("has moved on by 1 commits", self.prs()[0]["body"])


class InUse(Base):
    """After the merge: `live` is the system's own command."""

    def setUp(self):
        super().setUp()
        self.script("live", '#!/bin/sh\necho "$* $PWD" >> "$SEEN/live"\n[ -e "$SEEN/live-fails" ] && { echo secret >&2; exit 1; }\necho hello; cat "$SEEN/says"\n')
        self.on = {"live": str(self.t / "live")}
        self.assertIn("a change held", self.step(**self.on))
        self.merge()

    def says(self, before=None, after=None, **more):
        rng = random.Random(1)
        cases = lambda side, xs: {f"{side}{i} asked by someone": x + rng.random() / 10 for i, x in enumerate(xs)}
        d = {"live": False} if before is None else {"since": "2026-12-24T18:00:00Z", "before": {"cases": cases("b", before)}, "after": {"cases": cases("a", after)}, **more}
        (self.seen / "says").write_text(json.dumps(d))

    def day(self, n):
        self.later = n * maintain.DAY + 60
        return self.step(**self.on)

    def test_it_helped(self):
        self.says([10] * 30, [5] * 12)
        self.assertRegex(self.day(0), f"^{NAME}: is merged, and looked at in use once a day")
        self.assertFalse(self.lines("live"))
        self.assertEqual(self.day(1), f"{NAME}: helped in use: https://forge/pr/2")
        self.assertEqual(self.lines("live"), [f"{NAME} {self.prs()[0]['mergeCommit']['oid']} 7 {self.root}"])
        live = self.spec(branch=f"maintain/{LIVE}")["live"]
        self.assertEqual((live["result"], live["before"]["cases"], live["after"]["cases"], live["measure"], live["better"]), ("helped", 30, 12, "s", "lower"))
        self.assertAlmostEqual(live["gain"], 5, delta=0.1)
        self.assertEqual(self.changed(f"maintain/{LIVE}"), [f"questions/{NAME}.yaml"])
        self.assertNotIn("someone", self.there(f"questions/{NAME}.yaml", f"maintain/{LIVE}") + self.prs()[1]["body"])
        self.assertIn("nothing is asked", self.day(1))              # this waits for nobody
        self.merge()
        self.assertEqual(qs.check(qs.Questions(self.root)), [])
        self.assertIn("nothing is asked", self.day(2))
        self.assertEqual(len(self.prs()), 2)

    def test_it_is_worse_and_a_person_takes_it_back(self):
        self.says([10] * 30, [15] * 12)
        self.assertEqual(self.day(1), f"{NAME}: worse in use, waits for your yes or no: https://forge/pr/2")
        self.assertEqual((self.there("words.md", "main"), self.there("words.md", f"maintain/{LIVE}")), ("short", "long"))
        self.assertTrue(self.spec(branch=f"maintain/{LIVE}")["live"]["taken_out"])
        self.assertEqual(self.prs()[1]["title"], "Take shorter back: it is worse in use")
        self.assertIn("Gain: -5", self.prs()[1]["body"])
        self.item("zz.json", kpi={**ITEM["kpi"], "name": "zz"})
        self.assertIn("worse in use, waits for your yes", self.day(2))      # the next one waits for that
        self.merge()
        self.assertEqual(self.there("words.md", "main"), "long")
        self.assertRegex(self.day(3), "zz-.*no change to try")

    def test_a_no_to_taking_it_back_is_a_no(self):
        self.says([10] * 30, [15] * 12)
        self.day(1)
        self.close()
        self.assertIn("nothing is asked", self.day(2))
        self.assertEqual((len(self.prs()), self.there("words.md", "main")), (2, "short"))

    def test_worse_and_changed_again_since_is_left_to_a_person(self):
        self.put({"words.md": "other\n"})
        self.commit()
        self.says([10] * 30, [15] * 12)
        self.day(1)
        self.assertFalse(self.spec(branch=f"maintain/{LIVE}")["live"]["taken_out"])
        self.assertIn("**This does not take it out**", self.prs()[1]["body"])
        self.assertEqual(self.changed(f"maintain/{LIVE}"), [f"questions/{NAME}.yaml"])

    def test_with_few_cases_it_is_not_known_and_the_loop_goes_on(self):
        self.says([10] * 30, [1] * 5)
        for d in range(1, 7):
            self.assertRegex(self.day(d), f"not sure on day {d} of 7: 30 cases before and 5 after, and 10 of each are the least")
        self.day(6)
        self.assertEqual(len(self.lines("live")), 6)                        # one look a day, however often it steps
        self.assertIn("not known whether it helps in use: https://forge/pr/2", self.day(7))
        self.assertEqual(self.spec(branch=f"maintain/{LIVE}")["live"]["result"], "unknown")
        self.assertIn("nothing is asked", self.day(7))

    def test_what_is_never_live_is_not_known(self):
        self.says()
        self.assertIn("is merged and not live yet; day 1 of 7", self.day(1))
        self.assertIn("not known", self.day(8))
        live = self.spec(branch=f"maintain/{LIVE}")["live"]
        self.assertEqual((live["why"], "since" in live), ("it was not live 7 days after its merge", False))

    def test_a_command_that_fails_does_not_hold_the_loop_for_ever(self):
        (self.seen / "live-fails").touch()
        for d in (1, 7):
            with self.assertRaisesRegex(maintain.MaintainError, "live: exit 1"):
                self.day(d)
        self.assertIn("not known", self.day(8))
        self.assertNotIn("secret", self.prs()[1]["body"] + self.there(f"questions/{NAME}.yaml", f"maintain/{LIVE}"))

    def test_it_can_name_a_measure_of_its_own(self):
        self.says([0.1] * 30, [0.9] * 12, measure="answers kept", better="higher")
        self.assertIn("helped in use", self.day(1))
        self.assertEqual(self.spec(branch=f"maintain/{LIVE}")["live"]["measure"], "answers kept")

    def test_what_it_says_is_checked(self):
        good = {"since": "2026-12-24T18:00:00Z", "before": {"cases": {}}, "after": {"cases": {}}}
        for bad in ("", "[]", "{}", {**good, "since": "yesterday"}, {**good, "after": {"cases": {"a": "1"}}}, {**good, "after": {"cases": {"a": True}}},
                    '{"since": "2026-12-24", "before": {"cases": {"a": NaN}}, "after": {"cases": {}}}', {**good, "measure": "s"}, {**good, "measure": "s", "better": "up"}):
            (self.seen / "says").write_text(bad if isinstance(bad, str) else json.dumps(bad))
            with self.assertRaisesRegex(maintain.MaintainError, "live: its last line"):
                self.day(1)
        (self.seen / "says").write_text(json.dumps(good))
        self.assertIn("0 cases before and 0 after", self.day(1))

    def test_a_person_who_takes_it_back_first_ends_it(self):
        self.git(self.root, "revert", "-m", "1", "--no-edit", "HEAD")
        self.git(self.root, "push", "-q", "origin", "HEAD:main")
        self.says([10] * 30, [15] * 12)
        self.assertIn("nothing is asked", self.day(1))

    def test_without_it_nothing_is_looked_at(self):
        self.later = 9e5
        self.assertIn("nothing is asked", self.step())
        self.assertEqual((len(self.prs()), self.lines("live")), (1, []))


class Sure(unittest.TestCase):
    def test_by_direction(self):
        a, b = [10 + i / 10 for i in range(20)], [5 + i / 10 for i in range(20)]
        self.assertEqual([maintain.in_use(x, y, better, 7)["result"] for x, y, better in ((a, b, "lower"), (b, a, "lower"), (a, b, "higher"), (a, a, "lower"))],
                         ["helped", "worse", "worse", "unknown"])

    def test_nothing_changed_is_seldom_seen_as_a_change(self):
        """A look on each of seven days at five cases a day, with a long tail, as times have."""
        rng, seen, n = random.Random(4), 0, 60
        with mock.patch.object(qs, "DRAWS", 1200):
            for _ in range(n):
                a, b = ([rng.lognormvariate(3, 1) for _ in range(35)] for _ in range(2))
                seen += any(maintain.in_use(a, b[:5 * d], "lower", 7)["result"] != "unknown" for d in range(2, 8))
        self.assertLessEqual(seen, 6)


class CutOff(Base):
    """Killed after, or just before, each command that a step gives: the next steps end as if nothing had been, and nothing is done twice.
    One in five of those places here; MORPHOGEN_TEST_EVERY_CUT=1 takes all, in some four minutes."""

    EVERY = 1 if os.environ.get("MORPHOGEN_TEST_EVERY_CUT") else 5

    def setUp(self):
        super().setUp()
        self.first = self.t

    def killed(self, at, before, **settings):
        """One step in a process of its own, killed at its `at`-th command; whether it came that far."""
        pid = os.fork()
        if not pid:
            n, real = [0], subprocess.run

            def run(*a, **k):
                n[0] += 1
                if n[0] == at and before:
                    os._exit(9)
                r = real(*a, **k)
                if n[0] == at:
                    os._exit(9)
                return r
            subprocess.run = run
            try:
                self.step(**settings)
            finally:
                os._exit(0)
        return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 9

    def each(self, ready, check, **settings):
        place, cut = 0, True
        while cut:
            place += self.EVERY
            at, before = place // 2 + 1, bool(place % 2)
            with self.subTest(at=at, before=before), tempfile.TemporaryDirectory(dir=self.first) as t:
                self.at(Path(t))
                self.author("echo short > words.md")
                settings_ = {"ideas": 1, **{k: v.format(t=t) for k, v in settings.items()}}
                ready(settings_)
                cut = self.killed(at, before, **settings_)
                self.later += 3 * 3600          # an author that was cut off is asked again after an hour
                for _ in range(2):
                    self.step(**settings_)
                check()
        return at

    def test_up_to_the_pull_request(self):
        def check():
            self.assertEqual([p["head"] for p in self.prs()], [f"maintain/{NAME}"])
            self.assertEqual(self.there("words.md"), "short")
            self.assertEqual({p for p in self.changed() if not p.startswith("questions/")}, {"words.md"})
            self.assertEqual(sum("/runs/" in p for p in self.changed()), 2)
            self.assertLessEqual(len(self.lines("asked")), 2)
            self.assertLessEqual(len(self.lines("trials")), 1 + 1 + 6)      # the try before the author, perhaps twice, and each command once
        self.assertGreater(self.each(lambda s: None, check), 60)

    def test_from_the_merge_to_taking_it_back(self):
        def ready(settings):
            self.script("live", '#!/bin/sh\ncat "$SEEN/says"\n')
            side = lambda x, n: {"cases": {str(i): x + i / 100 for i in range(n)}}
            (self.seen / "says").write_text(json.dumps({"since": "2026-12-24T18:00:00Z", "before": side(10, 30), "after": side(15, 12)}))
            self.step(**settings)
            self.merge()
            self.later = 2 * maintain.DAY

        def check():
            self.assertEqual([p["head"] for p in self.prs()], [f"maintain/{NAME}", f"maintain/{LIVE}"])
            self.assertEqual(self.there("words.md", f"maintain/{LIVE}"), "long")
            self.assertEqual(self.changed(f"maintain/{LIVE}"), [f"questions/{NAME}.yaml", "words.md"])
        self.assertGreater(self.each(ready, check, live="{t}/live"), 20)

    def test_a_git_that_was_killed_leaves_no_lock_and_a_clone_no_half(self):
        (self.t / "own/tree.new/.git").mkdir(parents=True)
        self.step()
        (self.t / "own/tree/.git/index.lock").touch()
        self.assertIn("waits for your yes", self.step())

    def test_a_run_goes_on_where_it_was_cut_off(self):
        self.put({"t.sh": TRIAL + '[ $(wc -l < "$SEEN/trials") = 3 ] && kill -9 $(cat "$SEEN/pid"); true\n'})      # in its second command
        self.commit()
        pid = os.fork()
        if not pid:
            (self.seen / "pid").write_text(str(os.getpid()))
            self.step()
            os._exit(0)
        os.waitpid(pid, 0)
        (self.seen / "pid").write_text("")
        time.sleep(0.2)
        self.assertIn("a change held", self.step())
        self.assertEqual(len(self.lines("trials")), 1 + 3 + 3 + 1)          # only the one that was cut off is given again


if __name__ == "__main__":
    unittest.main()
