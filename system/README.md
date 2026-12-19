# Morphogen's system layer (Elixir)

Running a system on the BEAM, one actor per component: the cell behaviour, one placement function with `:via`
names (a local Registry and DynamicSupervisor now, `:syn` or Horde later with no change to cell code), proxy actors
with templates for components off the BEAM (observer, health check and gateway roles; a proxy's restart reconnects
and never restarts the remote), and Observe and Match as the intake for what cells report.

It started as part of build step 2 in Cascode (Substrate `docs/replan-2026-12-18.md`) and moved here on 2026-12-19,
when Pete scoped Cascode to the cascading agent loop. It does not depend on Cascode yet.

```sh
cd system && mix test     # offline, no dependencies; Elixir 1.14 / OTP 25 or later
```
