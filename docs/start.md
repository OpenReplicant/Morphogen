# From nothing to the first pull request

`morphogen maintain` takes a question about your system, has somebody think of changes, measures each against what is there now, and opens a pull request
with the one that is surely better. It merges nothing. This page does that once on a small sample, then on a program of yours.

**You need** Linux or macOS (tried on Linux only), git, Python 3 as `python3`, [uv](https://docs.astral.sh/uv/), a GitHub account with
[gh](https://cli.github.com) signed in (`gh auth login`), [Podman](https://podman.io/docs/installation) or Docker, and somebody with ideas: Claude Code
2.1.248 or later, signed in, or a command of yours. Claude Code is sent the files of the repository, and uses your subscription. Podman or Docker runs
each change apart from the rest of your machine, since it is run before you have seen it; you can [do without](#the-sandbox), but you have to say so.

## On the sample

Install Morphogen and take the sample, a program that finds the word that was meant for a misspelled one:

```sh
uv tool install git+https://github.com/OpenReplicant/Morphogen
git clone --depth 1 https://github.com/OpenReplicant/Morphogen morphogen-source
cp -r morphogen-source/demos/first-run spelling
```

If the shell does not find `morphogen` afterwards: `uv tool update-shell`, and open a new one.

Make it a repository of yours:

```sh
cd spelling
git init -b main
git add .
git commit -m "A small program"
gh repo create --private --source . --push
```

Say what may change, how one case is run, and which files are the cases. This writes five things, says what each is for, and what comes next:

```sh
morphogen init suggest.py --run 'python3 suggest.py {case}' --cases 'cases/*.txt'
```

| File | What it says |
| --- | --- |
| `catalog-info.yaml` | the map: one part, `suggest`, and the only file that a change to it may touch |
| `questions/trials/suggest.yaml` | how a change is judged: what is measured, which way is better, what must not get worse |
| `questions/trials/suggest.py` | the trial: seconds for each case, and whether the output is the same as before |
| `morphogen.local.yaml` | your settings: who has the ideas, what is kept from them, and what a trial runs in. Never committed |
| `.gitignore` | two lines, for the file above and for Morphogen's own folder |

Commit them, see that the trial works, and ask:

```sh
git add catalog-info.yaml .gitignore questions
git commit -m "Morphogen: a map and a trial"
morphogen questions try . suggest
morphogen ask "How can suggest be faster?"
git add questions
git commit -m "A question"
git push origin main
```

The first `try` fetches the image that the sample needs, Python and nothing else (17 MB). Then let it work. The author works on it for some minutes, its idea is measured in five rounds, and what held is measured once more in a fresh run. The trials take a minute or two
here:

```sh
morphogen maintain
```

It ends with the address of a pull request: the change, a table of what was tried with its gain, and the runs. If nothing was surely better, the pull request
only keeps what was found. Merge it, or close it; until you do one of them, `morphogen maintain` waits. After a merge, `git pull` first. Then ask the next question, or leave
`morphogen maintain --every 30` running.

## On your own program

Run `morphogen init` in the top folder of its repository, in the same way. What to know:

- **At least five cases.** With two to four, nothing can be shown to be better. `init` lists them under `hide` in `morphogen.local.yaml`: what is there is
  kept from the author, so that no change is made to fit the cases. Add whatever else would give the answers away.
- **Another measure**, such as right answers: leave out `--run`, and write the trial. It is a command that is given `now` or a patch, and ends with
  `{"cases": {"a": 0.8, ...}, "keeps": {"a": 1, ...}}`. The script that `init` writes is one to begin with; any language will do.
- **Only what is committed counts.** The trial runs in a fresh copy: a virtual environment or data that git does not hold is not there.
- **The image has to hold what the trial needs**: `python3` for the script that `init` writes, and whatever runs your program. Name yours as
  `sandbox_image` in `morphogen.local.yaml`, pinned (`NAME@sha256:...`); one that you built here is found by its name. The program runs in a copy
  that it may write to, beside `/tmp`. One that has to be built first is built by `BUILD` in the script.
- **A program in C**, for example: `morphogen init longest.c --run './longest {case}' --cases 'cases/*.txt'`, then `BUILD = "cc -O2 -o longest longest.c"`
  in the script, `longest` in `.gitignore`, and an image with a compiler. Build one from a `Containerfile` of these two lines, in a folder of its own, with
  `podman build -t my-trial .`, and say `sandbox_image: my-trial`:

  ```
  FROM docker.io/library/python:3.13-alpine@sha256:2dafa4c95926379dcc636436837cce19e084c7c42cf65f141e011529febca06e
  RUN apk add --no-cache build-base
  ```
- **`morphogen init` again**, with nothing after it, says what is still missing. It never overwrites a file.
- `catalog-info.yaml` was there already? `init` leaves it, and prints what to add.

## Who has the ideas

The judging is the same for everybody: what may change, cases that the author never saw, a second try alone, your yes. How a change comes about is a setting:

| | For | What it does |
| --- | --- | --- |
| `author_way: coding-harness` | a strong model in a coding harness: `author: claude`, with `author_model` | it is given the goal, the limits and what was tried before, and finds its own way. It may build, run and measure in the sandbox below, by one MCP tool, `run`. One idea for a question (`ideas`), for at most `author_minutes` (60) and `author_usd` (3, at list price) |
| `author_way: constrained-harness` | a small model, such as one on your own machine: `author: model`, with `author_url` (a server that speaks OpenAI's chat completions), `author_model`, and `author_key` (the variable that holds its key) | a program asks it one narrow question at a time: which file, which idea, which lines instead of which. The program makes the edit, sees whether the map allows it, runs the `practice`, and keeps what helps. The model runs nothing and has nothing to remember. Two ideas for a question, 30 minutes each |
| no `author` | another agent, or you | whoever has a change writes it as an offer, `{"part": "suggest", "answers": [{"name": "keep-distances", "says": "...", "p": 0.6, "because": "...", "by": "me", "patch": "..."}]}`, and `morphogen questions propose . QUESTION offer.json` puts it with the question. Commit and push that: `maintain` tries it, and opens the pull request |

**A cheap one first, and a better one when it is stuck.** With `escalate`, a second author is asked only when the first found nothing that helps, or what it offered did not
hold in the trial:

```yaml
  author: model
  author_url: http://127.0.0.1:8080/v1
  author_model: my-small-model
  escalate: {author: claude, author_model: opus, author_usd: 3}
```

1. The small model tries by itself. Four ideas in a row that did not help, or half of its time with nothing found, and it is stuck.
2. The other one has the ideas, knowing what was tried; the small one writes them, and the program measures them.
3. Still nothing: the other one gets the whole job. `author_usd` holds for step 2 and for step 3, each.
4. Still nothing: the question is yours. `maintain` says so, and tries again later, less and less often.

When an offered change did not hold in the trial, the next question about that part starts one step further up. Who gave an answer is in the question (`by`). The second author
is given the part's files, so with `claude` they leave your machine; without `escalate` a small model of your own keeps them here.

- **Another harness than Claude Code** is a command: `author: my-agent --flags`. The task comes on its standard input and its last line is the JSON that the task
  asks for. With `author_way: coding-harness`, `MORPHOGEN_MCP` names a file with the MCP configuration of the workbench.
- **`practice:`** in a part's trial names a command that measures on cases which the author may see. Without one a coding harness makes some of its own, and the constrained harness
  offers its first idea untried. It keeps any gain, however small, and builds on it. It
  offers what it has only when all of it together shows across the cases the practice prints: two or more cases better and none worse, or, when some are worse, a gain that nine in ten draws of the cases still show
  (that needs five cases). A practice that prints one number for everything cannot be checked so, and any gain larger than its two runs differ is offered. Never name the
  trial's cases there: they are what tells a real gain from a change that was made to fit.
- **The author's harness runs as you**, and only what it runs with the workbench's tool is in a container. With trials elsewhere (`trials:`), name a `sandbox` too for
  `author_way: coding-harness`.

## Which of several ways?

All of that is for small, careful changes to something in use. When the question is which of several ways to go, let it explore:

```
morphogen ask "Which way of searching finds the most?" --of search --explore by-words by-meaning
```

Each name is an option for that part in the map (docs/options.md). One author builds a whole alternative from each, `builders` of them at once (2), with new files allowed within what
the part may change. Without names, each of `ideas` authors (2) finds a way of its own. All are compared in one trial, and the best is tried once more by itself. If it holds again you
get one pull request, with what became of the others. If not you get none, and what was tried stays in maintain's clone. It takes `author_way: coding-harness`, and costs one author's
time and money for each way: name few, the most promising first.

## The sandbox

The author can only change the files that the map names, but what it writes there is run. `sandbox:` in `morphogen.local.yaml` says where:

| `sandbox:` | A change that nobody has seen yet can reach |
| --- | --- |
| `podman` or `docker` | the committed files, read-only and without `.git`; its own patch; an empty `/tmp`. Not your home, your variables, your settings, other questions or earlier runs, and no network |
| `none` | everything that you can. `maintain` says so at its start and with each step. Take out `author_way` then: a coding harness needs a sandbox |
| left out | nothing: `maintain` does not begin, and says what to choose |

`sandbox_network` (`none`), `sandbox_memory` (`2g`, with what is written to `/tmp`) and `sandbox_processes` (`256`) are for trials that need more; the time
is the trial's `timeout_s`. A network that you name is open to the change too. Your variables cannot be passed on: a trial that needs a key runs
elsewhere (`trials:`) or with `none`. The `sandbox:` at the top level of the same file is another one, the judge's. `docker` gives its containers the
real root of the machine, with few of its rights; rootless Podman gives them no more than yours, so prefer Podman.

Each command of a trial has a container of its own, so a change cannot touch how the others are measured. **What it can still do is spoil its own
measurement**, since it runs beside the script that measures it. Each of these was tried:

- *Write the script's answer for it*, or read what the script was given, such as the right answers. The script that `init` writes prevents both: it
  runs each of its two copies as a user of its own, who can read nothing else. A script of yours has to do the same: in the sandbox it is root, and may
  give a copy to user 65534 and start the program as that one. Take right answers out of the copy (`demos/intake/payments` does), or compare with what
  the program says without the change, as the sample does.
- *Work ahead*: answer all cases in the background while the first is measured. Nothing here prevents that. Give the program a copy that holds only the
  case at hand, or measure the whole and not each case.
- *Know the answers by heart*, when they are in the repository. `hide` keeps the cases from the author, which is what prevents that.

So a number out of the sandbox is safe to have, and not proof. The pull request shows the change: read it before you merge. And a container is no
virtual machine: it shares your kernel, and a hole in that is a way out.

Not built: other places than GitHub for the pull request, and Windows.
