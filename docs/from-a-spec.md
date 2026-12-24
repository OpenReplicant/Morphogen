# From a spec, or a system that is there, to a map with goals

You bring a spec, an idea in a few sentences, or a program that nobody wrote down. An agent with the [`map` skill](../skills/map/SKILL.md) makes a map of
it: Backstage files in your repository. At the end each part that can get better has four things, and what only you know is a short list of questions.

| | In the map | When it is not known |
| --- | --- | --- |
| what it is for | `metadata.description` | the agent finds out, or asks |
| a goal | `spec.morphogen.goal`: `measure`, `better`, `target`, `now` | no `target`: you are asked, or an assumption says "No target" and why it can wait. No `now`: not measured yet |
| what may change | `spec.morphogen.change` | there is no file yet: left out, and `no_trial` says so |
| a trial | `questions/trials/PART.yaml` | `spec.morphogen.no_trial`: why, and what one would need |

In Claude Code, with the plugin installed: "Map this spec for Morphogen: notes/spec.md", or "Map this program for Morphogen". Two finished ones,
with what went in, are in [demos/intake](../demos/intake/README.md).

## What you get to see

First a message in your own words: what will be there, what "right" means, up to five questions in the order in which they matter, and what was taken
for granted. The map says the same with its sources:

    morphogen status                                 # each part, what it still lacks, the questions in order, the next step
    morphogen structure check catalog-info.yaml      # the same for the files as they are, with every quote looked up

- **What you said is quoted**, with the line it is on (`morphogen.dev/evidence`).
- **What was assumed is marked** (`morphogen.dev/assumptions`). Read these: each is a place where you may say no.
- **What only you know is asked** (`morphogen.dev/questions`), with a number for its place in the order, what hangs on it, and what is done until
  you answer. Answer in words; the agent notes the answer, cites it, and takes the question off. These are not the files in `questions/`, which are what
  `morphogen maintain` finds out by trials.
- **A number is never made up without a word.** The check looks for each `target` and `now` in the quotes and assumptions of its part. It cannot
  run a command or open a web page that is cited: those it counts as `unchecked`.

Once the map is on your main branch, `morphogen maintain` can work on any part that has a trial ([start.md](start.md)).

## One goal, three users

The goal is written once, in the map.

- **A person** reads it there.
- **The system layer** can watch it in use. With `kpi` under the goal (`select`, `aggregate`, `window_s`, `hold_s`, as in
  [its KPI file](../system/lib/morphogen/kpi.ex)), `morphogen structure kpis catalog-info.yaml > config/kpis.json` writes that file, and the limit is the
  goal's `target`. So the target is in the unit of the event, such as microseconds. A goal without a target has no limit, and is left out.
- **A trial** may have its own `measure` and `better`; what it leaves out is as in the goal. Its own are for something nearer to hand: what
  the program does on old cases, for what people see in use. The check says when the two disagree on which way is better.

## Not built

- Nothing says whether a goal is the right one, or whether a question should have been asked. The check sees only that something is there.
- Nothing writes the program of a spec, or its tests before it; `morphogen maintain` begins once there is a trial.
- Nothing puts a present value into the map again later. `now` is what it was when somebody wrote it.
- The KPI file is written when you ask for it. The system layer does not read the map.
