# Distill: one decision, handed to something cheaper

A skill in prose has a large model take every decision. Many of them pick one of a few answers, and something small can learn that: a rule, the most
similar case, a small trained model. `morphogen distill` leads through it. The program holds the order and the checks and calls no model; an agent (with
the [distill skill](../skills/distill/SKILL.md)) or a person does what needs judgement.

```sh
morphogen distill new     ROOT NAME [--skill DIR]
morphogen distill next    ROOT NAME [--new N]
morphogen distill measure ROOT NAME now|CANDIDATE
morphogen distill trial   ROOT NAME
morphogen distill check   ROOT
```

| Step | What it must show |
| --- | --- |
| 1 decision | the question, what it is given, all allowed answers, how one could know that an answer was right, what a wrong one costs, the longest it may take |
| 2 examples | two files of cases, with where the labels are from; none in both, every answer in both |
| 3 now | what answers today, measured on the practice cases. From here on the first two steps are fixed |
| 4 candidates | two kinds at least, each measured on the practice cases |
| 5 choice | made by the program from those numbers; it may be that nothing beats what is there |
| 6 trial | the choice against what answers now, on the held-out cases, once. It is a [question](research-loop.md#questions-first), with its chance said before |
| 7 in use | how much is checked again and by whom, and after how many new examples the ladder is tried again |

## The file

`ROOT/distill/NAME.yaml` ([schemas/distillation.v1.json](../schemas/distillation.v1.json)):

```yaml
apiVersion: morphogen.dev/v1alpha1
kind: Distillation
metadata: {name: holds-the-answer}
spec:
  decision:
    question: Does this passage hold what answers the question?
    input: [question, passage]
    allowedAnswers: ["yes", "no"]
    right_when: the passage is one that the question's answer was written from
    wrong_costs: a passage too many costs a second of reading; one too few, a wrong answer
    at_most_ms: 1000
  measure: {what: share of the needed passages that reach the model}
  examples:
    practice: {file: ~/data/recall/practice.json}
    held_out: {file: ~/data/recall/cases.json}
    labels_from: public
    source: LongMemEval, MIT
    answer: ev                # the field that says what is right
    whole_task: true          # a case is a question with many passages, not one passage
  now: {kind: nothing, run: "RECALL_SET={set} sh trials/recall.sh now"}
  candidates:
    - {name: ready-17m, kind: specialist, run: "RECALL_SET={set} sh trials/recall.sh ready.patch"}
    - {name: tuned-17m, kind: tuned-specialist, make: sh trials/tune.sh, run: "RECALL_SET={set} sh trials/recall.sh tuned.patch"}
  trial: {p: 0.6, because: a gain of 0.05 on 50 cases, by: a person, cost_hours: 0.1}
  in_use: {share: 0.05, by: the decision model at night, again_after: 500}
```

`question`, `input`, `allowedAnswers` and `right_when` are as in a System 1 skill's `system1/decisions.json`, `{"NAME": {...}}`; `new --skill DIR` takes them
from there, and they then have to stay the same as there. `aim: cheaper` with `at_most_loss` asks for less time at (nearly) the same score, for a decision
that a large model takes well but slowly; without it more right answers are asked for, within `at_most_ms`. The program adds `fixed`, `measured`, and the
trial's `question` and `choice`.

**Cases** are a JSON list or one object a line. Each has an `id` and an `output`, one of the allowed answers; `id` and `answer` name other fields. With
`whole_task` a case is a whole task, and `answer` names what it needs. Five cases a file are the least; a gain of a few in a hundred takes some hundred.

**A command** has `{cases}`, for the file, or `{set}`, for its name without the ending (`practice`, `cases`). Its last line of JSON is

```json
{"cases": {"ID": 0.5}, "ms": 340, "memory_mb": 44}
```

with every case of the file and no other, a score from 0 to 1 (higher is better; 1 or 0 for a single answer), and `ms`, the time that the answer to one
case took, the median. `memory_mb` may be left out. With `measure.keeps` it also prints `"keeps": {"ID": number}`. It runs in ROOT, in the sandbox that
`morphogen.local.yaml` names under `maintain:`; files outside ROOT are not there in a sandbox.

## What can take a decision

The first that is good enough and fast enough wins, which need not be the smallest. A `kind` is one of these:

| `kind` | What it is | What it needs | Good for |
| --- | --- | --- | --- |
| `rule` | plain conditions | nothing but a person's or a model's idea | what a field, a word or a number tells |
| `nearest-case` | the answer that the most similar examples had | a few cases of each answer, an embedder | questions that come back in other words |
| `linear` | a line drawn through the embeddings of the examples | dozens to hundreds of cases | a few answers about one text |
| `specialist` | a small model already trained for this kind of question: ranks passages, tells topics, finds names | nothing, or a threshold | the first thing to try when one exists |
| `tuned-specialist` | that one, trained further | hundreds of cases | when it is nearly right |
| `decision-model` | a model that answers a question put in words, with a probability and no text | the question alone | new questions, and labels for the smaller ones |
| `adapter` | a small set of weights (LoRA) on a language model that runs here anyway | hundreds of cases, and a card that can train that model | open text in a fixed form or manner, arguments of a tool |
| `learned-by-trying` | a small policy that learned from a score, not from labels | something it can try in thousands of times: a game, a simulator, past cases that can be run again | control, timing, many small steps in a row |
| `whole-skill` | one small model for all of a skill's steps | probably thousands of runs that went well | skills whose steps do not come apart |
| `language-model` | a small, a large or a remote one, with its prompt | a prompt | what is rare or new, and open text |

What was measured, on one question so far, is in the [skill](../skills/distill/SKILL.md). The numbers of cases for the others are estimates. **Two things decide more than the kind:** labels that
are true, and a score of the whole task. With a score and a place to try things, labels are not even needed.

## What it refuses

A command before its step; a case in both files, also under another id; a file without one of the answers; a decision, measure or file that changed after
it was fixed; a command that names the held-out file, or that measured its cases before the trial; a second trial on the same held-out cases. After the
trial, a choice that measured other cases, or was over its time, has not held.

## What it cannot see

- Whether a candidate was made from the held-out cases by another way, or whoever made it read them. Keep that file where they do not look.
- Whether `ms` is true: the command says it. Money and calls are not counted; `aim: cheaper` goes by time.
- Whether two cases are alike without being the same, such as two questions about one conversation.
- What happens in use. Step 7 records what was agreed; the checking is the runtime's (Cascode's `Operator.Check`), and the count is given with `--new`.
