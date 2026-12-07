"""The scorer: F1 of the predicted pairs (on stdin, `left<TAB>right`) for the left records of one split.

The judge runs it from the base, in its own process, with MORPHOGEN_PRIVATE naming a directory
outside the repository that holds the split's left ids (lefts.json) and its gold pairs (gold.json):
the held-out split for verdicts, the search split for probes. Pairs for left records outside the
split are ignored, so every run can resolve all left records. Prints one JSON object, with each left
record's own F1 as `per_case`.
"""

import json
import os
import sys
from pathlib import Path

d = Path(os.environ["MORPHOGEN_PRIVATE"])
lefts = set(json.loads((d / "lefts.json").read_text()))
gold = {tuple(p) for p in json.loads((d / "gold.json").read_text())}
predicted = set()
for line in sys.stdin:
    parts = line.rstrip("\n").split("\t")
    if len(parts) == 2 and parts[0] in lefts:
        predicted.add((parts[0], parts[1]))
tp = len(predicted & gold)
p = tp / len(predicted) if predicted else 0.0
r = tp / len(gold) if gold else 0.0
f1 = 2 * p * r / (p + r) if p + r else 0.0
# each left record's own F1 (1 when it has no gold pair and none predicted), so the judge can test across
# records: the split's F1 is the same every round, and a test over rounds would say nothing about the records
per_case = {}
for left in sorted(lefts):
    g = {q for q in gold if q[0] == left}
    pr = {q for q in predicted if q[0] == left}
    per_case[left] = {"group": left, "f1": 2 * len(g & pr) / (len(g) + len(pr)) if g or pr else 1.0}
print(json.dumps({"f1": f1, "precision": p, "recall": r, "predicted": len(predicted), "per_case": per_case}))
