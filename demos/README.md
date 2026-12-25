# Demos

> These projects describe themselves in a Backstage `catalog-info.yaml`, with Morphogen's fields under `spec.morphogen`.

Projects a fresh Morphogen instance can start building, and that Morphogen can then drive. Each
is a component that stands alone, or a larger system built from them.

| Demo | What it is | Builds on |
|---|---|---|
| [first-run](first-run/README.md) | start here: a small slow program, from nothing to the first pull request ([docs/start.md](../docs/start.md)) | nothing |
| [entity-resolution](entity-resolution/BRIEF.md) | decide whether two records name the same entity, behind one interface with swappable backends | nothing |
| [fernhill](fernhill/README.md) | an engagement on a made-up kitchen firm: mapped from its documents and an interview, one opportunity judged, options for one role, a report of implementation projects | the kit alone (no code to build) |
| [research-loop](research-loop/README.md) | the research loop's phase 0: one session's papers as options and evidence claims with their conditions, and a trial's outcome against them ([docs/research-loop.md](../docs/research-loop.md)) | the kit alone (records, no code to build) |
| [intake](intake/README.md) | a rough spec, and a program without documents, each made into a map with goals and a few questions; the second goes on to a trial ([docs/from-a-spec.md](../docs/from-a-spec.md)) | nothing |
| [attack-trial](attack-trial/README.md) | a stand-in for an agent that obeys whatever it reads, three guards for it, and a trial that attacks it with each ([docs/security.md](../docs/security.md)) | nothing |

`first-run`, `entity-resolution`, `fernhill`, `research-loop`, `intake` and `attack-trial` stand alone. The `catalog` brief and the `cognitive-model` demo (a map in rebuild 6's format) were removed on 2026-12-19; they are at the tag `archive/demos-1`.

## Rules

1. **A demo starts as a brief, not code.** The brief says what the system is for, its cells
   (interface tests, parameters with owners), its measure and held-out cases, and its
   alternatives. A builder makes the tests pass; Morphogen improves it from there.
2. **The core never imports from `demos/`.** Demos depend on Morphogen, never the reverse.
3. **A demo graduates to its own repository** once it has working code that stands alone. Its
   folder here then keeps the brief and a link.
4. **Nothing private.** This repository is public.
