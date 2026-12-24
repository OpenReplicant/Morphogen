# Why a judge, on top of optimizers

The judge is one part of Morphogen ([README.md](../README.md)). How to use it is in [judge.md](judge.md).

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
it has seen is rare. Morphogen has such a judge, beside the map of what may change.

**That is why optimizers plug in rather than compete.** Every optimizer gets the same contract:

- **a space**, from what the cell may change (numbers and choices for Optuna, text for GEPA, code
  for an agent);
- **an evaluator it does not hold**, the probe, which also returns diagnostics (failing tests,
  per-case misses) for optimizers that learn from them;
- **one verdict**, on its best candidate, from the judge.

Morphogen's claim is not "better changes than GEPA". It is that GEPA's changes, or anyone's, can be
trusted enough to merge.

**Why build systems with it, rather than let coding agents run.** Where every change to a part must pass
the judge, each one that reaches main has passed a check it could not influence, so improvements accumulate instead of quietly eroding what
was there. The agent is free to try anything inside what its cell may change; it cannot redefine
success.

## The judge evolves, between searches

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

## Beyond software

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
