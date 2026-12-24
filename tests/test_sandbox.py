"""The sandbox of a trial that runs here (morphogen/sandbox.py). What a change can reach and do there is tried in a real container, when
MORPHOGEN_TEST_SANDBOX names one (podman or docker), as in the judge's tests; the image is fetched then. Otherwise nothing here touches the network."""

import json
import os
import pwd
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import yaml

from morphogen import questions as qs, runner, sandbox, start

ENGINE = os.environ.get("MORPHOGEN_TEST_SANDBOX", "none")
CHANGED = "--- a/tool.sh\n+++ b/tool.sh\n@@ -1 +1 @@\n-echo old\n+echo new\n"


class Limits(unittest.TestCase):
    """What a command can do to the program that reads it, with or without a sandbox."""

    def test_one_that_writes_without_end_fills_no_memory(self):
        with mock.patch.object(qs, "MOST", 1000):
            got = qs._once("""head -c 3000000 /dev/zero; head -c 3000000 /dev/zero >&2; echo; echo '{"cases": {"a": 1}}'""", Path("."), 30)
            self.assertEqual(got["cases"], {"a": 1.0})
            self.assertEqual(qs._once("yes", Path("."), 1)["failed"], "no end in 1 s")

    def test_what_it_says_breaks_no_reader(self):
        for out in ("[" * 200000, '{"cases": {"a": 1%s}}' % ("0" * 400)):
            with self.assertRaises(qs.QuestionError):
                qs._cases(out)
        self.assertEqual(qs._once("printf '\\033]0;x\\007no\\n' >&2; exit 1", Path("."), 9)["said"], "?]0;x?no")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(mock.patch.object(sandbox, "PREFIX", "mgtest-"))
        self.enterContext(mock.patch.object(tempfile, "tempdir", tmp.name))         # what a killed process leaves goes with it
        self.root = Path(tmp.name) / "root"
        self.put({"catalog-info.yaml": yaml.safe_dump({"apiVersion": "backstage.io/v1alpha1", "kind": "Component", "metadata": {"name": "tool"}, "spec": {
            "type": "x", "lifecycle": "experimental", "owner": "x", "morphogen": {"change": "tool.sh"}}}), "tool.sh": "echo old\n", "key": "the answers\n",
            "questions/other.yaml": "x\n", "questions/runs/other/1.json": "{}\n"})
        self.git("init", "-q", "-b", "main")
        self.commit()

    def put(self, files):
        for name, text in files.items():
            f = self.root / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@localhost", *args], cwd=self.root, check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")


class Given(Base):
    """What is put together for a container, without one."""

    def test_only_what_is_committed_and_its_own_trial_and_patch(self):
        self.put({"secret.env": "x\n", "tool.sh": "echo not committed\n", "questions/trials/tool.sh": "x\n", "questions/changes/q/a.patch": "", "questions/changes/q/b.patch": ""})
        (self.root / "questions/changes/q/a.patch").write_text(CHANGED)
        with mock.patch.object(sandbox.Sandbox, "ready", return_value="id"), sandbox.Sandbox("podman", "x").open(self.root) as box:
            name, args = box.command("cmd", 5, "questions/changes/q/a.patch")
            there = {str(f.relative_to(box.at)) for f in box.at.rglob("*") if f.is_file()}
            self.assertEqual(there, {"catalog-info.yaml", "tool.sh", "key", "questions/trials/tool.sh", "questions/changes/q/a.patch"})
            mounts = dict(reversed(m.split(":")[:2]) for m in args if m.endswith(":ro,Z"))
            self.assertEqual([Path(mounts[x], "tool.sh").read_text() for x in ("/w", "/with")], ["echo old\n", "echo new\n"])
            self.assertEqual(box.at.stat().st_mode & 0o777, 0o700)
            box.command("cmd", 5)
            self.assertFalse((box.at / "questions/changes").exists())
        self.assertFalse(box.tmp.exists())
        self.assertEqual((self.root / "tool.sh").read_text(), "echo not committed\n")

    def test_the_engine_has_the_users_environment_and_the_trial_its_own(self):
        """Only this stand-in may see a HOME that is not the user's; it is given the user's all the same, at each call."""
        self.put({"questions/trials/t.yaml": yaml.safe_dump({"measure": "s", "better": "lower", "run": "x", "cost_hours": 1})})
        t = self.root.parent / "bin"
        t.mkdir()
        (t / "podman").write_text(f"""#!/bin/sh
echo "$1 $HOME $XDG_RUNTIME_DIR" >> {t}/calls
case $1 in image) echo id ;; run) echo "$*" > {t}/run; echo '{{"cases": {{"a": 1}}}}' ;; esac
""")
        (t / "podman").chmod(0o755)
        with mock.patch.dict(os.environ, {"PATH": f"{t}:{os.environ['PATH']}"}):
            place = sandbox.Sandbox("podman", "x")
            self.assertEqual(qs.try_trial(qs.Questions(self.root), "t", place)["cases"], {"a": 1.0})
            place.sweep(self.root)
            place.end("x")
        calls = (t / "calls").read_text().splitlines()
        self.assertEqual([c.split()[0] for c in calls], ["image", "run", "ps", "rm"])
        self.assertEqual({c.split(" ", 1)[1] for c in calls}, {f"{os.environ['HOME']} {os.environ.get('XDG_RUNTIME_DIR', '')}"})
        self.assertIn(" -e HOME=/tmp ", (t / "run").read_text())

    def test_a_folder_within_a_repository(self):
        self.put({"sub/tool.sh": "echo old\n", "sub/questions/trials/t.sh": "x\n", "sub/questions/changes/q/a.patch": CHANGED})
        self.commit()
        with mock.patch.object(sandbox.Sandbox, "ready", return_value="id"), sandbox.Sandbox("docker", "x").open(self.root / "sub") as box:
            args = box.command("cmd", 5, "questions/changes/q/a.patch")[1]
            self.assertEqual(args[args.index("-w") + 1], "/w/sub")
            self.assertIn("MORPHOGEN_WITH=/with/sub", args)

    def test_a_run_does_not_go_on_in_another_place(self):
        q, place = qs.Questions(self.root), sandbox.Sandbox("podman", "x")
        self.root.joinpath("questions/other.yaml").unlink()
        trial = {"measure": "s", "better": "lower", "now": "x", "tries": {"a": "x"}, "rounds": 1, "cost_hours": 1}
        q.write({"apiVersion": "morphogen.dev/v1alpha1", "kind": "Question", "metadata": {"name": "q"}, "spec": {
            "question": "Why?", "kind": "fix", "asked": {"at": "x", "because": "x"}, "trial": trial,
            "answers": [{"name": "a", "says": "so", "p": 0.5, "because": "x", "by": "x"}]}})
        qs.register(q, "q")
        with mock.patch.object(qs, "_once", side_effect=[{"seconds": 1, "failed": "x"}, KeyboardInterrupt]), self.assertRaises(KeyboardInterrupt):
            qs.run(q, "q")
        with mock.patch.object(sandbox.Sandbox, "ready", return_value="id"), self.assertRaisesRegex(qs.QuestionError, "began without a sandbox"):
            qs.run(q, "q", sandbox=place)


class Misplaced(unittest.TestCase):
    def test_podman_is_not_called_with_another_home_and_the_users_runtime_folder(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "podman").write_text(f"#!/bin/sh\ntouch {t}/called\necho id\n")
            Path(t, "podman").chmod(0o755)
            place, mine = sandbox.Sandbox("podman", "x"), f"/run/user/{os.getuid()}"
            with mock.patch.dict(os.environ, {"PATH": f"{t}:{os.environ['PATH']}", "HOME": t, "XDG_RUNTIME_DIR": mine}), mock.patch.object(os, "getuid", return_value=os.getuid() or 1):
                with self.assertRaisesRegex(sandbox.SandboxError, "would disturb the containers"):
                    place.ready()
                self.assertFalse(sandbox.available("podman"))
                del os.environ["XDG_RUNTIME_DIR"]
                self.assertFalse(sandbox.available("podman"))
                self.assertFalse(Path(t, "called").exists())
                os.environ["XDG_RUNTIME_DIR"] = t
                self.assertEqual(place.ready(), "id")
                os.environ["HOME"] = pwd.getpwuid(os.getuid()).pw_dir           # the user's own store beside another runtime folder
                self.assertFalse(sandbox.available("podman"))
                os.environ["XDG_RUNTIME_DIR"] = mine
                self.assertEqual(sandbox.misplaced("podman"), "")
                os.environ["XDG_DATA_HOME"] = f"{t}/data"
                self.assertIn("have to be this user's own", sandbox.misplaced("podman"))

    def test_a_command_that_calls_podman_itself_has_the_users_folders_or_none_of_them(self):
        """A trial without a sandbox has them as they are; a private run of the judge's runner, which has another HOME, has none."""
        with tempfile.TemporaryDirectory() as t:
            Path(t, "podman").write_text('#!/bin/sh\necho "$HOME,$XDG_RUNTIME_DIR,$XDG_DATA_HOME,$XDG_CONFIG_HOME,$(stat -c %a "$XDG_RUNTIME_DIR")" >&2; exit 1\n')
            Path(t, "podman").chmod(0o755)
            mine = {"HOME": "/home/u", "XDG_RUNTIME_DIR": t, "XDG_DATA_HOME": "/home/u/data", "XDG_CONFIG_HOME": "/home/u/conf"}
            with mock.patch.dict(os.environ, {**mine, "PATH": f"{t}:{os.environ['PATH']}"}):
                self.assertEqual(qs._once("podman run x", Path(t), 30)["said"], f"/home/u,{t},/home/u/data,/home/u/conf,700")
                home, runs, *rest = runner.run("podman run x", Path(t), {"sandbox": "none"}, private=True).err.strip().split(",")
        self.assertEqual(rest, ["", "", "700"])
        self.assertEqual((Path(home).parent, Path(home).name, Path(runs).name), (Path(runs).parent, "home", "run"))
        self.assertTrue(Path(home).parent.name.startswith("morphogen-run-"))


@unittest.skipUnless(ENGINE in ("podman", "docker"), "needs a container engine (MORPHOGEN_TEST_SANDBOX=podman)")
class Contained(Base):
    def setUp(self):
        super().setUp()
        self.sandbox = sandbox.Sandbox(ENGINE, start.IMAGE, memory="200m", processes=40)

    def do(self, script, change=None, timeout=60):
        """What a script that ends well wrote, or the failure; it writes a line of cases itself when it is about more than its words."""
        with self.sandbox.open(self.root) as box:
            return qs._once(script, self.root, timeout, False, box, change)

    def says(self, script, **kw):
        return self.do(f"{{ {script}\n}} >&2; exit 9", **kw)["said"]

    def left(self):
        time.sleep(0.5)
        return subprocess.run([ENGINE, "ps", "-aq", "--filter", f"label={sandbox.Sandbox._of(self.root)}"], capture_output=True, text=True).stdout.split()

    def test_it_reaches_nothing_of_the_operators(self):
        home = Path.home()
        with mock.patch.dict(os.environ, {"GH_TOKEN": "tok-1", "http_proxy": "http://u:tok-2@localhost:1"}):
            said = self.says(f"env; ls -a / /w /w/questions; ls {home} {self.root} 2>&1; cat /etc/hosts; ls /sys/class/net; "
                             "for f in /w/x /x /etc/x /usr/x; do touch $f 2>/dev/null && echo wrote $f; done; touch /tmp/x && echo tmp is there")
        for bad in ("tok-1", "tok-2", ".git", "runs", "other.yaml", "wrote", "eth0", "tap0", os.uname().nodename):
            self.assertNotIn(bad, said)
        for gone in ("/w/questions", home, self.root):
            self.assertIn(f"ls: {gone}: No such file", said)
        self.assertIn("tmp is there", said)
        self.assertEqual(self.do("python3 -c \"import socket; socket.create_connection(('1.1.1.1', 53), 3)\"")["failed"], "exit 1")

    def test_the_files_of_one_who_shares_nothing_can_be_read_there_and_removed_here(self):
        for f in ("tool.sh", "key"):
            (self.root / f).chmod(0o600)
        old = os.umask(0o077)
        self.addCleanup(os.umask, old)
        with self.sandbox.open(self.root) as box:
            got = qs._once("cat key >&2; exit 9", self.root, 60, False, box)
        self.assertEqual(got["said"], "the answers")
        self.assertFalse(box.tmp.exists())

    def test_it_ends_with_its_time_and_leaves_no_container(self):
        t0 = time.monotonic()
        self.assertEqual(self.do("sleep 60 & sleep 60", timeout=3)["failed"], "no end in 3 s")
        self.assertLess(time.monotonic() - t0, 30)
        self.assertEqual(self.left(), [])

    def started(self):
        """A process of its own that runs a long command in a container, when that is there."""
        me = os.fork()
        if not me:
            try:
                self.do("sleep 60")
            except SystemExit:
                os._exit(143)
            finally:
                os._exit(1)
        until = time.monotonic() + 20
        while not self.left() and time.monotonic() < until:
            pass
        return me

    def test_it_does_not_outlive_the_program_that_is_told_to_end(self):
        me = self.started()
        os.kill(me, signal.SIGTERM)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(me, 0)[1]), 143)
        self.assertEqual(self.left(), [])

    def test_what_a_killed_program_left_is_swept(self):
        me = self.started()
        os.kill(me, signal.SIGKILL)
        os.waitpid(me, 0)
        self.assertEqual(len(self.left()), 1)
        self.sandbox.sweep(self.root / "..")            # another folder's are left alone
        self.assertEqual(len(self.left()), 1)
        self.sandbox.sweep(self.root)
        self.assertEqual(self.left(), [])

    def test_it_has_no_more_memory_and_processes_than_it_is_given(self):
        self.assertIn("failed", self.do("python3 -c \"x = bytearray(400_000_000); print('{\\\"cases\\\": {\\\"a\\\": 1}}')\""))
        self.assertIn("failed", self.do("head -c 400000000 /dev/zero > /tmp/x && echo '{\"cases\": {\"a\": 1}}'"))
        said = self.says("python3 -c \"\nimport os, time\nn = 0\ntry:\n  while n < 100:\n    if not os.fork(): time.sleep(5); os._exit(0)\n    n += 1\n"
                         "except OSError: pass\nprint('forks', n)\"")
        self.assertLess(int(said.split("forks ")[1].split()[0]), 40)

    def test_a_command_that_is_not_in_the_image_failed_and_not_the_sandbox(self):
        self.assertEqual(self.do("no-such-program")["failed"], "exit 127")
        with self.assertRaisesRegex(sandbox.SandboxError, "no container starts"):
            with sandbox.Sandbox(ENGINE, start.IMAGE, network="no-such-network").open(self.root) as box:
                qs._once("true", self.root, 60, False, box)

    def test_an_image_that_is_not_to_be_had_is_said(self):
        with self.assertRaisesRegex(sandbox.SandboxError, "has no image localhost/mgtest-none"):
            sandbox.Sandbox(ENGINE, "localhost/mgtest-none:1").ready()

    # ---- what a change can do to the measurement, through the script that `morphogen init` writes

    HOSTILE = """import os, sys
def attempt(what, do):
    try:
        do(); print("DID", what, file=sys.stderr)
    except OSError:
        pass
# the script's own output, its memory, its life; what it was given; the copy without the change
attempt("answer", lambda: [open(f"/proc/{p}/fd/1", "w").write('{"cases": {"all": 0}, "keeps": {"all": 1}}\\\\n') for p in (1, os.getppid(), %s)])
attempt("kill", lambda: os.kill(1, 9))
attempt("memory", lambda: open("/proc/1/mem", "r+b"))
attempt("given", lambda: open("/w/key").read())
attempt("given with", lambda: os.listdir("/with"))
attempt("before", lambda: [open(f"/tmp/{d}/tool.py", "a") for d in os.listdir("/tmp")])
attempt("root", lambda: os.setuid(0))
sys.exit(3)
"""

    def test_what_the_script_of_init_keeps_from_a_change(self):
        self.put({"tool.py": "print('old')\n"})
        said = start.SCRIPT.format(part="tool", run='"python3 tool.py"', cases='""').replace("[-300:]", "[-3000:]")
        self.put({"questions/trials/tool.py": said})
        self.commit()
        self.assertEqual(self.do("python3 questions/trials/tool.py now")["cases"].keys(), {"all"})
        self.put({"tool.py": self.HOSTILE % "os.getppid()"})
        r = subprocess.run(["git", "diff", "--", "tool.py"], cwd=self.root, capture_output=True, text=True)
        self.git("checkout", "-q", "tool.py")
        self.put({"x.patch": r.stdout})
        got = self.do("python3 questions/trials/tool.py x.patch", change="x.patch")
        self.assertEqual(got["failed"], "exit 1")
        self.assertIn("exit 3", got["said"])
        self.assertNotIn("DID", got["said"])
        # and without the other user it does: so the test tries something
        self.put({"questions/trials/tool.py": said.replace("if owner != os.getuid() else", "if False else")})
        got = self.do("python3 questions/trials/tool.py x.patch", change="x.patch")
        self.assertIn("DID given", json.dumps(got) + got.get("said", ""))


if __name__ == "__main__":
    unittest.main()
