"""Batch C (2026-12-15): TTS / voice design / clone / ASR / voice list.

Contracts from the platform audio doc; HTTP stubbed, no live calls.
"""

from __future__ import annotations

import io
import tempfile
import unittest
import wave
from unittest import mock

import requests
import torch

import nodes_audio
from nodes_audio import (
    XHCYASR,
    XHCYTTS,
    XHCYVoiceClone,
    XHCYVoiceDesign,
    XHCYVoiceList,
    decode_audio_payload,
)
from xhcy_client import XHCYError


def _wav_bytes(seconds=0.1, rate=16000):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\x00\x10" * int(seconds * rate))
    return buffer.getvalue()


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload
        self.content = b""
        self.text = ""

    def json(self):
        return self._payload


class BatchCAudioTests(unittest.TestCase):
    def setUp(self):
        self._tmpdir = tempfile.TemporaryDirectory()
        self._output = nodes_audio._output_dir
        nodes_audio._output_dir = lambda: self._tmpdir.name
        self.calls = []
        self.queue = []

    def tearDown(self):
        nodes_audio._output_dir = self._output
        self._tmpdir.cleanup()

    def _patch(self):
        def request(session, method, url, **kwargs):
            self.calls.append((method, url, kwargs))
            return _Resp(self.queue.pop(0))

        return mock.patch.object(requests.Session, "request", request)

    def test_decode_hex_and_base64(self):
        self.assertEqual(decode_audio_payload("abcd"), bytes.fromhex("abcd"))
        import base64

        self.assertEqual(
            decode_audio_payload(base64.b64encode(b"hello!").decode()), b"hello!"
        )
        with self.assertRaises(XHCYError):
            decode_audio_payload("")

    def test_tts_payload_and_audio_output(self):
        self.queue = [{
            "base_resp": {"status_code": 0},
            "data": {"audio": _wav_bytes().hex()},
            "extra_info": {"usage_characters": 12},
        }]
        with self._patch():
            audio, status, path = XHCYTTS().synthesize(
                text="你好", model="speech-2.8-turbo", voice_id="sys-1",
                speed=1.2, vol=1.0, pitch=0,
                api_key="sk-test", base_url="https://example.invalid",
            )
        body = self.calls[0][2]["json"]
        self.assertTrue(self.calls[0][1].endswith("/v1/t2a_v2"))
        self.assertEqual(body["voice_setting"], {"voice_id": "sys-1", "speed": 1.2})
        self.assertEqual(audio["sample_rate"], 16000)
        self.assertEqual(audio["waveform"].shape[0], 1)
        self.assertIn("计费字符：12", status)

    def test_tts_guards_do_not_submit(self):
        for kwargs in (
            dict(text="", voice_id="v"),
            dict(text="x" * 10000, voice_id="v"),
            dict(text="hi", voice_id=""),
        ):
            self.calls.clear()
            with self._patch(), self.assertRaises(XHCYError):
                XHCYTTS().synthesize(
                    model="speech-2.8-hd", speed=1.0, vol=1.0, pitch=0,
                    api_key="sk-test", base_url="https://example.invalid", **kwargs,
                )
            self.assertEqual(self.calls, [])

    def test_voice_design_returns_id_and_trial(self):
        self.queue = [{
            "base_resp": {"status_code": 0},
            "voice_id": "Designed1",
            "trial_audio": _wav_bytes().hex(),
        }]
        with self._patch():
            voice_id, audio, _ = XHCYVoiceDesign().design(
                prompt="warm", preview_text="hi",
                api_key="sk-test", base_url="https://example.invalid",
            )
        self.assertEqual(voice_id, "Designed1")
        self.assertIn("waveform", audio)

    def test_voice_clone_uploads_then_clones(self):
        self.queue = [
            {"base_resp": {"status_code": 0}, "file": {"file_id": 88}},
            {"base_resp": {"status_code": 0}, "demo_audio": "https://example.invalid/d"},
        ]
        audio = {"waveform": torch.zeros(1, 1, 16000), "sample_rate": 16000}
        with self._patch():
            voice_id, status = XHCYVoiceClone().clone(
                audio=audio, voice_id="CloneVoice01", preview_text="hi",
                model="speech-2.8-hd",
                api_key="sk-test", base_url="https://example.invalid",
            )
        self.assertEqual(voice_id, "CloneVoice01")
        self.assertTrue(self.calls[0][1].endswith("/v1/files/upload"))
        self.assertEqual(self.calls[0][2]["data"], {"purpose": "voice_clone"})
        self.assertTrue(self.calls[1][1].endswith("/v1/voice_clone"))
        self.assertEqual(
            self.calls[1][2]["json"],
            {"file_id": 88, "voice_id": "CloneVoice01",
             "text": "hi", "model": "speech-2.8-hd"},
        )

    def test_asr_multipart_and_text(self):
        self.queue = [{"text": "hello", "duration": 3}]
        audio = {"waveform": torch.zeros(1, 1, 16000), "sample_rate": 16000}
        with self._patch():
            text, status = XHCYASR().transcribe(
                audio=audio, response_format="json",
                api_key="sk-test", base_url="https://example.invalid",
            )
        self.assertEqual(text, "hello")
        self.assertTrue(self.calls[0][1].endswith("/v1/speech_to_text"))
        self.assertEqual(
            self.calls[0][2]["data"],
            {"model": "Speech-to-Text", "response_format": "json"},
        )
        self.assertIn("file", self.calls[0][2]["files"])

    def test_voice_list_formats_entries(self):
        self.queue = [{
            "base_resp": {"status_code": 0},
            "system_voice": [{"voice_id": "sys-1", "voice_name": "小星"}],
            "voice_cloning": [{"voice_id": "mine"}],
        }]
        with self._patch():
            (text,) = XHCYVoiceList().list_voices(
                voice_type="all", api_key="sk-test",
                base_url="https://example.invalid",
            )
        self.assertIn("sys-1（小星）", text)
        self.assertIn("mine", text)


if __name__ == "__main__":
    unittest.main()
