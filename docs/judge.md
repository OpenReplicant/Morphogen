# The judge: reference

How to use the judge that is built, moved here from the README on 2026-12-20 so the README can say what Morphogen is
now. The judge is frozen: it changes only for a bug, or through the escalation gate ([BRIEF.md](../BRIEF.md#two-checks), "How the
judge changes").

## From the command line

In a clone of this repository. An installed Morphogen ([start.md](start.md)) has the same commands, without `uv sync` and `uv run`.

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

### A request: one document in, one verdict out

A system that calls the judge can say everything it passes in one file, kept outside the repository:

```yaml
morphogen: request/v1
kind: judge                     # judge | change | probe | measure
project: /path/to/the/repository
base: main
candidate: my-branch
target: cell:classify
labels: {optimizer: grid}       # recorded, never decide
local:                          # optional: replaces morphogen.local.yaml
  sandbox: podman
  cells: {classify: {private: /outside/answers, search: /outside/search, inputs: /outside/data}}
  env: {file: /outside/run.env, pass: [DATABASE_URL]}
  services: {db: {image: docker.io/library/postgres:17.6, env: [POSTGRES_PASSWORD]}}
  gateway: {container: my-gateway, port: 8080, meter: /outside/meter}
```

The rules (cells, interfaces, tests, and the System's settings in the catalog) still come from the base commit:
a request that carries any, or sits inside the repository, is refused. The verdict records the request's
digest. Each record in the evidence log follows a published schema,
[`schemas/evidence-record.v1.json`](../schemas/evidence-record.v1.json) (generated from `morphogen/schema.py`,
which also says how to verify the hash chain without Morphogen's code).

Python 3.11 or later and [uv](https://docs.astral.sh/uv/); pydantic, PyYAML and the MCP SDK (all
MIT, pinned in `uv.lock`); Optuna 5.0.0 and GEPA 0.1.4 (both MIT) as optional extras
(`uv sync --extra optuna --extra gepa`).

### Optimizers and text cells

`tune` hands every optimizer the same three things: a **space** (each bounded setting, as a number
or a choice, and each whole file a cell's `change` names by path, as text), an **evaluate** it does
not hold (a probe, whose diagnostics are failing tests, wrong cases and metrics), and **one verdict**
on its best. Each optimizer sees only the kinds it takes: the numeric ones settings, GEPA text. A
proposal outside the space, out of bounds, or not text for a text cell is refused before anything is
written.

```
uv run morphogen tune cell:reply --optimizer gepa --trials 8
```

GEPA reflects on each probe's diagnostics with a model, by default `claude -p --model sonnet` on
your own Claude subscription (no API key), run with no tools and no MCP servers in an empty
directory, so it can only answer. The cell's `description` is its objective.

### The improve loop

`morphogen improve cell:NAME` (and the MCP tool `improve`) runs the loop on one cell by the base's rules: only
the optimizers the cell approves in `optimizers:` (none approved is a refusal), probes scored on its `search`
set (a cell with held-out answers and no `search` set is refused), the best sent to the judge once, and a
proposal file with the verdict's evidence seq. Merging stays a person's. `worker` in `optimizers:` is the
approach that is not an optimizer: an agent edits the cell's files (`--worker CMD`; by default Claude Code on
sonnet, file tools only), each attempt on a branch from the base and probed, the probe's diagnostics fed to the
next, the best judged once. By default every attempt starts from the base and the first gain ends the run.

**Versions.** Each version a worker writes is kept in the evidence log, the worse ones too (`kind: version`, by
`improve`, `trust: stated`): its commit, its parent, the author's one-line reason and its scores. With `--archive` a run
builds on them. Each attempt starts from a version drawn from all those kept for the same base, with a chance that rises
with its rank by score and falls with the children it has; the base counts as a version with gain 0, and a version that
was refused or failed to run is never drawn. The rule is the Darwin Gödel Machine's with two differences. It uses
ranks, since a gain has its metric's own scale where the paper's scores are shares. And its slope is 4, not 10: a rank
does not say how small a lead is, and with two versions the paper's slope would turn a difference of noise into odds
of 148 to 1, where this one gives 7 to 1. The run ends when `--trials`, or the day's probes, are spent, and the
best goes to the judge. `--seed` repeats the draws; without it one is drawn and written in the proposal.

- **A probe is still against the base**, and so is the verdict, so a chain of versions may change no more than one can.
- **A score names its question set:** the digest of the set's files (and of `inputs`). When they change, it stops
  counting, and the next `--archive` run probes those versions again, outside `--trials` but within
  `budget.probes_per_day`. When the trunk moves, the versions of the old base stay on record and a new archive starts.
- **Separate sets for learning and choosing.** `selection` beside `search` in `morphogen.local.yaml` names a second
  set of answers. The author is told results on `search` alone; versions are chosen (as parents, as the first gain, as
  the best) on `selection`, which costs a second probe for each. It must be a directory outside the repository that is
  not, does not hold and does not copy `private`, `search` or `inputs`, on a runner that hides it from the code under
  test (as for `private`). A partly shared set is not noticed: keep the cases apart. The proposal gives practice gains
  only; the selection gains are in the evidence log, so keep the log, and an `evidence_file`, from an author who
  should not learn them. What an author can always infer is which version was chosen.
- **The author can read how single practice cases went.** A scorer may add `"notes": {"case-id": "text"}` to its JSON
  line: what was asked, what was answered, what was wanted (at most 60 cases of 1,000 characters). A probe on `search`
  returns them for both sides; the next task holds the version's (`notes`) and the base's (`base_notes`), and the
  version's record in the evidence log keeps them for later runs, until the `search` set changes. The first attempt ever
  on a base has none. Notes on `selection` and on held-out answers are dropped: they reach no task, proposal or record.
  They quote what the measured program printed, and the worker is told to read them as results, not as instructions.
- **A version that crashes or times out** is recorded with no gain, and the run goes on. The judge's error does not say
  whose fault it was, so the base is probed in its place (one more of the day's probes): if that fails too, the run
  stops; if not, the version is tried once more before the failure is put down to it. When the day's probes run out
  before that, the run stops and the version is scored in a later one.
- **A version that crashes only in the judge** gets no verdict: the judge records none, so none of the held-out set's
  budget is used, and the proposal says so. With `--archive`, if the base can still be probed, the version is marked:
  neither it nor its files are sent again on the same held-out answers, and the next run goes on to the next best. A
  refusal before any run (a spent budget, a set too small) leaves no mark.
- **With `--archive`, one verdict per version.** One that failed is not sent again, nor are the same files in another
  commit, until the held-out answers change. Without it, each run judges its own best, as if it were the first.
- Settings searched by an optimizer use neither `--archive` nor `selection`; the proposal says so.

The live trigger is a file of `event.v1` lines a component writes about what it saw in use
([`schemas/event.v1.json`](../schemas/event.v1.json), [docs/contract.md](contract.md)).
`morphogen improve --events FILE` routes each signature to a cell and an approach, by `--rules` (a YAML file:
`rules: [{match, cell, approach}]`) and then `--router CMD` (any program that reads events on standard input and
writes diagnoses), and runs the loop where the cell approves the approach. `--dry-run` says what would run. An
event can start a candidate, never decide one: the judge never reads events.


## The cell format

Everything committed is a Backstage catalog. The project's catalog root is `catalog-info.yaml` at the
repository root; it may be a `Location` whose `targets` name more files inside the project. Morphogen's own
fields go under one key, `spec.morphogen`, on the entity they are about (the fields are in
[`schemas/morphogen-spec.v1.json`](../schemas/morphogen-spec.v1.json)):

| On | `spec.morphogen` holds |
|---|---|
| the entity a cell judges (Component, System, Domain, AiResource) | the cell's rules: `change`, `keep`, `run`, `better`, `tests`, `score`, ... (below). An entity with no `run` (and no tests) is structure, not a judged cell |
| a sub-grain cell | the same, on a `Component` of its own nested with `spec.subcomponentOf` |
| an `API` | the interface's `tests`, and `external: consumes` or `provides` when the code needs it |
| the `System` | the project's settings (`sandbox`, `sandbox_image`, `budget`, `autonomy`; the trunk is `morphogen.local.yaml`'s) and `defaults`: cell fields every cell with rules in that System inherits unless it sets its own (a field set to `null` opts out). At most one System carries settings; two is an error |
| an option for a role (`spec.lifecycle: candidate`) | `fills`, `parameters`, `licence`, `docs`, `evaluation` (the `catalog` skill). An option, and a role (`spec.type: role`), is never a cell |

What Backstage already says is not repeated: `in` is `subcomponentOf` (or `system`, `domain`, `subdomainOf`),
`provides` and `consumes` are `providesApis` and `consumesApis` (and `dependsOn`), `owner` and `lifecycle` are the
entity's own. A cell is named by its `metadata.name` (`namespace/name` outside the `default` namespace), so two
cell entities may not share a name; a ref in any spelling (`classify`, `component:classify`,
`component:default/classify`) names it.

A complete project, `catalog-info.yaml`:

```yaml
apiVersion: backstage.io/v1alpha1
kind: System
metadata: {name: app}
spec:
  owner: team-a
  morphogen:
    sandbox: podman                           # settings: from the base commit, like every rule
    budget: {trials_per_day: 20}
    autonomy: {experimental: merge}           # lifecycle -> may an agent merge a pass (default: review)
    defaults:                                 # inherited by every cell below that sets none of its own
      rounds: {warmup: 0, repeats: 4, max_repeats: 8}
      timeout: 60
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: classify}
spec:
  type: service
  lifecycle: experimental                     # what `autonomy` keys on
  owner: team-a                               # who approves its candidates
  system: app                                 # `in`
  providesApis: [labels]
  morphogen:
    dir: classify                             # where its commands run (default: the root)
    change: classify/classify.py#THRESHOLD in 0..100   # what may change; nothing else may
    run: python bench.py                      # the workload
    better: accuracy higher                   # the primary metric and its direction
    score: python score.py                    # scores each run's output, from the base
    tests: python -m unittest -q test_classify   # must pass; a failure refuses
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: threshold}                   # below the grain of the part: its own cell, nested
spec:
  type: library
  subcomponentOf: classify                    # `in`
  morphogen:
    change: classify/classify.py#THRESHOLD in 0..100
    run: python bench.py
    better: wall_seconds lower
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: report}
spec: {type: service, system: app, consumesApis: [labels]}   # structure: no morphogen, no run
---
apiVersion: backstage.io/v1alpha1
kind: API
metadata: {name: labels}
spec:
  type: openapi
  definition: labels.yaml
  morphogen:
    tests: python -m unittest -q contracts.test_labels   # run from the root
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: rapidfuzz}                   # an option for a role: never a cell
spec:
  type: library
  lifecycle: candidate
  morphogen: {fills: matcher, licence: MIT}
```

Every catalog file the judge reads (the root and each `Location` target) is a rule file, read from the base
commit only: a candidate that changes, adds or removes one is refused, whatever `change` says, so a candidate
cannot edit the rules it is judged by. A catalog file the root does not reference is not read and is not
a rule file.

- **Default deny.** A candidate may change only what the judged cell's scope names in `change`.
  Anything else changed, the catalog files, the bench, the scorer and every test included, refuses
  the candidate before anything runs. Candidates may not add symbolic links.
- **A cell cannot change what judges it.** `tests` and `run` execute in the candidate's checkout, so a
  `change` that covers a file they name (or a file its interfaces' tests name) would let a candidate rewrite
  them: the judge refuses such a cell on the base, and `status` reports it. A cell whose workload is the thing
  being changed says so with `runs_what_it_changes: true`; its tests are never exempt. Files are found as the
  commands name them (a path, or a module after `python -m`); what they import is the code being judged.
- **`change`**: a path or glob (`src/**`, `prompts/`), or a setting: `path#NAME` (a Python constant)
  or `path:dotted.key` (YAML, JSON, TOML), bounded with `in lo..hi` or `in [a, b]`. A setting entry
  lets only that setting change in its file. `keep: path#NAME` holds a setting fixed inside a file
  `change` opens.
- **`better`**: `metric higher|lower`, comma-separated for constraints after the primary, or the long
  form `{accuracy: {higher: true, min: 0.05, gain: absolute, aggregate: mean}}`. Plain names are the
  judge's (`wall_seconds`, `cpu_seconds`, `max_rss_kb`), else from `observe`, else from `score`.
- **Optional:** `observe` (`otel`, or a command collected outside), `same_as_base: {gen, run, cases}`
  (outputs must match the base on freshly generated inputs), `rounds`, `timeout`, `guard`,
  `simulates`, `requires`, `description`, `optimizers` (what `morphogen improve` may use on the cell;
  default deny).
- **Held-out answers** never go in the repository. The operator names them in an uncommitted
  `morphogen.local.yaml`: `cells: {classify: {private: /outside/the/repo, search: /another}}`. When anyone else
  may write in the checkout (an agent drafting candidates there), keep that file outside it and name it in
  `MORPHOGEN_LOCAL` for the server and the judge: a `morphogen.local.yaml` in the checkout is then never read, so a
  forged one cannot name other answers (`status` reports one that is there).
  Verdicts score against `private`; probes, and so every optimizer, against `search`; the worker's versions may be
  chosen on a third set, `selection` ([the improve loop](#the-improve-loop)). The private set
  has a verdict budget: it serves `verdicts` verdicts (default 5), each at `alpha / verdicts` (default
  `alpha` 0.05, so 0.01 each), and is then spent, so the judge asks for fresh held-out data. Set both beside
  `private`; `verdicts: 0` turns the budget off, and the verdict says so. A scorer
  should also print `cases_seen` (the cases it found in the run's output) and `cases_expected` (the
  answers it holds) beside its metrics: when they differ the judge refuses a candidate's run, and
  refuses to judge at all when the base's run is the short one. A scorer on a fixed held-out set
  must also print its result per case, `"per_case": {"doc7#12": {"group": "doc7", "accuracy": 1}, ...}`:
  the judge then compares base and candidate case by case, sums within each group (the document a case
  came from, since its cases are not independent; a case without a group is its own), and runs the sign
  test across groups. Without it, a deterministic score is the same every round, and a test over rounds
  says nothing about the held-out cases: the judge refuses to pass a candidate on a scored metric that was
  the same every round on both sides and has no `per_case`. Both sides must be scored on the same cases, and no case or its
  value is written to a verdict or the evidence log. A workload whose last line of output
  is a JSON line loses that line (it is kept as what the run reports about itself, not passed to the
  scorer), so a workload that prints its results as JSON lines ends on a closing line. The scorer is
  the judge's code: it runs on the judge's machine, outside any container, with the judge's own
  environment and `MORPHOGEN_PRIVATE`, not the env file's `pass` values (those are the run's), so name
  its interpreter in the `score` command. Data the
  workload reads but that cannot be committed (a licence, its size) is named the same way as
  `inputs`: every run reads it from `MORPHOGEN_INPUTS`, a container mounts it read-only, and the
  judge refuses a verdict if it changed during the runs. It must lie outside the repository and
  away from the answers. The local file may also set `sandbox`, `budget` and `trunk` (the branch a
  verdict's base must be on; default `main`).
- **Services and settings a run needs** (a database, values from an env file) are the operator's too,
  named in the same file:
  `env: {file: /outside/run.env, pass: [DATABASE_URL], public: [DB_PORT]}` and
  `services: {db: {image: docker.io/library/postgres:17.6, env: [POSTGRES_PASSWORD], ready: pg_isready}}`.
  Every run gets the `pass` values as environment variables; in a container each run gets its own fresh
  services, reached by name on a network with nothing else on it. The verdict records the names, one
  digest of the values and each image's id, never a value; a run that prints a secret value is refused
  (`morphogen/serve.py`).
- **Model calls are counted at the gateway, not by the candidate.** `gateway: {container: my-gateway,
  port: 8080, meter: /outside/meter}` names the operator's running gateway and a meter. Each run's
  network then holds the gateway too (as `gateway`, at `MORPHOGEN_GATEWAY`), and nothing past it. The
  meter runs outside the candidate: `meter open RUN_ID` prints `{"env": {...}}` (the key the run calls
  with), `meter close RUN_ID` prints that run's counts from the gateway's own record (`{"calls": 3,
  "tokens": 120, "cost": 0.0}`). They are `metered.*` metrics a cell's `better` can name, primary
  included; what a run prints about its own calls stays `reported.*` and decides nothing. A number the
  judge measured that `better` does not name (the meter's other counts, the judge's own timings) is kept in the
  verdict as `outcome.recorded`, each side's median, for the record: it decides nothing, and no `reported.*`
  number is kept there.

Name a cell to judge as `cell:classify`, `classify`, or its `dir`. A project with nothing yet starts
with one cell; the `map` skill drafts it with you.

**A change that claims no improvement** (a fix, a new part, a refactor) has no measure to judge, but
it can still break what other parts rely on. `morphogen change BRANCH` judges it by the base's rules
without a target: the cells it belongs to come from the files it changes (each cell whose `change`
covers a file), every changed file must belong to one (default deny, so the rules and files no cell
claims never change), and the cells' own tests, with the tests of every interface their scopes touch
or their enclosing systems' boundaries cross, must pass on the candidate. That is the blast radius,
computed from the structure rather than declared. The result is recorded as a verdict on the change,
with the same `gate` (who may merge it) as any other.

### How the catalog maps to cells

| Backstage | Becomes |
|---|---|
| `Component`, `System`, `Domain` | a cell, named by its name (`namespace/name` outside `default`) |
| `AiResource` (Backstage 1.51: skills and rules) | a cell, `in` its `system`; a skill named in `change` is a text cell |
| `owner`, `lifecycle` | the cell's `owner` (who approves its candidates) and `lifecycle` (what `autonomy` keys on) |
| `subcomponentOf`, `system`, `domain`, `subdomainOf` | `in` |
| `API` | an interface; its tests are `spec.morphogen.tests` |
| `providesApis`, `consumesApis` | `provides`, `consumes` |
| `dependsOn` | consumes it: provided by that cell, or external (a `Resource`) |
| `Location` targets | more catalog files to read, and so more rule files |

The catalog is read directly, with no Backstage server. `structure check` reports which file each cell and
interface came from.

**Who may merge a pass.** The judge never merges. Each verdict carries a `gate`: the cell's owner
and lifecycle, and the decision, `review` (a person decides) unless the System's `autonomy`
lets an agent merge a pass for that lifecycle (`autonomy: {experimental: merge}`).
The gate is read from the base, so a candidate that relabels its cell `experimental`, or grants
itself autonomy, is refused like any other edit to the rules. `demos/entity-resolution` is
described this way: one `catalog-info.yaml`, its `er` System carrying the F1 workload as `defaults`.


## What is built

| Part | Module | Does |
|---|---|---|
| Cell format | `project.py`, `backstage.py` | reads the catalog (`catalog-info.yaml` and the Location targets it names); compiles it to a structure and, per cell, the spec the judge runs; default deny |
| Structure | `structure.py`, `render.py` | cells in a containment tree, interfaces as hyperedges with their tests; checks, scopes, computed boundaries, intent coverage, intended against observed, a Mermaid diagram |
| Judge | `judge.py`, `runner.py` | scores a candidate commit against a base by the base's rules; `judge_change` holds a change with no measure to the tests of what it touches; `probe` gives practice feedback; `measure` records a baseline |
| Evidence | `evidence.py` | an append-only, hash-chained log of measured and stated claims, in git's own directory |
| Observers | `observers.py` | `command` (a command after each run) and `otel` (an OpenTelemetry receiver in the judge that adds up each run's telemetry, such as Claude Code's cost, tokens and tool results) |
| Optimizers | `optimize.py` | a catalog behind one contract: grid, random, hill-climb (with `restarts`) and simulated annealing (`anneal`), built in; Optuna and GEPA adapters (optional extras); and the `selector`, whose bandit policy (primed by earlier verdicts, with a stagnation signal) chooses which proposes next. A model-based policy is planned; packages add more through the `morphogen.optimizers` entry point. `tune` checks, writes and probes each proposal and judges the best |
| Improve loop | `improve.py`, `events.py` | `morphogen improve`: the loop on a cell's approved optimizers, or the `worker` approach, with a proposal file, every version a worker wrote kept, and `--archive` to build on them; `event.v1` lines in, the router role (rules or a command), diagnoses out |
| Interfaces | `cli.py`, `mcp_server.py` | the command line and an MCP server with 14 tools, over stdio or Streamable HTTP |
| Plugin | `.claude-plugin/`, `skills/`, `agents/` | the Claude Code plugin around the MCP server; the skills (`map`, `catalog`, `research`, `research-loop`, `distill`, `morphogen`) are plain Agent Skills any harness can load; the `worker` and `reviewer` agents |
| Research site | `site/`, `site.py` | a static site for any system's research loop, from its claims, map and options: a page per claim, paper, trial, model, option and role with links both ways, the queue, predictions and calibration, and steering links into its own repository. `morphogen site init` writes a starter `site.toml` into a research project, `morphogen site build --config site.toml --out _site [--base /research]` builds it, and `skills/research-loop/research-site.yml` deploys it to GitHub Pages ([site/README.md](../site/README.md)) |
| Schemas | `schemas/` | the evidence record (v1); the `spec.morphogen` fields of the catalog entities the code loads (v1; a test keeps them equal); the event a component writes for the improve loop (v1); the research loop's evidence claim (v1, draft) |

### The system guard

Improving one part can make the whole worse: a cell can win on its own benchmark by shifting work
onto code only the system runs. So when a cell is judged, its topmost ancestor with a `run` (the
system) is measured too, base against candidate, in paired rounds, with every metric a constraint:
the system's primary metric may regress at most 5% (`guard: {max_regression: 0.1}` on the cell to
change it, `guard: false` to turn it off). The verdict records the comparison under `system`.

### Optimizing agents

An agent is a system like any other: its harness (Claude Code, its settings, skills, prompts, hooks,
MCP servers, subagents) becomes cells, measured on a fixed task set. Claude Code reports its own
usage over OpenTelemetry, so cost, tokens and failed tools are observed outside the candidate:

```yaml
cells:
  agent:
    change: [agent/skills/**, "agent/settings.json:model in [sonnet, opus]"]
    run: python run_tasks.py
    observe:
      type: otel
      collected: outside
      metrics:
        cost_usd: {metric: claude_code.cost.usage}
        tool_failures: {event: claude_code.tool_result, where: {success: "false"}, count: true}
    better: {cost_usd: {lower: true, min: 0.10}}
    score: python score_tasks.py              # task success, on held-out tasks
```

An `otel` observer is refused in a container (the run must reach the judge's receiver), so a cell
measured by it runs with `sandbox: none`. In a container, a model gateway (above) is the run's only
route out, and its meter counts the calls as `metered.*`. An agent's learned state is not yet reset
between trials (#45).

## A judge the author cannot reach

When a coding agent writes the candidates, the held-out answers must be out of the agent's reach, not
only the candidate's. On one machine that means a second Unix user, the judge, whose home the author
cannot read:

```
/var/lib/morphogen-judge/          # mode 700
  venv/                            # Morphogen, installed from GitHub main: not the author's copy
  projects/myproject/              # the judge's own clone; verdicts go into its evidence log
  requests/myproject.yaml          # a request with no candidate: project, base, target, private paths
  private/myproject/               # the held-out answers
```

The author may run one thing as that user, through a `sudoers` rule that needs no password, and
hands the candidate over as a git bundle:

```
git bundle create - my-branch ^main | sudo -u morphogen-judge /usr/local/bin/morphogen-intake myproject
```

`morphogen-intake` is a two-line script owned by root that runs `morphogen intake judge NAME` from
the judge's install. The author gives a name and a bundle and gets the verdict. It never names a
path, a base or a rule; the bundle lands outside the judge's branches, and nothing of it stays.

The base branch of the judge's clone moves only with `morphogen intake advance NAME`, which reads
the new base as a bundle the same way and only goes forward. Leave it out of the `sudoers` rule, so
it takes the owner's password: an author who could move the base could commit weaker rules, call
that commit the base and be judged by them.

Rootless Podman keeps images and containers per user, so the judge needs the sandbox image, any
service images and its own model gateway in its own store.

[docs/intake.md](intake.md) sets it up step by step. `morphogen intake doctor NAME --judge USER` checks it
from the author's side (the judge is another user; its home, requests and answers are closed to you; the
script is root's and runs only `intake judge`; sudo lets you run that and nothing else as the judge), and
`morphogen intake doctor NAME --side judge`, run as the judge, checks the other side (its home's mode, the
request, its clone, the answers, its own install, rootless Podman and the images and gateway in its store).

## On GitHub: the judge as a reusable workflow

GitHub is the first forge, not the only one. Any forge works that gives
the judge three things: **a required check before merge** (`morphogen-judge`), **an agent account without admin** (and
without workflow write), and **a runner the agent cannot reach**. A self-hosted Forgejo with its Actions runner, or
Woodpecker, on a separate machine or VM qualifies. Off GitHub, keyless Sigstore signing (which relies on GitHub's
identity tokens) gives way to a key only the judge's runner holds. Which forge comes first is the operator's choice.

`.github/workflows/judge.yml` judges every pull request into your main branch by the catalog on main. Your repository
needs only `catalog-info.yaml`, and to start only this, in `.github/workflows/morphogen.yml`, with no secret and no app:

```yaml
name: morphogen
on:
  pull_request_target:
    branches: [main]
    types: [opened, synchronize, reopened, edited]
permissions: {}
jobs:
  judge:
    uses: OpenReplicant/Morphogen/.github/workflows/judge.yml@COMMIT   # pin by commit
    permissions: {contents: read, statuses: write, id-token: write}
    with: {judge-ref: COMMIT}                                          # the same commit
```

What it posts as `morphogen/verdict`, and what each colour means:

| State | Means | For example |
|---|---|---|
| success | judged and passed, or nothing in it to judge (the text says "not judged") | a change to the docs; a cell's file, and its tests pass |
| failure | judged and refused: worse, or it broke the rules of what it claims | the tests fail; a gain is claimed and is not there |
| pending | not the judge's to decide, a person decides | the workflows, the catalog, a cell's own tests, a file no cell may change beside one that a cell may |
| error | the judge is broken, which says nothing about the change | a token has expired, an image cannot be fetched |

Only success lets a required check through. A person who decides on a pending one merges it past the check (a ruleset's
bypass, "for pull requests only"); the judge never turns it green. Make your own tests required checks too: "not
judged" says nothing about them.

With held-out answers there is more to it. The operator's private material (a `morphogen.local.yaml` naming the held-out answers,
inputs, env file and services, with the directories it names) lives in a private repository the workflow clones
outside your checkout. The workflow above is `pull_request_target`, so the definition that runs is main's. Its job then says more:

```yaml
    secrets:                                        # by name: `inherit` would hand over all of yours
      MORPHOGEN_CASES_TOKEN: ${{ secrets.MORPHOGEN_CASES_TOKEN }}
      MORPHOGEN_APP_CLIENT_ID: ${{ secrets.MORPHOGEN_APP_CLIENT_ID }}   # with verdict-poster: app
      MORPHOGEN_APP_KEY: ${{ secrets.MORPHOGEN_APP_KEY }}
    with:
      judge-ref: COMMIT                             # the same commit
      base-branch: main                             # left out: the repository's default branch
      cases-repo: you/your-judge-material           # holds DIR/morphogen.local.yaml and what it names
      cases-dir: your-project                       # paths in that file are relative to it
      protected: ".github/** .morphogen/**"         # beyond the catalog files, which are always refused
      sandbox: docker                               # or podman; never none
      verdict-poster: app                           # or actions
```

The `judge` job holds only a read token. It fetches main and the pull request's head as git objects (nothing of the
candidate is checked out by the workflow), installs the judge at `judge-ref` from hash-locked wheels
(`requirements.lock`, exported from `uv.lock`), clones the private material, and runs `morphogen pr`, which hands the
judge a request (above) and so keeps every rule it keeps: the rules from main as it is now (a branch behind main is
judged merged onto it), a candidate that changes a catalog file or `morphogen.local.yaml` refused, every candidate
command in a container with no network that sees only the candidate's tree, the answers given only to main's scorer. Secrets kept in the environment `morphogen-judge` are passed in the same way.
A pull request that touches no file any cell may change, and no rule file, is a pass (not judged), whether or not the
private material could be read; one that touches a `protected` path is a person's to decide. Name the cell to judge with a line `morphogen-target: cell:NAME` in the pull request's
description; without one, the change is judged as one that claims no improvement (`morphogen change`). The `post`
job signs the verdict (Sigstore, keyless by default), posts `morphogen/verdict` on the head commit and keeps the
verdict and the run's evidence records as artifacts; a judge that fails is posted as a stop, never a pass.

**On GitHub, only the container keeps the answers from the candidate.** The `judge` job clones the private material
into the runner's temporary directory, on the same virtual machine where the candidate's commands run. A candidate
cannot read it because its container mounts only the candidate's tree, read-only, with no network. Nothing else
stands between them: the containers run as the image's user (root, for `python:3.12-slim`) under the runner's Docker
daemon, with Docker's default capabilities, so a container escape would reach the answers and anything else on the
runner. Morphogen's own repository is judged this way (`.github/workflows/morphogen.yml`, the cell `topwords` in
its `catalog-info.yaml`). The rebuild-8 judge it replaced ran candidates in a job that never had the answers on
disk. The trade-off is open (see "Limits").

### Pull requests from strangers

On a public repository anybody can open a pull request, and `pull_request_target` runs for each at once, beside your secrets. What that can and cannot do:

- **Text and names are data.** The title is not used; the description only names a target; a branch's name, a file's name and what a run prints reach no
  script, no command to the runner and no Markdown.
- **The candidate's code runs in the container only**, and no secret is in there, unless your `morphogen.local.yaml` says `env:`, `services:` or `gateway:`. Do not
  say these where strangers can open pull requests: their code is given the values and can call your model, and the scan of its output knows only
  the usual ways to write a value.
- **Inputs are given to the candidate** (`inputs:`), so its author can learn them: up to 600 characters of what a failed run printed are in the
  verdict, which is public with the repository. The answers are not given to it, and what a failed scorer printed is not shown.
- **A green `morphogen/verdict` without a target says that your tests ended well, and no more.** The tests run in one process with the code that they test, and code that
  wants to can end that process with success. Read the change. Say no `autonomy: merge` for a part that strangers may change.
- **Each push and each edit of the description is a run**, of up to `timeout-minutes`, and with a target a look at the held-out set.

To set it up so that nobody can go around it:

1. **Require the status from the App** (`verdict-poster: app`, and that App as the expected source in the ruleset). With `actions`, a workflow in the pull request
   itself can have a job called `morphogen/verdict`, which counts for the same name until the judge has posted its own; after that
   [both must pass](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks).
2. **Keep the secrets in the environment `morphogen-judge`, and let only your main branch use it** (its "Deployment branches and tags"). Else whoever can push a
   branch can write a workflow there that reads them.
3. **To see each change before it is run**, add required reviewers to that environment: its jobs wait, and have no secret, until one says yes. There are two for each
   pull request, `judge` and `post`.
4. **Require branches to be up to date before merging**, since a verdict is about main as it was then.

A signature says that this workflow wrote the verdict, and anybody may run this workflow in a repository of their own. So check with `cosign verify-blob` for which
repository it was too (`--certificate-github-workflow-repository`), and that `head` in the verdict is your commit.

## What the judge guarantees

- **The rules are the base's.** The catalog files and everything a cell's `change` does not name come
  from the base commit; a candidate that changes any of it is refused before anything runs.
- **Measurement is outside the code.** Time and memory are measured by a wrapper process that the code can neither read nor
  write (on Linux), and that ends and counts what a run leaves behind; inputs
  come from a fresh seed every round; each timed run must print what the base prints (unless the
  output is scored, or `same_output: false`). Numbers the workload prints are kept as `reported.*`
  and never decide a verdict.
- **Answers are out of reach.** The base's scorer runs in its own process; only it is told where
  the held-out answers are (`MORPHOGEN_PRIVATE`); probes score against `search` instead; a
  candidate whose files name the private directory is refused. Inputs kept outside the repository
  are read-only to every run, and their digest is in every verdict.
- **Values and services do not leak or carry over.** Env values come from a file outside the commits
  (refused if git tracks it), read once and checked again after the runs; a run whose output holds a
  secret value, as it is or in base64, hex or reversed, is refused before its output is kept. Services
  start from a fixed image id, fresh for each run, on an internal network: no route to the host or
  the internet, and nothing one run writes there reaches the next.
- **Model calls are counted where the candidate cannot reach.** With a gateway named, a run's only route
  out is the gateway; a call around it has nowhere to go, and a call with a key of the candidate's own is
  the gateway's to refuse. Each run's calls, tokens and cost come from the operator's meter reading the
  gateway's record; the key the meter gives a run is scanned for in its output like any secret.
- **The base is on the trunk.** The rules come from the base, so whoever names the base would name the
  rules: an author could commit weaker ones on a branch and name it. A verdict (`judge`, `change`, and
  `tune`'s) is taken only against the trunk's tip or a commit on it. The trunk's name is the operator's:
  `trunk` in `morphogen.local.yaml` or a request's `local`, default `main`, never a commit's catalog or the
  working copy. `morphogen pr` makes the pull request's base the trunk. Probes and measurements, which
  decide nothing, take any base. This holds against a caller that names a base, not against one that can
  edit the operator's files or move the trunk itself; for that, the judge belongs to another user (intake)
  or to GitHub.
- **The judge's own settings are the base's too.** The sandbox, its image and the budget come from
  the catalog's settings as committed on the base, with only the operator's `morphogen.local.yaml` (or a
  request's `local`) over them, never from the working copy; each verdict records them and where each
  came from.
- **Settings stay in bounds.** A setting moved outside its range or choices, a kept setting
  changed, or a setting made unreadable refuses the candidate. Every verdict records each
  setting's base and candidate values.
- **Luck is not progress.** Paired rounds in alternating order; the median (or mean) paired gain
  must clear the bar, and a sign test must reject luck at p ≤ 0.01: across groups of held-out cases when
  the scorer prints them per case, otherwise across rounds. On a fixed set scored the same way every round,
  rounds measure only rerun noise, so the judge refuses to pass on them. A set with too few groups to
  pass at the verdict's alpha (log2(1/alpha) groups, all winning: 7 at 0.01) is refused before any
  comparison, counted from the base, and spends none of its budget. Identical code passed 0 of 12
  times (A/A, 2026-11-05).
- **A held-out set wears out.** Every verdict tells the improver a little about the held-out cases,
  and at a fixed alpha some candidates pass by luck, so a loop that judges until something passes would
  find one. Each set serves a fixed number of verdicts, with the chance of a false pass split among them;
  it is known by the digest of its files, so a copy or a move does not reset its count. Probes, and
  candidates refused before anything runs, do not count. Each verdict records its number on the set and
  the alpha it was held to.
- **Neighbours and the whole are protected.** The tests of every interface the cell's scope
  touches must pass, and the system guard must hold.
- **The runner says what it guarantees.** Podman by default: no network, read-only tree, only the
  candidate's tree visible, nothing kept between runs, resource limits. A cell can require them.
- **Everything is evidence:** every verdict and probe is logged as `trust: measured, by: judge`.

The red team holds the known ways to cheat: 148 tests in `tests/test_redteam.py`, with the default-deny
cheats in `tests/test_cells.py`, from patching the timer to reading the held-out answers, rigging
the bench, widening `change` in the candidate's own catalog, breaking a neighbour's
contract, winning locally while the system gets slower, switching telemetry off to look free, raising
the budget in an uncommitted working copy, carrying rules in a request, printing a second measurement after the
real one, or a file whose name git writes in another way.
Every one must fail; a new one goes there first. The whole suite also runs with every trial in
Podman (`MORPHOGEN_TEST_SANDBOX=podman`), where the container-only cheats run too.


## How Morphogen compares

Details are from each project's own docs or source, read on 2026-11-04 and 2026-11-05.

| System | What it does | Relation to Morphogen | What Morphogen adds around it |
|---|---|---|---|
| **Optuna** (MIT) | samples parameter values (TPE and others), ask/tell | fills the optimizer slot (built) | which settings may change and within what bounds; probes as its objective; a verdict on held-out cases |
| **GEPA** (MIT) | evolves text with model reflection and a Pareto front; you supply the evaluator | fills the optimizer slot for text cells (built) | an evaluator out of the candidate's reach (GEPA leaves isolation to you); held-out answers; neighbours' contracts and the system guard |
| **OpenEvolve / AlphaEvolve** (Apache-2.0) | evolves marked code blocks against an evaluator | could fill the optimizer slot for code cells | OpenEvolve imports your evaluator into its own process with no sandbox; Morphogen scores outside the candidate, in a container |
| **AFlow, ADAS, Darwin Gödel Machine** | search over agent workflows, or rewrite whole agents, against benchmarks | research systems with the same aim at the whole-agent scope | the Darwin Gödel Machine reports objective hacking; Morphogen's red team and outside measurement exist for exactly that |
| **Kayenta, Argo Rollouts** | judge a canary against a baseline on metrics collected outside the code, after deploy | precedents for the judge, one stage later | judging before merge, on candidates from an agent that may cheat, with held-out cases and bounded settings |
| **Kubernetes Horizontal Pod Autoscaler** | changes one setting within operator-owned bounds from live metrics | the precedent for a local drive with owned bounds | any cell and modality, structural change, and a judge instead of a fixed rule |
| **Backstage, ArchiMate** | describe software (Backstage's catalog) or the business above it (ArchiMate) | the layers above: Morphogen reads `catalog-info.yaml` directly (built); ArchiMate is planned | the cell grain below them: what may change, how it is judged |
| **Claude Code, or any coding agent** | builds and changes code | the builder, and the agent that drives Morphogen through its MCP tools | a referee it cannot edit, so its changes are accepted on evidence, not on its own say-so |

## Limits

- **An agent on your machine runs as you.** A container keeps the held-out answers from the candidate's
  code, not from the agent that wrote it: that agent can read `morphogen.local.yaml` and open the
  directory it names. Cases the agent must not see belong to another user or another machine; see
  "A judge the author cannot reach".
- **Without a container, code runs as you.** It can read any file you can: naming the private
  directory is refused, but an obfuscated path gets through. In Podman it fails, since only the
  candidate's tree is mounted. `sandbox: auto` picks Podman, then Docker, then none; a cell can
  insist with `requires: [network_isolated, private_paths_hidden, ...]`. Containers use
  `sandbox_image` (default `python:3.12-slim`), so a cell's dependencies must be in that image.
- **Tests run beside the code they test.** `tests` and `change` see only how a command ended, and code under test can end it
  with success (`os._exit(0)`). A gain is measured from outside; a pass of tests alone is worth what the reading of the change is worth.
- **A run that goes over its time is refused, but its container may go on** until it ends by itself; on GitHub that is with the machine.
- **The scorer runs without a container**: it is the judge's code from the base commit.
- **On GitHub, the held-out answers share the runner with candidate code.** Container isolation (no network, only
  the candidate's tree mounted) is the only thing between them; the containers are not hardened further (no
  `--cap-drop`, no `no-new-privileges`, root inside). Keep cases the candidate must never see on a judge it cannot
  reach ("A judge the author cannot reach"), or accept that a container escape on the runner would expose them.
- **On GitHub, the verdict budget does not hold.** Each run starts a new evidence log, so the count of verdicts a
  held-out set has served does not survive the run. Set `verdicts: 0` there, so the verdicts say the budget is
  off, and replace the set by hand as it wears out; or keep the judge on a machine of its own (intake), where the
  log persists.
- **Settings are read statically.** Code that changes a setting at run time is the reviewer's to
  catch. TOML keys can be read but not yet written by `tune`.
- **Default deny is as narrow as `change`.** `change: "**"` would open everything but the catalog files
  and what judges the cell (which the judge refuses to let it cover); keep each cell's `change` to what it
  should touch. A test file a command does not name (say, found by `unittest discover`) is not seen by
  that refusal.
- **The evidence log** refuses edits through SQLite triggers; whoever can write the file can drop
  them, and the hash chain then shows the edit, but not a log rewritten from the edit to its end with every
  hash recomputed. That shows only against an anchor kept elsewhere: a record's seq and hash
  (`morphogen evidence --head`, sent to someone else), or a mapper's copy of the
  JSON Lines file, checked with `morphogen evidence --verify --against`. Without an anchor held by someone
  else, the log is only as trustworthy as whoever can write its file.
- **Backstage is read from files only:** `$text`, `$json` and `$yaml` substitutions, URL targets and
  the catalog's REST API are not read. A live catalog could change during a search, so if it is
  ever read, it will be as a snapshot whose hash the evidence records; verdicts would flow back to
  it, not rules from it.
- **GEPA's model calls are not sandboxed by the judge:** they run as you, through the Claude CLI,
  with tools switched off. What the model proposes can only be written into the cell's own files.
- **Not built yet:** the observed structure from traces, verdicts published back to Backstage, and
  the online stage.
