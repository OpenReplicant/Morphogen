"""`morphogen intake doctor` (morphogen/doctor.py, PLAN 8f). A setup the boundary does not hold in must be
reported as failed: run as one user, the author's side always is."""

import getpass
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from morphogen import doctor
from tests.fixture import ScoredProject, git

SCRIPT = "/usr/local/bin/morphogen-intake"


def failed(checks):
    return {c["check"] for c in checks if c["ok"] is False}


def listing(*rules):
    return "User pete may run the following commands on host:\n" + "".join(f"    {r}\n" for r in rules)


class SudoRules(unittest.TestCase):
    def rules(self, *lines):
        return {c["check"]: c["ok"] for c in doctor.sudo_rules(listing(*lines), "morphogen-judge", Path(SCRIPT))}

    def test_the_door_alone(self):
        r = self.rules(f"(morphogen-judge) NOPASSWD: {SCRIPT}")
        self.assertTrue(all(r.values()), r)

    def test_the_door_with_its_argument_restricted(self):
        r = self.rules(f"(morphogen-judge) NOPASSWD: {SCRIPT} ^[a-z0-9][a-z0-9-]*$")
        self.assertTrue(all(r.values()), r)

    def test_no_door(self):
        self.assertFalse(self.rules()["sudo lets the author run the intake script as the judge, with no password"])

    def test_anything_as_the_judge_without_a_password(self):
        for wide in ("(morphogen-judge) NOPASSWD: ALL", "(ALL) NOPASSWD: ALL",
                     "(morphogen-judge) NOPASSWD: /var/lib/morphogen-judge/venv/bin/morphogen"):
            r = self.rules(f"(morphogen-judge) NOPASSWD: {SCRIPT}", wide)
            self.assertFalse(r["sudo lets the author run nothing else as the judge without a password"], wide)

    def test_a_password_rule_is_for_a_person_to_check(self):
        r = self.rules(f"(morphogen-judge) NOPASSWD: {SCRIPT}", "(ALL : ALL) ALL")
        self.assertIsNone(r["sudo rules that ask for the password"])
        self.assertNotIn(False, r.values())

    def test_rules_for_other_users_do_not_count(self):
        r = self.rules(f"(morphogen-judge) NOPASSWD: {SCRIPT}", "(www-data) NOPASSWD: ALL")
        self.assertTrue(all(r.values()), r)


class AuthorSide(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="morphogen-doctor-"))
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_one_user_is_no_boundary(self):
        home = self.d / "judge"
        home.mkdir(mode=0o700)
        script = self.d / "morphogen-intake"
        script.write_text("#!/bin/sh\nexec /x/venv/bin/morphogen intake judge \"$1\"\n")
        checks = doctor.author_side("classify", getpass.getuser(), home, script,
                                    sudo_list=lambda: subprocess.CompletedProcess([], 0, listing(), ""))
        self.assertTrue({"the judge is another user", "the author cannot enter or list the judge's home",
                         "the author cannot write the judge's home",
                         "the intake script is root's and nobody else can change it"} <= failed(checks), checks)

    def test_a_script_that_reaches_advance(self):
        script = self.d / "morphogen-intake"
        script.write_text("#!/bin/sh\nexec morphogen intake \"$@\"   # judge or advance\n")
        self.assertIn("the intake script runs only `intake judge`", failed(doctor._script(script)))

    def test_no_such_judge(self):
        self.assertEqual(failed(doctor.author_side("x", "no-such-user-morphogen")), {"the judge is a user on this machine"})


class JudgeSide(unittest.TestCase):
    def setUp(self):
        self.p = ScoredProject()
        self.addCleanup(self.p.close)
        self.home = Path(tempfile.mkdtemp(prefix="morphogen-judge-home-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        os.chmod(self.home, 0o700)
        self.clone = self.home / "projects" / "classify"
        self.clone.parent.mkdir()
        git(self.home, "clone", "-q", str(self.p.repo), str(self.clone))
        private = self.home / "private" / "classify"
        shutil.copytree(self.p.private_dir, private)
        (self.home / "requests").mkdir()
        self.request = {"morphogen": "request/v1", "kind": "judge", "project": str(self.clone), "base": "main",
                        "target": "cell:classify",
                        "local": {"sandbox": "podman", "sandbox_image": "python@sha256:" + "a" * 64,
                                  "cells": {"classify": {"private": str(private)}}}}
        self.write()

    def write(self):
        (self.home / "requests" / "classify.yaml").write_text(yaml.safe_dump(self.request))

    def podman(self, cmd):
        if cmd[1] == "info":
            return subprocess.CompletedProcess(cmd, 0, "true\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def checks(self):
        return doctor.judge_side("classify", self.home, run=self.podman)

    def test_a_good_setup(self):
        self.assertEqual(failed(self.checks()), set())

    def test_a_home_others_can_read(self):
        os.chmod(self.home, 0o755)
        self.assertIn("the judge's home is closed to everyone else", failed(self.checks()))

    def test_a_clone_with_changes_of_its_own(self):
        (self.clone / "stray.txt").write_text("x")
        self.assertIn("the judge's clone is on its base branch and holds commits only", failed(self.checks()))

    def test_answers_that_are_missing_or_open(self):
        open_dir = Path(tempfile.mkdtemp(prefix="morphogen-open-"))
        self.addCleanup(shutil.rmtree, open_dir, True)
        os.chmod(open_dir, 0o755)
        self.request["local"]["cells"]["classify"]["private"] = str(open_dir)
        self.request["local"]["cells"]["classify"]["search"] = str(self.home / "nowhere")
        self.write()
        f = failed(self.checks())
        self.assertIn("classify's private is the judge's alone", f)
        self.assertIn("classify's search exists", f)

    def test_no_request(self):
        self.assertIn("the request reads", failed(doctor.judge_side("other", self.home, run=self.podman)))

    def test_images_and_gateway_missing_from_the_judges_store(self):
        self.request["local"]["services"] = {"db": {"image": "postgres:17.6"}}
        self.request["local"]["gateway"] = {"container": "gw", "port": 8080, "meter": "/m"}
        self.write()
        no = lambda cmd: (subprocess.CompletedProcess(cmd, 0, "true\n", "") if cmd[1] == "info"
                          else subprocess.CompletedProcess(cmd, 1, "", ""))
        f = failed(doctor.judge_side("classify", self.home, run=no))
        self.assertTrue({"the sandbox image is in the judge's store", "service db's image is in the judge's store",
                         "the model gateway runs under the judge"} <= f, f)


if __name__ == "__main__":
    unittest.main()
