"""The artifact format (docs/artifacts.md; schemas/morphogen-{artifact,map,catalog,blueprint}.v1.json), checked as
schemas only: nothing in Morphogen reads these files yet.

- every schema is a valid draft 2020-12 schema, and every artifact example in docs/artifacts.md validates;
- a cell's, an interface's, an option's and the settings' `morphogen` blocks are spec.morphogen's, unchanged;
- the Backstage table in docs/artifacts.md holds for the catalogs this repository has: each is translated by the
  table into Map and Catalog documents that validate, and nothing in spec.morphogen is lost on the way;
- what the format refuses stays refused.

jsonschema and referencing come with the `mcp` dependency (uv.lock)."""

import copy
import json
import re
import unittest
from pathlib import Path

import yaml
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

HERE = Path(__file__).resolve().parents[1]
SCHEMAS = HERE / "schemas"
KINDS = ("artifact", "map", "catalog", "blueprint", "searchspace")


def registry() -> Registry:
    resources = []
    for f in SCHEMAS.glob("morphogen-*.v1.json"):
        doc = json.loads(f.read_text())
        resources.append((doc["$id"], Resource.from_contents(doc)))
    return Registry().with_resources(resources)


def validator(kind: str = "artifact") -> Draft202012Validator:
    return Draft202012Validator(json.loads((SCHEMAS / f"morphogen-{kind}.v1.json").read_text()), registry=registry())


def errors(doc, kind: str = "artifact") -> list[str]:
    return [e.message for e in validator(kind).iter_errors(doc)]


def doc_examples() -> list[dict]:
    text = (HERE / "docs/artifacts.md").read_text()
    out = []
    for block in re.findall(r"```yaml\n(.*?)```", text, re.S):
        d = yaml.safe_load(block)
        if isinstance(d, dict) and d.get("apiVersion") == "morphogen/v1" and isinstance(d.get("spec"), dict):
            out.append(d)
    return out


# The Backstage table in docs/artifacts.md, as code: a reference reading for these tests, not Morphogen's reader.
CELL_KINDS = {"component", "system", "domain", "airesource", "resource"}


def _evidence(meta: dict) -> list[dict]:
    lines = ((meta.get("annotations") or {}).get("morphogen.dev/evidence") or "").splitlines()
    out = []
    for line in filter(str.strip, lines):
        trust, source, quote = (p.strip() for p in line.split("|", 2))
        out.append({"trust": trust, "source": source, "quote": quote.strip('"')})
    return out


def from_backstage(entities: list[dict], name: str) -> list[dict]:
    """Backstage entities -> one Map and one Catalog document, by docs/artifacts.md's table."""
    cells, interfaces, roles, options, settings = [], [], [], [], None
    for e in entities:
        kind, meta, spec = e["kind"].lower(), e["metadata"], dict(e.get("spec") or {})
        m = dict(spec.pop("morphogen", None) or {})
        common = {"name": meta["name"]}
        for k in ("description",):
            if meta.get(k):
                common[k] = meta[k]
        for k in ("owner", "lifecycle", "type"):
            if spec.get(k):
                common[k] = spec[k]
        place = spec.get("subcomponentOf") or spec.get("system") or spec.get("domain") or spec.get("subdomainOf")
        if place and place != meta["name"]:
            common["in"] = place
        if ev := _evidence(meta):
            common["evidence"] = ev
        if kind == "api":
            if spec.get("definition"):
                common["definition"] = spec["definition"]
            interfaces.append(common | ({"morphogen": m} if m else {}))
        elif kind == "component" and spec.get("type") == "role":
            common.pop("type")
            roles.append(common | {"provides": spec.get("providesApis") or []})
        elif kind == "component" and spec.get("lifecycle") == "candidate":
            options.append(common | {"provides": spec.get("providesApis") or []} | ({"morphogen": m} if m else {}))
        elif kind in CELL_KINDS:
            if kind == "system":
                own = {k: m.pop(k) for k in list(m) if k in ("sandbox", "sandbox_image", "budget", "autonomy", "defaults")}
                if own:
                    settings = own
            consumes = (spec.get("consumesApis") or []) + (spec.get("dependsOn") or [])
            cells.append(common | {"kind": kind, "provides": spec.get("providesApis") or [], "consumes": consumes}
                         | ({"morphogen": m} if m else {}))
    head = {"apiVersion": "morphogen/v1"}
    mp = head | {"kind": "Map", "metadata": {"name": name},
                 "spec": {"cells": cells, "interfaces": interfaces} | ({"settings": settings} if settings else {})}
    cat = head | {"kind": "Catalog", "metadata": {"name": name, "system": name},
                  "spec": {"roles": roles, "options": options}}
    return [mp, cat]


def backstage_entities(root: Path) -> list[dict]:
    from morphogen import backstage
    entities, _ = backstage.read([backstage.ROOT], backstage.fs_reader(root))
    return entities


def morphogen_blocks(entities: list[dict]) -> list[dict]:
    return [e["spec"]["morphogen"] for e in entities if (e.get("spec") or {}).get("morphogen")]


def morphogen_blocks_of(docs: list[dict]) -> list[dict]:
    out = []
    for d in docs:
        s = d["spec"]
        for item in s.get("cells", []) + s.get("interfaces", []) + s.get("options", []):
            if "morphogen" in item:
                out.append(item["morphogen"])
        if "settings" in s:
            out.append(s["settings"])
    return out


class Schemas(unittest.TestCase):
    def test_each_is_a_valid_schema_with_its_own_id(self):
        for k in KINDS:
            doc = json.loads((SCHEMAS / f"morphogen-{k}.v1.json").read_text())
            Draft202012Validator.check_schema(doc)
            self.assertEqual(doc["$id"], f"https://github.com/OpenReplicant/Morphogen/schemas/morphogen-{k}.v1.json")

    def test_the_examples_in_the_doc_validate(self):
        examples = doc_examples()
        self.assertEqual({d["kind"] for d in examples}, {"Map", "Catalog", "Blueprint", "SearchSpace", "Location"})
        for d in examples:
            self.assertEqual(errors(d), [], d["kind"])
            if d["kind"] != "Location":
                self.assertEqual(errors(d, d["kind"].lower()), [], d["kind"])

    def test_the_doc_map_is_morphogens_own_catalog(self):
        """The Map example is catalog-info.yaml's cell `topwords`, its rules word for word."""
        mp = next(d for d in doc_examples() if d["kind"] == "Map" and d["spec"].get("cells"))
        cell = next(c for c in mp["spec"]["cells"] if c["name"] == "topwords")
        ours = next(e for e in backstage_entities(HERE) if e["metadata"]["name"] == "topwords")
        self.assertEqual(cell["morphogen"], ours["spec"]["morphogen"])


class Backstage(unittest.TestCase):
    """docs/artifacts.md's table, on the catalogs this repository has: they translate, validate and keep every
    spec.morphogen block."""

    def check(self, root: Path, name: str):
        entities = backstage_entities(root)
        docs = from_backstage(entities, name)
        for d in docs:
            self.assertEqual(errors(d), [], f"{root}: {d['kind']}")
        self.assertCountEqual(map(json.dumps, morphogen_blocks_of(docs)), map(json.dumps, morphogen_blocks(entities)))

    def test_morphogens_own_catalog(self):
        self.check(HERE, "morphogen-dogfood")

    def test_the_fernhill_demo(self):
        """Roles, candidates with evidence, Resources, Groups (dropped), and a System with settings."""
        self.check(HERE / "demos/fernhill/engagement", "fernhill")


class Refused(unittest.TestCase):
    def base_map(self):
        return copy.deepcopy(next(d for d in doc_examples() if d["kind"] == "Map" and d["spec"].get("cells")))

    def base_blueprint(self):
        return copy.deepcopy(next(d for d in doc_examples() if d["kind"] == "Blueprint"))

    def base_search(self):
        return copy.deepcopy(next(d for d in doc_examples() if d["kind"] == "SearchSpace"))

    def test_a_field_spec_morphogen_does_not_define(self):
        d = self.base_map()
        d["spec"]["cells"][0]["morphogen"]["answers"] = "heldout.jsonl"
        self.assertTrue(errors(d))

    def test_what_the_map_holds_is_not_repeated_in_morphogen(self):
        d = self.base_map()
        d["spec"]["cells"][0]["morphogen"]["in"] = "elsewhere"
        self.assertTrue(errors(d))

    def test_another_api_version(self):
        d = self.base_map()
        d["apiVersion"] = "morphogen/v2"
        self.assertTrue(errors(d))

    def test_an_unknown_top_level_or_spec_field(self):
        d = self.base_map()
        d["spec"]["blueprint"] = {}
        self.assertTrue(errors(d))

    def test_a_requirement_with_both_a_check_and_a_kpi_or_neither(self):
        d = self.base_blueprint()
        r = d["spec"]["requirements"][0]
        r["check"] = "true"
        self.assertTrue(errors(d))
        del r["check"], r["kpi"]
        self.assertTrue(errors(d))

    def test_a_kpi_with_no_bound(self):
        d = self.base_blueprint()
        d["spec"]["requirements"][0]["kpi"] = {"metric": "double_bookings_per_year", "observer": "otel"}
        self.assertTrue(errors(d))

    def test_an_unknown_progress_method(self):
        d = self.base_blueprint()
        d["spec"]["progress"] = {"method": "vibes"}
        self.assertTrue(errors(d))

    def test_a_location_with_a_glob(self):
        loc = {"apiVersion": "morphogen/v1", "kind": "Location", "metadata": {"name": "x"},
               "spec": {"targets": ["catalogs/*.yaml"]}}
        self.assertTrue(errors(loc))

    def test_evidence_with_an_unknown_trust(self):
        d = self.base_map()
        d["spec"]["cells"][0]["evidence"] = [{"trust": "certain", "source": "a.md:L1"}]
        self.assertTrue(errors(d))


    def test_a_knob_with_no_place_in_its_file_or_two(self):
        d = self.base_search()
        knob = d["spec"]["knobs"][0]
        del knob["key"]
        self.assertTrue(errors(d))
        knob.update(key="a.b", constant="B")
        self.assertTrue(errors(d))

    def test_a_knob_whose_bounds_do_not_fit_its_type(self):
        for i, change in ((0, {"range": None}), (0, {"choices": [1, 2]}), (2, {"range": [0, 1]}), (1, {"choices": [True, False]})):
            d = self.base_search()
            knob = d["spec"]["knobs"][i]
            for k, v in change.items():
                knob.pop(k) if v is None else knob.__setitem__(k, v)
            self.assertTrue(errors(d), (i, change))

    def test_metrics_with_no_primary_or_two(self):
        d = self.base_search()
        d["spec"]["metrics"][0].pop("primary")
        self.assertTrue(errors(d))
        d["spec"]["metrics"][0]["primary"] = d["spec"]["metrics"][1]["primary"] = True
        self.assertTrue(errors(d))

    def test_a_search_without_a_budget_or_a_gate(self):
        for k in ("budget", "gate", "optimizer"):
            d = self.base_search()
            del d["spec"][k]
            self.assertTrue(errors(d), k)
        d = self.base_search()
        d["spec"]["budget"] = {}
        self.assertTrue(errors(d))

    def test_a_gate_the_judge_does_not_apply(self):
        d = self.base_search()
        d["spec"]["gate"]["mode"] = "trust-the-search"
        self.assertTrue(errors(d))

    def test_an_evaluation_that_names_held_out_answers(self):
        d = self.base_search()
        d["spec"]["evaluate"]["answers"] = "heldout.jsonl"
        self.assertTrue(errors(d))

if __name__ == "__main__":
    unittest.main()
