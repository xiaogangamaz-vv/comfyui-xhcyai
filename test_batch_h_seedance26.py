"""Batch H (2026-12-28): Seedance 2.6 / Flash revival.

Spec source: GET /api/video/models on 2026-12-28. No live calls:
a fake client captures the submit payload.
"""

from __future__ import annotations

import unittest
from unittest import mock

import torch

import nodes_seedance as sd
import nodes_video_concurrent as vc
import xhcy_seedance_specs as specs
import xhcy_video_base as vb
from xhcy_client import XHCYError


def _img(n=1):
    return torch.zeros(n, 8, 8, 3)


def _audio(seconds=3, rate=8000):
    return {
        "waveform": torch.zeros(1, int(seconds * rate)),
        "sample_rate": rate,
    }


class _FakeVideo:
    def __init__(self, seconds=3):
        self.seconds = seconds

    def get_duration(self):
        return self.seconds

    def get_dimensions(self):
        return (1280, 720)

    def get_stream_source(self):
        return b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32


class _FakeClient:
    payloads: list = []

    def __init__(self, api_key, base_url):
        pass

    def submit_video(self, payload):
        _FakeClient.payloads.append(payload)
        return {"status": "queued", "task_id": "task_test"}

    def poll_video(self, task_id):
        return {"status": "succeeded", "content": {"url": "https://ai.xhcyai.org/v.mp4"}}

    def media_bytes(self, url, task_id=None, kind=None, max_bytes=None):
        return b"fake-mp4"


def run_node(prompt="一只猫在草地上跑", **overrides):
    _FakeClient.payloads = []
    kwargs = {}
    for name, (_kind, opts) in sd.XHCYSeedance2.INPUT_TYPES()["required"].items():
        if "default" in opts:
            kwargs[name] = opts["default"]
    kwargs.update({
        "prompt": prompt,
        "api_key": "test-key",
        "max_poll_attempts": 1,
        "poll_interval": 1,
    })
    kwargs.update(overrides)
    with mock.patch.object(vb, "XHCYClient", _FakeClient), \
            mock.patch.object(vb, "sleep_interruptible", lambda *_: None), \
            mock.patch.object(sd.XHCYSeedance2, "_save_video",
                              classmethod(lambda c, raw, tid: "/tmp/fake.mp4")):
        sd.XHCYSeedance2().generate(**kwargs)
    assert len(_FakeClient.payloads) == 1
    return _FakeClient.payloads[0]


class Seedance26SpecTests(unittest.TestCase):
    def test_specs_match_live_catalogue(self):
        self.assertEqual(specs.CURRENT_MODELS, [
            "doubao-seedance-2.6", "doubao-seedance-2.6-flash",
        ])
        self.assertEqual(
            specs.RESOLUTION_LIMITS["doubao-seedance-2.6"],
            ["720P", "1080P", "4K"],
        )
        self.assertEqual(
            specs.RESOLUTION_LIMITS["doubao-seedance-2.6-flash"],
            ["480P", "720P", "1080P"],
        )
        self.assertEqual(specs.DURATION_LIMITS["doubao-seedance-2.6"], (4, 30))
        self.assertEqual(
            specs.DURATION_LIMITS["doubao-seedance-2.6-flash"], (4, 30)
        )
        self.assertEqual(
            specs.MEDIA_LIMITS["doubao-seedance-2.6"],
            {"reference_images": 30, "reference_videos": 10,
             "reference_audios": 10, "mixed_media": 50},
        )
        self.assertEqual(
            specs.MEDIA_LIMITS["doubao-seedance-2.6-flash"],
            {"reference_images": 10, "reference_videos": 5,
             "reference_audios": 5, "mixed_media": 20},
        )
        self.assertEqual(
            specs.MODES["doubao-seedance-2.6"],
            ["text", "first_last_frame", "reference"],
        )

    def test_node_inputs_cover_union_and_keep_legacy_ids(self):
        types = sd.XHCYSeedance2.INPUT_TYPES()
        self.assertEqual(types["required"]["model"][0], specs.MODELS)
        self.assertEqual(types["required"]["model"][1]["default"],
                         "doubao-seedance-2.6")
        self.assertIn("smart_duration", types["required"])
        optional = types["optional"]
        for name in ("first_frame", "last_frame", "image30", "video10",
                     "audio10", "settings"):
            self.assertIn(name, optional)
        self.assertNotIn("image31", optional)
        self.assertIn("xhcy_seedance2_submit", vc.NODE_CLASS_MAPPINGS)


class Seedance26PayloadTests(unittest.TestCase):
    def test_default_text_payload(self):
        payload = run_node()
        self.assertEqual(payload["model"], "doubao-seedance-2.6")
        self.assertEqual(payload["resolution"], "720P")
        self.assertEqual(payload["duration"], 5)
        self.assertEqual(payload["ratio"], "16:9")
        self.assertNotIn("seed", payload)

    def test_flash_480p_and_smart_duration(self):
        payload = run_node(
            model="doubao-seedance-2.6-flash",
            resolution="480P",
            duration=30,
            smart_duration=True,
        )
        self.assertEqual(payload["duration"], -1)
        with self.assertRaises(XHCYError):  # 2.6 没有 480P，不静默换档
            run_node(resolution="480P")
        with self.assertRaises(XHCYError):  # Flash 没有 4K
            run_node(model="doubao-seedance-2.6-flash", resolution="4K")
        with self.assertRaises(XHCYError):  # 时长不静默收进区间
            run_node(duration=31)

    def test_frames_and_reference_modes(self):
        payload = run_node(first_frame=_img(), last_frame=_img())
        self.assertEqual(
            [item["role"] for item in payload["content"][1:]],
            ["first_frame", "last_frame"],
        )
        with self.assertRaises(XHCYError):  # 首尾帧与参考素材互斥
            run_node(first_frame=_img(), image1=_img())
        with self.assertRaises(XHCYError):  # 首帧 batch 不静默只取第一张
            run_node(first_frame=_img(2))

    def test_audio_only_and_media_caps(self):
        payload = run_node(audio1=_audio())
        self.assertEqual(payload["content"][1]["role"], "reference_audio")
        payload = run_node(image1=_img(30))
        self.assertEqual(len(payload["content"]), 31)
        with self.assertRaises(XHCYError):  # Flash 参考图上限 10
            run_node(model="doubao-seedance-2.6-flash", image1=_img(11))
        with self.assertRaises(XHCYError):  # 参考音频合计上限 30 秒
            run_node(audio1=_audio(20), audio2=_audio(20))

    def test_reference_video_duration_uses_seedance_limits(self):
        payload = run_node(video1=_FakeVideo(20))
        self.assertEqual(payload["content"][1]["role"], "reference_video")
        with self.assertRaises(XHCYError):  # 单段上限 30 秒
            run_node(video1=_FakeVideo(31))
        with self.assertRaises(XHCYError):  # 合计上限 30 秒
            run_node(video1=_FakeVideo(20), video2=_FakeVideo(20))

    def test_legacy_models_blocked_before_submit(self):
        for model in specs.LEGACY_MODELS:
            with self.assertRaises(XHCYError) as caught:
                run_node(model=model)
            self.assertIn("已下线", str(caught.exception))
            self.assertEqual(_FakeClient.payloads, [])


if __name__ == "__main__":
    unittest.main()
