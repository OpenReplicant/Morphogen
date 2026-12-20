# Morphogen's system layer (Elixir)

Running a system on the BEAM, one actor per component: the cell behaviour, one placement function with `:via`
names (a local Registry and DynamicSupervisor now, `:syn` or Horde later with no change to cell code), proxy actors
with templates for components off the BEAM (observer, health check and gateway roles; a proxy's restart reconnects
and never restarts the remote), a cell that decides through a Cascode loop, the live map read from the supervision
tree, and the watching: OpenTelemetry traces and the cells' own reports come in through Observe, an evaluator for each
KPI pattern says when its KPI is breached (in the log too), and the breach goes to a Cascode loop cell for a plan. The plan is reported,
not carried out.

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

## Messages from a person

With `messages:` configured, a person's messages come in over HTTP (`Morphogen.Messages.Endpoint`, a bearer token on
every request but `GET /health`). One loop cell says which class of task a message is, another does it under that
class's recipe (`Morphogen.Messages`), and that cell's ledger gets an outcome with the class, recipe, cost, time and
result. The person's corrections of the class are taught to the first cell. Without `triage:` there is no first cell, and
every message has the default class.

- `POST /messages` `{"text": "...", "earlier": [{"text": "...", "reply": "...", "message": 7}]}`; `message` is the number that came
  with the reply, if there is one
- `POST /corrections` `{"triage": 4, "class": "coding"}`
- `POST /results` `{"message": 7, "good": true, "note": "..."}`
- `POST /interrupt` `{}` stops the message being worked on
- `POST /events` `{"after": n}` waits for what the cells do next: the tiers, model calls and tools, as they happen
- `POST /answers` `{"asked": n, "yes": true}` lets a waiting call go ahead, or not

The last two need the cells on the feed, by their hooks, which also name the tools that wait for a person
(`Morphogen.Messages.Feed`).

A cell killed in the middle of a message comes back with what it was taught, but the message it was on gets no outcome
and its caller an error; the System 2 run it had started stops at its next step.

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

It started as part of build step 2 in Cascode (Substrate `docs/replan-2026-12-18.md`) and moved here on 2026-12-19,
when Pete scoped Cascode to the cascading agent loop. Cascode is its one dependency, pinned by commit in `mix.exs`.

```sh
cd system && mix deps.get && mix test     # the tests are offline; Elixir 1.18 / OTP 27
```
