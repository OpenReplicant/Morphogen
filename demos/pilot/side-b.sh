#!/bin/sh
# side-b.sh LAB NAME RUN: the wish through `morphogen maintain`, asked twice; whatever pull request comes is merged. What a newcomer had to
# write beforehand is in side-b/NAME. The result is LAB/runs/b-NAME-RUN/tree. The installed `morphogen` has to be in PATH.
set -eu
here=$(cd "$(dirname "$0")" && pwd); lab=$(cd "$1" && pwd); name=$2; d=$lab/runs/b-$2-$3
mkdir -p "$d/bin"; ln -s "$here/bin-b/gh" "$d/bin/gh"; ln -s "$here/bin-b/claude" "$d/bin/claude"
PATH="$d/bin:$PATH"; export PATH
sh "$here/start-tree.sh" "$lab" "$name" "$d/mine"
cd "$d/mine"
gh repo create --private --source . --push
cp -r "$here/side-b/$name/." .
git add -A; git commit -q -m "Morphogen: a map and a trial"
wish() { python3 -I -c 'import json,sys; w=json.load(open(sys.argv[1])); print((w["again"]+" " if sys.argv[3]=="2" else "")+w[sys.argv[2]])' "$here/wishes.json" "$name" "$1"; }
for n in 1 2; do
  date +%s > "$d/began$n"
  morphogen ask "$(wish $n)"
  git add questions; git commit -q -m "A question"; git push -q origin main
  for step in 1 2 3 4 5 6; do
    said=$(morphogen maintain 2>&1) || true
    echo "$said"
    url=$(echo "$said" | grep -o 'https://forge/pr/[0-9]*' | tail -n 1) || true
    if [ -n "$url" ]; then gh pr merge "$url"; git pull -q --rebase origin main; break; fi
    case $said in *"budget of this run"*) break ;; esac
  done
  date +%s > "$d/ended$n"
done
git clone -q "$d/origin.git" "$d/tree"
