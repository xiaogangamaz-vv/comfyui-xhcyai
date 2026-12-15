"""Concurrent submit/collect pairs for the XHCY image nodes.

Each image node gets a submit twin with identical inputs: it starts the
generation on a bounded thread pool and returns a task handle at once,
so a workflow can fan out many prompts and generate in parallel instead
of one node after another. The collect node waits for up to 8 handles
and restores their order.

Failures are explicit: collect waits for every handle, then reports each
failed slot with its original error (successful files are listed too)
instead of silently dropping it.
"""

from __future__ import annotations

import concurrent.futures
import threading
import uuid

import torch

try:
    from .nodes_gpt_image_2 import XHCYGPTImage2
    from .nodes_gpt_image_25 import XHCYGPTImage25
    from .nodes_grok_image import XHCYGrokImage
    from .nodes_nano_banana import XHCYNanoBanana
    from .nodes_seedream_v5 import XHCYSeedreamV5
    from .xhcy_client import XHCYError
except ImportError:  # standalone debugging / unittest
    from nodes_gpt_image_2 import XHCYGPTImage2  # type: ignore
    from nodes_gpt_image_25 import XHCYGPTImage25  # type: ignore
    from nodes_grok_image import XHCYGrokImage  # type: ignore
    from nodes_nano_banana import XHCYNanoBanana  # type: ignore
    from nodes_seedream_v5 import XHCYSeedreamV5  # type: ignore
    from xhcy_client import XHCYError  # type: ignore


MAX_WORKERS = 8
MAX_PENDING = 32
TASK_TYPE = "XHCY_IMAGE_TASK"

_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=MAX_WORKERS, thread_name_prefix="xhcy-image")
_LOCK = threading.Lock()
_TASKS: dict[str, concurrent.futures.Future] = {}


def _submit(node_cls, kwargs: dict) -> str:
    with _LOCK:
        pending = sum(1 for f in _TASKS.values() if not f.done())
        if pending >= MAX_PENDING:
            raise XHCYError(
                f"并发任务已达上限（{MAX_PENDING} 个未完成），请先用收集节点取走结果再提交。"
            )
        handle = uuid.uuid4().hex
        instance = node_cls()
        _TASKS[handle] = _POOL.submit(instance.generate, **kwargs)
    return handle


def _make_submit_class(node_cls, node_id: str, display: str):
    class _Submit(node_cls):
        NODE_ID = node_id
        RETURN_TYPES = (TASK_TYPE,)
        RETURN_NAMES = ("task",)
        FUNCTION = "submit"
        DESCRIPTION = f"{display}：提交后立刻返回任务句柄，与收集节点配对并行生成。"

        def submit(self, **kwargs):
            return (_submit(node_cls, kwargs),)

    _Submit.__name__ = node_cls.__name__ + "Submit"
    return _Submit


_SOURCES = [
    (XHCYNanoBanana, "xhcy_nano_banana_submit", "XHCY Nano Banana（并发提交）"),
    (XHCYGPTImage2, "xhcy_gpt_image_2_submit", "XHCY GPT Image 2（并发提交）"),
    (XHCYGPTImage25, "xhcy_gpt_image_25_submit", "XHCY GPT Image 2.5 / 2.6（并发提交）"),
    (XHCYSeedreamV5, "xhcy_seedream_v5_submit", "XHCY Seedream 5.0 / 5.5（并发提交）"),
    (XHCYGrokImage, "xhcy_grok_image_submit", "XHCY Grok Imagine Image 2.0（并发提交）"),
]

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
for _cls, _node_id, _display in _SOURCES:
    NODE_CLASS_MAPPINGS[_node_id] = _make_submit_class(_cls, _node_id, _display)
    NODE_DISPLAY_NAME_MAPPINGS[_node_id] = _display


class XHCYImageCollect:
    """Wait for submit handles and stack the images in slot order."""

    CATEGORY = "XHCY/Image"
    RETURN_TYPES = ("IMAGE", "STRING", "STRING")
    RETURN_NAMES = ("image", "status", "saved_paths")
    FUNCTION = "collect"
    DESCRIPTION = "XHCY AI · 并发收集（等提交句柄完成，按槽位顺序合并）"

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # 句柄是运行时对象，缓存键不可靠：每次 Queue 都真收集，
        # 避免吃到上一批的旧图。收集本身不发新请求、不扣费，
        # 扣费只发生在提交节点真跑时（同参数同 seed 走缓存）。
        return float("nan")

    @classmethod
    def INPUT_TYPES(cls):
        return {"optional": {
            f"task{i}": (TASK_TYPE, {"tooltip": f"并发提交句柄 #{i}。"})
            for i in range(1, 9)
        }}

    def collect(self, **kwargs):
        handles = [kwargs.get(f"task{i}") for i in range(1, 9)]
        handles = [h for h in handles if h]
        if not handles:
            raise XHCYError("请至少连接一个并发提交句柄（task1）")
        results, failures = [], []
        for index, handle in enumerate(handles, start=1):
            with _LOCK:
                future = _TASKS.pop(handle, None)
            if future is None:
                failures.append(f"task{index}：句柄不存在或已被收集过")
                continue
            try:
                results.append(future.result())
            except Exception as exc:  # 原样显形，不吞失败
                failures.append(f"task{index}：{exc}")
        if failures:
            done = "\n".join(r[2] for r in results)
            raise XHCYError(
                "并发收集有失败项：\n" + "\n".join(failures)
                + (f"\n已成功的图片文件：\n{done}" if done else "")
            )
        tensors = [r[0] for r in results]
        height = max(t.shape[1] for t in tensors)
        width = max(t.shape[2] for t in tensors)
        padded = []
        for tensor in tensors:
            for item in tensor:
                canvas = torch.zeros(height, width, item.shape[2], dtype=item.dtype)
                canvas[: item.shape[0], : item.shape[1]] = item
                padded.append(canvas)
        paths = "\n".join(r[2] for r in results)
        status = f"XHCY 并发收集成功\n任务数：{len(results)}\n图片数：{len(padded)}\n文件：\n{paths}"
        return (torch.stack(padded), status, paths)


NODE_CLASS_MAPPINGS["xhcy_image_collect"] = XHCYImageCollect
NODE_DISPLAY_NAME_MAPPINGS["xhcy_image_collect"] = "XHCY 并发收集（图像）"
