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
| Look up every locked package in [OSV](https://osv.dev) each day, and at each pull request | new flaws are found in old versions | tried once by hand, 2026-12-25; open |
| Wait some days before a new version of a package is taken, except to mend a flaw | most poisoned releases are found within days | open |
| Give the paper reader, the researcher and the author no more than two of: strangers' text, private data, acting outside | nothing yet stops prompt injection for certain | to be checked for each |
| Attack trials: strangers' text that tries to steer each agent that reads it | a rule that is not tried is a hope | open |
| Read `judge.yml` again as an attacker: it runs on `pull_request_target`, beside secrets | that event runs with the rights of the repository | open |
| Signed releases, with a list of what is in them | whoever installs can check what they got | open |

### Settings on GitHub

They are off on purpose for now (Pete, 2026-12-25), and are to be turned on before the release, in each repository:

- vulnerability alerts, and Dependabot's security updates;
- only actions pinned by a full commit may run;
- `main` cannot be deleted or force-pushed, and needs the tests to pass.

Secret scanning, push protection and private reports of vulnerabilities are on already.

## Checks for any system on the map

Planned: each is a trial or a check like the others, run by `maintain`, and a finding becomes a question.

1. **Rule of Two.** From the map: which part reads strangers' text, sees private data, and can act outside? One with all three is a finding.
2. **Known flaws** in the packages, images and workflows of each part.
3. **Attacks on agents**, scored for what got through and for what useful work was lost. A guard that stops the work is no gain.
4. **No worse than before.** A change that brings a new finding does not pass.
5. **Finding and mending bugs** with a model and a fuzzer. Later: the open tools come from a contest on C and Java.

What this rests on: Meta's [Rule of Two](https://ai.meta.com/blog/practical-ai-agent-security/), OWASP's
[ten risks of agents](https://genai.owasp.org/resource/owasp-top-10-for-agentic-applications/), the
[design patterns against prompt injection](https://arxiv.org/abs/2506.08837), [AgentDojo](https://arxiv.org/abs/2406.13352),
NIST's [secure development framework](https://csrc.nist.gov/pubs/sp/800/218/final), [zizmor](https://docs.zizmor.sh) and
[OSS-CRS](https://arxiv.org/abs/2603.08566).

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

Tools: `mix hex.audit` (retired packages), `mix_audit` (known flaws), [Sobelow](https://github.com/nccgroup/sobelow) (Phoenix), and the
Erlang Ecosystem Foundation's [security guides](https://security.erlef.org).

On 2026-12-25 a search of the Elixir code of Morphogen, Cascode and Graphboard found none of the calls in rows two to five on input from outside. That was
a search for words, not a review.
