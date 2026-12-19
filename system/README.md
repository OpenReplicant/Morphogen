# Morphogen's system layer (Elixir)

Running a system on the BEAM, one actor per component: the cell behaviour, one placement function with `:via`
names (a local Registry and DynamicSupervisor now, `:syn` or Horde later with no change to cell code), proxy actors
with templates for components off the BEAM (observer, health check and gateway roles; a proxy's restart reconnects
and never restarts the remote), a cell that decides through a Cascode loop, the live map read from the supervision
tree, and the watching: OpenTelemetry traces and the cells' own reports come in through Observe, an evaluator for each
KPI pattern says when its KPI is breached, and the breach goes to a Cascode loop cell for a plan. The plan is reported,
not carried out.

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
