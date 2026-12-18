"""Run from the repository root with python -m unittest Qianyi.patternlib.tests.test_garment."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from .. import ComponentSpec, EdgeSpec, PatternSpec, SeamSpec, Polyline, Arc, GarmentSpec, GarmentError
from .. import registry
from ..component import build_component

REFERENCE = Path(__file__).resolve().parents[3] / "docs" / "garment-v1.md"


class Garments(unittest.TestCase):
    def test_examples(self):
        docs = re.findall(r"```json\n(.*?)```", REFERENCE.read_text(encoding="utf8"), re.S)
        self.assertEqual(len(docs), 2)
        for text in docs:  # Published JSON examples.
            doc = json.loads(text)
            spec = GarmentSpec.from_dict(doc)
            self.assertIn("sampling", spec.validate()["requires_engine"])
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder)/"design.json"
                spec.save(path)
                self.assertEqual(doc, GarmentSpec.load(path).to_dict())
        doc["sewings"][0]["a"]["spans"][0]["start"][0] = "gone"
        with self.assertRaisesRegex(GarmentError, "spans"):
            GarmentSpec.from_dict(doc)
        doc["version"] = 2
        with self.assertRaisesRegex(GarmentError, "version"):
            GarmentSpec.from_dict(doc)

    def test_native(self):
        doc = json.loads(re.findall(r"```json\n(.*?)```", REFERENCE.read_text(encoding="utf8"), re.S)[1])
        sketch = doc["sketches"][0]
        sketch.update(symmetry_axis="Y", symmetry_offset_mm=100.)
        sketch["internal_lines"].append(dict(id="hole",closed=True,hole=True,
            vertices=[[20,20],[20,40],[40,20]],
            edges=[dict(id="u",ends=[0,1]),dict(id="v",ends=[1,2]),dict(id="w",ends=[2,0])]))
        self.assertEqual(doc, GarmentSpec.from_dict(doc).to_dict())
        sketch["outline"]["vertices"][0][0] = float("nan")
        with self.assertRaises(GarmentError):
            GarmentSpec.from_dict(doc)

    def test_components(self):
        registry.load_builtin()
        for name in registry.component_ids():  # One independent component definition.
            spec = GarmentSpec.from_component(build_component(name))
            self.assertTrue(spec.validate()["counts"]["patterns"])

    def test_expanded_run(self):
        panels = [PatternSpec(name, [(0,0),(80,0),(0,100)], [
            EdgeSpec(0,1,Polyline(((0,0),(40,-5),(80,0))),"run"),
            EdgeSpec(1,2,Arc(.1),"curve"),EdgeSpec(2,0,name="return")])
            for name in ("a","b")]  # Typed component slots.
        comp = ComponentSpec("probe", {}, panels, [SeamSpec("a","run","b","run",True)])
        doc = GarmentSpec.from_component(comp).to_dict()
        self.assertEqual(doc["sewings"][0]["b"]["spans"][0]["start"],["e1",1])
        self.assertEqual(doc["sewings"][0]["b"]["spans"][0]["end"],["e0",0])
        self.assertEqual(doc["sketches"][0]["outline"]["edges"][2]["kind"],"bezier")
