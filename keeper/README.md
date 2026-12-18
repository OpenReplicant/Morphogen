# The keeper's orchestrator, as a map and a catalog

The keeper (BRIEF.md, current direction, 2026-12-17) is a watcher on Cascode's loop with an Elixir/OTP orchestrator as
its hands. These files describe the orchestrator in Morphogen's own format ([docs/artifacts.md](../docs/artifacts.md)):

- [`map.yaml`](map.yaml): its parts and the interfaces between them;
- [`catalog.yaml`](catalog.yaml): the existing Elixir and OTP projects that could fill each part, with licence, latest
  Hex release and a quote from each project's own README or Hex record;
- [`morphogen.yaml`](morphogen.yaml): the Location naming both.

They sit here until the orchestrator has a repository of its own, where this folder becomes its root. Nothing judges
them yet: no cell has a `morphogen` block, and Morphogen's own `catalog-info.yaml` does not name them.

## The minimal pick

Read on 2026-12-17, nothing installed or run. "Glue" means configuring a library and a few lines of the keeper's own;
"real work" means logic only the keeper has.

| Part | Pick | Size | Also considered |
|---|---|---|---|
| Supervision: one actor per part | OTP's Supervisor, DynamicSupervisor, Registry | glue | Jido (an agent framework; overlaps with Cascode, the keeper's mind) |
| Ports: other languages as actors | MuonTrap | glue | Elixir's Port (leaves orphans), erlexec, Exile, Pythonx (embeds Python: not an actor) |
| Durable jobs | Oban on SQLite3 | glue | Oban Pro (paid), Exq (Redis), Quantum, Honeydew (inactive) |
| Deploy with rollback | Reactor (undo in reverse) | real work: the steps and their undo | Sage (no release since 2022), Gust (young, no undo), Commanded (needs Postgres) |
| Scale-out | none on one machine; then libcluster with Horde or Highlander | glue, later | FLAME (heavy work elsewhere), Partisan, Swarm (inactive) |
| Keep what runs equal to the signed manifest | a GenServer of the keeper's own | real work, small: the keeper's core loop | file_system (optional), Bonny (Kubernetes only) |
| Judge gate: deploy only what the judge signed | `git verify-commit` with an allowed-signers file, through the port | glue, security-critical: red-team tests first | Erlang's crypto (Ed25519), ssh_signature (too young), cosign |
| Health probes, last known good | Req; a directory under the keeper's OS user | glue | OpenTelemetry (optional) |

Four libraries in all (MuonTrap, Oban with Ecto's SQLite3 adapter, Reactor, Req); the rest is OTP and git. The real work is
the deploy steps with their undo and the loop that compares the signed manifest with what runs. Two things are still
open and not chosen here: the signed manifest's exact form (the judge's side), and how messages are routed between
actors, which the direction leaves out on purpose.
