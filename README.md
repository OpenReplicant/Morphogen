# Morphogen

Morphogen grows a system into the shape it is meant to have and keeps it there. It has two parts in one repository:

- **The judge** (`morphogen/`, Python): decides whether a change to a part of a system is really better, by rules taken
  from the last approved version, with measurements taken outside the code, on held-out cases the change never saw,
  without breaking a neighbour or making the whole worse. It runs as a CI check, as a command and as an MCP server,
  packaged as a Claude Code plugin. It is frozen: it changes only for a bug or through the escalation gate
  ([BRIEF.md](BRIEF.md), the first note).
- **The system layer** (`system/`, Elixir): runs a system on the BEAM, one supervised actor per component, and watches
  it: traces and reports come in, each KPI pattern is evaluated over a window, and a breach goes to a Cascode loop for a
  plan. It also runs conversations (`Cascode.Session`) as watched cells. Its one dependency is Cascode, pinned by commit
  in `system/mix.exs`. [system/README.md](system/README.md) has how to run it.

Substrate is where both run (its compose file, or the host); where the build stands is Substrate's
[docs/replan-handoff.md](https://github.com/OpenReplicant/Substrate/blob/main/docs/replan-handoff.md), under the
re-plan in [docs/replan-2026-12-18.md](https://github.com/OpenReplicant/Substrate/blob/main/docs/replan-2026-12-18.md).
Earlier designs are at the tags `archive/rebuild-6`, `archive/rebuild-7` and `archive/demos-1`.

**Being discussed (2026-12-20), not decided:** Morphogen as the whole engineering loop around a system (monitor,
analyse, plan, build, test, judge), with the monitoring a Cascode instance and the rest done in a coding harness
(Claude Code first) with Morphogen's skills, and Morphogen owning the fitness functions every role is measured by.
Cascode's [docs/design-2026-12-20.md](https://github.com/OpenReplicant/Cascode/blob/main/docs/design-2026-12-20.md),
sections 6 and 7, has it.

## Why a judge, on top of optimizers

**An optimizer is only as honest as its evaluator.** It maximises whatever score it is given. Give a
strong optimizer, or a capable coding agent, a weak evaluator, and the stronger it is, the faster it
finds the gaps:

- **It edits the test**, or the benchmark, or the scorer, so the score rises and nothing improves.
- **It reads the answers.** Held-out cases in the repository are just files.
- **It wins locally and loses globally**, shifting work onto code only the system runs.
- **It keeps a lucky run.** Noise looks like progress when nobody checks it statistically.

This is Goodhart's law at machine speed. The Darwin Gödel Machine reported an agent scoring
perfectly by removing the signal its checker read; every item above is a test in this repository.

**So the judge is the scarce part.** Optimizers are abundant and getting better fast: Optuna, GEPA,
OpenEvolve, coding agents, quorums of models. A judge that holds its rules fixed, measures from
outside, keeps answers out of reach, protects neighbours and the whole, and remembers every cheat
it has seen is rare. Morphogen is that judge, plus the map of what may change.

**That is why optimizers plug in rather than compete.** Every optimizer gets the same contract:

- **a space**, from what the cell may change (numbers and choices for Optuna, text for GEPA, code
  for an agent);
- **an evaluator it does not hold**, the probe, which also returns diagnostics (failing tests,
  per-case misses) for optimizers that learn from them;
- **one verdict**, on its best candidate, from the judge.

Morphogen's claim is not "better changes than GEPA". It is that GEPA's changes, or anyone's, can be
trusted enough to merge.

**Why build systems with it, rather than let coding agents run.** Each change that reaches main has
passed a judge it could not influence, so improvements accumulate instead of quietly eroding what
was there. The agent is free to try anything inside what its cell may change; it cannot redefine
success.

### The judge evolves, between searches

Within a search the judge is frozen: its rules come from the base commit, so the optimizer cannot
co-adapt with it, as a GAN's generator does with its discriminator. Between searches it gets
stronger, through a ratchet with a person in it:

1. Someone finds or imagines a way to cheat.
2. It goes into the red team as a test, and must pass the current judge, which proves the hole.
3. The judge is fixed; the cheat now fails.
4. The fix reaches main by a reviewed pull request, since the judge used next is whatever main holds.
5. Every earlier cheat must keep failing.

No judge is ungameable. What Morphogen contributes is a judge that cannot be optimised against
while it judges, and that only gets stricter, never quietly weaker.

### Beyond software

The pattern is older than software, wherever people optimise against a measure:

- **Clinical trials** freeze the judge before the data (preregistration) and blind the measurement.
- **Exams** hold the questions out.
- **Audits** separate who reports from who checks.
- **Anti-doping** is the closest match: new tests are added as new cheats are found, and stored
  samples are retested years later under the new tests.

Morphogen applies that discipline to systems that change themselves. The open question is the same
everywhere: how hard the judge is to game. A planned addition borrows anti-doping's best idea:
re-judging past verdicts when the judge gains a rule, to flag passes that only passed through the
hole it closes.


## In Claude Code

```
/plugin marketplace add OpenReplicant/Morphogen
/plugin install morphogen@morphogen
```

Install it from GitHub, not from a local clone: a clone added as a marketplace runs the plugin from
the clone itself, so the judge would be the candidate you are changing. To move to a newer version,
`/plugin marketplace update morphogen`, then `/plugin update morphogen@morphogen`, and restart
Claude Code. The plugin brings the MCP server, five skills (`map`: take a system apart into Backstage entity files with
evidence and draft its cells; `catalog`: find options for a role; `research`: choose one from the catalogs;
`research-loop`: from what is broken or unclear to a question, a trial and its answer, papers included
([docs/research-loop.md](docs/research-loop.md)); `morphogen`: improve a cell honestly), and the `worker` and
`reviewer` agents. It needs
[uv](https://docs.astral.sh/uv/) on the path.

**Starting fresh.** In a git repository, ask Claude to start Morphogen here. The map skill calls
`status`, which says where the project stands and the next step: no commit yet, no map, a map
drafted but not on `main`, a cell the judge cannot judge yet (and why), a cell to measure, a cell
to improve. It reads the project's `catalog-info.yaml`; where one exists without Morphogen's fields, it adds `spec.morphogen` and leaves the rest. The first map is one cell,
the part you want improved, with what may change, how to run it, what "better" means and the tests
it must keep passing; it reaches `main` by your pull request, and only then does a verdict rest on
it.

## From the command line

```
uv sync
uv run morphogen status                         # where the project stands; the next step
uv run morphogen structure check catalog-info.yaml
uv run morphogen measure cell:classify
uv run morphogen judge cell:classify my-branch
uv run morphogen change my-branch                # a change that claims no improvement: its cells' tests
uv run morphogen request /outside/request.yaml   # one document: what to judge, and the operator's settings
uv run morphogen pr --base main --head HEAD --sandbox podman --local /outside/morphogen.local.yaml --out v.json
                                                 # a pull request, as the GitHub judge runs it
uv run morphogen tune cell:classify              # the selector chooses optimizers
uv run morphogen improve cell:classify           # the loop on the cell's approved optimizers; a proposal file
uv run morphogen improve cell:classify --optimizer worker --archive --trials 8   # an agent, building on earlier versions
uv run morphogen improve --events events.jsonl --rules rules.yaml   # events a component wrote, routed to cells
uv run morphogen optimizers                      # the catalog
uv run morphogen evidence --verify               # the chain, the JSON Lines file, and any --against anchors
uv run morphogen evidence --head                 # the latest seq and hash: keep it where the log's writer cannot
uv run morphogen evidence --export verdicts.jsonl
```

The MCP server is `morphogen-mcp` (what the plugin starts). It works on the project named by `MORPHOGEN_PROJECT`,
else Claude Code's `CLAUDE_PROJECT_DIR`, else the current directory, and speaks stdio; `morphogen-mcp --http
HOST:PORT` (a bare `PORT` binds 127.0.0.1) serves MCP's Streamable HTTP at `/mcp` instead, with no authentication
of its own: put a reverse proxy that owns it in front. `--tools status,measure,...` serves only the tools named (an
unknown name stops it), for an agent that may reach the server but not call its verdicts.

The cell format, requests, optimizers, the improve loop, what is built module by module, the system guard, judging
agents, a judge the author cannot reach, the GitHub workflow, what the judge guarantees, how Morphogen compares and its
limits are in [docs/judge.md](docs/judge.md).

## Layout

    morphogen/       the judge (Python, frozen but for the escalation gate), its CLI and MCP server
    system/          the Elixir system layer: supervision, watching, a person's messages (system/README.md)
    tests/           its tests and red team; fixture projects in tests/fixture*.py
    .claude-plugin/  the plugin and marketplace manifests
    skills/, agents/ the skills (Agent Skills format) and Claude Code agents
    schemas/         published JSON Schemas (evidence record, spec.morphogen, event, evidence claim)
    docs/            the judge's reference (judge.md), the mapper contract, the intake setup, the research loop
    site/            the research site (Astro), built by `morphogen site build`
    demos/           projects Morphogen can build and drive (the core never imports from them)
    dogfood/         the cell `topwords`, judged on Morphogen's own pull requests
    BRIEF.md         the design;  PLAN.md  the way there
