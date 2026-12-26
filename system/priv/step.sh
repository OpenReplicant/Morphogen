#!/bin/sh
# sh step.sh COMMAND ARGS...  runs a command for Morphogen.Command and leaves nothing of it behind. An Erlang port alone only closes
# the command's input, which most programs never notice.
#
# The command and what it starts are a session of their own. When it ends, or our input has a line or closes (as it does when the BEAM
# is gone, however that happened), what is left of the session gets TERM, on which git removes its locks, and KILL after 2 seconds, or after as many as the line says.
# Its temporary files go too. Only a program that starts one more session of its own gets away.
exec 3<&0
TMPDIR=$(mktemp -d) || exit 1
export TMPDIR
setsid "$@" </dev/null 3<&- &
all=$!

end() {   # SECONDS
  kill -TERM "-$all" 2>/dev/null
  i=0
  while kill -0 "-$all" 2>/dev/null; do
    i=$((i + 1))
    [ "$i" -le $((${1:-2} * 10)) ] || { kill -KILL "-$all" 2>/dev/null; break; }
    sleep 0.1
  done
}

{ read -r seconds <&3; end "$seconds"; } >/dev/null 2>&1 &
watch=$!
wait "$all" 2>/dev/null   # or it says "Killed" there
code=$?
end
kill "$watch" 2>/dev/null
rm -rf "$TMPDIR"
exit "$code"
