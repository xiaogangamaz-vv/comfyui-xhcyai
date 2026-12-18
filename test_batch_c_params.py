"""C 批参数大件（2026-12-18）：NB3 自定义像素/图层分解、Seedream 大像素框、
TTS 异步长文本、gemini-4-hydrogen 多模态接图。

全部 mock HTTP / mock client，不调用 ai.xhcyai.org，不需要 key（零付费口径）。
契约出处见交付报告：现网 /api/public-models、/api/model_provider_meta，
后端仓 relay/billing/ratio/image.go、image_nano_banana_3.go、
relay/controller/minimax_audio.go、docs/36-minimax-audio.md。
"""

from __future__ import annotations

import base64
import io
import sys
import tarfile
import tempfile
import types
import unittest
import zipfile
from unittest import mock

import numpy as np
import requests
from PIL import Image

try:
    import torch  # noqa: F401
except ImportError:
    # 本地无 torch 的环境（门禁 CI 有真 torch）：最小 numpy 桩，
    # 只够 _save_image 的 from_numpy 与 generate 的 stack。
    class _StubTensor:
        def __init__(self, array):
            self._array = np.asarray(array)

        @property
        def shape(self):
            return self._array.shape

        @property
        def ndim(self):
            return self._array.ndim

    _torch = types.ModuleType("torch")
    _torch.from_numpy = lambda array: _StubTensor(array)
    _torch.stack = lambda tensors: _StubTensor(
        np.stack([t._array for t in tensors]))
    sys.modules["torch"] = _torch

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

import nodes_audio
import xhcy_image_base
from nodes_nano_banana import XHCYNanoBanana
from nodes_seedream_v5 import XHCYSeedreamV5
from xhcy_client import XHCYError


def _png_b64() -> str:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buffer, format="PNG")
    return base64.b64encode(buffer.getvalue()).decode("ascii")


PNG_B64 = _png_b64()
SVG_DOC = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 8 8">'
           '<g id="bg"><rect width="8" height="8"/></g></svg>')
SVG_B64 = base64.b64encode(SVG_DOC.encode()).decode("ascii")


class _Resp:
    def __init__(self, payload=None, status_code=200):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.content = b""
        self.text = ""

    def json(self):
        return self._payload

    def iter_content(self, chunk_size=1024):
        yield self.content


class _ImageHarness(unittest.TestCase):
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
        queue = list(responses or
                     [{"status": "succeeded", "data": [{"b64_json": PNG_B64}]}])

        def request(session, method, url, **req_kwargs):
            self.calls.append((method, url, req_kwargs.get("json")))
            if not queue:
                raise AssertionError(f"unexpected {method} {url}")
            return _Resp(queue.pop(0))

        params = dict(
            prompt="a red square",
            api_key="test-key",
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


class TestNB3CustomSizeAndLayering(_ImageHarness):
    def test_custom_size_sends_only_pixel_box(self):
        result = self._run(
            XHCYNanoBanana(), model="gemini-nano-banana-3",
            aspect_ratio="16:9", image_size="4K", custom_size="1600x1200")
        body = self._body()
        self.assertEqual(body["size"], "1600x1200")
        self.assertNotIn("aspect_ratio", body)
        self.assertNotIn("image_size", body)
        self.assertEqual(len(result), 4)
        self.assertEqual(result[3], "")  # 无 SVG 时 svg_text 为空串

    def test_custom_size_rejected_for_other_models_without_submit(self):
        with self.assertRaises(XHCYError):
            self._run(XHCYNanoBanana(), model="nano-banana-2",
                      aspect_ratio="1:1", image_size="1K", custom_size="1600x1200")
        self.assertEqual(self.calls, [])

    def test_custom_size_bad_format_rejected_without_submit(self):
        with self.assertRaises(XHCYError):
            self._run(XHCYNanoBanana(), model="gemini-nano-banana-3",
                      aspect_ratio="1:1", image_size="1K", custom_size="1600*1200")
        self.assertEqual(self.calls, [])

    def test_svg_layering_returns_svg_text_and_preview(self):
        responses = [{"status": "succeeded", "data": [
            {"b64_json": SVG_B64}, {"b64_json": PNG_B64}]}]
        image, status, paths, svg_text = self._run(
            XHCYNanoBanana(), responses=responses,
            model="gemini-nano-banana-3", aspect_ratio="1:1",
            image_size="1K", task="svg_layering")
        self.assertEqual(self._body()["task"], "svg_layering")
        self.assertEqual(svg_text, SVG_DOC)
        self.assertIn(".svg", paths)
        self.assertIn("SVG", status)
        self.assertEqual(tuple(image.shape), (1, 8, 8, 3))

    def test_task_rejected_for_other_models_without_submit(self):
        with self.assertRaises(XHCYError):
            self._run(XHCYNanoBanana(), model="nano-banana-pro",
                      aspect_ratio="1:1", image_size="1K", task="svg_layering")
        self.assertEqual(self.calls, [])


class TestSeedreamCustomSize(_ImageHarness):
    def test_pro_4096_box(self):
        self._run(XHCYSeedreamV5(), model="seedream-v5-pro",
                  aspect_ratio="1:1", resolution="2K", custom_size="4096x4096")
        self.assertEqual(self._body()["size"], "4096x4096")

    def test_flash_over_cap_rejected_without_submit(self):
        with self.assertRaises(XHCYError):
            self._run(XHCYSeedreamV5(), model="seedream-v5-flash",
                      aspect_ratio="1:1", resolution="2K",
                      custom_size="3072x3072")
        self.assertEqual(self.calls, [])

    def test_v55_large_box_and_bounds(self):
        self._run(XHCYSeedreamV5(), model="seedream-v5.5",
                  aspect_ratio="16:9", resolution="2K",
                  custom_size="3840x2160")
        self.assertEqual(self._body()["size"], "3840x2160")
        for bad in ("800x800", "2880x2881", "16000x900"):
            self.calls.clear()
            with self.assertRaises(XHCYError, msg=bad):
                self._run(XHCYSeedreamV5(), model="seedream-v5.5",
                          aspect_ratio="1:1", resolution="2K", custom_size=bad)
            self.assertEqual(self.calls, [], bad)


class _FakeTTSClient:
    """记录调用；query 先 processing 后给 file_id。"""

    def __init__(self, api_key, base_url):
        self.created = None
        self.queries = 0
        self.downloaded = None

    def tts_async_create(self, payload):
        self.created = payload
        _FakeTTSClient.last = self
        return {"base_resp": {"status_code": 0}, "task_id": 77,
                "usage_characters": 12345}

    def tts_async_query(self, task_id):
        self.queries += 1
        if self.queries < 2:
            return {"base_resp": {"status_code": 0}, "task_id": task_id,
                    "status": "processing"}
        return {"base_resp": {"status_code": 0}, "task_id": task_id,
                "status": "success", "file_id": 9001}

    def download_file_content(self, file_id):
        self.downloaded = file_id
        return b"fake-mp3-bytes"


class TestTTSAsync(unittest.TestCase):
    def _synthesize(self, **kwargs):
        params = dict(
            text="长" * 20000, model="speech-2.8-hd", voice_id="v1",
            speed=1.0, vol=1.0, pitch=0, api_key="test-key",
            mode="async", max_poll_attempts=5, poll_interval=1)
        params.update(kwargs)
        with mock.patch.object(nodes_audio, "XHCYClient", _FakeTTSClient), \
                mock.patch.object(nodes_audio.time, "sleep", lambda _s: None), \
                mock.patch.object(
                    nodes_audio, "audio_bytes_to_comfy",
                    lambda raw, prefix: ({"raw": raw}, f"/tmp/{prefix}.mp3")):
            return nodes_audio.XHCYTTS().synthesize(**params)

    def test_async_long_text_create_poll_download(self):
        audio, status, path = self._synthesize()
        client = _FakeTTSClient.last
        self.assertEqual(len(client.created["text"]), 20000)
        self.assertNotIn("stream", client.created)
        self.assertEqual(client.downloaded, 9001)
        self.assertEqual(audio["raw"], b"fake-mp3-bytes")
        self.assertIn("77", status)

    def test_async_over_50000_rejected_without_create(self):
        _FakeTTSClient.last = None
        with self.assertRaises(XHCYError):
            self._synthesize(text="长" * 50001)
        self.assertIsNone(_FakeTTSClient.last)

    def test_sync_over_limit_points_to_async(self):
        with self.assertRaises(XHCYError) as caught:
            self._synthesize(mode="sync", text="长" * 10000)
        self.assertIn("async", str(caught.exception))

    def test_unwrap_zip_and_tar_archives(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("note.txt", "x")
            archive.writestr("audio.mp3", b"zip-audio")
        self.assertEqual(
            nodes_audio.unwrap_audio_archive(buffer.getvalue()), b"zip-audio")

        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            info = tarfile.TarInfo("audio.mp3")
            info.size = len(b"tar-audio")
            archive.addfile(info, io.BytesIO(b"tar-audio"))
        self.assertEqual(
            nodes_audio.unwrap_audio_archive(buffer.getvalue()), b"tar-audio")

        self.assertEqual(nodes_audio.unwrap_audio_archive(b"raw"), b"raw")


if __name__ == "__main__":
    unittest.main()
