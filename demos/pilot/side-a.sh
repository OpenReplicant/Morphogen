#!/bin/sh
# side-a.sh LAB NAME RUN: Claude Code with the wish and no Morphogen, twice: a second, fresh session on top of the first one's result is asked what else.
# Both together have the budget of one run of side B. The result is LAB/runs/a-NAME-RUN/tree, one commit for each session.
set -eu
here=$(cd "$(dirname "$0")" && pwd); lab=$(cd "$1" && pwd); name=$2; d=$lab/runs/a-$2-$3
mkdir -p "$d/bin"; ln -s "$here/box" "$d/bin/box"
sh "$here/start-tree.sh" "$lab" "$name" "$d/tree"
cd "$d/tree"
left=${BUDGET:-3}
for n in 1 2; do
  python3 -I - "$here" "$name" "$left" $n > "$d/prompt$n" <<'P'
import json, pathlib, sys
here, name, budget, n = sys.argv[1:]
w = json.loads(pathlib.Path(here, "wishes.json").read_text())
print(pathlib.Path(here, "side-a.txt").read_text().format(name=name, wish=(w["again"] + " " if n == "2" else "") + w[name], budget=budget), end="")
P
  date +%s > "$d/began$n"
  BOX_IMAGE=mgtest-pilot-$name PATH="$d/bin:$PATH" claude -p --model sonnet --restricted --permission-mode acceptEdits --tools Read,Edit,Write,Glob,Grep,Bash \
    --allowedTools 'Bash(box:*)' --strict-mcp-config --no-session-persistence --max-budget-usd "$left" --output-format stream-json --verbose \
    < "$d/prompt$n" > "$d/session$n.jsonl" || echo "session $n: exit $?"
  date +%s > "$d/ended$n"
  git add -A; git diff --cached --quiet || git commit -q -m "session $n"
  left=$(python3 -I -c 'import json,sys; print(round(float(sys.argv[2]) - [d for d in map(json.loads, open(sys.argv[1])) if d["type"] == "result"][-1]["total_cost_usd"], 2))' "$d/session$n.jsonl" "$left")
  echo "session $n is over, $left dollars left"
  [ "$(python3 -c "print($left > 0.1)")" = True ] || break
done
