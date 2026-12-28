"""Batch F (2026-12-16): video concurrent submit/collect, idempotency key,
thread-local material budget, gateway-timeout recovery anti-crossing, seed.
Mock only: no live calls, no real key.
"""

from __future__ import annotations

import concurrent.futures
import json
import math
import pathlib
import threading
import time
import unittest
from unittest import mock

import requests

import nodes_video_concurrent as vc
import xhcy_video_base as vb
from nodes_video_concurrent import NODE_CLASS_MAPPINGS as VCONC, XHCYVideoCollect
from xhcy_client import XHCYClient, XHCYError

SUBMIT_IDS = [
    "xhcy_minimax_h3_submit",
    "xhcy_minimax_h3_frames_submit",
    "xhcy_minimax_h3_ref_submit",
    "xhcy_h3_regen_submit",
    "xhcy_magi2_submit",
    "xhcy_magi2_frames_submit",
    "xhcy_magi2_ref_submit",
    "xhcy_video_enhance_submit",
]


class _Resp:
    def __init__(self, payload=None, status_code=200):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.content = b"{}"
        self.headers = {}

    def json(self):
        return self._payload

    def close(self):
        return None


class IdempotencyKeyTests(unittest.TestCase):
    def setUp(self):
        self.client = XHCYClient("sk-test", "https://example.invalid")
        self.seen = []

    def _install(self, responses):
        queue = list(responses)

        def request(session, method, url, **kwargs):
            self.seen.append((method, url, kwargs))
            return queue.pop(0)

        patch = mock.patch.object(requests.Session, "request", request)
        patch.start()
        self.addCleanup(patch.stop)
        sleep_patch = mock.patch("xhcy_client.time.sleep", lambda *_: None)
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def test_retry_reuses_same_key(self):
        self._install([
            _Resp({"error": "bad gateway"}, 502),
            _Resp({"error": "bad gateway"}, 503),
            _Resp({"task_id": "t1", "status": "queued"}, 200),
        ])
        out = self.client.post_json("/v1/video/generations", {"model": "m"}, "视频生成请求")
        self.assertEqual(out["task_id"], "t1")
        keys = [kw["headers"]["Idempotency-Key"] for _, _, kw in self.seen]
        self.assertEqual(len(keys), 3)
        self.assertEqual(len(set(keys)), 1)
        self.assertLessEqual(len(keys[0]), 128)

    def test_new_submission_new_key(self):
        self._install([_Resp({"task_id": "a"}), _Resp({"task_id": "b"})])
        self.client.post_json("/v1/video/generations", {"model": "m"}, "视频生成请求")
        self.client.post_json("/v1/video/generations", {"model": "m"}, "视频生成请求")
        keys = [kw["headers"]["Idempotency-Key"] for _, _, kw in self.seen]
        self.assertNotEqual(keys[0], keys[1])

    def test_409_idempotency_message(self):
        self._install([
            _Resp({"error": {"code": "idempotency_key_in_flight",
                             "message": "duplicate"}}, 409),
        ])
        with self.assertRaises(XHCYError) as ctx:
            self.client.post_json("/v1/video/generations", {"model": "m"}, "视频生成请求")
        text = str(ctx.exception)
        self.assertIn("已被平台收下", text)
        self.assertIn("不要重复提交", text)


class VideoConcurrentTests(unittest.TestCase):
    def test_eight_submit_twins_and_collect(self):
        for node_id in SUBMIT_IDS:
            cls = VCONC[node_id]
            self.assertEqual(cls.RETURN_TYPES, ("XHCY_VIDEO_TASK",), node_id)
            self.assertIn("seed", cls.INPUT_TYPES()["required"], node_id)
        self.assertEqual(XHCYVideoCollect.RETURN_TYPES,
                         ("VIDEO",) * 8 + ("STRING", "STRING"))
        self.assertTrue(math.isnan(XHCYVideoCollect.IS_CHANGED()))
        self.assertEqual(vc.MAX_WORKERS, 4)
        self.assertEqual(vc.MAX_PENDING, 8)

    def test_collect_order_and_failure_with_task_id(self):
        def done(path, task_id):
            future = concurrent.futures.Future()
            future.set_result((f"video-{task_id}", "ok", path, task_id))
            return future

        vc._TASKS["a"] = done("a.mp4", "task-a")
        vc._TASKS["b"] = done("b.mp4", "task-b")
        out = XHCYVideoCollect().collect(task2="b", task1="a")
        self.assertEqual(out[0], "video-task-a")
        self.assertEqual(out[1], "video-task-b")
        self.assertIsNone(out[2])
        self.assertEqual(out[9], "a.mp4\nb.mp4")
        self.assertIn("task-a", out[8])

        bad = concurrent.futures.Future()
        bad.set_exception(XHCYError("生成失败：上游拒绝（任务 task-x，状态 failed）"))
        vc._TASKS["c"] = done("c.mp4", "task-c")
        vc._TASKS["d"] = bad
        with self.assertRaises(XHCYError) as ctx:
            XHCYVideoCollect().collect(task1="c", task2="d")
        text = str(ctx.exception)
        self.assertIn("task-x", text)
        self.assertIn("c.mp4", text)
        self.assertIn("task-c", text)
        with self.assertRaises(XHCYError):
            XHCYVideoCollect().collect()

    def test_concurrent_submit_runs_in_parallel(self):
        import nodes_magi2

        original = nodes_magi2.XHCYMagi2.generate

        def slow(self, **kwargs):
            time.sleep(0.4)
            return ("v", "ok", "x.mp4", "task-x")

        nodes_magi2.XHCYMagi2.generate = slow
        try:
            submit = VCONC["xhcy_magi2_submit"]()
            started = time.time()
            handles = [submit.submit()[0] for _ in range(3)]
            submit_elapsed = time.time() - started
            out = XHCYVideoCollect().collect(
                task1=handles[0], task2=handles[1], task3=handles[2])
            total = time.time() - started
        finally:
            nodes_magi2.XHCYMagi2.generate = original
        self.assertLess(submit_elapsed, 0.3)
        self.assertLess(total, 1.0)
        self.assertEqual(out[9], "x.mp4\nx.mp4\nx.mp4")


class BudgetIsolationTests(unittest.TestCase):
    def test_budget_is_thread_local(self):
        vb.reset_material_budget()
        vb._charge_budget(b"x" * 100, "参考图")
        seen = {}

        def worker():
            vb.reset_material_budget()
            vb._charge_budget(b"y" * 50, "参考图")
            seen["worker"] = vb._BUDGET_LOCAL.used

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        self.assertEqual(seen["worker"], 50)
        self.assertEqual(vb._BUDGET_LOCAL.used, 100)


class RecoveryAntiCrossingTests(unittest.TestCase):
    def _client_with_listing(self, items):
        client = mock.Mock()
        client.list_video_tasks.return_value = {"items": items}
        return client

    def test_single_candidate_recovered(self):
        started = time.time()
        client = self._client_with_listing([
            {"model": "MiniMax-H3", "created_at": started, "task_id": "only", "status": "queued"},
            {"model": "magi-2", "created_at": started, "task_id": "other", "status": "queued"},
        ])
        with mock.patch.object(vb, "sleep_interruptible", lambda *_: None):
            out = vb.XHCYVideoBase._recover_after_gateway_timeout(
                client, "MiniMax-H3", started, XHCYError("HTTP 524 超时"))
        self.assertEqual(out["task_id"], "only")

    def test_multiple_candidates_fail_explicitly(self):
        started = time.time()
        client = self._client_with_listing([
            {"model": "MiniMax-H3", "created_at": started, "task_id": "sibling-1", "status": "queued"},
            {"model": "MiniMax-H3", "created_at": started + 1, "task_id": "sibling-2", "status": "queued"},
        ])
        with mock.patch.object(vb, "sleep_interruptible", lambda *_: None):
            with self.assertRaises(XHCYError) as ctx:
                vb.XHCYVideoBase._recover_after_gateway_timeout(
                    client, "MiniMax-H3", started, XHCYError("HTTP 524 超时"))
        text = str(ctx.exception)
        self.assertIn("sibling-1", text)
        self.assertIn("sibling-2", text)
        self.assertIn("不要重复提交", text)

    def test_409_idempotency_also_recovers(self):
        started = time.time()
        client = self._client_with_listing([
            {"model": "MiniMax-H3", "created_at": started, "task_id": "mine", "status": "queued"},
        ])
        with mock.patch.object(vb, "sleep_interruptible", lambda *_: None):
            out = vb.XHCYVideoBase._recover_after_gateway_timeout(
                client, "MiniMax-H3", started,
                XHCYError("已被平台收下（HTTP 409 幂等键冲突 idempotency）"))
        self.assertEqual(out["task_id"], "mine")


class WorkflowTests(unittest.TestCase):
    def test_workflows_reference_real_nodes(self):
        root = pathlib.Path(vc.__file__).resolve().parent
        known = set(VCONC) | {
            "xhcy_api_settings", "xhcy_nano_banana", "xhcy_tts", "xhcy_voice_list",
            "xhcy_gpt_image_2", "xhcy_gpt_image_25", "xhcy_seedream_v5",
            "xhcy_grok_image", "xhcy_chat", "xhcy_minimax_h3",
            "xhcy_magi2_frames", "xhcy_voice_design", "xhcy_asr",
            "xhcy_grok_image_submit", "xhcy_image_collect",
            "xhcy_pixverse_video", "xhcy_kling_45_preview", "xhcy_happywan",
            "xhcy_seedance2",
            "LoadImage", "PreviewImage", "PreviewAudio",
        }
        files = sorted((root / "workflows").glob("*.json"))
        self.assertEqual(len(files), 20)
        for path in files:
            data = json.loads(path.read_text())
            for node in data["nodes"]:
                self.assertIn(node["type"], known, f"{path.name}: {node['type']}")


if __name__ == "__main__":
    unittest.main()
