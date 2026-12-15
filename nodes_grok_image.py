"""XHCY AI image node — Grok Imagine Image 2.0.

参数来源（站点合同，不是猜的）：
    * 五组精确像素框：1024x1024 / 1536x1024 / 1024x1536 / 1280x720 / 720x1280
    * quality：auto / low / medium / high
    * n：1–10，按张计费
    * background / output_format / aspect_ratio / resolution 会被站点拒绝，不暴露
参考图经 generations 的 image 字段提交（与其它图像节点同一条路）；
该路径尚未真调用验证，报错会原样显示站点返回。
"""

from __future__ import annotations

try:
    from .xhcy_image_base import XHCYImageBase
except ImportError:  # allow running this file standalone for debugging
    from xhcy_image_base import XHCYImageBase  # type: ignore


_SIZE_MAP = {
    ("1:1", "1K"): "1024x1024",
    ("3:2", "1K"): "1536x1024",
    ("2:3", "1K"): "1024x1536",
    ("16:9", "1K"): "1280x720",
    ("9:16", "1K"): "720x1280",
}


class XHCYGrokImage(XHCYImageBase):
    """Grok Imagine Image 2.0 — text-to-image and multi-reference in one node."""

    VARIANT_MODELS = ["grok-imagine-image-2.0"]
    MODEL_TOOLTIP = (
        "grok-imagine-image-2.0：五组精确像素框（见画幅），quality 四档，"
        "一次可生成 1–10 张（count），按张计费。"
    )
    RATIOS = ["1:1", "3:2", "2:3", "16:9", "9:16"]
    RESOLUTIONS = ["1K"]
    SIZE_MAP = _SIZE_MAP
    MODEL_SIZES = {"grok-imagine-image-2.0": _SIZE_MAP}
    QUALITIES = ["auto", "low", "medium", "high"]
    COUNT_MAX = 10
    DEFAULT_MODEL = "grok-imagine-image-2.0"
    DEFAULT_RATIO = "1:1"
    DEFAULT_RESOLUTION = "1K"
    RATIO_TOOLTIP = (
        "画面比例，对应站点精确像素框：1:1=1024x1024、3:2=1536x1024、"
        "2:3=1024x1536、16:9=1280x720、9:16=720x1280。"
    )
    RESOLUTION_TOOLTIP = "该模型只有一组像素框，档位固定 1K。"
    NODE_ID = "xhcy_grok_image"
    OUTPUT_PREFIX = "xhcy_grok_image"
    CATEGORY = "XHCY/Image"
    DESCRIPTION = (
        "XHCY AI · Grok Imagine Image 2.0：不接参考图 = 文生图，"
        "接 image1~image16 = 多图参考；一次最多 10 张"
    )


NODE_CLASS_MAPPINGS = {
    "xhcy_grok_image": XHCYGrokImage,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_grok_image": "XHCY Grok Imagine Image 2.0（文生图 / 多图参考）",
}
