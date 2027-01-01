# The research loop: ideas from papers and from what is broken, tried on your own system

It watches arXiv for what your system's open questions need, keeps what a paper measured as a claim with a quote that was checked against the
paper, writes a test of it for one part of your system with its chance said beforehand, and, with `morphogen maintain`, tries it and offers
what holds as a pull request. It is young: see "What is missing".

## What to look for

A search begins with what can be tried, not with a subject: a paper is of use when what it measured can be tried on a part of your system, for what a
trial costs you.

```sh
morphogen research setup ROOT --author claude    # proposes it from the map, tries the words on arXiv, puts them right once
morphogen research terms ROOT                    # later: what each word finds, and how many tests came of its topic
```

`setup` gives a model the parts that have a trial (what may be changed, what is measured, how many hours it takes, what was tried), the roles and the
goals, and asks for questions that such a trial could answer; then for words. Each term is then asked of arXiv for the last 60 days, and the counts and
newest titles go back to the model, to put right what finds nothing or something else. The result is `research/watch.proposed.yaml`, which nothing
reads: strike what is off, and make it `research/watch.yaml`. Goals that you wrote stay as they are.

A term is a phrase, or a list of phrases that all have to be there. "Harness" alone found 1,215 papers in 60 days, robots and chemistry among them;
"tool output", "tokens" and "agent" together found 10, most of them about it (2026-12-25).

**Goals** say what a claim is weighed by:

```yaml
goals:
  - {name: right-answers, says: at most two answers a week are called bad, weight: 5, because: a wrong answer costs more than a slow one}
  - {name: fast-answers, says: half of all answers come within 60 seconds, weight: 3}
```

For each claim the model says which goals it would bring nearer if it held here, by `little`, `some` or `much` (0.2, 0.5 and 1), and why. A program works
out the rest: a claim's **worth** is the share of all weights that it serves, and tests go by **worth times chance over hours**. The weights are yours,
the model that weighs a claim does not see them, and one that you change counts at once, for claims that were read before too. This settles the order alone: whatever its worth, a claim
changes nothing before its trial. A claim that no trial here can test keeps its worth and what it would `need`, so the list also says which setting or
trial would be worth adding.

## A day's run

```sh
morphogen research day ROOT            # ROOT: a repository with a map (catalog-info.yaml) and research/watch.yaml
```

| Step | What happens | Model |
| --- | --- | --- |
| watch | one search of arXiv's API for each topic of `research/watch.yaml` (its terms and categories), over the last 30 days | no |
| choose | from the new papers' titles and abstracts, those are picked whose method could be tried by changing what your parts let be changed; more than are read, since arXiv does not have each as text | yes |
| read | the first `papers` (3) a day of these that arXiv has as HTML, as text; the model writes down at most four claims of it | yes |
| check | a claim is kept only if its quote is in the paper's text, its role is on the map and it fits [the schema](../schemas/evidence-claim.v1.json) | no |
| test | for a claim that bears on a part with a trial and something that may change: a question file with the change in words and its chance. A claim that cannot be tried here keeps the reason, and what it would need. A method tried on that part is not asked again while the conditions are the same | yes |
| list | `research/hopper.json`: topics, papers, claims and tests. No abstract; of a paper's words only the checked quotes | no |

A paper is read once. A run that was cut off goes on when it is called again, within what is left of the day's `papers`, `usd` and `minutes`.
With no model named it watches and writes the list, and reads nothing. The settings are in `morphogen.local.yaml` under `maintain: research:`;
`morphogen/hopper.py` lists them with their defaults. By hand the model can be named on the command line:

```sh
morphogen research day ROOT --author claude --author-model sonnet --usd 1
```

`research/watch.yaml` names the system and what to look for:

```yaml
system: system:default/NAME
conditions: one local model of 8 billion parameters on one GPU      # what a claim's conditions are compared with
against: [resource:default/the-model, resource:default/the-gpu]     # the map's entities of those conditions
topics:
  - name: shorter-context
    question: How much of a tool's result must a model read?
    roles: [context-management]                                     # roles on the map (Components of `type: role`)
    terms: [context compression for agents, tool output truncation]
    categories: [cs.CL, cs.AI]
```

### With `maintain`

```yaml
maintain:
  author: claude
  hide: []
  sandbox: podman
  research: {papers: 3, usd: 2}      # off unless this is there
```

Once a day `maintain` does the run in its own clone and keeps claims, papers and tests beside it (`.morphogen/maintain/research/`). **It pushes
none of it by itself.** When nothing is broken and nothing else can go on, it takes the best waiting test: the author gets the change in words
and the checked claim, never the paper's text; the part's own trial runs; what holds is tried once more; then comes the pull request, which
names the paper with its link, and holds the claim with what came of it. At most one new test is given to the author in `author_every_h`.
What came of each question is written into its claims: replicated, did not transfer, or not settled, with the numbers. The chances said
beforehand are scored (`morphogen questions scores ROOT`).

A test from a day's run by hand is a question file in `ROOT/questions/`, not yet registered; commit it to have `maintain` carry it on.

To publish the list, name a branch: `research: {publish: hopper-data}`. `maintain` then pushes `hopper.json`, the only file there, when it
changed. A page can read it from that branch with no pull request a day. It is off by default, and then nothing leaves the machine.

## Papers are somebody else's text

A paper can hold text that is written to a model. What stands against it:

- The model that reads it can only answer. Claude Code is called with no tool, no MCP server, none of your settings or memory, its own system
  prompt and an empty folder; a model server is only sent text. A command of your own as `author` under `research:` is the exception: it runs
  as you, in an empty folder, so name only one that has no tools.
- The paper's text is between two lines that it cannot write itself, and the model is told that it is data.
- Of the answer only the named fields are taken, cut to length and without markup. A quote that is not in the text refuses the claim.
  Nothing from a paper is run, and no code of a paper is fetched.
- The author of a change gets the claim, marked as data, not the text, and its copy of the repository has no `research/` and no `claims/`.
- The change is bounded as every change is: only what the map lets that part change, tried in the sandbox, merged by a person.

The model that writes the tests also sees the files that a part may change, so that it can say what to change. A paper that talks it into
copying them would put their words into a test and into `hopper.json`. Before naming a `publish` branch for a private system, consider that.

What this does not stop: a claim can have a true quote and a statement that says more than the paper does. Nobody has reviewed a claim until a
person has. A title can say anything. A page that shows `hopper.json` has to treat every string in it as text, not markup.

## arXiv's rules

[Terms of use of the API](https://info.arxiv.org/help/api/tou.html): one request every three seconds, one connection at a time; titles,
abstracts, authors and identifiers are CC0 and may be shown; papers themselves may not be served from anywhere else without the permission of
their licence; nothing may look endorsed by arXiv. [robots.txt](https://arxiv.org/robots.txt) asks for 15 seconds between requests of
arxiv.org's own pages, and [bulk download](https://info.arxiv.org/help/robots.html) is not permitted. Morphogen keeps both pauses, sends a
User-Agent that names the project and nobody, asks a host of arXiv nothing more in a run once it answers 403 or 429, keeps paper text in a cache outside
the repository, and links each paper's abstract page. (Read on 2026-12-24; the terms say the limits may change.)

## Questions first

The loop starts from what is broken or unclear in your system, and papers are one place where answers come from.

    something fails or is unclear -> a question -> answers that could be right, each with its chance -> a trial with its rule -> what came out, kept

- **A question** is a file, `questions/NAME.yaml` ([schemas/question.v1.json](../schemas/question.v1.json)), kept by `morphogen/questions.py`. A KPI's
  breach, which Morphogen's system layer writes as a work item, becomes one by a command.
- **Order**: a trial that is under way, then fixes, then what is not understood, then improvements; within these by worth (hours a month), times the
  chance that an answer tried is right, over the trial's hours. Tests from papers wait behind all of these, by worth times chance over the trial's hours.
- **The trial is fixed before it runs** (`register` keeps a hash of the question, the answers, their chances and the rule), it runs once, and what
  is there now is measured twice, so that the noise is known. A trial can also name what must not get worse (`keeps`). An answer holds only when
  the whole 95 % interval of its gain is above nothing, or above the least gain that was asked for; the interval is the wider of two, over the cases
  and over the runs.
- **An answer can be a change**: a patch to one part, no wider than the map lets that part change, tried by the part's own trial
  (`questions/trials/PART.yaml`). So whoever has the idea says neither how it is measured nor when it holds.
- **Many ideas** are narrowed first, by `morphogen questions practice ROOT PART IDEAS.json` (`morphogen/practice.py`): all on a share of the
  part's `practice` cases, the better half on more of them, and the good ones put on top of each other, one at a time, each kept only if it adds something. At
  most two answers are left for the trial, which has other cases: all that stayed together, and the best one alone. The trial's file says how:

  ```yaml
  practice: RECALL_SET=practice sh questions/trials/recall.sh    # its cases are not the trial's
  shares: [0.4, 1]                                               # it takes that share of them from MORPHOGEN_SHARE, always the same first ones
  parts: [assistant-prompt, chat-model]                          # an idea may change these too, alone or together with the part itself
  ```

  With `parts` what is measured stays one thing, and what may change to get there is larger: a memory that writes other notes and a prompt that reads them are one idea. Give
  the trial of a whole assistant the parts it is made of, and an idea may touch any of them. The ideas can come from anybody: with `ideas: 6`, `maintain` asks its author six
  times, each time for another kind of change (something done otherwise, added, taken out, another method for the whole, several places at once), and narrows them this way.
- **What others found** (`elsewhere: {PART: FILE}` of `maintain`): authors are told of the entries of an open round of research on such a part, as data. One that builds
  on an entry says so, your own trial decides, and `morphogen questions back ROOT QUESTION` prints whether it held here: a few numbers, for whoever wants to give them back.
  So a project takes from a larger body of research only what it needs, and what it gives back is a by-product. Nothing is fetched or sent by itself.
- **`morphogen maintain`** runs all of it, one question at a time, up to a pull request that a person merges (`morphogen/maintain.py`). Closing it
  is a no. What held is tried once more, alone, before it is offered. After the merge it can look whether the change helps in use (`live`).

What two changes that do nothing, and one that does something, come to, in 100 questions (`answer` on simulated trials of ten cases, with noise in each case and in each run as
a share of what is measured; 500 questions for each number on the left, 300 on the right):

| Noise: case, run | Rounds | One of two idle ones holds | and once more | A real gain of 5 % is found, twice | 10 % | 20 % |
| --- | --- | --- | --- | --- | --- | --- |
| 10 %, none | 1 / 3 / 5 / 8 | 2 / 3 / 4 / 4 | 0 / 0 / 0 / 0.2 | 0 / 16 / 53 / 79 | 1 / 91 / 99 / 100 | 10 / 100 / 100 / 100 |
| 10 %, 5 % | 1 / 3 / 5 / 8 | 3 / 5 / 6 / 5 | 0 / 0 / 0 / 0.4 | 0 / 5 / 10 / 16 | 0 / 25 / 66 / 88 | 2 / 92 / 100 / 100 |
| 5 %, 10 % | 1 / 3 / 5 / 8 | 3 / 4 / 4 / 6 | 0 / 0.2 / 0 / 0.4 | 0 / 1 / 1 / 5 | 1 / 7 / 14 / 29 | 2 / 40 / 82 / 98 |

So one round finds next to nothing, three are the fewest that are of use, and where runs differ much more rounds help and more cases do not. Both trials have the same cases: a change that is
better on those and not on others is not told apart.

## One step at a time

The steps of a day can also be done one by one, by a person or by an agent with the [research-loop skill](../skills/research-loop/SKILL.md):
`morphogen research watch | triage | fetch | catalog | steer | rank | check` (`morphogen/research.py`). `morphogen site build` makes a static
site of a project's claims (`site/README.md`).

**Steering** (`steer`) reads GitHub issues of the repository; `morphogen site` opens them with prefilled links. A `research-action:` line in the
body (`prioritise`, `reject`, `dispute`, `question`, `propose-role`, `propose-option`), a `research:*` label or a title starting `[research:...]`
says what is wanted, and a `research-claim:`, `claim:`, `paper:`, `role:` or `option:` line says of what. Only issues of the repository's owner,
members and collaborators are applied. A day's run does not read issues; `.github/workflows/` can run a session on a schedule
(`skills/research-loop/research-session.yml`).

## Where evidence claims live

A claim is a file of its own ([schemas/evidence-claim.v1.json](../schemas/evidence-claim.v1.json), a draft). It is
not part of the option's `spec.morphogen`. Each file is shaped like a Backstage entity of a custom kind
(`apiVersion: morphogen.dev/v1alpha1`, `kind: EvidenceClaim`). It names the option in `spec.about` and the role in
`spec.role`. The option lists its claim files in `spec.morphogen.evaluation.evidence`, as the `catalog` skill already
does for a trial's output. Claim files are never `Location` targets of the judge's catalog. Why:

- **Claims change on a different clock.** A claim's status moves from predicted to replicated each time a trial
  lands, and claims are added as papers are read. Every catalog file is a rule file, read from the base commit, and
  an option rarely changes. Keeping claims out of the catalog keeps the rules stable. Default deny still keeps
  candidates out of them, since a claim file is named in no cell's `change`.
- **`spec.morphogen` is the code's contract.** Its schema matches the fields the judge loads, and a test keeps the
  two equal. Claims would add a nested structure the judge never reads. `evaluation.evidence` already takes a list
  of files.
- **One claim, many systems.** A claim's source, numbers and conditions are the same for every system that reads
  it. Only its status differs, so each system adds an `assessments` entry rather than a copy.
- **A trial's own result is a claim too** (`source.kind: trial`, `reporting: ours`). The paper claim it tests links
  to it from `outcome.observed`. A result that bears on several claims is then written down once.


## What is missing

- One source, arXiv, and only papers that arXiv gives as HTML (or PDF, where Docling is installed).
- The check is of the quote alone. Numbers in a statement are not checked against the paper.
- Two changes that each held, for two questions, are tried together only when somebody gives both patches to `questions practice`. `maintain` does not do it by
  itself, though they may cancel each other out.
- What others found reaches the authors of a question that is asked anyway. It does not raise a question by itself, as a paper does.
- A change that came from a paper is not attacked by itself before it is offered.
- The chance that a claim carries over, and how much it serves a goal, are the model's own guesses. Scored answers will show how good it is; nothing learns from them yet.
- A test can only be tried where a part has a trial (`questions/trials/PART.yaml`) and the map lets the change.
- Taking a change back still needs a person.

## Where it came from

A concept note of 2026-11-25 proposed the loop after one session run by hand ([demos/research-loop](../demos/research-loop/README.md)). The first
build started from papers and ranked claims by how uncertain they were; after a month it had 40 claims, 17 predictions and none scored, since
nothing ran a trial. Hence questions first (2026-12-23), and a day that ends in a test that `maintain` can run.

| Work | What it does | What it does not |
| --- | --- | --- |
| **ScholarEvolve** (Yang et al., arXiv 2609.40169, 2026) | the closest: from an agent's failures, searches arXiv, groups papers into mechanism families by topic modelling, implements them as mutations of five harness modules (tools, context, skills, memory, workflows), crosses modules over and selects on a dev set. Qwen3.5-27B on AppWorld from 49.6% to 63.6%; removing research guidance cost points at every step of the ablation; new publication windows kept improving the harness | targets the agent harness only; selection on a dev set, not by a judge the optimiser cannot edit; no persistent evidence base or prediction of transfer; vetting papers and their code for malicious content is not addressed |
| **PaperBench** (OpenAI, ICML 2025) | agents replicate 20 ICML 2024 papers from scratch | shows how hard replication is: the best agent 21% at first, ML PhDs 41.4% on a subset in 48 hours, agents weakest at running code and matching results |
| **AIDE²** (arXiv 2609.26457) | a research agent improves its own research process: seven successive improvements in an 8-day run | draws on the literature only loosely |
| replication and forecasting research | published effects overstated; prediction markets forecast replication with a correlation of 0.62 | not applied to engineering decisions about one's own system |

## Sources

- [ScholarEvolve: Learning from Research: Toward Lifelong Agent Harness Evolution](https://arxiv.org/html/2609.40169)
- [PaperBench: Evaluating AI's Ability to Replicate AI Research](https://arxiv.org/abs/2504.01848)
- [Recursive self-improvement of AI research agents (AIDE²)](https://arxiv.org/html/2609.26457v1)
- [Predicting replicability: survey and prediction-market data](https://pmc.ncbi.nlm.nih.gov/articles/PMC8046229/)
- [The puzzling relationship between multi-laboratory replications and meta-analyses](https://royalsocietypublishing.org/rsos/article/9/2/211499/96580/The-puzzling-relationship-between-multi-laboratory)
