"""The map as a file for a page (morphogen/sysmap.py), and that maintain writes it."""

import json
import unittest

import yaml

from morphogen import sysmap
from tests.test_maintain import Base

CATALOG = """apiVersion: backstage.io/v1alpha1
kind: System
metadata: {name: app, title: The app, description: Answers.}
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: reader}
spec:
  type: agent
  system: app
  owner: x
  consumesApis: [chat, web]
  dependsOn: [resource:gpu, component:not-there]
  morphogen:
    goal: {measure: seconds to an answer, better: lower, target: 60}
    change:
    - words.md
    # fewer is faster
    - "set.json:a.steps in 1..9"
    - "set.json:b.steps in 1..9"
    - set.json:api_key
    - set.json:deep
    - set.json:gone
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: gateway}
spec: {system: app, providesApis: [chat]}
---
apiVersion: backstage.io/v1alpha1
kind: Component
metadata: {name: other}
spec: {lifecycle: candidate}
---
apiVersion: backstage.io/v1alpha1
kind: API
metadata: {name: chat}
---
apiVersion: backstage.io/v1alpha1
kind: API
metadata: {name: web}
---
apiVersion: backstage.io/v1alpha1
kind: Resource
metadata: {name: gpu}
"""
SETTINGS = {"a": {"steps": 3}, "b": {"steps": 4}, "api_key": "hush-1", "deep": {"password": "hush-2", "url": "http://u:hush-3@host/"}}


class Map(Base):
    def map(self):
        return json.loads((self.t / "own/map.json").read_text())

    def test_parts_what_may_change_and_links(self):
        self.put({"catalog-info.yaml": CATALOG, "set.json": json.dumps(SETTINGS)})
        got = sysmap.read(self.root)
        self.assertEqual(got["system"], {"name": "app", "title": "The app", "about": "Answers."})
        parts = {p["name"]: p for p in got["parts"]}
        self.assertEqual(sorted(parts), ["app", "chat", "gateway", "gpu", "reader", "web"])     # no option
        r = parts["reader"]
        self.assertEqual((r["id"], r["kind"], r["parent"], r["owner"], r["trial"]),
                         ("component:default/reader", "Component", "system:default/app", "group:default/x", True))
        self.assertEqual(r["goals"], [{"says": "seconds to an answer", "target": "at most 60"}])
        self.assertEqual(r["may_change"][0], {"file": "words.md"})
        self.assertEqual(r["may_change"][1], {"name": "steps", "file": "set.json", "key": "a.steps", "value": 3, "range": [1, 9], "choices": None,
                                              "why": "fewer is faster"})
        self.assertEqual([(x["value"], x["why"]) for x in r["may_change"][2:]],
                         [(4, "fewer is faster"), (None, None), ({"password": None, "url": "http://host/"}, None), (None, None)])
        self.assertNotIn("hush", json.dumps(got))
        self.assertEqual({(x["from"].split("/")[1], x["to"], x["kind"], x["through"]) for x in got["links"]},
                         {("reader", "component:default/gateway", "uses", "api:default/chat"), ("reader", "api:default/web", "uses", None),
                          ("reader", "resource:default/gpu", "needs", None)})

    def test_maintain_writes_it_from_the_base_and_only_when_it_changes(self):
        self.step()
        d = self.map()
        self.assertEqual((d["version"], d["commit"]), (1, self.git(self.root, "rev-parse", "HEAD")))
        self.assertEqual([p["may_change"] for p in d["parts"]], [[{"file": "words.md"}]])
        self.assertEqual((self.t / "own/map.json").stat().st_mode, (self.t / "own/status.json").stat().st_mode)
        before = (self.t / "own/map.json").stat().st_mtime_ns
        self.step()
        self.assertEqual((self.t / "own/map.json").stat().st_mtime_ns, before)

    def test_a_map_that_cannot_be_read_stops_nothing(self):
        e = yaml.safe_load(self.entity("words.md"))
        e["spec"]["morphogen"]["unknown"] = 1
        self.put({"catalog-info.yaml": yaml.safe_dump(e)})
        self.commit()
        m = self.maintain()
        m.dir.mkdir()
        m._sync()
        m._status("said")
        self.assertEqual(sorted(self.map()), ["error", "version", "written"])
        self.assertIn("unknown", self.map()["error"])
        self.assertEqual(json.loads((m.dir / "status.json").read_text())["said"], "said")


if __name__ == "__main__":
    unittest.main()
