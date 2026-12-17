"""A+B 批（1.7.0，2026-12-17）：节点参数与现网对账修复。

覆盖 D2 / D3 / D6 / D7 / D8 / D10 / D11 / D12 / D14 / D16 / D19。
全部 mock HTTP，不调用 ai.xhcyai.org，不需要 key（零付费口径）。
"""

from __future__ import annotations

import base64
import io
import sys
import tempfile
import types
import unittest
from unittest import mock

import requests
import torch
from PIL import Image

# 旧兼容节点 nodes.py 在模块层 import folder_paths / comfy，门禁环境没有
# ComfyUI，先塞最小桩再 import（只测下拉与委托，不测落盘）。
if "folder_paths" not in sys.modules:
    _fp = types.ModuleType("folder_paths")
    _fp.get_temp_directory = lambda: tempfile.gettempdir()
    _fp.get_output_directory = lambda: tempfile.gettempdir()
    sys.modules["folder_paths"] = _fp
if "comfy" not in sys.modules:
    _comfy = types.ModuleType("comfy")
    _mm = types.ModuleType("comfy.model_management")
    _mm.throw_exception_if_processing_interrupted = lambda: None
    _comfy.model_management = _mm
    sys.modules["comfy"] = _comfy
    sys.modules["comfy.model_management"] = _mm

import nodes as legacy_nodes
import xhcy_image_base
from nodes_gpt_image_2 import XHCYGPTImage2
from nodes_gpt_image_25 import XHCYGPTImage25
from nodes_magi2 import XHCYMagi2, XHCYMagi2Frames, XHCYMagi2Reference
from nodes_minimax_h3 import XHCYMiniMaxH3
from nodes_nano_banana import XHCYNanoBanana
from nodes_seedream_v5 import XHCYSeedreamV5
from xhcy_client import XHCYError
from xhcy_h3_specs import DURATION_TOOLTIP as H3_DURATION_TOOLTIP


def _png_b64() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


RED_B64 = _png_b64()
DONE = {"status": "succeeded", "data": [{"b64_json": RED_B64}]}


class _Resp:
    def __init__(self, payload=None, status_code=200, content=b""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.content = content
        self.text = ""

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1024):
        yield self.content


class _GenerateHarness(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._output = xhcy_image_base._output_dir
        self._sleep = xhcy_image_base.sleep_interruptible
        xhcy_image_base._output_dir = lambda: self._tmpdir.name
        xhcy_image_base.sleep_interruptible = lambda _seconds: None
        self.calls: list[tuple] = []

    def tearDown(self):
        xhcy_image_base._output_dir = self._output
        xhcy_image_base.sleep_interruptible = self._sleep
        self._tmpdir.cleanup()

    def _run(self, node, responses=None, **kwargs):
        queue = list(responses or [dict(DONE)])

        def request(session, method, url, **req_kwargs):
            self.calls.append((method, url, req_kwargs.get("json")))
            if not queue:
                raise AssertionError(f"unexpected {method} {url}")
            return _Resp(queue.pop(0))

        params = dict(
            prompt="a red square",
            api_key="sk-test",
            max_poll_attempts=3,
            poll_interval=1,
            base_url="https://example.invalid",
        )
        params.update(kwargs)
        with mock.patch.object(requests.Session, "request", request):
            return node.generate(**params)

    def _body(self):
        self.assertTrue(self.calls, "expected at least one HTTP call")
        return self.calls[0][2]


class GptImage2ExtraParamsTests(_GenerateHarness):
    """D7：gpt-image-2 质量与额外参数；默认不传，老工作流行为不变。"""

    def test_quality_and_extras_reach_payload(self):
        self._run(
            XHCYGPTImage2(), model="gpt-image-2", aspect_ratio="1:1",
            resolution="1k", quality="high", background="transparent",
            output_format="png", moderation="low",
        )
        body = self._body()
        self.assertEqual(body["quality"], "high")
        self.assertEqual(body["background"], "transparent")
        self.assertEqual(body["output_format"], "png")
        self.assertEqual(body["moderation"], "low")
        self.assertNotIn("output_compression", body)

    def test_defaults_omit_everything(self):
        self._run(
            XHCYGPTImage2(), model="gpt-image-2-vip", aspect_ratio="1:1",
            resolution="1k", quality="auto", background="auto",
            output_format="auto", moderation="auto", output_compression=-1,
        )
        body = self._body()
        for name in ("quality", "background", "output_format",
                     "moderation", "output_compression"):
            self.assertNotIn(name, body)

    def test_compression_zero_is_sent(self):
        self._run(
            XHCYGPTImage2(), model="gpt-image-2", aspect_ratio="1:1",
            resolution="1k", output_format="jpeg", output_compression=0,
        )
        self.assertEqual(self._body()["output_compression"], 0)

    def test_invalid_combinations_blocked_before_submit(self):
        for kwargs in (
            {"background": "transparent", "output_format": "jpeg"},
            {"output_format": "png", "output_compression": 50},
        ):
            self.calls.clear()
            with self.assertRaises(XHCYError):
                self._run(
                    XHCYGPTImage2(), model="gpt-image-2",
                    aspect_ratio="1:1", resolution="1k", **kwargs,
                )
            self.assertEqual(self.calls, [])


class GptImage25ExtraParamsTests(_GenerateHarness):
    """D8 + D11：2.5/2.6 家族额外参数与 2.6 complexity。"""

    def test_extras_reach_payload(self):
        self._run(
            XHCYGPTImage25(), model="gpt-image-2.5-flare",
            aspect_ratio="1:1", resolution="1k", quality="high",
            background="opaque", output_format="webp",
            output_compression=80, moderation="low",
        )
        body = self._body()
        self.assertEqual(body["background"], "opaque")
        self.assertEqual(body["output_format"], "webp")
        self.assertEqual(body["output_compression"], 80)
        self.assertEqual(body["moderation"], "low")
        self.assertNotIn("complexity", body)

    def test_complexity_only_for_26(self):
        self._run(
            XHCYGPTImage25(), model="gpt-image-2.6-flare",
            aspect_ratio="1:1", resolution="1k", complexity="low",
        )
        self.assertEqual(self._body()["complexity"], "low")

        self.calls.clear()
        with self.assertRaises(XHCYError) as caught:
            self._run(
                XHCYGPTImage25(), model="gpt-image-2.5-sunburst",
                aspect_ratio="1:1", resolution="1k", complexity="low",
            )
        self.assertIn("complexity", str(caught.exception))
        self.assertEqual(self.calls, [])


class NanoBananaSearchTests(_GenerateHarness):
    """D6：NB2.1 联网/识图搜索开关。"""

    def test_search_switches_become_booleans(self):
        self._run(
            XHCYNanoBanana(), model="gemini-nano-banana-2.1",
            aspect_ratio="1:1", image_size="1K",
            google_search="true", image_search="false",
        )
        body = self._body()
        self.assertIs(body["google_search"], True)
        self.assertIs(body["image_search"], False)

    def test_auto_omits_and_other_models_blocked(self):
        self._run(
            XHCYNanoBanana(), model="gemini-nano-banana-2.1",
            aspect_ratio="1:1", image_size="1K",
            google_search="auto", image_search="auto",
        )
        body = self._body()
        self.assertNotIn("google_search", body)
        self.assertNotIn("image_search", body)

        self.calls.clear()
        with self.assertRaises(XHCYError):
            self._run(
                XHCYNanoBanana(), model="nano-banana-2",
                aspect_ratio="1:1", image_size="1K", google_search="true",
            )
        self.assertEqual(self.calls, [])


class SeedreamCountAndAutoTests(_GenerateHarness):
    """D12 count 与 D14 flash 图层拆分 auto 档。"""

    def _one_image(self):
        return torch.zeros((1, 8, 8, 3), dtype=torch.float32)

    def test_flash_and_pro_count(self):
        for model in ("seedream-v5-flash", "seedream-v5-pro"):
            self.calls.clear()
            self._run(
                XHCYSeedreamV5(),
                responses=[{"status": "succeeded",
                            "data": [{"b64_json": RED_B64}] * 3}],
                model=model, aspect_ratio="1:1", resolution="1K", count=3,
            )
            self.assertEqual(self._body()["n"], 3)

    def test_count_blocked_for_layer_and_55(self):
        with self.assertRaises(XHCYError):
            self._run(
                XHCYSeedreamV5(), model="seedream-v5.5",
                aspect_ratio="1:1", resolution="1K", count=2,
            )
        self.assertEqual(self.calls, [])
        with self.assertRaises(XHCYError):
            self._run(
                XHCYSeedreamV5(),
                model="seedream-v5-flash/layer-decomposition",
                aspect_ratio="1:1", resolution="1K", count=2,
                image1=self._one_image(),
            )
        self.assertEqual(self.calls, [])

    def test_flash_layer_auto_resolution_omits_size(self):
        self._run(
            XHCYSeedreamV5(),
            model="seedream-v5-flash/layer-decomposition",
            aspect_ratio="16:9", resolution="auto",
            image1=self._one_image(),
        )
        body = self._body()
        self.assertNotIn("size", body)
        self.assertEqual(body["model"], "seedream-v5-flash/layer-decomposition")

    def test_auto_resolution_blocked_for_other_variants(self):
        for model in ("seedream-v5-flash", "seedream-v5-pro/layer-decomposition"):
            self.calls.clear()
            with self.assertRaises(XHCYError) as caught:
                self._run(
                    XHCYSeedreamV5(), model=model,
                    aspect_ratio="1:1", resolution="auto",
                    image1=self._one_image(),
                )
            self.assertIn("auto", str(caught.exception))
            self.assertEqual(self.calls, [])

    def test_resolution_dropdown_includes_auto(self):
        required = XHCYSeedreamV5.INPUT_TYPES()["required"]
        self.assertIn("auto", required["resolution"][0])
        self.assertIn("count", required)


class LegacyNodeTests(_GenerateHarness):
    """D2：旧兼容节点补齐 NB3 + 8K（下拉末尾追加，不动旧值位置）。"""

    def test_dropdowns_include_nb3_and_8k_at_end(self):
        for cls in (legacy_nodes.ComfyuiXinghuoNanoBanana,
                    legacy_nodes.ComfyuiXinghuoNanoBananaV3):
            required = cls.INPUT_TYPES()["required"]
            self.assertEqual(required["model"][0][-1], "gemini-nano-banana-3")
            self.assertEqual(required["image_size"][0][-1], "8K")
            # 旧值顺序不变，已保存工作流的 widget 值不移位
            self.assertEqual(
                list(required["model"][0][:4]),
                ["gemini-2.5-flash-image", "nano-banana-2",
                 "nano-banana-pro", "gemini-nano-banana-2.1"],
            )
            self.assertEqual(list(required["image_size"][0][:3]),
                             ["1K", "2K", "4K"])

    def test_legacy_generate_delegates_nb3_8k(self):
        self._run(
            legacy_nodes.ComfyuiXinghuoNanoBananaV3(),
            model="gemini-nano-banana-3", aspect_ratio="1:1",
            image_size="8K",
        )
        body = self._body()
        self.assertEqual(body["model"], "gemini-nano-banana-3")
        self.assertEqual(body["image_size"], "8K")


class SpecDeclarationTests(unittest.TestCase):
    """D16 / D19：声明层断言，不发请求。"""

    def test_magi2_prompt_max_15000(self):
        for cls in (XHCYMagi2, XHCYMagi2Frames, XHCYMagi2Reference):
            self.assertEqual(cls.PROMPT_MAX_CHARS, 15000, cls.__name__)
            tooltip = cls.INPUT_TYPES()["required"]["prompt"][1]["tooltip"]
            self.assertIn("15000", tooltip, cls.__name__)

    def test_h3_duration_tooltip_warns_double_billing(self):
        self.assertIn("2 倍", H3_DURATION_TOOLTIP)
        self.assertIn("15 秒", H3_DURATION_TOOLTIP)
        tooltip = XHCYMiniMaxH3.INPUT_TYPES()["required"]["duration"][1]["tooltip"]
        self.assertEqual(tooltip, H3_DURATION_TOOLTIP)


if __name__ == "__main__":
    unittest.main()
