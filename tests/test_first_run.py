"""The first run: the commands of docs/start.md, as they are written there, on demos/first-run, with stand-ins for GitHub (`gh`), for the
author (`claude`) and for `podman`. Nothing here touches the network or a model. MORPHOGEN_BIN=FOLDER runs an installed `morphogen` in place of this
checkout's, and MORPHOGEN_TEST_SANDBOX=podman the container engine itself, which fetches the image."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import yaml

from morphogen import files, questions as qs
from tests.test_maintain import ENGINE

ROOT = Path(__file__).resolve().parents[1]
GH = """#!/bin/sh
echo "$*" >> "$SEEN/gh"
case "$1 $2" in
  "repo create") git init -q --bare -b main "$SEEN/origin.git" && git remote add origin "$SEEN/origin.git" && git push -q -u origin main ;;
  "pr list") echo '[]' ;;
  "pr create") cat > "$SEEN/pr"; echo https://forge/pr/1 ;;
  "pr view") echo '{"state":"OPEN"}' ;;
esac
"""
CLAUDE = r"""#!/bin/sh
cat > "$SEEN/task"; ls -A > "$SEEN/files"
if [ -e "$SEEN/second" ]; then
  sed 's/^typed = \(.*\)$/typed = \1[:1]/' suggest.py > new && mv new suggest.py
  echo '{"part": "suggest", "name": "first-letter", "says": "One letter is enough", "p": 0.2, "because": "It is fast, and likely wrong."}'
else
  touch "$SEEN/second"
  sed 's/^import pathlib$/import functools\nimport pathlib/; s/^def distance/@functools.lru_cache(None)\ndef distance/' suggest.py > new && mv new suggest.py
  echo '{"part": "suggest", "name": "keep-distances", "says": "Distances are worked out again and again", "p": 0.8, "because": "It calls itself."}'
fi
"""


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.t, self.seen, bin = Path(tmp.name), Path(tmp.name) / "seen", Path(tmp.name) / "bin"
        self.seen.mkdir()
        bin.mkdir()
        mine = f'#!/bin/sh\nPYTHONPATH="{ROOT}" exec "{sys.executable}" -m morphogen "$@"\n'
        if there := os.environ.get("MORPHOGEN_BIN"):
            mine = f'#!/bin/sh\nexec "{there}/morphogen" "$@"\n'
        self.real = os.environ.get("MORPHOGEN_TEST_SANDBOX", "none") != "none"
        for name, text in (("gh", GH), ("claude", CLAUDE), ("morphogen", mine), *([] if self.real else [("podman", ENGINE)])):
            (bin / name).write_text(text.replace("$SEEN", str(self.seen)))      # an author is given few variables
            (bin / name).chmod(0o755)
        (self.t / "gitconfig").write_text("[user]\nname = a\nemail = a@localhost\n")
        self.env = {**{k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "MORPHOGEN"))}, "PATH": f"{bin}:{os.environ['PATH']}",
                    "SEEN": str(self.seen), "GIT_CONFIG_GLOBAL": str(self.t / "gitconfig"), "HOME": os.environ["HOME"] if self.real else str(self.t)}
        if not self.real:       # never the user's own beside another HOME: a Podman that is called by mistake would harm what they have running
            self.env["XDG_RUNTIME_DIR"] = str(self.t / "run")

    def sh(self, script, cwd, code=0):
        r = subprocess.run(["sh", "-e", "-c", script], cwd=cwd, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, code, f"{script}\n{r.stdout}{r.stderr}")
        return r.stdout + r.stderr

    def project(self, branch="main"):
        d = self.t / "own"
        shutil.copytree(ROOT / "demos/first-run", d)
        self.sh(f"git init -q -b {branch} && git add . && git commit -q -m x", d)
        return d


class FirstRun(Base):
    def test_the_page_from_the_sample_to_a_pull_request(self):
        install, make, *rest = re.findall(r"^```sh\n(.*?)^```$", (ROOT / "docs/start.md").read_text(), re.S | re.M)
        self.assertIn("cp -r morphogen-source/demos/first-run spelling", install)       # done here without the network
        shutil.copytree(ROOT / "demos/first-run", self.t / "spelling")
        self.sh(make, self.t)
        said = [self.sh(x, self.t / "spelling") for x in rest]
        self.assertIn("wrote  questions/trials/suggest.py", said[0])
        self.assertNotIn("Missing", said[0])
        self.assertIn("it works: 6 cases", said[1])
        self.assertNotIn("rights", said[1])
        for _ in range(5):                                  # a step may stop on the way to the pull request, and is taken again
            if "https://forge/pr/1" in said[-1]:
                break
            said.append(self.sh("morphogen maintain", self.t / "spelling"))
        self.assertIn("a change held: https://forge/pr/1", said[-1])
        self.assertIn("first-letter", (self.seen / "pr").read_text())
        self.assertNotIn("cases", (self.seen / "files").read_text().split())
        show = lambda b: self.sh(f"git show {b}:suggest.py", self.seen / "origin.git")
        self.assertNotIn("without a sandbox", said[-1])
        self.assertIn("lru_cache", show("maintain/how-can-suggest-be-faster"))
        self.assertNotIn("lru_cache", show("main"))
        self.assertEqual(self.sh("git status --porcelain", self.t / "spelling"), "")
        self.assertIn("waits", self.sh("morphogen maintain", self.t / "spelling"))


class Init(Base):
    INIT = "morphogen init suggest.py --run 'python3 suggest.py {case}' --cases 'cases/*.txt'"

    def test_it_overwrites_nothing_and_says_what_to_add(self):
        d = self.project()
        mine = {"catalog-info.yaml": "apiVersion: backstage.io/v1alpha1\nkind: System\nmetadata: {name: x}\nspec: {owner: me}\n",
                "morphogen.local.yaml": "sandbox: none\n", "questions/trials/suggest.py": "print(1)\n", ".gitignore": "x"}
        (d / "questions/trials").mkdir(parents=True)
        for f, text in mine.items():
            (d / f).write_text(text)
        said = self.sh(self.INIT, d)
        for f in ("catalog-info.yaml", "morphogen.local.yaml", "questions/trials/suggest.py"):
            self.assertEqual((d / f).read_text(), mine[f])
            self.assertIn(f"kept   {f}", said)
        self.assertIn("    change: suggest.py", said)
        self.assertIn("a part named suggest", said)
        self.sh(self.INIT, d)
        self.assertEqual((d / ".gitignore").read_text(), "x\nmorphogen.local.yaml\n.morphogen/\n")

    def test_without_an_engine_it_says_so_and_what_the_choice_is(self):
        d = self.project()
        bare = self.t / "few"
        bare.mkdir()
        for x in ("sh", "git", "gh", "claude", "morphogen"):
            (bare / x).symlink_to(shutil.which(x, path=self.env["PATH"]))
        (bare / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
        (bare / "python3").chmod(0o755)
        self.env["PATH"] = str(bare)
        said = self.sh(self.INIT, d)
        self.assertIn("  - podman, which runs the trials apart from your machine: https://", said)
        self.assertIn("Or say `sandbox: none`", said)
        local = d / "morphogen.local.yaml"
        self.assertEqual(yaml.safe_load(local.read_text())["maintain"]["sandbox"], "podman")
        self.assertIn("there is no program podman here", self.sh("morphogen questions try . suggest", d, 2))
        local.write_text(local.read_text().replace("sandbox: podman", "sandbox: none"))
        self.sh("git add . && git commit -qm x", d)
        self.assertNotIn("podman", self.sh("morphogen init", d))
        self.assertIn("it works", self.sh("morphogen questions try . suggest", d))
        local.write_text(local.read_text().replace("  sandbox: none", "  #"))
        self.assertIn("where a trial runs: `sandbox`", self.sh("morphogen init", d))
        self.assertIn("runs with all your rights", self.sh("morphogen questions try . suggest", d))

    def test_the_cases_are_kept_from_the_author(self):
        d = self.project()
        hidden = lambda: yaml.safe_load((d / "morphogen.local.yaml").read_text())["maintain"]["hide"]
        self.sh(self.INIT, d)
        self.assertEqual(hidden(), ["cases"])
        (d / "morphogen.local.yaml").unlink()
        self.sh("git mv cases/1.txt cases/2.txt . && morphogen init suggest.py --run 'python3 suggest.py {case}' --cases '*.txt'", d)
        self.assertEqual(hidden(), ["1.txt", "2.txt", "words.txt"])         # beside what may change: each by itself
        (d / "morphogen.local.yaml").unlink()
        self.sh("morphogen init suggest.py", d)
        self.assertEqual(hidden(), [])

    def test_a_trial_to_fill_in_on_another_branch(self):
        d = self.project("trunk")
        said = self.sh("morphogen init suggest.py --part 'My Speller'", d)
        self.assertIn("RUN and CASES in questions/trials/my-speller.py", said)
        self.assertIn("git push origin trunk", said)
        self.assertIn("base: trunk", (d / "morphogen.local.yaml").read_text())
        self.assertIn("say in questions/trials/my-speller.py", self.sh("morphogen questions try . my-speller", d, 2))
        self.assertIn("a remote named origin", self.sh("morphogen maintain", d, 2))

    def test_what_cannot_be_is_refused_before_anything_is_written(self):
        d = self.project()
        for args, why in (("", "say which file"), ("nothing.py", "no such file"), ("suggest.py --run x --cases 'cases/*.txt'", "where the case goes"),
                          ("suggest.py --run 'x {case}'", "which files are the cases"), ("suggest.py --run 'x {case}' --cases 'no/*'", "holds no such")):
            self.assertIn(why, self.sh(f"morphogen init {args}", d, 2))
        self.assertEqual(self.sh("git status --porcelain", d), "")


class Installed(unittest.TestCase):
    def test_what_the_code_reads_beside_itself_goes_into_the_package(self):
        put = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
        for f in (ROOT / "morphogen").glob("*.py"):
            for rel in re.findall(r'shipped\("([^"]+)"\)', f.read_text()):
                self.assertTrue((ROOT / rel).is_file(), rel)
                self.assertTrue(any((rel == a or rel.startswith(f"{a}/")) and b == f"morphogen/{a}" for a, b in put.items()), rel)
        self.assertEqual(json.loads(qs.SCHEMA.read_text())["title"], "Question (v1, draft)")
        self.assertRegex(files.version(), r"^morphogen \S")


if __name__ == "__main__":
    unittest.main()
