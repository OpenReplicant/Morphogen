# The examples: finding, cleaning and making them

Belongs to [SKILL.md](SKILL.md). Better examples often give more than a better model, and are looked at last. Lines without a source or "here" are the usual practice of the field, not something measured for this page. As of 2026-12-30.

## First: is it the examples?

- **Read fifty of them**, and then the twenty that the present way gets most wrong. Wrong answers, doubles and a question that nobody could answer show themselves here and in no number.
- **Draw the curve.** Train on an eighth, a quarter, a half and all of them, and score each on the same held-apart ones. Still climbing at the end: get more. Flat: more of the same is no use; it is the features, the model, or the answers themselves.
- **Let two people, or one on two days, answer the same thirty.** Where they disagree is the ceiling. A model that is better than that has learned one person's habits.

## Finding them

| Where from | Good for | Watch for |
| --- | --- | --- |
| **What the system did**, written down as it happens | the only examples that are what will really come | write down what there was to choose from, what was chosen, how likely that was, and what came of it. Without the ways not taken nothing can be learned about them |
| **The person**, asked | what only they know | their patience is the budget: ask about what decides something |
| **Public sets** | a beginning, and a kind of question that others had too | licence, private data, and another world than yours: score on your own |
| **A larger model as the one who answers** | many answers cheaply, to teach a small model | score it first on a hundred that a person answered; its habits are taken over. Look at its provider's terms |
| **Several weak rules**, each right more often than not | when nobody has time to answer | rules that are copies of one another count once |

**What to ask about next.** Begin with examples that lie far apart: one from each cluster of the embeddings. That was better than drawing at random up to some 250 to 300 answers and no better after that; picking the outermost points (CoreSet) was *worse*
than random. Then ask where the model wavers between two answers (margin, entropy) (2506.01992, read in part). Keep a part drawn at random as well: a set of hard cases only says nothing about how good it is in use.

## Cleaning them

In this order, by a program that can be run again; never by hand in the file, and the raw file stays.

1. **Doubles**, also near ones (by embedding), and above all the same thing in two of the three parts.
2. **What was not known at the time.** Each column: would it have been there when the choice had to be made? What was learned over all rows (a mean, a scale, a vocabulary) is learned again from the first part only.
3. **Wrong answers.** Let a model guess each example that it was not trained on (cross-validation), and list those where it is sure and the answer says otherwise (confident learning, `cleanlab`). **Look at them, do not delete them**: of what such a
   program named in ten well-known test sets, about half was really wrong. Those sets had 3.3% wrong answers on average, and enough more of them turned the order of a small and a large model round (2103.14749, read). So clean the part that you score on first.
   With 40% of the answers spoiled on purpose, training without the suspicious ones gave 87% instead of 60% (1911.00068, read); with few wrong ones the gain is small.
4. **What is missing.** That it is missing is often the news: a column of its own. Trees and some tabular models take gaps as they are.
5. **Units, scales, outliers.** Ranks or logarithms for what spans many sizes. An outlier may be the case that matters: look before it goes.
6. **Seldom answers.** Give them weight or move the threshold, before doubling or inventing any. Score with something that sees them (precision and recall for that answer, not the share that is right). Weights shift the probabilities: calibrate after.

## Making them

| How | When it holds |
| --- | --- |
| **Change what does not matter**: another key for a tune, another crop of a picture, noise under speech | you are sure that the answer stays the same. The most reliable kind |
| **A world of your own** (a simulator, made-up listeners) | the learner has to practise, or real outcomes are rare. Draw looks and rules widely, so that it learns to find out and not to remember one world. What wins there is a candidate; real ones decide |
| **Say afterwards what it was good for**: a try that missed its goal reached another (hindsight relabelling) | goals that are seldom reached |
| **The closest wrong ones** as the counter-examples | search and "do these belong together": with random ones the question is too easy and the score too good |
| **Hide a part and let it be guessed** (masking) | much material without answers: a beginning for any model |
| **Playing against itself** | games and arguments with a clear winner |
| **A language model writes them** | the kinds of answer are known and real ones few. See below |

**Examples written by a language model** are too alike and partly wrong. As they come, 10,000 of them taught a small model no more than 240 real ones (77% against 78% right on financial news); weighted by a checker that had learned from the real ones, 82%;
3,400 real ones gave 85% (2410.21526, told). In eight languages a small model taught by such examples was 5 to 10% better than asking an open model straight away, but not for sentiment (2502.11830, read). Here, small models taught with
invented cases did not carry over to real ones, more than once. So:

- Give it real ones to go by, ask for one trait at a time (who speaks, how long, which mistake), and take the examples of several models.
- Have another model answer each again without seeing the answer, and drop those where the two differ; drop near doubles.
- **None in the two parts that are scored.** The share of made ones is a setting of the search, and zero is one of its values.

## What stands beside the file

Where each example is from and under which licence, who or what gave the answer, when, what the cleaning took out and why, how the three parts were divided. What is private stays where it is: no model outside gets to see it without the person's yes, and a
trained model can give away what it was trained on.
