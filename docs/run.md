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
  sandbox: none                # there is no Podman in this container: a trial runs as Morphogen's own user. Or `trials:` (below)
```

In a clone of this repository, with the folder `config` in it:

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

**There is no sandbox for trials in this container.** Podman is not in it, and `sandbox: podman` there stops each step at its start and says so.
`sandbox: none` has to be written, and means this: a change that an author wrote is run, before anybody has seen it, as Morphogen's own user. The author and
the trials are given only the variables that `env:` names, but that is no wall: a program that looks for them can read `/config`, `/state` and Morphogen's
environment, with `GH_TOKEN`, and has the network. Your machine outside the container is what it does not reach. Where that is too much, one of these:

- `maintain` on the host, with `sandbox: podman` and the same folder of work items as `work:`; the container then runs the system alone
  (`--target system`).
- trials elsewhere, by a command of yours (`trials:`), with no `sandbox` here: what holds there is up to that place.

## On the host, with a release

In a clone of this repository. This needs Elixir 1.18.4 on OTP 27 to build, and uv, git and gh. The release runs on the Linux that it was built on.

```sh
uv sync --frozen --no-dev                                                  # the kit: .venv/bin/morphogen
(cd system && mix deps.get && MIX_ENV=prod mix release --path ~/morphogen)   # the system layer
MORPHOGEN_CONFIG=~/config/system.exs MORPHOGEN_LOCAL=~/config/morphogen.local.yaml RELEASE_DISTRIBUTION=none \
  PATH="$PWD/.venv/bin:$PATH" ~/morphogen/bin/morphogen start
```

The files are the same, with the host's paths. Both programs are called `morphogen`: do not put `~/morphogen/bin` in your `PATH`. If `gh` is
signed in, no `GH_TOKEN` is needed; what else git needs there, such as `SSH_AUTH_SOCK`, goes into `env:`. There trials can run in the
[sandbox](start.md#the-sandbox): `sandbox: podman` and a `sandbox_image`, with `"XDG_RUNTIME_DIR"` and `"DBUS_SESSION_BUS_ADDRESS"` in `env:`, by which rootless
Podman finds its place and its limits.

**Never start Podman with another `HOME` beside your own running containers**, unless `XDG_RUNTIME_DIR` is another too: a second store in the same
runtime folder can cost all of them their files. Morphogen calls the engine with your environment as it is, and refuses when only one of the two is yours. A
trial of yours that calls Podman itself (`sandbox: none`, `trials:`) gets your environment unchanged too: leave `HOME` and `XDG_*` alone in it.

## Is it working?

The log has a line for each step, such as `maintain: ... nothing is asked` or `... waits for your yes: URL`. A step that fails says why, and the
next turn tries again. [system/README.md](../system/README.md) says how a KPI can watch that.

**Not built:** a published image, signing in to a forge other than github.com, and following a system whose
checkout nobody updates (`maintain` fetches its own clone, but what Morphogen runs is what `/config` says).

## The lab

The lab is web pages that show the system's map, what runs (only of the process that serves them), its settings, what is in trial and what came of it. They only show. It reads two files in
`maintain`'s folder (`.morphogen/maintain` in the checkout, unless `dir` says otherwise), so it runs by itself, from the system layer's image. In the
system's checkout, with a `lab.exs` of these two lines:

```elixir
import Config
config :morphogen, page: [port: 4322, bind: {0, 0, 0, 0}, dir: "/state", password: fn -> System.fetch_env!("PAGE_PASSWORD") end]
```

```sh
podman build -t morphogen-lab --target system https://github.com/OpenReplicant/Morphogen.git
export PAGE_PASSWORD='at least twelve characters'     # choose your own
podman run -d --name morphogen-lab --userns keep-id:uid=1000,gid=1000 --read-only --tmpfs /tmp --cap-drop all --security-opt no-new-privileges \
  -e PAGE_PASSWORD -e MORPHOGEN_CONFIG=/lab.exs -p 127.0.0.1:4322:4322 -v ./lab.exs:/lab.exs:ro,Z -v ./.morphogen/maintain:/state:ro,Z morphogen-lab
```

Then open http://127.0.0.1:4322 and give any name with that password. Before the first `morphogen maintain` there is no folder to mount:
`mkdir -p .morphogen/maintain` makes it, and the pages say what is not there yet. To run the lab in the same container as `maintain`, add the `page:` line to `config/system.exs` above, with
`dir: "/state/maintain"`, and `-p 127.0.0.1:4322:4322` to its `podman run`. The settings are in [system/README.md](../system/README.md#the-lab).
