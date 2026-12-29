# Morphogen's system layer (Elixir)

Running a system on the BEAM, one actor per component: the cell behaviour, one placement function with `:via`
names (a local Registry and DynamicSupervisor now, `:syn` or Horde later with no change to cell code), proxy actors
with templates for components off the BEAM (observer, health check and gateway roles; a proxy's restart reconnects
and never restarts the remote), a cell that decides through a Cascode loop, the live map read from the supervision
tree, and the watching: OpenTelemetry traces and the cells' own reports come in through Observe, an evaluator for each
KPI pattern says when its KPI is breached (in the log too), and the breach goes to a Cascode loop cell for a plan. The plan is reported,
not carried out. Where a folder is named for it, the breach is also written there as a work item for a coding agent or a person, and
`morphogen maintain` can be run on a timer to turn it into a pull request.

## Running a system

A system is a configuration file. `MORPHOGEN_CONFIG` names an Elixir config file, read as the application starts, with
the `cells` and `proxies` to run (`Morphogen.Application` has the format). A release needs nothing else on the machine,
not even Erlang, so long as it runs on the Linux it was built on:

```sh
mix deps.get && MIX_ENV=prod mix release --path DIR
MORPHOGEN_CONFIG=system.exs RELEASE_DISTRIBUTION=none DIR/bin/morphogen start
```

`RELEASE_DISTRIBUTION=none` keeps Erlang from opening a port for other nodes. Substrate's
`deploy/assistant/assistant.exs` is one such file.

## A conversation

`sessions:` are conversations with a person, each a `Cascode.Session` run as a cell (`Morphogen.Cell.Session`): watched,
on the live map, and restarted where it was. What shows one to the person is not Morphogen's: `children:` takes the child
specs of anything else that is to run beside the cells, such as Cascode's web pages, which are in the release and reach a
session by its name:

```elixir
config :morphogen,
  sessions: [{"assistant", %{intent: "...", kpis: %{}}, loop: fn -> [ledger_path: "...", tiers: [...]] end}],
  children: [{CascodeWeb, session: Morphogen.Placement.via("assistant"), port: 8092, password: fn -> ... end}]
```

A child that keeps failing does not take the rest with it: it has a supervisor of its own and is started again after a
wait (`Morphogen.Child`). The first start is not forgiven: a child that cannot start with the system stops it, with the reason.

What a child needs and Morphogen does not run is a proxy, so that the live map shows it. A Postgres server needs no login for that:

```elixir
proxies: [{"graph-db", Morphogen.Proxy.Templates.Postgres,
           %{intent: "what the graph is kept in", kpis: %{}, role: :health_check, endpoint: %{host: "graph-db"}}}]
```

What belongs in one release, and in one node, is in [docs/one-release.md](../docs/one-release.md).

## Programs, containers, and the GPU by turns

`services:` are run as cells: started, watched, and started again when they end. One is a container, or a program of this machine if you say that it is trusted;
its health is asked over HTTP, or as its protocol wants. Those that need a share of a
`resources:` entry, such as the memory of a GPU, run only while somebody uses them, and wait or make room for each other. Programs ask over HTTP
(`door:`), and a person can have the resource released, or take it until they say so. [docs/actors.md](docs/actors.md) has examples, which
part runs where by how far it is trusted, what the container engine's socket gives away, and the way to more than one machine; `Morphogen.Cell.Service`,
`Morphogen.Driver`, `Morphogen.Lease` and
`Morphogen.Door` have the rules.

## A map that is the configuration

`flows:` names files that say which blocks run and how they are wired; what runs follows the file (`Morphogen.Flow`, which has the format). The first use: a change in a graph goes to a
board, a rule on it tells when something becomes so, and a model is asked about that.

```elixir
config :morphogen, flows: ["/state/flows/late-invoices.json"]
```

Change the file, or on the page Live map a setting that the file gives `options` for. A board takes other rules without losing what it holds. Another model starts that block alone again, and
what it had not answered it answers then. What cannot start leaves what ran, and the map shows both and why. Morphogen starts, wires and watches the blocks; the events go from one to
the next without it (`Cascode.Session`, `Cascode.Board`, `Cascode.Source.Graph`).

**A sense** is a block that tells one thing apart: a board tells it of something, and it writes a label back there, with how sure it is, for another rule to want. Rules are tried first,
then a model if it has one. A wire from a board may carry only some types of events, so each block hears what it is for:

```json
{"name": "context", "kind": "board", "to": [{"block": "mood", "types": ["message.new"]}, {"block": "advice", "types": ["message.angry"]}],
 "settings": {"rules": {
   "new": {"where": [{"as": "message", "type": "Message"}], "give": {"type": "message.new", "data": {"text": "{message.text}"}}},
   "angry": {"where": [{"as": "message", "type": "Message"}, {"as": "mood", "of": "message", "link": "mood", "when": {"field": "name", "eq": "angry"}}],
             "give": {"type": "message.angry", "data": {"text": "{message.text}"}}}}}},
{"name": "mood", "kind": "sense", "to": ["context"],
 "settings": {"labels": {"angry": "complains, or threatens to leave", "calm": "anything else"}, "ledger": "/state/mood.jsonl",
   "rules": [{"when": {"field": "data.text", "matches": "(?i)lawyer"}, "action": "angry", "confidence": 0.9}],
   "gateway": "http://gateway:8080/v1", "key_env": "GATEWAY_KEY", "model": "local-llm/small", "local": ["local-llm"]}}
```

The page shows how often each level told it and how often it was right, as far as somebody said so (`Cascode.Sense.correct/3`).

**A block that ends** is started again within a second, and when it keeps ending, later each time, up to a minute. It does not count against the restarts of the other cells.

Not yet: correcting a sense, and adding or connecting blocks, on the page, and blocks that are programs or containers. A board that is started again begins empty.

## Watching

To watch something, name a KPI file (`Morphogen.Kpi` has the format, `test/fixtures/kpis.json` an example) and a port:

```elixir
config :morphogen, kpi_file: "kpis.json", otlp: [port: 4318]
```

The receiver (`Morphogen.Otlp.Receiver`) reads OTLP's JSON encoding of traces, so it needs an OpenTelemetry Collector
in front with `encoding: json` on its `otlp_http` exporter. This was run with Bifrost v2.3.2 and the Collector 0.167.0:

```yaml
receivers: {otlp: {protocols: {http: {endpoint: 127.0.0.1:4317}}}}   # components send here; the receiver has 4318
exporters:
  otlp_http/morphogen: {traces_endpoint: http://127.0.0.1:4318/v1/traces, encoding: json}
service:
  pipelines: {traces: {receivers: [otlp], exporters: [otlp_http/morphogen]}}
```

A pattern about requests should select `span_kind` `server`: Bifrost sends about 20 more spans for each request, for its
plugins' steps, and those are `ok` even when the request failed, so a share of errors over all of them hides an outage.

The time to an answer needs no traces: a conversation reports each one. This pattern is breached when the 95th
percentile (`p50` for the median) of an hour's answers is over 20 seconds, for a minute:

```json
{"patterns": [{
  "name": "slow-answers", "about": "assistant",
  "select": {"all": [{"field": "kind", "eq": "cell.request"}, {"field": "cell", "eq": "assistant"},
                     {"field": "answered", "eq": true}]},
  "aggregate": {"op": "p95", "field": "duration_us"},
  "window_s": 3600, "threshold": {"gt": 20000000}, "hold_s": 60}]}
```

`Morphogen.Cell.Session` says what that time leaves out: above all, the wait for a turn. One slow answer is enough to
breach a p95 of fewer than 20.

## A breach as a piece of work

Name a folder, and a KPI that stays in breach for its `hold_s` is written there as a work item, a JSON file for a
coding agent or a person to pick up (`Morphogen.Kpi.WorkItem` has the format):

```elixir
config :morphogen, work_dir: "/path/to/work"
```

It holds the KPI (its window and threshold), what was observed and since when, what the cell named by the pattern's
`about` is for (its intent and KPIs), and where the evidence is: the time, the KPI file and the cell's ledger. It holds
no message. Paths are as Morphogen sees them, so in a container they are the container's.

- A KPI has one file, `NAME.json` (a long name is cut, with a hash after it), so one item, however often it is breached; the file counts the breaches.
- When the KPI recovers, the same file says so: `status` is `recovered`, or `no events` when its window has emptied and
  there is nothing to judge, which is not a recovery.
- The item is open while its file is there. Whoever has done the work moves the file out of the folder, or deletes it;
  the next breach writes a new one.
- A write that fails is in the log (`kpi.unfiled`) and tried again every 30 seconds, as is a disk that
  does not answer reported; the watching goes on, and the file is right once the disk works again.

Nothing acts on an item by itself, unless you say so in the next setting.

## From a piece of work to a pull request

`morphogen maintain`, of the kit in this repository, turns work items into pull requests. With `maintain:` it is run here, on a timer
(`Morphogen.Maintain`); without it, not at all:

```elixir
config :morphogen, work_dir: "/state/work", maintain: [root: "/system", every_min: 30, env: ["GH_TOKEN"]]
```

| Setting | Default | |
| --- | --- | --- |
| `root:` | | the checkout of the system that is maintained |
| `every_min:` | 30 | from the end of a step to the next |
| `limit_min:` | 360 | a step that takes longer is ended, with all that it started. Set it above your longest trial: one that is cut off starts anew |
| `env:` | `[]` | variables that it gets, beside `PATH`, `HOME`, `LANG`, `TZ`, `TMPDIR` and `MORPHOGEN_LOCAL`. It gets no others |
| `command:` | `["morphogen", "maintain"]` | the program, if it is somewhere else |

What it says is in the log, and it is the cell `maintain` on the live map. A step that fails is tried again at the next turn. Each is an event
that a KPI can select, here for three that did not go well in four hours:

```json
{"patterns": [{
  "name": "maintain-fails", "about": "maintain",
  "select": {"all": [{"field": "kind", "eq": "maintain.step"}, {"not": {"field": "status", "eq": "done"}}]},
  "aggregate": {"op": "count"}, "window_s": 14400, "threshold": {"gt": 2}, "hold_s": 1}]}
```

When Morphogen ends, however it ends, the program and its children do, too. It merges nothing. [docs/run.md](../docs/run.md) has the whole, in one container
or on the host.

## The lab

With `page:`, web pages show the system and what `maintain` does with it (`Morphogen.Page`). They only show, except that with `edit: true` the live map changes a flow.

| Page | Shows |
| --- | --- |
| Bench | the question in trial now and how far it is, what waits for your yes, what was found last |
| Questions | each question: why it was asked, what was proposed and with what chance, the trial, what came out the first and second time, and whether it helped in use |
| Changes | what each change that held, or was offered, gained in its trials |
| Predictions | how good the chances given beforehand were |
| Papers | what was read, what each claim would be worth to the system's goals, what is to be tried and what came of it |
| Map | the parts of the system and what uses what, in order, as a web or in rings. Each box says how many settings and options it has; choose one to see them, with its goals and questions, and what stops with it. Drawn by `CascodeWeb.Map`, with G6 |
| Live map | the flows that run here ([below](#a-map-that-is-the-configuration)), lit as events go through them. Choose a block to see how it is set, and to change what its file lets you |
| Running | what runs in this process now and what it watches: cells, programs, containers, shared resources, the health of what runs elsewhere, the measures, and what changed lately (`Morphogen.LiveMap`) |
| Settings | everything that may be changed, how far, and what it is now |
| Options | for each part and role that has options: what could fill it, its ranges, where each option stands and the evidence with links ([docs/options.md](../docs/options.md)) |

The pages follow the light or dark setting of your browser, and look for new files every five seconds.

```elixir
config :morphogen, page: [port: 4322, dir: "/state/maintain"]
```

| Setting | Default | |
| --- | --- | --- |
| `port:` | | where it listens |
| `dir:` | | `maintain`'s folder (`dir` in morphogen.local.yaml). Only read: mount it read-only if `maintain` runs elsewhere. Mount the folder, not the file, which is replaced |
| `bind:` | `{127, 0, 0, 1}` | the address. Any but this machine needs a password |
| `edit:` | `false` | `true` lets whoever sees the page change the settings of a flow that have options |
| `links:` | none | other pages of the system for the menu: `[{"Graph", "http://127.0.0.1:8120/"}]` |
| `password:` | none | at least 12 bytes, or a function that returns it; HTTP's Basic scheme, any name. Without one, only requests for `127.0.0.1` or `localhost` are answered |

```elixir
config :morphogen,
  page: [port: 4322, bind: {0, 0, 0, 0}, dir: "/state/maintain", password: fn -> System.fetch_env!("PAGE_PASSWORD") end]
```

It reads three files in that folder. `status.json`, which `maintain` replaces as a whole after each step and whenever it pushes. So the lab
needs no git, Python or YAML where it runs, and is as old as the last step. Its form: `{"version": 1, "written": TIME, "said": "the last
step's words", "questions": [...], "scores": {...}}`. A question has `name` and, as in its file, `question`, `asked`, `of`, `answers`,
`trial`, `registered`, `result` and `live`; and `again_of` (the second try of that one), `started` (its trial elsewhere), `pr`, `merged`,
`closed`, `live_pr` and `live_pr_open`. `scores` is what `morphogen.questions scores` prints, over the first tries.

Not seen there: a pull request that was merged or closed since the last step, and a breach for which no question is written yet.

The other is `map.json`: the system's map as `origin/BASE` of its clone has it.
It is rewritten only when something besides `written` changed. The form:

```json
{"version": 1, "written": TIME, "commit": SHA, "system": {"name", "title", "about"},
 "parts": [{"id": "component:default/x", "name", "title", "kind": "System|Component|API|Resource", "type", "about", "parent": ID, "lifecycle", "owner",
            "goals": [{"says", "target"}],
            "may_change": [{"name", "file", "key", "value", "range": [LOW, HIGH], "choices": [...], "why"}],
            "trial": true,
            "options": [{"name", "about", "url", "licence", "version", "date", "stands": "found|in trial|adopted|turned down",
                         "evidence": [{"says", "url"}]}],
            "security": [{"kind": "rule-of-two|rule-of-two-unknown", "says", "evidence": [TEXT]}]}],
 "links": [{"from": ID, "to": ID, "kind": "uses|needs", "through": API_ID}],
 "roles": [{"id", "name", "about", "options": [...]}]}
```

- What an entity does not say is `null`, or `[]`; `system` is `null` when the map has no System. Options (`lifecycle: candidate`) and roles
  (`type: role`) are not parts. A Domain or AIResource is a part too, with that as its `kind`.
- `goals` are the entity's `spec.morphogen.goal` (`target` as "at most 60") and `better` (no target).
- `may_change`: a whole file has only `file`. A setting has its value now, `null` when it cannot be read or its name could be a secret's (key,
  token, password, secret, credential, a `.env` file). `why` is the comment above its entry in the catalog.
- `trial`: there is `questions/trials/PART.yaml`, or the judge's `run`.
- `links`: `uses` is a `consumesApis`, to each part that provides the API (`through` it), or to the API itself when none does (`through` null);
  `needs` is a `dependsOn`. That a part provides an API which nothing consumes is not in it.
- `options` are computed as `morphogen options` does ([docs/options.md](../docs/options.md)); roles are told beside the parts.
- `security` is what `morphogen security` finds by the Rule of Two ([docs/security.md](../docs/security.md)); flaws that scanners found are not in it.
- At most 500 parts, 2000 links, 500 options (100 for a part) and 100 entries of `may_change` for a part; long words are cut.
- When the map cannot be read, the file is `{"version": 1, "written": TIME, "error": WHY}`, and `maintain` goes on.

The third is `research/research/hopper.json`, with `research:` on: the papers, claims and tests ([docs/research-loop.md](../docs/research-loop.md)), which the
page Papers shows, what is worth most, is likeliest and takes least first.

## Where it came from, and its tests

It started as part of build step 2 in Cascode (Substrate `docs/replan-2026-12-18.md`) and moved here on 2026-12-19,
when Cascode was scoped to the cascading agent loop. Cascode is its one dependency, with its pages (`cascode_web`, which brings
Phoenix), pinned by one commit in `mix.exs`.

```sh
cd system && mix deps.get && mix test     # the tests are offline; Elixir 1.18 / OTP 27
ENGINE_SOCKET=$XDG_RUNTIME_DIR/podman/podman.sock mix test --only podman     # two containers by turns, in Podman
```
