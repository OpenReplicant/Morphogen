"""The scorer: runs from the base, with MORPHOGEN_PRIVATE naming the answers (answers.jsonl, one {"id", "answer"}
per line). Reads the run's `id<TAB>json` lines on stdin and prints accuracy, each case's result (`per_case`, each
case its own group: the answers are deterministic, so the judge tests across cases), and the counts."""

import json
import os
import sys
from pathlib import Path

answers = {}
for line in (Path(os.environ["MORPHOGEN_PRIVATE"]) / "answers.jsonl").read_text().splitlines():
    if line.strip():
        row = json.loads(line)
        answers[row["id"]] = row["answer"]
got = {}
for line in sys.stdin:
    case_id, _, out = line.rstrip("\n").partition("\t")
    try:
        got[case_id] = json.loads(out)
    except ValueError:
        got[case_id] = None
per_case = {i: {"group": i, "accuracy": int(got.get(i) == a)} for i, a in answers.items()}
print(json.dumps({"accuracy": sum(c["accuracy"] for c in per_case.values()) / len(answers), "per_case": per_case,
                  "cases_seen": sum(1 for i in got if i in answers), "cases_expected": len(answers)}))
