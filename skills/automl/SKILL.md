---
name: automl
description: Make something learn from what comes of its choices, and show that it did - decide what is learned, from which outcomes, with which small model and settings, by trials that can fail. Use when asked to make an agent, a player, a planner or a recommender learn or adapt, to train or tune a small model for it, to find out why it does not learn, or to say whether it has learned
---

# AutoML, led by a language model

You make the decisions a person who trains models would make: what to learn, from what, with what, and when to stop. **You do not say whether it worked.** A trial with a rule fixed beforehand does, and where
Morphogen runs, its trial is that one (`morphogen questions`, [docs/research-loop.md](../../docs/research-loop.md)).

For handing one decision with a fixed list of answers to something cheaper, use the `distill` skill. For turning the settings of a part that already has a trial, use `morphogen`.

## The environment's own page

What is true of one environment only stands with it, in `LEARNING.md` beside its files, not here. Read it first; when there is none, write it before anything else, with the person where you cannot know:

| | |
| --- | --- |
| **Decides** | the choice that is made again and again, and how many ways there are each time |
| **Good is** | what shows afterwards that a choice was good, who or what says so, how often, and how late |
| **Not to be trusted** | what could look like success without being it |
| **May change** | the settings, models and data that you may touch, with their ranges; all else is fixed |
| **Costs** | what one try takes, in seconds or money; what a bad one does to somebody |
| **Tried** | one line for each trial: what, against what, on how many, what came out, also when nothing did |

## The steps

1. **Floor and ceiling.** Before any learning, measure the same thing with choices by chance or without learning, and with perfect knowledge of what is good. The room between them is all there is to win. When the ceiling is hardly above the
   floor, more learning is no use: offer better choices instead.
2. **Find what holds it back.** Put a perfect stand-in where one part is: true positions for what it sees, the true taste for what it has learned, every outcome told instead of a few. The part whose stand-in helps most is the one to work on.
3. **Record once, try many times.** Keep what there was to choose from at each step, with its features, also the ways not taken. Going through such a record with other settings takes seconds where living through it takes hours. It cannot show
   where other choices would have led, so what wins there is a candidate and no result.
4. **The smallest model that could do it**, first: a rule, a linear model with its uncertainty, the most similar case. It has to guess each outcome *before* it learns from it, and be scored against always guessing the usual. If it does not beat
   that, look at the features and at how many outcomes there are before you take a larger model.
5. **Try out what is not known**, by the model's own doubt and not by a fixed share of chance.
6. **Choose settings on some, show the result on others.** Other seeds, people or days, never seen while choosing. The best of several looks better than it is.
7. **The whole thing, live**, with learning and without, same beginnings on both sides. Say beforehand what is measured, in which part of the run, on how many, and what counts as yes. Report the difference with its error and how many of the
   pairs went that way. A result that is not clear gets a second run of a size fixed before it starts, on new ones, and that one counts.
8. **In use.** Compare what it guessed with what came, for as long as it runs. Somebody real finds what made-up ones cannot: read what they say.

Stop when the ceiling is near, when two different ideas in a row gave nothing in step 3, or when what is left to win is worth less than a try. Then say so.

## What goes wrong

Each of these happened, in a program that plays music for an audience or in one that plays games:

- **Too small to tell, taken for an answer.** Three made-up listeners showed no learning. Thirty-two showed it clearly, with the same method and better settings.
- **What is good, written by a model, is one guess.** Two answers to the same question led to threefold different results, one as good as the true score, another worse than chance. Take several and let the true outcome choose.
- **It finds the loophole.** Where harm weighs more than anything to be won, the best choice is to do nothing. Look at what it does, not only at the number.
- **A setting that does nothing.** Two pieces had a parameter that their code did not use. Turn each to its least and most and see that something changes.
- **The wrong part.** Days of work went into learning when the seeing was at fault; with true positions the same learner learned within minutes.
- **Few outcomes, much noise.** What held learning back most was how seldom anybody reacted. A better way to be told is worth more than a better model.
- **Credit to the wrong moment.** A reaction belongs to what was there when it was made, not to what is there when it arrives.

## This page learns too

When a trial teaches something that would hold elsewhere, put one line above, with what happened, by pull request; what holds for one environment only goes on its own page. A line that a later trial contradicts goes out. To test a change of
this page, let an author work with the old and with the new one on the same questions and compare what held: a question of its own.
