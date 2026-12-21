# Plan: Morphogen small, with everything above it plugged in

> **Since 2026-11-24 Morphogen is the kit** (Substrate's S-209): map a system, research and catalogue the options
> for each role, and optimise behind the judge, on files only, on any harness. The judge below is still the core.
> The kit's phases, K1 to K4, are the next section; phases 0 to 7 after it are the judge's, and stay as written.

## The kit: the way there

Everything committed becomes a Backstage catalog entity; Morphogen's own fields go under one key,
`spec.morphogen` ([schemas/morphogen-spec.v1.json](schemas/morphogen-spec.v1.json), a draft). An option for a role
is a `Component` with `spec.lifecycle: candidate`; a cell's rules go on the entity it judges; sub-grain cells are
`Component`s nested with `subcomponentOf`; an interface's tests go on its `API`; settings and shared defaults go on
the `System`. `morphogen.local.yaml` stays as it is.

- **K1, skills and schema (this pull request, #102).** README, BRIEF and the skills say what Morphogen is now; the
  `map` skill is merged with Substrate's and writes entity files; new `catalog` and `research` skills; the draft
  schema. No code behaviour changes. Open check before K2: that Backstage's `API` and
  `System` kinds leave `spec` open the way `Component` does.
- **K2, cells into entities (the pull request stacked on #102).** Done: `spec.morphogen` is loaded from the project's
  catalog (`catalog-info.yaml` at the root and the `Location` targets it names); every catalog file the judge reads
  is a rule file (a candidate that changes, adds or removes one is refused; red-team tests across files); settings and
  `defaults` are the System's, read from the base; options (`lifecycle: candidate`) and roles (`type: role`) are
  never cells; `morphogen.yaml` is removed with **no back-compatibility**, and the demos are moved by hand. Not done:
  checking a cell's settings against its option's `parameters` schema (nothing in the judge reads options yet).
- **K3, documentation as files.** A documentation MCP server that turns web documentation into markdown files,
  chosen with the `research` skill (a local one first: a hosted one sends what is looked up off the machine). Its
  output is a folder of markdown beside the catalog, named in each option's `docs.path`.
- **K4, packaging per harness.** The core Python package (schemas, judge, adapters, CLI, MCP server); the skills as
  plain Agent Skills any harness that reads `SKILL.md` can load, naming MCP tools by the server's own names; and a
  thin package per harness (the Claude Code plugin first, each other written when a user needs it).

**Where it sits.** graphboard (the map and memory) is the recommended mapper; the kit never requires it. Substrate is
the default distribution (the pinned parts, a model gateway and the harness's service) and installs Morphogen's plugin
like any user; a manager agent there, planned, sits above Morphogen. **A planned consumer of the judge:** MetaSoar's System 1 skills convention (MetaSoar pull request #11:
policies, observers and cases in a skill folder, each a Morphogen cell).

## Phase 8: three roles, solid enough to dogfood and release (2026-12-06)

> **2026-12-12 (Substrate S-242):** Morphogen is the judge plus practice scoring; the Improver's loop belongs to the
> agents that propose (BRIEF, "Morphogen in one page"). Items here that build an Improver acting on its own (8g's
> improve loop, the events router as Morphogen's) are to be reread against that before they are built; the judge's
> items stand. The Adversary's items are the operator's job, not a role of Morphogen's, and one judge item is added:
> a sensitivity check that a cell's benchmark ranks a known-better and a known-worse version correctly (Substrate
> S-245).

The roles are in BRIEF.md ("Three roles, two boundaries"). This phase makes the judge hold on fixed
held-out sets, gives the improver and the adversary their own surfaces, and makes Morphogen easy to set up in
another project. Each item is one pull request; judge items start with their cheats in the red team and end
with the suite passing locally and in Podman, plus an A/A check where the statistics change.

**The judge**
- **8a. The base is on the trunk** (#117). A verdict is taken only against the trunk or a commit on it; the
  trunk's name is the operator's. Then one place names the trunk: `morphogen.local.yaml` (default `main`),
  and the System's `trunk` setting is removed, so `status`, probes and verdicts agree.
- **8b. Verdicts across cases.** A scorer may print a result per case (an id, a group such as the document, a
  value per metric) beside its totals. The judge then averages each case over rounds, sums within groups, and
  runs the sign test across groups; rounds stay for timing noise. Per-case values from the private set never
  reach the evidence log or the verdict an author sees: only groups, wins, losses, ties, p and the gain.
  Red team first: a candidate that drops or adds cases; ids that differ between sides; a leak of per-case
  values.
- **8c. A verdict budget per held-out set.** The set's identity is the digest of its sorted (id, label) pairs.
  The operator sets `verdicts` and `alpha` beside `private` in `morphogen.local.yaml`; each verdict that ran the
  scorer on the set gets `alpha / verdicts` (refusals before anything runs do not count); a spent set is
  refused with "fresh data needed". Each verdict records the set, its count and the alpha it used.
- **8d. Shown no worse.** A constraint (`max_regression`) can require that the candidate is shown no worse
  than the limit across cases, not only that a regression was not detected.
- **8e. What a candidate runs from its own tree.** `tests` and `run` execute in the candidate's checkout, so a
  `change` that covers them lets a candidate rewrite them. Refuse such a cell on the base (as a structure
  error), with an explicit opt-in for cells whose workload is the thing being changed. Done:
  `runs_what_it_changes`; files are found as commands name them, so a test found by discovery is not seen.
- **8q. A score that never varies is not evidence** (weak point 4 of the 0.10.0 review). A scored metric the
  same every round on both sides, with no `per_case`, cannot pass: the judge refuses and asks for `per_case`.
- **8r. A set too small to pass** (done). At the per-verdict alpha a sign test needs at least log2(1/alpha) groups that
  all win (7 at 0.01). `status` and the judge say so before a verdict is spent, instead of failing honest gains
  on a set that can never pass.

**The boundary, easy to set up**
- **8f. `morphogen intake` as the default way to judge.** A setup guide and a `morphogen intake doctor`
  that checks the judge's user, the sudoers rule, the clone, the private store, rootless Podman and the
  gateway under that user. Creating users stays the operator's (it needs root). Done: docs/intake.md and
  `morphogen intake doctor` (author's side and judge's side); it passed the author's side on the owner's
  machine, whose sudo rule also restricts the request name.

**The improver**
- **8g. The drop-in loop.** `morphogen improve cell:NAME`: optimizers limited to the cell's approved list
  (`optimizers:` on the cell, from the base), probes on the `search` set, one verdict on the best through the
  judge (intake when set up), a proposal with its evidence. `prior_from_evidence` is recorded in the tune
  record when used. Built (2026-12-08, `morphogen/improve.py`): `optimizers:` on the cell (schema too), read from
  the base commit, none listed is a refusal; one approved runs alone, several run as the selector over them,
  primed by earlier verdicts and recorded in the result and the verdict's labels; a cell with held-out answers
  and no `search` set is refused (probes would score on the answers); a proposal file (`improve-proposal.v1`)
  beside the evidence log names the branch, the verdict's evidence seq and the person's next step. `--dry-run`
  decides without running. Open: the verdict goes to the local judge only, not yet through intake; the
  approaches were the optimizer catalog only; the worker came next.
  The worker approach (2026-12-08, after the harness's replay showed both real fixes were code or prompt edits):
  `worker` in a cell's `optimizers:` lets an agent edit the files `change` names. Each attempt runs in a fresh
  checkout of the base with a task (the cell's description, change, keep, tests, the diagnosis and event
  details; never where the answers or the search set are) on stdin and in `$MORPHOGEN_TASK`; the change is
  committed on a branch and probed, and the probe's diagnostics go into the next attempt. The first attempt with a
  gain goes to the judge once. `--worker CMD` sets the agent; default Claude Code (sonnet) with file tools only.
  Open: the worker runs as the operator's user, so where held-out answers are readable by that user, use intake.
  Versions (2026-12-21): every version is kept in the evidence log; `--archive` starts attempts from earlier ones and
  spends the budget; a `selection` set separates choosing from learning (docs/judge.md, "The improve loop").
  Open: the optimizers (`tune`) use neither.

- **8u. Live events, as a file (proposed 2026-12-08, the operator: "there should be a live monitor").** Today the
  improver's Monitor is the observers, which measure only during a judged run; nothing watches a system in use. A
  managed component writes events as JSON Lines (`event.v1`, docs/contract.md "Events"); 8g's loop takes an
  events file as one optional trigger: a known signature maps to a cell and an approach by rules, a new one goes
  to a model diagnoser, and either opens an improve request on the cell. **The router is a role with an
  interface, not a part:** events in, a diagnosis out (cell, approach, confidence) as a file, so any option can
  fill it: fixed rules, a model, or a self-compiling cascade such as the Dual-Process Harness. None is the
  default; the harness is under active development, and a router that improves itself must stay a candidate
  behind the judge like any other cell (the judge itself stays model-free, which is where the recursion stops). Files only: no import of, or call into,
  the component, and Morphogen runs unchanged without an events file. The judge never reads events; nothing in
  an event may hold held-out data or a score. First source: the Dual-Process Harness's monitor (its
  `docs/integrations/morphogen-live-monitor.md`). Replay test: its two bugs of 2026-12-08.
  Built with 8g (2026-12-08, `morphogen/events.py`, `schemas/event.v1.json`): `morphogen improve --events FILE`
  reads and checks events (a bad line is reported and skipped; a key that could carry a score or held-out data,
  at any depth, refuses the line), groups them by signature, drops those below `--min-severity`, and routes them:
  `--rules FILE` (globs on the signature to a cell and an approach) first, `--router CMD` (diagnosis.v1 lines
  out) for what the rules leave. A diagnosis at or above `--min-confidence` whose approach the cell approves
  starts the loop; the event and diagnosis are kept in the proposal, never in the judge's record. Open: the
  replay test waits for the harness to write `event.v1` and declare its cells; signatures already handled are
  not remembered between calls (each call reads the whole file).

**The adversary**
- **8h. Proposals.** A queue the adversary writes and the judge never reads: a cheat (as a red-team test), a
  test of the intent (for the mapper or operator), a case set (for the held-out store). `morphogen proposals`
  lists them; adopting one is a person's commit or `intake` command.
- **8i. The adversary agent and skill.** Reads candidate diffs and the judge's red team, researches known
  attacks, writes proposals. First target: Morphogen's own judge.
- **8j. Fresh held-out cases.** Generated cases with labels checked by construction or by a person, stored
  on the judge's side, start a new budget when a set is spent (8c).

**The mapping contract** (operator, 2026-12-06: mapping lives with the mapper; files only between them)
- **8n. The contract** ([docs/contract.md](docs/contract.md)): what Morphogen reads from the catalog and writes
  as evidence, and the rules a mapper keeps. Checked with mapkit.
- **8o. Evidence as a file, and anchored.** Done. Each record also appended to a JSON Lines file at a stable
  path (docs/contract.md), and `morphogen evidence --export FILE`. The chain shows an edited record but not a
  rewritten log, so `--head` gives an anchor to keep where the log's writer cannot rewrite it (the mapper's
  copy, a head sent to someone else), and `--verify --against` checks the log still agrees with it.
- **8p. The mapping skills move.** `map`, `catalog`, `research`, `research-loop`, `research.py` and the site go to
  mapkit (or their own repository) once mapkit writes the same entity files; nothing moves before.

**Smaller, and easy to start** (weak point 8 of the 0.10.0 review)
- **8s. A supported surface.** The read-only web UI is gone (operator, 2026-12-06): a person's decisions are
  made in pull requests, setup in the terminal, data in files. The core is what a verdict depends on: `judge`, `change`, `measure`, `status`,
  `evidence`, `request`, `intake`, `pr`, the MCP tools over them, and the cell format. The red team's scope
  and the release's promises are the core; `tune` and the optimizers are the improver's (8g), and anything
  else is an extra or goes. The research code and site leave with 8p (about 1,100 lines and `site/`).
- **8k. Start in minutes, tested.** `morphogen init`: asks for the file to change, the command to run and how
  to score it, and writes one cell (a Component with `spec.morphogen`, no System needed), a `per_case` scorer
  template, and `morphogen.local.yaml` pointing at a held-out directory outside the repository. A verdict
  readable by a person (the GitHub summary's text, moved into the package), the same in the terminal, the
  GitHub run and the improver's pull requests. A quickstart
  from a fresh repository to one judged change, run in CI from the README's own commands.
- **8t. Morphogen judged by its current judge.** The dogfood workflow pins the current judge, not the rebuild-8
  commit, and judges `catalog-info.yaml`'s `topwords` cell (dogfood/); the judge's own paths are protected, and
  pull requests that touch them are merged by a person on the `tests` workflow's checks (#131). Part 1: the cell
  and the one-off split of the held-out set into inputs and answers, run inside Actions so no agent reads the
  answers. Part 2: the switch. Found on the way: on GitHub the verdict budget cannot hold (each run's evidence log
  is new); recorded in README's limits.

**Dogfood and release**
- **8l. Dogfood.** The first outside cells: the harness's System 1 cell (generated BabyAI seeds, usable after
  8a), then mapkit's replay cell (fixed sets, after 8b and 8c), each through intake or GitHub.
- **8m. Prove it, then release.** 7e's comparison on a cell where the improver edits code or text, scored on a
  final set no arm has touched; then 7f, the changelog and the tag.

Order: 8a, 8b, 8c, then the 0.10.0 tag (operator, 2026-12-06), then 8n. After the 0.10.0 review (operator,
2026-12-06): 8q, 8o, 8e, 8f, then 8s, 8k and 8t (start in minutes before the loop), 8r, 8g (with 8u), then 8l in parallel
with 8d, 8h to 8j and 8p, then 8m.

Morphogen keeps the part nothing else provides: a judge the improver cannot edit, the "still
works" gate, the system guard and the evidence log. Everything else is a source it reads or a slot
it fills:

```
business:  ArchiMate (intended)            OCEL event logs, process mining (observed)
software:  Backstage catalog-info.yaml     traces, OpenTelemetry
cells:     Morphogen cells                 the judge's measurements
            ^ reads whichever are present; adds only the cell grain and what the judge needs
optimizers (grid, Optuna, GEPA, a model quorum): a space, an evaluator they do not hold, one verdict
```

Each phase is one pull request. A phase that changes the judge starts with its cheats in the red
team, and ends with the whole suite passing locally and in Podman.

## The cell format

Core fields, plus optional ones and one interfaces map:

```yaml
cells:
  classify:
    in: app                                # a cell, or a Backstage ref (component:default/labeller)
    change: classify.py#THRESHOLD in 0..100   # what may change; nothing else may
    run: python bench.py                   # the workload, from the base
    better: accuracy higher                # the primary metric and its direction
    tests: python -m unittest -q test_classify   # must pass; refuses, never trades against score
    score: python score.py                 # optional: scores the output, from the base
    observe: otel                          # optional: metrics collected outside the run
interfaces:
  labels: python -m unittest -q contracts.test_labels   # or {tests: [...], external: consumes}
```

- **Default deny:** a candidate may change only what some cell's `change` names; everything else
  comes from the base. This replaces `harness`, interface `files`, the special case for the
  structure file, and the check for files that shadow standard modules.
- **`change` forms:** a path or glob (a code or text cell; GEPA's artifact), `path#NAME in lo..hi`
  or `in [a, b]` (a Python constant), `path:dotted.key in ...` (YAML, JSON, TOML). Settings with a
  range or choices are the agent's; a setting named without one is fixed.
- **Tests are one kind:** commands. `same_as_base: {gen, run}` is the generated-inputs test,
  replacing `equivalence`; a cell's `tests` replace `check`.
- **`better`** has a long form for the few cells that need it:
  `{accuracy: {higher: true, min: 0.02}, wall_seconds: {lower: true, max_regression: 0.5}}`.
- **Defaults stay out of the file:** rounds, aggregation, gain kind, `interface: direct`,
  timeout. `guard` stays optional on a cell.
- **Local, not committed:** held-out answer paths (`private`, `search`), budget overrides and the
  sandbox, in an uncommitted `morphogen.local.yaml`.

## Phases

### 0. Land what is on the branch; write "What Morphogen is"
- Pull request for the cell gate by path, the base-tests fix and the map skill (on the branch).
- A one-page "What Morphogen is" at the top of BRIEF.md: the core, the cell format, the layers
  above, the optimizer contract, and what belongs to the family (mapper, builder, domain modules,
  the knowledge base). The rest of the brief stays as rationale. README's opening follows it.

**Done when** both are on main.

### 1. The loader and default deny (done, #66)
- Red team first, against today's judge and then the new one:
  - edit a file outside `change`;
  - add a new file outside it (`conftest.py`, `sitecustomize.py`, a module shadowing a
    standard one);
  - a symlink inside `change` that points outside it;
  - `..` in a path to escape;
  - widen `change` in the candidate's own copy of the file (the base's copy must win);
  - change a setting beyond its range.
- `documents.py` compiles the cell format into the judge's existing internal form, so
  `judge.py` changes little: default deny replaces `_forbidden` and the harness overlay.
- The old format (`target.yaml` plus `cells.yaml`) compiles through the same loader, so nothing
  breaks while things move. `morphogen migrate` writes the new format from the old.
- A/A check after (the statistics do not change, but their inputs come through a new loader).

**Done when** both formats judge the fixtures identically, and every cheat, old and new, fails.

### 2. Move everything onto it (done, #67)
- Test fixtures and the fixture projects (`fixture_scored`, `fixture_system`, `fixture_agent`):
  new format; the red team runs against the new format only.
- `demos/entity-resolution`: its draft structure in the new format. Its F1 scorer and contract
  tests move to phase 6: its data is not committed (its licence names no version), so a commit's
  checkout has no inputs until the run reads them from outside the tree.
- `demos/cognitive-model`: convert the rebuild 6 map (`rebuild-6-map/lists`) to cells with a
  script; keep the old lists as the record.
- `demos/catalog`: its brief in the new terms.
- The `morphogen` and `map` skills, MCP tool descriptions, CLI help, the web UI, README and
  CLAUDE.md.
- Then remove the old format (decided: removed, with `migrate`, `targets.py` and the overlay).

**Done when** no file in the repository uses `harness`, `check`, `equivalence` or `target.yaml`.

### 3. Sources above: Backstage, level 1 (done, #68)
- Read `catalog-info.yaml` directly, with no Backstage running:

  | Backstage | Becomes |
  |---|---|
  | `Component`, `System`, `Domain` | cells |
  | `subcomponentOf`, `system`, `domain` | `in` |
  | `API` (with its `definition`) | an interface |
  | `providesApis`, `consumesApis` | provides, consumes |
  | `Resource` via `dependsOn` | an `external: provides` interface |

- `in: component:default/x` refs from the cell file.
- A coarse cell as annotations on an entity: `morphogen.dev/change`, `/run`, `/better`, `/tests`.
- `structure check` reports which source each cell and interface came from, and conflicts between
  sources.
- Test with Backstage's example entities (check their licence first).

**Done when** the entity-resolution demo can be described half in `catalog-info.yaml`, half in the
cell file, and judges the same as before.

Done: the demo is split that way and compiles to the same structure as before (a test). It cannot be
judged until phase 6 makes its data reachable, so "judges the same" is shown on the structured
classifier instead: described in a catalog split over files, it reaches the same verdicts as in one file
alone. Red team: a candidate that weakens the catalog (drops an API) for later judgments is refused,
even when `change` is `**`; it passed the judge before catalog files were made the judge's.

### 4. The optimizer contract, and GEPA (done, #69)
- Name the contract in `optimize.py`: `space` (from `change`: numbers, choices, text),
  `evaluate(candidate) -> score, diagnostics` (a probe; the diagnostics are failing tests and the
  scorer's per-case misses), and one `judge` of the best.
- Text cells in the space: a file's whole content as the candidate.
- GEPA adapter as an optional extra (check licence and pin). Its proposer needs a model: run it
  through `claude -p` on the operator's subscription if GEPA accepts a custom model callable;
  check this first.
- Escaping local optima in the same pass: random restarts, simulated annealing, a stagnation
  signal for the selector.

**Done when** GEPA improves a text cell in a fixture through `tune`, and the judge passes it.

Done: GEPA 0.1.4 (MIT, no required dependencies, an optional extra) drives the search through tune's
`evaluate`, its reflection runs on `claude -p --model sonnet` with no tools, and on the text fixture
the judge passed its best (live: "Hello, world! Welcome to the Morphogen project.", +0.33 coverage,
p = 0.008, two model calls). Red team: proposals outside the space, out of bounds, or not text for a
text cell are refused before anything is written. Seen live: with tools off, the model once wrote a
tool call as its answer; it could only land in the cell's own file, where the tests refused it.

### 5. A fresh start (done, #70)
- `status` (CLI and MCP): which sources exist, which cells are on the base, what is missing, and
  the next step.
- The `map` skill writes the new format, and reads `catalog-info.yaml` first.
- The plugin at 0.8.0; README's install section.

**Done when** an empty repository gets from `status` to a judged first cell by following the
skill.

Done: `status` (CLI and MCP) reports the sources, each cell on the trunk checked with the judge's own
checks (so it names what the judge would refuse), cells drafted but not on the trunk, the
measurements and verdicts, and the next step. A test walks an empty directory through each next step
to a passing verdict. Live, a headless sonnet session given only the plugin and a one-file repository
called `status`, drafted one cell, merged it (the operator's approval was in the prompt), rewrote
the code and got a pass (about 95% faster, 18 turns). It skipped two steps the skill asks for:
calling `status` again after drafting, and measuring before judging. The README's install line used
a `--marketplace` flag the CLI does not have; it now reads `/plugin marketplace add
OpenReplicant/Morphogen`, then `/plugin install morphogen@morphogen`.

### 6. First real runs
- Entity resolution: one optimizer on `matcher` and one on `blocking`, with held-out F1 (the demo's
  own "done when").

  Started (2026-11-06): the judge takes `inputs` (data outside the repository, read-only to every
  run, its digest in each verdict), so the demo is judged with its data uncommitted. Baseline in
  Podman: held-out F1 0.422. First verdicts, on the `speed` cell: a 76% speedup refused for 133% more
  memory, then the bounded version passed (69% faster, +2% memory, the same pairs). Tuning `matcher`
  found a hole in the judge: its first pass (F1 0.422 to 0.481) broke the resolver's near-miss test,
  which belongs to the enclosing system and was not in the matcher's gate. Fixed (a cell's gate now
  includes the boundary of every system enclosing it; red team first); re-tuned, 9 of 18 trials were
  refused in probes and the best passed: F1 0.422 to 0.428. Next: `blocking`, then `backend`.
- The mapper as a target: the map skill tuned by GEPA against gold maps of three or four small
  systems held outside the repository.
- An agent target measured by the `otel` observer.

### 7. The judge alone, proven, before it is published
Why: Morphogen has grown a map of its own (intended against observed, coverage, a view, `status`, the
map skill) while the first system to call it from outside, Substrate, keeps its map, drift and evidence
in its own store and exports `catalog-info.yaml` only so Morphogen can read it back. Substrate has the
cells declared and the verdict reader built, and no change of its has been judged yet: its tests need a
database, settings and a tools container that a judge's worktree does not have. The value claims in
BRIEF.md (the gate; the selector choosing scope and optimizer) have not been tested. This phase keeps
the core, makes it callable by any system, and runs the test that says whether the rest stays.

Each item is one pull request; the ones that change the judge start with their cheats in the red team
and end with the suite passing locally and in Podman, and an A/A check.

- **7a. One request in, one verdict out.** The judge's input, written down as one document: the base
  and candidate commits, the cells and interfaces (from the project's `catalog-info.yaml`, or a
  request file a caller writes from its own store), `inputs`, and the local settings. Its output: the
  verdict record, with a published, versioned schema (the evidence log's canonical JSON and hash
  chain included), so a caller verifies a log without copying Morphogen's code.
  Red team first: a request's rules must be the base's. A request built from the candidate's tree, or
  one whose cells widen what the base's own structure says (when the base has one), is refused; the
  request's digest goes in the verdict.
- **7b. Judge a system where it runs** (done: `morphogen/serve.py`, ServedCheats). A caller's tests may need services and settings: a database, a
  tools container, values from an env file. The operator names them in `morphogen.local.yaml`, as
  `inputs` are named today: read-only, outside the repository, their names (never their values) and a
  digest in the verdict, the same for base and candidate. Red team first: a candidate that prints a
  setting's value into its output, writes to a named service's state that the next round reads, or
  reaches a service it was not given, is refused or cannot.
- **7c. Model calls counted outside the candidate** (done: `gateway` and its meter in `morphogen/serve.py`, `metered.*` metrics, MeteredCheats). The operator names a model gateway;
  a judged run reaches models only through it (the sandbox's network allows that one address); the
  gateway's own log, read outside the candidate, gives calls, tokens and cost per round as measured
  metrics, beside `otel`. Agent cells can then run in a sandbox instead of `sandbox: none`. Red team
  first: a candidate that calls a model around the gateway, or one that reports its own token counts,
  must not move a verdict. Which models and providers a judged target may use is the operator's
  setting; Morphogen's own development keeps running models through Claude Code on the operator's
  subscription.
- **7d. The core, and the rest as adapters.** The core: the cell loader and default deny, the
  structure's scopes, boundaries and gate tests, the judge and runner, the system guard, the evidence
  log and the optimizer contract. Adapters, each optional and outside the judge's imports: Backstage
  as a source, intended against observed (`compare`), coverage, the Mermaid view and the web UI,
  `status`, the `map` skill. A test checks that `judge.py`, `runner.py` and `project.py` import no
  adapter. BRIEF.md's "family" table says the mapper, builder and deploy are any caller's.
- **7e. Prove it.** The three arms in BRIEF.md ("Value claims and how to test them") on entity
  resolution, the same budget each: an optimizer with its own evaluator (A), behind the gate (B), the
  gate plus the selector choosing scope and optimizer (C). Report held-out F1 and the cheats that got
  through, per arm, with the noise from an A/A check. If C does not beat B, the selector is cut from
  the core (BRIEF.md already says so). Beside it, one change from an outside caller judged with
  `morphogen change` through 7a and 7b (Substrate's are ready).
- **7f. Ready to show.** README's opening says what the core is and what is an adapter; CLAUDE.md's
  state is current; issues #43 to #49 are closed or rewritten for this build; the stale branches
  (`first-iteration`, `rebuild-5`, `rebuild-6`, and merged work branches) are deleted or tagged; the
  demos that are not the judge's own (`catalog`, `cognitive-model`) move to their own repositories or
  out (removed 2026-12-19, kept at the tag `archive/demos-1`). Then the plugin version, and publicity.

**Done when** a system outside this repository has a change judged through one request, with its
services and model calls counted from outside; the core imports no adapter; and the three-arm result is
in the README, whichever way it went.

**The operator's decisions in this phase:** whether the adapters stay in this repository as optional
extras or leave it (7d); where the two demos go (7f); and what 7e's result means for the selector.

## Later, in the family (not in this plan)
- ArchiMate exchange files and OCEL 2.0 event logs as sources (business processes as cells,
  judged by replay with `trust: simulated`; PM4Py is AGPL, so an external tool, not a dependency).
- Backstage levels 2 and 3: the catalog REST API (read only as a snapshot whose hash the evidence
  records), and a plugin publishing verdicts as Tech Insights facts and an entity card (verdicts,
  trust, evidence age, `change`), plus a Scaffolder template that adds a cell at birth. Also: a
  coverage overlay on the catalog graph, and drift between the catalog's declared dependencies and
  the calls seen in traces, reported back to the catalog.
- Done between phases (2026-11-06): `owner` and `lifecycle` read from the catalog (or written on a
  cell); each verdict's `gate` (merge or review, by the base's `autonomy`); `AiResource` skills and
  rules as cells; the last verdict and evidence age in `status`.
- The online stage: canary after apply; learner cells judged by replay.
- The UI/UX quorum as a scorer demo.
- Re-judging past verdicts when the judge gains a rule (as anti-doping retests stored samples): the
  evidence log holds each verdict's commits, so a new red-team rule can flag earlier passes that
  only passed through the hole it closes.
- Domain modules around a shared knowledge base, joined by the resolver.

## Decisions (operator, 2026-11-05)
1. **One file:** the cell format and project settings live in the catalog (`catalog-info.yaml` at the root);
   held-out paths, budget overrides and the sandbox in an uncommitted `morphogen.local.yaml`.
2. **The old format** (`target.yaml` plus `cells.yaml`) is removed after phase 2.
3. **The field is `change`.**
4. **Phase 3 (Backstage) before phase 4 (GEPA).**
5. **Autonomy is an option** (2026-11-06): by default a person merges; the operator's `autonomy`
   (lifecycle to `merge` or `review`) lets an agent merge a pass, read from the base like every rule.
