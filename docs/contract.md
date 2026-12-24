# The mapping contract: files between a mapper and Morphogen

Morphogen works on cells: parts of a system marked as optimisable, with rules saying what may change and
how the change is judged.

*2026-12-24:* mapping is part of Morphogen too (its `map` skill writes these files; [BRIEF.md](../BRIEF.md)). What
follows holds for any other mapper, and for the judge, which only reads the map. It does not build the map its cells sit in. A mapper does: graphboard (formerly
mapkit) is the recommended one, and Substrate is the first system wired this way (graphboard, Cascode and
Morphogen). A person writing one cell by hand is also a mapper.

The mapper and Morphogen share files only, in both directions. Neither imports the other's code or reads
the other's store. Each file format below has a published, versioned schema, so either side can check
the other's output without the other's code.

*Current direction, 2026-12-17 (Substrate S-308):* files stay the contract. The map (what a system is), catalogs (the
options for a role) and blueprints (what the system should be) join cells in `morphogen-spec`, each with a versioned
schema, written by graphboard's agents from Cognee; Backstage entity files become one import and export rather than
the format Morphogen reads. The draft format is [artifacts.md](artifacts.md) (schemas only; nothing reads it yet).
Until Morphogen reads it, the tables below are what the code reads.

| Direction | Files | Schema |
|---|---|---|
| map to Morphogen | Backstage entity files: `catalog-info.yaml` at the repository root and the files its `Location` entities name | [`schemas/morphogen-spec.v1.json`](../schemas/morphogen-spec.v1.json) for `spec.morphogen`; Backstage's own descriptor format for the rest |
| Morphogen to map | evidence records: verdicts, probes, measurements | [`schemas/evidence-record.v1.json`](../schemas/evidence-record.v1.json) |
| a running component to Morphogen (PLAN 8u) | events: what a component's own monitor saw in use | `event.v1`: schemas/event.v1.json |

## Map to Morphogen: the catalog

Morphogen reads the catalog with no Backstage server. What it takes from each entity:

| Backstage | Morphogen reads it as |
|---|---|
| `Component`, `System`, `Domain`, `AiResource` | a cell, named by `metadata.name` (`namespace/name` outside `default`) |
| `subcomponentOf`, `system`, `domain`, `subdomainOf` | the cell it sits in |
| `API` | an interface |
| `providesApis`, `consumesApis` | what the cell provides and consumes |
| `dependsOn` | consumes: provided by that entity if it is a cell, else external |
| `Location` targets | more files to read, inside the repository |
| `spec.owner`, `spec.lifecycle` | who approves the cell's candidates; what `autonomy` keys on |
| `spec.morphogen` on a cell's entity | the cell's rules: `change`, `run`, `better`, `tests`, `score`, ... |
| `goal`, `no_trial` in `spec.morphogen` | what a part is to get better at, and why it has no trial yet: for `maintain` and the KPI file, never for the judge |
| `spec.morphogen` on an `API` | the interface's `tests`, and `external` |
| `spec.morphogen` on one `System` | the project's settings (`sandbox`, `sandbox_image`, `budget`, `autonomy`) and `defaults` |
| `spec.lifecycle: candidate` | an option for a role: never a cell |
| `spec.type: role` | a role (a slot options can fill): never a cell |

An entity with no `spec.morphogen.run` is not judged: it is structure, which places cells and carries interfaces, or a
part that `morphogen maintain` measures by its trial (`questions/trials/PART.yaml`). Everything else Backstage defines (`type`,
`definition`, `links`, `tags`, kinds such as `Group`, `User` and `Template`) is ignored, so a mapper may
write as much of Backstage as it likes.

**Rules the mapper must keep:**

1. **The catalog is the judge's rules.** The judge reads it from the base commit, which must be on the
   trunk. A candidate that changes, adds or removes a catalog file is refused. So a mapper's new or
   changed cells reach the trunk only through review, like any change to the rules. A mapper may draft
   cells on a branch or as a pull request; it never commits rules to the trunk unreviewed.
2. **`morphogen.local.yaml` is the operator's, never the mapper's.** It names the held-out answers, the
   inputs, the trunk, the sandbox and the verdict budget, and stays uncommitted. A mapper never writes it
   and never needs to read it.
3. **No held-out data in the catalog.** Cells name their scorer and tests. The answers they score
   against live outside the repository.
4. **A cell's `change` must not cover what judges it:** its tests, its `run` workload, or its scorer.
   The scorer runs from the base wherever it lies; tests and the workload run in the candidate's
   checkout. The judge refuses such a cell on the base and `status` reports it (8e); a cell whose
   workload is what changes says `runs_what_it_changes: true`, and its tests are never exempt.
5. **A person marks the cells.** Which parts become cells, and their rules, are a person's decision,
   marked in the map. A mapper exports them; it never infers rules on its own.

## Morphogen to map: evidence

Every verdict, probe and measurement is an evidence record (schema above). A mapper ingests them as
facts observed about a cell: what was measured, what passed, what was refused and why.

- **Fields a mapper uses:** `kind` (`verdict`, `probe`, `measurement`), `verdict` (`pass` or `fail`),
  `subject` (the cell), `refs` (base and candidate commits), `outcome` (what was measured and checked),
  `gate` (who may merge a pass), `trust` (`measured`: the judge on the real system; `simulated`: on a
  model of it), `heldout` (the held-out set's digest and its verdict count, from PLAN 8c), `at`, `seq`.
- **Only the judge writes `measured` and `simulated`.** A mapper treats anything else in the log as a
  claim, not a measurement. The improve loop writes one such kind, `version` (by `improve`): a version it tried,
  with its parent in `refs.parent` and the seq of the judge's probe behind each score in `outcome.scores`.
- **The chain.** Each record holds `seq`, `prev` (the previous record's `hash`; 64 zeros for the first)
  and `hash`: SHA-256 of the record's canonical JSON (keys sorted, separators `,` and `:`, UTF-8,
  without `hash`). A reader can check the whole chain with these rules alone.
- **Never per-case data.** Records hold counts (cases, groups, wins, losses), never a held-out case or
  its value, so evidence can be shared without the answers.

**Where the records are:** in SQLite under git's own directory (`<git common dir>/morphogen/evidence.db`),
and, one line of canonical JSON per record in `seq` order, in a JSON Lines file at a stable path:
`<git common dir>/morphogen/evidence.jsonl` by default, or `evidence_file` in `morphogen.local.yaml`. Every
record the log takes is appended to the file, which catches up on the next append if it ever falls behind;
the log decides. `morphogen evidence --export FILE` writes the same lines anywhere. When the judge is another
Unix user (intake), the operator points `evidence_file` at a place the author's side can read. Records hold
no held-out cases, so sharing the file shares no answers. A mapper reads the file; nothing is pushed.

**A mapper's copy is an anchor.** The chain shows an edited record, but a log rewritten from the edit to its
end, every hash recomputed, is a chain again. The copy a mapper keeps shows it: `morphogen evidence --verify
--against COPY.jsonl` names the first record the log no longer holds as the copy does. So a mapper should
keep the lines it has read, not only what it derived from them.

## A running component to Morphogen: events (PLAN 8u)

The improver's live Monitor. Any component in use (an agent harness, a service) appends one JSON object per line
to an events file; the improver reads it as one optional trigger for its loop (8g). A mapper may ingest the same
file for knowledge (signature, diagnosis, fix, verdict), and offer what it learns back only as files.

```json
{"schema": "event.v1", "at": "2026-12-08T14:02:11Z", "source": "component:s1pair",
 "entity": "component:tau2-retail-skill", "cell": "tau2-retail-skill",
 "versions": {"harness": "09118fc", "skill": "5cf44756"}, "run": "runs/t2-pair-flash-precond-train74",
 "kind": "s2_invalid", "signature": "s2_invalid:unknown params requires__*",
 "detail": "unknown params ['requires__confirmed', 'requires__order_ok'] for exchange_delivered_order_items",
 "severity": "warn", "stop": false, "first_seen": true}
```

- Required: `schema`, `at`, `source`, `entity` (a Backstage reference, so a mapper joins it to the map),
  `signature` (the normalised form events are grouped and matched by), `kind`, `severity`. Optional: `cell`,
  `versions`, `run`, `detail`, `stop`, `first_seen`.
- **Never in an event:** held-out cases or answers, reward, labels, scores. The judge never reads events; an
  event can start a candidate, never decide one.
- The component owns its events file and its own fast reactions (stop, retry); Morphogen only reads it.
- Read by `morphogen improve --events FILE` (morphogen/events.py). A line that is not an `event.v1` record,
  or that holds a key named like a score or held-out data at any depth (`reward`, `labels`, `gold`, `answers`,
  `score`, ...), is reported and skipped.
- **The router's output** is `diagnosis.v1`, one JSON object per line: `signature`, `cell`, `approach` (an
  optimizer the cell approves, or `any`), `confidence` (0 to 1), `why`. A router given as a command reads the
  first event of each signature (plus `count`) on standard input and writes these on standard output.

## What moves, and when

Under this contract the mapping skills belong with the mapper:

| Now in Morphogen | Goes to | When |
|---|---|---|
| `map` skill (take a system apart into entity files) | graphboard | once graphboard writes the same entity files |
| `catalog` and `research` skills (options for a role) | graphboard | same |
| `research-loop` skill, `morphogen/research.py`, the research site (`site/`, `morphogen/site.py`) | graphboard, or a repository of their own | same; nothing in the judge imports them |
| `status` (where a project stands, read from the files) | stays: it reads the contract's files | |
| `morphogen` skill, `worker` and `reviewer` agents | stay: the improver's | |

Nothing moves before graphboard produces the same files. Until then both work, and nothing breaks for
anyone using the skills.

## mapkit's answers (2026-12-06; mapkit is now graphboard)

- **Entity files:** an export step from mapkit's own typed graph (`map.yaml`), not yet built. It writes
  only to a branch or a path the owner reviews, never to the trunk, and never `morphogen.local.yaml`.
  Cells are the items a person marked.
- **Evidence:** read as the JSON Lines file, the chain verified with the rules above, each record attached
  to its cell's item under a proof kind of its own ("measured by the judge", citing `seq` and `hash`),
  not one of mapkit's weaker kinds (stated, inferred, recalled). mapkit asks that the file's path stay
  stable.
- **Options for a role:** mapkit's catalogs are slots with compatible options and ports; `fills` maps to a
  slot, and `licence`, `docs` and `parameters` would become properties of the option. Not mapped until
  the judge reads those fields.
- **Rule 4:** mapkit's export checks it and warns; since 8e the judge also refuses such a cell.
- **Per-case data:** none in the evidence, by design, so no view of which documents changed. Accepted.
