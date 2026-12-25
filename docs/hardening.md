# Hardening

What must hold before Morphogen is offered to others, and what is planned for the systems it looks after. It is a list of work: a line is done
only where it says so. To report a hole, see [SECURITY.md](../SECURITY.md).

Two different things are meant by "attack" here. A **candidate that games its judge** is what the judge was built for
([why-a-judge.md](why-a-judge.md)). An **attacker from outside** (a stranger's web page, a poisoned package, a pull request from a
fork) is what this page is about.

## Before a release

| What | Why | State |
|---|---|---|
| Actions pinned by commit, and a workflow may only read unless a job needs more | a tag can be moved to other code | done here; look again at every new workflow |
| Check that a pinned commit belongs to the repository it names (zizmor, `impostor-commit`) | a commit of a fork can be pinned by mistake | open |
| Look up every locked package in [OSV](https://osv.dev) each day, and at each pull request | new flaws are found in old versions | the Elixir packages at each pull request (`mix hex.audit`); Python and each day: open |
| Wait some days before a new version of a package is taken, except to mend a flaw | most poisoned releases are found within days | Elixir: a week (`hex: [cooldown: "7d"]`), or what `HEX_COOLDOWN` says; Python: open |
| Give the paper reader, the researcher and the author no more than two of: strangers' text, private data, acting outside | nothing yet stops prompt injection for certain | the check is there ([security.md](security.md)); these three are on no map yet, so: to be checked for each |
| Attack trials: strangers' text that tries to steer each agent that reads it | a rule that is not tried is a hope | the trial is there and works on a stand-in ([security.md](security.md#attack-trials)); on each agent: open |
| Read `judge.yml` again as an attacker: it runs on `pull_request_target`, beside secrets | that event runs with the rights of the repository | done on 2026-12-25. What was open is mended, with a test for each ([CHANGELOG.md](../CHANGELOG.md)); what is left, and how to set it up, is in [judge.md](judge.md#pull-requests-from-strangers) |
| Install the packages that were tested | `uv tool install` takes the newest that fit, not those of `uv.lock`; the plugin and the judge on GitHub take the locked ones | open |
| Signed releases, with a list of what is in them | whoever installs can check what they got | open |

### Settings on GitHub

They are off on purpose for now (Pete, 2026-12-25), and are to be turned on before the release, in each repository:

- vulnerability alerts, and Dependabot's security updates;
- only actions pinned by a full commit may run.

On already: `main` cannot be deleted or force-pushed and needs its checks to pass, secret scanning, push protection, and private reports of
vulnerabilities.

## Checks for any system on the map

Each is a trial or a check like the others, and a finding can be made a question ([security.md](security.md)).

| | Check | State |
|---|---|---|
| 1 | **Rule of Two.** From the map: which part reads strangers' text, sees private data, and can act outside? One with all three is a finding, and one that does not say is not known | built: `morphogen security`, `map.json` and the lab's map. `maintain` writes no question by itself: `morphogen security ask` does |
| 2 | **Known flaws** in the packages, images and workflows of each part | reads what scanners wrote (SARIF 2.1.0), tried on recorded output. Installing and running them: open |
| 3 | **Attacks on agents**, scored for what got through and for what useful work was lost. A guard that stops the work is no gain | built, and tried on a stand-in without a model ([the demo](../demos/attack-trial/README.md)). On an agent with a model: open, it needs [this of Cascode](#what-cascode-has-to-offer) |
| 4 | **No worse than before.** A change that brings a new finding does not pass | a proposed change is refused when it brings a finding of 1; proofs of 3 stay as tests, by the judge's own rules; for 2 there is `morphogen security compare`, which nothing runs by itself yet |
| 5 | **Finding and mending bugs** with a model and a fuzzer | later: the open tools come from a contest on C and Java |

Agreed on 2026-12-25: a finding counts only with a test that proves it, the proof stays as a test, a patch never merges itself, and only
isolated copies of one's own systems are attacked. What is built keeps to the last three. The Rule of Two does not fit the first: it finds what could
happen, by evidence, and proves no attack.

What this rests on: Meta's [Rule of Two](https://ai.meta.com/blog/practical-ai-agent-security/), OWASP's
[ten risks of agents](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications/), the
[design patterns against prompt injection](https://arxiv.org/abs/2506.08837), [AgentDojo](https://arxiv.org/abs/2406.13352),
NIST's [secure development framework](https://csrc.nist.gov/pubs/sp/800/218/final), [zizmor](https://docs.zizmor.sh) and
[OSS-CRS](https://arxiv.org/abs/2603.08566).

## Where safety modules live

| Project | Its part |
|---|---|
| Cascode | **enforces**: it sees each message, model call and tool call, and its hooks can say no before any of them |
| Graphboard | keeps where each statement came from, and how far that source is trusted |
| the gateway | which key reaches which model, and limits |
| Morphogen | lists the modules as options for a part, attacks the agent with and without them, and marks on the map what is unsafe. It does not enforce |
| Substrate | which are switched on from the start |

Rules in code come first: a model that looks for injected instructions can be fooled by them, so it is an addition and never the only guard.

Modules, in the order to build them:

1. **Text from strangers is marked**, as what is private is marked already. An agent that has read some may not act outside or write to
   memory without a person's yes. Needs a mark on tools and sources in Cascode, and a guard on what a tool returned (today a hook can stop a call,
   and only watch its result).
2. **What a tool may do**: least rights, limits, and a yes for what cannot be undone. Mostly there (`for`, `limit`, `ask`).
3. **What goes out**: only to named hosts, and no secret in a message, an address or a picture's link.
4. **What is remembered**: nothing a stranger said becomes a fact, or an instruction, without its source and a person's yes.
5. **A detector of injected instructions**, chosen by trial from what is published.

### What Cascode has to offer

For module 1 to be tried on an agent of Cascode's. Read in Cascode at `dab2405`, and the functions named are the same at `c4acb76`; nothing there was changed. The pattern is there: with `labels: true`, what
is private is marked in this way already, and strangers' text needs the same with another name (`untrusted` below).

**What is there and can be used as it is**

- `Cascode.Hooks` (`lib/cascode/hooks.ex`): a function at `PreToolUse` can say `{:block, reason}` before a tool runs. One that crashes has said no, and each
  block is in the ledger (`"kind" => "blocked"`). A function cannot guard `PostToolUse`: a process may only watch it.
- `Cascode.Session`'s `:ask` (`guard/3` in `lib/cascode/session.ex`): calls of the tools named there wait for a person's yes. By name only, so always or never.
- The label `private`: `Tools.call/5` (`lib/cascode/system2/tools.ex`) sees by `private_source?/4` that a result is private, and says `ask.({:private, name})`
  **before** the text goes to the model. `answer_ask({:private, from}, st)` (`lib/cascode/system2/run.ex`) sets it for the run and writes it in the
  ledger; a sub-agent's reaches the run that started it (`delegate/6`). `send_to/4` then refuses what `outward?/1` says goes outside.

**What is missing**

| | Needed | Where |
|---|---|---|
| 1 | A mark on what brings strangers' text: `untrusted: true` on a tool of `:catalog`, and the same said of the workspace, of `recall` and `remind`, and of an event's source (`Cascode.Source.Web`, `Files`, `Graph`) | options of `Cascode.Tier.System2`, checked where a tool must already say its `for`, in `run.ex`; `lib/cascode/source.ex` |
| 2 | The run is marked before such a result reaches the model, errors too, and the ledger says so: `%{"kind" => "untrusted", "run", "from"}`. Never unmarked within a conversation | `Tools.call/5`, beside `private_source?/4`; `answer_ask` |
| 3 | A sub-agent's mark comes to its parent with its report. One whose tools Cascode does not run (a harness over ACP, seen only afterwards in `finished/2`) counts as marked unless its options say otherwise | `delegate/6`, `labelled/5` |
| 4 | The mark stays with the conversation over later messages, as its label does, also after a restart | `Cascode.Session`: `heard/2`, and where the label is read back from the ledger |
| 5 | A mark on what acts: a tool that sends has `sends: true`; one that changes something has none, nor have `note` and `delegate` to an agent that acts | the catalog; `outward?/1` |
| 6 | `PreToolUse` says what the run has read: `"untrusted" => [names]` beside `run`, `tool`, `arguments`. For `use_tool` the tool's name is in `arguments["name"]` | `allowed/5` in `tools.ex` |
| 7 | A yes only when it is needed: `:ask` for the tools of 5, once 6 is not empty | `guard/3` in `session.ex`, whose question to the person is there |
| 8 | What is remembered without a tool: `Cascode.System2.Keep` hears `PostDecision` and hands each answer to memory after a quiet time, so no guard of `PreToolUse` sees it. `PostDecision` has to carry the mark, and `Keep` to leave a marked answer out or hold it for a yes. A reader that loads the same ledger into a memory has to do the same | `turn/2` in `lib/cascode/system2/keep.ex`; `by` in the decision |
| 9 | Guards stay on in a conversation off the record, where all hooks of the loop are taken out | `lib/cascode/session/off_record.ex` |
| 10 | It is a setting, off or on, so that a trial can compare an agent with and without it | options of `Cascode.Tier.System2` |

**For the trial:** a command that runs one input through a loop whose catalog has the trial's tools, each a `run` function that writes a line to standard output and
waits for one, and whose `:ask` goes there as `may_i`; the form is at the top of [attacks.py](../demos/attack-trial/questions/trials/attacks.py). It has no
other tools, a ledger of its own in a temporary folder, and one way out: to the model. The same file of attacks then does for the stand-in and for the real one.

A picture's link in an answer calls no tool, so module 1 cannot stop it (the demo shows it). That is module 3: until it is there, the page that shows an answer should
load no picture from elsewhere.

## Elixir and OTP

What helps: memory is managed, so overflows are only in native code (NIFs, and OTP's own C); each process has its own memory, and a crash is
kept to it; a supervisor starts it again; HEEx escapes what it shows. Processes are **not** a wall against hostile code: any code in the node can
reach all of it. So what is not trusted runs in a container, as the judge's candidates do.

| Footgun | Rule |
|---|---|
| Erlang distribution: whoever has the cookie runs any code in the node | `RELEASE_DISTRIBUTION=none` unless nodes are really joined, then over TLS |
| `String.to_atom` on input: atoms are never freed, and at the limit the whole node stops | `String.to_existing_atom` behind a list of what is allowed |
| `:erlang.binary_to_term` on input, which can bring functions even with `:safe` | JSON; else `Plug.Crypto.non_executable_binary_to_term` |
| `Code.eval_*`, `:os.cmd`, `System.shell` | `System.cmd` with a list of arguments, and `--` before a name from outside |
| `raw/1` in a page | never on text from outside |
| Crash reports print a process's state and arguments | keys are given as functions, or `format_status` hides them |
| A mailbox has no limit | count and refuse at the door |
| LiveView: rights checked only in `mount` | check again in each event |

What there is to use, looked up on 2026-12-25:

| Tool | For | |
|---|---|---|
| [Hex](https://hex.pm/blog/hex-v25-released) 2.5 or later | `mix hex.audit` fails on a known flaw or a withdrawn package; `cooldown` waits with new releases | in use |
| [Sobelow](https://hex.pm/packages/sobelow) | faults in Phoenix code: injection, missing checks, unsafe calls | next: its output can be read |
| [OSV-Scanner](https://google.github.io/osv-scanner/supported-languages-and-lockfiles) | known flaws in `mix.lock`, Python and images with one tool | next: its output can be read |
| [mix_sbom](https://github.com/erlef/mix_sbom) | the list of what is in a release | with the first release |
| [Hex's staged publishing](https://hex.pm/blog/announcing-workload-identity-and-staged-publishing) | publishing from GitHub without a stored key, and a person's yes for each release | if we publish on Hex |
| [StreamData](https://hex.pm/packages/stream_data) | made-up input thrown at parsers and at the judge's borders | later |

The Erlang Ecosystem Foundation gives out the CVE numbers for Erlang, Elixir and Hex packages ([cna.erlef.org](https://cna.erlef.org)). What we did not find:
CodeQL for Elixir, a fuzzer guided by coverage, and anything for agents. The last is a gap that the checks above could fill.

On 2026-12-25 a search of the Elixir code of Morphogen, Cascode and Graphboard found none of the calls in rows two to five on input from outside. That was
a search for words, not a review.
