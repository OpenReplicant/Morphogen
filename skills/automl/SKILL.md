---
name: automl
description: Make something learn from what comes of its choices, and show that it did - decide what is learned, from which outcomes, with which small model and settings, by trials that can fail. Use when asked to make an agent, a player, a planner or a recommender learn or adapt, to train or tune a small model for it, to find out why it does not learn, or to say whether it has learned
---

# AutoML, led by a language model

AutoML is a search, within a budget, over all that somebody who builds a model would try: which examples, which features, which kind of model, its settings, how several are put together. You lead that search:
what to learn, from what, with what, and when to stop. **You do not say whether it worked.** A trial with a rule fixed beforehand does, and where
Morphogen runs, its trial is that one (`morphogen questions`, [docs/research-loop.md](../../docs/research-loop.md)).

For handing one decision with a fixed list of answers to something cheaper, use the `distill` skill. For turning the settings of a part that already has a trial, use `morphogen`.

## Who does what

A language model knows what the numbers mean, has read about methods and writes code. It is a poor optimizer by itself: it proposes the same thing again, stops early, and believes its own scores. So the work is divided,
and the evidence for each line is in [methods.md](methods.md):

| Part of the search | You | A program |
| --- | --- | --- |
| Where to begin | the ranges, and three to five first settings with a reason each, from this page, earlier trials and papers | an even spread beside them, so that a wrong guess of yours costs little |
| Examples | read them, say what is wrong with them, find more, write the program that cleans or makes them | finds doubles and doubtful answers, draws the curve, keeps the scored parts free of made ones |
| Settings that are numbers | nothing after that | an optimizer (`morphogen tune`: a hill climb for few tries, Optuna for many) |
| Features | write them from what the thing means, one at a time | keeps one only when the held-apart score rises with it |
| What is good, where nobody says so (a loss, a reward) | write several that differ | the true outcome chooses among them |
| Kind of model | name three that differ, one of them without any training; look for newer ones than you remember (`research`) | gives each the same small budget, then more to the better half |
| Code | one part at a time: the one that a stand-in or its removal showed to matter most | runs it, with a limit on time |
| Which one wins | **nothing** | the trial, on examples that neither you nor the optimizer has a score for |

Three pages to look things up in; read the part that fits before you name candidates:

- [data.md](data.md): finding, cleaning and making examples, and how to tell that they are what is missing;
- [choose.md](choose.md): which kind of model for how many answers and what material, what each is good at, what usually helps, engines;
- [methods.md](methods.md): first candidates by the question asked, tabular foundation models, and what is known about language models in the search.

## The environment's own page

What is true of one environment only stands with it, in `LEARNING.md` beside its files, not here. Read it first; when there is none, write it before anything else, with the person where you cannot know:

| | |
| --- | --- |
| **Decides** | the choice that is made again and again, and how many ways there are each time |
| **Good is** | what shows afterwards that a choice was good, who or what says so, how often, and how late |
| **Not to be trusted** | what could look like success without being it |
| **May change** | the settings, models and data that you may touch, with their ranges; all else is fixed |
| **Costs** | what one try takes, in seconds or money; what a bad one does to somebody; and the budget: how many tries, until when |
| **Tried** | one line for each trial: what, against what, on how many, what came out, also when nothing did |

## The steps

1. **Floor and ceiling.** Before any learning, measure the same thing with choices by chance or without learning, and with perfect knowledge of what is good. The room between them is all there is to win. When the ceiling is hardly above the
   floor, more learning is no use: offer better choices instead.
2. **Find what holds it back.** Put a perfect stand-in where one part is: true positions for what it sees, the true taste for what it has learned, every outcome told instead of a few. The part whose stand-in helps most is the one to work on.
3. **Divide the examples in three before the first try**: one part to learn from, one that the search is scored on, one that only the last choice sees: other seeds, people or days. The best of several looks better than it is. What belongs together (a person, a day, a set) stays in one part. Nobody who proposes
   a change reads the third, and the score comes from the program that runs the trial, not from the one that wrote the change. In Morphogen these are a cell's `search` set (every try) and its `private` set (the verdict).
4. **Look at the examples** before any model: read them, draw the curve, clean what is scored on first ([data.md](data.md)).
5. **Record once, try many times.** Keep what there was to choose from at each step, with its features, also the ways not taken. Going through such a record with other settings takes seconds where living through it takes hours. It cannot show
   where other choices would have led, so what wins there is a candidate and no result.
6. **The smallest model that could do it**, first: a rule, a linear model with its uncertainty, the most similar case. It has to guess each outcome *before* it learns from it, and be scored against always guessing the usual. If it does not beat
   that, look at the features and at how many outcomes there are before you take a larger model.
7. **Search wide, then narrow.** First one cheap try of each kind of change: examples, features, kind of model, settings, what is counted as good. Write with each why it should help and what you would see if it does not. Go on with the two
   that gave most, and come back to the others when those give nothing more. Not more than a few tries in a row on one kind: turning numbers is what an author falls into. Stop bad tries early and give their time to the better ones.
   Where a part has a trial with a `practice`, `morphogen questions practice ROOT PART IDEAS.json` does this for ideas that are patches, features too, and keeps each one only if it adds to the others.
8. **Put the best few together** when they differ in kind: their mean is often better than the best of them, and safer than choosing one by a score that was looked at many times. It costs their time added up, at every use.
9. **Try out what is not known**, by the model's own doubt and not by a fixed share of chance.
10. **The whole thing, live**, with learning and without, same beginnings on both sides. Say beforehand what is measured, in which part of the run, on how many, and what counts as yes. Report the difference with its error and how many of the
   pairs went that way. A result that is not clear gets a second run of a size fixed before it starts, on new ones, and that one counts.
11. **In use.** Compare what it guessed with what came, for as long as it runs; when the guesses get worse, what it learned from has changed, and the search starts again from what is in use, not from nothing. Somebody real finds what made-up ones cannot: read what they say.

Stop when the ceiling is near, when two different ideas in a row gave nothing in step 5, or when what is left to win is worth less than a try. Then say so.

## What goes wrong

Most of these happened, in a program that plays music for an audience or in one that plays games; the two about the search's score and the leaked answer come from the papers:

- **Too small to tell, taken for an answer.** Three made-up listeners showed no learning. Thirty-two showed it clearly, with the same method and better settings.
- **What is good, written by a model, is one guess.** Two answers to the same question led to threefold different results, one as good as the true score, another worse than chance. Take several and let the true outcome choose.
- **It finds the loophole.** Where harm weighs more than anything to be won, the best choice is to do nothing. Look at what it does, not only at the number.
- **A setting that does nothing.** Two pieces had a parameter that their code did not use. Turn each to its least and most and see that something changes.
- **The wrong part.** Days of work went into learning when the seeing was at fault; with true positions the same learner learned within minutes.
- **Few outcomes, much noise.** What held learning back most was how seldom anybody reacted. A better way to be told is worth more than a better model.
- **The score that the search climbed is not the result.** The more tries, the more of the gain is luck with that score. That is what the third part of the examples is for, and why a long search needs it more than a short one.
- **Something of the answer in the question.** A feature computed over all examples, a neighbour from the same evening, a file that has the outcome in its name. When a result is much better than expected, look for this first.
- **Credit to the wrong moment.** A reaction belongs to what was there when it was made, not to what is there when it arrives.

## This page learns too

When a trial teaches something that would hold elsewhere, put one line above, with what happened, by pull request; what holds for one environment only goes on its own page. A line that a later trial contradicts goes out. To test a change of
this page, let an author work with the old and with the new one on the same questions and compare what held: a question of its own.
