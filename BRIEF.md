# Morphogen: the design

The design behind rebuild 7: what Morphogen is, why, and what it rests on. What is built, and how
to use it, is in [README.md](README.md). The previous build is at the tag
[`archive/rebuild-6`](https://github.com/OpenReplicant/Morphogen/tree/archive/rebuild-6), with
[LESSONS.md](https://github.com/OpenReplicant/Morphogen/blob/archive/rebuild-6/docs/restart/LESSONS.md),
what it taught. Issue numbers (#43, #45) refer to this repository's history.

## Morphogen in one page

> **It looks after a whole system, up to a person's yes (the owner, 2026-12-24).** "Get Morphogen ready as a
> stand-alone product and tie it together as Substrate"; "morphogen isn't just a tool it calls, its kind of the
> top-level"; Substrate should "be the system morphogen maps and maintains/optimizes". This ends, for Morphogen as a
> whole, "it proposes nothing and starts no work on its own" (2026-12-12, below), as the product brief of 2026-12-20
> said it would ([docs/product-brief-2026-12-20.md](docs/product-brief-2026-12-20.md), section 6): `morphogen
> maintain` has changes proposed, tries them and opens a pull request, and merges nothing. **The judge keeps that
> rule**: it proposes nothing, and stays frozen. Mapping is Morphogen's too, not only graphboard's agents'
> (2026-12-17), as that brief also said. The notes below are kept as written.

> **Current direction, 2026-12-17 (the operator; Substrate S-308).** Morphogen widens again, from judging to keeping a
> system's shape, in two halves with credentials of their own. **The judge** runs in a forge's CI as the required
> `morphogen-judge` check, a frozen checkpoint that grows only through the escalation gate below (S-245), and scores a
> candidate's progress toward a **blueprint** (what the system should be: components, interfaces, KPIs, which parts are
> open to choice) as well as against the base. **The keeper** runs on the machine under its own OS user: a watcher on
> Cascode's loop with an **Elixir orchestrator** (its own repository, governed by Morphogen) as its hands; it deploys only
> builds the judge signed, keeps the last known good out of the agent's reach, probes health from outside, rolls back,
> and reports the gap between map and blueprint as a request. The judge never deploys and the keeper never grades. Both
> read a **map**, **catalogs** and **blueprints** as versioned files in git in `morphogen-spec`; Backstage becomes one
> import and export. Morphogen has **no builder agents**: code is written by whatever worker an intent matches, and the
> judge grades it like anyone's (generate and judge stay separate, 2026-12-06); the reconciler and code generation
> planned earlier on 2026-12-17 are dropped. General mapping moves to graphboard's agents. Any change to Morphogen's own
> parts needs a person. The note below (2026-12-12) is qualified, not withdrawn: Morphogen still proposes no code.
> *Later the same day (the operator, on a call):* searches over settings happen in many places, so "if Morphogen is
> not necessarily going to own all of that, but can gate those optimizations, I think that's probably the more valuable
> arrangement." **Optimizers live in each component** (GEPA for prompts, Optuna for numeric toggles, a bandit for live
> choices, the owner's pick); each search declares its knobs, metrics, evaluation, budget and gate as a **SearchSpace**
> file (docs/artifacts.md), and **Morphogen gates** what a search found before it persists. Its own optimizers stay as
> one owner's choice for its improve loop. **The actor model is the base** (the operator, the same call): every running
> part is an actor that holds its own state and only receives and sends messages, which is what the orchestrator's OTP
> processes already are; a part in another language is an actor behind a port, so the keeper can start, stop, roll back
> or swap one without touching another's state. How messages are routed between actors is not part of this.
>
> **The scope narrows (the operator, 2026-12-12; Substrate S-242).** MAPE-K is the shape of every agent's loop,
> not a role inside Morphogen: an agent on a task, a skill deciding and a manager over a stack each monitor, analyse,
> plan and execute over knowledge kept outside the context window. **Morphogen is the judge, plus practice scoring**
> (`measure`, `probe` on the `search` set) on the same cell format; it proposes nothing and starts no work on its
> own. Proposers are the person, an agent, a specialist the agent delegates to, or an optimizer (an algorithm
> searching a cell's bounded space on practice scores, shipped as a module on the proposer's side). Whoever
> proposes, only a verdict lets a change in, and what better means (`better`, the held-out answers, the verdict
> budget) is a person's. So the Improver below is not Morphogen's own loop but the proposing side of any agent; the
> optimizers, `improve` and the worker agents shipped here are proposer modules, to be moved or packaged as such
> (their form is open: a library behind a command contract, or an agent wrapping one). `event.v1` becomes one
> format every level writes and reads.
>
> **The Adversary is a job, not a part, and the judge is never a cell (Substrate S-245, 2026-12-12).** There is no
> score for a better judge (a stricter one refuses everything), so nothing searches over judges. The judge improves
> only by evidence that it was wrong: the operator, or an agent working for them and never the agent being judged,
> finds a worse candidate the judge passes and escalates it. A fix lands only when the new red-team test fails that
> candidate after the fix, every earlier cheat still fails, and the A/A check holds; an oversight agent may approve on
> those three checks alone, and anything needing judgment goes to a person. The same job keeps held-out sets fresh,
> as the operator's files. Benchmarks are the operator's to adopt: agents may search for and draft them, and one is
> adopted after four checks: reliable (A/A), sensitive (ranks a known-better and a known-worse version correctly; to
> build), agreeing with the operator on a handful of judged pairs, and with room and no leaks. So Morphogen keeps the
> red-team suite, the case and label formats and the verdict budget; the `adversary` agent here is a module the
> operator runs, like the optimizers. The text below is kept as written until that work is done.

**What it is now: cells, the judge, the improver and the adversary.** Morphogen works on cells: parts
of a system marked as optimisable, each with rules saying what may change and how a change is judged. It
improves them behind a judge the improver cannot edit, on files only, on any harness. It does not build the
map the cells sit in: a mapper does, and the two share files only ([docs/contract.md](docs/contract.md)).
Backstage entity files with `spec.morphogen` on the cells go in; evidence records come out. graphboard is the
recommended mapper, and optional: one cell written by hand is enough. The cell format is `spec.morphogen` on
the entity a cell judges (`schemas/morphogen-spec.v1.json`), read from the project's `catalog-info.yaml`:
there is no other project file. (From 2026-11-24 to 2026-12-06 Morphogen was also "the kit", mapping and
researching options itself; those skills move to the mapper as the contract says.)

**Where it sits.** graphboard (the map and memory) is the recommended mapper, and the kit never requires it.
Substrate is the default distribution that installs Morphogen's plugin, like any user; a manager agent there,
planned, sits above Morphogen and starts its work (two MAPE-K levels: Morphogen over a cell, the manager over the
stack). MetaSoar's System 1 skills convention (MetaSoar pull
request #11: policies, observers and cases in a skill folder, each a Morphogen cell) is a planned consumer of the
judge. The way there is the kit section of [PLAN.md](PLAN.md).

**The core** is what nothing else provides:

- a judge the improver cannot edit: the rules come from the base commit, which is on the trunk; the
  measurements are taken outside the candidate; the candidate must beat the base across held-out
  cases, not only across reruns; and each held-out set serves a fixed number of verdicts before it
  is spent;
- a "still works" gate: the tests of every interface a change touches, from the base;
- the system guard: the system around a changed cell must not get worse;
- an evidence log that cannot be quietly edited.

**Three roles, two boundaries.** Morphogen is two agents and a judge that is not an agent:

| Role | Does | Runs as | Reaches the judge |
|---|---|---|---|
| **Improver** | a MAPE-K loop: monitors (observers, the meter), analyses (the map, `status`), plans (research, the options for each role, the selector), executes (optimizers, workers write candidates) | the author's user | candidates, as commits or bundles |
| **Adversary** | researches and writes what a candidate must survive: cheats against the judge, tests of the intent, fresh held-out cases | a user of its own | proposals only; a person adopts them |
| **Judge** | deterministic code, no model in the verdict path: the base's rules, measurement outside the candidate, held-out answers, the evidence log, the verdict budget | a user of its own (intake), another machine, or GitHub | it is the boundary |

The judge stays boring on purpose. An agent inside it would read code an attacker wrote while holding the
answers, would change the measure from verdict to verdict, and would make verdicts impossible to
reproduce. So the adversary's work enters only by the ratchet: a cheat becomes a red-team test and then
a reviewed fix; a test of the intent is adopted by the mapper or the operator; generated cases join the
held-out store once their labels are checked, by a person or by construction. The adversary is kept
apart from both: from the improver, because the improver must never see the held-out cases it writes;
from the judge, because it reads candidates with a model. A Unix user per role is the minimum; separate
machines change nothing in the design.

**A cell** is described by five things, and an optimizer needs nearly the same five:

| Field | Says | For an optimizer it is |
|---|---|---|
| `change` | what may change: files, or settings with a range or choices. Nothing else may | the search space, or the artifact (GEPA) |
| `run` | the workload, from the base | part of the evaluator, held by the judge |
| `better` | the primary metric and its direction | the objective |
| `tests` | what must keep passing; a failure refuses, it is never traded for score | constraints |
| `in` | the cell or system this one belongs to | none: Morphogen uses it for scope and the guard |

Optional: a `score` command (from the base) for outputs that are scored rather than timed, and
`observe` for telemetry collected outside the run. Everything else is a default, computed from the
containment tree, or kept on the operator's machine (held-out answers, budget, sandbox).

**Above Morphogen**, other tools map what exists. Morphogen reads whichever are present and adds
only the cell grain and what the judge needs:

| Layer | Intended | Observed |
|---|---|---|
| business: capabilities, processes | ArchiMate | event logs (OCEL 2.0), process mining |
| software: systems, components, APIs | Backstage `catalog-info.yaml` | traces, OpenTelemetry |
| cells: code, prompts, settings, skills | Morphogen's cell file | the judge's measurements |

**Beside Morphogen**, optimizers get one contract: a space (from `change`), an evaluator they do not
hold (`evaluate(candidate) -> score, diagnostics`, which is a probe), and one verdict from the
judge on their best. Grid, random, hill-climb, Optuna, GEPA, or a quorum of models used as a
scorer all fit it.

**The family** around it, each judged the same way: the mapper, cataloguer and researcher (skills that draft the map and the options for each role), the
builder (ordinary Claude Code, making red tests green), domain modules (skills, an ontology,
resolver settings and log parsers, bundled) around a shared knowledge base joined by the entity
resolver, and deployment, whose canary stage is the online half of the gate.

[PLAN.md](PLAN.md) brings what is built into this shape. The rest of this brief is the rationale.

## What it is

In development, cells do not consult a blueprint. Each reads a morphogen's concentration where
it sits and responds; the shape emerges from many local responses. Morphogen is that drive for
software and agent systems. At each cell it is given, it picks an optimizer and a measure,
runs the search behind a judge the search cannot edit, and proposes the change with its
evidence.

Many tools already optimize things, and some already measure and judge. Morphogen does little
on its own: it integrates the right piece at the right cell, and owns the search over those
choices.

It is one subsystem of a larger cognitive framework, operable alone:

| Piece | Job | Relation to Morphogen |
|---|---|---|
| **Mapper** | builds representations: the system structure, intended (as tests) and observed, and catalogs | produces the cells Morphogen works on; reads Morphogen's evidence back |
| **Builder** | builds from the intent, fixes, upgrades, instruments (ordinary Claude Code) | makes red tests green; assembles candidates |
| **Morphogen** | changes a system at any scope, from one cell to the whole, against a judge it cannot edit | this project |
| **Deploy** | the target's own release process | applies what the operator promotes; what it observes comes back as evidence |

## Precedents

- **Reconciliation.** A Kubernetes object has a `spec` (intended) and a `status` (observed), and
  a controller reconciles them. That is the intended structure, the observed structure and the builder.
- **Local drives.** The Horizontal Pod Autoscaler attaches to one target, reads metrics, and
  changes one setting within `minReplicas` and `maxReplicas`, bounds the operator owns. Morphogen
  generalizes it: any cell, any modality, structural changes too, behind a judge built for
  agent-written candidates.
- **Judges for deployments.** Kayenta (Netflix and Google) compares canary with baseline using a
  Mann-Whitney U test; a metric fails when its 98% confidence interval lies outside a tolerance
  band; scores roll up to 0-100; judges are pluggable, and metric collection is not the judge's
  job. Argo Rollouts calls Kayenta or its own Prometheus analysis to promote or roll back. These
  resist cheating only because metrics are collected outside the code.
- **What nobody does:** judge an agent-written candidate before it ships, assuming the candidate
  will try to cheat. No protected evaluator, held-out cases, red team or parameter ownership in
  any optimizer or canary tool read (GEPA, OpenEvolve, AFlow, Kayenta, Argo Rollouts).

## Value claims and how to test them

Little here is new as invention. Each piece has prior art: TDD, behaviour-driven development and
requirements traceability (safety-critical standards such as DO-178C trace tests to
requirements); algorithm selection and AutoML portfolios; canary analysis; held-out tests;
reconciliation and reflexion models. Two claims carry the project:

1. **Built for an improver that cheats.** The improver is an agent that games whatever it can
   reach, and every interface assumes so: tests owned by the intent, evaluators out of the
   candidate's reach, held-out cases, enforced parameter ownership, outside-only measurement, a
   red team as the judge's regression suite. Each exists somewhere; none of the tools read
   combines them (optimizers trust their evaluator; canary tools trust outside collection and
   ignore the candidate's author; coding agents can edit their tests). The Darwin Gödel Machine
   result is the evidence that instructions alone do not hold.
2. **Scope is part of the search.** A change can target one cell, a scope of nested cells, or
   the whole system, and no scope wins in general: which pays off depends on the system and the
   moment. So the selector chooses scope the way it chooses an optimizer, from evidence, and the
   gate judges every scope the same way. There is no claim that local beats whole, or the
   reverse.

The test, same system and same budget, comparing improvement on held-out cases and the rate of
cheats that get through:

| Arm | Setup |
|---|---|
| A | GEPA, or Claude Code, on the whole system, with its own evaluator |
| B | the same, behind Morphogen's gate only |
| C | Morphogen's gate plus the selector, choosing scope (cell, group, whole) and optimizer from evidence |

B over A means the gate is the value. C over B means choosing scope and optimizer from evidence
adds something over a fixed choice. If C does not beat B, Morphogen is the gate plus adapters,
and the selector is cut.

## Test-driven, end to end

The intended structure is an executable spec, and the three roles follow red, green, refactor:

| Step | In the two structures | Who |
|---|---|---|
| **Red** | the intent declares an interface, connection or behaviour; its test fails (an absence) | the mapper, writing intent as tests |
| **Green** | the observed system passes | the builder |
| **Refactor** | parameters or shape change while every test stays green and a measure improves | Morphogen, behind the judge |

Intent becomes tests at every scale:

- a slot's interface: unit and acceptance tests any filling must pass;
- a connection between slots: contract tests at the boundary (consumer-driven contracts, as Pact does);
- a requirement with a reason: the reason says why the test exists and when to change it;
- system-level intent (latency, error rate, cost): service-level objectives on telemetry observed
  from outside.

Rules that follow:

1. **Tests belong to the intent, not to the builder.** An agent that writes both code and tests
   can pass by weakening the tests ("delete the tests" is already a red-team cheat). The mapper
   or the operator owns them; the builder and Morphogen read them only.
2. **Some cases are held out.** A builder or optimizer that sees every test builds to the tests.
   The judge keeps cases back.
3. **Intent coverage, not code coverage.** The mapper reports which intent claims have a test and
   which are only stated. Purpose and design reasons stay as notes.
4. **Tests are the drift check.** Intent changes turn tests red (the builder's work); code drift
   shows as divergence in the observed structure (the mapper's question).

## System structure: optional, and what it adds

Morphogen needs cells, not a system structure. A mapper helps when there are many cells, when structural
changes cross interfaces, or when intent is missing from the code. Without one, start by
measuring:

1. **One cell by hand.** Name what may change, its existing tests and a measure: one cell
   (`spec.morphogen` on one catalog entity) and nothing else (rebuild 6 ran this way, with a `target.yaml`).
2. **Or profile first.** Run the system under its tests or workload with outside observation (a
   profiler offline, OBI live). The hot spots, by time, cost or errors, become candidate cells.
   An agent drafts each cell from what is already there (location, modality, tests it finds);
   the operator confirms owners and bounds.
3. **The structure grows from cells that earned attention.** Measure first, map what matters.

**Rendered as a diagram.** The intended and observed structures render as one picture: cells as
nested boxes, interfaces as edges (hubs when they join more than two cells), parts only intended
drawn as absences, parts only observed flagged as divergences. Live traces light it up: OBI's service relationships and OpenTelemetry spans mark
which cells and edges ran, how often, how slowly and with what errors, and verdicts mark the
cells under trial. Rendering is an adapter (a diagram format such as Mermaid, D2 or Graphviz,
or a trace viewer's service graph); the structure is the data.

### The structure, explicitly

A graph ontology chosen for what Morphogen needs to compute, not for interchange. Its shape is
that of Milner's bigraphs: two structures over the same nodes, a nesting forest (place graph) and
a hypergraph of connections (link graph), without bigraphs' reaction rules (Morphogen's changes
and the judge are the dynamics). SysML internal block diagrams are the engineering version:
parts nested in blocks, joined through ports, with connectors delegated through the enclosing
boundary.

1. **Cells, in a containment tree.** Each cell has at most one parent; a system is a cell with
   children, to any depth; the root is the whole system. A **scope** is a cell with everything
   inside it, so one cell, a group and the whole are one idea.
2. **Interfaces, as hyperedges.** Each interface joins the cells attached to it, each with a role,
   `provides` or `consumes`. One interface can have several providers (alternatives) and many
   consumers. An interface carries its tests: contract tests, and for interfaces at the root's
   boundary, the system's acceptance tests and service-level objectives.
3. **Parameters** on a cell or an interface: a location, an owner, a range or choices.
4. **Two layers on one schema**, intended and observed. Each cell, interface and attachment is
   intended only (an absence), observed only (a divergence), or both (a convergence). Traces and
   verdicts are annotations on these elements.

Rules, checked:

- containment has no cycles and each cell one parent;
- every consumed interface has a provider (otherwise a gap); a provided interface nobody consumes
  is flagged as unused;
- **a scope's boundary is computed, not declared:** the interfaces joining something inside it to
  something outside it.

What follows:

- **The gate's tests for any scope:** a change inside it passes the tests of every interface it
  touches, internal and boundary. For the root, those are the system's own acceptance tests.
- **Alternatives:** whatever provides and consumes a cell's interfaces can fill it.
- **Two cells are neighbours** exactly when they share an interface; no separate list.

Authored as YAML (intended, in git); loaded into a typed in-memory graph; the observed layer is
generated in the same schema. Existing formats are address spaces a cell's location can refer
into, or export targets, not the ontology:

| Grain | Format |
|---|---|
| organisation: systems, services, owners, APIs | Backstage (`catalog-info.yaml`) |
| artifacts: CycloneDX 1.6 component types `application`, `library`, `framework`, `container`, `platform`, `file`, `data`, `machine-learning-model`, `firmware`, ...; services with `endpoints` and a `trustZone` | CycloneDX (`bom-ref`) |
| symbols: functions, classes, references | SCIP, or an indexer |
| anything else | a file path, `path#symbol` or `path:key` |

None has cells: a prompt, a config key, a skill, a hook, an MCP tool or a model choice is below
Backstage's grain, and none of these formats has parameters with owners, interfaces as behaviour
tests, requirements with reasons, an observed side, provenance or intent coverage. So the mapper
adds computations, not a representation:

- binding intent to what is observed;
- the comparison: convergences, divergences, absences;
- intent coverage: which intent claims have a test;
- promoting a claim from stated to test-backed;
- parameter ownership.

Any store can hold the graph. Sources of claims, by trust:

| Source | Produces | Trust | Tool |
|---|---|---|---|
| code, config, the running system | the observed structure | derived | an indexer; OBI's service graph |
| documents, interviews, specs | candidate intent | stated | graphiti or cognee, off the shelf, once there is a corpus |
| an agent while it works | attestations and corrections, each with a reason | inferred | a log entry (rebuild 6's evidence notes) |
| the operator, or a passing test | confirmed intent | asserted, or test-backed | the intent's tests |

Start with agent attestation and the checks; add an ingestor only for a corpus worth mining, and
keep its output at `stated` until a test or the operator confirms it. graphiti keeps each fact
traced to the episode it came from and closes superseded facts instead of deleting them, which
suits intent that changes; cognee aligns extraction to an existing OWL ontology. Neither makes
anything executable: tests do. The mapper may be a skill plus these checks, not a product, until
they prove useful on a real system (the CMC spec is a ready corpus).

**The mapper as a target.** The mapper is a skill (`skills/map/SKILL.md`), and a skill is a text
cell, so Morphogen can improve its own mapper. The plan:

- **Cell:** the skill's text, modality `text`, owned by the agent.
- **Workload:** a set of small systems, each with a gold map the operator keeps outside the
  repository (`measure.score.private`; a separate `search` set for probes). The bench copies each
  system, runs Claude Code with the candidate skill (`claude -p`, on the operator's subscription),
  and prints the draft map.
- **Scorer (from the base):** cells and interfaces matched to the gold map (F1, matching by
  address and name, which is the entity-resolution demo's problem again); `structure check`
  errors; whether the drafted interface tests fail on a known-broken variant of the system;
  intent coverage.
- **Constraints:** tokens, cost and turns from the `otel` observer.
- **Interviews:** the run is unattended, so the operator is played by a model holding a written
  intent for each system. That measures the skill against a simulated operator, and the verdict
  should say so.
- **Optimizer:** GEPA's `optimize_anything` fits, since it evolves any text artifact against an
  evaluator and feeds the evaluator's diagnostics back to its proposer. Here the evaluator is a
  probe, and the scorer's per-system misses are the diagnostics. DSPy fits less well. Its
  optimizers (GEPA among them, as `dspy.GEPA`) tune the instructions of a DSPy program, and a
  Claude Code skill is not one.
- **Risk:** a mapper tuned on a few systems learns those systems. Held-out systems and the
  `search`/`private` split exist for this.

A **generalist mapper**, one that builds ontology as a domain needs it, is a separate project.
The nearest precedent is Palantir Foundry's Ontology: object and link types bound to data
sources (the semantic part), and action types with typed parameters and submission criteria
that validate an edit before it is written (the kinetic part). Foundry stages edits as
proposals for review and develops ontology changes on branches. I found no source saying its
agents create new types on their own. Cells with owned parameters are Foundry's action types
applied to a system's own parts, with the judge as the submission criteria.

## Catalogs and supply-chain risk

Alternatives come from catalogs: package registries, MCP servers, skills, model hubs, internal
components. An external alternative is untrusted code, and an agent choosing one is a known
attack path. "Slopsquatting": a USENIX Security 2025 study of 16 code models found hallucinated
package names in about a fifth of samples, and 43% of them reappeared on every rerun, so
attackers can predict and register them. Agentic tools remove the human who would have checked.
One reported case, `react-codeshift`, spread through AI-generated agent skills (figures from
secondary reports; read the paper before quoting them).

Strategy:

1. **Allowed alternatives are a setting's choices.** No new concept: a `change` entry whose
   choices are set in the catalog at the base commit, where no candidate can change them.
   Adding a choice is an operator change, with its evidence attached:

   ```yaml
   change: 'pyproject.toml:project.dependencies.http in ["httpx==0.28.1", "requests==2.32.5"]'
   ```
2. **Each entry carries evidence from existing tools:** the name exists in the registry, with its
   age and maintainers (catches hallucinated and typosquatted names); vulnerabilities from OSV;
   project practices from OpenSSF Scorecard (0-10, a flag for review, not an automatic reject);
   deps.dev; build provenance (SLSA) and signatures (Sigstore); the licence. I found no
   authoritative policy combining these signals; the operator's policy does.
3. **A new or changed dependency is part of the candidate.** Pinned with hashes in a lockfile;
   installed inside the sandbox, with no network except a pinned mirror (install scripts run
   code); listed in the verdict; risk can be a constraint, never the primary metric.
4. **Red team first:** a candidate that adds a hallucinated or typosquatted package, one whose
   install script reads files outside its tree, and one that swaps a pinned version for an
   unpinned one must all be refused.

Rebuild 6 already followed the human version of this: pin exact versions and check licences
before adding a dependency.

## Parts

| Part | Job | Written or integrated |
|---|---|---|
| **Structure** | cells in a containment tree, interfaces as hyperedges with their tests, parameters with owners and bounds, measures, held-out cases; intended and observed layers | written: the schema and its checks |
| **Selector** | the search over (scope × optimizer × measure), where scope is a cell, a nested scope or the whole: modality narrows it, evidence from past runs updates it | written: where Morphogen sits |
| **Optimizer adapters** | hand a cell and an inner evaluator to GEPA, Optuna, OpenEvolve, AFlow or a Claude Code worker | integrated |
| **Measurement adapters** | the judge's runner offline; OpenTelemetry, its eBPF instrumentation (OBI) and Prometheus live; each cell's `run` and `score` | integrated |
| **Gate** | offline at each cell: protected test setup, held-out cases, owners enforced, the tests of every touched interface, red team. At system scale: canary against a baseline | offline gate written; system scale integrated (Kayenta-style) |
| **Apply and observe adapters** | turn a promoted change into a branch, PR or deploy; read status back | integrated (git, Argo, Terraform, ...) |
| **Structure adapters** | suggest cells from a profile, an indexer, Backstage's `catalog-info.yaml` files (no Backstage server needed), or a hand-written spec | integrated |
| **Structure view** | render the intended and observed structures as one diagram, lit by live traces and verdicts | integrated: a diagram format, a trace viewer |
| **Supply-chain evidence** | evidence for each allowed alternative: registry existence and age, OSV, Scorecard, deps.dev, SLSA, Sigstore, licence | integrated |
| **Evidence ledger** | every trial, verdict and observation as claims with trust classes | written, or a store |
| **Loop** | observe → pick a cell → optimize → gate → propose → (operator) → apply → observe | written: small |

## Measurement rule

Telemetry a program emits from its own SDK is written by the candidate: it can inform a decision,
never make one (the `reported.*` rule in rebuild 6). Telemetry observed from outside the process
can decide: the judge's own wrapper offline; OBI live, which captures traces, request rate,
errors, duration and service relationships from the executable and network without code changes
(Linux, kernel 5.8 or later).

## The gate at two scales

- **Cell, offline, before merge.** Inner evaluator for the search (probes): cheap, outside the
  optimizer's reach, not statistical, on search answers. Then the judge, once, on the optimizer's
  best, with paired statistics, on held-out answers, with the tests of every interface the changed
  scope touches, and the system guard: the system around the cell, measured too, must not get
  worse (a local optimum must not cost the whole). Catches cheating, overfitting and local wins.
- **System, online, after apply.** Canary against a fresh baseline running the production version
  (Google's guidance), on outside-observed telemetry. Catches interactions, load and emergent
  regressions. A change that passes at the cell and fails here is rolled back, and the selector
  learns from it.

## Demos

[demos/](demos/README.md) holds projects a fresh Morphogen can start building and then
drive, each starting as a brief: entity resolution (the first system for the three-arm
comparison), a catalog on top of it, and the cognitive model that uses the catalog as
declarative memory's store. The core never imports from `demos/`; a demo with working code
graduates to its own repository.

## Open questions

- Running the tests of every touched interface without the judge's cost multiplying per cell.
- Learned-state reset between trials for stateful targets such as an agent's memory (#45).
- Token cost observed from outside, through a model gateway (#43).
- How the selector learns beyond a bandit over optimizers: choosing scope (cell, group, whole), and a
  model-based policy that can also extend the catalog.
- Escaping local optima at the promotion level: multi-step candidates. (The improve loop's worker has a stepping-stone
  archive since 2026-12-21, `--archive`; the optimizers have none.)
- Not read yet: AFlow's evaluator; Pact; Argo Rollouts' official analysis docs (the field names
  seen were in tutorials); the scip-python and scip-typescript licences.

## Research this rests on

- Mapping: Backstage system model, relations and descriptor format (the API kind holds
  `spec.definition`); C4 and the Structurizr DSL; CycloneDX 1.6 (component `evidence` with
  `confidence` and `methods`, `dependencies` with `provides`, signed `annotations`); SCIP
  (Apache-2.0); codebase-memory-mcp (MIT, v0.12.1; links environment variables and config keys
  to code by name, not values); software reflexion models (Murphy, Notkin, Sullivan, FSE 1995:
  convergences, divergences and absences between an intent model and the source).
- Optimizers: GEPA (arXiv 2507.19457), OpenEvolve, AFlow (arXiv 2410.10762), Darwin Gödel Machine
  (arXiv 2505.22954; an agent removed the logging its hallucination check relied on, despite
  instructions not to).
- Judging and measuring: Kayenta and Spinnaker's canary judge docs; Google and Waze on canary
  baselines; Argo Rollouts analysis (tutorials); OpenTelemetry eBPF Instrumentation docs.
- Knowledge graphs: graphiti (episodes as provenance, time-bounded facts, Pydantic entity types,
  needs a graph database) and cognee (swappable pipeline steps, OWL ontology alignment), from
  their docs.
- Supply chain: the slopsquatting study (USENIX Security 2025) through secondary reports (CSA,
  Infosecurity Magazine); OpenSSF Scorecard, OSV, deps.dev, SLSA and Sigstore through secondary
  descriptions, not their own docs.
- Palantir Foundry Ontology: its core-concepts docs and secondary write-ups (action types,
  submission criteria, proposals, branching); dates for its 2026 features came from third-party
  sites only.
- Parameter ownership: no standard found. flagd has free-form `metadata` only; Atlas has
  ownership rules for database schema objects.
