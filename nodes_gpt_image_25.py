"""XHCY AI image node — GPT Image 2.5 family.

One node covers the whole family and both modes:

    * no reference image connected -> text-to-image
    * image1..image16 connected    -> multi-reference generation

The shared machinery (reference handling, submission, polling, saving) lives
in xhcy_image_base.XHCYImageBase; this file only declares what is specific to
the gpt-image-2.5 family. Building the next image model should mean copying
this file and editing the constants below.
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_image_base import (
        GPT_EXTRA_INPUTS,
        GPT_EXTRA_INT_INPUTS,
        XHCYImageBase,
        check_gpt_extra_payload,
    )
except ImportError:  # allow running this file standalone for debugging
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_image_base import (  # type: ignore
        GPT_EXTRA_INPUTS,
        GPT_EXTRA_INT_INPUTS,
        XHCYImageBase,
        check_gpt_extra_payload,
    )


_RATIOS = [
    "auto", "1:1", "3:2", "2:3", "4:3", "3:4", "5:4", "4:5",
    "16:9", "9:16", "2:1", "1:2", "21:9", "9:21",
]

_RESOLUTIONS = ["1k", "2k", "4k"]

# 站点 2026-10-25 的 image-contract 版本：
#   基版 gpt-image-2.5 只接受 7 个固定框（混合了 Gemini 框与 1280x720）
#   -flare / -sunburst 是 SizeRange（只查像素范围，不限具体框），保持全表
_GPT25_BASE_SIZES = {
    ("1:1", "1k"): "1024x1024",
    ("9:16", "1k"): "720x1280",
    ("16:9", "1k"): "1280x720",
    ("2:3", "1k"): "848x1264",
    ("3:2", "1k"): "1264x848",
    ("3:4", "1k"): "896x1200",
    ("4:3", "1k"): "1200x896",
}

_MODEL_SIZES = {
    "gpt-image-2.5": _GPT25_BASE_SIZES,
}

# Base variant is documented as 1K-only; the premium variants go to 4K.
# 2.6 两个变体用下面同一张像素表：边长是 16 的倍数，长边不超过 3840，
# 长短边不超过 3:1，像素数在 655360 到 8294400。表里每一档都落在这个范围。
_RESOLUTION_LIMITS = {
    "gpt-image-2.5": ["1k"],
    "gpt-image-2.5-flare": ["1k", "2k", "4k"],
    "gpt-image-2.5-sunburst": ["1k", "2k", "4k"],
    "gpt-image-2.6-flare": ["1k", "2k", "4k"],
    "gpt-image-2.6-sunburst": ["1k", "2k", "4k"],
}

# auto = 不指定。站点登记（2026-12-17 对账）：2.5-flare / 2.5-sunburst /
# 2.6-flare / 2.6-sunburst 的 quality 都含 xhigh / max（ExtendedQuality）；
# 只有基版 gpt-image-2.5 是标准四档，选到 xhigh / max 在提交前停下。
# （此前守卫把 2.6 的 xhigh / max 误拦，与现网契约冲突，1.7.0 修正。）
_QUALITIES = ["auto", "low", "medium", "high", "xhigh", "max"]
_GPT26_MODELS = ("gpt-image-2.6-flare", "gpt-image-2.6-sunburst")
_STANDARD_QUALITY_MODELS = ("gpt-image-2.5",)
_EXTENDED_QUALITIES = {"xhigh", "max"}

# (aspect_ratio, resolution) -> pixel size.
# Constraints baked in: long edge <= 3840, both sides multiples of 16,
# side ratio <= 3:1, total pixels within 655,360 .. 8,294,400.
_SIZE_MAP: dict[tuple[str, str], str] = {
    ("1:1", "1k"): "1024x1024",
    ("1:1", "2k"): "2048x2048",
    ("1:1", "4k"): "2880x2880",
    ("16:9", "1k"): "1280x720",
    ("16:9", "2k"): "2560x1440",
    ("16:9", "4k"): "3840x2160",
    ("9:16", "1k"): "720x1280",
    ("9:16", "2k"): "1440x2560",
    ("9:16", "4k"): "2160x3840",
    ("4:3", "1k"): "1152x864",
    ("4:3", "2k"): "2304x1728",
    ("4:3", "4k"): "3264x2448",
    ("3:4", "1k"): "864x1152",
    ("3:4", "2k"): "1728x2304",
    ("3:4", "4k"): "2448x3264",
    ("3:2", "1k"): "1248x832",
    ("3:2", "2k"): "2496x1664",
    ("3:2", "4k"): "3504x2336",
    ("2:3", "1k"): "832x1248",
    ("2:3", "2k"): "1664x2496",
    ("2:3", "4k"): "2336x3504",
    ("5:4", "1k"): "1120x896",
    ("5:4", "2k"): "2240x1792",
    ("5:4", "4k"): "3200x2560",
    ("4:5", "1k"): "896x1120",
    ("4:5", "2k"): "1792x2240",
    ("4:5", "4k"): "2560x3200",
    ("21:9", "1k"): "1456x624",
    ("21:9", "2k"): "3024x1296",
    ("21:9", "4k"): "3696x1584",
    ("9:21", "1k"): "624x1456",
    ("9:21", "2k"): "1296x3024",
    ("9:21", "4k"): "1584x3696",
    ("2:1", "1k"): "2048x1024",
    ("2:1", "2k"): "2688x1344",
    ("2:1", "4k"): "3840x1920",
    ("1:2", "1k"): "1024x2048",
    ("1:2", "2k"): "1344x2688",
    ("1:2", "4k"): "1920x3840",
}


class XHCYGPTImage25(XHCYImageBase):
    """GPT Image 2.5 family — text-to-image and multi-reference in one node."""

    VARIANT_MODELS = [
        "gpt-image-2.5",
        "gpt-image-2.5-flare",
        "gpt-image-2.5-sunburst",
        "gpt-image-2.6-flare",
        "gpt-image-2.6-sunburst",
    ]

    MODEL_TOOLTIP = (
        "2026-10-29 实测（每张都下载图片量过像素）：\n"
        "· gpt-image-2.5 —— 只出 1K。它按比例出图、忽略具体像素："
        "传 1024x1024 出 1254x1254，传 720x1280 出 940x1672，"
        "传 2048x2048 仍然出 1254x1254。所以只给它 1K 档\n"
        "· gpt-image-2.5-flare —— 14 画幅 × 1K/2K/4K 全开，"
        "实测 3840x2160 出 3840x2160\n"
        "· gpt-image-2.5-sunburst —— 同 -flare，另外画质可到 xhigh / max，"
        "实测 2160x3840 出 2160x3840\n"
        "要 2K / 4K 请选 -flare 或 -sunburst。\n"
        "· gpt-image-2.6-flare / gpt-image-2.6-sunburst —— 同一张 14 画幅像素表。"
        "画幅选 auto 时提交 size=auto。"
        "画质含 xhigh / max，另外有 complexity（规划强度，low / medium / high，"
        "不选时站点默认 high；只 2.6 两个变体支持）。\n"
        "全家族另有 background / output_format / output_compression / moderation，"
        "默认 auto / -1 表示不传。基版 gpt-image-2.5 的画质只到 high，"
        "选 xhigh / max 会在提交前停下，不会发出请求，也不会换成别的模型。"
    )

    RATIOS = _RATIOS
    RESOLUTIONS = _RESOLUTIONS
    SIZE_MAP = _SIZE_MAP
    # 站点 2026-10-25 新契约：逐模型固定框，优先于 SIZE_MAP
    # （基版 7 个框；-flare / -sunburst 走 SizeRange，仍用全表）
    MODEL_SIZES = _MODEL_SIZES
    RESOLUTION_LIMITS = _RESOLUTION_LIMITS

    QUALITIES = _QUALITIES
    # background / output_format / moderation + output_compression：
    # 全家族登记（站点 image-contract）。complexity 只 2.6 两个变体登记，
    # 其它变体选了非 auto 在 extra_payload 里提交前停下。
    EXTRA_INPUTS = {
        **GPT_EXTRA_INPUTS,
        "complexity": (
            ["auto", "low", "medium", "high"], "auto",
            "规划强度。仅 gpt-image-2.6-flare / gpt-image-2.6-sunburst 支持；"
            "auto 不传，站点默认 high。不改变价格。",
        ),
    }
    EXTRA_INT_INPUTS = dict(GPT_EXTRA_INT_INPUTS)
    # 2.6 的 auto 是请求里的字面量 size，不能沿用 2.5「省略 size」的写法。
    LITERAL_AUTO_SIZE_MODELS = _GPT26_MODELS
    # 默认选 -flare：基版只认 2 种尺寸，-flare 是 14 画幅 × 1K/2K/4K 全开
    DEFAULT_MODEL = "gpt-image-2.5-flare"
    DEFAULT_RATIO = "1:1"
    DEFAULT_RESOLUTION = "1k"
    NODE_ID = "xhcy_gpt_image_25"
    OUTPUT_PREFIX = "xhcy_gpt_image_25"
    CATEGORY = "XHCY/Image"
    DESCRIPTION = (
        "XHCY AI · GPT Image 2.5 / 2.6：不接参考图 = 文生图，"
        "接 image1~image16 = 多图参考生成"
    )

    def allows_model_fallback(self, model: str) -> bool:
        """2.6 解析失败时保持所选 ID，不静默换成 2.5。"""
        return model not in _GPT26_MODELS

    def guard_request(self, model, aspect_ratio, resolution, quality) -> None:
        # 只有基版 gpt-image-2.5 是标准四档；-flare / -sunburst / 2.6
        # 站点都登记了 xhigh / max，不要再拦（1.7.0 前守卫把 2.6 误拦）。
        if model not in _STANDARD_QUALITY_MODELS:
            return
        chosen = str(quality or "").strip().lower()
        if chosen not in _EXTENDED_QUALITIES:
            return
        raise XHCYError(
            f"{model} 的画质只接受 auto、low、medium、high。"
            f"当前是「{quality}」，本次不会提交，也不会改成其它模型。"
            "要 xhigh / max 请换 -flare / -sunburst 或 2.6 变体。"
        )

    def extra_payload(self, model: str, kwargs: dict) -> dict:
        payload = super().extra_payload(model, kwargs)
        if "complexity" in payload and model not in _GPT26_MODELS:
            raise XHCYError(
                f"模型「{model}」不支持 complexity，本次不会提交。"
                "请改回 auto，或换 gpt-image-2.6-flare / gpt-image-2.6-sunburst。"
            )
        check_gpt_extra_payload(payload)
        return payload


NODE_CLASS_MAPPINGS = {
    "xhcy_gpt_image_25": XHCYGPTImage25,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_gpt_image_25": "XHCY GPT Image 2.5 / 2.6（文生图 / 多图参考）",
}
