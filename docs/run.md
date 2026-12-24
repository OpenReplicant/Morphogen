# Running Morphogen

Morphogen is one thing that you start. It runs and watches a system, writes a work item when a KPI is breached, and has `morphogen maintain`
turn that into a pull request with a measured change. You merge it, or not. It needs:

| What | Where, in the container | What it says |
| --- | --- | --- |
| the system's configuration | `/config/system.exs` | the parts to run and watch, `kpi_file:`, `work_dir:` and `maintain:` ([system/README.md](../system/README.md)) |
| the operator's settings | `/config/morphogen.local.yaml` | who the author is and where trials run ([maintain.py](../morphogen/maintain.py)) |
| the system's checkout | `/system`, read-only | its map and trials. It needs a remote `origin`, by https; Morphogen works in a clone of its own |
| state | `/state` | the work items, the clone, what `maintain` remembers |
| `GH_TOKEN` | the environment | a GitHub token for that repository alone, with write access to contents and pull requests |

## With one container

`config/system.exs`, with a `config/kpis.json` beside it ([the format](../system/lib/morphogen/kpi.ex)):

```elixir
import Config

config :morphogen,
  kpi_file: "/config/kpis.json",
  work_dir: "/state/work",
  maintain: [root: "/system", every_min: 30, env: ["GH_TOKEN"]]
```

`config/morphogen.local.yaml`:

```yaml
maintain:
  work: /state/work            # the same folder as `work_dir`
  dir: /state/maintain         # /system is read-only
  author: claude               # not in the image: the Containerfile says how to add it. Left out, it asks nobody
  hide: [cases]                # what the author is not given, such as the trials' cases; [] when there is nothing
```

```sh
podman build -t morphogen --build-arg COMMIT="$(git rev-parse HEAD)" .
podman run -d --name morphogen --read-only --tmpfs /tmp --cap-drop all --security-opt no-new-privileges \
  --userns keep-id:uid=1000,gid=1000 -e GH_TOKEN \
  -v ./config:/config:ro -v /path/to/the/checkout:/system:ro -v morphogen-state:/state morphogen
podman logs -f morphogen
```

**The system layer alone**, to run and watch with no `maintain` in that container: `podman build --target system`. It has no kit, git, gh or
Python, so less sits next to the keys that the system is given (45 MB of layers instead of 175). Do not set `maintain:` in its configuration: its
program is not there, and the start would stop. A compose file can build it from this repository by a commit:

```yaml
build: {context: "https://github.com/OpenReplicant/Morphogen.git#COMMIT", dockerfile: Containerfile, target: system}
```

`-e GH_TOKEN` takes the value from your shell; `podman inspect` shows it. The kit's other commands are there too, for the clone that `maintain`
works in: `podman exec -w /state/maintain/tree morphogen morphogen status`. A trial that runs here needs its programs in the image; add them as
you add the author.

The author and the trials are given only the variables that `env:` names. That is no wall: they run as Morphogen's own user, so a program that looks for
them can read `/config`, `/state` and Morphogen's environment. Where the system has secrets that they must not have, run trials elsewhere (`trials:`)
and give Morphogen for `maintain` a container of its own, sharing only the folder of work items.

## On the host, with a release

This needs Elixir 1.18.4 on OTP 27 to build, and uv, git and gh. The release runs on the Linux that it was built on.

```sh
uv sync --frozen --no-dev                                                  # the kit: .venv/bin/morphogen
(cd system && mix deps.get && MIX_ENV=prod mix release --path ~/morphogen)   # the system layer
MORPHOGEN_CONFIG=~/config/system.exs MORPHOGEN_LOCAL=~/config/morphogen.local.yaml RELEASE_DISTRIBUTION=none \
  PATH="$PWD/.venv/bin:$PATH" ~/morphogen/bin/morphogen start
```

The files are the same, with the host's paths. Both programs are called `morphogen`: do not put `~/morphogen/bin` in your `PATH`. If `gh` is
signed in, no `GH_TOKEN` is needed; what else git needs there, such as `SSH_AUTH_SOCK`, goes into `env:`.

## Is it working?

The log has a line for each step, such as `maintain: ... nothing is asked` or `... waits for your yes: URL`. A step that fails says why, and the
next turn tries again. [system/README.md](../system/README.md) says how a KPI can watch that.

**Not built:** a published image, signing in to a forge other than github.com, and following a system whose
checkout nobody updates (`maintain` fetches its own clone, but what Morphogen runs is what `/config` says).

**A page of the questions.** To see where they stand without reading the log, add `page: [port: 4322, dir: "/state/maintain"]` to the
configuration ([system/README.md](../system/README.md)). On the host that is `http://127.0.0.1:4322`, with your `maintain` folder as `dir:`. In the container
it also needs `bind: {0, 0, 0, 0}`, a `password:` and `-p 127.0.0.1:4322:4322`.
