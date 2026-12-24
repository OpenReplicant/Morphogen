# From nothing to the first pull request

`morphogen maintain` takes a question about your system, has somebody think of changes, measures each against what is there now, and opens a pull request
with the one that is surely better. It merges nothing. This page does that once on a small sample, then on a program of yours.

**You need** Linux or macOS (tried on Linux only), git, Python 3 as `python3`, [uv](https://docs.astral.sh/uv/), a GitHub account with
[gh](https://cli.github.com) signed in (`gh auth login`), and somebody with ideas: Claude Code 2.1.248 or later, signed in, or a command of yours.
Claude Code is sent the files of the repository, and uses your subscription.

## On the sample

Install Morphogen and take the sample, a program that finds the word that was meant for a misspelled one:

```sh
uv tool install git+https://github.com/OpenReplicant/Morphogen
git clone --depth 1 https://github.com/OpenReplicant/Morphogen morphogen-source
cp -r morphogen-source/demos/first-run spelling
```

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
| `morphogen.local.yaml` | your settings: who has the ideas, and what is kept from them. Never committed |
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

Then let it work. The author is asked twice, and each idea is measured in five rounds; the trial itself takes under a minute here:

```sh
morphogen maintain
```

It ends with the address of a pull request: the change, a table of what was tried with its gain, and the runs. If nothing was surely better, the pull request
only keeps what was found. Merge it, or not; until you do, `morphogen maintain` waits. After that, ask the next question, or leave
`morphogen maintain --every 30` running.

## On your own program

Run `morphogen init` in the top folder of its repository, in the same way. What to know:

- **At least five cases**, in a folder of their own, which is then kept from the author. With two to four, nothing can be shown to be better.
- **Another measure**, such as right answers: leave out `--run`, and write the trial. It is a command that is given `now` or a patch, and ends with
  `{"cases": {"a": 0.8, ...}, "keeps": {"a": 1, ...}}`. The script that `init` writes is one to begin with; any language will do.
- **Only what is committed counts.** The trial runs in a fresh copy: a virtual environment or data that git does not hold is not there.
- **The trial runs the changed code on your machine, with your rights.** The author can only edit files that the map names, but what it writes there is run.
- **`morphogen init` again**, with nothing after it, says what is still missing. It never overwrites a file.
- `catalog-info.yaml` was there already? `init` leaves it, and prints what to add.

Not built: other places than GitHub for the pull request, and Windows.
