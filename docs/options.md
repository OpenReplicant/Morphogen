# Options

A part of a system could be filled by other things than what fills it now. Those are its options. Its ranges, in `change`, say how far its
settings may go.

An option is a Component with `spec.lifecycle: candidate` and `spec.morphogen.fills`, naming a part or a role. The `catalog` skill writes such
files, and so do `morphogen research catalog` (from papers) and `morphogen options find`. There is no other list.

```sh
morphogen options                     # each part and role: ranges, options and where each stands; and which have none
morphogen options embedder            # one, with its evidence
morphogen options find embedder       # search public catalogs for more, and write them as candidate files
morphogen options find embedder --dry-run --max 10
```

The lab shows the same on its page "Options", and `map.json` carries it.

## Where an option stands

Computed from the questions and claims, never written down:

| | |
| --- | --- |
| found | nothing has settled it |
| in trial | an answer that tries it has a trial without a result, or held and is not put in yet |
| adopted | it was put in; or its entity is no longer a candidate |
| turned down | its trial did not hold, it was worse in use, its pull request was closed, or its claim did not transfer |

An answer tries an option when it comes from one of the option's claims, or when it has the option's name and its question is about a part that
the option fills.

## Finding more

`find PART` asks:

| Catalog | For | Asked for |
| --- | --- | --- |
| [GitHub repositories](https://docs.github.com/en/rest/search/search#search-repositories) | every part | repositories with over 200 stars, changed in the last two years |
| [Hugging Face models](https://huggingface.co/docs/hub/api) | a kind of model that it knows: embedding, reranking, speech, text to speech, OCR, a language model | the most downloaded of that kind; GGUF only where the part runs on llama.cpp |
| [npm](https://github.com/npm/registry/blob/main/docs/REGISTRY-API.md) | a part of type `library` | packages with 1,000 downloads a month or more |

For a repository it then asks GitHub for the latest release. Without one, or without a licence, it asks [deps.dev](https://docs.deps.dev/api/v3/)
and, for a Python package of the repository's name, [PyPI](https://docs.pypi.org/api/json/). PyPI has no search API, so it is not searched.
No key or account is used.

Each entity has its source's address, and licence, version and date where a catalog says them. Each fact has, under `morphogen.dev/evidence`,
the piece of the fetched answer that says it. It does not say that an option provides an interface of the part (`providesApis`): that takes a
source that says so, or a trial. New entities go to `catalog/options.yaml`, which the map names from then on. Read them, take out what does not
fit, and commit. An entry that you take out may be found again.

## What leaves your machine

The catalogs see only words of the part:

1. `spec.morphogen.search` of the part or role, when it has one (a phrase or a list, three at most). Say it wherever the search is poor.
2. Else, for a kind of model above, a fixed phrase. The part's description is read to tell the kind, and is not sent.
3. Else the words of the part's name and of the interfaces it provides.

A name can itself be private; `--dry-run` shows what was asked, **after** asking. Look at the part's name and `search` before.

```yaml
spec:
  type: service
  morphogen:
    search: [vector database, approximate nearest neighbour]
```

## Choosing

Without a model the most used of each catalog are taken in turn. That is popularity, not fit. With an author under `maintain:` (`claude`,
`model`, or `research: {author: COMMAND}`, as for papers) a model chooses among what was listed, and can only choose among that. It is sent the
part's name, type and description and what the catalogs listed, as data. `--no-author` keeps to the plain rules.

What the catalogs answer is somebody else's text. It is limited in size, cut, never followed, and can only end up as words in a candidate file.

## Each day

```yaml
maintain:
  options: true        # off by default
```

`maintain` then looks, once a day, for options for one part: not looked at in 30 days, with a trial before without, fewest options first. It takes
a part whose words were chosen (`search:`, or a kind of model), and with an author also any part with a trial. The new files go on a branch with a
pull request. While one waits no other is looked for. What a closed one held is not offered again. Nothing is sent before you set this.
