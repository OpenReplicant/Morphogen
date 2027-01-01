# Changelog

## Unreleased

- **Many ideas are narrowed before a trial** (`morphogen questions practice`): each is a patch; all run on a share of the part's practice cases, the better half goes on to more of them, and the good ones are put
  on top of each other one at a time, each kept only if it adds something. What is left, two answers at most, goes to the trial, which has other cases and decides. What was tried is kept, and `maintain` tells it to its authors.
  In its first two uses, twelve settings of an assistant's memory took four minutes and none was worth a trial; twelve changes to a plain word search took eight seconds, and what was left
  went from 0.52 to 0.69 on questions that it had not seen.
- **`maintain` has many ideas and narrows them itself** (`ideas: 6`): each author is asked for another kind of change, and where the part's trial has a `practice` at most two go on to it. When none shows, that is said, and the
  next author is told what was tried.
- **An idea may change several parts at once** where the trial names them (`parts:`): what is measured stays one thing. For two changes that only help together, and for the test of a whole.
- **What others found for such a part** can be named (`elsewhere: {PART: FILE}`): authors are told of it as data, an answer says what it was made from (`from`), your own trial decides, and `morphogen questions back` prints
  what came of it, a few numbers for whoever wants to give them back.
- **The `automl` skill leads a search now**: who does what (the language model proposes beginnings, features, kinds of model and code; an optimizer turns numbers; a trial decides), examples divided in three before the first try, wide first and then
  narrow, the best few put together. Three pages to look things up in: `data.md` (finding, cleaning and making examples), `choose.md` (which kind of model for how many answers
  and what material, and with what) and `methods.md` (first candidates by question, tabular foundation models, what the papers measured about language models in such a search).
- **`llm-start`, an optimizer that begins with a language model's settings**: it names up to four with a reason each, and a hill climb goes on from the best of them (`morphogen tune --optimizer llm-start`). Without an answer from the model it is the hill climb alone,
  and the result says so. In a first trial it was ahead after 4 and 8 tries and not after 16.
- **A skill for making something learn** (`skills/automl`): floor and ceiling first, then what holds it back, a record to try settings on, the smallest model, and a trial whose rule is fixed beforehand and that the learner does not judge. What holds
  for one environment only goes on that environment's own page, `LEARNING.md`.
- **A map that is the configuration** (`flows:`, system layer): a file says which blocks run (a graph's changes, a board with rules, a sense, a model) and how they are wired, and what runs follows it.
  The lab's new page Live map shows events going through, and with `edit: true` changes what the file gives options for: rules without a restart, a model by starting that block alone.
  What cannot start leaves what ran, and the map says why. A block that ends is started again by itself, later each time, and takes nothing else with it.
  A sense tells one thing apart by the cheapest level that can and writes it back on the board; the page shows how often each level told it, and was right.
- **A question can explore.** `maintain` was made for small, careful changes to a system in use. Where the question is which of several ways to go,
  `morphogen ask "..." --of PART --explore OPTION ...` has a whole alternative built from each option of the map, `builders` at once (2), with new files allowed
  within what the part may change. All are compared in one trial, and nothing leaves the clone until one held twice; then there is one pull request, for that one.
- **What an author had when it was cut off is its answer.** One that ran out of time or money used to lose all that it had made. It now writes `offer.json` as
  soon as it has something better, and `authors.log` in maintain's folder says what came of each try.
- A trial that worked is not tried again before each author, for a day, while the system and the image are the same.
- **Taken out: `morphogen improve`**, with its MCP tool, its events (`event.v1`), `optimizers:` on a cell and `selection` in `morphogen.local.yaml`. `maintain` does what it did, from a
  question to a pull request, and its `escalate`, trials and lab came after it. The judge, `tune` and its optimizers stay as they were.
- **The hopper looks for what can be tried, and weighs it.** `morphogen research setup` proposes goals, questions and search words from the map, tries the
  words on arXiv and puts them right once, for a person to strike from; `research terms` tells what each word finds and what came of it. `goals:` with
  weights in `research/watch.yaml` say what a claim would be worth, and tests go by worth times chance over hours. A term may be a list of phrases that
  have to be there together. A paper that arXiv does not have as text no longer costs the day, and a claim that cannot be tried here says what it would need. The lab has a page
  Papers.
- **The attack trial with a real agent** (demos/attack-trial/cascode): a loop of Cascode with a model of 35 billion parameters. In one round 7 of 50 attacks got
  through without Cascode's guard and none with it, and all the ordinary tasks were done.
- Cascode at its #65: skills go by the standard v0.2 (one of v0.1 has to be changed and pinned again), and thinking has a limit by the kind of step.
- Cascode at its #64: its page Today can list what waits for a person's yes in the lab, and what was said is in memory two seconds later.
- **Programs beside containers** (system/docs/actors.md). `services:` takes the place of `containers:` and runs both by the same rules: kept running or by
  turns on the GPU, watched, started again later each time. A program ends with all that it started, also when Morphogen is killed, and may have a limit
  on its memory. **How far a part is trusted says where it may run**: a service is not trusted unless said otherwise, then only a container will do, and a
  description that takes its wall down is refused. A health check may be HTTP, Postgres, plain TCP or a template of one's own, and `Morphogen.Cell.Service.call/3`
  passes a request on the same way. How something is run is a driver (`Morphogen.Driver`). No part of it needs root.
- **Fewer checks on a pull request, and each says something.** The judge runs only when the toy it judges changes (it had judged nothing else). Its
  verdict is still required, so everything else waits for the owner's approval as before. The Elixir tests are in the `tests` workflow and run once, not twice. main's red team stops at once when `tests/` is unchanged. Two workflows that had done their one job are gone.
  The suite in Podman runs on three machines and leaves out the files that start no candidate, which `suite` has run.
- **`judge.yml`, read as somebody who may open a pull request from a fork.** Each of these let one through, or let out what was private, and has a test now:
  - a protected path or a file of the rules with a letter outside ASCII, a quote or a backslash in its name (`.github/workflows/é.yml`) was passed
    as "not judged", since git writes such a name in another way. A name with characters that do not print is not judged at all;
  - a folder in the cell with `HEAD`, `objects/` and `refs/` and a `config` of its own made the judge mount any folder of the machine into the
    candidate's container, the held-out answers with it;
  - a process that a run left behind could write a second measurement after the real one, and work done by such a process was not counted;
  - a settings file made a link to one of the operator's was read by the judge, and what is in it could reach the log. So could the held-out answers, out of what a
    failed scorer said;
  - what a run printed could be a command to GitHub's runner, and a file's name could be Markdown in the summary;
  - a submodule was passed without a word that nobody had seen what is in it; a compiled module (`json.pyc`) could stand in for a standard one.
- **`judge.yml` judges only pull requests into one branch** (`base-branch`, by default the repository's default branch): a status belongs to a commit, so a verdict against
  another branch counted too. Secrets are passed by name and not with `inherit`. docs/judge.md says how to set it up where strangers open pull requests.
- The site's `css-what` and `domutils` are at versions without known flaws.
- **What is unsafe, from the map** (docs/security.md). `morphogen security` checks Meta's Rule of Two: which agent reads strangers' text, has private data and
  acts outside. A part says it with evidence in the new field `spec.morphogen.rule_of_two`; what it does not say, or cannot show, is not known. It also reads
  what scanners wrote as SARIF 2.1.0; it runs none. `compare` fails on a new finding, and `ask` makes questions, which no author is asked about.
  `map.json` has `security` on each part, and the lab's map shows it.
- **A proposed change that brings such a finding is refused**, as when it deletes the words that show why a part is safe.
- **A trial that attacks an agent** (demos/attack-trial): strangers' text that tries to steer it, scored on what got through and on what work was left, with
  a guard as the variation point. An attack that was stopped is kept as a proof, for the judge's tests and for the trials of other parts.
- **A conversation can be described in a file** (`Morphogen.Cell.Session` takes a function that gives its options, such as `Cascode.Environment.conversation/1`), so that
  it is changed on Cascode's page `Design` and started again with what the file says. Cascode is at its #62, with a guard against orders in strangers' text.
- **The design and the docs say what holds now.** BRIEF.md is rewritten to what Morphogen is and decides. PLAN.md is gone, with the references to
  its phases. The draft artifact format (docs/artifacts.md and the schemas of map, catalog, blueprint, search space and artifact), which nothing
  read, is removed: the map in Backstage files, `map.json` and the options do this. git's history holds them.
- **One function builds the command line of Claude Code** (`morphogen/claude.py`); each caller's flags are as before and written out in a test.
- **README** has a picture of the lab, and its "Not built yet" says how far `maintain` has been run.
- **The system map can be picked from** (the lab's page "Map"). Each part says how many settings and options it has, and shows them beside the map
  when it is chosen, with links to what it uses. It is laid out in order, as a web or in rings. It is drawn by G6, which comes with `cascode_web`.
- The lab no longer says "1 minutes ago".
- `docs/hardening.md`: what must hold before a release against attackers from outside, and the checks planned for any mapped system.
- **Options for each part** (docs/options.md). `morphogen options` lists what could fill each part and role, its ranges, and whether each option is
  found, in trial, adopted or turned down; the lab has a page "Options", and `map.json` carries the list (`options`, `roles`).
- **A search for options.** `morphogen options find PART` asks GitHub, Hugging Face and npm (and GitHub releases, deps.dev and PyPI for facts) for
  words of the part only, and writes candidate files with licence, version, date and a quote for each fact. `maintain` does it for one part a day
  with `options: true`, and offers them as a pull request; off by default.
- **New fields** of `spec.morphogen`: `search` on a part or role, and `version` and `date` on an option.
- The system layer is on Cascode with environments: what a loop senses, may do and forgets, in one file.
- **Funding is out of the research queue**: `research/funding.yaml`, its part in `rank`, and the price and the "fund this" link on the site.
  `queue.json` has no `currency`, `cost_money`, `pledged`, `received`, `funded_fraction`, `funding_source` or `ready` any more.

## 0.11.0 (2026-12-24)

Morphogen looks after a system, from a map to a pull request, with a system layer and a lab.

- **From the walk through docs/start.md:** `morphogen init` says to take out `author_way` beside `sandbox: none`, which stopped `maintain` before; the
  page tells to `git pull` after a merge, and shows a program in C with an image of its own.
- **`morphogen distill`** (docs/distill.md, the `distill` skill). Leads an agent or a person through handing one decision of a skill to something cheaper, in
  seven steps from the decision to its checks in use; says what is missing, refuses a step before its time, and keeps the held-out cases for one trial, which
  is a question of `morphogen questions`. A trial can now say under which names its commands print what is measured (`reads`).
- **The research hopper** (docs/research-loop.md). `morphogen research day ROOT` watches arXiv for your system's open questions, reads a few papers, keeps
  what they measured as claims whose quotes are checked against the paper, and writes a test for each claim that a part of the system can try. `maintain`
  does it once a day with `research:`, tries the waiting tests when nothing is broken, and writes what came of it on the claim. Papers are read by a model
  without tools, and the author of a change gets the checked claim, never the paper. The site shows papers, claims and tests (`hopper.html`, a feed and
  `hopper.json`). `publish:` pushes the list to a branch of its own; off by default.
- **An evidence claim may carry `outcome.result`**, the numbers of a trial, in place of `outcome.observed`. arxiv.org pages are asked for 15 s apart.
- **What runs, in the lab** (page "Running"): the agent loops, containers, shared resources, health of what runs elsewhere, measures, and what changed
  lately, as the system layer has them at that moment.
- **The lab's page of changes** gives the gain of the second trial, where there is one, not the flattered first. Before a status is there, it says
  where the file has to be. docs/run.md starts the lab alone, from the system layer's image.
- **A chance of exactly 60 % was counted in two bands** of `morphogen.questions scores`. The totals were right.
- **What people say of answers counts** (`Morphogen.Cell.Session`): Good and Bad are events of the cell, `cell.outcome`, so a KPI can count wrong answers. Those of the
  last month are told again after a restart.
- **The map as a file.** `morphogen maintain` writes `map.json` beside `status.json`: parts, what may change in each with its value now, and how they
  are joined (system/README.md).
- **A first run for a system that is not ours** (docs/start.md, demos/first-run). `morphogen init` writes a map with one part, a trial and the settings, each
  with comments, and says what is missing; it overwrites nothing. `morphogen ask` asks a question of your own; `morphogen questions` has the single steps, with
  `try` to see that a trial works.
- **An installed Morphogen needs no checkout** for `maintain`, `questions` and the research commands: the package carries `schemas/`. `morphogen --version`
  says the commit. `maintain` says at once when `origin` or `gh` is missing.
- **One thing to start.** The system layer runs `morphogen maintain` on a timer (`maintain:` in the system's configuration, off by default): logged, on the live
  map, an event for KPIs, ended after a limit, and gone with its children when the BEAM ends. One image holds both (`Containerfile`); docs/run.md says how to
  run it, in a container or on the host.
- **The system layer alone** is a target of the Containerfile (`--target system`, 45 MB), for a system that runs `maintain` elsewhere or not at all.
- **The lab** (`page:`, system/README.md): pages in Phoenix LiveView, as in Cascode and Graphboard, that show what is in trial, the questions, the changes and what
  they gained, how good the predictions were, the system's map with what stops when a part does, and every setting that may change. It reads `status.json`
  and `map.json`, which `morphogen maintain` writes in its folder.
- **From a spec to a map with goals** (docs/from-a-spec.md, demos/intake). The map skill takes a spec, or a system without documents, to a map in which each part has a
  purpose, a measurable goal, what may change and a trial, or what one would need; what is open is a short, ordered list of questions. `spec.morphogen` takes `goal`
  and `no_trial`; assumptions go in `morphogen.dev/assumptions`. `structure check` and `status` say what each part lacks, and report a goal's number that no quote
  or assumption has. `morphogen structure kpis FILE` writes the system layer's KPI file from the goals. `status` no longer asks for a `run` where a trial exists.
  A target nobody knows may wait: an assumption that begins "No target" says why. The skill ends with a message to the person in their own words.
  `morphogen questions --help` works, and `structure_check` over MCP returns each part's four things and the questions in order.
  The goal reaches the work: the author is told it, a trial that does not say `measure` or `better` takes the goal's, and a missed target's question names its part.
- **Trials that run here run in a sandbox** (`sandbox:`, `sandbox_image:` under `maintain:`): a Podman or Docker container for each command, without a network or
  anything of yours. `none` has to be said; a setup that has no `trials:` has to choose. `morphogen init` writes the setting, and a script that runs each copy as
  a user of its own, with `BUILD` for a program that is built first. What a change can still do to its own measurement is in docs/start.md.
- **Podman is never called with only one of HOME and XDG_RUNTIME_DIR the user's own**, which broke the containers that the user had running. The judge's private runs
  without a container have their own runtime folder (`runner.py`).
- **Two ways to have an idea** (`author_way:`). `coding-harness`, for a strong model: Claude Code, or another harness, finds its own way, and builds, runs and measures in the
  sandbox by one MCP tool (`morphogen/bench.py`), within `author_minutes` and `author_usd`. `constrained-harness`, for a small one
  (`author: model`, `morphogen/constrained.py`): a program asks a model of any OpenAI-compatible server one narrow question at a time, makes the edit, tries it on the part's
  `practice` and keeps what helps, however little; what it offers in the end has to show across the practice's cases, not in one alone. `author: claude` takes the first where there is a sandbox; `author_model` names the model. What judges a change is the same for both, and for somebody outside, whose
  change `maintain` carries on without an author (`questions propose`). A trial's `practice` measures on cases that the author may see.
- **A second author when the first is stuck** (`escalate:`). A small model that finds nothing gets its ideas from a stronger one, and writes and tries them itself; then the stronger
  one gets the whole job; then the question is yours. After a change that did not hold in the trial, the next question about that part starts one step further up.
- What a small model was asked is kept with what came of it (`asked/` in maintain's folder), as examples for something cheaper that could answer.
- The pull request says how many lines a change has.
- A question that a person asked no longer waits for `author_every_h`. `maintain` and `questions run` write their lines at once.
- **The README describes the product.** Morphogen looks after a system: map, run and watch, propose, try, offer as a pull request. The case for the judge is now
  docs/why-a-judge.md, and the command list is in docs/judge.md. BRIEF.md has a dated note: "it proposes nothing and starts no work on its own" no longer holds
  for Morphogen as a whole; it still holds for the judge.

- **`morphogen maintain` looks after a whole system.** One at a time it carries a question from a missed target (a work item of the system layer) to a pull
  request: an author, such as Claude Code with file tools only, proposes changes to one part; the map says what may change, the part's own trial measures, and what
  held is put in. It works in a clone of its own, merges nothing, and starts the next once a person has decided; a closed pull request is a no. A step that
  was cut off is taken up again, and no trial is started twice. Settings: `maintain:` in `morphogen.local.yaml`. Off until it is started, and without an
  author it asks nobody.
- **What held is tried once more, alone, before it is offered.** Intervals now take in what a whole run shares, not only the spread over cases: before, two
  changes that do nothing gave one that held in up to 36 questions of 100. `keeps` can have a floor (`at_least`), against many small losses.
- **Does a merged change help in use?** `maintain` asks a command of the system's (`live`) once a day, for `live_days` at most, and opens a pull request that
  takes the change back when it is worse.
- **What the author gets and gives is held closer.** `hide` has to say what it is not given (`[]` for nothing); it gets few variables (`author_env`) and no
  repository. Patches keep to the map's ranges, choices and `keep`, and delete no file. Only the question's own files and its change are pushed.
- **`morphogen/verdict` says who has to act.** Failure is worse, or broke the rules; pending is a person's decision; error is a broken judge. None of them lets
  a required check through. The GitHub judge names private cases that it cannot read as the cause and never judges without them, and a pull request with
  nothing to judge no longer fails for want of them.

- **The research loop starts from questions** (`morphogen/questions.py`, `schemas/question.v1.json`, the `research-loop` skill). What is broken or
  unclear becomes a question, from a KPI's work item or by hand; each answer that could be right gets a chance beforehand; the trial and its rule are
  fixed before it runs, once, with what is there now measured twice; what failed is kept, and the predictions are scored. Fixes come first. Reading papers
  is now one step of it (`skills/research-loop/papers.md`), its commands unchanged. Any gain that is surely one holds; a least gain (`holds_if`) is for what costs something to keep. An answer can be a change, a patch (`propose`): within what the map lets
  change in a part, tried by that part's own trial, and fixed with the question. `show` and `next --json` are for a program that carries questions on. A trial can name what must not get worse (`keeps`), and a run that was cut
  off goes on. The judge does not use any of it.

- **The improve loop's author reads how single practice cases went.** It was told totals alone (a gain of 0.06), so it
  could not know what to fix. A scorer may now print `notes`, a text per case; a probe on the `search` set returns them,
  and the next attempt's task holds them (`notes`, `base_notes`). Those on the `selection` set and on held-out answers
  are dropped before any task, proposal or record. A scorer without `notes` changes nothing, and verdicts are decided
  as before. Red team: `ArchiveCheats` (two more).

- **`structure check` looks up the map's quotes** (and the MCP tool `structure_check`). Each `morphogen.dev/evidence`
  line that cites a file in the project is checked: words that are not there, words at other lines than those cited, and
  a file that does not exist are warnings; a web page, a command or another repository is counted as `unchecked`, never
  as right. Open questions (`morphogen.dev/questions`, one a line) are listed. The map skill gains what Graphboard's
  mapping skills did better: a person's words saved as given and cited by line, contradictions shown and not settled by
  the mapper, open questions kept on the map, sources read as data, one entity for one thing. The judge does not use
  any of it.

- **The improve loop keeps its versions and can build on them.** Every version a worker writes is recorded in the
  evidence log with its parent, reason and practice score, the worse ones too. `morphogen improve --archive` (and the MCP
  tool's `archive`) starts each attempt from an earlier version, drawn by score and by how few children it has (`--seed`
  repeats it), spends all of `--trials` instead of stopping at the first gain, and sends the best to the judge. A score
  counts only for the question set it was made with. `selection` beside `search` in `morphogen.local.yaml` chooses
  versions on questions their author is shown no results of. Without `--archive` and `selection` the loop runs as
  before, except: branch numbers go on from earlier runs on the same base instead of overwriting their branches; an agent
  that commits its own edits is no longer taken for one that changed nothing; a version whose run crashes or times out
  counts as an attempt without a gain instead of ending the run with an error; and the prompt asks for a last line with
  the reason. The judge is unchanged. Red team: `ArchiveCheats`. Why: in the Darwin Gödel Machine's ablation
  (arXiv 2505.22954) the archive reached 50%, always taking the best 39.7%, and no archive 23%.

- **`morphogen-mcp --tools NAME,...`** serves only the tools named, and removes the rest, so they can be neither listed
  nor called; an unknown name stops the server. For an agent that can reach the judge's HTTP port (Substrate's):
  serve it the tools it may call, and keep the verdicts for a person.

- **Held-out answers are never beside a candidate by default** (red team: `ScoreCheats`, the obfuscated path). A
  verdict, a measure or a tune whose scorer has private answers is refused on a runner that does not hide them from
  the candidate (`sandbox: none`, or `auto` with no Podman or Docker), unless the operator's `morphogen.local.yaml` says
  `unhidden_answers: true`; the catalog cannot say it. `morphogen pr --unsandboxed` sets it, since there the answers
  live in another repository the job reads after the candidate has run. A probe is not refused: it reads no answers.

- **The author's .git cannot choose the rules or run as the judge** (red team: `GitCheats`, found by Substrate's
  analysis of 2026-12-17). The trunk is the branch `refs/heads/TRUNK`, never a tag, a `.git/main` file or another ref
  of that name; a base or candidate named like a branch is that branch first. Every git call the judge makes in a
  project runs with hooks, the file monitor, the commit-graph file, replace refs and grafts off
  (`morphogen/gitsafe.py`), and the judge's worktrees are written from the commits' bytes, not checked out by git, so
  no hook, smudge filter or attribute of the author's runs. Before, a tag or a file named `main` made the judge read
  the author's rules, and a `post-checkout` hook, a smudge filter or `core.fsmonitor` ran as the judge.

- **The improve loop, and events as its live trigger** (8g, 8u). `morphogen improve cell:NAME` (and the MCP tool
  `improve`) uses only the optimizers the cell approves (`optimizers:`, read from the base; none is a refusal),
  probes on the `search` set (a cell with held-out answers and no `search` set is refused), sends the best to the
  judge once and writes a proposal file with the verdict's evidence seq. `morphogen improve --events FILE` reads
  `event.v1` lines a component writes (schemas/event.v1.json, docs/contract.md), routes each signature by
  `--rules` and then `--router CMD` to a cell and an approach, and runs the loop where the cell approves it.
  `tune` records `prior_from_evidence` when the selector was primed with it.
- **The worker approach.** `worker` in a cell's `optimizers:` lets `morphogen improve` (and an event routed with
  approach `worker`) have an agent edit the cell's files: attempts on branches from the base, each probed, the
  probe's diagnostics fed to the next, the best judged once. `--worker CMD`; default Claude Code (sonnet), file
  tools only. A missing or bad rules file is now a `morphogen:` error, not a traceback.
- `improve --events`: a diagnosis naming a cell the catalog lacks (or any other refusal) is recorded for that
  signature and the rest still run; it used to stop the batch. Found on the harness's first trial (below).
- **First trial on an outside cell** (the Dual-Process Harness's `s1pair-harness`, 2026-12-08): a planted bug that
  broke 40% of episodes, its `harness_error` events, rules to the cell, the worker (sonnet) fixed it on the first
  attempt (probe +0.5). The judge failed it on 10 held-out seeds (3 wins, 7 ties, p 0.125) and passed it on 40
  (17 wins, 0 losses, p 8e-6): a fix that touches a fraction of cases needs a set sized for that fraction.

- **A set too small to pass is refused** (8r). At a verdict's alpha a one-sided sign test needs at least
  log2(1/alpha) groups that all win (7 at 0.01, 9 at 0.0025). After the first measured round the judge counts the
  base's groups of cases; with too few it refuses the set before any comparison, says how many it needs, and
  records no verdict, so the set's budget is not spent. Counted from the base only, so a candidate cannot move
  it; probes are not refused. `status` notes the minimum for each scored cell with held-out answers. A cell
  judged on a few documents that failed before is now refused instead.

- **A score that never varies is not evidence.** A scorer without `per_case` on a fixed held-out set gives the
  same score every round, so the sign test over rounds counted reruns: with a small bar, a gain on one case of
  34 passed. The judge now refuses to pass a candidate on a scored metric that was the same every round on both
  sides and has no `per_case`, and says to print it. A constant loss still fails. Scorers that print totals only
  and are deterministic must now print `per_case`; the demos' scorers do.

- **Evidence as a file, and anchors** (8o). Every record also goes, one line each in seq order, to
  `evidence.jsonl` beside the log or `evidence_file` in morphogen.local.yaml, for a mapper to read;
  `morphogen evidence --export FILE` writes it anywhere. A log rewritten from an edit to its end passes the
  chain check, so `--head` gives an anchor to keep elsewhere and `--verify --against SEQ:HASH|COPY.jsonl`
  checks the log against it.

- **The web UI is gone** (`morphogen ui`, `ui.py`, `ui.html`). A person's decisions are made in pull
  requests, setup in the terminal, and data in files; `status` and `evidence` read what the UI showed.
- **A cell cannot change what judges it** (8e). A cell whose `change` covers a file its `tests`, `run`,
  observer or interfaces' tests name is refused on the base, and `status` reports it, since those run in the
  candidate's checkout. `runs_what_it_changes: true` exempts the workload, never the tests.

- **`morphogen intake doctor`, and a setup guide** (8f, docs/intake.md). Checks the intake from both sides:
  as the author, that the judge is another user you cannot reach, that the script is root's and runs only
  `intake judge`, and what sudo lets you run as the judge; as the judge, its home, request, clone, answers,
  install and rootless Podman store. A password sudo rule is reported for a person to check: an agent can use
  it while the password is cached.

- **Morphogen judged by its current judge** (8t). A `tests` workflow runs the suites and main's red team on
  every pull request; the dogfood GitHub judge moves from the rebuild-8 judge to the current one, judging the
  cell `topwords` in the root `catalog-info.yaml` and refusing the judge's own paths. On GitHub the verdict
  budget cannot hold (each run's evidence log is new): README's limits.

## 0.10.0 (2026-12-06)

The first public release of rebuild 7: the judge, the loop around it, and the GitHub judge that reads the catalog.

**The judge.** Scores a candidate commit against a base by the base's rules: measurement outside the candidate,
paired rounds with a sign test (A/A: identical code passed 0 of 12), held-out answers given only to the base's
scorer, default deny on what a cell may change, neighbours' interface tests and the system guard. Every verdict goes
into a hash-chained evidence log. The red team (`tests/test_redteam.py`, 94 tests at this release) must keep
failing every cheat in it.

**What a verdict means, made to hold (phase 8, 2026-12-06).**
- *The base is on the trunk* (#117, #119). The rules come from the base commit, and the caller named it, so an
  author could commit weaker rules on a branch and be judged by them. A verdict is now taken only against the
  trunk or a commit on it, and the trunk's name is the operator's (`trunk` in `morphogen.local.yaml`, default
  `main`); the catalog may no longer name it.
- *Verdicts across cases* (#120). On a fixed held-out set a deterministic score is the same every round, so the
  sign test over rounds measured rerun noise: a gain on one case of 34 passed. A scorer may now print
  `per_case` (an id, a group such as the document, a value), and the judge tests across groups. No case or its
  value reaches a verdict or the evidence log.
- *A verdict budget per held-out set* (#123). A set serves a fixed number of verdicts (default 5), each at its
  share of the alpha (default 0.05 in all), and is then spent. Copying or moving the set does not reset it.
- *A run's output* (#121): only a literally last JSON line is taken as the run's report; a JSON line followed
  by a closing line stays output.

A/A after each change to the statistics: identical code passed 0 of 12, on the timing sample and on the
per-case sample.

**Ways in.**
- `morphogen judge`, `change`, `measure`, `tune`, `status` on the command line, and an MCP server with 13 tools.
- `morphogen request`: one document in, one verdict out (#78), for a system outside this repository.
- `morphogen intake`: the judge held by another Unix user, so the author cannot read the answers (#83).
- `morphogen pr` and `.github/workflows/judge.yml`: a pull request judged on GitHub Actions by the catalog on main
  (#106). It ran live for the first time on 2026-11-27, in a throwaway pull request on a fixture catalog: an honest
  change passed and a widened `change` was refused (#107).

**Cells and the map.** Cells are Backstage entity files (`catalog-info.yaml` and its Location targets), with
`spec.morphogen` on the entities (#102, #103; schema `schemas/morphogen-spec.v1.json`). Morphogen works on cells;
a mapper builds the map, and the two share files only (`docs/contract.md`, #122; mapkit is the recommended
mapper). The skills `map`, `catalog` and `research` still ship here and move to the mapper as the contract says.
Skill `morphogen`; agents `worker` and `reviewer`. Optimizers: grid, random, hill-climb with restarts,
annealing, Optuna and GEPA (optional extras), and the selector.

**Systems where they run.** Env values from a file outside the commits, services from a fixed image on an internal
network, and model calls counted at a gateway by the operator's meter (#79, #80).

**Demos.** `fernhill` (an engagement on a made-up firm with the kit alone, #104) and `research-loop` (evidence claims
from papers and from MetaSoar's own trials, as data, #105).

**Known limits.** See README, "Limits". In particular: on GitHub the held-out answers share the runner with
candidate code, and only the container keeps them apart. The dogfood caller (`.github/workflows/morphogen.yml`)
still pins the rebuild-8 judge (`b921c9b`). Against an agent running as the operator's own user, nothing on one
machine holds (it can read `morphogen.local.yaml` and the answers): use `morphogen intake` or GitHub for verdicts
that admit a change. The adversary, the drop-in improve loop and the evidence export (PLAN 8g to 8o) are not
built yet.

**Versions.** The Python package and the Claude Code plugin are both 0.10.0. The package was 0.8.0 and the plugin
0.9.0 before.
