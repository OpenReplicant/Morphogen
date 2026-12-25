# Two ways in: a spec, and a program without documents

What the [`map` skill](../../skills/map/SKILL.md) makes of each ([docs/from-a-spec.md](../../docs/from-a-spec.md)). Both are made up.

| | What went in | What came out |
| --- | --- | --- |
| [booking](booking/) | `notes/2026-12-24-spec.md`: the owner of a bicycle workshop wants a page for bookings, and reminders. Rough, with a wish that is taken back in the PS | `catalog-info.yaml`: the whole and three parts, none built, each with a goal; 5 questions; for each part what a trial would need. `message.md`: what the owner is told |
| [payments](payments/) | `match.py`, `bank.py`, `settings.json`, `month.sh`, and nine months of files | `catalog-info.yaml`: one part, with its present value, 73 % right; 3 questions; and its trial, `questions/trials/matcher.*`, which works |

`tests/test_parts.py` checks both with the commands, without the network, and takes `payments` from its map to a pull request with `morphogen maintain`,
with stand-ins for the author and for GitHub.

    morphogen structure check demos/intake/booking/catalog-info.yaml

To run `maintain` on `payments` yourself, copy it into a repository of its own, and put the months under `hide` in `morphogen.local.yaml`
([docs/start.md](../../docs/start.md)): they hold the right answers. The trial needs Python only, so
the `sandbox_image` that `morphogen init` names does for it.

Worth a look:

- **What was mailed is not the goal.** `month.sh` tells the office how many payments are left to do by hand. By `posted.csv`, some went to a wrong
  invoice, which that number does not show. So the goal counts the right ones.
- **What was looked up went into a question.** A reminder made people stay away a quarter less in clinics, not half, as the owner hopes.
- **What is assumed can be wrong.** That `posted.csv` holds the right answers is the first question, because goal and trial both rest on it.

Both were made by the agent that also wrote the two inputs and changed the skill, in one session. They show the form of what comes out, not how well
the skill does with somebody else's spec.
