---
name: distill
description: Hand one decision of a skill, now taken by a large model or by nobody, to something cheaper that is shown to do it well - a rule, the most similar case, a small trained model, a decision model. A program, `morphogen distill`, leads through the steps and checks each. Use when asked to make a skill run without a language model, to turn a prose skill into decisions, to replace model calls by something small, fast or local, or to pick or tune a small model for one question.
---

# Distill: the program leads

```sh
morphogen distill new  ROOT NAME [--skill DIR]     # one decision, one file: ROOT/distill/NAME.yaml
morphogen distill next ROOT NAME                   # the step, what is missing, the command that comes then
```

Run `next`, do what it says, run `next` again, until it says there is nothing to do. **Do not work ahead of it, and do not write what it writes**
(`measured`, `fixed`, the trial's question). When it refuses, put right what it names. In a checkout of Morphogen, `morphogen` is `uv run morphogen`.

## What is left to you

- **Finding the decision.** Read the skill for places where it picks one of a few things: whether to look something up, which tool, whether a result is good
  enough. A decision has a fixed list of answers, and something that later shows whether it was right. A step that writes free text is none. Take first what is
  asked most often or waited for longest. Two questions in one are two decisions.
- **The practice version.** Real cases with what is right, and a command that scores something on them. Score the whole task where you can, not the decision
  alone. Cases that a model made up have not carried over to real use. Keep cases about one conversation, person or document in one of the two files. Have the
  held-out file made apart, and do not read it.
- **Naming candidates.** Rules first when a condition can tell. Then **a small model that was already trained for this kind of question, and that one tuned on
  your examples**. Measured on 2026-12-25 for "does this passage hold what answers the question?": a bare 17M encoder trained on some 600 yes and 2,500 no left
  the task worse than no model at all (0.69 where it had 0.71); the same size, already trained to rank passages, gave 0.74, and 0.76 after three minutes on the
  same examples. A decision model labels well and is often too slow to be asked each time.
- **The chance you give it** before the trial: these are scored later (`morphogen questions scores`).

## Rules

- Ask before you download a model: name it, its source, size and licence.
- A failed trial is a result. Report it with its numbers, and leave the file.
- What is measured is evidence. Putting it into use goes the way of any change: a pull request, and a person's yes.

[docs/distill.md](../../docs/distill.md) has the file's fields, the shape a command prints, and what the program cannot see.
