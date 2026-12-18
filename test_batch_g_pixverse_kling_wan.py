"""Batch G (2026-12-18): PixVerse 11 + Kling 3 + HappyWan/Wan 3.0 4 nodes.

Spec sources: GET /api/video/models (PixVerse, incl. contract) and the
backend PR #364 contract (Kling/Wan). No live calls: a fake client
captures the submit payload.
"""

from __future__ import annotations

import unittest
from unittest import mock

import torch

import nodes_kling_wan as kw
import nodes_pixverse as pv
import xhcy_video_base as vb
from xhcy_client import XHCYError


def _img(n=1):
    return torch.zeros(n, 8, 8, 3)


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


def run_node(cls, prompt="一只猫在草地上跑", **overrides):
    """按 INPUT_TYPES 默认值组装参数跑 generate，返回提交 payload。"""
    _FakeClient.payloads = []
    kwargs = {}
    for name, (_kind, opts) in cls.INPUT_TYPES()["required"].items():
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
            mock.patch.object(cls, "_save_video",
                              classmethod(lambda c, raw, tid: "/tmp/fake.mp4")):
        cls().generate(**kwargs)
    assert len(_FakeClient.payloads) == 1
    return _FakeClient.payloads[0]


class RegistrationTests(unittest.TestCase):
    def test_eighteen_nodes_with_seed_and_settings(self):
        self.assertEqual(len(pv.NODE_CLASS_MAPPINGS), 11)
        self.assertEqual(len(kw.NODE_CLASS_MAPPINGS), 7)
        models = [c.VARIANT_MODELS[0] for c in pv.NODE_CLASS_MAPPINGS.values()]
        self.assertEqual(models, [
            "pixverse-video", "pixverse-image-avatar", "pixverse-lipsync",
            "pixverse-motion-control", "pixverse-multi-transition",
            "pixverse-real-estate-agent", "pixverse-sound-effect",
            "pixverse-subject-swap", "pixverse-vibemv-agent",
            "pixverse-video-restyle", "pixverse-video-upscale",
        ])
        models = [c.VARIANT_MODELS[0] for c in kw.NODE_CLASS_MAPPINGS.values()]
        self.assertEqual(models, [
            "kling-4.5-preview", "kling-video-4.0", "kling-video-4.0-flash",
            "happywan", "happywan-prime", "wan3.0-video", "wan3.0-video-prime",
        ])
        for cls in list(pv.NODE_CLASS_MAPPINGS.values()) + list(
                kw.NODE_CLASS_MAPPINGS.values()):
            types = cls.INPUT_TYPES()
            self.assertTrue(types["required"]["seed"][1]["control_after_generate"])
            self.assertIn("settings", types["optional"])


class PixVerseVideoTests(unittest.TestCase):
    def test_text_mode_payload(self):
        payload = run_node(pv.XHCYPixVerseVideo)
        self.assertEqual(payload["model"], "pixverse-video")
        self.assertEqual(payload["mode"], "text")
        self.assertEqual(payload["model_version"], "v6")
        self.assertEqual(payload["ratio"], "16:9")
        self.assertNotIn("seed", payload)  # 本地 seed 不发接口

    def test_img_mode_drops_ratio_and_expand_rejects_prompt(self):
        payload = run_node(pv.XHCYPixVerseVideo, mode="img", first_frame=_img())
        self.assertNotIn("ratio", payload)
        with self.assertRaises(XHCYError):
            run_node(pv.XHCYPixVerseVideo, mode="expand",
                     source_task_id="task_src")
        payload = run_node(pv.XHCYPixVerseVideo, prompt="", mode="expand",
                           source_task_id="task_src")
        self.assertEqual(payload["source_task_id"], "task_src")

    def test_legacy_duration_and_audio_gates(self):
        with self.assertRaises(XHCYError):  # v5 只接受 5/8 秒
            run_node(pv.XHCYPixVerseVideo, model_version="v5", duration=7)
        with self.assertRaises(XHCYError):  # generate_audio 需 v5.5+
            run_node(pv.XHCYPixVerseVideo, model_version="v5",
                     duration=5, generate_audio=True)
        with self.assertRaises(XHCYError):  # transition 版本集
            run_node(pv.XHCYPixVerseVideo, mode="transition",
                     model_version="v5.5", duration=5,
                     first_frame=_img(), last_frame=_img())

    def test_fusion_reference_video_requires_v6(self):
        with self.assertRaises(XHCYError):
            run_node(pv.XHCYPixVerseVideo, mode="fusion", model_version="v5.6",
                     duration=5, ratio="auto",
                     reference_video_url1="https://example.com/ref.mp4")
        payload = run_node(pv.XHCYPixVerseVideo, mode="fusion", ratio="auto",
                           reference_video_url1="https://example.com/ref.mp4")
        self.assertEqual(payload["content"][1]["role"], "reference_video")


class PixVerseEditingTests(unittest.TestCase):
    def test_lipsync_source_xor_and_tts(self):
        with self.assertRaises(XHCYError):  # 都不填
            run_node(pv.XHCYPixVerseLipSync, prompt="")
        with self.assertRaises(XHCYError):  # prompt 拒收
            run_node(pv.XHCYPixVerseLipSync, source_task_id="t1",
                     audio_url="https://example.com/a.mp3")
        with self.assertRaises(XHCYError):  # TTS 文案太短
            run_node(pv.XHCYPixVerseLipSync, prompt="", source_task_id="t1",
                     tts_speaker_id="sp1", tts_content="太短")
        payload = run_node(pv.XHCYPixVerseLipSync, prompt="",
                           source_task_id="t1", tts_speaker_id="sp1",
                           tts_content="这是一段足够长的对口型文案，用来测试提交流程是否正常工作，请确认。")
        self.assertNotIn("ratio", payload)
        self.assertEqual(payload["lip_sync_tts_speaker_id"], "sp1")

    def test_data_uri_video_source_rejected(self):
        with self.assertRaises(XHCYError):
            run_node(pv.XHCYPixVerseVideoUpscale, prompt="",
                     source_video_url="data:video/mp4;base64,AAAA")

    def test_strict_duration(self):
        with self.assertRaises(XHCYError):  # 超分上限 30 秒，不静默收进区间
            run_node(pv.XHCYPixVerseVideoUpscale, prompt="",
                     source_task_id="t1", duration=31)

    def test_multi_transition_segments(self):
        payload = run_node(pv.XHCYPixVerseMultiTransition, prompt="转场",
                           image1=_img(), image2=_img(), image3=_img(),
                           segment_durations="3,3,4", duration=10)
        self.assertNotIn("content", payload)
        self.assertEqual([f["duration"] for f in payload["multi_transition"]],
                         [3, 3, 4])
        self.assertEqual(payload["multi_transition"][0]["prompt"], "转场")
        with self.assertRaises(XHCYError):  # 分段个数对不上
            run_node(pv.XHCYPixVerseMultiTransition, prompt="",
                     image1=_img(), image2=_img(), segment_durations="3,3,4")

    def test_restyle_xor(self):
        with self.assertRaises(XHCYError):
            run_node(pv.XHCYPixVerseVideoRestyle, prompt="水彩风",
                     source_task_id="t1", restyle_id=3)
        payload = run_node(pv.XHCYPixVerseVideoRestyle, prompt="",
                           source_task_id="t1", restyle_id=3, platform_seed=42)
        self.assertEqual(payload["restyle_id"], 3)
        self.assertEqual(payload["seed"], 42)


class PixVerseAgentTests(unittest.TestCase):
    def test_real_estate_rules(self):
        with self.assertRaises(XHCYError):  # 图数不足
            run_node(pv.XHCYPixVerseRealEstate, prompt="", images=_img(3))
        payload = run_node(pv.XHCYPixVerseRealEstate, prompt="", images=_img(6))
        self.assertEqual(len(payload["content"]), 6)
        with self.assertRaises(XHCYError):  # fast 无 21:9
            run_node(pv.XHCYPixVerseRealEstate, prompt="", images=_img(6),
                     model_version="fast", ratio="21:9")
        with self.assertRaises(XHCYError):  # product_url 与 prompt 互斥
            run_node(pv.XHCYPixVerseRealEstate,
                     product_url="https://example.com/house")
        payload = run_node(pv.XHCYPixVerseRealEstate, prompt="",
                           product_url="https://example.com/house")
        self.assertEqual(payload["product_url"], "https://example.com/house")
        self.assertNotIn("content", payload)

    def test_vibemv_rules(self):
        with self.assertRaises(XHCYError):  # audio 必填
            run_node(pv.XHCYPixVerseVibeMV, prompt="")
        with self.assertRaises(XHCYError):  # Custom 需图
            run_node(pv.XHCYPixVerseVibeMV, prompt="",
                     audio_url="https://example.com/song.mp3", mv_style="Custom")
        payload = run_node(pv.XHCYPixVerseVibeMV, prompt="",
                           audio_url="https://example.com/song.mp3",
                           mv_style="Custom", style_image=_img())
        self.assertEqual(payload["mv_style"], "Custom")


class KlingTests(unittest.TestCase):
    def test_45_draft_payload(self):
        payload = run_node(kw.XHCYKling45Preview, prompt="", draft_id="draft_1")
        self.assertEqual(payload["draft_id"], "draft_1")
        for key in ("duration", "ratio", "content", "prompt_mode"):
            self.assertNotIn(key, payload)
        with self.assertRaises(XHCYError):  # 草稿不能带 prompt
            run_node(kw.XHCYKling45Preview, draft_id="draft_1")

    def test_45_frames_prompt_optional(self):
        payload = run_node(kw.XHCYKling45Preview, prompt="",
                           first_frame=_img(), last_frame=_img())
        self.assertEqual([i["role"] for i in payload["content"]],
                         ["first_frame", "last_frame"])
        with self.assertRaises(XHCYError):  # adaptive 非 omni 不可用
            run_node(kw.XHCYKling45Preview, ratio="adaptive")

    def test_40_omni_and_hdr(self):
        payload = run_node(
            kw.XHCYKling40, ratio="adaptive", image1=_img(),
            element_ids="el1\nel2", voice_ids="vo1", audio="native")
        types = [i["type"] for i in payload["content"]]
        self.assertEqual(types, ["text", "image_url", "element", "element", "voice"])
        self.assertEqual(payload["audio"], "native")
        with self.assertRaises(XHCYError):  # voice 需 element
            run_node(kw.XHCYKling40, voice_ids="vo1")
        with self.assertRaises(XHCYError):  # hdr 需 1080P/4K
            run_node(kw.XHCYKling40, dynamic_range="hdr", resolution="720P")

    def test_flash_has_no_last_frame(self):
        optional = kw.XHCYKling40Flash.INPUT_TYPES()["optional"]
        self.assertNotIn("last_frame", optional)
        self.assertNotIn("middle_frame", optional)
        payload = run_node(kw.XHCYKling40Flash, prompt="", first_frame=_img())
        self.assertEqual(payload["resolution"], "720P")


class WanTests(unittest.TestCase):
    def test_happywan_smart_duration_default(self):
        payload = run_node(kw.XHCYHappyWan)
        self.assertEqual(payload["duration"], -1)
        self.assertEqual(payload["reference_task_type"], "auto")
        self.assertTrue(payload["generate_audio"])

    def test_happywan_edit_rules(self):
        with self.assertRaises(XHCYError):  # edit 需 adaptive
            run_node(kw.XHCYHappyWan, prompt="", reference_task_type="edit",
                     ratio="16:9",
                     reference_video_urls="https://example.com/v.mp4")
        payload = run_node(kw.XHCYHappyWan, prompt="",
                           reference_task_type="edit", ratio="adaptive",
                           reference_video_urls="https://example.com/v.mp4")
        self.assertEqual(payload["duration"], -1)

    def test_frame_reference_mutex(self):
        with self.assertRaises(XHCYError):
            run_node(kw.XHCYHappyWan, prompt="", first_frame=_img(),
                     reference_images=_img(2))

    def test_wan30_seed_and_file_rules(self):
        payload = run_node(kw.XHCYWan30Video, platform_seed=7)
        self.assertEqual(payload["seed"], 7)
        self.assertEqual(payload["duration"], 5)
        with self.assertRaises(XHCYError):  # file 需 prompt_extend
            run_node(kw.XHCYWan30Video, file_url="https://example.com/f.pdf")
        with self.assertRaises(XHCYError):  # file/link 互斥
            run_node(kw.XHCYWan30Video, prompt_extend=True,
                     file_url="https://example.com/f.pdf",
                     link_url="https://example.com/page")


if __name__ == "__main__":
    unittest.main()
