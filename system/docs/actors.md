# Everything as an actor: how far that is true

An actor has a name, keeps its own state, takes one message at a time, and is started and stopped by a supervisor that need not know
what is inside. On the BEAM that is a process, and Erlang guarantees it. For everything else a process **stands for** the thing: it
gives it a name, a place on the live map, a health and a way to be asked. Where the likeness ends is in bold.

## What the words mean, and what there is

| Thing | Start, stop, health | A message and its answer | A crash, and what must survive it | Where it runs, what it reaches, who may stop it | Morphogen today, and what is missing |
| --- | --- | --- | --- | --- | --- |
| **A process on the BEAM** | at once; it lives or it does not. **One that is stuck looks alive** | a call, with a time limit | its supervisor starts it again in microseconds; its memory is gone, so what matters is in a file (a ledger) | this node, with all rights the node has; whoever has its name | Complete: `cell.ex:47`, `placement.ex:36`, `placement/local.ex`, `restart.ex`. Missing: a check for one that is stuck |
| **An OS process** | a command; a signal, then a kill; a port or a file says that it is well | its input and output, or a socket | seen by its exit code. **Killed outright, the BEAM can leave it running with nobody in charge** | this machine, with its user's rights | `driver/program.ex`: kept running, or by turns; `maintain.ex` for one that runs on a timer. Both under `priv/step.sh`: a session that ends with the BEAM. Its memory is limited by the user's systemd. MuonTrap 2.1.0 ends grandchildren only with cgroups, which a rootless container cannot make |
| **A container** | through the engine; its own health check, or a URL | HTTP | started again. **All its connections and what it held in memory are lost, and it needs seconds or minutes**; volumes survive | what its description lets it reach; its cell, a person | `driver/container.ex`. Missing: following its log |
| **Another BEAM node** | not ours to start; the connection is its health | the same call as here | **"crashed" and "cannot be reached" look the same**, so two may do one job | another machine that is trusted fully: a node may do anything on another | Nothing, on purpose (`RELEASE_DISTRIBUTION=none`). Only `placement.ex` would change |
| **A machine without the BEAM** | mostly by a person or its host's API; answers or not | SSH, or its container engine | its services start by its own systemd | another place; its owner | Nothing. Its engine's socket, forwarded by SSH, would do for containers |
| **Somebody else's HTTP endpoint** | **cannot be started or stopped by us**; a probe | HTTP, and it may limit us | we can only reconnect, wait or go elsewhere | theirs; we can stop only our own calls | `proxy.ex`: connects (`:72`), probes (`:141`), cuts and limits our calls (`:41`, `:110`), one call at a time |
| **A model on a GPU** | a container that loads for seconds to a minute; well when it is loaded | HTTP, an answer in pieces, for minutes | started again; **the prompts it had read are lost, so the next answer is slow** | the card is **something two cannot have at once**; whoever holds it, and a person before all | `lease.ex`, `door.ex`. Missing: measuring what is really in use |
| **A batch job** | starts once and ends; **ended is success, not a crash**; only its progress says that it is well | its arguments; its exit code and files | run again only if that does no harm | as a container; its owner | `Cascode.Source.Timer` gives the time. Missing: a container that is to end |
| **A person** | **neither**; free, busy or away | a question; **the answer takes hours, or never comes** | nothing to restart; the question must be on disk | nobody stops them; they may stop everything | Cascode's `ask:` waits for a yes; a person's hold on a resource is kept in a file (`lease.ex:100`). Missing: what happens when nobody answers |

So it holds for what is written in Elixir, for programs and containers, and for something that several must share; of HTTP services Morphogen sees
the state and acts only on its own calls. An earlier `actor-model` (Go on NATS) had the same aim; its container wrapper believed what it
had last done and never looked.

## Where a part runs, by how far it is trusted

| Trust | Where | What it can reach | Said as |
| --- | --- | --- | --- |
| Ours | a process on the BEAM | everything that Morphogen can, its memory too | `cells:`, `sessions:`, `children:` |
| Trusted | a program of this machine | the files and network of whoever runs Morphogen; not its memory or its variables' values, but as the same user it could look for them | `services:` with `program:`, `trust: :trusted` |
| Not trusted, which is what a service is unless said otherwise | a container | what its description lets it, and no description that takes the wall down is accepted | `services:` with `create:` |
| Somebody else's | elsewhere | nothing of ours but what a call hands over | `proxies:` |

```elixir
services: [
  {"embedder", %{intent: "turns text into numbers", kpis: %{}, trust: :trusted, memory: 2_000_000_000,
                 program: ["llama-server", "--port", "8085", "-m", "/models/embed.gguf"], url: "http://127.0.0.1:8085"}},
  {"search", %{intent: "searches the web", kpis: %{}, url: "http://127.0.0.1:8099", health: "/healthz",
               create: %{"Image" => "docker.io/searxng/searxng:2026.12.19", "HostConfig" => %{"Memory" => 1_000_000_000}}}}
]
```

**How it is asked** is apart from how it runs: a template (`Morphogen.Proxy.Template`) knows one protocol, its health check and how a request is
passed on. There are HTTP, OpenAI-compatible model servers, the OpenTelemetry collector, Postgres and plain TCP. The same ones serve what runs here
(`health:`, `Morphogen.Cell.Service.call/3`) and what runs elsewhere (`proxies:`).

## More than one machine

Not built; this is the way it is meant to go. Two things are kept apart:

- **Where something runs** is a driver (`Morphogen.Driver`): look, start, stop, last words. Programs and Podman's API are there, for the machine that Morphogen is on.
- **Where work goes** is a queue, for machines that come and go: the worker connects out, takes only the kinds of job that it knows, and a job whose worker is
  gone is handed out again. Postgres can hold it. Announcements, which may be lost, do not need one.

**Not one Erlang cluster over several machines.** A node may run anything on every node that it is connected to, a shell command too. The cookie only decides who gets in,
and TLS only protects the wire, so whoever takes the machine on the internet has the one at home. A driver narrows that to what a job may do, and a queue to the kinds of
job that the worker knows. Each machine has a Morphogen of its own.

**No part of this may need root**, so that who breaks out of a container is a user without rights and not the machine's owner. That decides more than the licence does
(read in their own docs, 2026-12-25; none was tried):

| | Without root | So |
| --- | --- | --- |
| Podman | yes, and it is how it runs here | one on each machine, under that machine's Morphogen, with the queue between them. **This comes first, and may be enough** |
| k3s | experimental, and not for more than one machine | a driver for somebody who has a cluster already; Morphogen then needs a namespace in it, not the cluster |
| Nomad | the agent that runs the work "must be run as root"; without, only in part | last, and its licence (BUSL-1.1) is not an open one |
| Docker | its daemon has root unless it is set up without | the driver for Podman speaks its API, so one without root should do; not tried. Not Swarm |

A scheduler's server is one more thing to break into: whoever has it can start work on every machine it has. Whoever has the queue can read the jobs that wait and
add false ones, but only of the kinds that a worker takes. So what is private does not go through a queue on somebody else's machine, unless it is encrypted.

**Who decides where work goes is a choice of the system, not of Morphogen**, as systems differ: one assistant at home, a team of agents, the machines of a firm, or agents
of several owners. In each, a machine's own Morphogen keeps the last word on what runs there.

| Strategy | Who decides | Fits | When it fails | Today |
| --- | --- | --- | --- | --- |
| Alone | the one Morphogen | one machine | nothing else is touched | built |
| Pull | each worker takes the next job that it has room for | a few machines that come and go | without the queue nothing is handed over; local work goes on | next, with a second machine |
| Hub | one Morphogen picks the worker, which may refuse | when the choice matters: which card, which cost, who may see it | nothing new is handed out until the hub is back | not built |
| Existing cluster | its scheduler | somebody who runs k3s already | as that cluster does | not built |
| Between owners | each owner; an agent asks another by a protocol such as A2A, and may be told no | agents of different people or firms | one owner's is only one that does not answer | not built |

What they share is small, and is all that a strategy has to agree on: a job has a kind, its input, who may see it and a time by which it is to be done; a worker says which
kinds it takes; a job is taken for a time, and is free again when that has passed.

## A share of the GPU

```elixir
config :morphogen,
  engine: "/run/user/1000/podman/podman.sock",
  door: [port: 4320],
  resources: [{"gpu", %{intent: "the card's memory", kpis: %{}, size: 7.5, unit: "GB", file: "/state/gpu.json"}}],
  services: [{"local-llm", %{intent: "the chat model", kpis: %{}, container: "substrate-local-llm-1", existing: true,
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
- **`:syn` 3.7.0**, with libcluster 3.6.1 to find nodes, behind `Placement`, only for nodes that may trust each other fully (Horde
  0.10.0 is a year old). Not FLAME 0.5.4: it starts machines for Elixir code, and our models are not Elixir.

## The order for the rest

1. **Use it in Substrate**, by configuration: the door before the four models, `engine.caddy` as a service, and "release the GPU" and
   "the GPU is mine" as rules in the assistant, which must not need the model that they stop.
2. **What is really free on the card**, read before a start. A game or a model started by hand is not in the sizes: it shows as a model
   that can't start, with its last words. `mine` with a `size` is how another program says what it takes.
3. **A container that is to end**: a batch job, started by a timer or a person, that takes its share of the GPU like the others.
4. **A person's silence**: a question with a time after which something is done, or somebody else asked.
5. **A second machine**, once there is one that is always on: the queue, with a Morphogen and a rootless Podman on each.
