"""XHCY AI video nodes — magi-2.

规格来源：GET https://ai.xhcyai.org/api/video/models（2026-12-15 核对）：
仅 1080P，4–30 秒，6 种比例；模式 text / first_last_frame / reference；
参考上限 图 10 / 视频 5 / 音频 5。
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_video_base import (
        XHCYVideoBase,
        audio_input_to_uri,
        check_reference_video_total,
        image_tensor_to_uri,
        video_input_to_uri,
    )
except ImportError:  # 允许单文件直接运行调试
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_video_base import (  # type: ignore
        XHCYVideoBase,
        audio_input_to_uri,
        check_reference_video_total,
        image_tensor_to_uri,
        video_input_to_uri,
    )


class _Magi2Base(XHCYVideoBase):
    VARIANT_MODELS = ["magi-2"]
    # 站点 prompt_max = 15000（/api/video/models，2026-12-16 对账）。
    # 基类默认 7000 是 H3 / Seedance 的上限，magi-2 必须单独声明，
    # 否则 7000 字以上的合法提示词会被本地误拦。
    PROMPT_MAX_CHARS = 15000
    PROMPT_TOOLTIP = "视频描述（提示词），上限 15000 字。留空会直接报错，不会发出请求。"
    RESOLUTION_LIMITS = {"magi-2": ["1080P"]}
    RATIO_LIMITS = {"magi-2": ["21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]}
    DURATION_LIMITS = {"magi-2": (4, 30)}
    MEDIA_LIMITS = {
        "magi-2": {
            "reference_images": 10,
            "reference_videos": 5,
            "reference_audios": 5,
        }
    }
    DEFAULT_MODEL = "magi-2"
    DEFAULT_RESOLUTION = "1080P"
    DEFAULT_DURATION = 5
    DEFAULT_RATIO = "16:9"
    CATEGORY = "XHCY/Video"


class XHCYMagi2(_Magi2Base):
    """magi-2 — text-to-video."""

    NODE_ID = "xhcy_magi2"
    OUTPUT_PREFIX = "xhcy_magi2"
    DESCRIPTION = "XHCY AI · magi-2 文生视频（1080P，4–30 秒）"


class XHCYMagi2Frames(_Magi2Base):
    """magi-2 — first/last frame to video."""

    NODE_ID = "xhcy_magi2_frames"
    OUTPUT_PREFIX = "xhcy_magi2_frames"
    DESCRIPTION = "XHCY AI · magi-2 首尾帧生视频（接 first_frame / last_frame）"
    PROMPT_TOOLTIP = "描述画面怎么动起来，上限 15000 字。留空会直接报错，不会发出请求。"

    @classmethod
    def material_inputs(cls):
        return {
            "first_frame": ("IMAGE", {"tooltip": "起始画面。"}),
            "last_frame": ("IMAGE", {"tooltip": "结束画面。"}),
        }

    @classmethod
    def build_content(cls, prompt: str, kwargs: dict) -> list:
        content = [{"type": "text", "text": prompt}]
        for input_name, role in (("first_frame", "first_frame"), ("last_frame", "last_frame")):
            batch = kwargs.get(input_name)
            if batch is None:
                continue
            if not hasattr(batch, "ndim"):
                raise XHCYError(f"{input_name} 必须是 ComfyUI 的 IMAGE 输入")
            frame = batch[0] if batch.ndim == 4 else batch
            content.append({
                "type": "image_url", "role": role,
                "image_url": {"url": image_tensor_to_uri(frame)},
            })
        if len(content) == 1:
            raise XHCYError("请至少连接 first_frame 或 last_frame 中的一张图")
        return content


class XHCYMagi2Reference(_Magi2Base):
    """magi-2 — image / video / audio reference to video."""

    NODE_ID = "xhcy_magi2_ref"
    OUTPUT_PREFIX = "xhcy_magi2_ref"
    DESCRIPTION = "XHCY AI · magi-2 多模态参考生视频（图≤10 / 视频≤5 / 音频≤5）"

    @classmethod
    def material_inputs(cls):
        inputs = {}
        for i in range(1, 11):
            inputs[f"image{i}"] = ("IMAGE", {"tooltip": f"参考图 #{i}（最多 10 张）。"})
        for i in range(1, 6):
            inputs[f"video{i}"] = ("VIDEO", {"tooltip": f"参考视频 #{i}（最多 5 段）。"})
        for i in range(1, 6):
            inputs[f"audio{i}"] = ("AUDIO", {"tooltip": f"参考音频 #{i}（最多 5 段）。"})
        return inputs

    @classmethod
    def build_content(cls, prompt: str, kwargs: dict) -> list:
        content: list = [{"type": "text", "text": prompt}]
        videos = [kwargs.get(f"video{i}") for i in range(1, 6)]
        check_reference_video_total(videos)
        for i in range(1, 11):
            batch = kwargs.get(f"image{i}")
            if batch is None:
                continue
            if not hasattr(batch, "ndim"):
                raise XHCYError(f"image{i} 必须是 ComfyUI 的 IMAGE 输入")
            items = batch if batch.ndim == 4 else batch.unsqueeze(0)
            for item in items:
                content.append({
                    "type": "image_url", "role": "reference_image",
                    "image_url": {"url": image_tensor_to_uri(item)},
                })
        for video in videos:
            if video is None:
                continue
            content.append({
                "type": "video_url", "role": "reference_video",
                "video_url": {"url": video_input_to_uri(video)},
            })
        for i in range(1, 6):
            audio = kwargs.get(f"audio{i}")
            if audio is None:
                continue
            content.append({
                "type": "audio_url", "role": "reference_audio",
                "audio_url": {"url": audio_input_to_uri(audio)},
            })
        return content


NODE_CLASS_MAPPINGS = {
    "xhcy_magi2": XHCYMagi2,
    "xhcy_magi2_frames": XHCYMagi2Frames,
    "xhcy_magi2_ref": XHCYMagi2Reference,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_magi2": "XHCY magi-2（文生视频）",
    "xhcy_magi2_frames": "XHCY magi-2（首尾帧 / 图生视频）",
    "xhcy_magi2_ref": "XHCY magi-2（多模态参考）",
}
