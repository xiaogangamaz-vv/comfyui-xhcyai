"""Batch E (2026-12-15): seed cache control, collect IS_CHANGED, workflows."""
import json
import math
import pathlib
import unittest

import nodes_concurrent as CONC_MOD
from nodes_concurrent import XHCYImageCollect
from nodes_grok_image import XHCYGrokImage
from nodes_nano_banana import XHCYNanoBanana


class SeedControlTests(unittest.TestCase):
    def test_image_nodes_have_seed_with_control(self):
        for cls in (XHCYNanoBanana, XHCYGrokImage):
            req = cls.INPUT_TYPES()["required"]
            self.assertIn("seed", req)
            kind, opts = req["seed"]
            self.assertEqual(kind, "INT")
            self.assertTrue(opts.get("control_after_generate"))

    def test_submit_twins_inherit_seed(self):
        for node_id, cls in CONC_MOD.NODE_CLASS_MAPPINGS.items():
            if node_id.endswith("_submit"):
                self.assertIn("seed", cls.INPUT_TYPES()["required"], node_id)

    def test_collect_always_changed(self):
        self.assertTrue(math.isnan(XHCYImageCollect.IS_CHANGED()))

    def test_workflows_widget_counts_match_required(self):
        root = pathlib.Path(CONC_MOD.__file__).resolve().parent
        files = sorted((root / "workflows").glob("*.json"))
        self.assertGreaterEqual(len(files), 12)
        mappings = dict(CONC_MOD.NODE_CLASS_MAPPINGS)
        mappings["xhcy_nano_banana"] = XHCYNanoBanana
        mappings["xhcy_grok_image"] = XHCYGrokImage
        for path in files:
            data = json.loads(path.read_text())
            for node in data["nodes"]:
                cls = mappings.get(node["type"])
                if cls is None or not hasattr(cls, "INPUT_TYPES"):
                    continue
                req = cls.INPUT_TYPES().get("required", {})
                widgets = node.get("widgets_values") or []
                # api_key 等 defaultInput 字段不占 widget 位，允许少于 required
                self.assertLessEqual(len(widgets), len(req) + 1,
                                     f"{path.name}:{node['type']}")


if __name__ == "__main__":
    unittest.main()
