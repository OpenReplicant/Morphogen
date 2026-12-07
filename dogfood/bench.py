"""The workload: top_words on every held-out input. Reads MORPHOGEN_INPUTS/inputs.jsonl (one {"id", "input"} per
line, no answers) and prints `id<TAB>json` per case: tab-separated, so no line of output is a JSON line the judge
would keep as the run's own report."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from topwords.core import top_words  # noqa: E402

for line in (Path(os.environ["MORPHOGEN_INPUTS"]) / "inputs.jsonl").read_text().splitlines():
    if line.strip():
        case = json.loads(line)
        print(f"{case['id']}\t{json.dumps(top_words(case['input']['text'], case['input']['k']))}")
