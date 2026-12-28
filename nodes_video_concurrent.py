"""Concurrent submit/collect pairs for the XHCY video nodes.

Each video node gets a submit twin with identical inputs: it starts the
generation on a bounded thread pool (separate from the image pool) and
returns a task handle at once, so several videos generate in parallel
instead of one node after another. The collect node waits for up to 8
handles and restores their order as 8 VIDEO outputs.

Semantics the user must know (also in node descriptions):
- Cancelling in ComfyUI stops every pooled task (global interrupt flag).
- A task already submitted to the platform cannot be cancelled and is
  still billed; collect failures carry the platform task_id so the
  finished video can be found in the site's task list.
- Failures are explicit: collect waits for every handle, then reports
  each failed slot with its original error and lists successful files
  instead of silently dropping anything.
"""

from __future__ import annotations

import concurrent.futures
import os
import threading
import uuid

try:
    from .nodes_magi2 import XHCYMagi2, XHCYMagi2Frames, XHCYMagi2Reference
    from .nodes_minimax_h3 import XHCYMiniMaxH3
    from .nodes_minimax_h3_frames import XHCYMiniMaxH3Frames
    from .xhcy_h3_specs import (
        DEFAULT_DURATION as _H3_DEFAULT_DURATION,
        DEFAULT_MODEL as _H3_DEFAULT_MODEL,
        DEFAULT_RATIO as _H3_DEFAULT_RATIO,
        DEFAULT_RESOLUTION as _H3_DEFAULT_RESOLUTION,
        DURATION_LIMITS as _H3_DURATION_LIMITS,
        DURATION_TOOLTIP as _H3_DURATION_TOOLTIP,
        PROMPT_MAX_CHARS as _H3_PROMPT_MAX_CHARS,
        RATIO_LIMITS as _H3_RATIO_LIMITS,
        REFERENCE_LIMITS as _H3_REFERENCE_LIMITS,
        REFERENCE_MODELS as _H3_REFERENCE_MODELS,
        RESOLUTION_LIMITS as _H3_RESOLUTION_LIMITS,
    )
    from .nodes_minimax_h3_regen import XHCYMiniMaxH3Regeneration
    from .nodes_seedance import XHCYSeedance2
    from .nodes_xhcy_video_enhance import XHCYVideoSuperResolution
    from .xhcy_client import XHCYError
    from .xhcy_video_base import (
        XHCYVideoBase,
        audio_input_to_uri,
        check_reference_video_total,
        image_tensor_to_uri,
        video_input_to_uri,
    )
except ImportError:  # standalone debugging / unittest
    from nodes_magi2 import XHCYMagi2, XHCYMagi2Frames, XHCYMagi2Reference  # type: ignore
    from nodes_minimax_h3 import XHCYMiniMaxH3  # type: ignore
    from nodes_minimax_h3_frames import XHCYMiniMaxH3Frames  # type: ignore
    from xhcy_h3_specs import (  # type: ignore
        DEFAULT_DURATION as _H3_DEFAULT_DURATION,
        DEFAULT_MODEL as _H3_DEFAULT_MODEL,
        DEFAULT_RATIO as _H3_DEFAULT_RATIO,
        DEFAULT_RESOLUTION as _H3_DEFAULT_RESOLUTION,
        DURATION_LIMITS as _H3_DURATION_LIMITS,
        DURATION_TOOLTIP as _H3_DURATION_TOOLTIP,
        PROMPT_MAX_CHARS as _H3_PROMPT_MAX_CHARS,
        RATIO_LIMITS as _H3_RATIO_LIMITS,
        REFERENCE_LIMITS as _H3_REFERENCE_LIMITS,
        REFERENCE_MODELS as _H3_REFERENCE_MODELS,
        RESOLUTION_LIMITS as _H3_RESOLUTION_LIMITS,
    )
    from nodes_minimax_h3_regen import XHCYMiniMaxH3Regeneration  # type: ignore
    from nodes_seedance import XHCYSeedance2  # type: ignore
    from nodes_xhcy_video_enhance import XHCYVideoSuperResolution  # type: ignore
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_video_base import (  # type: ignore
        XHCYVideoBase,
        audio_input_to_uri,
        check_reference_video_total,
        image_tensor_to_uri,
        video_input_to_uri,
    )


MAX_REF_IMAGES = 9
MAX_REF_VIDEOS = 3
MAX_REF_AUDIOS = 3


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(os.environ.get(name, "") or default)
    except ValueError:
        return default
    return min(max(value, low), high)


# 视频单价高、轮询占线程几分钟：默认 4 路、未完成上限 8，环境变量可调。
MAX_WORKERS = _env_int("XHCY_VIDEO_CONCURRENT_WORKERS", 4, 1, 8)
MAX_PENDING = _env_int("XHCY_VIDEO_CONCURRENT_MAX_PENDING", 8, 1, 32)
TASK_TYPE = "XHCY_VIDEO_TASK"

_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=MAX_WORKERS, thread_name_prefix="xhcy-video")
_LOCK = threading.Lock()
_TASKS: dict[str, concurrent.futures.Future] = {}


def _submit(node_cls, kwargs: dict) -> str:
    with _LOCK:
        pending = sum(1 for f in _TASKS.values() if not f.done())
        if pending >= MAX_PENDING:
            raise XHCYError(
                f"视频并发任务已达上限（{MAX_PENDING} 个未完成），"
                "请先用视频并发收集节点取走结果再提交。"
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
        DESCRIPTION = (
            f"{display}：提交后立刻返回任务句柄，与视频并发收集节点配对并行生成。"
            "点取消会停掉池中全部任务；已提交到平台的任务取消不了、照常扣费，"
            "成片可在站点任务列表按 task_id 找。"
        )

        def submit(self, **kwargs):
            return (_submit(node_cls, kwargs),)

    _Submit.__name__ = node_cls.__name__ + "Submit"
    return _Submit


class _H3ReferenceLegacy(XHCYVideoBase):
    """H3 多模态参考的旧式形态，供并发提交孪生继承。

    原节点是 v3 schema（动态 Autogrow 插槽 + 写死 node_id），不能简单
    继承改名。孪生改用固定插槽 image1~9 / video1~3 / audio1~3，
    规格表与原节点共用 xhcy_h3_specs，build_content 逻辑与原节点一致。
    """

    VARIANT_MODELS = list(_H3_REFERENCE_MODELS)
    RESOLUTION_LIMITS = _H3_RESOLUTION_LIMITS
    RATIO_LIMITS = _H3_RATIO_LIMITS
    DURATION_LIMITS = _H3_DURATION_LIMITS
    DURATION_TOOLTIP = _H3_DURATION_TOOLTIP
    MEDIA_LIMITS = _H3_REFERENCE_LIMITS
    PROMPT_MAX_CHARS = _H3_PROMPT_MAX_CHARS
    DEFAULT_MODEL = _H3_DEFAULT_MODEL
    DEFAULT_RESOLUTION = _H3_DEFAULT_RESOLUTION
    DEFAULT_DURATION = _H3_DEFAULT_DURATION
    DEFAULT_RATIO = _H3_DEFAULT_RATIO
    NODE_ID = "xhcy_minimax_h3_ref"
    OUTPUT_PREFIX = "xhcy_h3_ref"
    CATEGORY = "XHCY/Video"
    DESCRIPTION = "XHCY AI · MiniMax H3 多模态参考生视频（参考图 / 参考视频 / 参考音频）"
    PROMPT_TOOLTIP = (
        "描述你要生成的视频。多张参考图时，在提示词里按顺序用"
        "「Image 1」「Image 2」引用它们。留空会直接报错，不会发出请求。"
    )

    @classmethod
    def material_inputs(cls):
        inputs = {}
        for i in range(1, MAX_REF_IMAGES + 1):
            inputs[f"image{i}"] = ("IMAGE", {"tooltip": f"参考图 #{i}（最多 {MAX_REF_IMAGES} 张）。"})
        for i in range(1, MAX_REF_VIDEOS + 1):
            inputs[f"video{i}"] = ("VIDEO", {"tooltip": f"参考视频 #{i}（最多 {MAX_REF_VIDEOS} 段）。"})
        for i in range(1, MAX_REF_AUDIOS + 1):
            inputs[f"audio{i}"] = ("AUDIO", {"tooltip": f"参考音频 #{i}（最多 {MAX_REF_AUDIOS} 段）。"})
        return inputs

    @classmethod
    def build_content(cls, prompt: str, kwargs: dict) -> list:
        # 与 nodes_minimax_h3_ref.build_content 同逻辑（固定插槽版）。
        content: list = [{"type": "text", "text": prompt}]
        videos = [kwargs.get(f"video{i}") for i in range(1, MAX_REF_VIDEOS + 1)]
        check_reference_video_total(videos)
        for i in range(1, MAX_REF_IMAGES + 1):
            batch = kwargs.get(f"image{i}")
            if batch is None:
                continue
            if not hasattr(batch, "ndim"):
                raise ValueError(f"image{i} 必须是 ComfyUI 的 IMAGE 输入")
            items = batch if batch.ndim == 4 else batch.unsqueeze(0)
            for item in items:
                content.append({
                    "type": "image_url",
                    "role": "reference_image",
                    "image_url": {"url": image_tensor_to_uri(item)},
                })
        for video in videos:
            if video is None:
                continue
            content.append({
                "type": "video_url",
                "role": "reference_video",
                "video_url": {"url": video_input_to_uri(video)},
            })
        for i in range(1, MAX_REF_AUDIOS + 1):
            audio = kwargs.get(f"audio{i}")
            if audio is None:
                continue
            content.append({
                "type": "audio_url",
                "role": "reference_audio",
                "audio_url": {"url": audio_input_to_uri(audio)},
            })
        return content


_SOURCES = [
    (XHCYMiniMaxH3, "xhcy_minimax_h3_submit", "XHCY MiniMax H3（并发提交）"),
    (XHCYMiniMaxH3Frames, "xhcy_minimax_h3_frames_submit", "XHCY MiniMax H3 首尾帧（并发提交）"),
    (_H3ReferenceLegacy, "xhcy_minimax_h3_ref_submit", "XHCY MiniMax H3 多模态参考（并发提交）"),
    (XHCYMiniMaxH3Regeneration, "xhcy_h3_regen_submit", "XHCY MiniMax H3 再生成（并发提交）"),
    (XHCYMagi2, "xhcy_magi2_submit", "XHCY magi-2（并发提交）"),
    (XHCYMagi2Frames, "xhcy_magi2_frames_submit", "XHCY magi-2 首尾帧（并发提交）"),
    (XHCYMagi2Reference, "xhcy_magi2_ref_submit", "XHCY magi-2 多模态参考（并发提交）"),
    (XHCYVideoSuperResolution, "xhcy_video_enhance_submit", "XHCY 视频超分（并发提交）"),
    (XHCYSeedance2, "xhcy_seedance2_submit", "XHCY Seedance 2.6 / Flash（并发提交）"),
]

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}
for _cls, _node_id, _display in _SOURCES:
    NODE_CLASS_MAPPINGS[_node_id] = _make_submit_class(_cls, _node_id, _display)
    NODE_DISPLAY_NAME_MAPPINGS[_node_id] = _display


class XHCYVideoCollect:
    """Wait for video submit handles and restore slot order."""

    CATEGORY = "XHCY/Video"
    RETURN_TYPES = ("VIDEO",) * 8 + ("STRING", "STRING")
    RETURN_NAMES = tuple(f"video{i}" for i in range(1, 9)) + ("status", "saved_paths")
    FUNCTION = "collect"
    DESCRIPTION = (
        "XHCY AI · 视频并发收集（等提交句柄完成，按槽位顺序输出 8 个 VIDEO）。"
        "失败逐项显形并带 task_id；已提交到平台的任务取消不了、照常扣费。"
    )

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # 句柄是运行时对象，缓存键不可靠：每次 Queue 都真收集，
        # 避免吃到上一批的旧视频。收集本身不发新请求、不扣费，
        # 扣费只发生在提交节点真跑时（同参数同 seed 走缓存）。
        return float("nan")

    @classmethod
    def INPUT_TYPES(cls):
        return {"optional": {
            f"task{i}": (TASK_TYPE, {"tooltip": f"视频并发提交句柄 #{i}。"})
            for i in range(1, 9)
        }}

    def collect(self, **kwargs):
        slots = [(i, kwargs.get(f"task{i}")) for i in range(1, 9)]
        slots = [(i, h) for i, h in slots if h]
        if not slots:
            raise XHCYError("请至少连接一个视频并发提交句柄（task1）")
        videos: dict[int, object] = {}
        paths: dict[int, str] = {}
        task_ids: dict[int, str] = {}
        failures = []
        for index, handle in slots:
            with _LOCK:
                future = _TASKS.pop(handle, None)
            if future is None:
                failures.append(f"task{index}：句柄不存在或已被收集过")
                continue
            try:
                result = future.result()
            except Exception as exc:  # 原样显形，不吞失败
                failures.append(f"task{index}：{exc}")
                continue
            videos[index] = result[0]
            paths[index] = result[2]
            task_ids[index] = result[3]
        if failures:
            done = "\n".join(
                f"task{i}（平台任务 {task_ids[i]}）：{paths[i]}" for i in sorted(paths)
            )
            raise XHCYError(
                "视频并发收集有失败项：\n" + "\n".join(failures)
                + (f"\n已成功的视频文件：\n{done}" if done else "")
                + "\n已提交到平台的任务取消不了、照常扣费，"
                  "成片可在站点任务列表按 task_id 找。"
            )
        ordered_paths = [paths[i] for i, _ in slots]
        status = (
            "XHCY 视频并发收集成功\n"
            f"任务数：{len(slots)}\n"
            + "\n".join(
                f"task{i}（平台任务 {task_ids[i]}）：{paths[i]}" for i, _ in slots
            )
        )
        outputs = tuple(videos.get(i) for i in range(1, 9))
        return outputs + (status, "\n".join(ordered_paths))


NODE_CLASS_MAPPINGS["xhcy_video_collect"] = XHCYVideoCollect
NODE_DISPLAY_NAME_MAPPINGS["xhcy_video_collect"] = "XHCY 并发收集（视频）"
