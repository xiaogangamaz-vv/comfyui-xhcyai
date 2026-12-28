"""Batch D (2026-12-15): concurrent submit/collect, API settings, workflows."""

from __future__ import annotations

import json
import pathlib
import time
import unittest

import torch

import nodes_concurrent
from nodes_concurrent import NODE_CLASS_MAPPINGS as CONC, XHCYImageCollect
from nodes_settings import XHCYAPISettings, settings_credentials
from xhcy_client import XHCYError


class BatchDTests(unittest.TestCase):
    def test_settings_fill_blanks_only(self):
        settings = {"api_key": "sk-from-settings", "base_url": "https://example.invalid"}
        key, base = settings_credentials(settings, "", "https://ai.xhcyai.org")
        self.assertEqual(key, "sk-from-settings")
        self.assertEqual(base, "https://example.invalid")
        key, _ = settings_credentials(settings, "sk-local", "")
        self.assertEqual(key, "sk-local")
        with self.assertRaises(XHCYError):
            XHCYAPISettings().build(api_key="")

    def test_submit_classes_mirror_image_inputs(self):
        for node_id in ("xhcy_nano_banana_submit", "xhcy_grok_image_submit",
                        "xhcy_seedream_v5_submit"):
            cls = CONC[node_id]
            required = cls.INPUT_TYPES()["required"]
            self.assertIn("prompt", required)
            self.assertIn("settings", cls.INPUT_TYPES()["optional"])
            self.assertEqual(cls.RETURN_TYPES, ("XHCY_IMAGE_TASK",))

    def test_collect_order_padding_and_failure(self):
        import concurrent.futures

        def done(tensor, path):
            future = concurrent.futures.Future()
            future.set_result((tensor, "ok", path))
            return future

        nodes_concurrent._TASKS["a"] = done(torch.zeros(1, 4, 6, 3), "a.png")
        nodes_concurrent._TASKS["b"] = done(torch.zeros(2, 8, 4, 3), "b.png")
        image, status, paths = XHCYImageCollect().collect(task1="a", task2="b")
        self.assertEqual(tuple(image.shape), (3, 8, 6, 3))
        self.assertEqual(paths, "a.png\nb.png")

        bad = concurrent.futures.Future()
        bad.set_exception(XHCYError("上游拒绝"))
        nodes_concurrent._TASKS["c"] = done(torch.zeros(1, 4, 4, 3), "c.png")
        nodes_concurrent._TASKS["d"] = bad
        with self.assertRaises(XHCYError) as ctx:
            XHCYImageCollect().collect(task1="c", task2="d")
        self.assertIn("上游拒绝", str(ctx.exception))
        self.assertIn("c.png", str(ctx.exception))
        with self.assertRaises(XHCYError):
            XHCYImageCollect().collect()

    def test_concurrent_submit_runs_in_parallel(self):
        import nodes_grok_image

        original = nodes_grok_image.XHCYGrokImage.generate

        def slow(self, **kwargs):
            time.sleep(0.4)
            return (torch.zeros(1, 4, 4, 3), "ok", "x.png")

        nodes_grok_image.XHCYGrokImage.generate = slow
        try:
            submit = CONC["xhcy_grok_image_submit"]()
            started = time.time()
            handles = [submit.submit()[0] for _ in range(3)]
            submit_elapsed = time.time() - started
            image, _, _ = XHCYImageCollect().collect(
                task1=handles[0], task2=handles[1], task3=handles[2])
            total = time.time() - started
        finally:
            nodes_grok_image.XHCYGrokImage.generate = original
        self.assertLess(submit_elapsed, 0.3)   # 提交不等待
        self.assertLess(total, 1.0)            # 3 个并行而非串行 1.2s
        self.assertEqual(image.shape[0], 3)

    def test_example_workflows_reference_real_nodes(self):
        root = pathlib.Path(nodes_concurrent.__file__).resolve().parent
        known = set(CONC) | {"xhcy_api_settings", "xhcy_nano_banana",
                             "xhcy_tts", "xhcy_voice_list", "xhcy_gpt_image_2",
                             "xhcy_gpt_image_25", "xhcy_seedream_v5",
                             "xhcy_grok_image", "xhcy_chat", "xhcy_minimax_h3",
                             "xhcy_magi2_frames", "xhcy_voice_design",
                             "xhcy_asr", "xhcy_minimax_h3_submit",
                             "xhcy_minimax_h3_ref_submit", "xhcy_video_collect",
                             "xhcy_pixverse_video", "xhcy_kling_45_preview", "xhcy_happywan",
                             "xhcy_seedance2",
                             "LoadImage", "PreviewImage", "PreviewAudio"}
        files = sorted((root / "workflows").glob("*.json"))
        self.assertGreaterEqual(len(files), 3)
        for path in files:
            data = json.loads(path.read_text())
            for node in data["nodes"]:
                self.assertIn(node["type"], known, f"{path.name}: {node['type']}")


if __name__ == "__main__":
    unittest.main()
