# Everything as an actor: how far that is true

An actor has a name, keeps its own state, takes one message at a time, and is started and stopped by a supervisor that need not know
what is inside. On the BEAM that is a process, and Erlang guarantees it. For everything else a process **stands for** the thing: it
gives it a name, a place on the live map, a health and a way to be asked. Where the likeness ends is in bold.

## What the words mean, and what there is

| Thing | Start, stop, health | A message and its answer | A crash, and what must survive it | Where it runs, what it reaches, who may stop it | Morphogen today, and what is missing |
| --- | --- | --- | --- | --- | --- |
| **A process on the BEAM** | at once; it lives or it does not. **One that is stuck looks alive** | a call, with a time limit | its supervisor starts it again in microseconds; its memory is gone, so what matters is in a file (a ledger) | this node, with all rights the node has; whoever has its name | Complete: `cell.ex:47`, `placement.ex:36`, `placement/local.ex`, `restart.ex`. Missing: a check for one that is stuck |
| **An OS process** | a command; a signal, then a kill; a port or a file says that it is well | its input and output, or a socket | seen by its exit code. **Killed outright, the BEAM can leave it running with nobody in charge** | this machine, with its user's rights | `maintain.ex` for the one there is, with `priv/step.sh`: a session that ends with the BEAM. MuonTrap 2.1.0 ends grandchildren only with cgroups, which a rootless container cannot make |
| **A container** | through the engine; its own health check, or a URL | HTTP | started again. **All its connections and what it held in memory are lost, and it needs seconds or minutes**; volumes survive | what its description lets it reach; its cell, a person | `cell/container.ex`. Missing: following its log |
| **Another BEAM node** | not ours to start; the connection is its health | the same call as here | **"crashed" and "cannot be reached" look the same**, so two may do one job | another machine that is trusted fully: a node may do anything on another | Nothing, on purpose (`RELEASE_DISTRIBUTION=none`). Only `placement.ex` would change |
| **A machine without the BEAM** | mostly by a person or its host's API; answers or not | SSH, or its container engine | its services start by its own systemd | another place; its owner | Nothing. Its engine's socket, forwarded by SSH, would do for containers |
| **Somebody else's HTTP endpoint** | **cannot be started or stopped by us**; a probe | HTTP, and it may limit us | we can only reconnect, wait or go elsewhere | theirs; we can stop only our own calls | `proxy.ex`: connects (`:72`), probes (`:141`), cuts and limits our calls (`:41`, `:110`), one call at a time |
| **A model on a GPU** | a container that loads for seconds to a minute; well when it is loaded | HTTP, an answer in pieces, for minutes | started again; **the prompts it had read are lost, so the next answer is slow** | the card is **something two cannot have at once**; whoever holds it, and a person before all | `lease.ex`, `door.ex`. Missing: measuring what is really in use |
| **A batch job** | starts once and ends; **ended is success, not a crash**; only its progress says that it is well | its arguments; its exit code and files | run again only if that does no harm | as a container; its owner | `Cascode.Source.Timer` gives the time. Missing: a container that is to end |
| **A person** | **neither**; free, busy or away | a question; **the answer takes hours, or never comes** | nothing to restart; the question must be on disk | nobody stops them; they may stop everything | Cascode's `ask:` waits for a yes; a person's hold on a resource is kept in a file (`lease.ex:100`). Missing: what happens when nobody answers |

So it holds for what is written in Elixir, for containers, and for something that several must share; of HTTP services Morphogen sees
the state and acts only on its own calls. An earlier `actor-model` (Go on NATS) had the same aim; its container wrapper believed what it
had last done and never looked.

## A container, and a share of the GPU

```elixir
config :morphogen,
  engine: "/run/user/1000/podman/podman.sock",
  door: [port: 4320],
  resources: [{"gpu", %{intent: "the card's memory", kpis: %{}, size: 7.5, unit: "GB", file: "/state/gpu.json"}}],
  containers: [{"local-llm", %{intent: "the chat model", kpis: %{}, container: "substrate-local-llm-1", existing: true,
                               url: "http://local-llm:8080", needs: {"gpu", 7.2}, idle_s: 600}}]
```

A program puts `http://127.0.0.1:4320/use/local-llm` in front of the path. Its request starts the model if there is room, stops an idle
one if there is not, or waits its turn, two minutes at most. For a person who wants the card:

    curl --json '{}' http://127.0.0.1:4320/resources/gpu/release            # stop what is on it; what needs it may start again
    curl --json '{"by": "ann"}' http://127.0.0.1:4320/resources/gpu/mine   # and nothing starts, until the same with /open

While ann has it, a request is answered at once with "taken by ann, since ...", so the assistant can say why it is silent.

- **The engine's socket gives away everything**: Podman's manual says that it "allows arbitrary code execution as the user running the
  API". A container that has it can start another with the home folder mounted, `.env` included. On the host Morphogen is that user
  already. In a container, give it [engine.caddy](engine.caddy)'s socket: for the containers it names, how they are, start and
  stop. It can't create, so those are compose's (`existing: true`); it shows their settings, so they must hold no secret.
- **With Morphogen on the host**, compose's network can't reach its loopback: the door listens on a socket (`door: [socket: ...]`) that a small
  relay shares, as for the traces. And the model needs a published port, which S-298 avoids.
- In compose such a container has no restart policy, or Podman starts one again that Morphogen takes for ended.
- Requests that alternate between two models that do not fit together load one each time: fair, and slow.

## What exists, and what we take from it

- **[llama-swap](https://github.com/mostlygeek/llama-swap) v285 does all this for models alone** (read, not tried): sizes against a limit, idle time, pause and
  resume, a URL for each model. With llama.cpp in its own container it needs no engine socket. Ours also shares the card with a
  batch job or a person's program, and is on the live map and in the KPIs. If only models ever share the card, prefer llama-swap.
- **compose, or systemd with Quadlet** (Podman 4.9): they make containers and keep those that always run. Not to be built again.
  systemd's `Conflicts=` can keep two apart, but stops the other also in the middle of an answer.
- **Kubernetes and Nomad**: restarts that wait longer each time, and a task that says what it needs. Not their schedulers.
- **`:syn` 3.7.0**, with libcluster 3.6.1 to find nodes, behind `Placement` with a second machine (Horde
  0.10.0 is a year old). Not FLAME 0.5.4: it starts machines for Elixir code, and our models are not Elixir.

## The order for the rest

1. **Use it in Substrate**, by configuration: the door before the four models, `engine.caddy` as a service, and "release the GPU" and
   "the GPU is mine" as rules in the assistant, which must not need the model that they stop.
2. **What is really free on the card**, read before a start. A game or a model started by hand is not in the sizes: it shows as a model
   that can't start, with its last words. `mine` with a `size` is how another program says what it takes.
3. **A container that is to end**: a batch job, started by a timer or a person, that takes its share of the GPU like the others.
4. **A person's silence**: a question with a time after which something is done, or somebody else asked.
5. **An engine on another machine**, by its socket forwarded over SSH, once there is one that is always on. Then `:syn`, if cells must move.
