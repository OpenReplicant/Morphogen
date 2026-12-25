# Morphogen: a brief (2026-12-20, rewritten 2026-12-21)

A proposal to steer by. Where it would change what BRIEF.md records, section 6 says so.

*2026-12-24:* parts of section 4 have moved on. `morphogen maintain` takes a breach's work item to a pull request
(its changes are measured by the part's own trial, not by the judge). Deploying and rolling back are not built. What
is built now: [README.md](../README.md).

**Morphogen gives a coding agent the structure to engineer a whole system: to map it, build it, run it, and keep
improving it, with proof.** The coding harness brings the hands. Morphogen brings the map, the method, the runtime
that watches, and a judge the agent cannot edit.

Pete, 2026-12-21: Morphogen is "supposed to own mapping (from spec/intent, interviews, data mining, etc), and either
build from scratch or monitor and improve"; "optimization requires a lot more than just building"; "morphogen should
provide the structure for a coding agent"; and it is "the appropriate place to run system orchestration".

## 1. Two ways in, one map

- **From scratch:** a spec, an intent or interviews give a map of what should exist; then build, run, monitor.
- **Already running:** code, data, traces or interviews give a map of what does exist; then monitor and improve.

After the first build they are the same loop. The map holds goals, roles, interfaces, variation points and measures,
each marked as intended, observed or still a question. **The gap between intended and observed is the work list.**

**What belongs in the map:** a part we could change, or measure to decide a change. Anything else is left out, or is a named box at the
edge, such as a supplier or an outside API. So a map can be finished, and a business is mapped only where it can be improved.
Without a map, someone picks a thing and tells a coding agent what to do; the map says what the things are, what each should
do and how they relate. Mapping anything at all is a larger idea, and not Morphogen's.

## 2. Two parts, one loop

| Step | The plugin, in a coding harness | The system layer, on the BEAM |
| --- | --- | --- |
| **Monitor** | | traces and cells' reports in; KPI windows; breaches out; the live map |
| **Analyse** | the `map` skill: sources in, map and questions out | a breach goes to a Cascode loop |
| **Plan** | the `catalog` and `research` skills, optimizers: which part, setting or structure to change | the Cascode loop's plan, reported only |
| **Execute** | the harness makes the change on a branch | starts, places, restarts; later deploys and rolls back |
| **Knowledge** | the map as files in git; the evidence log | what was observed, later fed back to the map |

**The judge is outside both.** It decides whether a change is better, and neither the agent nor the runtime can edit it.

The loop runs at two speeds:

- **Fast, without judgement:** a part dies and its supervisor restarts it. This returns the system to a state already
  approved, so it needs no one.
- **Slow, with judgement:** a KPI stays in breach, so the agent gets a piece of work, makes a candidate, and the judge
  decides. This changes the system, so it needs a verdict.

A client's system need not run on the BEAM: what Morphogen does not run is watched through a proxy, whose restart
reconnects and never restarts the remote. Mapping and building work without the system layer; continuous monitoring
does not.

## 3. What the coding agent is given

For each piece of work: **this part, its role and interfaces, what may change, how it is measured, what has been tried,
and who judges it.** That is what optimization needs beyond building: what "better" means and which trade-offs are
allowed, where the constraint is, what the options are, and whether a gain is real. The best change is often not code:
a setting, another part, or a removal.

## 4. What exists, and the gap

Exists: the plugin with its skills (`map` already interviews and maps designs not yet built), `worker` and `reviewer`
agents, catalogs, optimizers, change limits, evidence log and judge; the system layer with supervised cells, placement,
proxies, OTLP intake, KPI windows and the live map.

The two halves are not joined. In the order the pilot needs them:

1. **Intake:** a spec into a map with measurable goals; look up what it leaves out, and ask the person only the rest.
   *2026-12-24: built, as the `map` skill and a check ([from-a-spec.md](from-a-spec.md)); tried on made-up specs only.*
2. **Map to work:** a part of the map becomes a piece of work as in section 3, with its tests written before the code,
   and not by the builder.
3. **Observed against intended:** the live map and KPIs compared with the map in git.
4. **Breach to work:** a sustained breach becomes a piece of work. Today its plan is reported, not carried out.
5. **Verdict to deployment:** deploy only what the judge passed, keep the last good version, roll back on a breach.

Until 4 and 5 exist, a person carries work across. A Cognee view of the map waits until a run needs it.

## 5. The pilot: does it beat the harness alone?

If Morphogen does not beat giving Claude Code the same spec directly, there is no product. One component of a real
spec, the same model, goal and budget, once with plain Claude Code and once with Morphogen:

1. **Build** it from the spec.
2. **Run and improve** it against a measured goal.
3. **Change** it: a requirement changes or a part is swapped, in a fresh session.

Both are scored on acceptance tests neither has seen, and on the person's time, rework and cost. A tie on step 1 is
likely; the claim is about steps 2 and 3. One run is a first look, not proof.

## 6. What this changes in BRIEF.md

- **"No builder agents" (2026-12-17) stays in substance:** the harness writes the code. Morphogen now directs that work,
  and whoever builds never writes the tests it is judged by.
- **"It proposes nothing and starts no work on its own" (2026-12-12) would go:** Morphogen would own the whole loop. The
  judge keeps that rule.
- **"General mapping moves to graphboard's agents" (2026-12-17) would go:** Morphogen owns mapping.
- **The keeper** (2026-12-17) becomes the system layer's deploying half. The judge still never deploys, and what deploys
  never grades.

## 7. Open, for Pete

- The pilot's spec, however rough, and which component goes first.
- What is sold first. A guess to test with a client: a paid intake that turns a vague idea or an existing system into a
  map, measurable goals and priced work.
