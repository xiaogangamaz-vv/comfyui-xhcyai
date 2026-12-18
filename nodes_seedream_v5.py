"""XHCY AI image node — Seedream 5.0 family.

一个节点覆盖整个家族：

    * 不接参考图          -> 文生图
    * 接 image1..image10  -> 多图参考（主体保持 / 局部改绘 / 多图融合）
    * 图层拆分变体        -> 必须**恰好**接 1 张图，输出 1 张底图 + 最多 16 个图层

参数来源（不是猜的）：
    1. 站点公开的模型能力说明 —— 各变体的档位与参考图上限；
    2. 官方节点里的 ``比例 + 档位 -> 像素`` 映射（1K / 1.5K / 2K，8 种画幅）。
size 传的是像素，该家族按原样交给上游。

变体差异：

    ==================================  ================  ====================
    变体                                档位              参考图上限
    ==================================  ================  ====================
    seedream-v5-flash                   1K / 1.5K / 2K    10
    seedream-v5-pro                     1K / 1.5K / 2K    10
    seedream-v5-flash/layer-decomposition  1K / 1.5K / 2K  1（固定）
    seedream-v5-pro/layer-decomposition    1K / 1.5K / 2K  1（固定）
    ==================================  ================  ====================

注意：图层拆分返回的图层通常带透明通道。落盘的 PNG 保留原始数据，
但传给下游 ComfyUI 节点的张量会统一转成 RGB（ComfyUI IMAGE 类型不含 alpha）。
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_image_base import XHCYImageBase
except ImportError:  # allow running this file standalone for debugging
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_image_base import XHCYImageBase  # type: ignore


_RATIOS = ["auto", "1:1", "4:3", "3:4", "16:9", "9:16", "3:2", "2:3", "21:9"]

_RESOLUTIONS = ["1K", "1.5K", "2K"]

# 与官方节点 _SIZE_MAP_PRO 完全一致
_SIZE_MAP: dict[tuple[str, str], str] = {
    ("1:1", "1K"): "1024x1024", ("4:3", "1K"): "1152x864",
    ("3:4", "1K"): "864x1152", ("16:9", "1K"): "1424x800",
    ("9:16", "1K"): "800x1424", ("3:2", "1K"): "1248x832",
    ("2:3", "1K"): "832x1248", ("21:9", "1K"): "1568x672",
    ("1:1", "1.5K"): "1536x1536", ("4:3", "1.5K"): "1792x1344",
    ("3:4", "1.5K"): "1344x1792", ("16:9", "1.5K"): "2048x1152",
    ("9:16", "1.5K"): "1152x2048", ("3:2", "1.5K"): "1872x1248",
    ("2:3", "1.5K"): "1248x1872", ("21:9", "1.5K"): "2352x1008",
    ("1:1", "2K"): "2048x2048", ("4:3", "2K"): "2368x1776",
    ("3:4", "2K"): "1776x2368", ("16:9", "2K"): "2816x1584",
    ("9:16", "2K"): "1584x2816", ("3:2", "2K"): "2496x1664",
    ("2:3", "2K"): "1664x2496", ("21:9", "2K"): "3136x1344",
}

_ALL_VARIANTS = [
    "seedream-v5-flash",
    "seedream-v5-pro",
    "seedream-v5.5",
    "seedream-v5-flash/layer-decomposition",
    "seedream-v5-pro/layer-decomposition",
]

_RESOLUTION_LIMITS = {name: list(_RESOLUTIONS) for name in _ALL_VARIANTS}
# flash 图层拆分的分辨率另有 auto 档（站点公开说明：auto / 1K / 1.5K / 2K）；
# pro 图层拆分未声明 auto。auto 时不传 size，由站点按输入图决定。
_FLASH_LAYER_MODEL = "seedream-v5-flash/layer-decomposition"
_RESOLUTION_LIMITS[_FLASH_LAYER_MODEL] = ["auto"] + list(_RESOLUTIONS)
# 一次出多张（n 1–10）只对 flash / pro 普通生图开放；
# 图层拆分与 5.5 的 n 固定 1（站点登记）。
_COUNT_MODELS = ("seedream-v5-flash", "seedream-v5-pro")

_LAYER_SUFFIX = "/layer-decomposition"


class XHCYSeedreamV5(XHCYImageBase):
    """Seedream 5.0 family — text-to-image, multi-reference and layer decomposition."""

    VARIANT_MODELS = list(_ALL_VARIANTS)

    MODEL_TOOLTIP = (
        "同一家族的变体。flash 更快；pro 偏向细节与像素级重绘。"
        "带 /layer-decomposition 后缀的两个变体是**图层拆分**："
        "必须且只需接 1 张图，输出 1 张底图加最多 16 个图层。"
        "flash / pro 普通生图可用 count 一次出 1–10 张（按张计费）；"
        "图层拆分与 5.5 的 count 固定 1。flash 图层拆分的分辨率另有 auto 档"
        "（按输入图决定，此时画幅忽略）。"
    )

    # count 上限 10（flash / pro）；图层拆分与 5.5 在 extra_payload 里拦 >1。
    COUNT_MAX = 10

    # 站点给出该家族的参考图上限是 10 张（图层拆分固定 1 张）
    MAX_REFERENCES = 10

    RATIOS = _RATIOS
    RESOLUTIONS = _RESOLUTIONS
    SIZE_MAP = _SIZE_MAP
    RESOLUTION_LIMITS = _RESOLUTION_LIMITS

    QUALITIES = []          # 本家族没有画质档
    # seedream-v5.5 独有（站点合同 2026-11-22）：background/output_format/watermark。
    # 尺寸沿用本节点像素框（均在 5.5 的 921600–8294400 像素与 16:1 比例范围内），
    # 参考图上限 10 张与本节点一致，n 只允许 1。
    EXTRA_INPUTS = {
        "background": (
            ["auto", "opaque", "transparent"], "auto",
            "背景。仅 seedream-v5.5 支持；transparent 不能配 jpeg。",
        ),
        "output_format": (
            ["auto", "png", "jpeg"], "auto",
            "输出格式。仅 seedream-v5.5 支持（png/jpeg）；auto 不传。",
        ),
        "watermark": (
            ["auto", "true", "false"], "auto",
            "水印开关。仅 seedream-v5.5 支持；auto 沿用站点默认。",
        ),
    }
    # 自定义大像素框（站点像素契约，2026-12-18 核对）：
    #   pro / pro 图层拆分：边长 ≤4096、像素 ≤4096x4096
    #   flash / flash 图层拆分：边长 ≤2048、像素 ≤2048x2048
    #   5.5：像素 921600–8294400、比例 1:16–16:1，无单独边长上限
    EXTRA_STRING_INPUTS = {
        "custom_size": (
            "自定义像素尺寸「宽x高」，例如 4096x4096（pro）或 3840x2160（5.5）。"
            "填了就只按这个像素框出图，比例/档位控件忽略；留空走比例+档位。"
            "上限：pro 边长≤4096，flash 边长≤2048，5.5 像素 921600–8294400 且比例≤16:1。"
        ),
    }

    RESOLUTION_TOOLTIP = (
        "分辨率档位，节点会换算成接口要求的像素尺寸。"
        "auto 只对 seedream-v5-flash/layer-decomposition 开放"
        "（按输入图决定，画幅忽略）；其它变体选 auto 会在提交前停下。"
    )

    DEFAULT_MODEL = "seedream-v5-flash"
    DEFAULT_RATIO = "1:1"
    DEFAULT_RESOLUTION = "1K"
    NODE_ID = "xhcy_seedream_v5"
    OUTPUT_PREFIX = "xhcy_seedream_v5"
    CATEGORY = "XHCY/Image"
    DESCRIPTION = (
        "XHCY AI · Seedream 5.0 家族：不接参考图 = 文生图，接 image1~image10 = 多图参考；"
        "layer-decomposition 变体做图层拆分（需接 1 张图）"
    )

    @classmethod
    def resolve_size(cls, aspect_ratio: str, resolution: str, model: str | None = None) -> str:
        # flash 图层拆分的 auto 档：不传 size，画幅一并忽略。
        if resolution == "auto":
            return "auto"
        return super().resolve_size(aspect_ratio, resolution, model)

    def guard_request(self, model, aspect_ratio, resolution, quality) -> None:
        if resolution == "auto" and model != _FLASH_LAYER_MODEL:
            raise XHCYError(
                f"模型「{model}」的分辨率没有 auto 档，本次不会提交。"
                "auto 只对 seedream-v5-flash/layer-decomposition 开放，"
                "请改选 1K / 1.5K / 2K。"
            )

    def extra_payload(self, model: str, kwargs: dict) -> dict:
        count = kwargs.get("count", 1)
        try:
            count = int(count)
        except (TypeError, ValueError):
            count = 1
        if count > 1 and model not in _COUNT_MODELS:
            raise XHCYError(
                f"模型「{model}」一次只能出 1 张（count 固定 1），本次不会提交。"
                "要一次多张请换 seedream-v5-flash 或 seedream-v5-pro，"
                "或把 count 改回 1。"
            )
        payload = super().extra_payload(model, kwargs)
        if payload and model != "seedream-v5.5":
            names = "、".join(payload)
            raise XHCYError(
                f"模型「{model}」不支持 {names}，本次不会提交。"
                "请改回 auto，或换 seedream-v5.5。"
            )
        if payload.get("background") == "transparent" and payload.get("output_format") == "jpeg":
            raise XHCYError("transparent 背景不能配 jpeg 输出，本次不会提交。请改 png 或 auto。")
        if "watermark" in payload:
            payload["watermark"] = payload["watermark"] == "true"
        return payload

    def custom_size_payload(self, model: str, kwargs: dict) -> str | None:
        parsed = self.parse_custom_size(kwargs.get("custom_size"))
        if parsed is None:
            return None
        width, height = parsed
        pixels = width * height
        if model == "seedream-v5.5":
            if not 921600 <= pixels <= 8294400:
                raise XHCYError(
                    f"seedream-v5.5 自定义像素须在 921600–8294400 之间，"
                    f"当前 {width}x{height} = {pixels}。本次不会提交。"
                )
            if max(width, height) > 16 * min(width, height):
                raise XHCYError(
                    f"seedream-v5.5 自定义像素比例须在 1:16–16:1 之间，"
                    f"当前 {width}x{height}。本次不会提交。"
                )
        else:
            cap = 4096 if model.startswith("seedream-v5-pro") else 2048
            if width > cap or height > cap or pixels > cap * cap:
                raise XHCYError(
                    f"模型「{model}」自定义像素边长上限 {cap}、像素上限 {cap}x{cap}，"
                    f"当前 {width}x{height}。本次不会提交。"
                    + ("要更大框请换 seedream-v5-pro。" if cap == 2048 else "")
                )
        return f"{width}x{height}"

    @classmethod
    def check_references(cls, model: str, references: list) -> None:
        # 图层拆分是「一张图进去、一层层出来」，上游只接受单张输入。
        # 与其让它到上游才报错，不如在这里就讲清楚。
        if model.endswith(_LAYER_SUFFIX) and len(references) != 1:
            raise XHCYError(
                "图层拆分（layer-decomposition）需要且只需要 1 张输入图片，"
                f"当前接了 {len(references)} 张。"
                "请把要拆分的图只连到 image1，其余参考图入口留空。"
            )


NODE_CLASS_MAPPINGS = {
    "xhcy_seedream_v5": XHCYSeedreamV5,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_seedream_v5": "XHCY Seedream 5.0 / 5.5（文生图 / 多图参考 / 图层拆分）",
}
