"""1.6.1: 新建节点 seed 默认 randomize（JS 扩展静态断言 + tooltip 文案）。"""
import pathlib
import unittest

import nodes_concurrent as _CONC

ROOT = pathlib.Path(_CONC.__file__).resolve().parent


class SeedRandomizeDefaultTests(unittest.TestCase):
    def test_js_extension_sets_randomize_on_node_created_only(self):
        js = (ROOT / "web" / "xhcy_seed_randomize.js").read_text()
        self.assertIn("nodeCreated", js)
        self.assertIn('"randomize"', js)
        self.assertIn("control_after_generate", js)
        # 不动已保存工作流：不挂 loadedGraphNode / onConfigure
        self.assertNotIn("loadedGraphNode", js)
        self.assertNotIn("onConfigure", js)

    def test_seed_tooltips_say_default_randomize(self):
        for name in ("xhcy_image_base.py", "xhcy_video_base.py",
                     "nodes_minimax_h3_ref.py", "nodes_minimax_h3_regen.py",
                     "nodes_xhcy_video_enhance.py"):
            self.assertIn("默认 randomize", (ROOT / name).read_text(), name)


if __name__ == "__main__":
    unittest.main()
