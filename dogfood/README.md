# Dogfood: Morphogen's GitHub judge on its own pull requests

`topwords/` is a toy: the k most frequent words of a text. It is the cell `topwords` in the repository's
`catalog-info.yaml`: a pull request may change `topwords/core.py`, and is judged on held-out cases kept in the
private repository OpenReplicant/morphogen-judge, which the judge's workflow clones outside the repository:

- `bench.py`, the workload, reads the inputs (no answers) from `MORPHOGEN_INPUTS` and prints `id<TAB>json` per
  case;
- `score.py`, the scorer, runs from the base and reads the answers from `MORPHOGEN_PRIVATE`; it prints accuracy and
  each case's result (`per_case`), so the judge tests across cases;
- `test_topwords.py` holds public examples of what `top_words` must keep doing;
- `make_cases.py` generated the held-out set from a secret seed, once, inside GitHub Actions, where it was also split
  into inputs and answers, so no agent working on Morphogen reads the answers. The two workflows that did it
  (`morphogen-seed-cases.yml`, `morphogen-split-cases.yml`) are in git history.

The judge runs only for a pull request that changes `topwords/`. A person merges everything else, on the checks of the
`tests` workflow.
