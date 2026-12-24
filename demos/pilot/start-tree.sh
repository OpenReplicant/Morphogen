#!/bin/sh
# start-tree.sh LAB NAME FOLDER: the program as both sides get it, with the visible cases, as a repository of one commit
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$3"
git -C "$1/src/$2" archive HEAD | tar -x -C "$3"
mkdir "$3/cases"; cp "$1/cases/$2/visible/"* "$3/cases/"
[ ! -d "$here/common/$2" ] || cp "$here/common/$2/"* "$3/cases/"
cd "$3"; git init -q -b main; git add -A -f; git commit -q -m "$2, and cases to try it on"
