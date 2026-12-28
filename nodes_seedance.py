"""XHCY AI video node — Seedance 2.6 / 2.6 Flash。

一个节点覆盖四种用法，靠「接了什么素材」自动判断：

    什么都不接                         → 纯文生视频
    只接 first_frame                   → 以这张图开头的图生视频
    接 first_frame + last_frame        → 首尾帧过渡
    接 image* / video* / audio*        → 多模态参考（可只接音频）

首尾帧与参考素材**互斥**，同时接会直接报中文错误。

规格（分辨率 / 时长 / 比例 / 素材上限）取自 xhcy_seedance_specs.py，
数据源是站点 /api/video/models。旧 Seedance 2.0 的模型 ID 保留在
下拉末尾兼容旧工作流，运行时会在提交前停下说明已下线。
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_seedance_specs import CURRENT_MODELS as _CURRENT_MODELS
    from .xhcy_seedance_specs import DEFAULT_DURATION as _DEFAULT_DURATION
    from .xhcy_seedance_specs import DEFAULT_MODEL as _DEFAULT_MODEL
    from .xhcy_seedance_specs import DEFAULT_RATIO as _DEFAULT_RATIO
    from .xhcy_seedance_specs import DEFAULT_RESOLUTION as _DEFAULT_RESOLUTION
    from .xhcy_seedance_specs import DURATION_LIMITS as _DURATION_LIMITS
    from .xhcy_seedance_specs import LEGACY_MODELS as _LEGACY_MODELS
    from .xhcy_seedance_specs import MAX_REF_AUDIOS
    from .xhcy_seedance_specs import MAX_REF_IMAGES
    from .xhcy_seedance_specs import MAX_REF_VIDEOS
    from .xhcy_seedance_specs import MEDIA_LIMITS as _MEDIA_LIMITS
    from .xhcy_seedance_specs import MODELS as _MODELS
    from .xhcy_seedance_specs import PROMPT_MAX_CHARS as _PROMPT_MAX_CHARS
    from .xhcy_seedance_specs import RATIO_LIMITS as _RATIO_LIMITS
    from .xhcy_seedance_specs import REFERENCE_MEDIA_MAX_SECONDS as _REF_MAX_SECONDS
    from .xhcy_seedance_specs import REFERENCE_MEDIA_MIN_SECONDS as _REF_MIN_SECONDS
    from .xhcy_seedance_specs import REFERENCE_MEDIA_TOTAL_SECONDS as _REF_TOTAL_SECONDS
    from .xhcy_seedance_specs import RESOLUTION_LIMITS as _RESOLUTION_LIMITS
    from .xhcy_v3 import as_v3_node
    from .xhcy_video_base import (
        XHCYVideoBase,
        audio_input_to_uri,
        check_reference_audio_durations,
        check_reference_video_total,
        first_image_uri,
        image_batch_uris,
        video_input_to_uri,
    )
except ImportError:  # 允许单文件直接运行调试
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_seedance_specs import CURRENT_MODELS as _CURRENT_MODELS  # type: ignore
    from xhcy_seedance_specs import DEFAULT_DURATION as _DEFAULT_DURATION  # type: ignore
    from xhcy_seedance_specs import DEFAULT_MODEL as _DEFAULT_MODEL  # type: ignore
    from xhcy_seedance_specs import DEFAULT_RATIO as _DEFAULT_RATIO  # type: ignore
    from xhcy_seedance_specs import DEFAULT_RESOLUTION as _DEFAULT_RESOLUTION  # type: ignore
    from xhcy_seedance_specs import DURATION_LIMITS as _DURATION_LIMITS  # type: ignore
    from xhcy_seedance_specs import LEGACY_MODELS as _LEGACY_MODELS  # type: ignore
    from xhcy_seedance_specs import MAX_REF_AUDIOS  # type: ignore
    from xhcy_seedance_specs import MAX_REF_IMAGES  # type: ignore
    from xhcy_seedance_specs import MAX_REF_VIDEOS  # type: ignore
    from xhcy_seedance_specs import MEDIA_LIMITS as _MEDIA_LIMITS  # type: ignore
    from xhcy_seedance_specs import MODELS as _MODELS  # type: ignore
    from xhcy_seedance_specs import PROMPT_MAX_CHARS as _PROMPT_MAX_CHARS  # type: ignore
    from xhcy_seedance_specs import RATIO_LIMITS as _RATIO_LIMITS  # type: ignore
    from xhcy_seedance_specs import REFERENCE_MEDIA_MAX_SECONDS as _REF_MAX_SECONDS  # type: ignore
    from xhcy_seedance_specs import REFERENCE_MEDIA_MIN_SECONDS as _REF_MIN_SECONDS  # type: ignore
    from xhcy_seedance_specs import REFERENCE_MEDIA_TOTAL_SECONDS as _REF_TOTAL_SECONDS  # type: ignore
    from xhcy_seedance_specs import RESOLUTION_LIMITS as _RESOLUTION_LIMITS  # type: ignore
    from xhcy_v3 import as_v3_node  # type: ignore
    from xhcy_video_base import (  # type: ignore
        XHCYVideoBase,
        audio_input_to_uri,
        check_reference_audio_durations,
        check_reference_video_total,
        first_image_uri,
        image_batch_uris,
        video_input_to_uri,
    )


class XHCYSeedance2(XHCYVideoBase):
    """Seedance 2.6 / 2.6 Flash；节点 ID 沿用旧名兼容旧工作流。

    2026-12-28 按 GET /api/video/models 对账：
    - doubao-seedance-2.6：720P / 1080P / 4K，参考图 30、视频 10、音频 10；
    - doubao-seedance-2.6-flash：480P / 720P / 1080P，参考图 10、视频 5、音频 5；
    - 两者都是 4–30 秒或智能时长，adaptive + 6 种比例，
      text / first_last_frame / reference 三种模式。
    旧 2.0 三个变体保留 ID，提交前停下说明已下线。
    """

    VARIANT_MODELS = list(_MODELS)
    CURRENT_MODELS = list(_CURRENT_MODELS)
    LEGACY_MODELS = list(_LEGACY_MODELS)
    RESOLUTION_LIMITS = _RESOLUTION_LIMITS
    RATIO_LIMITS = _RATIO_LIMITS
    DURATION_LIMITS = _DURATION_LIMITS
    MEDIA_LIMITS = _MEDIA_LIMITS
    PROMPT_MAX_CHARS = _PROMPT_MAX_CHARS
    STRICT_DURATION = True
    DURATION_WIDGET_MAX = 30
    DURATION_TOOLTIP = (
        "时长（秒），2.6 / 2.6 Flash 支持 4–30 秒。超出范围会直接报错，"
        "不会静默改时长；打开 smart_duration 时由服务端决定长度。"
    )

    DEFAULT_MODEL = _DEFAULT_MODEL
    DEFAULT_RESOLUTION = _DEFAULT_RESOLUTION
    DEFAULT_DURATION = _DEFAULT_DURATION
    DEFAULT_RATIO = _DEFAULT_RATIO

    # Seedance 用 720P / 4K，和 H3 的 768P / 2K 不是一套写法
    RESOLUTIONS = ["480P", "720P", "1080P", "4K"]

    PROMPT_TOOLTIP = (
        "描述你要生成的视频。接了多张参考图时，按顺序用「Image 1」「Image 2」引用它们。"
        "首尾帧模式请描述「从什么画面过渡到什么画面」。留空会直接报错，不会发出请求。"
    )
    NODE_ID = "xhcy_seedance2"
    OUTPUT_PREFIX = "xhcy_seedance2"
    CATEGORY = "XHCY/Video"
    DESCRIPTION = (
        "XHCY AI · Seedance 2.6 / 2.6 Flash（文生 / 首尾帧 / 多模态参考）。"
        "2.6 支持 720P/1080P/4K 与 30 图+10 视频+10 音频；"
        "Flash 支持 480P/720P/1080P 与 10 图+5 视频+5 音频。"
        "旧 2.0 模型 ID 保留兼容旧工作流，运行会说明已下线。"
    )

    def guard_request(self, model) -> None:
        if model in self.LEGACY_MODELS:
            raise XHCYError(
                f"模型「{model}」已下线，不在站点当前公开清单中，本次不会提交。"
                "请把 model 换成 doubao-seedance-2.6 或 doubao-seedance-2.6-flash。"
            )

    # ------------------------------------------------------------------ #

    @classmethod
    def INPUT_TYPES(cls):
        # 必须走 super()：用基类名调用会把 cls 绑死成基类，
        # 子类的规格表（720P / 4K）就被绕过了。
        types = super().INPUT_TYPES()

        types["required"]["model"][1]["tooltip"] = (
            "doubao-seedance-2.6（720P/1080P/4K，30 图+10 视频+10 音频）或 "
            "doubao-seedance-2.6-flash（480P/720P/1080P，10 图+5 视频+5 音频）。"
            "末尾的 2.0 旧 ID 只兼容旧工作流，已下线不能提交。"
        )
        types["required"]["generate_audio"] = (
            "BOOLEAN",
            {
                "default": False,
                "tooltip": "打开后请求原生同步音频（人声/环境音/音效）。"
                "规格接口未单独登记此字段，效果以站点实际返回为准。",
            },
        )
        types["required"]["watermark"] = (
            "BOOLEAN",
            {
                "default": False,
                "tooltip": "打开后请求平台水印。一般保持关闭；"
                "规格接口未单独登记此字段，效果以站点实际返回为准。",
            },
        )
        types["required"]["web_search"] = (
            "BOOLEAN",
            {
                "default": False,
                "tooltip": "打开后允许模型联网检索现实资料再生成（适合真实地点/时事元素）。"
                "规格接口未单独登记此字段，效果以站点实际返回为准。",
            },
        )
        # 新增控件放在 required 末尾，旧工作流的 widget 顺序不变。
        types["required"]["smart_duration"] = (
            "BOOLEAN",
            {
                "default": False,
                "tooltip": "智能时长：打开时 duration 控件不发送（提交 -1），"
                "由服务端决定长度；关闭时按 duration 的 4–30 秒提交。",
            },
        )
        return types

    @classmethod
    def material_inputs(cls):
        inputs: dict = {
            "first_frame": (
                "IMAGE",
                {"tooltip": "起始画面，恰好 1 张。只接这一张 = 以它为开头的图生视频。"},
            ),
            "last_frame": (
                "IMAGE",
                {
                    "tooltip": "结束画面，恰好 1 张。与 first_frame 一起接 = 首尾帧过渡。"
                    "⚠️ 它与参考素材（image*/video*/audio*）不能同时使用。"
                },
            ),
        }
        for i in range(1, MAX_REF_IMAGES + 1):
            inputs[f"image{i}"] = (
                "IMAGE",
                {
                    "tooltip": f"参考图 #{i}。2.6 最多 30 张，Flash 最多 10 张；"
                    f"提示词里用「Image {i}」引用它。"
                    "⚠️ 参考素材与首尾帧不能同时使用。"
                },
            )
        for i in range(1, MAX_REF_VIDEOS + 1):
            inputs[f"video{i}"] = (
                "VIDEO",
                {
                    "tooltip": f"参考视频 #{i}。2.6 最多 10 段，Flash 最多 5 段；"
                    "单段 2–30 秒、合计不超过 30 秒。"
                },
            )
        for i in range(1, MAX_REF_AUDIOS + 1):
            inputs[f"audio{i}"] = (
                "AUDIO",
                {
                    "tooltip": f"参考音频 #{i}。2.6 最多 10 段，Flash 最多 5 段；"
                    "单段 2–30 秒、合计不超过 30 秒。可以只接音频。"
                },
            )
        return inputs

    # ------------------------------------------------------------------ #

    @classmethod
    def build_content(cls, prompt: str, kwargs: dict) -> list:
        content: list = [{"type": "text", "text": prompt}]

        first = kwargs.get("first_frame")
        last = kwargs.get("last_frame")

        ref_images = [kwargs.get(f"image{i}") for i in range(1, MAX_REF_IMAGES + 1)]
        ref_videos = [kwargs.get(f"video{i}") for i in range(1, MAX_REF_VIDEOS + 1)]
        ref_audios = [kwargs.get(f"audio{i}") for i in range(1, MAX_REF_AUDIOS + 1)]

        has_frame = first is not None or last is not None
        has_ref = (
            any(x is not None for x in ref_images)
            or any(x is not None for x in ref_videos)
            or any(x is not None for x in ref_audios)
        )

        # --- 互斥与前置校验（都在提交前拦下，不花钱）------------------- #
        if has_frame and has_ref:
            raise XHCYError(
                "首尾帧（first_frame / last_frame）和参考素材（image* / video* / audio*）"
                "不能同时使用。\n请二选一："
                "① 想控制开头结尾 → 只接 first_frame（可加 last_frame）；"
                "② 想给参考图/视频/音频 → 断开 first_frame / last_frame。"
            )

        if last is not None and first is None:
            raise XHCYError(
                "只接 last_frame（尾帧）没有意义——首尾帧模式必须先给 first_frame。\n"
                "请补上 first_frame，或把 last_frame 断开。"
            )

        # 2.6 支持 prompt + 仅音频，不再要求音频必须配视觉素材。
        check_reference_video_total(
            [video for video in ref_videos if video is not None],
            max_total_seconds=_REF_TOTAL_SECONDS,
        )
        check_reference_audio_durations(
            [audio for audio in ref_audios if audio is not None],
            min_seconds=_REF_MIN_SECONDS,
            max_seconds=_REF_MAX_SECONDS,
            max_total_seconds=_REF_TOTAL_SECONDS,
        )

        # --- 首帧 / 尾帧 --------------------------------------------- #
        for value, role, label in (
            (first, "first_frame", "first_frame"),
            (last, "last_frame", "last_frame"),
        ):
            if value is None:
                continue
            content.append(
                {
                    "type": "image_url",
                    "role": role,
                    "image_url": {"url": first_image_uri(value, label)},
                }
            )

        # --- 参考图 --------------------------------------------------- #
        for index, batch in enumerate(ref_images, start=1):
            if batch is None:
                continue
            for uri in image_batch_uris(batch, f"image{index}"):
                content.append(
                    {
                        "type": "image_url",
                        "role": "reference_image",
                        "image_url": {"url": uri},
                    }
                )

        # --- 参考视频 ------------------------------------------------- #
        for video in ref_videos:
            if video is None:
                continue
            content.append(
                {
                    "type": "video_url",
                    "role": "reference_video",
                    "video_url": {
                        "url": video_input_to_uri(
                            video,
                            min_seconds=_REF_MIN_SECONDS,
                            max_seconds=_REF_MAX_SECONDS,
                        )
                    },
                }
            )

        # --- 参考音频 ------------------------------------------------- #
        for audio in ref_audios:
            if audio is None:
                continue
            content.append(
                {
                    "type": "audio_url",
                    "role": "reference_audio",
                    "audio_url": {"url": audio_input_to_uri(audio)},
                }
            )

        return content

    @classmethod
    def build_payload_extra(cls, kwargs: dict) -> dict:
        extra: dict = {}

        if kwargs.get("generate_audio"):
            extra["generate_audio"] = True
        if kwargs.get("watermark"):
            extra["watermark"] = True
        if kwargs.get("web_search"):
            # 上游只支持 web_search 这一种工具，且是数组形式
            extra["tools"] = [{"type": "web_search"}]

        return extra

    @classmethod
    def adjust_payload(cls, payload: dict, kwargs: dict) -> dict:
        if kwargs.get("smart_duration"):
            payload["duration"] = -1  # 智能时长，duration 控件值不发送
        return payload


NODE_CLASS_MAPPINGS = {
    "xhcy_seedance2": as_v3_node(
        XHCYSeedance2, "xhcy_seedance2", "XHCY Seedance 2.6 / Flash"
    ),
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_seedance2": "XHCY Seedance 2.6 / Flash",
}
