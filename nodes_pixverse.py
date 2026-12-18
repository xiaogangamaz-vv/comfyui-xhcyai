"""XHCY AI video nodes — PixVerse 11 个模型。

规格来源：GET https://ai.xhcyai.org/api/video/models（2026-12-18 核对，
含每个模型的 contract）。11 个模型各一个节点：

    pixverse-video               文生/图生/首尾帧/融合/延长/扩图
    pixverse-image-avatar        肖像动画（图 + 音频或 TTS）
    pixverse-lipsync             对口型（视频源 + 音频或 TTS）
    pixverse-motion-control      运动控制（参考视频驱动目标图）
    pixverse-multi-transition    多关键帧转场
    pixverse-real-estate-agent   物业营销视频
    pixverse-sound-effect        视频音效
    pixverse-subject-swap        主体替换
    pixverse-vibemv-agent        音乐视频 MV
    pixverse-video-restyle       视频风格重绘
    pixverse-video-upscale       视频超分至 4K

素材口径（站点校验，提交前在本机先拦，报错不静默丢弃）：
图片可直接接 IMAGE（data URI 内嵌）；视频/音频素材站点只接受公网
http/https 地址或 source_task_id（平台已有任务号），data URI 会被拒，
所以视频源用 source_task_id / source_video_url 两个文本框二选一，
音频用 audio_url 文本框填公网地址。

seed 仍是本地缓存开关（不发接口）；contract 里有平台 seed 的模型
另有 platform_seed（-1 = 不传）。
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_video_base import (
        XHCYVideoBase,
        check_public_media_url,
        first_image_uri,
        image_batch_uris,
    )
except ImportError:  # 允许单文件直接运行调试
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_video_base import (  # type: ignore
        XHCYVideoBase,
        check_public_media_url,
        first_image_uri,
        image_batch_uris,
    )


def _text_input(tooltip: str, multiline: bool = False):
    return ("STRING", {"default": "", "multiline": multiline, "tooltip": tooltip})


def _bool_input(default: bool, tooltip: str):
    return ("BOOLEAN", {"default": default, "tooltip": tooltip})


def _int_input(default: int, low: int, high: int, tooltip: str):
    return ("INT", {"default": default, "min": low, "max": high, "tooltip": tooltip})


def _enum_input(values: list, default: str, tooltip: str):
    return (list(values), {"default": default, "tooltip": tooltip})


_SOURCE_TASK = _text_input(
    "方式一（推荐）：平台已有视频的任务号（其它 XHCY 视频节点的 task_id 输出）。"
    "与 source_video_url 二选一。"
)
_SOURCE_URL = _text_input(
    "方式二：公网可匿名访问的视频地址（http/https）。"
    "站点不接受 data URI / 本地文件。与 source_task_id 二选一。"
)
_AUDIO_URL = _text_input("公网可匿名访问的音频地址（http/https）。站点不接受 data URI。")
_TTS_SPEAKER = _text_input(
    "TTS 音色 ID（与 audio_url 二选一）。音色列表见站点接口 "
    "GET /v1/video/pixverse/tts-speakers，填了就必须同时填 tts_content。"
)


class _PixVerseBase(XHCYVideoBase):
    CATEGORY = "XHCY/Video"
    STRICT_DURATION = True
    DURATION_TOOLTIP = "时长（秒）。超出该模型范围会直接报错，不会提交。"
    # 多数 PixVerse 模型拒收 ratio / prompt，逐节点声明；默认不发 ratio。
    SEND_RATIO = False
    PROMPT_REQUIRED = False
    EXTRA_INPUTS: dict = {}

    @classmethod
    def INPUT_TYPES(cls):
        types = super().INPUT_TYPES()
        types["required"].update(cls.EXTRA_INPUTS)
        if not cls.SEND_RATIO:
            # 该模型拒收 ratio：不展示控件，generate 收到默认值也不发送。
            types["required"].pop("ratio", None)
        return types

    def generate(self, prompt, model, api_key, resolution, duration,
                 ratio="16:9", max_poll_attempts=120, poll_interval=5,
                 base_url="https://ai.xhcyai.org", **kwargs):
        return super().generate(
            prompt, model, api_key, resolution, duration, ratio,
            max_poll_attempts, poll_interval, base_url, **kwargs,
        )

    # -- 通用校验/组装 -------------------------------------------------- #

    @staticmethod
    def _reject_prompt(prompt: str, model: str) -> None:
        if prompt:
            raise XHCYError(
                f"{model} 不接受提示词（prompt），请把 prompt 清空再提交。"
                "本次不会提交，也不会替你丢掉这段文字。"
            )

    @staticmethod
    def _source_content(kwargs: dict) -> tuple[list, dict]:
        """视频源二选一：返回 (content 项, payload 额外字段)。"""
        task_id = (kwargs.get("source_task_id") or "").strip()
        video_url = (kwargs.get("source_video_url") or "").strip()
        if bool(task_id) == bool(video_url):
            raise XHCYError(
                "视频源必须二选一：填 source_task_id（平台任务号）"
                "或 source_video_url（公网视频地址），不能都填也不能都不填。"
            )
        if task_id:
            return [], {"source_task_id": task_id}
        url = check_public_media_url(video_url, "source_video_url")
        return [{"type": "video_url", "video_url": {"url": url}}], {}

    @staticmethod
    def _audio_or_tts(kwargs: dict, min_chars: int, max_chars: int | None) -> tuple[list, dict]:
        audio_url = (kwargs.get("audio_url") or "").strip()
        speaker = (kwargs.get("tts_speaker_id") or "").strip()
        tts_text = (kwargs.get("tts_content") or "").strip()
        has_tts = bool(speaker or tts_text)
        if bool(audio_url) == has_tts:
            raise XHCYError(
                "音频必须二选一：填 audio_url（公网音频地址），"
                "或同时填 tts_speaker_id + tts_content。不能都填也不能都不填。"
            )
        if audio_url:
            url = check_public_media_url(audio_url, "audio_url")
            return [{"type": "audio_url", "audio_url": {"url": url}}], {}
        if not speaker or not tts_text:
            raise XHCYError("用 TTS 时 tts_speaker_id 和 tts_content 必须同时填。")
        if len(tts_text) < min_chars or (max_chars and len(tts_text) > max_chars):
            limit = f"{min_chars}～{max_chars}" if max_chars else f"至少 {min_chars}"
            raise XHCYError(f"tts_content 需要 {limit} 字，你填了 {len(tts_text)} 字。")
        return [], {
            "lip_sync_tts_speaker_id": speaker,
            "lip_sync_tts_content": tts_text,
        }

    @classmethod
    def adjust_payload(cls, payload: dict, kwargs: dict) -> dict:
        if not payload.get("content"):
            payload.pop("content", None)
        return payload


def _spec(model, resolutions, duration, prompt_max, default_resolution=None,
          default_duration=5, ratios=None, default_ratio="16:9"):
    """生成单模型节点的规格类属性。"""
    attrs = {
        "VARIANT_MODELS": [model],
        "DEFAULT_MODEL": model,
        "RESOLUTION_LIMITS": {model: list(resolutions)},
        "DURATION_LIMITS": {model: tuple(duration)},
        "PROMPT_MAX_CHARS": prompt_max,
        "DEFAULT_RESOLUTION": default_resolution or resolutions[0],
        "DEFAULT_DURATION": default_duration,
        "DEFAULT_RATIO": default_ratio,
    }
    if ratios:
        attrs["RATIO_LIMITS"] = {model: list(ratios)}
    return attrs


# ---------------------------------------------------------------------- #
# pixverse-video（主模型，六种模式）
# ---------------------------------------------------------------------- #

_VIDEO_VERSIONS = ["v6-max", "c1", "v6", "v5.6", "v5.5", "v5", "v5-fast",
                   "v4.5", "v4", "v3.5"]
_VIDEO_MODES = ["text", "img", "transition", "fusion", "extend", "expand"]
_VIDEO_RATIOS = ["16:9", "9:16", "4:3", "3:4", "1:1", "2:3", "3:2", "21:9", "auto"]
_EXPAND_RATIOS = ["16:9", "9:16", "21:9", "4:3", "3:4", "1:1"]
_VERSIONS_BY_MODE = {
    "transition": ["c1", "v6", "v5.6", "v5"],
    "fusion": ["v4.5", "v5", "v5.5", "v5.6", "v6", "c1"],
    "extend": ["v6"],
}
_AUDIO_VERSIONS = ["v5.5", "v5.6", "v6", "c1"]


class XHCYPixVerseVideo(_PixVerseBase):
    """pixverse-video — text/img/transition/fusion/extend/expand."""

    NODE_ID = "xhcy_pixverse_video"
    OUTPUT_PREFIX = "xhcy_pixverse_video"
    DESCRIPTION = (
        "XHCY AI · PixVerse Video（文生/图生/首尾帧/融合/延长/扩图，"
        "360P–1080P，1–15 秒，版本 v3.5–v6-max/c1）"
    )
    SEND_RATIO = True
    PROMPT_REQUIRED = False
    PROMPT_TOOLTIP = (
        "视频描述，上限 5000 字（img 模式 2048 字）。"
        "expand（扩图）模式不接受提示词，填了会报错。"
    )
    EXTRA_INPUTS = {
        "mode": _enum_input(
            _VIDEO_MODES, "text",
            "text 文生 / img 图生（接 first_frame）/ transition 首尾帧 / "
            "fusion 多参考融合（image1..10、video_url1..2）/ "
            "extend 延长 / expand 扩图（后两者填视频源）。",
        ),
        "model_version": _enum_input(
            _VIDEO_VERSIONS, "v6",
            "模型版本。transition 只支持 c1/v6/v5.6/v5，fusion 只支持 "
            "v4.5/v5/v5.5/v5.6/v6/c1，extend 只支持 v6；旧版本时长只接受固定档。",
        ),
        "generate_audio": _bool_input(
            False, "生成原生音频。仅 v5.5/v5.6/v6/c1 且 text/img/transition/fusion 模式。"),
        "generate_multi_clip": _bool_input(
            False, "多片段生成。仅 v5.5/v6 且 text/img 模式，不能与 template_id 同用。"),
        "template_id": _int_input(0, 0, 2147483647, "模板 ID，0 = 不传。仅 img 模式。"),
        "platform_seed": _int_input(
            -1, -1, 2147483647, "平台 seed，-1 = 不传。expand 模式不接受 seed。"),
        "source_task_id": _text_input("extend/expand 的视频源方式一：平台任务号。"),
        "source_video_url": _text_input("extend/expand 的视频源方式二：公网视频地址。"),
        "reference_video_url1": _text_input("fusion 参考视频 #1 公网地址（最多 2 段）。"),
        "reference_video_url2": _text_input("fusion 参考视频 #2 公网地址（最多 2 段）。"),
    }
    for _k, _v in _spec(
        "pixverse-video", ["360P", "540P", "720P", "1080P"], (1, 15), 5000,
        default_resolution="720P", ratios=_VIDEO_RATIOS,
    ).items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        inputs = {
            "first_frame": ("IMAGE", {"tooltip": "img 模式的起始图 / transition 首帧。"}),
            "last_frame": ("IMAGE", {"tooltip": "transition 尾帧（必须与首帧一起接）。"}),
        }
        for i in range(1, 11):
            inputs[f"image{i}"] = ("IMAGE", {"tooltip": f"fusion 参考图 #{i}（最多 10 张）。"})
        return inputs

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        mode = kwargs.get("mode") or "text"
        version = kwargs.get("model_version") or "v6"
        if mode == "expand":
            self._reject_prompt(prompt, "pixverse-video expand 模式")
            if ratio not in _EXPAND_RATIOS:
                raise XHCYError(
                    f"expand 模式比例只支持 {'、'.join(_EXPAND_RATIOS)}，你选了 {ratio}。")
            if resolution not in ("720P", "1080P"):
                raise XHCYError(f"expand 模式只支持 720P/1080P，你选了 {resolution}。")
            if int(kwargs.get("platform_seed", -1)) >= 0:
                raise XHCYError("expand 模式不接受 platform_seed，请填 -1。")
        elif not prompt:
            raise XHCYError(f"{mode} 模式必须填提示词（prompt）。")
        if mode == "img" and len(prompt) > 2048:
            raise XHCYError(f"img 模式提示词上限 2048 字，你填了 {len(prompt)} 字。")
        allowed_versions = _VERSIONS_BY_MODE.get(mode)
        if allowed_versions and version not in allowed_versions:
            raise XHCYError(
                f"{mode} 模式只支持版本 {'/'.join(allowed_versions)}，你选了 {version}。")
        # 旧版本固定时长档
        if mode != "expand":
            if version in ("v5.5", "v5.6"):
                if seconds not in (5, 8, 10):
                    raise XHCYError(f"{version} 时长只接受 5/8/10 秒，你填了 {seconds} 秒。")
                if seconds == 10 and resolution == "1080P":
                    raise XHCYError(f"{version} 时长 10 秒不支持 1080P，请降分辨率或改时长。")
            elif version not in ("v6-max", "c1", "v6"):
                if seconds not in (5, 8):
                    raise XHCYError(f"{version} 时长只接受 5/8 秒，你填了 {seconds} 秒。")
                if version == "v4.5" and seconds == 8 and resolution == "1080P":
                    raise XHCYError("v4.5 时长 8 秒不支持 1080P，请降分辨率或改时长。")
        if mode in ("text", "fusion") and ratio == "auto" and mode == "text":
            raise XHCYError("text 模式比例不能选 auto，请选具体比例。")
        if kwargs.get("generate_audio"):
            if mode not in ("text", "img", "transition", "fusion"):
                raise XHCYError(f"generate_audio 不支持 {mode} 模式，请关掉。")
            if version not in _AUDIO_VERSIONS:
                raise XHCYError(
                    f"generate_audio 只支持 {'/'.join(_AUDIO_VERSIONS)}，你选了 {version}。")
        if kwargs.get("generate_multi_clip"):
            if mode not in ("text", "img"):
                raise XHCYError(f"generate_multi_clip 只支持 text/img 模式，你选了 {mode}。")
            if version not in ("v5.5", "v6"):
                raise XHCYError(f"generate_multi_clip 只支持 v5.5/v6，你选了 {version}。")
            if int(kwargs.get("template_id") or 0) > 0:
                raise XHCYError("generate_multi_clip 不能与 template_id 同时使用。")
        if int(kwargs.get("template_id") or 0) > 0:
            if mode != "img":
                raise XHCYError(f"template_id 只支持 img 模式，你选了 {mode}。")
            if version == "v6-max":
                raise XHCYError("template_id 不支持 v6-max，请换版本或把 template_id 填 0。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        mode = kwargs.get("mode") or "text"
        first = kwargs.get("first_frame")
        last = kwargs.get("last_frame")
        ref_images = [kwargs.get(f"image{i}") for i in range(1, 11)]
        ref_videos = [
            (kwargs.get(f"reference_video_url{i}") or "").strip() for i in (1, 2)
        ]
        has_ref = any(x is not None for x in ref_images) or any(ref_videos)
        content: list = []
        if prompt:
            content.append({"type": "text", "text": prompt})

        if mode == "text":
            if first is not None or last is not None or has_ref:
                raise XHCYError("text 模式不接受图片/视频素材，请断开连线或换 mode。")
            cls._reject_source(kwargs, mode)
        elif mode == "img":
            cls._reject_source(kwargs, mode)
            if last is not None or has_ref:
                raise XHCYError("img 模式只接 first_frame，请断开 last_frame 与参考素材。")
            if first is None:
                raise XHCYError("img 模式必须连接 first_frame。")
            content.append({
                "type": "image_url", "role": "first_frame",
                "image_url": {"url": first_image_uri(first, "first_frame")},
            })
        elif mode == "transition":
            cls._reject_source(kwargs, mode)
            if has_ref:
                raise XHCYError("transition 模式不接受参考素材，请断开 image*/参考视频。")
            if first is None or last is None:
                raise XHCYError("transition 模式必须同时连接 first_frame 和 last_frame。")
            for batch, role in ((first, "first_frame"), (last, "last_frame")):
                content.append({
                    "type": "image_url", "role": role,
                    "image_url": {"url": first_image_uri(batch, role)},
                })
        elif mode == "fusion":
            cls._reject_source(kwargs, mode)
            if last is not None:
                raise XHCYError("fusion 模式不接受 last_frame，请改接 image1..10 参考图。")
            if first is not None:
                content.append({
                    "type": "image_url", "role": "reference_image",
                    "image_url": {"url": first_image_uri(first, "first_frame")},
                })
            count = 1 if first is not None else 0
            for i, batch in enumerate(ref_images, 1):
                for uri in image_batch_uris(batch, f"image{i}"):
                    count += 1
                    content.append({
                        "type": "image_url", "role": "reference_image",
                        "image_url": {"url": uri},
                    })
            if count > 10:
                raise XHCYError(f"fusion 模式最多 10 张参考图，你接了 {count} 张。")
            video_count = 0
            for i, url in enumerate(ref_videos, 1):
                if not url:
                    continue
                video_count += 1
                content.append({
                    "type": "video_url", "role": "reference_video",
                    "video_url": {"url": check_public_media_url(
                        url, f"reference_video_url{i}")},
                })
            if count == 0 and video_count == 0:
                raise XHCYError("fusion 模式至少接 1 张参考图或填 1 个参考视频地址。")
            if video_count and (kwargs.get("model_version") or "v6") != "v6":
                raise XHCYError("fusion 带参考视频时 model_version 必须是 v6。")
        elif mode in ("extend", "expand"):
            if first is not None or last is not None or has_ref:
                raise XHCYError(f"{mode} 模式只接受单个视频源，请断开图片/参考素材。")
            source_items, _ = cls._source_content(kwargs)
            content.extend(source_items)
        return content

    @staticmethod
    def _reject_source(kwargs, mode):
        if (kwargs.get("source_task_id") or "").strip() or (
            kwargs.get("source_video_url") or ""
        ).strip():
            raise XHCYError(
                f"{mode} 模式不接受视频源（source_task_id/source_video_url），"
                "请清空；只有 extend/expand 用视频源。")

    @classmethod
    def build_payload_extra(cls, kwargs):
        mode = kwargs.get("mode") or "text"
        extra = {"mode": mode, "model_version": kwargs.get("model_version") or "v6"}
        if kwargs.get("generate_audio"):
            extra["generate_audio"] = True
        if kwargs.get("generate_multi_clip"):
            extra["generate_multi_clip"] = True
        if int(kwargs.get("template_id") or 0) > 0:
            extra["template_id"] = int(kwargs["template_id"])
        if int(kwargs.get("platform_seed", -1)) >= 0:
            extra["seed"] = int(kwargs["platform_seed"])
        if mode in ("extend", "expand"):
            _, source_extra = cls._source_content(kwargs)
            extra.update(source_extra)
        return extra

    @classmethod
    def adjust_payload(cls, payload, kwargs):
        mode = kwargs.get("mode") or "text"
        if mode in ("img", "transition", "extend"):
            payload.pop("ratio", None)  # 这三种模式站点拒收 ratio
        return super().adjust_payload(payload, kwargs)


# ---------------------------------------------------------------------- #
# 编辑类（单视频源 / 单图）
# ---------------------------------------------------------------------- #

class XHCYPixVerseImageAvatar(_PixVerseBase):
    NODE_ID = "xhcy_pixverse_image_avatar"
    OUTPUT_PREFIX = "xhcy_pixverse_image_avatar"
    DESCRIPTION = "XHCY AI · PixVerse 肖像动画（1 张肖像图 + 音频或 TTS，360P–1080P，1–30 秒）"
    PROMPT_TOOLTIP = "可选的画面描述，上限 5000 字。可留空。"
    EXTRA_INPUTS = {
        "audio_url": _AUDIO_URL,
        "tts_speaker_id": _TTS_SPEAKER,
        "tts_content": _text_input("TTS 文案，30–200 字。与 tts_speaker_id 一起填。", True),
    }
    for _k, _v in _spec("pixverse-image-avatar",
                        ["360P", "540P", "720P", "1080P"], (1, 30), 5000,
                        default_resolution="720P").items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        return {"image": ("IMAGE", {"tooltip": "肖像图，恰好 1 张。"})}

    @classmethod
    def build_content(cls, prompt, kwargs):
        if kwargs.get("image") is None:
            raise XHCYError("请连接 1 张肖像图（image）。")
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        content.append({
            "type": "image_url",
            "image_url": {"url": first_image_uri(kwargs["image"], "image")},
        })
        audio_items, _ = cls._audio_or_tts(kwargs, 30, 200)
        content.extend(audio_items)
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        _, extra = cls._audio_or_tts(kwargs, 30, 200)
        return extra


class _SourceVideoNode(_PixVerseBase):
    """单视频源编辑模型的共同形态。"""

    EXTRA_INPUTS = {"source_task_id": _SOURCE_TASK, "source_video_url": _SOURCE_URL}

    @classmethod
    def build_payload_extra(cls, kwargs):
        _, extra = cls._source_content(kwargs)
        return extra


class XHCYPixVerseLipSync(_SourceVideoNode):
    NODE_ID = "xhcy_pixverse_lipsync"
    OUTPUT_PREFIX = "xhcy_pixverse_lipsync"
    DESCRIPTION = "XHCY AI · PixVerse 对口型（视频源 + 音频或 TTS，仅 720P，1–30 秒）"
    PROMPT_TOOLTIP = "该模型不接受提示词，请留空。"
    EXTRA_INPUTS = {
        "source_task_id": _SOURCE_TASK,
        "source_video_url": _SOURCE_URL,
        "audio_url": _AUDIO_URL,
        "tts_speaker_id": _TTS_SPEAKER,
        "tts_content": _text_input("TTS 文案，至少 30 字。与 tts_speaker_id 一起填。", True),
    }
    for _k, _v in _spec("pixverse-lipsync", ["720P"], (1, 30), 7000).items():
        locals()[_k] = _v

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        self._reject_prompt(prompt, model)

    @classmethod
    def build_content(cls, prompt, kwargs):
        items, _ = cls._source_content(kwargs)
        audio_items, _ = cls._audio_or_tts(kwargs, 30, None)
        return items + audio_items

    @classmethod
    def build_payload_extra(cls, kwargs):
        _, extra = cls._source_content(kwargs)
        _, tts_extra = cls._audio_or_tts(kwargs, 30, None)
        extra.update(tts_extra)
        return extra


class XHCYPixVerseMotionControl(_SourceVideoNode):
    NODE_ID = "xhcy_pixverse_motion_control"
    OUTPUT_PREFIX = "xhcy_pixverse_motion_control"
    DESCRIPTION = "XHCY AI · PixVerse 运动控制（参考视频驱动 1 张目标图，360P–720P，1–30 秒）"
    PROMPT_TOOLTIP = "该模型不接受提示词，请留空。"
    for _k, _v in _spec("pixverse-motion-control",
                        ["360P", "540P", "720P"], (1, 30), 7000,
                        default_resolution="720P").items():
        locals()[_k] = _v

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        self._reject_prompt(prompt, model)

    @classmethod
    def material_inputs(cls):
        return {"image": ("IMAGE", {"tooltip": "目标图，恰好 1 张。"})}

    @classmethod
    def build_content(cls, prompt, kwargs):
        if kwargs.get("image") is None:
            raise XHCYError("请连接 1 张目标图（image）。")
        items, _ = cls._source_content(kwargs)
        items.append({
            "type": "image_url",
            "image_url": {"url": first_image_uri(kwargs["image"], "image")},
        })
        return items


class XHCYPixVerseSoundEffect(_SourceVideoNode):
    NODE_ID = "xhcy_pixverse_sound_effect"
    OUTPUT_PREFIX = "xhcy_pixverse_sound_effect"
    DESCRIPTION = "XHCY AI · PixVerse 视频音效（视频源生成带音频视频，仅 720P，1–30 秒）"
    PROMPT_TOOLTIP = "想要的音效描述，上限 2048 字。留空则自动推断音效。"
    EXTRA_INPUTS = {
        "source_task_id": _SOURCE_TASK,
        "source_video_url": _SOURCE_URL,
        "original_sound_switch": _bool_input(
            False, "打开后保留并混入源视频原声。"),
    }
    for _k, _v in _spec("pixverse-sound-effect", ["720P"], (1, 30), 2048).items():
        locals()[_k] = _v

    @classmethod
    def build_content(cls, prompt, kwargs):
        items, _ = cls._source_content(kwargs)
        if prompt:
            items.append({"type": "text", "text": prompt})
        return items

    @classmethod
    def build_payload_extra(cls, kwargs):
        _, extra = cls._source_content(kwargs)
        extra["original_sound_switch"] = bool(kwargs.get("original_sound_switch"))
        return extra


class XHCYPixVerseSubjectSwap(_SourceVideoNode):
    NODE_ID = "xhcy_pixverse_subject_swap"
    OUTPUT_PREFIX = "xhcy_pixverse_subject_swap"
    DESCRIPTION = "XHCY AI · PixVerse 主体替换（视频源 + 1 张替换图，360P–720P，1–30 秒）"
    PROMPT_TOOLTIP = "该模型不接受提示词，请留空。"
    EXTRA_INPUTS = {
        "source_task_id": _SOURCE_TASK,
        "source_video_url": _SOURCE_URL,
        "keyframe_id": _int_input(
            -1, -1, 2147483647, "遮罩选择的关键帧 ID，-1 = 不传（自动检测主体）。"),
        "mask_id": _text_input(
            "遮罩 ID，留空自动检测。填了必须同时填 keyframe_id"
            "（来自站点 POST /v1/video/pixverse/mask-selection）。"),
    }
    for _k, _v in _spec("pixverse-subject-swap",
                        ["360P", "540P", "720P"], (1, 30), 7000,
                        default_resolution="720P").items():
        locals()[_k] = _v

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        self._reject_prompt(prompt, model)
        if (kwargs.get("mask_id") or "").strip() and int(kwargs.get("keyframe_id", -1)) < 0:
            raise XHCYError("填了 mask_id 就必须同时填 keyframe_id（同一次遮罩选择的结果）。")

    @classmethod
    def material_inputs(cls):
        return {"image": ("IMAGE", {"tooltip": "替换图，恰好 1 张。"})}

    @classmethod
    def build_content(cls, prompt, kwargs):
        if kwargs.get("image") is None:
            raise XHCYError("请连接 1 张替换图（image）。")
        items, _ = cls._source_content(kwargs)
        items.append({
            "type": "image_url",
            "image_url": {"url": first_image_uri(kwargs["image"], "image")},
        })
        return items

    @classmethod
    def build_payload_extra(cls, kwargs):
        _, extra = cls._source_content(kwargs)
        if int(kwargs.get("keyframe_id", -1)) >= 0:
            extra["keyframe_id"] = int(kwargs["keyframe_id"])
        if (kwargs.get("mask_id") or "").strip():
            extra["mask_id"] = kwargs["mask_id"].strip()
        return extra


class XHCYPixVerseVideoRestyle(_SourceVideoNode):
    NODE_ID = "xhcy_pixverse_video_restyle"
    OUTPUT_PREFIX = "xhcy_pixverse_video_restyle"
    DESCRIPTION = "XHCY AI · PixVerse 视频风格重绘（预设风格或文字提示二选一，仅 720P，1–16 秒）"
    PROMPT_TOOLTIP = "风格描述，上限 2048 字。与 restyle_id 二选一。"
    EXTRA_INPUTS = {
        "source_task_id": _SOURCE_TASK,
        "source_video_url": _SOURCE_URL,
        "restyle_id": _int_input(
            0, 0, 2147483647,
            "预设风格 ID，0 = 不传（改用 prompt）。风格列表见站点 "
            "GET /v1/video/pixverse/restyle-list。"),
        "platform_seed": _int_input(-1, -1, 2147483647, "平台 seed，-1 = 不传。"),
    }
    for _k, _v in _spec("pixverse-video-restyle", ["720P"], (1, 16), 2048).items():
        locals()[_k] = _v

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        has_id = int(kwargs.get("restyle_id") or 0) > 0
        if has_id == bool(prompt):
            raise XHCYError(
                "风格必须二选一：填 restyle_id（预设风格）或写 prompt（文字描述），"
                "不能都填也不能都不填。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        items, _ = cls._source_content(kwargs)
        if prompt:
            items.append({"type": "text", "text": prompt})
        return items

    @classmethod
    def build_payload_extra(cls, kwargs):
        _, extra = cls._source_content(kwargs)
        if int(kwargs.get("restyle_id") or 0) > 0:
            extra["restyle_id"] = int(kwargs["restyle_id"])
        if int(kwargs.get("platform_seed", -1)) >= 0:
            extra["seed"] = int(kwargs["platform_seed"])
        return extra


class XHCYPixVerseVideoUpscale(_SourceVideoNode):
    NODE_ID = "xhcy_pixverse_video_upscale"
    OUTPUT_PREFIX = "xhcy_pixverse_video_upscale"
    DESCRIPTION = "XHCY AI · PixVerse 视频超分（视频源放大至 4K，1–30 秒）"
    PROMPT_TOOLTIP = "该模型不接受提示词，请留空。"
    for _k, _v in _spec("pixverse-video-upscale", ["4K"], (1, 30), 7000).items():
        locals()[_k] = _v

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        self._reject_prompt(prompt, model)

    @classmethod
    def build_content(cls, prompt, kwargs):
        items, _ = cls._source_content(kwargs)
        return items


# ---------------------------------------------------------------------- #
# 多关键帧转场
# ---------------------------------------------------------------------- #

class XHCYPixVerseMultiTransition(_PixVerseBase):
    NODE_ID = "xhcy_pixverse_multi_transition"
    OUTPUT_PREFIX = "xhcy_pixverse_multi_transition"
    DESCRIPTION = "XHCY AI · PixVerse 多关键帧转场（至少 2 张有序关键帧，360P–1080P，1–30 秒）"
    PROMPT_TOOLTIP = "可选：第一段转场的描述，上限 2048 字。可留空。"
    EXTRA_INPUTS = {
        "model_version": _enum_input(
            ["v3.5", "v4", "v4.5", "v5"], "v5", "模型版本，该模型只支持 v3.5–v5。"),
        "motion_mode": _enum_input(["normal", "fast"], "normal", "运动模式。"),
        "segment_durations": _text_input(
            "可选：每段时长（秒），逗号分隔，个数须与关键帧数一致，如 5,5,5。"
            "留空则总时长按 duration 均分。"),
    }
    for _k, _v in _spec("pixverse-multi-transition",
                        ["360P", "540P", "720P", "1080P"], (1, 30), 2048,
                        default_resolution="720P", default_duration=10).items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        return {
            f"image{i}": ("IMAGE", {"tooltip": f"关键帧 #{i}（按顺序，至少 2 张，最多 10 张）。"})
            for i in range(1, 11)
        }

    @classmethod
    def _frame_uris(cls, kwargs) -> list[str]:
        uris: list[str] = []
        for i in range(1, 11):
            uris.extend(image_batch_uris(kwargs.get(f"image{i}"), f"image{i}"))
        if len(uris) < 2:
            raise XHCYError(f"多关键帧转场至少需要 2 张关键帧，你接了 {len(uris)} 张。")
        if len(uris) > 10:
            raise XHCYError(f"多关键帧转场最多 10 张关键帧，你接了 {len(uris)} 张。")
        return uris

    @classmethod
    def _segments(cls, kwargs, frame_count: int) -> list[int]:
        raw = (kwargs.get("segment_durations") or "").strip()
        if not raw:
            return []
        try:
            values = [int(part.strip()) for part in raw.split(",") if part.strip()]
        except ValueError as exc:
            raise XHCYError(
                f"segment_durations 只能填逗号分隔的整数秒，如 5,5,5；你填的是：{raw}"
            ) from exc
        if len(values) != frame_count:
            raise XHCYError(
                f"segment_durations 有 {len(values)} 段，但关键帧有 {frame_count} 张，"
                "个数必须一致。")
        if any(v < 0 for v in values):
            raise XHCYError("segment_durations 每段不能为负数。")
        return values

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        # 关键帧个数在 build_content 里数（要读素材）；这里先查分段格式与总和。
        raw = (kwargs.get("segment_durations") or "").strip()
        if raw:
            try:
                values = [int(p.strip()) for p in raw.split(",") if p.strip()]
            except ValueError as exc:
                raise XHCYError(
                    f"segment_durations 只能填逗号分隔的整数秒，如 5,5,5；你填的是：{raw}"
                ) from exc
            if sum(values) > seconds:
                raise XHCYError(
                    f"segment_durations 合计 {sum(values)} 秒，超过 duration {seconds} 秒，"
                    "请把 duration 调大或缩短分段。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        uris = cls._frame_uris(kwargs)
        cls._segments(kwargs, len(uris))  # 个数对账，提交前报错
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        for uri in uris:
            content.append({"type": "image_url", "image_url": {"url": uri}})
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        return {
            "model_version": kwargs.get("model_version") or "v5",
            "motion_mode": kwargs.get("motion_mode") or "normal",
        }

    @classmethod
    def adjust_payload(cls, payload, kwargs):
        # 填了分段时长就改走 multi_transition 数组（与 content 二选一，
        # 站点不许混用），prompt 落到第一段。
        segments = cls._segments(kwargs, len(cls._frame_uris(kwargs)))
        if segments:
            prompt = ""
            frames = []
            for item in payload.get("content") or []:
                if item.get("type") == "text":
                    prompt = item.get("text") or ""
                elif item.get("type") == "image_url":
                    frames.append(item["image_url"]["url"])
            payload["multi_transition"] = [
                {
                    "image_url": uri,
                    "duration": seg,
                    **({"prompt": prompt} if idx == 0 and prompt else {}),
                }
                for idx, (uri, seg) in enumerate(zip(frames, segments))
            ]
            payload.pop("content", None)
        return super().adjust_payload(payload, kwargs)


# ---------------------------------------------------------------------- #
# Agent 类（物业营销 / 音乐 MV）
# ---------------------------------------------------------------------- #

class XHCYPixVerseRealEstate(_PixVerseBase):
    NODE_ID = "xhcy_pixverse_real_estate"
    OUTPUT_PREFIX = "xhcy_pixverse_real_estate"
    DESCRIPTION = (
        "XHCY AI · PixVerse 物业营销视频（物业照片 5–60 张或房源链接，"
        "480P/720P/1080P，1–300 秒）"
    )
    SEND_RATIO = True
    PROMPT_TOOLTIP = "可选的视频描述，上限 5000 字。用 product_url 时不能填。"
    DURATION_WIDGET_MAX = 300
    EXTRA_INPUTS = {
        "product_url": _text_input(
            "房源链接（公网 http/https），与物业照片二选一；填了不能再填 prompt/接图。"),
        "model_version": _enum_input(
            ["pro", "fast"], "pro",
            "pro：5–60 张图、全参数；fast：5–20 张、只支持 720P/1080P 且无 21:9。"),
        "mode": _enum_input(
            ["omit", "property_tour", "ad_house_tour"], "omit",
            "omit = 不传（服务端决定）。仅 pro；ad_house_tour 需时长 15/30 秒并选 video_style。"),
        "video_style": _enum_input(
            ["omit", "cozy", "pov"], "omit", "omit = 不传。仅 pro。"),
        "language_code": _enum_input(
            ["omit", "en-US", "zh-CN", "auto"], "omit",
            "omit = 不传。仅 pro；ad_house_tour 不接受 language_code。"),
        "avatar_presence_level": _enum_input(
            ["omit", "none", "low", "medium", "high"], "omit", "出镜程度，omit = 不传。"),
        "avatar": _text_input("可选：填 auto，或一张公网图片地址。留空不传。"),
        "lip_sync_switch": _bool_input(False, "口型同步开关。"),
        "bgm_switch": _bool_input(False, "背景音乐开关。"),
        "caption_switch": _bool_input(False, "字幕开关。"),
        "lip_sync_tts_speaker_id": _text_input("可选 TTS 音色 ID，仅 pro。留空不传。"),
    }
    for _k, _v in _spec(
        "pixverse-real-estate-agent", ["480P", "720P", "1080P"], (1, 300), 5000,
        default_resolution="720P", default_duration=30,
        ratios=["9:16", "16:9", "1:1", "4:3", "3:4", "21:9"],
        default_ratio="9:16",
    ).items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        return {
            "images": ("IMAGE", {
                "tooltip": "物业照片（可接 batch，一次多张）。pro 5–60 张，fast 5–20 张。",
            }),
        }

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        tier = kwargs.get("model_version") or "pro"
        mode = kwargs.get("mode") or "omit"
        style = kwargs.get("video_style") or "omit"
        language = kwargs.get("language_code") or "omit"
        product_url = (kwargs.get("product_url") or "").strip()
        if product_url:
            check_public_media_url(product_url, "product_url")
            if prompt:
                raise XHCYError("填了 product_url 就不能再填 prompt，请二选一。")
            if kwargs.get("images") is not None:
                raise XHCYError("填了 product_url 就不能再接物业照片，请二选一。")
        if tier == "fast":
            if resolution not in ("720P", "1080P"):
                raise XHCYError(f"fast 只支持 720P/1080P，你选了 {resolution}。")
            if ratio == "21:9":
                raise XHCYError("fast 不支持 21:9 比例，请换比例或改用 pro。")
            for name, value in (("mode", mode), ("video_style", style),
                                ("language_code", language)):
                if value != "omit":
                    raise XHCYError(f"{name} 仅 pro 支持，fast 请选 omit。")
            if (kwargs.get("lip_sync_tts_speaker_id") or "").strip():
                raise XHCYError("lip_sync_tts_speaker_id 仅 pro 支持，fast 请清空。")
        if mode == "ad_house_tour":
            if seconds not in (15, 30):
                raise XHCYError(f"ad_house_tour 时长必须是 15 或 30 秒，你填了 {seconds} 秒。")
            if style == "omit":
                raise XHCYError("ad_house_tour 必须选 video_style（cozy/pov）。")
            if language != "omit":
                raise XHCYError("ad_house_tour 不接受 language_code，请选 omit。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        tier = kwargs.get("model_version") or "pro"
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        if (kwargs.get("product_url") or "").strip():
            return content
        uris = image_batch_uris(kwargs.get("images"), "images")
        low, high = (5, 60) if tier == "pro" else (5, 20)
        if not low <= len(uris) <= high:
            raise XHCYError(
                f"{tier} 需要 {low}–{high} 张物业照片，你接了 {len(uris)} 张。"
                "（或改填 product_url 房源链接。）")
        for uri in uris:
            content.append({"type": "image_url", "image_url": {"url": uri}})
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        extra: dict = {"model_version": kwargs.get("model_version") or "pro"}
        if (kwargs.get("product_url") or "").strip():
            extra["product_url"] = check_public_media_url(
                kwargs["product_url"], "product_url")
        for name in ("mode", "video_style", "language_code", "avatar_presence_level"):
            value = kwargs.get(name) or "omit"
            if value != "omit":
                extra[name] = value
        avatar = (kwargs.get("avatar") or "").strip()
        if avatar:
            extra["avatar"] = "auto" if avatar.lower() == "auto" else check_public_media_url(
                avatar, "avatar")
        for name in ("lip_sync_switch", "bgm_switch", "caption_switch"):
            extra[name] = bool(kwargs.get(name))
        speaker = (kwargs.get("lip_sync_tts_speaker_id") or "").strip()
        if speaker:
            extra["lip_sync_tts_speaker_id"] = speaker
        return extra


_MUSIC_STYLES = ["omit", "Pop", "Rock", "Hip Hop", "R&B", "Jazz", "Reggae",
                 "Country", "Folk", "Electronic", "Classical", "Soul", "Funk",
                 "Metal", "Ambient", "Others"]
_MV_STYLES = ["omit", "Custom", "Cinematic", "Lo-fi", "Dreamscape",
              "Woolen Felt", "Candy", "Golden Age", "Voxel", "Retro Game",
              "Claymation", "Woodland Tale", "Impressionism", "Decadence",
              "Futuristic", "Chromatic Clash", "Holiday"]


class XHCYPixVerseVibeMV(_PixVerseBase):
    NODE_ID = "xhcy_pixverse_vibemv"
    OUTPUT_PREFIX = "xhcy_pixverse_vibemv"
    DESCRIPTION = "XHCY AI · PixVerse VibeMV 音乐视频（1 段音频生成 MV，720P/1080P，10–360 秒）"
    SEND_RATIO = True
    PROMPT_TOOLTIP = "可选描述，上限 5000 字。没填 lyric_text 时会作为歌词文本。"
    DURATION_WIDGET_MAX = 360
    EXTRA_INPUTS = {
        "audio_url": _text_input("音乐音频的公网地址（必填，http/https）。"),
        "mv_agent_type": _enum_input(
            ["vibe_mv_v3_custom", "vibe_mv_v3"], "vibe_mv_v3_custom", "MV 引擎类型。"),
        "music_style": _enum_input(_MUSIC_STYLES, "omit", "音乐风格，omit = 不传。"),
        "mv_style": _enum_input(
            _MV_STYLES, "omit",
            "MV 风格，omit = 不传。Custom 必须接参考图或风格图；"
            "风格图只在 Custom 时可用。"),
        "lyric_text": _text_input("可选歌词文本。留空则用 prompt（若填了）。", True),
        "caption_switch": _bool_input(False, "字幕开关。"),
        "lip_sync_switch": _bool_input(False, "口型同步开关。"),
    }
    for _k, _v in _spec(
        "pixverse-vibemv-agent", ["720P", "1080P"], (10, 360), 5000,
        default_resolution="720P", default_duration=30,
        ratios=["16:9", "9:16", "1:1", "4:3", "3:4"],
    ).items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        return {
            "reference_image": ("IMAGE", {"tooltip": "可选参考图，恰好 1 张。"}),
            "style_image": ("IMAGE", {"tooltip": "可选风格图，仅 mv_style=Custom 时可用。"}),
        }

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        if not (kwargs.get("audio_url") or "").strip():
            raise XHCYError("VibeMV 必须填 audio_url（音乐音频的公网地址）。")
        check_public_media_url(kwargs["audio_url"], "audio_url")
        style = kwargs.get("mv_style") or "omit"
        has_ref = kwargs.get("reference_image") is not None
        has_style_img = kwargs.get("style_image") is not None
        if has_style_img and style != "Custom":
            raise XHCYError("接了 style_image 就必须把 mv_style 选成 Custom。")
        if style == "Custom" and not (has_ref or has_style_img):
            raise XHCYError("mv_style=Custom 必须接 reference_image 或 style_image。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        content.append({
            "type": "audio_url",
            "audio_url": {"url": check_public_media_url(kwargs["audio_url"], "audio_url")},
        })
        if kwargs.get("reference_image") is not None:
            content.append({
                "type": "image_url", "role": "reference_image",
                "image_url": {"url": first_image_uri(
                    kwargs["reference_image"], "reference_image")},
            })
        if kwargs.get("style_image") is not None:
            content.append({
                "type": "image_url", "role": "style",
                "image_url": {"url": first_image_uri(kwargs["style_image"], "style_image")},
            })
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        extra: dict = {
            "mv_agent_type": kwargs.get("mv_agent_type") or "vibe_mv_v3_custom",
            "caption_switch": bool(kwargs.get("caption_switch")),
            "lip_sync_switch": bool(kwargs.get("lip_sync_switch")),
        }
        for name in ("music_style", "mv_style"):
            value = kwargs.get(name) or "omit"
            if value != "omit":
                extra[name] = value
        lyric = (kwargs.get("lyric_text") or "").strip()
        if lyric:
            extra["lyric_text"] = lyric
        return extra


_CLASSES = [
    XHCYPixVerseVideo,
    XHCYPixVerseImageAvatar,
    XHCYPixVerseLipSync,
    XHCYPixVerseMotionControl,
    XHCYPixVerseMultiTransition,
    XHCYPixVerseRealEstate,
    XHCYPixVerseSoundEffect,
    XHCYPixVerseSubjectSwap,
    XHCYPixVerseVibeMV,
    XHCYPixVerseVideoRestyle,
    XHCYPixVerseVideoUpscale,
]

NODE_CLASS_MAPPINGS = {cls.NODE_ID: cls for cls in _CLASSES}
NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_pixverse_video": "XHCY PixVerse Video（文生/图生/融合/延长/扩图）",
    "xhcy_pixverse_image_avatar": "XHCY PixVerse 肖像动画",
    "xhcy_pixverse_lipsync": "XHCY PixVerse 对口型",
    "xhcy_pixverse_motion_control": "XHCY PixVerse 运动控制",
    "xhcy_pixverse_multi_transition": "XHCY PixVerse 多关键帧转场",
    "xhcy_pixverse_real_estate": "XHCY PixVerse 物业营销视频",
    "xhcy_pixverse_sound_effect": "XHCY PixVerse 视频音效",
    "xhcy_pixverse_subject_swap": "XHCY PixVerse 主体替换",
    "xhcy_pixverse_vibemv": "XHCY PixVerse VibeMV 音乐视频",
    "xhcy_pixverse_video_restyle": "XHCY PixVerse 视频风格重绘",
    "xhcy_pixverse_video_upscale": "XHCY PixVerse 视频超分 4K",
}
