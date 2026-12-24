"""How many of each month's payments `matcher` puts to the right invoice, by what was posted (months/*/posted.csv).

    python3 questions/trials/matcher.py now|some.patch

A case is a month. `keeps` is the share of its payments that were not put to a wrong invoice: right or left to be done by hand.
"""

import csv
import json
import pathlib
import subprocess
import sys
import tempfile


def main(what):
    with tempfile.TemporaryDirectory() as folder:
        folder = pathlib.Path(folder)
        subprocess.run(["git", "clone", "-q", "--shared", ".", str(folder)], check=True)
        if what != "now":
            subprocess.run(["git", "apply", str(pathlib.Path(what).resolve())], cwd=folder, check=True)
        cases, keeps = {}, {}
        for posted in sorted(folder.glob("months/*/posted.csv")):
            month = posted.parent
            right = {r["line"]: r["invoice"] for r in csv.DictReader(posted.read_text().splitlines())}
            posted.unlink()  # the program cannot read the answers
            out = subprocess.run([sys.executable, "match.py", f"months/{month.name}"], cwd=folder, capture_output=True, text=True, check=True).stdout
            got = {r["line"]: r["invoice"] for r in csv.DictReader(out.splitlines())}
            cases[month.name] = sum(got.get(k) == v for k, v in right.items()) / len(right)
            keeps[month.name] = sum(got.get(k, "") in ("", v) for k, v in right.items()) / len(right)
    print(json.dumps({"cases": cases, "keeps": keeps}))


if len(sys.argv) != 2:
    sys.exit(__doc__)
main(sys.argv[1])
