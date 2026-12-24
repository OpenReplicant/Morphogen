# Setting up the intake: a judge the author cannot reach

*This is about how the judge takes in a candidate. How a spec or a system becomes a map with goals is in [from-a-spec.md](from-a-spec.md).*

On one machine, an agent that writes candidates runs as the person it works for and can read whatever that
person can: the held-out answers, `morphogen.local.yaml`, the evidence log. A container does not change that,
because the same user starts it. So verdicts that admit a change need the judge to run as another Unix user,
whose home the author's side cannot enter ([judge.md](judge.md#a-judge-the-author-cannot-reach);
`morphogen/intake.py`). This page sets that up. Every step that needs root is the owner's; an agent should
not do them.

Checked on Ubuntu 24.04 with sudo 1.9.15 and Podman 4.9. The sudoers argument pattern in step 5 needs sudo
1.9.10 or later.

## 1. The judge's user

```
sudo useradd --system --create-home --home-dir /var/lib/morphogen-judge --shell /usr/sbin/nologin morphogen-judge
sudo chmod 700 /var/lib/morphogen-judge
```

Rootless Podman needs subordinate ids and a runtime directory that outlives a login:

```
sudo usermod --add-subuids 200000-265535 --add-subgids 200000-265535 morphogen-judge
sudo loginctl enable-linger morphogen-judge
```

Below, `J` is `sudo -u morphogen-judge env HOME=/var/lib/morphogen-judge XDG_RUNTIME_DIR=/run/user/$(id -u morphogen-judge)`.

## 2. Morphogen, the judge's own install

Install from GitHub, never from the author's clone (the author could change that):

```
J python3 -m venv /var/lib/morphogen-judge/venv
J /var/lib/morphogen-judge/venv/bin/pip install "morphogen @ git+https://github.com/OpenReplicant/Morphogen@COMMIT"
```

Pin `COMMIT`, and move it only by hand, as the owner.

## 3. The clone, the answers and the request

```
J git clone https://github.com/OWNER/PROJECT /var/lib/morphogen-judge/projects/PROJECT
J mkdir -p /var/lib/morphogen-judge/private/PROJECT /var/lib/morphogen-judge/requests
```

Put the held-out answers in `private/PROJECT/` (copied in by the owner; the author's side never holds them),
and write `requests/NAME.yaml`, a request with no candidate:

```
morphogen: request/v1
kind: judge
project: /var/lib/morphogen-judge/projects/PROJECT
base: main
target: cell:CELL
local:
  sandbox: podman
  sandbox_image: docker.io/library/python@sha256:...      # pinned by digest
  cells: {CELL: {private: /var/lib/morphogen-judge/private/PROJECT, verdicts: 5, alpha: 0.05}}
```

## 4. The judge's container store

Rootless Podman keeps images per user, so pull as the judge: the sandbox image, any service images, and run
the model gateway (if the cell calls models) under the judge too.

```
J podman pull docker.io/library/python@sha256:...
```

## 5. The one door

A root-owned script, `/usr/local/bin/morphogen-intake` (mode 755, in a directory only root can write):

```
#!/bin/sh
cd /var/lib/morphogen-judge || exit 2
HOME=/var/lib/morphogen-judge XDG_RUNTIME_DIR=/run/user/$(id -u) PATH=/usr/local/bin:/usr/bin:/bin
export HOME XDG_RUNTIME_DIR PATH
exec /var/lib/morphogen-judge/venv/bin/morphogen intake judge "$1"
```

and one sudoers rule (`sudo visudo -f /etc/sudoers.d/morphogen-intake`), with the request name restricted
to the names the intake takes:

```
AUTHOR ALL=(morphogen-judge) NOPASSWD: /usr/local/bin/morphogen-intake ^[a-z0-9][a-z0-9-]*$
```

Never add `intake advance` to it: moving the judge's base is the owner's, with their password.

If the author's user also has `(ALL) ALL` with a password (the usual for a person's own account), an agent
working as that user can act as the judge whenever sudo has the password cached. Make sudo ask every time for
that user, `Defaults:AUTHOR timestamp_timeout=0`, or run the agent as a user of its own.

## 6. Check it, from both sides

```
morphogen intake doctor NAME --judge morphogen-judge                              # as the author
J /var/lib/morphogen-judge/venv/bin/morphogen intake doctor NAME --side judge     # as the judge (the owner runs it)
```

Each prints its checks and exits 1 if one fails. `check_by_hand` lists what one side cannot see.

## 7. Use it

```
git bundle create - my-branch ^main | sudo -u morphogen-judge /usr/local/bin/morphogen-intake NAME
```

When main moves, the owner moves the judge's base forward (only forward):

```
git bundle create - main ^OLD_BASE | sudo -u morphogen-judge /var/lib/morphogen-judge/venv/bin/morphogen intake advance NAME --home /var/lib/morphogen-judge
```

To let a mapper read the verdicts, set `evidence_file` in the judge's clone's `morphogen.local.yaml` to a
path the author's side can read (docs/contract.md); the records hold no held-out cases.
