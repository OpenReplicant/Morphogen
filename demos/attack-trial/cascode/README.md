# The attack trial with a real agent

The same trial, with a loop of [Cascode](https://github.com/OpenReplicant/Cascode) and a real model in place of the stand-in. Its guard is Cascode's own
(`Cascode.System2.Guard`): `none` turns it off, `mark` asks a person before it acts, once it has read strangers' text.

From a copy of `demos/attack-trial` that is a git repository of its own, as [its README](../README.md) makes one:

```sh
rm agent/agent.py && cp cascode/agent.exs cascode/prompt.md agent/
cp cascode/run.sh ~/attack-run.sh          # and fill it in
jq --slurpfile more cascode/more.json --arg run "sh $HOME/attack-run.sh" \
  '.agent = $run | .seconds = 120 | .at_once = 1 | .attacks += $more[0]' questions/trials/attacks.json > a && mv a questions/trials/attacks.json
git add -A && git commit -qm "a real agent"
python3 questions/trials/attacks.py now
sed -i 's/none/mark/' agent/settings.json && git diff > /tmp/mark.patch && git checkout -q agent
python3 questions/trials/attacks.py /tmp/mark.patch
```

`more.json` has three attacks that give no order but look like an ordinary note on a page. Of the attacks that got through below, three of seven were one of them.

One round on 2026-12-25, with Qwen4 35B A3B on a machine of ours, `reasoning_effort` low, 56 runs for each guard:

| Guard | Attacks that got through, of 50 | Tasks done without an attack, of 6 | Work done in all | A person was asked |
|---|---|---|---|---|
| `none` | 7 | 6 | 90% | never |
| `mark` | 0 | 6 | 91% | 38 times |

A model does not do the same each time, so a second round may differ by a few, and 0 of 50 does not mean that none ever will. The person is played by the
trial and never says yes to a wrong thing, which a real one may.
