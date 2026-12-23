# One release for all our Elixir programs?

Pete asked (2026-12-22) if our Elixir projects can be packaged as actors in a single binary instead of in containers. Tried and
measured the same day with Morphogen, Cascode, its pages and Graphboard.

**Yes, and it works. Build one release. Run it as two nodes: one for the graph, one for the assistant.** What is packaged together and
what runs together are two decisions, and the second is about trust, not about Elixir.

A **release** is a folder with our compiled programs and their own Erlang (28 MB). A **node** is one running release: one OS process with
thousands of actors in it. A **supervisor** is an actor that starts others again when they fail; Morphogen's reads one file for what to run.

## The file

This runs everything in one node. For two nodes, the same entries go into two files, and the same release is started twice.

```elixir
import Config
env = fn name -> fn -> System.fetch_env!(name) end end    # a function, so a crash report has no secret to print

config :morphogen,
  sessions: [
    {"assistant", %{intent: "answer Pete's messages", kpis: %{}},
     loop: fn -> [ledger_path: "assistant.jsonl", tiers: [{Cascode.Tier.System2, gateway: "http://127.0.0.1:8090/v1", model: "m"}]] end,
     now: [url: "http://127.0.0.1:8120", key: env.("GRAPH_KEY")]}
  ],
  children: [
    {Graphboard, url: env.("GRAPHBOARD_DATABASE_URL"), key: env.("GRAPHBOARD_OWNER_KEY"), port: 8120},
    {CascodeWeb, session: Morphogen.Placement.via("assistant"), port: 8092, password: env.("PAGE_PASSWORD")}
  ],
  proxies: [
    {"graph", Morphogen.Proxy.Templates.HTTP,
     %{intent: "what is known", kpis: %{}, role: :health_check, endpoint: %{url: "http://127.0.0.1:8120"}}},
    {"graph-db", Morphogen.Proxy.Templates.Postgres,
     %{intent: "what the graph is kept in", kpis: %{}, role: :health_check, endpoint: %{host: "127.0.0.1"}}}
  ]
```

## Measured

1,000 things in the graph, a stub for the model, this machine while busy, memory from `podman stats` at rest. Postgres is a container of its own
in every case (25 MB more).

| | Two images, as now | One release, one node | One release, two nodes |
| --- | --- | --- | --- |
| Images | 45.5 and 44.7 MB | 46.1 MB | 46.1 MB |
| Memory | 204 and 206 MB | 109 and 111 MB | 215 and 214 MB |
| Start until all answer (median of 5) | 1.5 s | 1.2 s | 1.6 s |

**One part fails.** Each was killed in turn in the one node. The conversation and its pages were back in 1 ms, the graph in 1 s, and nothing else
was started again. At first, killing the graph took down everything: OTP gives up on all that is under one supervisor when a child
fails a few times in a row. So each child now has a supervisor of its own and a wait (`Morphogen.Child`). With the database stopped for half a
minute the assistant went on without the graph, and had it back about a minute after the database.

**The node fails**, and all in it stops: when one actor eats all memory, or by a fault in Erlang or C code. A wrong line of Elixir does not do that.

**Calls inside the node** save 0.6 ms of about 3 ms. The picture of now for a message took 106 ms over HTTP and 108 ms inside, since
one database query takes 100 of them. That query can take 4 ms (row security keeps it from its index), so that is what to mend.

**The live map** shows all of Graphboard's processes and whether it is `up`, but not whether it answers, nor its database. The two proxies in the file add that.

## Trust

Inside a node there are no walls: any code can read any actor's memory and call any function. A few lines took the database password
out of a running actor, and read the graph as another person with no key. Keeping secrets out of reports, which we do, guards against
accidents, not against code. Nodes joined by Erlang's own network have no wall between them either; ours have it off, and talk over HTTP with keys.

The assistant's node reads strangers' web pages and runs tools that a model chooses. Those tools are ours and a fixed list, so no model's code
runs there; but one mistake in one tool, or one plug-in, would then have the database's superuser and the owner's key. A second node costs 105 MB and 0.6 ms a call.

| In the release | Node |
| --- | --- |
| Morphogen's supervision, watching and proxies | in both |
| Graphboard: store, API, page | the graph's, the only one with the database's login and the owner's key |
| Cascode's sessions and their pages | the assistant's, with a key of its own that sees only its boards |

| Outside, watched by Morphogen | Why |
| --- | --- |
| The coding harness, and anything that runs code a model wrote | It must not reach our files, keys or network. A container is the wall |
| Models (llama.cpp) | C++ and the GPU; a crash or a full memory must stay there |
| Postgres | Not Elixir, and it holds what must last; it is upgraded at its own pace |
| Plug-ins and tools from others | Their code is not ours to trust. An OS process or container, over MCP or HTTP |

An OS process of the same user is a weaker wall than a container: it can usually read that user's files and other processes' environment.

## Upgrades

- One release has one version of everything. Graphboard and Cascode's pages both pin Phoenix exactly, so they must move together, or the release does not build.
- Any change means a new release and a restart of its node: about 3 s. The conversation returns from its ledger, sign-ins to the graph from Postgres; an
  answer that was being written is lost. With two nodes, a change to the graph leaves the conversation alone.
- Changing code while it runs is real in Erlang, but Elixir's releases do not support it out of the box and their docs call it very
  complicated in practice: every actor's old state must be turned into the new. To save 3 s it is not worth it.

## One file

A release can be packed in one file that unpacks itself into a cache and starts from there.

- **Burrito**, the known tool, was archived in November 2026, so it was not tried. Its fork **burrito_ng** 1.0.0 (one release, one
  maintainer) gave 16 MB and a first start of 1.9 s, but the server stopped by itself after half a second until it was given `--no-halt`.
- **12 lines of shell in front of a `tar.xz`** gave 7 MB, a first start of 1.1 s and then 0.7 s. It needs the C libraries of the Linux it was built on.

**Not worth it for us:** Postgres and the models are still separate, and an image already is one thing to ship. The shell version is enough
if somebody without containers ever needs it.

## What it takes

1. Graphboard as a child: done, on its branch `one-work`.
2. When that is merged, in `system/mix.exs`: `{:graphboard, git: "https://github.com/OpenReplicant/Graphboard.git", ref: "THE COMMIT"}`, and
   `mix deps.get`, which adds `postgrex`, `db_connection` and `decimal`. Morphogen then has two dependencies.
3. In Substrate: one image, two services with a file each.

`Morphogen.Now.Graphboard`, the call inside the node, is needed only if both ever share one.
