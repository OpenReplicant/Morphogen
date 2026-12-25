# Morphogen: a brief (2026-12-20, rewritten 2026-12-21)

Where it is heading. What is decided is in [BRIEF.md](../BRIEF.md); what is built now, in [README.md](../README.md).

**Morphogen gives a coding agent the structure to engineer a whole system: to map it, build it, run it, and keep
improving it, with proof.** The coding harness brings the hands. Morphogen brings the map, the method, the runtime
that watches, and a judge the agent cannot edit.

It is meant to own mapping (from a spec or intent, interviews, or what can be mined from what is there), to build from
scratch or to monitor and improve, and to run the system's orchestration. Optimization needs much more than building does.

## 1. Two ways in, one map

- **From scratch:** a spec, an intent or interviews give a map of what should exist; then build, run, monitor.
- **Already running:** code, data, traces or interviews give a map of what does exist; then monitor and improve.

After the first build they are the same loop. The map holds goals, roles, interfaces, variation points and measures,
each marked as intended, observed or still a question. **The gap between intended and observed is the work list.**

**What belongs in the map:** a part we could change, or measure to decide a change. Anything else is left out, or is a
named box at the edge, such as an outside API. So a map can be finished. Without a map, someone picks a thing and tells
a coding agent what to do; the map says what the things are, what each should do and how they relate. Mapping anything
at all is a larger idea, and not Morphogen's.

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

A system need not run on the BEAM: what Morphogen does not run is watched through a proxy, whose restart
reconnects and never restarts the remote. Mapping and building work without the system layer; continuous monitoring
does not.

## 3. What the coding agent is given

For each piece of work: **this part, its role and interfaces, what may change, how it is measured, what has been tried,
and who judges it.** That is what optimization needs beyond building: what "better" means and which trade-offs are
allowed, where the constraint is, what the options are, and whether a gain is real. The best change is often not code:
a setting, another part, or a removal.

## 4. The gap

What is built, and what is not, is in the [README](../README.md#not-built-yet). Between the two parts, in order:

1. **Map to work:** a part of the map becomes a piece of work as in section 3, with its tests written before the code,
   and not by the builder.
2. **Observed against intended:** the live map and KPIs compared with the map in git.
3. **Verdict to deployment:** deploy only what the judge passed, keep the last good version, roll back on a breach.

## 5. The pilot: does it beat the harness alone?

The question is whether Morphogen beats giving Claude Code the same spec directly. One component of a real
spec, the same model, goal and budget, once with plain Claude Code and once with Morphogen:

1. **Build** it from the spec.
2. **Run and improve** it against a measured goal.
3. **Change** it: a requirement changes or a part is swapped, in a fresh session.

Both are scored on acceptance tests neither has seen, and on the person's time, rework and cost. A tie on step 1 is
likely; the claim is about steps 2 and 3. One run is a first look, not proof.

It has not been run.
