# The pilot, to repeat it

What [docs/pilot-2026-12-24.md](../../docs/pilot-2026-12-24.md) tells was done with these files. They hold nothing of the three programs or the cases:
`prepare.sh` fetches those at fixed commits. It needs podman, git, python3, uv, and Claude Code, signed in; the runs cost up to 54 calls.

```sh
./prepare.sh ~/pilot                              # programs, toolboxes, cases
(cd ~/pilot/cases && sha256sum -c) < hidden.sha256
./side-a.sh ~/pilot gron 1                        # Claude Code alone
./side-b.sh ~/pilot gron 1                        # Morphogen, with what is in side-b/gron
python3 -I score.py ~/pilot gron out.json a1=~/pilot/runs/a-gron-1/tree b1=~/pilot/runs/b-gron-1/tree
```

`box` runs a command in a container without a network. `inside.py` is the measuring that `score.py` does in there. `podman rmi` the images `mgtest-pilot-*` afterwards.
