# Artifacts: the map, catalogs and blueprints as files (v1, draft 2026-12-17)

Status: a draft format, schemas and docs only. Nothing in Morphogen reads these files yet: today the judge reads
Backstage `catalog-info.yaml` ([contract.md](contract.md)). Pointing Morphogen at these files, with the Backstage reader
as an adapter, is a later step (Substrate S-308, the plan's step 5).

Morphogen keeps a system's shape by reading three kinds of file, versioned in git:

| Kind | Says | Written by | Schema |
|---|---|---|---|
| **Map** | what the system is: its cells, interfaces and the judge's settings | graphboard's system mapper, or a person | [`schemas/morphogen-map.v1.json`](../schemas/morphogen-map.v1.json) |
| **Catalog** | the options for a role: what could fill a slot, with evidence | graphboard's catalog researcher, or a person | [`schemas/morphogen-catalog.v1.json`](../schemas/morphogen-catalog.v1.json) |
| **Blueprint** | what the system should be: the cells and interfaces it should have, which are open to choice, and its requirements | graphboard's blueprint designer, approved by a person | [`schemas/morphogen-blueprint.v1.json`](../schemas/morphogen-blueprint.v1.json) |

A fourth kind, **Location**, lists the files to read, as Backstage's does. The rules a cell is judged by are not
new: a cell's `morphogen` block is `spec.morphogen` as [`morphogen-spec.v1.json`](../schemas/morphogen-spec.v1.json)
defines it, unchanged, so everything the judge enforces today carries over word for word.

## Every file

```yaml
apiVersion: morphogen/v1      # the format and its version
kind: Map                     # Map, Catalog, Blueprint or Location
metadata:
  name: fernhill              # unique per kind within the files read
  system: fernhill            # Catalog and Blueprint: the system it is for (a Map's name is its system)
  description: ...
spec: {}                      # the kind's own fields, below
```

- **One document or several per file**, YAML or JSON. A file is the unit a person reviews, so a mapper may split a
  large map by subsystem: several `Map` documents with the same `metadata.name` are one map, and a cell or interface
  may appear in only one of them.
- **Versions.** `apiVersion` names the format. A change that would refuse a file the previous version accepted gets a
  new `apiVersion` (`morphogen/v2`) and new schema files; additions that old files still satisfy keep `v1`. The content
  is versioned by git, so a file carries no revision number of its own.
- **References** are Backstage's: `[kind:][namespace/]name`, lowercased, an omitted namespace the file's own (`default`
  unless `metadata.namespace` says otherwise), an omitted kind the field's default. A cell is named by its name in
  the `default` namespace and `namespace/name` elsewhere, as today.
- **Evidence.** Any cell, interface, role, option or requirement may carry `evidence`: a list of `{trust, source,
  quote}`, where `trust` is `derived` (from code, config or the running system), `stated` (a document or a person),
  `inferred` (an agent while it worked), `asserted` (the operator) or `test-backed` (a passing test), as BRIEF.md's
  table of sources has them. `source` is a path with a line (`material/tools.md:L12`), `path#symbol` or a URL. This is
  the `morphogen.dev/evidence` annotation the catalog skill writes today, as data rather than text.
- **No held-out data**, in any kind: cells name their scorer, requirements name their check, and the answers stay
  in the operator's files.

## Map

What the system is. Today's catalog, without Backstage's envelope:

```yaml
apiVersion: morphogen/v1
kind: Map
metadata: {name: morphogen-dogfood}
spec:
  settings: {}                          # the judge's settings: SystemSettings, on the System in Backstage
  cells:
    - name: topwords
      kind: component                   # component, system, domain or airesource; resource for what is outside
      type: library                     # Backstage's spec.type, kept for the round trip
      description: The dogfood toy, the k most frequent words of a text.
      owner: user:default/openreplicant
      lifecycle: experimental
      location: dogfood/topwords        # where it lives: a path, path#symbol, path:key, a bom-ref or a URL
      provides: []                      # interfaces it provides (providesApis)
      consumes: []                      # interfaces it consumes (consumesApis, dependsOn)
      morphogen:                        # spec.morphogen's cell fields, unchanged; no `run`, no cell: structure
        dir: dogfood
        change: dogfood/topwords/core.py
        run: python bench.py
        score: python score.py
        better: {accuracy: {higher: true, min: 0.02, gain: absolute, aggregate: mean}}
        tests: python -m unittest -q test_topwords
        rounds: {warmup: 0, repeats: 2, max_repeats: 2}
  interfaces: []                        # API entities: name, type, owner, lifecycle, and `morphogen` (tests, external)
```

That is Morphogen's own `catalog-info.yaml` (the cell `topwords`) as a map. A cell's `in` names the cell it sits in
(`subcomponentOf`, `system` or `domain` in Backstage); `topwords` sits in none.

`settings` appears in at most one document of a map. A `resource` cell is never judged: it is what `dependsOn`
names outside the catalog (a database, a SaaS account), kept so the map shows what the system leans on.

## Catalog

The options for one or more roles. A role is a slot; an option is something that could fill it. Neither is ever a
cell, so a catalog never changes what the judge judges: a blueprint or a person chooses from it.

```yaml
apiVersion: morphogen/v1
kind: Catalog
metadata: {name: job-scheduling, system: fernhill}
spec:
  roles:
    - name: job-scheduling
      in: fernhill
      provides: [xero-invoices]         # what anything filling it must provide
      description: the four needs, written before looking
  options:
    - name: fergus
      type: service
      owner: group:default/directors
      provides: [xero-invoices]
      source: {kind: saas, url: "https://fergus.com/uk/"}   # or {kind: package, ref: "pypi:httpx==0.28.1"}, ...
      morphogen:                        # spec.morphogen on a candidate Component, unchanged
        fills: component:default/job-scheduling
        licence: proprietary (SaaS subscription)
        evaluation: {result: not measured}
      evidence:
        - {trust: stated, source: "https://fergus.com/uk/", quote: "The Fergus mobile app works seamlessly across Apple iOS and Android."}
  interfaces: []                        # interfaces the options name that the map does not have yet
```

`source.kind` is one of `package`, `container`, `saas`, `mcp`, `skill`, `model`, `repository` or `other`; a
`package` or `container` names its pinned reference in `ref`. The supply-chain evidence BRIEF.md asks for (registry
age, OSV, Scorecard, provenance, licence) goes in `evidence` or `morphogen.evaluation`. Allowed choices still come
only from a cell's `change` at the base commit: listing an option here allows nothing.

## Blueprint

What the system should be. A blueprint has the map's shape plus two things a map cannot say: which parts are open
to choice, and the requirements that say when the system is there. The example is illustrative (the fernhill demo has
no blueprint, and its test files are made up here).

```yaml
apiVersion: morphogen/v1
kind: Blueprint
metadata: {name: fernhill-2027, system: fernhill}
spec:
  from: fernhill                        # the map it starts from; leave out to build from an empty map
  cells:
    - name: scheduling
      in: fernhill
      choose: {role: job-scheduling, from: [job-scheduling]}   # open to choice: any option the named catalogs list
    - name: office-diary
      remove: true                      # in the map now, not in the blueprint
  interfaces:
    - name: xero-invoices
      morphogen: {tests: python -m unittest -q tests.test_xero_contract}
  requirements:
    - name: no-double-bookings
      about: [scheduling]
      kpi: {metric: double_bookings_per_year, max: 0}
    - name: invoices-without-retyping
      about: [scheduling, xero-invoices]
      check: python -m unittest -q tests.test_invoice_flow   # exit 0: met
      weight: 2
  progress: {method: share}
```

- **Cells and interfaces** in a blueprint have the map's fields. One named in both is one the blueprint changes;
  one only in the blueprint is to be built; `remove: true` marks one to take away. A cell with `choose` instead of
  a fixed identity is open to choice among the options of the named catalogs that fill the role.
- **Requirements** each have a `check` (a command; exit 0 means met) or a `kpi` (a metric an observer reports, with
  `min` and/or `max`), never both, an optional `weight` (default 1) and the cells or interfaces they are `about`.
- **Progress.** v1 defines one method, `share`: the weighted share of requirements met, where every cell and
  interface the blueprint adds or changes also counts as a requirement met when the map has it and its interface
  tests pass. How the judge should weigh progress toward the blueprint against the base is still open (the plan's
  question 7); `method` leaves room for another.
- **A blueprint is the operator's**, like `better` and the held-out answers: it says what better means for the
  whole system. An agent may draft one on a branch; a person approves it, and a candidate that changes a blueprint
  is refused, as one that changes the catalog is today.

## Location

```yaml
apiVersion: morphogen/v1
kind: Location
metadata: {name: fernhill-files}
spec: {targets: [map.yaml, catalogs/scheduling.yaml, blueprints/fernhill-2027.yaml]}
```

Reading starts at `morphogen.yaml` at the repository root. Targets are paths inside the repository, as Backstage's
are; no globs. This works the same whether the files sit beside the system's code or in a repository of their own
(the plan's question 6 is which).

## The rules the files keep

The rules in [contract.md](contract.md) carry over to every kind: the judge reads the files from the base commit;
a candidate that changes, adds or removes one is refused; `morphogen.local.yaml` stays the operator's; no held-out
data; a cell's `change` must not cover what judges it; a person marks the cells and approves the blueprint. The
files are written by graphboard's agents from Cognee and exported to git; Morphogen never reads Cognee.

## Backstage: one import and one export

Both directions are lossless for maps and catalogs. Blueprints have no Backstage form.

| These files | Backstage |
|---|---|
| a Map's `cells` of kind component, system, domain, airesource, resource | entities of that kind |
| a cell's `in` | `subcomponentOf` (a Component in a Component), `system` or `domain` (`subdomainOf` for a Domain) |
| `provides`, `consumes` | `providesApis`; `consumesApis`, or `dependsOn` for a resource or a cell that is not an API |
| `owner`, `lifecycle`, `type`, `description` | `spec.owner`, `spec.lifecycle`, `spec.type`, `metadata.description` |
| a cell's `morphogen` | `spec.morphogen` on its entity |
| a Map's `settings` | `spec.morphogen` on the System of that name (merged with its cell fields, if it is also a cell) |
| `interfaces` | API entities, `morphogen` as `spec.morphogen` |
| a Catalog's `roles` | Components with `spec.type: role` |
| a Catalog's `options` | Components with `spec.lifecycle: candidate`, `morphogen` as `spec.morphogen` |
| `evidence` | the `morphogen.dev/evidence` annotation, one `trust \| source \| "quote"` line each |
| `location`, `source` | the `backstage.io/source-location` annotation; `source` also as `morphogen.dev/source` |
| a Location | a Backstage Location (`catalog-info.yaml` at the root) |

What Backstage defines and these files do not (`links`, `tags`, `definition`, kinds such as `Group` and `User`) is
dropped on import, as the judge ignores it today.

## Open, the owner's to decide

- Where the files live: beside each governed system's code, or in one repository per system that Morphogen holds
  (question 6). The format works either way.
- What a blueprint holds and how progress toward it is scored (question 7). v1's suggestion: both a check per
  component and interface and KPI thresholds, all as requirements, scored as a weighted share.
