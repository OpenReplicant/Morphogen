"""What each run took:   python3 -I count.py LAB      Lines changed in the program, calls and turns, tokens, dollars at list price, minutes; the pull requests of side B."""

import json
import pathlib
import subprocess
import sys

for d in sorted(pathlib.Path(sys.argv[1], "runs").iterdir()):
    if not (d / "ended2").exists():
        continue
    calls = [[r for r in map(json.loads, f.read_text().splitlines()) if r["type"] == "result"][-1] for f in sorted(d.glob("session?.jsonl"))] or [json.loads(f.read_text()) for f in sorted(d.glob("calls/*.json"))]
    first = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=d / "tree", capture_output=True, text=True).stdout.split()[-1:]
    diff = subprocess.run(["git", "diff", "--numstat", *first, "HEAD", "--", ".", ":!questions", ":!catalog-info.yaml", ":!.gitignore"], cwd=d / "tree", capture_output=True, text=True).stdout
    rows = [r.split("\t") for r in diff.splitlines()]
    use = [m for c in calls for m in c.get("modelUsage", {}).values()]
    minutes = sum(int((d / f"ended{n}").read_text()) - int((d / f"began{n}").read_text()) for n in (1, 2) if (d / f"ended{n}").exists()) / 60
    print(f"{d.name:18} +{sum(int(r[0]) for r in rows if r[0] != '-')} -{sum(int(r[1]) for r in rows if r[1] != '-')} in {len(rows)} files; "
          f"{len(calls)} calls, {sum(c.get('num_turns', 0) for c in calls)} turns, {sum(m['outputTokens'] for m in use) // 1000}k tokens out, "
          f"{sum(m['inputTokens'] + m['cacheReadInputTokens'] + m['cacheCreationInputTokens'] for m in use) // 1000}k in, ${sum(c.get('total_cost_usd', 0) for c in calls):.2f}, {minutes:.0f} min")
    for f in sorted(d.glob("prs/*.json")):
        print(f"{'':18} {json.loads(f.read_text())['title'][:110]}")
