"""XHCY AI image node — Nano Banana family.

一个节点覆盖文生图与多图参考：不接参考图就是文生图，接 image1~image16 就是多图参考。
各变体支持的画幅和档位不同，选错时节点会在提交前说明。
"""

from __future__ import annotations

try:
    from .xhcy_client import XHCYError
    from .xhcy_image_base import XHCYImageBase
except ImportError:  # allow running this file standalone for debugging
    from xhcy_client import XHCYError  # type: ignore
    from xhcy_image_base import XHCYImageBase  # type: ignore


# 画幅候选（取各模型声明过的并集；auto 交给服务端）
# 后面四个比例只为 nano-banana-2 与 gemini-nano-banana-2.1 预留。
# 站点尚未开放，选中后在提交前停下，不会发出请求。
# nano-banana-pro 与 gemini-2.5-flash-image 不接受它们，也不会换模。
_OFFICIAL_ASPECT_RATIOS = [
    "auto", "1:1", "2:3", "3:2", "3:4", "4:3",
    "4:5", "5:4", "9:16", "16:9", "21:9",
]
_PENDING_ASPECT_RATIOS = ("1:4", "4:1", "1:8", "8:1")
_PENDING_ASPECT_MODELS = ("nano-banana-2", "gemini-nano-banana-2.1")
_ASPECT_RATIOS = list(_OFFICIAL_ASPECT_RATIOS) + list(_PENDING_ASPECT_RATIOS)

# nano-banana-2、gemini-nano-banana-2.1、nano-banana-pro
# 都用 aspect_ratio + image_size 表达输出，1K / 2K / 4K 三档全部生效。
_IMAGE_SIZES = ["1K", "2K", "4K"]

# ---------------------------------------------------------------- #
# 各模型真正能用的 (画幅, 档位) -> 像素
# ---------------------------------------------------------------- #

# ── 比例 + 档位 ──
#   · nano-banana-2、gemini-nano-banana-2.1、nano-banana-pro
#     非 auto 提交 aspect_ratio + image_size，不再把 pro 折成像素 size。
#   · auto 只传 image_size，不传 aspect_ratio
#     （传 auto 可能被 aspect_ratio_not_supported 拒），
#     也不再折成 size=1024x1024。
#   · 覆盖 auto + 10 种常用比 × 1K / 2K / 4K。
#     不再用下面仅 1K 的像素表判断 nano-banana-pro「不支持」。
#   · 控件选了 nano-banana-pro 就必须提交 pro；解析失败直接报错，不静默换模。
#
# 服务器直连源站实测（每张都下载图片读 PNG / JPEG 头）：
#   nano-banana-2          aspect 9:16 + 4K -> 3072x5504
#   nano-banana-2          aspect 16:9 + 2K -> 2752x1536
#   gemini-nano-banana-2.1 aspect 9:16 + 4K -> 3072x5504
#   gemini-nano-banana-2.1 aspect 2:3  + 2K -> 1696x2528
#   gemini-2.5-flash-image size  1344x768   -> 1344x768；传 2048x2048 被 400 拒
#
# 只能吃像素框的变体（gemini-2.5-flash-image），白名单是 Gemini 官方 10 个 1K 框。
_GEMINI_10_BOXES = {
    ("1:1", "1K"): "1024x1024",
    ("2:3", "1K"): "848x1264",
    ("3:2", "1K"): "1264x848",
    ("3:4", "1K"): "896x1200",
    ("4:3", "1K"): "1200x896",
    ("4:5", "1K"): "928x1152",
    ("5:4", "1K"): "1152x928",
    ("9:16", "1K"): "768x1344",
    ("16:9", "1K"): "1344x768",
    ("21:9", "1K"): "1536x672",
}

# 走 aspect 形式的变体不进这张表（resolve_size 会提前返回「比例@档位」）。
# nano-banana-pro 同样走比例+档位，不能再用这张仅 1K 的表判定不支持。
_MODEL_SIZES = {
    "gemini-2.5-flash-image": _GEMINI_10_BOXES,
}

# 兼容基类的老字段：任一变体支持的最大像素集合
_SIZE_MAP = dict(_GEMINI_10_BOXES)


class XHCYNanoBanana(XHCYImageBase):
    """Nano Banana family — text-to-image and multi-reference in one node."""

    # 2026-12-15 按 GET /api/public-models 对账：
    #   gemini-2.5-flash-image 已不在公开清单里。原始 ID 仍留在下拉值中，
    #   避免旧工作流被改成别的模型；运行时在提交前停下并要求重选，
    #   不静默换模（与语言节点的下线处理一致）。
    # 更早已移除：
    #   nano-banana-fast —— HTTP 503「no available channel」，站点没有可用渠道
    #   nano-banana      —— HTTP 400「upstream provider rejected the request」
    DELISTED_MODELS = ("gemini-2.5-flash-image",)
    VARIANT_MODELS = [
        "gemini-2.5-flash-image",
        "nano-banana-2",
        "nano-banana-pro",
        "gemini-nano-banana-2.1",
        "gemini-nano-banana-3",
    ]

    MODEL_TOOLTIP = (
        "按比例 + 档位提交（不再用 1K 像素框判断 nano-banana-pro）：\n"
        "· nano-banana-2 —— 10 种比例 × 1K / 2K / 4K。"
        "实测 9:16+4K 出 3072x5504，16:9+2K 出 2752x1536\n"
        "· gemini-nano-banana-2.1 —— 同样 10 种比例 × 1K / 2K / 4K，"
        "另有 google_search / image_search 开关与 thinking_level（minimal/high）\n"
        "· nano-banana-pro —— 同样 10 种比例 × 1K / 2K / 4K。"
        "非 auto 提交 aspect_ratio + image_size；auto 只传 image_size。"
        "选 2K/4K 仍提交 nano-banana-pro，不会自动换成 nano-banana-2\n"
        "· gemini-nano-banana-3 —— 10 种比例 × 1K / 2K / 4K / 8K，支持 mask 局部重绘（接 mask + 1 张参考图）、custom_size 自定义像素、task=svg_layering 图层分解\n"
        "· gemini-2.5-flash-image —— 已下线（2026-12-15 核对），选中后不会提交，请重选其它变体"
    )

    RATIOS = _ASPECT_RATIOS
    RESOLUTIONS = _IMAGE_SIZES
    SIZE_FIELD = "image_size"
    SIZE_MAP = _SIZE_MAP
    # 走「比例 + 档位」形式的变体：站点直接把这两个字段交给上游。
    # 覆盖 auto + 10 种常用比 × 1K / 2K / 4K，不再用 _GEMINI_10_BOXES 判断 pro。
    # 非 auto 发 aspect_ratio + image_size；auto 只发 image_size
    # （传 auto 可能被 aspect_ratio_not_supported 拒）。
    # nano-banana-2 放在前面，gemini-2.5-flash-image 做不到时仍优先回退到它。
    ASPECT_PARAM_MODELS = [
        "nano-banana-2",
        "gemini-nano-banana-2.1",
        "nano-banana-pro",
        "gemini-nano-banana-3",
    ]
    # NB3 独有：8K 档、mask 局部重绘（2026-12-13 真调用验证白=编辑区）、
    # thinking_level / background / output_format（站点声明；透明效果以实际返回为准）。
    RESOLUTION_LIMITS = {"gemini-nano-banana-3": ["1K", "2K", "4K", "8K"]}
    MASK_MODELS = ("gemini-nano-banana-3",)
    EXTRA_INPUTS = {
        "thinking_level": (
            ["auto", "minimal", "medium", "high"], "auto",
            "思考等级。仅 gemini-nano-banana-3（minimal/medium/high）与 "
            "gemini-nano-banana-2.1（minimal/high）支持；auto 不传。",
        ),
        "background": (
            ["auto", "opaque", "transparent"], "auto",
            "背景。仅 gemini-nano-banana-3 支持；transparent 透明效果以实际返回为准，"
            "下游 IMAGE 张量不含 alpha，透明图看落盘 PNG。",
        ),
        "output_format": (
            ["auto", "png", "jpeg"], "auto",
            "输出格式。仅 gemini-nano-banana-3 支持（png/jpeg）；auto 不传。",
        ),
        "google_search": (
            ["auto", "true", "false"], "auto",
            "Google 联网搜索。仅 gemini-nano-banana-2.1 支持，开启不另收费；"
            "auto 不传，true 开启，false 明确关闭。",
        ),
        "image_search": (
            ["auto", "true", "false"], "auto",
            "Google 识图搜索。仅 gemini-nano-banana-2.1 支持，开启不另收费；"
            "auto 不传，true 开启，false 明确关闭。",
        ),
        "task": (
            ["auto", "svg_layering"], "auto",
            "任务模式。仅 gemini-nano-banana-3 支持：svg_layering = 同步多图层分解，"
            "返回分层 SVG（svg_text 输出 + 落盘 .svg）加一张 PNG 预览（image 输出）；"
            "auto 不传，普通生图。",
        ),
    }
    EXTRA_STRING_INPUTS = {
        "custom_size": (
            "自定义像素尺寸「宽x高」，例如 1600x1200。仅 gemini-nano-banana-3 支持；"
            "填了就只按这个像素框出图，比例/档位控件忽略。留空走比例+档位。"
            "像素面积决定计费档位，大框按大档计。"
        ),
    }
    MODEL_SIZES = _MODEL_SIZES

    DEFAULT_RATIO = "1:1"
    DEFAULT_RESOLUTION = "1K"

    RATIO_TOOLTIP = (
        "画面比例。\n"
        "· 常用 10 种：1:1 2:3 3:2 3:4 4:3 4:5 5:4 9:16 16:9 21:9\n"
        "· nano-banana-pro / nano-banana-2 / gemini-nano-banana-2.1："
        "非 auto 提交 aspect_ratio + image_size；auto 只提交 image_size\n"
        "· gemini-2.5-flash-image 已下线，选中后不会提交，也不会自动换模。\n"
        "选 nano-banana-pro 时不会自动换模；组合无法解析会直接报错。\n"
        "· 1:4、4:1、1:8、8:1 只为 nano-banana-2 与 gemini-nano-banana-2.1 预留，"
        "站点尚未开放。选中后不会提交。"
        "nano-banana-pro 与 gemini-2.5-flash-image 不接受这些比例，也不会换模。"
    )
    RESOLUTION_TOOLTIP = (
        "分辨率档位。\n"
        "· nano-banana-pro / nano-banana-2 / gemini-nano-banana-2.1 —— 1K / 2K / 4K 全开，"
        "按 image_size 提交，不再把 pro 折成像素 size\n"
        "· gemini-2.5-flash-image —— 已下线，选中后不会提交\n"
        "选 nano-banana-pro 时保持 nano-banana-pro，不会因为 2K/4K 自动换成其它模型。"
    )

    REPLY_TYPES = ["async", "sync"]
    DEFAULT_REPLY_TYPE = "async"

    QUALITIES = []          # 本家族传 quality 会 HTTP 400 param_not_supported

    RETURN_TYPES = ("IMAGE", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("image", "response_text", "local_image_paths", "svg_text")

    # 默认用能力最全的变体：10 种比例 × 1K / 2K / 4K
    DEFAULT_MODEL = "nano-banana-2"
    NODE_ID = "xhcy_nano_banana"
    OUTPUT_PREFIX = "xhcy_nano_banana"
    CATEGORY = "XHCY/Image"
    DESCRIPTION = (
        "XHCY AI · Nano Banana 家族：不接参考图 = 文生图，"
        "接 image1~image16 = 多图参考。不同变体的尺寸能力不同，见 model 提示"
    )

    @classmethod
    def resolve_size(cls, aspect_ratio: str, resolution: str, model: str | None = None) -> str:
        """像素框变体的 auto 落到 1024x1024（站点 size 必填）。

        比例+档位变体（含 nano-banana-pro）不折成像素：
        auto 只留给 image_size，不传 aspect_ratio，也不再写成 size=1024x1024。
        预留比例在这里直接拒绝，避免落到基类后被当成已支持的比例发出去。
        """
        if aspect_ratio in _PENDING_ASPECT_RATIOS:
            if model in _PENDING_ASPECT_MODELS:
                raise XHCYError(
                    f"{model} 的画面比例 {aspect_ratio} 已预留，站点尚未开放。"
                    "本次不会提交。"
                )
            name = model or "当前模型"
            raise XHCYError(
                f"{name} 不支持画面比例 {aspect_ratio}。"
                "不会改用其它模型，也不会提交。"
            )
        if aspect_ratio == "auto" and not (model and model in cls.ASPECT_PARAM_MODELS):
            return "1024x1024"
        return super().resolve_size(aspect_ratio, resolution, model)

    @classmethod
    def suggest_models(cls, aspect_ratio: str, resolution: str) -> list[str]:
        """预留比例没有可替换的变体。不能借 pro 或 2.5 的回退把请求发出去。"""
        if aspect_ratio in _PENDING_ASPECT_RATIOS:
            return []
        return [
            m for m in super().suggest_models(aspect_ratio, resolution)
            if m not in cls.DELISTED_MODELS
        ]

    def allows_model_fallback(self, model: str) -> bool:
        """控件选了 nano-banana-pro 就必须提交 pro；已下线模型也不许被
        自动换成其它变体。解析失败直接报错，不静默换模。"""
        return model != "nano-banana-pro" and model not in self.DELISTED_MODELS

    def extra_payload(self, model: str, kwargs: dict) -> dict:
        payload = super().extra_payload(model, kwargs)
        thinking = payload.get("thinking_level")
        if thinking:
            allowed = {
                "gemini-nano-banana-3": ("minimal", "medium", "high"),
                "gemini-nano-banana-2.1": ("minimal", "high"),
            }.get(model, ())
            if thinking not in allowed:
                raise XHCYError(
                    f"模型「{model}」不支持 thinking_level={thinking}，本次不会提交。"
                    "请改回 auto，或换 gemini-nano-banana-3。"
                )
        for name in ("background", "output_format"):
            if name in payload and model != "gemini-nano-banana-3":
                raise XHCYError(
                    f"模型「{model}」不支持 {name}，本次不会提交。"
                    "请改回 auto，或换 gemini-nano-banana-3。"
                )
        for name in ("google_search", "image_search"):
            if name in payload:
                if model != "gemini-nano-banana-2.1":
                    raise XHCYError(
                        f"模型「{model}」不支持 {name}，本次不会提交。"
                        "请改回 auto，或换 gemini-nano-banana-2.1。"
                    )
                # 站点字段是布尔指针：显式 false 与不传不同，原样保留。
                payload[name] = payload[name] == "true"
        if payload.get("background") == "transparent" and payload.get("output_format") == "jpeg":
            raise XHCYError("transparent 背景不能配 jpeg 输出，本次不会提交。请改 png 或 auto。")
        if "task" in payload and model != "gemini-nano-banana-3":
            raise XHCYError(
                f"模型「{model}」不支持 task={payload['task']}（图层分解），本次不会提交。"
                "请改回 auto，或换 gemini-nano-banana-3。"
            )
        return payload

    def custom_size_payload(self, model: str, kwargs: dict) -> str | None:
        parsed = self.parse_custom_size(kwargs.get("custom_size"))
        if parsed is None:
            return None
        if model != "gemini-nano-banana-3":
            raise XHCYError(
                f"模型「{model}」不支持自定义像素尺寸，本次不会提交。"
                "请清空 custom_size，或换 gemini-nano-banana-3。"
            )
        # 站点契约：任意正像素框原样转发，无本地边长/像素上限；
        # 计费按像素面积分档，节点不在这里自设上限拦人。
        return f"{parsed[0]}x{parsed[1]}"

    def generate(self, *args, **kwargs):
        result = super().generate(*args, **kwargs)
        return (*result, getattr(self, "_last_svg_text", ""))

    def guard_request(self, model, aspect_ratio, resolution, quality) -> None:
        if model in self.DELISTED_MODELS:
            raise XHCYError(
                f"模型「{model}」已下线，不在站点当前公开清单中，本次不会提交，"
                "也不会改成其它模型。请把 model 重选为 nano-banana-2、"
                "nano-banana-pro 或 gemini-nano-banana-2.1。"
            )


NODE_CLASS_MAPPINGS = {
    "xhcy_nano_banana": XHCYNanoBanana,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_nano_banana": "XHCY Nano Banana（文生图 / 多图参考）",
}
