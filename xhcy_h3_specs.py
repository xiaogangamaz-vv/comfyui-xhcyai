"""MiniMax H3 家族规格表。

数据来源（2026-12-15 核对）：
    * ``GET https://ai.xhcyai.org/api/video/models``
三个 H3 节点（文生 / 首尾帧 / 多模态参考）共用这一份，改参数只需改这里。

站点当前（2026-12-15）的规格：

    MiniMax-H3          480P / 768P / 1080P / 2K    4–30 秒   7 种比例
    MiniMax-H3-Lite     480P / 768P / 1080P / 2K    1–15 秒   4 种比例
    MiniMax-H3-Manju    480P / 768P / 1080P / 2K    1–15 秒   9:16 / 16:9

2026-12-15 对齐：Lite 分辨率放开到 2K，但模式只剩 text/reference
（不再支持首尾帧）；Manju 只有 reference 模式，必须接参考图、不接音频。

相比上一版有两点必须注意：
    * **MiniMax-H3-Max 已下线。** 后端 IsVideoModel 的白名单只有 H3 与
      H3-Lite，继续用 Max 会被直接拒绝（unsupported video model），
      所以它从下拉里移除了。
    * **H3 新增 2K 分辨率**，时长上限也从 15 秒放宽到 30 秒。

另有两条独立能力，走各自的接口，不由本文件的三个节点覆盖，见：
    * 768P→2K 再生成   ``POST /v1/video/regenerations``
    * Context-IR 增强  ``POST /v1/video/context-ir``
"""

from __future__ import annotations

MODELS = ["MiniMax-H3", "MiniMax-H3-Lite", "MiniMax-H3-Manju"]
# 按模式拆分：文生 / 首尾帧 / 参考节点各自只列真能跑的变体
TEXT_MODELS = ["MiniMax-H3", "MiniMax-H3-Lite"]
FRAME_MODELS = ["MiniMax-H3"]
REFERENCE_MODELS = ["MiniMax-H3", "MiniMax-H3-Lite", "MiniMax-H3-Manju"]

_FULL_RATIOS = ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
_LITE_RATIOS = ["adaptive", "16:9", "9:16", "1:1"]

RESOLUTION_LIMITS = {
    "MiniMax-H3": ["480P", "768P", "1080P", "2K"],
    "MiniMax-H3-Lite": ["480P", "768P", "1080P", "2K"],
    "MiniMax-H3-Manju": ["480P", "768P", "1080P", "2K"],
}

DURATION_LIMITS = {
    "MiniMax-H3": (4, 30),
    "MiniMax-H3-Lite": (1, 15),
    "MiniMax-H3-Manju": (1, 15),
}

RATIO_LIMITS = {
    "MiniMax-H3": _FULL_RATIOS,
    "MiniMax-H3-Lite": _LITE_RATIOS,
    "MiniMax-H3-Manju": ["9:16", "16:9"],
}

# 各模型开放的生成模式（仅用于提示；节点按功能拆分）
MODES = {
    "MiniMax-H3": ["text", "first_last_frame", "reference", "regeneration_768p_to_2k", "context_ir"],
    "MiniMax-H3-Lite": ["text", "reference"],
    "MiniMax-H3-Manju": ["reference"],
}

# 素材数量上限（逐项对齐站点 /api/video/models 返回的 limits，2026-10-23 核对）
REFERENCE_LIMITS = {
    "MiniMax-H3": {
        "reference_images": 9,
        "reference_videos": 3,
        "reference_audios": 3,
        "mixed_media": 12,
    },
    "MiniMax-H3-Lite": {
        "reference_images": 9,
        # ⚠️ 站点给 Lite 的 limits 里**没有 reference_videos**——它不支持参考视频。
        # 之前节点对 Lite 也开放了 video1~video3，一接就会被上游拒。
        "reference_videos": 0,
        "reference_audios": 3,
        # 该档的首尾帧工作流要求首尾都给，且音频必须搭配至少一张图
        "first_last_frame_pair_required": 1,
        "audio_requires_image": 1,
    },
    "MiniMax-H3-Manju": {
        "reference_images": 9,
        "reference_videos": 0,
        "reference_audios": 0,
        "reference_image_required": 1,
    },
}

# 站点 prompt_max（两个变体都是 7000）
PROMPT_MAX_CHARS = 7000

# 价格提示（站点公开定价说明，2026-12-17 核对）：MiniMax-H3 超过 15 秒的
# 视频生成，输出与参考素材按对应单价的 2 倍计；再生成与 Context IR
# 不按该倍数。Lite / Manju 上限 15 秒，不触发。
DURATION_TOOLTIP = (
    "时长（秒）。注意计费：MiniMax-H3 超过 15 秒时，输出与参考素材"
    "按对应单价的 2 倍计费（再生成与 Context IR 不按该倍数）。"
    "超出所选模型范围时会自动收进合法区间并提示。"
)

# 下拉候选的兜底值（正常路径由 XHCYVideoBase.all_resolutions() 取并集）
RESOLUTIONS = ["480P", "768P", "1080P", "2K"]
RATIOS = _FULL_RATIOS

DEFAULT_MODEL = "MiniMax-H3"
DEFAULT_RESOLUTION = "768P"
DEFAULT_DURATION = 5
DEFAULT_RATIO = "16:9"
