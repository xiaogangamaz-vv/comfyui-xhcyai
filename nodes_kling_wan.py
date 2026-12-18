"""XHCY AI video nodes — Kling 3 个 + HappyWan / Wan 3.0 4 个模型。

规格来源：后端仓 PR #364 的 contract（2026-12-18 核对；该 PR 合并部署
前，现网 GET /api/video/models 尚无这 7 个模型的规格登记，节点按 PR
contract 施工，数值与后端校验器同源）。7 个模型各一个节点：

    kling-4.5-preview        文生 / 首尾帧，prompt_mode，草稿转正片
    kling-video-4.0          文生 / 首尾帧 / omni 参考（图/视频/元素/音色）
    kling-video-4.0-flash    文生 / omni 参考（单首帧可接，无尾帧）
    happywan / happywan-prime
    wan3.0-video / wan3.0-video-prime

素材口径（站点校验，提交前在本机先拦，报错不静默丢弃）：
图片可直接接 IMAGE（data URI 内嵌）；参考视频站点只接受公网
http/https 地址（data URI 会被拒），所以用文本框填地址；
HappyWan 参考音频可接 AUDIO 或填公网地址，Wan 3.0 参考音频只收公网地址。

seed 仍是本地缓存开关（不发接口）；Wan 3.0 的平台 seed 另有
platform_seed（-1 = 不传）。Kling 不接受平台 seed。
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_video_base import (
        XHCYVideoBase,
        audio_input_to_uri,
        check_public_media_url,
        first_image_uri,
        image_batch_uris,
    )
except ImportError:  # 允许单文件直接运行调试
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_video_base import (  # type: ignore
        XHCYVideoBase,
        audio_input_to_uri,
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


def _url_lines(raw: str, label: str, cap: int) -> list[str]:
    """多行公网地址文本框 -> 地址列表，逐条校验不丢弃。"""
    lines = [line.strip() for line in (raw or "").replace(",", "\n").splitlines()]
    urls = [line for line in lines if line]
    if len(urls) > cap:
        raise XHCYError(f"{label} 最多 {cap} 个，你填了 {len(urls)} 个。")
    return [check_public_media_url(url, label) for url in urls]


def _id_lines(raw: str, label: str, cap: int) -> list[str]:
    lines = [line.strip() for line in (raw or "").replace(",", "\n").splitlines()]
    ids = [line for line in lines if line]
    if len(ids) > cap:
        raise XHCYError(f"{label} 最多 {cap} 个，你填了 {len(ids)} 个。")
    return ids


class _KlingWanBase(XHCYVideoBase):
    CATEGORY = "XHCY/Video"
    STRICT_DURATION = True
    PROMPT_REQUIRED = False
    DURATION_TOOLTIP = "时长（秒）。超出该模型范围会直接报错，不会提交。"
    EXTRA_INPUTS: dict = {}

    @classmethod
    def INPUT_TYPES(cls):
        types = super().INPUT_TYPES()
        types["required"].update(cls.EXTRA_INPUTS)
        return types

    @staticmethod
    def _frame_items(kwargs, roles) -> list:
        items = []
        for role in roles:
            batch = kwargs.get(role)
            if batch is not None:
                items.append({
                    "type": "image_url", "role": role,
                    "image_url": {"url": first_image_uri(batch, role)},
                })
        return items

    @staticmethod
    def _ref_image_items(kwargs, cap: int) -> list:
        uris: list[str] = []
        for i in range(1, 11):
            uris.extend(image_batch_uris(kwargs.get(f"image{i}"), f"image{i}"))
        if len(uris) > cap:
            raise XHCYError(f"参考图最多 {cap} 张，你接了 {len(uris)} 张。")
        return [{
            "type": "image_url", "role": "reference_image",
            "image_url": {"url": uri},
        } for uri in uris]


def _spec(model, resolutions, duration, prompt_max, ratios,
          default_resolution, default_duration=5, default_ratio="16:9"):
    return {
        "VARIANT_MODELS": [model],
        "DEFAULT_MODEL": model,
        "RESOLUTION_LIMITS": {model: list(resolutions)},
        "DURATION_LIMITS": {model: tuple(duration)},
        "RATIO_LIMITS": {model: list(ratios)},
        "PROMPT_MAX_CHARS": prompt_max,
        "DEFAULT_RESOLUTION": default_resolution,
        "DEFAULT_DURATION": default_duration,
        "DEFAULT_RATIO": default_ratio,
    }


# ---------------------------------------------------------------------- #
# Kling
# ---------------------------------------------------------------------- #

_KLING_RATIOS = ["21:9", "16:9", "9:16", "1:1", "4:3", "3:4", "adaptive"]
_WATERMARK = _bool_input(False, "打开后视频带水印。一般保持关闭。")


class _KlingBase(_KlingWanBase):
    PROMPT_MAX_CHARS = 2500
    PROMPT_TOOLTIP = (
        "视频描述，上限 2500 字。文生/omni 参考模式必填；"
        "只接首尾帧时可留空。"
    )

    @staticmethod
    def _omni_items(kwargs, allow_voice: bool) -> list:
        items = _KlingBase._ref_image_items(kwargs, 10)
        for url in _url_lines(kwargs.get("reference_video_urls"),
                              "reference_video_urls", 5):
            items.append({
                "type": "video_url", "role": "reference_video",
                "video_url": {"url": url},
            })
        base_url = (kwargs.get("base_video_url") or "").strip()
        if base_url:
            items.append({
                "type": "video_url", "role": "base_video",
                "video_url": {"url": check_public_media_url(base_url, "base_video_url")},
            })
        video_total = sum(1 for i in items if i["type"] == "video_url")
        if video_total > 5:
            raise XHCYError(f"参考视频最多 5 段（含 base_video），你填了 {video_total} 段。")
        elements = _id_lines(kwargs.get("element_ids"), "element_ids", 7)
        for element_id in elements:
            items.append({"type": "element", "element_id": element_id})
        if allow_voice:
            voices = _id_lines(kwargs.get("voice_ids"), "voice_ids", 2)
            if voices and not elements:
                raise XHCYError("填了 voice_ids 就必须至少填 1 个 element_ids。")
            for voice_id in voices:
                items.append({"type": "voice", "voice_id": voice_id})
        return items

    @staticmethod
    def _has_omni(kwargs) -> bool:
        if any(kwargs.get(f"image{i}") is not None for i in range(1, 11)):
            return True
        return any((kwargs.get(name) or "").strip() for name in (
            "reference_video_urls", "base_video_url", "element_ids", "voice_ids"))

    def _validate_kling(self, prompt, ratio, kwargs, frame_roles):
        has_frames = any(kwargs.get(role) is not None for role in frame_roles)
        has_omni = self._has_omni(kwargs) if "element_ids" in self.EXTRA_INPUTS else False
        if not has_frames and not prompt:
            raise XHCYError("文生/omni 参考模式必须填提示词（prompt）。")
        if ratio == "adaptive" and not has_omni:
            raise XHCYError(
                "adaptive 比例只在 omni 参考模式可用；文生/首尾帧请选具体比例。")
        if kwargs.get("last_frame") is not None and kwargs.get("first_frame") is None:
            raise XHCYError("接了 last_frame 就必须同时接 first_frame。")
        if kwargs.get("middle_frame") is not None and kwargs.get("first_frame") is None:
            raise XHCYError("接了 middle_frame 就必须同时接 first_frame。")


class XHCYKling45Preview(_KlingBase):
    NODE_ID = "xhcy_kling_45_preview"
    OUTPUT_PREFIX = "xhcy_kling_45_preview"
    DESCRIPTION = "XHCY AI · Kling 4.5 Preview（文生/首尾帧，480P/1080P，3–45 秒）"
    EXTRA_INPUTS = {
        "prompt_mode": _enum_input(
            ["director", "precision"], "director",
            "director 自由导演 / precision 精准控制。"),
        "draft_id": _text_input(
            "可选：已有草稿 ID，填了则把草稿转成 1080P 正片，"
            "此时不能接图、不能填 prompt，duration/ratio/prompt_mode 不发送。"),
        "watermark": _WATERMARK,
    }
    for _k, _v in _spec("kling-4.5-preview", ["480P", "1080P"], (3, 45), 2500,
                        _KLING_RATIOS, "1080P").items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        return {
            "first_frame": ("IMAGE", {"tooltip": "起始画面。"}),
            "last_frame": ("IMAGE", {"tooltip": "结束画面（必须与首帧一起接）。"}),
        }

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        if (kwargs.get("draft_id") or "").strip():
            if prompt:
                raise XHCYError("填了 draft_id 就不能再填 prompt，请清空。")
            if kwargs.get("first_frame") is not None or kwargs.get("last_frame") is not None:
                raise XHCYError("填了 draft_id 就不能再接首尾帧，请断开连线。")
            if resolution != "1080P":
                raise XHCYError("draft_id 转正片只支持 1080P，请把 resolution 选成 1080P。")
            return
        self._validate_kling(prompt, ratio, kwargs, ("first_frame", "last_frame"))

    @classmethod
    def build_content(cls, prompt, kwargs):
        if (kwargs.get("draft_id") or "").strip():
            return []
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        content.extend(cls._frame_items(kwargs, ("first_frame", "last_frame")))
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        extra = {"watermark": bool(kwargs.get("watermark"))}
        draft_id = (kwargs.get("draft_id") or "").strip()
        if draft_id:
            extra["draft_id"] = draft_id
        else:
            extra["prompt_mode"] = kwargs.get("prompt_mode") or "director"
        return extra

    @classmethod
    def adjust_payload(cls, payload, kwargs):
        if (kwargs.get("draft_id") or "").strip():
            # 草稿转正片：站点拒收 duration/ratio/content
            for key in ("duration", "ratio", "content"):
                payload.pop(key, None)
        return payload


_OMNI_INPUTS = {
    "reference_video_urls": _text_input(
        "omni 参考视频公网地址，每行一个，最多 5 段（含 base_video）。", True),
    "base_video_url": _text_input("可选 base_video 公网地址，最多 1 段。"),
    "element_ids": _text_input("元素 ID，每行一个，最多 7 个。", True),
}
_AUDIO_MODE = _enum_input(
    ["omit", "native", "original"], "omit",
    "omni 音频模式：omit = 不传 / native 原生 / original 保留原声。")


class XHCYKling40(_KlingBase):
    NODE_ID = "xhcy_kling_40"
    OUTPUT_PREFIX = "xhcy_kling_40"
    DESCRIPTION = (
        "XHCY AI · Kling Video 4.0（文生/首尾帧/omni 参考，"
        "720P/1080P/4K，3–30 秒）"
    )
    EXTRA_INPUTS = {
        "dynamic_range": _enum_input(
            ["sdr", "hdr"], "sdr", "hdr 只支持 1080P/4K。"),
        "audio": _AUDIO_MODE,
        **_OMNI_INPUTS,
        "voice_ids": _text_input(
            "音色 ID，每行一个，最多 2 个；填了必须至少有 1 个 element_ids。", True),
        "watermark": _WATERMARK,
    }
    for _k, _v in _spec("kling-video-4.0", ["720P", "1080P", "4K"], (3, 30),
                        2500, _KLING_RATIOS, "720P").items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        inputs = {
            "first_frame": ("IMAGE", {"tooltip": "起始画面。"}),
            "middle_frame": ("IMAGE", {"tooltip": "中间帧（必须与首帧一起接）。"}),
            "last_frame": ("IMAGE", {"tooltip": "结束画面（必须与首帧一起接）。"}),
        }
        for i in range(1, 11):
            inputs[f"image{i}"] = ("IMAGE", {"tooltip": f"omni 参考图 #{i}（最多 10 张）。"})
        return inputs

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        self._validate_kling(
            prompt, ratio, kwargs, ("first_frame", "middle_frame", "last_frame"))
        if (kwargs.get("dynamic_range") or "sdr") == "hdr" and resolution == "720P":
            raise XHCYError("hdr dynamic_range 只支持 1080P/4K，请升分辨率或改回 sdr。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        content.extend(cls._frame_items(
            kwargs, ("first_frame", "middle_frame", "last_frame")))
        content.extend(cls._omni_items(kwargs, allow_voice=True))
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        extra = {
            "dynamic_range": kwargs.get("dynamic_range") or "sdr",
            "watermark": bool(kwargs.get("watermark")),
        }
        audio = kwargs.get("audio") or "omit"
        if audio != "omit":
            if not cls._has_omni(kwargs):
                raise XHCYError(
                    "audio 只在 omni 参考模式生效：请接参考素材，或把 audio 选回 omit。")
            extra["audio"] = audio
        return extra


class XHCYKling40Flash(_KlingBase):
    NODE_ID = "xhcy_kling_40_flash"
    OUTPUT_PREFIX = "xhcy_kling_40_flash"
    DESCRIPTION = "XHCY AI · Kling Video 4.0 Flash（文生/omni 参考，仅 720P，3–20 秒）"
    EXTRA_INPUTS = {
        "audio": _AUDIO_MODE,
        **_OMNI_INPUTS,
        "watermark": _WATERMARK,
    }
    for _k, _v in _spec("kling-video-4.0-flash", ["720P"], (3, 20), 2500,
                        _KLING_RATIOS, "720P").items():
        locals()[_k] = _v

    @classmethod
    def material_inputs(cls):
        inputs = {
            "first_frame": ("IMAGE", {"tooltip": "可选单首帧（该模型无尾帧/中间帧）。"}),
        }
        for i in range(1, 11):
            inputs[f"image{i}"] = ("IMAGE", {"tooltip": f"omni 参考图 #{i}（最多 10 张）。"})
        return inputs

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        self._validate_kling(prompt, ratio, kwargs, ("first_frame",))

    @classmethod
    def build_content(cls, prompt, kwargs):
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        content.extend(cls._frame_items(kwargs, ("first_frame",)))
        content.extend(cls._omni_items(kwargs, allow_voice=False))
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        extra = {"watermark": bool(kwargs.get("watermark"))}
        audio = kwargs.get("audio") or "omit"
        if audio != "omit":
            if not cls._has_omni(kwargs):
                raise XHCYError(
                    "audio 只在 omni 参考模式生效：请接参考素材，或把 audio 选回 omit。")
            extra["audio"] = audio
        return extra


# ---------------------------------------------------------------------- #
# HappyWan / Wan 3.0
# ---------------------------------------------------------------------- #

class _WanBase(_KlingWanBase):
    IS_HAPPY = True
    MAX_REF_IMAGES = 50
    MAX_REF_VIDEOS = 10
    MAX_REF_AUDIOS = 10
    PROMPT_TOOLTIP = "视频描述。接了素材时可留空；不接素材时必填。"

    @classmethod
    def material_inputs(cls):
        inputs = {
            "first_frame": ("IMAGE", {"tooltip": "起始画面（与参考素材不能同用）。"}),
            "last_frame": ("IMAGE", {"tooltip": "结束画面（与参考素材不能同用）。"}),
            "reference_images": ("IMAGE", {
                "tooltip": f"参考图（可接 batch，一次多张，最多 {cls.MAX_REF_IMAGES} 张）。",
            }),
        }
        if cls.IS_HAPPY:
            inputs["reference_audio"] = ("AUDIO", {
                "tooltip": "可选参考音频（1 段，可直接接 AUDIO）。",
            })
        return inputs

    @classmethod
    def _media(cls, kwargs) -> dict:
        """数清各类素材，组装 content 并做互斥校验。"""
        frames = cls._frame_items(kwargs, ("first_frame", "last_frame"))
        ref_uris = image_batch_uris(kwargs.get("reference_images"), "reference_images")
        if len(ref_uris) > cls.MAX_REF_IMAGES:
            raise XHCYError(
                f"参考图最多 {cls.MAX_REF_IMAGES} 张，你接了 {len(ref_uris)} 张。")
        ref_images = [{
            "type": "image_url", "role": "reference_image",
            "image_url": {"url": uri},
        } for uri in ref_uris]
        ref_videos = [{
            "type": "video_url", "role": "reference_video",
            "video_url": {"url": url},
        } for url in _url_lines(kwargs.get("reference_video_urls"),
                                "reference_video_urls", cls.MAX_REF_VIDEOS)]
        ref_audios = [{
            "type": "audio_url", "role": "reference_audio",
            "audio_url": {"url": url},
        } for url in _url_lines(kwargs.get("reference_audio_urls"),
                                "reference_audio_urls", cls.MAX_REF_AUDIOS)]
        if cls.IS_HAPPY and kwargs.get("reference_audio") is not None:
            ref_audios.append({
                "type": "audio_url", "role": "reference_audio",
                "audio_url": {"url": audio_input_to_uri(kwargs["reference_audio"])},
            })
            if len(ref_audios) > cls.MAX_REF_AUDIOS:
                raise XHCYError(
                    f"参考音频最多 {cls.MAX_REF_AUDIOS} 段，你给了 {len(ref_audios)} 段。")
        file_url = (kwargs.get("file_url") or "").strip()
        link_url = (kwargs.get("link_url") or "").strip()
        extras = []
        if file_url:
            extras.append({
                "type": "file_url",
                "file_url": {"url": check_public_media_url(file_url, "file_url")},
            })
        if link_url:
            extras.append({
                "type": "link_url",
                "link_url": {"url": check_public_media_url(link_url, "link_url")},
            })
        has_ref = bool(ref_images or ref_videos or ref_audios or extras)
        if frames and has_ref:
            raise XHCYError(
                "首尾帧（first_frame/last_frame）不能与参考素材/file/link 同时使用，"
                "请二选一。")
        return {
            "frames": frames, "ref_images": ref_images,
            "ref_videos": ref_videos, "ref_audios": ref_audios,
            "extras": extras, "has_ref": has_ref,
        }

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs):
        media = self._media(kwargs)
        if not prompt and not media["frames"] and not media["has_ref"]:
            raise XHCYError("提示词和素材至少要给一样：填 prompt 或接素材。")
        if self.IS_HAPPY:
            task_type = kwargs.get("reference_task_type") or "auto"
            if task_type == "reference":
                if media["frames"]:
                    raise XHCYError(
                        "reference_task_type=reference 不能接首尾帧，请断开或改 auto。")
                if not media["has_ref"]:
                    raise XHCYError(
                        "reference_task_type=reference 需要至少 1 个参考素材。")
            elif task_type == "edit":
                if media["frames"] or not media["ref_videos"]:
                    raise XHCYError(
                        "reference_task_type=edit 需要至少 1 段参考视频且不能接首尾帧。")
                if ratio != "adaptive":
                    raise XHCYError("reference_task_type=edit 要求 ratio=adaptive。")
                if not kwargs.get("smart_duration", True):
                    raise XHCYError(
                        "reference_task_type=edit 要求智能时长，请打开 smart_duration。")
            elif task_type == "extend":
                if (media["frames"] or not media["ref_videos"]
                        or media["ref_images"] or media["ref_audios"]):
                    raise XHCYError(
                        "reference_task_type=extend 只接受参考视频素材。")
                if ratio != "adaptive":
                    raise XHCYError("reference_task_type=extend 要求 ratio=adaptive。")
        else:
            if (kwargs.get("file_url") or "").strip() and (
                kwargs.get("link_url") or ""
            ).strip():
                raise XHCYError("file_url 与 link_url 只能填一个。")
            if ((kwargs.get("file_url") or "").strip()
                    or (kwargs.get("link_url") or "").strip()) and not kwargs.get(
                        "prompt_extend"):
                raise XHCYError("填了 file_url/link_url 就必须打开 prompt_extend。")

    @classmethod
    def build_content(cls, prompt, kwargs):
        media = cls._media(kwargs)
        content = []
        if prompt:
            content.append({"type": "text", "text": prompt})
        content.extend(media["frames"])
        content.extend(media["ref_images"])
        content.extend(media["ref_videos"])
        content.extend(media["ref_audios"])
        content.extend(media["extras"])
        return content

    @classmethod
    def build_payload_extra(cls, kwargs):
        extra = {
            "generate_audio": bool(kwargs.get("generate_audio", True)),
            "watermark": bool(kwargs.get("watermark")),
        }
        if cls.IS_HAPPY:
            extra["reference_task_type"] = kwargs.get("reference_task_type") or "auto"
            extra["output_format"] = kwargs.get("output_format") or "mp4"
            extra["return_last_frame"] = bool(kwargs.get("return_last_frame"))
        else:
            if int(kwargs.get("platform_seed", -1)) >= 0:
                extra["seed"] = int(kwargs["platform_seed"])
            extra["prompt_extend"] = bool(kwargs.get("prompt_extend"))
        return extra

    @classmethod
    def adjust_payload(cls, payload, kwargs):
        if kwargs.get("smart_duration"):
            payload["duration"] = -1  # 智能时长，duration 控件值不发送
        return payload


_WAN_COMMON_INPUTS = {
    "generate_audio": _bool_input(True, "生成原生音频（默认开）。"),
    "watermark": _WATERMARK,
    "reference_video_urls": _text_input(
        "参考视频公网地址，每行一个。站点不接受 data URI。", True),
    "reference_audio_urls": _text_input(
        "参考音频公网地址，每行一个。", True),
}
_HAPPY_INPUTS = {
    **_WAN_COMMON_INPUTS,
    "smart_duration": _bool_input(
        True, "智能时长（默认开）：打开时 duration 控件不发送，由服务端决定长度。"),
    "reference_task_type": _enum_input(
        ["auto", "reference", "edit", "extend"], "auto",
        "参考任务类型。edit 需参考视频+adaptive+智能时长；"
        "extend 只接受参考视频且 ratio=adaptive。"),
    "output_format": _enum_input(["mp4", "mov"], "mp4", "输出格式。"),
    "return_last_frame": _bool_input(False, "同时返回尾帧。"),
}
_WAN30_INPUTS = {
    **_WAN_COMMON_INPUTS,
    "smart_duration": _bool_input(
        False, "智能时长：打开时 duration 控件不发送，由服务端决定长度。"),
    "platform_seed": _int_input(-1, -1, 2147483647, "平台 seed，-1 = 不传。"),
    "prompt_extend": _bool_input(
        False, "提示词智能扩写。填了 file_url/link_url 时必须打开。"),
    "file_url": _text_input("可选文件公网地址，与 link_url 二选一。"),
    "link_url": _text_input("可选链接公网地址，与 file_url 二选一。"),
}
_HAPPY_RATIOS = ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
_WAN30_RATIOS = ["adaptive", "16:9", "4:3", "1:1", "3:4", "9:16"]


class _HappyWanBase(_WanBase):
    IS_HAPPY = True
    MAX_REF_IMAGES = 50
    MAX_REF_VIDEOS = 10
    MAX_REF_AUDIOS = 10
    EXTRA_INPUTS = _HAPPY_INPUTS
    PROMPT_TOOLTIP = "视频描述，上限 25000 字。接了素材时可留空；不接素材时必填。"


class XHCYHappyWan(_HappyWanBase):
    NODE_ID = "xhcy_happywan"
    OUTPUT_PREFIX = "xhcy_happywan"
    DESCRIPTION = "XHCY AI · HappyWan（文生/首尾帧/参考，480P/720P/1080P，2–45 秒）"
    for _k, _v in _spec("happywan", ["480P", "720P", "1080P"], (2, 45), 25000,
                        _HAPPY_RATIOS, "1080P", default_ratio="adaptive").items():
        locals()[_k] = _v


class XHCYHappyWanPrime(_HappyWanBase):
    NODE_ID = "xhcy_happywan_prime"
    OUTPUT_PREFIX = "xhcy_happywan_prime"
    DESCRIPTION = "XHCY AI · HappyWan Prime（文生/首尾帧/参考，480P/720P/1080P，2–45 秒）"
    for _k, _v in _spec("happywan-prime", ["480P", "720P", "1080P"], (2, 45),
                        25000, _HAPPY_RATIOS, "1080P",
                        default_ratio="adaptive").items():
        locals()[_k] = _v


class _Wan30Base(_WanBase):
    IS_HAPPY = False
    MAX_REF_IMAGES = 10
    MAX_REF_VIDEOS = 5
    MAX_REF_AUDIOS = 5
    EXTRA_INPUTS = _WAN30_INPUTS
    PROMPT_TOOLTIP = "视频描述，上限 20000 字。接了素材时可留空；不接素材时必填。"


class XHCYWan30Video(_Wan30Base):
    NODE_ID = "xhcy_wan30_video"
    OUTPUT_PREFIX = "xhcy_wan30_video"
    DESCRIPTION = "XHCY AI · Wan 3.0 Video（文生/首尾帧/参考，480P/720P/1080P，2–30 秒）"
    for _k, _v in _spec("wan3.0-video", ["480P", "720P", "1080P"], (2, 30),
                        20000, _WAN30_RATIOS, "1080P",
                        default_ratio="adaptive").items():
        locals()[_k] = _v


class XHCYWan30VideoPrime(_Wan30Base):
    NODE_ID = "xhcy_wan30_video_prime"
    OUTPUT_PREFIX = "xhcy_wan30_video_prime"
    DESCRIPTION = "XHCY AI · Wan 3.0 Video Prime（文生/首尾帧/参考，480P/720P/1080P，2–30 秒）"
    for _k, _v in _spec("wan3.0-video-prime", ["480P", "720P", "1080P"], (2, 30),
                        20000, _WAN30_RATIOS, "1080P",
                        default_ratio="adaptive").items():
        locals()[_k] = _v


_CLASSES = [
    XHCYKling45Preview,
    XHCYKling40,
    XHCYKling40Flash,
    XHCYHappyWan,
    XHCYHappyWanPrime,
    XHCYWan30Video,
    XHCYWan30VideoPrime,
]

NODE_CLASS_MAPPINGS = {cls.NODE_ID: cls for cls in _CLASSES}
NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_kling_45_preview": "XHCY Kling 4.5 Preview",
    "xhcy_kling_40": "XHCY Kling Video 4.0",
    "xhcy_kling_40_flash": "XHCY Kling Video 4.0 Flash",
    "xhcy_happywan": "XHCY HappyWan",
    "xhcy_happywan_prime": "XHCY HappyWan Prime",
    "xhcy_wan30_video": "XHCY Wan 3.0 Video",
    "xhcy_wan30_video_prime": "XHCY Wan 3.0 Video Prime",
}
