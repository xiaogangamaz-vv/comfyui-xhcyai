"""Batch A (2026-12-15): NB3 + mask, seedream-v5.5, grok-imagine-image-2.0.

Contracts audited from the platform backend (image capability tables and
docs/36) and the live public catalogue. These tests stub HTTP; no live calls.
"""

from __future__ import annotations

import base64
import io
import tempfile
import unittest
from unittest import mock

import requests
import torch
from PIL import Image

import xhcy_image_base
from nodes_grok_image import XHCYGrokImage
from nodes_nano_banana import XHCYNanoBanana
from nodes_seedream_v5 import XHCYSeedreamV5
from xhcy_client import XHCYError


def _png_b64() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


RED_B64 = _png_b64()
DONE = {"status": "succeeded", "data": [{"b64_json": RED_B64}]}


class _Resp:
    def __init__(self, payload=None, content=b""):
        self.status_code = 200
        self._payload = payload or {}
        self.content = content
        self.text = ""

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1024):
        yield self.content


class BatchATests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._output = xhcy_image_base._output_dir
        xhcy_image_base._output_dir = lambda: self._tmpdir.name
        self.calls = []

    def tearDown(self):
        xhcy_image_base._output_dir = self._output
        self._tmpdir.cleanup()

    def _run(self, node, **kwargs):
        def request(session, method, url, **req_kwargs):
            self.calls.append((method, url, req_kwargs.get("json")))
            return _Resp(dict(DONE))

        params = dict(
            prompt="a red square", api_key="sk-test", max_poll_attempts=3,
            poll_interval=1, base_url="https://example.invalid",
        )
        params.update(kwargs)
        with mock.patch.object(requests.Session, "request", request):
            return node.generate(**params)

    def _body(self):
        posts = [c for c in self.calls if c[0] == "POST"]
        self.assertEqual(len(posts), 1)
        return posts[0][2]

    # -- NB3 ---------------------------------------------------------- #

    def test_nb3_8k_aspect_payload_and_extras(self):
        self._run(
            XHCYNanoBanana(), model="gemini-nano-banana-3",
            aspect_ratio="16:9", image_size="8K",
            thinking_level="high", background="transparent", output_format="png",
        )
        body = self._body()
        self.assertEqual(body["model"], "gemini-nano-banana-3")
        self.assertEqual(body["aspect_ratio"], "16:9")
        self.assertEqual(body["image_size"], "8K")
        self.assertEqual(body["thinking_level"], "high")
        self.assertEqual(body["background"], "transparent")
        self.assertEqual(body["output_format"], "png")
        self.assertNotIn("quality", body)

    def test_nb3_mask_requires_one_reference_and_sends_binary_png(self):
        image = torch.zeros(1, 8, 8, 3)
        mask = torch.zeros(1, 8, 8)
        mask[0, 2:6, 2:6] = 1.0
        self._run(
            XHCYNanoBanana(), model="gemini-nano-banana-3",
            aspect_ratio="1:1", image_size="1K", image1=image, mask=mask,
        )
        body = self._body()
        self.assertTrue(body["mask"].startswith("data:image/png;base64,"))
        raw = base64.b64decode(body["mask"].split(",", 1)[1])
        decoded = Image.open(io.BytesIO(raw))
        self.assertEqual(decoded.size, (8, 8))
        self.assertEqual(decoded.getpixel((4, 4)), 255)  # white = edit
        self.assertEqual(decoded.getpixel((0, 0)), 0)
        self.assertEqual(len(body["image"]), 1)

    def test_mask_on_other_model_and_wrong_ref_count_do_not_submit(self):
        image = torch.zeros(1, 8, 8, 3)
        mask = torch.ones(1, 8, 8)
        for kwargs in (
            dict(model="nano-banana-2", image1=image, mask=mask),
            dict(model="gemini-nano-banana-3", mask=mask),
            dict(model="gemini-nano-banana-3", image1=image, image2=image, mask=mask),
        ):
            self.calls.clear()
            with self.assertRaises(XHCYError):
                self._run(XHCYNanoBanana(), aspect_ratio="1:1",
                          image_size="1K", **kwargs)
            self.assertEqual(self.calls, [])

    def test_thinking_and_background_guards_do_not_submit(self):
        for kwargs in (
            dict(model="nano-banana-pro", thinking_level="high"),
            dict(model="gemini-nano-banana-2.1", thinking_level="medium"),
            dict(model="nano-banana-2", background="transparent"),
            dict(model="gemini-nano-banana-3", background="transparent",
                 output_format="jpeg"),
        ):
            self.calls.clear()
            with self.assertRaises(XHCYError):
                self._run(XHCYNanoBanana(), aspect_ratio="1:1",
                          image_size="1K", **kwargs)
            self.assertEqual(self.calls, [])

    def test_banana_dropdown_has_nb3_and_8k(self):
        required = XHCYNanoBanana.INPUT_TYPES()["required"]
        self.assertIn("gemini-nano-banana-3", required["model"][0])
        self.assertEqual(list(required["image_size"][0]), ["1K", "2K", "4K", "8K"])
        self.assertIn("mask", XHCYNanoBanana.INPUT_TYPES()["optional"])

    # -- seedream-v5.5 ------------------------------------------------- #

    def test_seedream_v55_payload_and_watermark_bool(self):
        self._run(
            XHCYSeedreamV5(), model="seedream-v5.5",
            aspect_ratio="16:9", resolution="2K",
            background="opaque", output_format="jpeg", watermark="false",
        )
        body = self._body()
        self.assertEqual(body["model"], "seedream-v5.5")
        self.assertEqual(body["size"], "2816x1584")
        w, h = (int(x) for x in body["size"].split("x"))
        self.assertTrue(921600 <= w * h <= 8294400)
        self.assertIs(body["watermark"], False)
        self.assertEqual(body["output_format"], "jpeg")

    def test_seedream_extras_on_v5_do_not_submit(self):
        with self.assertRaises(XHCYError):
            self._run(XHCYSeedreamV5(), model="seedream-v5-pro",
                      aspect_ratio="1:1", resolution="1K", watermark="true")
        self.assertEqual(self.calls, [])

    # -- grok ---------------------------------------------------------- #

    def test_grok_pixel_box_quality_and_count(self):
        self._run(
            XHCYGrokImage(), model="grok-imagine-image-2.0",
            aspect_ratio="16:9", resolution="1K", quality="high", count=3,
        )
        body = self._body()
        self.assertEqual(body["size"], "1280x720")
        self.assertEqual(body["quality"], "high")
        self.assertEqual(body["n"], 3)
        self.assertNotIn("aspect_ratio", body)

    def test_grok_count_out_of_range_does_not_submit(self):
        with self.assertRaises(XHCYError):
            self._run(XHCYGrokImage(), model="grok-imagine-image-2.0",
                      aspect_ratio="1:1", resolution="1K", count=11)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
