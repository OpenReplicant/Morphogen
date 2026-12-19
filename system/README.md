# Morphogen's system layer (Elixir)

Running a system on the BEAM, one actor per component: the cell behaviour, one placement function with `:via`
names (a local Registry and DynamicSupervisor now, `:syn` or Horde later with no change to cell code), proxy actors
with templates for components off the BEAM (observer, health check and gateway roles; a proxy's restart reconnects
and never restarts the remote), a cell that decides through a Cascode loop, the live map read from the supervision
tree, and Observe and Match as the intake for what cells report.

It started as part of build step 2 in Cascode (Substrate `docs/replan-2026-12-18.md`) and moved here on 2026-12-19,
when Pete scoped Cascode to the cascading agent loop. Cascode is its one dependency, pinned by commit in `mix.exs`.

```sh
cd system && mix deps.get && mix test     # the tests are offline; Elixir 1.18 / OTP 27
```
