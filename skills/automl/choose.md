# Which kind of model, and with what

Belongs to [SKILL.md](SKILL.md). [methods.md](methods.md) starts from the question and has what the papers measured about the search; this page starts from what you have. Lines without a source or "here" are the usual practice of the field: take them as a first candidate.
As of 2026-12-30; newer ones by `research`.

## Four questions, in this order

1. **Does something answer it already?** A rule, a search, a model that was trained for just this, a decision model or a language model asked straight away. That is the one to beat, and often the end.
2. **How many answers are known, and of what are the examples made?** The table below.
3. **How often is it asked, how fast, on what machine?** A thousand times a second on a processor rules out most of the list. Take the time of one answer *there* before you train anything.
4. **What does it have to say?** One of a few answers, a number, an order, how sure it is, several steps ahead, or a text. Whoever acts on a doubt needs one that is right (calibrated).

| Known answers | Numbers in columns | Text, sound, pictures | Links between things | What to do next |
| --- | --- | --- | --- | --- |
| **none** | rules; a language model's guess as the beginning | a decision model or a language model, asked; nearest in an embedding | likeness, shared neighbours | a planner with a model of the world, if there is one |
| **up to some 50** | Bayesian linear | nearest known example; a linear layer on a frozen embedding | rules, each with a learned weight | a bandit, linear |
| **50 to some 1,000** | a tabular foundation model, beside linear and small trees | the same; then the embedding tuned on pairs (SetFit) | the same, with likeness as one of the rules | the same, with features of the situation; imitation of good runs |
| **1,000 to 100,000** | boosted trees, beside the tabular model | a small encoder that knows the kind of question, tuned (LoRA when it is large) | a graph network | learning from recorded runs; a learned model of what an action does |
| **more, or endless practice** | trees still; networks | training of one's own, or a large one taught to a small one | a graph network trained before | reinforcement learning, evolution |

The limits are rough: draw the curve in [data.md](data.md). What stands behind some of them:

- **Trees or networks for columns.** On 45 sets of about 10,000 rows trees were ahead at every budget of search: networks are drawn off by columns that say nothing and smooth over what jumps (2207.08815, read). Tabular foundation models came later and are ahead on small tables by their authors' reports.
- **Few texts.** With 8 examples of each kind, tuning the embedding on pairs gave 62 where tuning a larger encoder the usual way gave 43; with 64 it was 75 against 70, and the usual way with all examples gave 85 (SetFit, 2209.11055, read).
- **Links.** Counting shared neighbours beat plain graph networks on one of the large sets (61 against 55 to 59) and lost widely on another (50 against 85, 2306.10453, read). No rule for which: try the count first.

## The kinds, and what each is good at

| Kind | Take it when | Leave it when | With what |
| --- | --- | --- | --- |
| **Linear, Bayesian** | little is known, it must say how sure it is, someone wants to see why | things work only together and nobody wrote that as a feature | a page of code in any language |
| **Nearest known example** | it must learn from one lesson, or be told why | columns of unlike kinds; many columns that say nothing | an index for vectors |
| **Boosted trees** | columns of mixed kinds, thousands of rows | it must go beyond what it has seen: a tree never answers outside it | LightGBM, XGBoost, CatBoost |
| **Tabular foundation model** | tens to thousands of rows, no time to tune | it is asked many times a second; text that has to be understood | [methods.md](methods.md) |
| **Decision model, language model asked** | nothing is known yet, the question can be put in words, the kinds of answer change | it is asked often and answers are being collected anyway: then it becomes the teacher | |
| **Small encoder, tuned** | one question about text, asked very often | fewer than some hundred examples and no model that already knows the kind of question | sentence-transformers, ONNX to run it |
| **LoRA on a large model** | a way of writing or a form is to be learned, or a large model is nearly good enough | facts are to be learned: look them up instead | PEFT, Unsloth |
| **Graph network** | the answer depends on what a thing is linked to, over more than one step | few links, or the neighbours say nothing | PyTorch Geometric, or by hand: a few layers |
| **Time series foundation model** | a curve goes on, no training wanted | outside causes decide: they must be columns | Chronos, TimesFM |
| **Learned model of the world** (foretells what an action does; in an embedding: the JEPA family) | tries are dear and there is a record of what followed what | it is wrong after a few steps: plan short and look again | PyTorch |
| **Bandit** | one choice, its outcome soon after | the choice changes what comes later | linear, Thompson sampling |
| **Reinforcement learning** | what is good shows only after many steps, and practice is nearly free | the outcome is rare or practice hurts somebody: imitate first, then improve | Stable-Baselines3, CleanRL; for recorded runs d3rlpy |
| **Evolution, quality diversity** (MAP-Elites) | code, structures, or many good and different ways are wanted | one evaluation is slow | pyribs, OpenEvolve |
| **Diffusion, flow** | something new is to be made: a picture, a sound, a path | one right answer | PyTorch |

## What usually helps, cheapest first

1. **Begin with something trained** and freeze it; train the last layer; open more only when the curve still climbs.
2. **Stop when the held-apart score stops**, and keep the best state, not the last. Try the learning rate before any other setting.
3. **Several beginnings** (seeds): their spread says what a difference means, and their mean is a better model.
4. **Calibrate** on examples it was not trained on (temperature, isotonic), and let it say "not sure" to something slower and better.
5. **Guess the change, not the state**, when things mostly stay as they are. Guess an order when an order is wanted.
6. **A second task beside the first** from the same material, when answers are few and material is plenty.
7. **Teach a small one with a large one** (distillation): its probabilities, not only its answers.
8. **Fewer bits, ONNX or another engine** last, with the score taken again.

## The engine

Prototype where the ready parts are: Python, with scikit-learn, PyTorch and Optuna, in a container of its own. What is trained is a file of numbers; what runs it may be another language: ONNX Runtime, llama.cpp, or a page of code for linear layers, trees and small graph
networks. Write down one input with its output and check the second engine against it. Before any of them: does it know the graphics card at hand (older cards need older builds), and is there room beside what else is loaded?
