# Morphogen as a product: a brief (2026-12-20)

A proposal for reshaping Morphogen before its first full run, written from first principles. It is a document to steer
by, not a decision: where it would change something BRIEF.md records, it says so under "Decisions for Pete". The
operator's words, 2026-12-20: Morphogen "feels like 'the system engineer suite' which packages the MAPE-K loop with
mappers, builders, optimization and testing/benchmarking, finally a judge"; "MAPE-K doesn't need to be too complicated,
and it can be extensible"; "morphogen is probably the fast path to income"; "i think it needs to be built out or
reshaped more before that run."

## 1. Who it is for, and what they get

| Who | What they hand over | What they get |
| --- | --- | --- |
| A business, about itself | interviews, documents, the tools it uses | **a map**: what the business is made of, the role each part plays, the interfaces between them, with evidence; the gaps as questions. It is also the onboarding for the role agents sold to it |
| A business, about its software | access to the repositories and infrastructure | the same map of the software, what could be swapped for what, and where it is weak |
| Someone with a spec | the spec | the system, built, tested, optimised, and a map that stays true as it runs |

The first income is the map (rows 1 and 2): it needs only the analyse part of the loop, and it is useful the day it is
delivered. Row 3 is what shows Morphogen as a capable software development system; the operator's own project is its
pilot.

## 2. From first principles

A systems engineer does five things over and over, and one thing never: they never grade their own work. So Morphogen is
five slots in a loop, plus a judge outside it.

| Slot | Job | Contract (what goes in and out) | Who fills it now |
| --- | --- | --- | --- |
| **Monitor** | notice what happens | events in (CloudEvents), observations out | a Cascode session; the system layer's KPI windows over traces |
| **Analyse** | say what the system is and what is wrong | a source (spec, repository, interview) in; **the map** out (entities, roles, interfaces, evidence) and **questions** for what is missing | the `map` skill; graphboard's agents for general mapping |
| **Plan** | choose what to change | the map and a gap in; candidates out: options from catalogs, or a change to a part | the `catalog` and `research` skills; optimizers per component (SearchSpace files) |
| **Execute** | make the change | a candidate in; a branch out, or a deployment | any coding harness (Claude Code first) through the `worker` agent; the keeper for deploying |
| **Knowledge** | remember, outside any context window | everything above reads and writes it | the map as files in git; the evidence log; Cognee as the graph of it |
| **Judge** (outside) | decide whether a change is better | a candidate and the base in; one verdict out | the judge, frozen, run where the author cannot reach |

Extending Morphogen means adding a filler to a slot (another mapper, catalog, builder, optimizer, fitness function),
never changing the loop. Each slot is a contract, so a filler can be a skill, a program, a harness or a person.

**Fitness functions are Morphogen's own product.** Every role in the system is measured by something; Morphogen writes
them with the person, checks that they are sound (the benchmark checks: reliable, sensitive, agreeing with the person,
no leaks), and keeps them where the measured cannot edit them. This covers System 1 too: Cascode runs the decision
tiers and records what each said; Morphogen fits, calibrates (thresholds from held-out ledger data) and judges them, and
hands Cascode a new configuration and version. Nothing grades itself.

## 3. What exists, and what is missing

Exists:

- the judge (frozen), its cell format, the evidence log, `measure`, `probe`, `tune`, `improve`, the red team;
- the plugin: the `map`, `catalog`, `research`, `research-loop` and `morphogen` skills; the `worker` and `reviewer` agents;
- the system layer: supervised cells, OTLP intake, KPI windows, placement, a breach going to a Cascode loop;
- Cascode as the monitor: events from any source, quick tiers beside System 2, the ledger.

Missing, in the order a spec needs them:

1. **Intake of a spec**: the spec into the map, with what it leaves out as questions to the person, and searched for
   where a person need not answer (Pete, 2026-12-20: gaps "are also something Morphogen should identify as questions and
   look for answers if the spec doesn't provide").
2. **A blueprint from the map**: the components, interfaces and KPIs the spec asks for, with the parts left open marked
   as variation points, and **the tests and fitness functions written before the code**, by someone other than the
   builder.
3. **The build slot through a harness**: a blueprint's component handed to Claude Code (or any harness over ACP) with
   Morphogen's skills, one component a branch, judged like anyone's change.
4. **One record of a run**: spec, map, blueprint, candidates, verdicts and deployments, in the evidence log, so a run
   can be shown to a client and replayed.
5. **Knowledge in Cognee with an ontology**: the map as a graph that agents query, made from the files in git (the
   files stay the truth; the graph can be rebuilt).
6. **The keeper**: deploying only what the judge passed, keeping the last good one, rolling back.

## 4. Decisions for Pete

- **Builder agents.** BRIEF.md says "Morphogen has **no builder agents**" (2026-12-17), and 2026-12-12 narrowed Morphogen
  to the judge plus practice scoring. This brief puts building inside Morphogen's loop, done by outside harnesses, with
  generate and judge still separate: the builder never writes the tests it is judged by and never sees held-out
  answers. Keep the old line, or record the new one?
- **Where the map lives**: files in git (`morphogen-spec`, as 2026-12-17 has it) with Cognee as a view made from them, or
  Cognee first?
- **What is sold first**: a business map, a software map, or the spec-to-system run as a service.
- **The pilot's spec**: which project, and how much of it the first run covers.

## 5. The order of work

1. Write the intake (1 above) as a skill, with its questions; try it on the pilot's spec.
2. The blueprint and the tests before code (2), with the judge's cells drawn from it.
3. The build slot (3) for one component, through Claude Code, judged.
4. The run record (4), then Cognee (5), then the keeper (6).
5. Then the pilot end to end: spec, map, build, test, optimise, monitor.

The judge itself does not change for any of this.
