# Morphogen: the design

What Morphogen is and what is decided about it. What is built, how to use it and what is missing are in
[README.md](README.md). Earlier designs and plans are in git's history, and builds before this one at the tags
`archive/rebuild-6` and `archive/rebuild-7`.

## What it is

In development, a cell does not consult a blueprint: it reads a morphogen's concentration where it sits and responds, and
the shape comes from many local responses. Morphogen is that drive for a system in a git repository. It maps what the
system is made of, runs and watches it, notices a missed goal, has changes proposed, tests them against what is there now,
and offers what is better as a pull request.

It has two parts in one repository:

- `morphogen/` (Python): the map's reader, `maintain`, the trials, the optimizers and the judge; with the plugin's skills
  and agents around them.
- `system/` (Elixir): runs the system on the BEAM and watches it ([system/README.md](system/README.md)). Cascode, the agent
  loop, is its one dependency.

Substrate is the default distribution that puts it together with a model gateway, a harness and a graph. Morphogen needs
none of them.

## What is decided

**It looks after a whole system, up to a person's yes.** It may start work and propose changes by itself. It merges
nothing, unless the operator's `autonomy` setting lets an agent merge what the judge passed.

**The actor model is the base.** Every running part is an actor that holds its own state and only receives and sends
messages: an OTP process, or for a part in another language an OS process or container behind one. One part can be started,
stopped or replaced without touching another's state.

**The map is Backstage catalog files**, with Morphogen's fields under `spec.morphogen`
(`schemas/morphogen-spec.v1.json`). There is no other map format. An option for a part is a candidate entity
([docs/options.md](docs/options.md)). Mapping is Morphogen's work (the `map` skill), and anything else that writes these
files may do it too; the two share files only ([docs/contract.md](docs/contract.md)).

**A part that can be worked on is a cell**, described by:

| Field | Says | For whoever proposes a change |
| --- | --- | --- |
| `change` | what may change: files, or settings with a range or choices | the search space |
| `run` | the workload | part of the evaluator, which they do not hold |
| `better` | the primary metric and its direction | the objective |
| `tests` | what must keep passing; never traded for score | constraints |
| `in` | the cell or system it belongs to | none: Morphogen uses it for scope and the guard |

**Default deny.** A candidate may change only what some cell's `change` names; everything else comes from the base.

**Whoever proposes is kept apart from whatever judges.** A change may come from a coding harness, a small model, an
optimizer, another agent or a person. A component may search its own settings in its own way. None of them measures its
own result: a change gets in only through a measurement it does not control, and then a person's yes.

## Two checks

**A trial** is what `maintain` uses. It is fixed before it runs, what is there now is measured twice in each round so the
noise is known, and what held is measured once more alone. It is evidence for a person to read, not a verdict.

**The judge** is the stricter check, for a part with held-out cases ([docs/judge.md](docs/judge.md)). It is deterministic
code with no model in the verdict path, and it proposes nothing:

- the rules come from the base commit, which is on the trunk;
- the measurements are taken outside the candidate;
- the candidate must beat the base across held-out cases, not only across reruns, and each held-out set serves a fixed
  number of verdicts;
- the tests of every interface that the change touches must pass, from the base;
- the system around a changed cell must not get worse;
- every verdict goes to an evidence log that cannot be quietly edited.

It runs as another user ([docs/intake.md](docs/intake.md)), on another machine or in a forge's CI.

**How the judge changes.** The judge is frozen and is never a cell. There is no score for a better judge, since a stricter
one refuses everything, so nothing searches over judges. It changes for a bug, or on evidence that it was wrong: the
operator, or an agent working for them and never the agent being judged, finds a worse candidate that it passes. The fix
lands only when a new red-team test fails that candidate, every earlier cheat still fails, and the A/A check holds.
Anything that needs judgment goes to a person. The same job keeps held-out sets fresh, as the operator's files.

A benchmark is the operator's to adopt. It should be reliable (A/A), sensitive (it ranks a known better and a known worse
version correctly), agree with the operator on a few judged pairs, and have room to improve and no leaks.

## Rules for evidence

- **Tests belong to the intent, not to whoever builds.** An agent that writes both the code and its tests can pass by
  weakening the tests.
- **Some cases are held out.** Whoever sees every test builds to the tests.
- **What a program reports about itself can inform a decision, never make one.** Only what is measured from outside decides.
- **Allowed alternatives are a setting's choices**, set in the catalog at the base. A new dependency is pinned and is part
  of the change that a person reads.

## Value claims and how to test them

Each piece has prior art: test-driven development, canary analysis, held-out tests, algorithm selection, reconciliation.
Two claims carry the project, and neither has been tested yet:

1. **Built for an improver that cheats.** Tests owned by the intent, evaluators out of the candidate's reach, held-out
   cases, enforced limits on what may change, outside measurement, and a red team as the judge's regression suite.
2. **Scope is part of the search.** A change can target one cell, a group or the whole system. Which pays off depends on
   the system, so it is chosen from evidence.

The test, on the same system with the same budget, compares the gain on held-out cases and the rate of cheats that get
through:

| Arm | Setup |
| --- | --- |
| A | an optimizer or a coding agent on the whole system, with its own evaluator |
| B | the same, behind Morphogen's judge |
| C | the judge, and scope and optimizer chosen from evidence |

B over A means the judge is the value. C over B means choosing adds something over a fixed choice. If C does not beat B,
the choosing is cut.
