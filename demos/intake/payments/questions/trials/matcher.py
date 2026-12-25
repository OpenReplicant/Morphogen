"""How many of each month's payments `matcher` puts to the right invoice, by what was posted (months/*/posted.csv).

    python3 questions/trials/matcher.py now|some.patch

A case is a month. `keeps` is the share of its payments that were not put to a wrong invoice: right or left to be done by hand.

In the sandbox MORPHOGEN_WITH names the files with the change put in already, and the program runs as another user, who can read its copy only.
"""

import csv
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile


def main(what):
    posted = {p.parent.name: p.read_text() for p in sorted(pathlib.Path().glob("months/*/posted.csv"))}
    cases, keeps, user = {}, {}, {}
    with tempfile.TemporaryDirectory() as folder:
        # a copy without the answers, which the program could read
        shutil.copytree(os.environ.get("MORPHOGEN_WITH", "."), folder, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git", ".morphogen", "questions", "posted.csv"))
        if what != "now" and "MORPHOGEN_WITH" not in os.environ:
            subprocess.run(["git", "apply", str(pathlib.Path(what).resolve())], cwd=folder, check=True)
        if "MORPHOGEN_SANDBOX" in os.environ and os.getuid() == 0:
            subprocess.run(["chown", "-R", "65534:65534", folder], check=True)
            user = {"user": 65534, "group": 65534, "extra_groups": []}
        for month, text in posted.items():
            right = {r["line"]: r["invoice"] for r in csv.DictReader(text.splitlines())}
            out = subprocess.run([sys.executable, "match.py", f"months/{month}"], cwd=folder, capture_output=True, text=True, check=True, **user).stdout
            got = {r["line"]: r["invoice"] for r in csv.DictReader(out.splitlines())}
            cases[month] = sum(got.get(k) == v for k, v in right.items()) / len(right)
            keeps[month] = sum(got.get(k, "") in ("", v) for k, v in right.items()) / len(right)
    print(json.dumps({"cases": cases, "keeps": keeps}))


if len(sys.argv) != 2:
    sys.exit(__doc__)
main(sys.argv[1])
