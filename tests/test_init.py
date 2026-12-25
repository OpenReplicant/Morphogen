"""What the pilot of 2026-12-24 on other people's programs asked of `morphogen init`: a pattern that names no part, cases without a command, and a
program that has to be built first."""

import yaml

from tests.test_first_run import Base


class Pilot(Base):
    def test_a_pattern_takes_the_folder_s_name_and_cases_are_hidden_without_a_command_too(self):
        d = self.project()
        said = self.sh("morphogen init '*.py' --cases 'cases/*.txt'", d)
        self.assertIn("one part, `own`", said)
        self.assertIn("RUN and CASES in questions/trials/own.py", said)
        self.assertEqual(yaml.safe_load((d / "morphogen.local.yaml").read_text())["maintain"]["hide"], ["cases"])

    def test_what_is_built_first_is_there_and_not_timed(self):
        d = self.project()
        self.sh("morphogen init suggest.py --run './made {case}' --cases 'cases/*.txt'", d)
        f = d / "questions/trials/suggest.py"
        text = f.read_text()
        f.write_text(text.replace('BUILD = ""', "BUILD = \"sleep 1; printf '#!/bin/sh\\\\nexec python3 suggest.py $1' > made; chmod +x made\""))
        self.assertIn("it works: 6 cases, 0.", self.sh("git add -A && git commit -qm x && morphogen questions try . suggest", d))
        f.write_text(text.replace('BUILD = ""', 'BUILD = "echo no such compiler; exit 3"'))
        self.assertIn("no such compiler", self.sh("morphogen questions try . suggest", d, 2))

    def test_no_sandbox_beside_a_coding_harness_is_said(self):
        d = self.project()
        self.sh("morphogen init suggest.py --run 'python3 suggest.py {case}' --cases 'cases/*.txt'", d)
        f = d / "morphogen.local.yaml"
        c = yaml.safe_load(f.read_text())
        c["maintain"] |= {"sandbox": "none", "author_way": "coding-harness"}
        f.write_text(yaml.safe_dump(c))
        self.assertIn("take out `author_way`", self.sh("morphogen init", d))
