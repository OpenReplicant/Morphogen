# Morphogen

Morphogen looks after a system you have in a git repository. It maps what the system is made of, runs and watches it,
notices when a goal is missed, has changes proposed, tests them against what is there now, and offers what is better
as a pull request. You say yes or no. It merges nothing itself.

It is for people who want a system kept in shape without running every experiment themselves, and who will not
take a coding agent's word that a change helped. The system does not have to be yours alone to change: the map says
which parts may change, and in what, and nothing else is touched.

It is young. The loop is built; parts of the promise are not ([what is missing](#not-built-yet)).

![The lab's page of one question, from a made-up sample, a spelling helper: two proposed changes with the chance each was given beforehand, a first
trial in which one held and one was not settled, and a second trial in which it held again. It waits for a yes or no.](docs/lab.png)

## One round

1. **The map** names the parts and what may change in each. A part that can be worked on has a **trial**, a file that
   says how it is measured (`questions/trials/PART.yaml`).
2. **A goal is missed.** Morphogen's system layer sees it last long enough and writes it down as a work item. You can
   also write a question yourself.
3. **Changes are proposed** by an author you name: a strong model in a coding harness, such as Claude Code, which finds its own
   way and tries things in a sandbox; a small model, which is told the way; or somebody outside ([docs/start.md](docs/start.md#who-has-the-ideas)). It gets a copy
   of the files, without the folders you hide from it. Each change is a patch within what the map allows, with the
   author's own estimate of the chance that it works.
4. **The trial is fixed** before it runs, so the rule cannot be bent to fit the result.
5. **The trial runs.** What is there now is measured twice in each round, so the noise is known, and each change once.
6. **What held is tried once more**, alone, since the best of several is flattered by being the best.
7. **A pull request** puts it in, with the numbers. If nothing held twice, it only keeps what was found, so it is not
   tried again blindly.
8. **You merge or close it.** Until then Morphogen waits. The next change is measured on top of what you decided.
9. **It looks whether the change helps in use**, if you name a command that measures it there. When it is worse, a pull
   request takes it back.

`morphogen maintain` takes one step through this; `morphogen maintain --every 30` goes on by itself.

## Install and first run

- [docs/start.md](docs/start.md): install, map your first part, give it a trial, get a first pull request.
- [docs/from-a-spec.md](docs/from-a-spec.md): from a spec, or a program nobody wrote down, to a map with goals.
- [docs/run.md](docs/run.md): keep it running, and [open the lab](docs/run.md#the-lab).

```sh
uv tool install git+https://github.com/OpenReplicant/Morphogen
morphogen --help
```

You need git and [uv](https://docs.astral.sh/uv/). `maintain` also needs a repository on GitHub and the `gh`
command, since what it offers is a pull request; Podman or Docker, to run a change apart from your machine; and somebody
who has the ideas, such as Claude Code. To look at it first, without an account: `morphogen init` in a repository of yours writes
a map and a trial, and `morphogen questions try . PART` measures what is there now.

### In Claude Code

```
/plugin marketplace add OpenReplicant/Morphogen
/plugin install morphogen@morphogen
```

Install it from GitHub, not from a local clone: a clone added as a marketplace runs the plugin from the clone, so
the judge would be the code you are changing. To update: `/plugin marketplace update morphogen`, then
`/plugin update morphogen@morphogen`, and restart Claude Code.

The plugin brings the MCP server, seven skills and the `worker` and `reviewer` agents. The skills: `map` (take a
system apart, with evidence), `catalog` (find options for a part), `research` (choose one), `research-loop` (from a
question to a tested answer), `distill` (hand one decision of a skill to something cheaper), `automl` (make something learn from what comes of its choices) and `morphogen` (improve a part behind the judge). Ask Claude to start Morphogen here,
and it says where the project stands and what the next step is.

## The parts

- **Map.** Backstage catalog files (`catalog-info.yaml`): parts, interfaces, each part's goal, what may change. The `map` skill
  drafts it from a spec or from what is there, asks you the rest, and you approve it. [skills/map](skills/map/SKILL.md), [cell format](docs/judge.md#the-cell-format).
- **System layer** (`system/`, Elixir). Orchestrates the running system on the BEAM, Erlang's virtual machine: each agent loop, conversation and
  container has a process of its own that is started again when it fails, a GPU is shared by turns, and what runs elsewhere is watched. It
  watches the goals too, and writes a missed one down as work. [system/README.md](system/README.md).
- **The lab** (part of the system layer). Web pages that show the map, what runs now, the settings, the question in trial, the changes
  and what they gained, and how good the predictions were. They only show. [Start it](docs/run.md#the-lab).
- **Options** (`morphogen/options.py`). For each part: what else could fill it, its ranges, and where each option stands. `morphogen options find
  PART` searches public catalogs for more, and writes each with its source. [docs/options.md](docs/options.md).
- **Maintain** (`morphogen/maintain.py`). Carries one question at a time from a missed goal to a pull request. Its
  settings are yours, in `morphogen.local.yaml`, which no commit can change. [The code's notes](morphogen/maintain.py).
- **Research hopper** (`morphogen/hopper.py`). Reads new papers each day for what your system still asks, and turns what they
  measured into tests of it. Off until you name it in the settings. [docs/research-loop.md](docs/research-loop.md).
- **Trials** (`morphogen/questions.py`). A question, its possible answers, and a rule fixed before the run. Failed
  answers are kept and predictions are scored. [docs/research-loop.md](docs/research-loop.md).
- **Distill** (`morphogen/distill.py`). Hands one decision of a skill from a large model to something smaller: a rule, a similar case, a small
  trained model. It says each step, and goes on only when that step has shown what it must. [docs/distill.md](docs/distill.md).
- **Judge** (`morphogen/judge.py`). A stricter check for a part with held-out cases: rules from the last approved
  version, measured outside the code. A CI check, a command or an MCP server. [docs/judge.md](docs/judge.md).

## What keeps it honest

- The map limits what a change may touch. A patch that goes further is refused.
- The rule is fixed before the trial, and a gain must be more than noise, twice. In simulations of changes that do
  nothing, 3 to 6 questions in 100 held once and hardly any twice.
- A person merges.
- The judge adds more: the author cannot edit how it scores, and held-out answers can be kept out of its reach.
  Why that matters: [docs/why-a-judge.md](docs/why-a-judge.md).

`maintain` uses trials, not the judge. A trial is evidence for you to read, not a verdict.

## One result

In [Substrate](https://github.com/OpenReplicant/Substrate), a local assistant, a limit of five model calls instead
of nine made look-ups 11 to 23 % faster in the trial, with no right answer lost. The rule fixed beforehand asked for
a sixth faster, so it counted as undecided; it was kept because any sure gain is now kept. On the owner's machine the
mean fell from 65 to 50 seconds, mostly in the slow look-ups; the middle one hardly changed. This one was carried
through **by hand**, before `maintain` existed. Sources:
[the question](https://github.com/OpenReplicant/Substrate/blob/main/questions/look-up-in-a-minute.yaml) and
[DECISIONS.md, S-353](https://github.com/OpenReplicant/Substrate/blob/main/DECISIONS.md).

## Not built yet

- Taking a change back by itself: when one is worse in use, a pull request does it, and you merge that too.
- `maintain` has been run on one real system, with Claude Code as the author and pull requests on GitHub. In the first of them nothing held
  twice, so it only kept what was found ([Substrate #122](https://github.com/OpenReplicant/Substrate/pull/122)). Looking after a merged change
  in use has been tried with stand-ins only.
- A trial that runs here runs each change in a container without network or your files (`sandbox:`, Podman or Docker), or, if you say
  `none`, as you. What a change can still do to its own measurement is in [docs/start.md](docs/start.md#the-sandbox). The author itself is in
  no container: hidden folders are left out of its copy, which is not a wall on one machine.
- An agent drafts the map and the trials, and you approve them. Nothing builds what a spec asks for, or finds by itself what runs, to compare it with the map.
- Questions come from a missed goal, from a person or, with `research:`, from a paper. The system layer deploys and rolls back nothing.
- No image or package is published: you build the image, or install from this repository.
- Pull requests are for GitHub only, and it has been tried on Linux only.
- The judge's own limits are in [docs/judge.md](docs/judge.md#limits).
- What is unsafe in a system is told by the map and by files of scanners that you run ([docs/security.md](docs/security.md)). The attack trial has been run on
  a stand-in without a model, and one round with a real one ([the numbers](demos/attack-trial/cascode/README.md)). What is still open against attackers from outside is in [docs/hardening.md](docs/hardening.md).

## More

The design is in [BRIEF.md](BRIEF.md); where it is heading, in the [product brief](docs/product-brief-2026-12-20.md).
Tests and fixtures are in `tests/`, projects to try it on in [demos/](demos/README.md).

## Licence

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)).
