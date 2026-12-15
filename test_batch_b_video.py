"""Batch B (2026-12-15): H3-Manju, magi-2, H3-Lite spec alignment.

Spec source: GET /api/video/models on 2026-12-15. No live calls.
"""

from __future__ import annotations

import unittest

import torch

import xhcy_h3_specs as specs
from nodes_magi2 import XHCYMagi2, XHCYMagi2Frames, XHCYMagi2Reference
from nodes_minimax_h3 import XHCYMiniMaxH3
from nodes_minimax_h3_frames import XHCYMiniMaxH3Frames
from xhcy_client import XHCYError


def _content(images=0, videos=0, audios=0):
    items = [{"type": "text", "text": "x"}]
    items += [{"type": "image_url", "role": "reference_image"}] * images
    items += [{"type": "video_url", "role": "reference_video"}] * videos
    items += [{"type": "audio_url", "role": "reference_audio"}] * audios
    return items


class BatchBTests(unittest.TestCase):
    def test_lite_specs_aligned_to_live(self):
        self.assertEqual(
            specs.RESOLUTION_LIMITS["MiniMax-H3-Lite"],
            ["480P", "768P", "1080P", "2K"],
        )
        self.assertEqual(specs.MODES["MiniMax-H3-Lite"], ["text", "reference"])
        # Lite 不再进首尾帧节点，Manju 只进参考节点
        self.assertEqual(XHCYMiniMaxH3Frames.VARIANT_MODELS, ["MiniMax-H3"])
        self.assertEqual(
            XHCYMiniMaxH3.VARIANT_MODELS, ["MiniMax-H3", "MiniMax-H3-Lite"]
        )
        self.assertIn("MiniMax-H3-Manju", specs.REFERENCE_MODELS)
        self.assertNotIn("MiniMax-H3-Manju", specs.TEXT_MODELS)

    def test_manju_limits(self):
        self.assertEqual(specs.RATIO_LIMITS["MiniMax-H3-Manju"], ["9:16", "16:9"])
        self.assertEqual(specs.DURATION_LIMITS["MiniMax-H3-Manju"], (1, 15))
        # 参考节点是 v3 schema（需 ComfyUI 的 comfy_api），这里用同表校验基类逻辑
        from xhcy_video_base import XHCYVideoBase

        class _Ref(XHCYVideoBase):
            MEDIA_LIMITS = specs.REFERENCE_LIMITS

        validate = _Ref.validate_media_limits
        validate("MiniMax-H3-Manju", _content(images=9))
        with self.assertRaises(XHCYError):  # 必须接参考图
            validate("MiniMax-H3-Manju", _content())
        with self.assertRaises(XHCYError):  # 不接音频
            validate("MiniMax-H3-Manju", _content(images=1, audios=1))
        with self.assertRaises(XHCYError):  # 不接参考视频
            validate("MiniMax-H3-Manju", _content(images=1, videos=1))

    def test_magi2_specs_and_limits(self):
        self.assertEqual(XHCYMagi2.RESOLUTION_LIMITS["magi-2"], ["1080P"])
        self.assertEqual(XHCYMagi2.DURATION_LIMITS["magi-2"], (4, 30))
        XHCYMagi2Reference.validate_media_limits(
            "magi-2", _content(images=10, videos=5, audios=5)
        )
        with self.assertRaises(XHCYError):
            XHCYMagi2Reference.validate_media_limits("magi-2", _content(images=11))
        required = XHCYMagi2.INPUT_TYPES()["required"]
        self.assertEqual(required["resolution"][0], ["1080P"])
        self.assertEqual(required["model"][0], ["magi-2"])

    def test_magi2_frames_requires_a_frame(self):
        with self.assertRaises(XHCYError):
            XHCYMagi2Frames.build_content("move", {})
        content = XHCYMagi2Frames.build_content(
            "move", {"first_frame": torch.zeros(1, 8, 8, 3)}
        )
        self.assertEqual(content[1]["role"], "first_frame")


if __name__ == "__main__":
    unittest.main()
