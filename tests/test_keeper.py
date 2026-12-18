"""The keeper's orchestrator as files (keeper/: a Map, a Catalog and their Location; docs/artifacts.md). Checked as
data only: each document validates against its schema, every reference resolves, and each role has one minimal pick.
Nothing judges these files: no cell has a `morphogen` block, and Morphogen's own catalog does not name them."""

import unittest
from pathlib import Path

import yaml

from tests.test_artifacts import errors

KEEPER = Path(__file__).resolve().parents[1] / "keeper"


def docs(name):
    return list(yaml.safe_load_all((KEEPER / name).read_text()))


class KeeperFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (loc,) = docs("morphogen.yaml")
        cls.loc = loc
        cls.all = {t: docs(t) for t in loc["spec"]["targets"]}
        cls.map = next(d for ds in cls.all.values() for d in ds if d["kind"] == "Map")
        cls.cat = next(d for ds in cls.all.values() for d in ds if d["kind"] == "Catalog")
        cls.cells = {c["name"]: c for c in cls.map["spec"]["cells"]}
        cls.ifaces = {i["name"] for i in cls.map["spec"]["interfaces"]}
        cls.roles = {r["name"]: r for r in cls.cat["spec"]["roles"]}

    def test_every_document_validates(self):
        self.assertEqual(errors(self.loc), [])
        for name, ds in self.all.items():
            for d in ds:
                self.assertEqual(errors(d), [], name)

    def test_the_location_names_every_file(self):
        self.assertEqual(sorted(self.all), sorted(p.name for p in KEEPER.glob("*.yaml") if p.name != "morphogen.yaml"))

    def test_the_map_resolves(self):
        for c in self.cells.values():
            if "in" in c:
                self.assertIn(c["in"], self.cells, c["name"])
            for i in c.get("provides", []) + c.get("consumes", []):
                self.assertIn(i, self.ifaces, c["name"])
            self.assertNotIn("morphogen", c, f"{c['name']}: nothing in the keeper's map is judged yet")

    def test_each_role_fills_a_cell_and_has_one_minimal_pick(self):
        self.assertEqual(self.cat["metadata"]["system"], self.map["metadata"]["name"])
        filled = set()
        for r in self.roles.values():
            self.assertIn(r["in"], self.cells, r["name"])
            cell = r["description"].split()[1].rstrip(".")
            self.assertTrue(r["description"].startswith("Fills "), r["name"])
            self.assertIn(cell, self.cells, r["name"])
            filled.add(cell)
            picks = [o["name"] for o in self.cat["spec"]["options"]
                     if o["morphogen"]["fills"] == f"component:default/{r['name']}"
                     and o["morphogen"]["evaluation"]["result"].startswith("minimal pick")]
            self.assertEqual(len(picks), 1, (r["name"], picks))
        parts = {n for n, c in self.cells.items() if c.get("in") == "keeper-orchestrator"}
        self.assertEqual(filled, parts)

    def test_every_option_fills_a_role_and_nothing_is_claimed_as_measured(self):
        for o in self.cat["spec"]["options"]:
            role = o["morphogen"]["fills"].removeprefix("component:default/")
            self.assertIn(role, self.roles, o["name"])
            self.assertIn("not measured", o["morphogen"]["evaluation"]["result"], o["name"])
            if o["source"]["kind"] == "package":
                self.assertRegex(o["source"].get("ref", ""), r"^hex:[a-z0-9_]+==\d+\.\d+\.\d+$", o["name"])

    def test_morphogens_own_catalog_does_not_name_these_files(self):
        root = (KEEPER.parent / "catalog-info.yaml").read_text()
        self.assertNotIn("keeper/", root)


if __name__ == "__main__":
    unittest.main()
