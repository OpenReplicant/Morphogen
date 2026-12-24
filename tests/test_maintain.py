"""Morphogen over a system (morphogen/maintain.py): from a breach to a pull request, one question at a time, with stand-ins for the
author, the place where trials run and GitHub. Nothing here touches the network or a model."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from morphogen import maintain, questions as qs
from tests.test_questions import ITEM

NAME = "slow-answers-2026-12-23"
SAYS = '{"part": "reader", "name": "NAME", "says": "it is shorter", "p": 0.5, "because": "of this"}'
AUTHOR = f"""#!/bin/sh
cat >> "$SEEN/task"; ls -A > "$SEEN/files"
n=$(cat "$SEEN/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$SEEN/n"
case $n in 0) echo short > words.md; echo 'I made it short.'; echo '{SAYS.replace("NAME", "shorter")}' ;;
  *) echo x > other.md; echo '{SAYS.replace("NAME", "elsewhere")}' ;; esac
"""
GH = """#!/bin/sh
case "$2" in
  list) echo '[]' ;;
  create) cat > "$SEEN/pr"; echo "$*" > "$SEEN/pr-args"; echo https://forge/pr/1 ;;
  view) printf '{"state":"%s"}' "$(cat "$SEEN/state")" ;;
esac
"""
AWAY = """#!/bin/sh
echo "$*" >> "$SEEN/away"
case $1 in
  status) cat "$SEEN/where" ;;
  run) echo running > "$SEEN/where" ;;
  get) cp -r "$SEEN/runs" questions/ ;;
esac
"""
TRIAL = """n=10; case $1 in now) ;; *) git apply "$1"; [ "$(cat words.md)" = short ] && n=5; git checkout -q words.md ;; esac
printf '{"cases": {"1": %s, "2": %s, "3": %s, "4": %s, "5": %s}}\\n' $n $n $n $n $n
"""


class Maintaining(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        t = self.t = Path(tmp.name)
        self.root, self.seen, self.work = t / "root", t / "seen", t / "work"
        for d in (self.root / "questions/trials", self.root / "cases", self.seen, self.work, t / "bin"):
            d.mkdir(parents=True)
        for name, text in (("bin/gh", GH), ("author", AUTHOR), ("away", AWAY)):
            (t / name).write_text(text)
            (t / name).chmod(0o755)
        self.enterContext(mock.patch.dict(os.environ, {
            "SEEN": str(self.seen), "PATH": f"{t / 'bin'}:{os.environ['PATH']}", "GIT_CONFIG_GLOBAL": "/dev/null"}))
        entity = {"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "reader"},
                  "spec": {"type": "prompt", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": "words.md"}}}
        for name, text in (("catalog-info.yaml", yaml.safe_dump(entity)), ("words.md", "long\n"), ("other.md", "long\n"), ("cases/key", "no\n"),
                           ("t.sh", TRIAL), ("questions/trials/reader.yaml", yaml.safe_dump(
                               {"measure": "s", "better": "lower", "run": "sh t.sh", "rounds": 1, "cost_hours": 1}))):
            (self.root / name).write_text(text)
        self.git(t, "init", "-q", "--bare", "-b", "main", "origin")
        self.git(self.root, "init", "-q", "-b", "main")
        for k, v in (("user.name", "a"), ("user.email", "a@localhost")):
            self.git(self.root, "config", k, v)
        self.git(self.root, "remote", "add", "origin", str(t / "origin"))
        self.commit()
        (self.work / "slow-answers.json").write_text(json.dumps(ITEM))

    def git(self, cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git(self.root, "add", "-A")
        self.git(self.root, "commit", "-q", "-m", "x")
        self.git(self.root, "push", "-q", "origin", "HEAD:main")

    def step(self, **settings):
        c = {"work": str(self.work), "author": str(self.t / "author"), "dir": str(self.t / "own"), "hide": ["cases"], **settings}
        return maintain.Maintain(self.root, {"maintain": {k: v for k, v in c.items() if v is not None}}).step()

    def there(self, path, branch=f"maintain/{NAME}"):
        return self.git(self.t / "origin", "show", f"{branch}:{path}")

    def test_from_a_breach_to_a_pull_request_and_on(self):
        self.assertEqual(self.step(), f"{NAME}: a change held: https://forge/pr/1")
        self.assertEqual(self.there("words.md"), "short")
        self.assertEqual(self.there("words.md", "main"), "long")            # nothing is merged
        self.assertEqual((self.root / "words.md").read_text(), "long\n")    # nor is the operator's checkout touched
        self.assertEqual(self.git(self.root, "status", "--porcelain"), "")
        s = yaml.safe_load(self.there(f"questions/{NAME}.yaml"))["spec"]
        self.assertEqual(list(s["result"]["answers"]), ["shorter"])         # the second idea was outside the part
        self.assertIn("It held in the trial", (self.seen / "pr").read_text())
        self.assertNotIn("cases", (self.seen / "files").read_text().split())
        self.assertIn('"reader": [\n   "words.md"', (self.seen / "task").read_text())

        (self.seen / "state").write_text("OPEN")
        self.assertIn("waits for your yes", self.step())
        (self.seen / "state").write_text("MERGED")
        self.git(self.root, "fetch", "-q")
        self.git(self.root, "merge", "-q", f"origin/maintain/{NAME}")
        self.commit_push()
        self.assertEqual(self.step(), "nothing is asked")
        self.assertEqual([f.name for f in self.work.rglob("*.json")], [f"{NAME}.json"])     # moved to done/
        (self.work / "slow-answers.json").write_text(json.dumps({**ITEM, "began": "2026-12-25T01:00:00Z"}))
        self.assertIn("slow-answers-2026-12-25: waits for answers: the author is asked again in", self.step())

    def commit_push(self):
        self.git(self.root, "push", "-q", "origin", "HEAD:main")

    def test_a_trial_that_runs_elsewhere_is_fetched_when_it_is_done(self):
        away = {"trials": str(self.t / "away")}
        (self.seen / "where").write_text("none")
        self.assertEqual(self.step(**away), f"{NAME}: its trial is started")
        self.assertIn("registered:", self.there(f"questions/{NAME}.yaml"))   # before it runs, and where it is taken from
        self.assertEqual(self.step(**away), f"{NAME}: its trial runs")
        tree = self.t / "elsewhere"
        self.git(self.t, "clone", "-q", "-b", f"maintain/{NAME}", "origin", str(tree))
        qs.run(qs.Questions(tree), NAME)
        (tree / "questions/runs").rename(self.seen / "runs")
        (self.seen / "where").write_text("done")
        self.assertIn("a change held", self.step(**away))
        self.assertEqual([x.split()[0] for x in (self.seen / "away").read_text().splitlines()], ["status", "run", "status", "status", "get"])

    def test_a_trial_that_failed_is_not_started_again(self):
        (self.seen / "where").write_text("failed")
        for _ in range(2):
            self.assertIn("its trial failed", self.step(trials=str(self.t / "away")))
        self.assertNotIn("run ", (self.seen / "away").read_text())

    def test_without_an_author_it_asks_nobody(self):
        self.assertIn("no author is named", self.step(author=None))
        self.assertFalse((self.seen / "task").exists())

    def test_nothing_better_is_told_too(self):
        (self.root / "t.sh").write_text(TRIAL.replace("n=5", "n=20"))
        self.commit()
        self.assertIn(": answered: https://forge/pr/1", self.step())
        self.assertEqual(self.there("words.md"), "long")
        self.assertIn("Nothing that was tried is surely better", (self.seen / "pr").read_text())

    def test_a_setting_that_is_not_one_is_refused(self):
        with self.assertRaisesRegex(maintain.MaintainError, "unknown settings"):
            self.step(merge=True)


if __name__ == "__main__":
    unittest.main()
