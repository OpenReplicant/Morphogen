# What to try, and what is known about it

Belongs to [SKILL.md](SKILL.md). A list of first candidates, not of everything: when the question matters, look for newer ones (`research`) and let the trial choose. As of 2026-12-30.

## By what is to be learned

| The question | Begin with | Then | Watch for |
| --- | --- | --- | --- |
| **What somebody likes, or which way is best, from tens of outcomes** | Bayesian linear regression over named features, one draw of its weights for each choice (Thompson sampling) | from some 80 outcomes on a tabular foundation model (below); a language model's guess of the answers as the beginning, with little weight | a beginning that is wrong costs more than none; outcomes are rare, so features matter more than the model |
| **The same, from hundreds or more** | the two above | boosted trees; the mean of several kinds | leaks between people, days or sets |
| **What a sound, a picture or a text is** | a frozen embedding model, and the nearest known example | a linear layer on the embedding; a second embedding model beside it | vectors of two models are never compared; tune the embedding model itself last |
| **What an action will do** | one linear model for each action, on measured quantities | foretell the *embedding* of what comes, and read the answer off that; a graph network where the state is made of parts | it has to beat "nothing changes" and "the usual change" |
| **What belongs together in a graph** | rules written by hand, each a feature with its own weight, learned from links that were hidden | a graph network over the same graph; a pre-trained one for graphs (ULTRA) | with few links the rules win; hide links by time, not at random, when that is how they come |
| **One step that a large model takes now** | the `distill` skill | | invented cases do not carry over |
| **A text: a prompt, a skill** | GEPA (`morphogen tune --optimizer gepa`) | several authors from different models | the text grows with every fault it is told about |
| **Settings, all numbers** | a hill climb from the values in use; with fewer than some ten tries, first settings with reasons before it (`morphogen tune --optimizer llm-start`) | Optuna, with tens of tries and more; stop bad tries early (successive halving); while something trains: population based training | a setting that does nothing |
| **A rule or a small program: a score, a heuristic, a reward** | several written by a language model, the true outcome chooses | an evolving population of programs (OpenEvolve) with a quick check before the slow one | it needs hundreds of cheap evaluations, and finds every hole in the evaluator |

## Tabular foundation models

Trained once on very many made-up tables; given some rows with their answers, they answer for new rows at once. No training and no settings, which is what fits few outcomes. They see only the columns that they are given.

| | Weights may be used | Answers | Known |
| --- | --- | --- | --- |
| **TabICL v2** | freely (BSD-3) | classes, numbers | 106 MB; keeps the read table (`kv_cache`), so asking again is cheap; trained on 300 rows and more |
| **Mitra** | freely (Apache-2.0, v1) | classes; numbers in a second model | 72M parameters; its authors report v2 ahead of TabPFN 3 (1756 against 1629) and far ahead of v1 (1350); look at the licence of v2 |
| **TabDPT** | code Apache-2.0; look at the weights' own licence | classes, numbers, with a distribution | |
| **TabPFN 3.5** | **not commercially** | classes, numbers, with a distribution | ahead on the TabArena board by its own report: small tables, 1796 against 1553 for TabICL v2; v2 of it is free with attribution |
| **LimiX-2** | **not commercially** | classes, numbers, missing values | 400M parameters; ahead of all by its own report |

The boards are mostly quoted by the authors of the models on them, and begin at 500 rows. For tens of rows, try it yourself. For choosing live, PFN-TS (arXiv 2605.10137) draws from TabICL v2 as one draws from a linear model: least regret on 6 of 8
real problems over 10,000 rounds, but where the truth was a sum, the linear model was four times better (67 against 261).

Tried here on 2026-12-30: what made-up listeners like in music, 75 traits, 40 noisy yes-or-no reactions, ranking 200 other passages, 48 listeners of each kind. TabICL v2 as it comes was **worse** than Bayesian linear regression, by 0.038 ± 0.011
where tastes add up (0.626 against 0.663) and by 0.040 ± 0.011 where a liking depends on the setting (0.488 against 0.528), and took 2 s on a small card for one answer round, 20 s and more on the processor. That comparison was named beforehand. Looked at beside it:
with 10 reactions it was further behind (0.043 ± 0.017 and 0.055 ± 0.018); with 80 it was level where tastes add up (+0.004 ± 0.008) and ahead where they depend on the setting (0.651 against 0.620, +0.031 ± 0.009). So begin with the linear model, and
try a tabular one from some 80 outcomes on.

## What is known about language models in the search

*Read* means that the paper's text was read for this page; *told* that the number comes from a summary or from another paper.

| Use | Result | Source |
| --- | --- | --- |
| Writing features, each kept only if cross-validation improves | better on 11 of 14 tables, equal on 2; mean AUC 0.798 to 0.822 | CAAFE, 2305.03403 (told) |
| First settings, then taking turns with an optimizer | better than the optimizer alone on 9 of 14 tasks, one seed; a language model alone often stopped after some 20 tries and varied less | SLLMBO, 2410.20302 (told) |
| Settings with a reason for each | about half the tries for the same result, 12 tasks | AgentHPO, by a review (told) |
| Writing rewards for robots, in rounds, with the training curves shown | better than the experts' on 83% of 29 environments | Eureka, 2310.12931 (read: abstract) |
| A made-up beginning for a bandit | 14 to 20% less early regret; no gain left when about 40% of the made-up answers are wrong, harm above 50% | 2406.19317, 2604.02527 (told) |
| Changing whole programs: how a step is done, against how the tree is searched | the steps (draft, debug, improve) mattered more than the search policy | AIRA, 2507.02554 (read: first third) |
| Working on the part that an ablation shows to matter, with models found by a web search | medals in 38% of contests against 26%, same language model | MLE-STAR, 2506.15692 (read) |
| Putting several solutions together | 44% against 38% for one; hardly more than taking the best of several (42%); the errors are 6 | the same (read) |
| Choosing the last one by the score that was searched on | costs 9 to 13 points of medals against choosing by the test | AIRA (read: first third) |
| A score that the agent does not see, and other examples for the last choice | +13 points of rank after a day, +18 after three; without it no gain after the first day | AIRA2, 2603.26499 (read) |

**Tried here** on 2026-12-30: six settings of a learner of taste, a try is 24 made-up evenings, scored on 96 others, each time 16 searches, the model (Sonnet) asked once for four settings. What it named was better than the values in use at once.

| After | the model's settings, then a hill climb | hill climb from the values in use | Morphogen's default (`selector`) |
| --- | --- | --- | --- |
| 4 tries | 0.157 | 0.135 | 0.128 |
| 8 tries | **0.170** (ahead by 0.035 ± 0.004) | 0.135 | 0.130 |
| 16 tries | 0.167 (behind by 0.009 ± 0.004) | **0.176** | 0.131 |

The rule named beforehand asked about 16 tries, and there the answer is **no**: it is a head start, nothing more. In a round before that, Optuna took the place of the hill climb and never once in 16 searches bettered the model's four; alone it stood at 0.055 after 8
tries and 0.091 after 16, since it begins with random draws from ranges that were wide. One question, made-up listeners: a second one may say otherwise.

Nearly all of the table before was measured with large models, hours of a large graphics card for each try, and tables or contests from the web that the models may have seen. What carries over to a small model, a small card and a person's rare
reactions is a question for a trial.
