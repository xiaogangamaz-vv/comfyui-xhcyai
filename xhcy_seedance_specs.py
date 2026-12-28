"""Seedance 规格表。

数据来源：站点 ``/api/video/models``（2026-12-28 核对）。

当前模型
--------
    doubao-seedance-2.6        720P / 1080P / 4K       4–30 秒或智能时长
    doubao-seedance-2.6-flash  480P / 720P / 1080P     4–30 秒或智能时长

旧的 2.0 三个变体只保留模型 ID 兼容旧工作流，运行会在提交前停下；
它们的参数表保留，是为了旧工作流打开时控件值仍能校验和显示。
分辨率写法和 H3 不同：Seedance 用 720P 与 4K，不要和 H3 的 768P / 2K 混用。
"""

from __future__ import annotations

CURRENT_MODELS = [
    "doubao-seedance-2.6",
    "doubao-seedance-2.6-flash",
]

LEGACY_MODELS = [
    "doubao-seedance-2-0",
    "doubao-seedance-2-0-fast",
    "doubao-seedance-2-0-mini",
]

# 下拉顺序：当前模型在前，旧 ID 保留在末尾兼容旧工作流。
MODELS = CURRENT_MODELS + LEGACY_MODELS

RESOLUTION_LIMITS = {
    "doubao-seedance-2.6": ["720P", "1080P", "4K"],
    "doubao-seedance-2.6-flash": ["480P", "720P", "1080P"],
    "doubao-seedance-2-0": ["480P", "720P", "1080P", "4K"],
    "doubao-seedance-2-0-fast": ["480P", "720P"],
    "doubao-seedance-2-0-mini": ["480P", "720P"],
}

DURATION_LIMITS = {
    "doubao-seedance-2.6": (4, 30),
    "doubao-seedance-2.6-flash": (4, 30),
    "doubao-seedance-2-0": (4, 15),
    "doubao-seedance-2-0-fast": (4, 15),
    "doubao-seedance-2-0-mini": (4, 15),
}

# 站点 modes：text / first_last_frame / reference。节点靠接了什么素材
# 自动落到对应模式；旧模型已下线，不再声明可用模式。
MODES = {
    "doubao-seedance-2.6": ["text", "first_last_frame", "reference"],
    "doubao-seedance-2.6-flash": ["text", "first_last_frame", "reference"],
}

# 7 种比例（adaptive 由服务端决定）
RATIOS = ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
RATIO_LIMITS = {model: list(RATIOS) for model in MODELS}

DEFAULT_MODEL = "doubao-seedance-2.6"
DEFAULT_RESOLUTION = "720P"
DEFAULT_DURATION = 5
DEFAULT_RATIO = "16:9"

# 节点插槽数取当前模型上限的并集；逐模型上限在 MEDIA_LIMITS 里校验，
# Flash 接超过自己上限的素材会在提交前报错，不会静默丢弃。
MAX_REF_IMAGES = 30
MAX_REF_VIDEOS = 10
MAX_REF_AUDIOS = 10

# 逐模型素材上限。站点字段 reference_audio 在节点基类里对应
# reference_audios；smart_duration 由节点的 smart_duration 开关表达。
MEDIA_LIMITS = {
    "doubao-seedance-2.6": {
        "reference_images": 30,
        "reference_videos": 10,
        "reference_audios": 10,
        "mixed_media": 50,
    },
    "doubao-seedance-2.6-flash": {
        "reference_images": 10,
        "reference_videos": 5,
        "reference_audios": 5,
        "mixed_media": 20,
    },
    "doubao-seedance-2-0": {
        "reference_images": 9,
        "reference_videos": 3,
        "reference_audios": 3,
        "mixed_media": 15,
    },
    "doubao-seedance-2-0-fast": {
        "reference_images": 9,
        "reference_videos": 3,
        "reference_audios": 3,
        "mixed_media": 15,
    },
    "doubao-seedance-2-0-mini": {
        "reference_images": 9,
        "reference_videos": 3,
        "reference_audios": 3,
        "mixed_media": 15,
    },
}

SMART_DURATION_MODELS = set(CURRENT_MODELS)

# 参考视频/音频时长口径来自站点公开文案：单段 2–30 秒、合计不超过
# 30 秒；2.6 支持只传音频。旧模型已下线，不参与这组校验。
REFERENCE_MEDIA_MIN_SECONDS = 2.0
REFERENCE_MEDIA_MAX_SECONDS = 30.0
REFERENCE_MEDIA_TOTAL_SECONDS = 30.0

# 站点 prompt_max
PROMPT_MAX_CHARS = 7000

# 首帧/尾帧（IMAGE），与参考素材互斥
HAS_FRAME_INPUTS = True
