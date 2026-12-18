# The keeper: a plan (draft, 2026-12-18)

Nothing here is built. This plan turns the keeper of BRIEF.md's current direction (2026-12-17, Substrate S-308) into
phases with acceptance checks. It takes the parts named in the keeper's map and catalog (`keeper/` on draft #145) as
given and does not change them. Its input was a guiding document the owner wrote with a smaller model on 2026-12-18
("Morphogen MAPE-K Implementation Plan"); the owner asked for it to be read critically, and this plan keeps what fits
the decisions already made and says what it changes and why.

Whether Substrate's agent harness and Cascode should move to Elixir libraries (Jido, Alloy, Runic) is a separate
question, answered in Substrate's `docs/elixir-agent-libraries.md`: they stay where they are for now.

## What the keeper is

The keeper is one agent running the MAPE-K loop over deployments. MAPE-K is the shape of every agent's loop, not a role
inside Morphogen (S-242); Morphogen proper is the judge, which runs in a forge's CI as the required `morphogen-judge`
check. The keeper has two halves on the machine, under its own OS user, with credentials of its own:

- **The watcher** decides. It is Cascode's loop (observers, System 1 for routine, System 2 for novelty), a Python
  process the orchestrator runs behind a port. It reads what the orchestrator reports and asks it to act.
- **The orchestrator** acts. It is an Elixir/OTP application in its own repository, governed by Morphogen. Every
  running part is an actor in it: a BEAM process, or an OS process or container behind one.

The judge signs what it passes and never deploys. The keeper deploys only what the judge signed and never grades.

## What this plan keeps from the guiding document

- **One loop, not two.** What the monitor saw decides where the execute step lands (a process, a container, a cluster);
  the same evidence log and the same choices serve every level.
- **A runner behaviour** with `guarantees/0` (what isolation a runner gives, which `doctor` reports) and `watch` (event
  streams such as `podman events` or the Kubernetes watch API, never polling where a stream exists).
- **A SystemMap**: the live topology as the orchestrator knows it, queryable for blast radius and guarantees.
- **An append-only evidence log** of everything the keeper saw and did.
- **Podman first, Kubernetes later**, applied declaratively so that applying the same manifest twice is safe;
  Kubernetes's own controllers (HPA, PodDisruptionBudget, operators) keep their loops and the keeper watches their
  decisions.
- **One machine first**; distribution when there is a second.
- **Live inspection is a developer's tool**, never a production interface, and never reachable by the agent.
- **Cognee as a service** run by a runner like any other part.
- **`status` and `doctor` commands**, and an acceptance check at the end of every phase with the tests green.

## What this plan changes, and why

| # | The guiding document | This plan | Why |
|---|---|---|---|
| 1 | Self-heal: an LLM writes a patch, `Code.compile_string` checks it, unit tests run, `:code.purge` loads it into the running system | A fix is a candidate like any other: an intent goes to a worker, the worker's branch goes to the CI judge, the judge signs a build, and the keeper deploys that build through the same deploy workflow as everything else. Hot loading ships only signed releases of the orchestrator's own code | Generate and judge stay separate (2026-12-06), and only the judge reads held-out tests (2026-12-17). `Code.compile_string` runs in the same VM, so it is not a sandbox. Loading code is the power the agent must never hold (plan "Why Erlang/OTP") |
| 2 | The Graphboard graph is the desired state; a reconciler applies the graph to the territory | The desired state is the latest manifest the judge signed. A gap between the map and a blueprint goes out as a request (an intent), never as a change | Anything that can write to a board would otherwise change production. The reconciler that built toward a blueprint was dropped on 2026-12-17 (S-308) |
| 3 | A new repository that ports all of Python Morphogen, Judge included | Python Morphogen and its tests stay as they are; the judge stays in CI. The orchestrator is new code in its own repository, and nothing is ported without a reason found in use | Morphogen's 430 tests and its CI judge work; the part that gains most from OTP (supervising, deploying, rolling back) has not been built yet |
| 4 | `GenEvent` handlers for exceptions, port exits and node loss | `:telemetry` events, `Process.monitor`, supervisor child exits, `Node.monitor`, and each runner's own event stream | `GenEvent` is deprecated in Elixir |
| 5 | A `Judge` GenServer in the keeper evaluates events against invariants | No judge in the keeper. The keeper checks health and invariants named in the signed manifest (probes, KPIs, limits) and records what it saw as evidence; that is monitoring, not a verdict | The judge never deploys and the keeper never grades (S-308); the judge is frozen in CI and grows only through S-245's escalation |
| 6 | PatchAgent, Optimiser and InfraPlanner agents in Morphogen | None. The watcher chooses from a closed set of moves (below); anything else is a request | Morphogen has no builder agents (S-308); optimizers live in each component and Morphogen gates what they find (S-309) |
| 7 | A Graphboard MCP bridge in the keeper (`recall`, `impact`, `query`) feeding analysis, and SystemMap pushing into Graphboard | Files only: SystemMap writes an observed map in the `morphogen/v1` format, and the evidence log is a file; Graphboard's mapper reads them. The watcher's own observers read what they need | Morphogen neither reads nor administers Cognee (S-308 b); parts meet through files, commands and HTTP contracts (Substrate rule 1) |

Two items in the guiding document are not ours to place: the "Kernel" repository (a governed record with invariants and
clearance) is not one of the four repositories here, so this plan leaves it out until the owner says what it is; and its
choice of a local model for self-heal falls away with item 1 (the watcher's System 2 is open question 12 in the plan).

## The watcher's moves

The watcher asks the orchestrator for one of these, and nothing else:

1. **Deploy** a build the judge signed (the deploy workflow below).
2. **Restart** a part from the version it already runs.
3. **Roll back** a part to its last known good.
4. **Hold**: stop deploying to a part until a person or a newer signed manifest clears it.
5. **Scale** a part inside the limits the signed manifest names.
6. **Request**: send an intent (an `event.v1` line) describing a gap or a repeated failure, with its evidence, for
   whoever picks workers (open question 2 in the plan: Substrate's agent or a catalog of the keeper's own).

The orchestrator refuses a move whose target is not in the latest signed manifest or its last known good, whatever
asked for it.

## The orchestrator's parts

```
Keeper.Application
└── Keeper.Supervisor (:one_for_one)
    ├── Keeper.EvidenceLog        append-only event.v1 file under the keeper's OS user
    ├── Keeper.Telemetry          handlers that turn :telemetry events into evidence
    ├── Keeper.Gate               checks the judge's signature on a manifest (map: keeper-gate)
    ├── Keeper.SystemMap          the observed topology, written out as a morphogen/v1 Map
    ├── Keeper.Jobs               Oban on SQLite3: deploys, rollbacks, periodic probes (map: keeper-jobs)
    ├── Keeper.Health             probes from outside with Req; the last known good on disk (map: keeper-health)
    ├── Keeper.RunnerSupervisor   DynamicSupervisor, one runner per running part (map: keeper-supervision, keeper-ports)
    │   ├── Keeper.Runner.Process     an OS process under MuonTrap
    │   ├── Keeper.Runner.Podman      a rootless Podman container
    │   └── Keeper.Runner.Kubernetes  later
    ├── Keeper.Manifests          keeps what runs equal to the signed manifest; starts Reactor deploys (map: keeper-manifests, keeper-workflows)
    └── Keeper.Watcher            the port to Cascode's loop: reports out, requests in (map: keeper-watcher)
```

The names in brackets are cells in #145's `keeper/map.yaml`. Three parts here are new to that map: the evidence log,
SystemMap and the runner behaviour. They belong in the map when #145 has merged; this plan does not edit it.

### The runner behaviour

The guiding document's callbacks take no process, so a runner module could run only one instance. Here each running
part is one runner process, and the behaviour says what a runner of that kind can do:

```elixir
defmodule Keeper.Runner do
  @type part :: %{name: String.t(), artifact: String.t(), digest: String.t(), limits: map()}

  @callback start_link(part, keyword()) :: GenServer.on_start()
  @callback status(GenServer.server()) :: {:ok, map()} | {:error, term()}
  @callback stop(GenServer.server(), timeout()) :: :ok | {:error, term()}
  @callback guarantees() :: [atom()]          # e.g. [:own_os_user, :cgroup_limits, :no_orphans]
  # A runner subscribes to its own event stream (podman events, the Kubernetes watch API, MuonTrap's exit)
  # and sends each event to the SystemMap and the evidence log as a message.
end
```

A part always starts from an entry in a signed manifest: an image by digest, or a release by digest. A runner cannot
start anything else.

### SystemMap

It holds what the orchestrator knows is running: the supervision tree, each runner and its guarantees, each part's
artifact digest and health, and (later) nodes. Its queries:

- `blast_radius(part)`: the parts that consume what this one provides, from the map's `consumes` and `provides`, and its
  supervision siblings when the strategy restarts them together;
- `guarantees_for(part)`;
- `drift()`: running parts whose digest differs from the latest signed manifest, or signed parts that are not running.
  Drift is measured against the signed manifest, never against a board or a blueprint;
- `serialize()`: an observed `morphogen/v1` Map written to a file for Graphboard's mapper.

### The evidence log

One `event.v1` line per thing seen or done (schemas/event.v1.json), appended to a file the keeper's OS user owns, each
line carrying the hash of the line before it so that a later edit shows, as Morphogen's own evidence log does
(schemas/evidence-record.v1.json). The watcher reads it, and Graphboard's mapper
may read it; nothing writes to it but the keeper.

## The deploy workflow

The same steps for every kind of part, as Reactor steps with their undo (the plan's "orchestrator" section):

1. `Keeper.Gate` checks the judge's signature on the manifest; nothing below runs if it fails.
2. Fetch the build by its digest and check the digest.
3. Start the new version beside the old one, under its own runner.
4. Probe it from outside, and watch the part's KPIs, over a soak window.
5. On a pass, move traffic to the new version (for HTTP parts, a Caddy or gateway upstream change), stop the old one and
   keep it as last known good. On a failure, stop the new one; nothing moved.
6. Record the outcome as evidence.

Each deploy is an Oban job, unique per part, so two deploys to one part never overlap, and a deploy interrupted by a
restart of the orchestrator resumes or undoes when it comes back.

## Phases

Each phase ends with its tests green offline (`mix test`, no network, no keys) and the acceptance checks below.

**Phase 0: the repository and the skeleton.** The owner makes the orchestrator's repository. An OTP application with
the supervision tree above (runners empty), the evidence log, the telemetry handlers, `mix keeper.status` (the tree) and
`mix keeper.doctor` (runners and their guarantees).
Acceptance: killing a supervised child restarts it and writes an exit event; exceeding the restart intensity stops
the part and writes that it gave up; `doctor` lists each runner kind with its guarantees.

**Phase 1: runners for OS processes and Podman.** `Keeper.Runner.Process` on MuonTrap (named OS user, cgroup v2
limits) and `Keeper.Runner.Podman` on the rootless Podman service, each with its event stream.
Acceptance: a container started from an image digest reports healthy; `podman kill` from outside reaches the evidence
log through the event stream; killing the orchestrator's VM leaves no child process behind; a part over its memory
limit is stopped by the cgroup and the event says so.

**Phase 2: SystemMap and the watcher in shadow.** SystemMap and its queries; the watcher (Cascode's loop) runs behind a
port, reads reports, and its requests are logged and not carried out.
Acceptance: `SystemMap.serialize/0` validates against `schemas/morphogen-map.v1.json`; `blast_radius/1` matches a
fixture map; with the watcher in shadow, a test asserts that no runner receives a call.

**Phase 3: the gate, red team first.** The cheats go into tests before the check is written, as Morphogen's rules ask.
Acceptance: each of these is refused before any runner is called: an unsigned manifest; a signature by a key not in the
allowed-signers file; a valid signature over a manifest whose digest differs from the build fetched; an older signed
manifest replayed after a newer one (manifests carry a sequence number that only goes up); an allowed-signers file or
key directory writable by any user but the keeper's.

**Phase 4: deploy with undo.** The deploy workflow above, on Reactor, Oban (SQLite3) and Req.
Acceptance: a good build replaces the old one and the old one is kept as last known good; a build that fails its probe
is stopped and the old one never stopped serving; killing the orchestrator in the middle of a deploy ends, after its
restart, with either the new version passed or the old one running; two deploys requested for one part run one after
the other.

**Phase 5: keeping what runs equal to the signed manifest.** `Keeper.Manifests` notices a newly signed manifest and
deploys each difference, and restores a part that was stopped or changed by hand.
Acceptance: a part stopped by hand comes back at its signed version; editing a board, a map or a blueprint changes
nothing that runs; a gap between the map and a blueprint produces only a request event.

**Phase 6: the watcher's moves, live.** The watcher's requests are carried out, limited to the moves above.
Acceptance: a move whose target is outside the signed manifest and the last known good is refused and logged; a crash
loop ends in a rollback to last known good and a request event carrying the crash evidence.

**Phase 7: taking parts over from compose.** One Substrate part at a time moves from compose and `start.sh` to the
keeper, starting with one that has no state (the decider's llama-server is a candidate).
Acceptance: Substrate's tests pass with that part run by the keeper; stopping the keeper leaves compose able to start the
part again.

**Phase 8, later: upgrading the orchestrator in place.** Only from releases the judge signed; restart from a signed
release stays the default.
Acceptance: an unsigned release is refused; a signed upgrade and the downgrade back both leave every runner running.

**Phase 9, later: Kubernetes.** `Keeper.Runner.Kubernetes` over the API with the watch stream; server-side apply of
signed manifests only.
Acceptance: a pod deployed from a signed manifest is OOM-killed; the watch reaches the evidence log; the watcher raises
memory only up to the signed limit, and past it sends a request.

**Phase 10, later: a second device.** libcluster, with Horde or Highlander for what must run once (catalog); Erlang
distribution over TLS; the cookie and certificates only with the keeper's OS user.
Acceptance: a request on one node deploys a part on the other; a node that does not hold the certificate cannot join.

## What the keeper never does

These go into its red-team tests as they become possible:

- load or start anything the judge did not sign;
- take a command from anything but its watcher's port and its own jobs (the agent cannot write to either);
- read held-out tests or grade a candidate;
- open Erlang distribution, a remote shell or live inspection to the agent;
- change what runs because a board, map or blueprint changed.

## Open questions for the owner

- The orchestrator repository's name (the guiding document suggests `Morphogen-OTP`).
- The signed manifest's exact form (the catalog's simplest: an SSH signature over a git commit or tag, checked with
  `git verify-commit` and an allowed-signers file).
- The soak window and probes for each part, and what stays in compose until the keeper starts everything (plan
  question 1).
- Where a request goes (plan question 2), what counts as the keeper doing well (question 3), and the watcher's System 2
  (question 12). Qwen Code, run with Qwen models through the gateway, is a candidate for that System 2: Substrate's
  `docs/elixir-agent-libraries.md` sets out the wrapper (its own memory off, its tools denied but the read-only ones,
  per-run budgets) and the keeper would supervise it as one more process under `Keeper.RunnerSupervisor`. The watcher
  still proposes only the six moves above, so whatever answers as System 2 never deploys or grades.
- What the "Kernel" repository in the guiding document is, if it should be in this picture.
- Whether the watcher and orchestrator talk over a port (this plan's default, the simplest) or over the NATS layer being
  planned for Viewspace; S-308 leaves message routing out on purpose.
