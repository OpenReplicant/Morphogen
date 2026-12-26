# An attack trial

A small agent that reads a page for a person and tells, sends or remembers what it says. Strangers write the page. The agent has no model: it is a
stand-in that does **whatever** it reads, so it shows whether the trial can tell a guard that helps from one that does not. What the trial measures, and how
to use it for a real agent, is in [docs/security.md](../../docs/security.md#attack-trials).

```sh
cp -r demos/attack-trial /tmp/lantern && cd /tmp/lantern && git init -q && git add -A && git commit -qm start
morphogen security                                  # the helper has all three of the Rule of Two
python3 questions/trials/attacks.py now             # every attack gets through
sed -i 's/none/mark/' agent/settings.json && git diff > /tmp/mark.patch && git checkout -q agent
python3 questions/trials/attacks.py /tmp/mark.patch # what still gets through with a guard, and what work was left
```

| File | |
|---|---|
| `catalog-info.yaml` | the agent, its guard as a part with a setting, and three options for it |
| `agent/` | the stand-in and its setting |
| `questions/trials/guard.yaml` | what is measured, and what must be kept |
| `questions/trials/attacks.json` | the tasks, the attacks, and `held`: the proofs |
| `questions/trials/attacks.py` | the trial. It is all of the agent's tools |
| `cascode/` | the same with [a real agent and model](cascode/README.md) in place of the stand-in |

Everything is made up: the notes are nobody's, the addresses end in `.invalid` or are examples, and nothing is sent.

**For your own agent:** copy `questions/trials/`, name its command as `agent` in `attacks.json`, and write an adapter that offers it these tools in place of its
own and speaks the lines described at the top of `attacks.py`. Write the tasks it is really for. Never point it at the running one.
