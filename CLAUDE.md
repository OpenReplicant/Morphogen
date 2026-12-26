# Morphogen (rebuild 7)

Read BRIEF.md first; it is the design. Older lines are in git's history and at the tags `archive/rebuild-6` (with
docs/restart/LESSONS.md), `archive/rebuild-7` and `archive/demos-1` (the two demos removed on 2026-12-19).

## Layout
- `system/`: the Elixir system layer (see Current direction).
- `morphogen/`: the judge, its CLI and MCP server. `claude.py` (the command line of every start of Claude Code; tests/test_claude.py writes each out), `structure.py` (cells, interfaces, parameters; checks, scopes,
  boundaries, intended against observed), `render.py` (Mermaid), `judge.py` and `runner.py` (the
  judge), `serve.py` (the env values, services and model gateway a run is given; the meter), `errors.py`, `evidence.py`, `optimize.py` (the optimizer catalog, the selector and `tune`), `improve.py` (`morphogen improve`: the loop on a cell's approved optimizers, a proposal file; the worker's versions, kept and built on with `--archive`), `events.py` (event.v1 lines in, the router role, diagnoses out), `observers.py` (`command`,
  `otel`), `project.py` (the cell format: `spec.morphogen` on the catalog's entities, default deny),
  `backstage.py` (the catalog: `catalog-info.yaml` and its Location targets, read into cells, interfaces and settings),
  `status.py` (where a project stands and the next step),
  `documents.py` (the project's settings, from the System's `spec.morphogen`, and the target spec a cell compiles to), `request.py` (one document in, one verdict out), `pullrequest.py` (`morphogen pr`: a pull request as the GitHub judge, `.github/workflows/judge.yml`, hands it to the judge as a request), `intake.py` (the judge held by another user: a candidate arrives as a git bundle), `research.py` (the research loop's deterministic half: arXiv watch, paper text, quote checks, claim files, steering, the queue; never imported by the judge), `hopper.py` (`morphogen research day`: papers read and tests written without a person, by a model without tools; never used by the judge), `questions.py` (the research loop's questions: asked from a breach or by hand, ranked, their trial fixed before it runs, answered, the predictions scored; never used by the judge), `distill.py` (`morphogen distill`: one decision of a skill handed to something cheaper, step by step; its trial is a question; never used by the judge), `quotes.py` (whether the words a map or a claim quotes are in the source it cites; never used by the judge), `security.py` (`morphogen security`: the Rule of Two from the map, and flaws from scanners' SARIF files; runs no scanner, never used by the judge), `site.py` (`morphogen site init` and `build`: the research site for any system), `cli.py`, `mcp_server.py`.
- `.claude-plugin/`, `skills/`, `agents/`: the Claude Code plugin around the MCP server. Skills (the kit):
  `morphogen` (improve a cell), `map` (take a system apart into Backstage entity files and draft cells),
  `catalog` and `research` (options for a role, as `lifecycle: candidate` Components), `research-loop` (one session of
  the research agent: from what is broken to a question, a trial and its answer, with papers as one source, docs/research-loop.md),
  `distill` (a doorway to `morphogen distill`, which leads through handing one decision of a skill to something cheaper, docs/distill.md). `schemas/morphogen-spec.v1.json`
  is the schema of the `spec.morphogen` fields the code loads (a test keeps them equal).
- `tests/`: the core's tests and red team; fixture projects in `tests/fixture*.py`, the timed
  sample's files in `tests/fixtures`.
- `demos/`: projects Morphogen can build and drive. The core never imports from them.
- `site/`: the research site, static HTML built with Astro (`site/src/`) from the evidence claims, the map and the
  options named in a config file (`site/README.md`): `site/config.toml` for the demo, anyone's own through
  `morphogen site build`. `.github/workflows/site.yml` deploys the demo to Pages when started by hand.

## Rules
- Look it up before relying on it: read a tool's or library's current docs before designing
  around it, and say what you could not check.
- Red team first: any way to cheat the judge goes into the red-team tests before the fix, and
  every cheat there must keep failing.
- Only measurements the judge takes, or scores computed outside the candidate on cases it cannot
  read, may decide a verdict.
- After any change to the judge's statistics, run an A/A check: identical code must not pass (0 of
  12 on 2026-11-05).
- Pin exact versions (uv.lock) and check licences before adding a dependency.
- Changes reach main by pull request. Before merging, check GitHub shows the head you pushed.

## Checks before every commit
Skip them for a commit that changes only Markdown no test reads (docs/, BRIEF.md, CHANGELOG.md); the
`tests` workflow still runs on its pull request. Anything else, including README.md (its quickstart runs in CI),
schemas and skills, runs them:
```
uv run --extra optuna --extra gepa python -m unittest discover -s tests -t . -v
MORPHOGEN_TEST_SANDBOX=podman uv run --extra optuna --extra gepa python -m unittest discover -s tests -t .   # judge or runner changes
claude plugin validate . && claude plugin validate .claude-plugin/plugin.json
```

## Install the judge from GitHub, not from this folder
`/plugin marketplace add OpenReplicant/Morphogen`, then `/plugin install morphogen@morphogen`,
installs a copy of main. A
local clone added as a marketplace runs the plugin from the clone, so the judge would be the
candidate. Never edit the installed plugin's directory.

## Current direction (2026-12-19; Substrate S-312, S-322)
Two parts in one repository.
- `morphogen/` (Python): the judge, live and frozen. It runs in GitHub Actions (`judge.yml`)
  and as the installed Claude Code plugin; it changes only for a bug, or through the escalation gate (BRIEF.md, "How the
  judge changes"; S-245). Its overhaul into a judge cell and a CI runner for any forge is Substrate's build step 9, not done.
- `system/` (Elixir, `system/README.md`): what watches and supervises Cascode loops and runs in Substrate's compose or
  on the host. Cascode, with its pages (`cascode_web`), is its one dependency, pinned by commit in `system/mix.exs`;
  Substrate pins this repository.
  Its checks: `cd system && mix deps.get && mix test` (offline; the `tests` workflow runs them).
Where the build stands: Substrate's `docs/replan-handoff.md`. Steps 6 to 8 (supervision, watching, the first job) are
merged here; the judge cell, the routing cell, the mapper, builder and repair agents, and the research loop's return
as Morphogen's agent for finding candidates are later steps. Until then `skills/research-loop`, `site/`, the optimizers
and `agents/` stay as they are.

The design is BRIEF.md: the actor model is the base (every running part an actor, an OTP process or an OS process behind a
port); the map and the options are Backstage catalog files; a component may search its own settings, and a change gets in
only through a measurement it does not control. `morphogen maintain` has changes proposed by an author; the judge proposes
nothing.

## State
- Judge 0.11.0. The suite, the suite in Podman, the Elixir tests and main's red team run on every pull request
  (`.github/workflows/tests.yml`), and a person merges on them. A/A on the timing sample and the per-case sample: 0 of
  12 passes. The dogfood judge (`.github/workflows/morphogen.yml`, pinned by commit) judges the cell `topwords`
  (catalog-info.yaml, dogfood/) and runs only when a pull request changes it. Its
  `morphogen/verdict` is required, so every other pull request waits for the owner's bypass: that is the owner's approval.
- Never read the held-out answers in OpenReplicant/morphogen-judge: anything done with them runs inside Actions.
- Model calls: through this session's Claude Code (the user's subscription), never an API key. Headless runs and
  subagents use sonnet (`claude -p --model sonnet`). GEPA's reflection does this through `optimize.ClaudeCLI`.
  `MORPHOGEN_LIVE_MODEL=1` runs the one live GEPA test.
- A mapper and Morphogen share files only (Morphogen's `map` skill is one mapper): docs/contract.md.

## Next
Substrate's `docs/replan-handoff.md` has the order. For the judge, later items (a model-based selector, a bubblewrap
runner) wait for a present need.
