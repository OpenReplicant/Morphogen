# Morphogen (rebuild 7)

Read BRIEF.md first; it is the design. The previous build is at the tag `archive/rebuild-6`, with
docs/restart/LESSONS.md.

## Layout
- `morphogen/`: the core. `structure.py` (cells, interfaces, parameters; checks, scopes,
  boundaries, intended against observed), `render.py` (Mermaid), `judge.py` and `runner.py` (the
  judge), `serve.py` (the env values, services and model gateway a run is given; the meter), `errors.py`, `evidence.py`, `optimize.py` (the optimizer catalog, the selector and `tune`), `improve.py` (`morphogen improve`: the loop on a cell's approved optimizers, a proposal file), `events.py` (event.v1 lines in, the router role, diagnoses out), `observers.py` (`command`,
  `otel`), `project.py` (the cell format: `spec.morphogen` on the catalog's entities, default deny),
  `backstage.py` (the catalog: `catalog-info.yaml` and its Location targets, read into cells, interfaces and settings),
  `status.py` (where a project stands and the next step),
  `documents.py` (the project's settings, from the System's `spec.morphogen`, and the target spec a cell compiles to), `request.py` (one document in, one verdict out), `pullrequest.py` (`morphogen pr`: a pull request as the GitHub judge, `.github/workflows/judge.yml`, hands it to the judge as a request), `intake.py` (the judge held by another user: a candidate arrives as a git bundle), `research.py` (the research loop's deterministic half: arXiv watch, paper text, quote checks, claim files, steering, the queue; never imported by the judge), `site.py` (`morphogen site init` and `build`: the research site for any system), `cli.py`, `mcp_server.py`.
- `.claude-plugin/`, `skills/`, `agents/`: the Claude Code plugin around the MCP server. Skills (the kit):
  `morphogen` (improve a cell), `map` (take a system apart into Backstage entity files and draft cells),
  `catalog` and `research` (options for a role, as `lifecycle: candidate` Components), `research-loop` (one session of
  the research agent: papers to checked EvidenceClaim files, docs/research-loop.md). `schemas/morphogen-spec.v1.json`
  is the schema of the `spec.morphogen` fields the code loads (a test keeps them equal). `schemas/morphogen-{artifact,map,catalog,blueprint,searchspace}.v1.json`
  are the draft artifact format (docs/artifacts.md; tests/test_artifacts.py), which nothing reads yet.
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
Skip them for a commit that changes only Markdown no test reads (docs/, PLAN.md, BRIEF.md, CHANGELOG.md); the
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

## Current direction (2026-12-17; Substrate S-308)
Two halves with their own credentials: the judge (in a forge's CI, the required `morphogen-judge` check, frozen but for
the S-245 escalation gate) and the keeper (`morphogen watch` on Cascode's loop under its own OS user, with an Elixir
orchestrator in its own repo as its hands; shadow first). Blueprints join cells; the map, catalogs and blueprints are
`morphogen-spec` files, Backstage an adapter. No builder agents. Optimizers live in each component, and Morphogen
gates what they find rather than owning them: a search declares itself as a SearchSpace file (docs/artifacts.md).
The actor model is the base: every running part is an actor (own state, messages in and out), an OTP process in the
orchestrator or an OS process behind a port, so the keeper restarts, rolls back or swaps one part at a time.
Held-out tests sit behind a wall only the judge reads; benchmarks are one more Catalog kind, which the research loop
catalogues, and Morphogen may generate held-out tests of its own on the judge's side.
BRIEF.md's first note has the rest; the sections below are as they were.

## State (2026-12-06)
- 0.10.0. PLAN phase 8 is the work: 8a (the base on the trunk, #117, #119), 8b (verdicts across cases,
  #120) and 8c (a verdict budget per held-out set, #123) are done; next in PLAN's order. Mapping lives with
  the mapper (graphboard, formerly mapkit), files only between them: docs/contract.md (#122).
- Tests pass locally and in Podman (skips: Node for the site build, container-only cases without Podman);
  run the whole suite in Podman after judge or runner changes. A/A: 0 of 12 on the timing sample and on the
  per-case sample (`PerCaseProject`).
- CI: `tests` (`.github/workflows/tests.yml`) runs the suite, the suite in Podman and main's red team on every
  pull request. The dogfood GitHub judge (`.github/workflows/morphogen.yml`, the current judge pinned by commit)
  judges the cell `topwords` (catalog-info.yaml, dogfood/) and refuses a pull request that touches the judge's own
  paths; those are a person's to merge, by the ruleset's bypass, on the `tests` checks. Never read the held-out
  answers in OpenReplicant/morphogen-judge: anything done with them runs inside Actions.
- Outside callers trialling it: the Dual-Process Harness (a System 1 cell) and graphboard (a PET replay cell).
- Podman, Docker and bubblewrap are installed in the cloud container; only Podman's service runs.
- Model calls: run them through this session's Claude Code (the user's subscription), never an API
  key. Headless runs and subagents use sonnet: `claude -p --model sonnet`, and `model: sonnet` for
  subagents. GEPA's reflection does this through `optimize.ClaudeCLI` (no tools, an empty directory).
  `MORPHOGEN_LIVE_MODEL=1` runs the one live GEPA test.

## Next
[PLAN.md](PLAN.md) brings everything into the small-core paradigm (phases 0-6), and phase 7 makes the
judge callable by any system and tests the value claims before it is published; the items below fold
into it.

1. Design simplifications left: probe as a mode of the judge. Done: one structure document
   (the catalog, phases 1-2), one kind of "still works" test (`tests`, `same_as_base`).
2. Optimizers that escape local optima: done (hill-climb restarts, `anneal`, the selector's
   stagnation signal). Later: a stepping-stone archive and multi-step candidates.
3. The entity-resolution demo as the first real run: move its F1 into a scorer outside the
   candidate, contract tests for its three untested interfaces, then tune the matcher.
4. An agent target: Claude Code on a small task set, cells for its skills and prompts, measured by
   the `otel` observer.
   First candidate: the mapper skill itself (`skills/map/SKILL.md`), scored against gold maps of
   small systems held outside the repository, with GEPA as the optimizer (BRIEF, "The mapper as a
   target").
5. Later: model-based selector policy, choosing scope, learned-state
   reset (#45), model gateway (#43), the observed structure from traces, a bubblewrap runner.

## Consolidated (2026-11-05)
Cell parameters are enforced and searched; one measuring loop (`judge._rounds`) for
judge, probe, measure and the system guard; target resolution in `targets.py`; the brief trimmed
to the design (status lives in README); fixtures split by project; rebuild 6 wording removed.
Left for the operator: stale rebuild 6 branches on GitHub, and issues #43-#49, which describe
rebuild 6 code.
