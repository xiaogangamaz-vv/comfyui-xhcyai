"""Reusable base for XHCY video nodes.

Everything shared by the MiniMax H3 nodes lives here: reference-material
handling, submission, task polling, download and saving. A new video node only
declares which materials it accepts and how to build the `content` array.

Measured against the live service:
    POST /v1/video/generations  -> {"status": "queued", "task_id": "..."}
    GET  /v1/video/generations/{task_id} -> queued -> processing -> succeeded,
                                            result URL arrives as content.url
    The result URL is served from the site's own /v1 path and needs the bearer
    token (401 without it) - XHCYClient.download() handles that.
    Reference material is passed as base64 data URIs inside `content`, e.g.
        {"type": "image_url", "role": "first_frame", "image_url": {"url": "<data URI>"}}
    Roles: first_frame / last_frame / reference_image / reference_video / reference_audio
"""

from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import threading
import time
import uuid
import wave

import numpy as np

try:  # provided by ComfyUI
    import folder_paths  # type: ignore
except ImportError:
    folder_paths = None  # type: ignore

try:  # ComfyUI >= 0.3 exposes the official VIDEO type
    from comfy_api.latest import InputImpl as _InputImpl  # type: ignore

    _VideoFromFile = getattr(_InputImpl, "VideoFromFile", None)
except Exception:  # pragma: no cover
    _VideoFromFile = None

try:
    from .xhcy_client import (
        DEFAULT_BASE_URL,
        STATUS_FAILURE,
        STATUS_SUCCESS,
        UPLOAD_WRITE_TIMEOUT_MARK,
        XHCYClient,
        XHCYError,
        extract_failure_reason,
        extract_status,
        extract_task_id,
        extract_video_url,
    )
except ImportError:  # allow running this file standalone for debugging
    from xhcy_client import (  # type: ignore
        DEFAULT_BASE_URL,
        STATUS_FAILURE,
        STATUS_SUCCESS,
        UPLOAD_WRITE_TIMEOUT_MARK,
        XHCYClient,
        XHCYError,
        extract_failure_reason,
        extract_status,
        extract_task_id,
        extract_video_url,
    )

try:
    from .xhcy_credentials import resolve_credentials
except ImportError:  # standalone debugging
    from xhcy_credentials import resolve_credentials  # type: ignore


# ---------------------------------------------------------------------- #
# Reference-material limits
#
# Everything travels as a base64 data URI inside the JSON body, so oversized
# material means a giant request that can blow through the gateway timeout.
# ---------------------------------------------------------------------- #

# 2026-10-18：站点提交视频时会同步等上游建任务。网关大约只等 100 秒，
# 超时返回 524，而站点还可能在后台继续等。素材越大，上游建任务越慢。
# 参考图只在超过长边限制时才缩放。
# 参考素材尽量不降质：只有在超过 2560 长边时才缩放，JPEG 质量 95（肉眼几乎
# 无损）。实测上传不是瓶颈（6 MB 上传 0.84 秒），所以压素材对「提交超时」帮助
# 很小 —— 那 100 秒耗在站点转发上游建任务上，不在上传上。
MAX_MATERIAL_IMAGE_EDGE = 2560
MATERIAL_IMAGE_QUALITY = 95
# 上限按「base64 后不超 Cloudflare 单请求 100 MB」反推：raw×1.34 是实际上传量。
# 现在只对着参考音频判；参考视频一律先压到 REF_VIDEO_COMPRESS_TARGET。
MAX_MATERIAL_BYTES = 48 * 1024 * 1024      # 单个素材，base64 后约 64 MB
MAX_MATERIAL_TOTAL = 60 * 1024 * 1024      # 整个请求，base64 后约 80 MB

# 参考视频的时长限制来自站点上游的硬校验（错误码 2013）：
#   media duration must be between 2 and 15.5 seconds
REF_VIDEO_MIN_SECONDS = 2.0
REF_VIDEO_MAX_SECONDS = 15.5
# 另一条限制看的是合计，不是单段（提交之后才返回拒绝）：
# reference video total duration must not exceed 15 seconds
REF_VIDEO_TOTAL_SECONDS = 15.0
# 上游对参考视频的分辨率有下限，低于 480p 会被直接拒（实测报错原文：
# "The video resolution is too low ... The minimum resolution requirement is 480p"）。
# 用短边判定，竖屏 480x854 也算合格。
REF_VIDEO_MIN_EDGE = 480
# base64 会把体积放大三分之一，太大就会拖死上传：实测 5.5 MB 的参考视频
# 让整包涨到 8.3 MB，站点提交到上游 8 分钟都没传完（context deadline exceeded）。
# 超过阈值先在本机压到这个目标以内再发。
REF_VIDEO_COMPRESS_OVER = 3 * 1024 * 1024
REF_VIDEO_COMPRESS_TARGET = 2 * 1024 * 1024
# 压缩时把长边收在这个范围内——参考视频只需要让模型看清内容与动作
REF_VIDEO_MAX_EDGE = 1280
MAX_VIDEO_BYTES = 512 * 1024 * 1024        # result download cap


def _comfy_manager():
    try:
        import comfy.model_management as manager  # type: ignore
    except Exception:
        return None
    return manager


def check_interrupt() -> None:
    manager = _comfy_manager()
    if manager is not None:
        manager.throw_exception_if_processing_interrupted()


def sleep_interruptible(seconds: float) -> None:
    deadline = time.time() + max(0.0, float(seconds))
    while True:
        check_interrupt()
        remaining = deadline - time.time()
        if remaining <= 0:
            return
        time.sleep(min(0.25, remaining))


def _output_dir() -> str:
    if folder_paths is not None:
        try:
            return folder_paths.get_output_directory()
        except Exception:
            pass
    return os.getcwd()


def _int_param(value, name: str, low: int, high: int) -> int:
    if isinstance(value, bool):
        raise XHCYError(f"{name} 必须是整数")
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise XHCYError(f"{name} 必须是整数") from exc
    if not low <= number <= high:
        raise XHCYError(f"{name} 必须在 {low} 到 {high} 之间")
    return number


# ---------------------------------------------------------------------- #
# Material -> data URI
# ---------------------------------------------------------------------- #

# 素材预算按线程隔离：视频并发多任务同时编码素材时，
# 模块级全局计数会互相清零/串账（误报超限或绕过上限）。
_BUDGET_LOCAL = threading.local()


def reset_material_budget() -> None:
    _BUDGET_LOCAL.used = 0


def _charge_budget(raw: bytes, label: str) -> None:
    _BUDGET_LOCAL.used = getattr(_BUDGET_LOCAL, "used", 0) + len(raw)
    if _BUDGET_LOCAL.used > MAX_MATERIAL_TOTAL:
        raise XHCYError(
            "参考素材总体积过大（超过 %d MiB），请减少素材数量或先压缩"
            % (MAX_MATERIAL_TOTAL // (1024 * 1024))
        )


def image_tensor_to_uri(tensor) -> str:
    """ComfyUI IMAGE tensor -> JPEG data URI."""
    from PIL import Image

    array = (tensor.detach().cpu().numpy() * 255).clip(0, 255).astype(np.uint8)
    if array.ndim == 3 and array.shape[2] == 4:
        image = Image.fromarray(array, "RGBA").convert("RGB")
    elif array.ndim == 3 and array.shape[2] == 3:
        image = Image.fromarray(array, "RGB")
    elif array.ndim == 2:
        image = Image.fromarray(array, "L").convert("RGB")
    else:
        raise XHCYError(f"参考图格式无法识别，shape={getattr(array, 'shape', '?')}")
    if max(image.size) > MAX_MATERIAL_IMAGE_EDGE:
        scale = MAX_MATERIAL_IMAGE_EDGE / max(image.size)
        image = image.resize(
            (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
            Image.Resampling.LANCZOS,
        )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=MATERIAL_IMAGE_QUALITY, optimize=True)
    raw = buffer.getvalue()
    _charge_budget(raw, "参考图")
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def _ffmpeg_exe() -> str:
    """找一个能用�� ffmpeg。ComfyUI 生态里 imageio_ffmpeg 最普遍，优先用它。"""
    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.isfile(exe):
            return exe
    except Exception:
        pass
    try:
        import av  # type: ignore  # noqa: F401
    except Exception:
        pass
    return shutil.which("ffmpeg") or ""


def compress_reference_video(
    raw: bytes, duration: float | None, target_bytes: int = REF_VIDEO_COMPRESS_TARGET
) -> bytes | None:
    """把参考视频压到目标体积以内。压不了就返回 None（调用方决定怎么办）。

    只做「降码率 + 限制长边」，不改时长、不改内容、不改朝向——
    参考视频的作用是让模型看懂动作和场景，不需要原始画质。
    """
    exe = _ffmpeg_exe()
    if not exe:
        return None

    src = None
    dst = None
    try:
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as handle:
            handle.write(raw)
            src = handle.name
        dst = os.path.splitext(src)[0] + "_small.mp4"

        # 目标码率：按秒数分摊，留 15% 余量给容器与音频
        if duration and duration > 0:
            kbps = max(300, int(target_bytes * 8 / duration / 1000 * 0.85))
        else:
            kbps = 2000

        cmd = [
            exe, "-y", "-v", "error",
            "-i", src,
            "-vf",
            f"scale=w='min({REF_VIDEO_MAX_EDGE},iw)':h='min({REF_VIDEO_MAX_EDGE},ih)'"
            ":force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v", "libx264", "-preset", "veryfast",
            "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k",
            "-c:a", "aac", "-b:a", "64k",
            "-movflags", "+faststart",
            dst,
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=180)
        if proc.returncode != 0 or not os.path.isfile(dst):
            return None
        with open(dst, "rb") as handle:
            out = handle.read()
        if not out:
            return None
        return out
    except Exception:
        return None
    finally:
        for path in (src, dst):
            if path and os.path.isfile(path):
                try:
                    os.remove(path)
                except Exception:
                    pass


def video_duration(video) -> float | None:
    """VIDEO 的时长（秒）。元数据缺失就返回 None，别因此误杀素材。"""
    if not hasattr(video, "get_duration"):
        return None
    try:
        value = float(video.get_duration())
    except Exception:
        return None
    return value if value > 0 else None


def check_reference_video_total(
    videos, max_total_seconds: float = REF_VIDEO_TOTAL_SECONDS
) -> None:
    """参考视频的时长按**合计**校验；默认口径为 H3 的 15 秒。

    上游要等提交之后才回这条拒绝，所以先在本机拦掉。Seedance 2.6
    的公开口径是合计不超过 30 秒，由调用方显式传入。
    """
    durations = [value for value in map(video_duration, videos) if value is not None]
    total = sum(durations)
    if total <= max_total_seconds:
        return
    segments = " + ".join("%.1f" % value for value in durations)
    suffix = "（%s）" % segments if len(durations) > 1 else ""
    raise XHCYError(
        "参考视频总时长 %.1f 秒%s，上游要求不超过 %.0f 秒。\n请剪短后再连接。"
        % (total, suffix, max_total_seconds)
    )


def video_input_to_uri(
    video,
    min_seconds: float = REF_VIDEO_MIN_SECONDS,
    max_seconds: float = REF_VIDEO_MAX_SECONDS,
) -> str:
    """ComfyUI VIDEO input -> MP4 data URI."""
    # 站点对参考视频有硬性要求，且只在提交之后才检查，被拒时已经消耗了一次请求。
    # H3 实测报错原文：media duration must be between 2 and 15.5 seconds /
    # media metadata is invalid。先在这里挡掉，用户立刻看到中文原因。
    # Seedance 2.6 的单段口径为 2～30 秒，由调用方显式传入。
    duration = video_duration(video)
    if duration is not None and not (min_seconds <= duration <= max_seconds):
        raise XHCYError(
            "参考视频时长 %.1f 秒，站点只接受 %.0f～%.1f 秒。\n"
            "请先裁剪再连接（可用 ComfyUI 的视频裁剪/截取节点）。"
            % (duration, min_seconds, max_seconds)
        )

    # 分辨率下限：上游会直接拒掉低于 480p 的视频，而它的报错只在提交之后
    # 才回来（还要等重试），所以先在这里拦。用短边判定，竖屏也算。
    try:
        dims = video.get_dimensions() if hasattr(video, "get_dimensions") else None
    except Exception:
        dims = None
    if dims:
        width, height = int(dims[0]), int(dims[1])
        short_edge = min(width, height)
        if short_edge < REF_VIDEO_MIN_EDGE:
            raise XHCYError(
                "参考视频分辨率太低：%d×%d，上游要求至少 480p（短边 ≥ %d）。\n"
                "请换一段清晰一些的视频，或先用超分/放大节点处理再连接。"
                % (width, height, REF_VIDEO_MIN_EDGE)
            )

    source = None
    if hasattr(video, "get_stream_source"):
        try:
            source = video.get_stream_source()
        except Exception:
            source = None
    if source is None:
        source = video

    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
    elif hasattr(source, "read"):
        try:
            source.seek(0)
        except Exception:
            pass
        raw = source.read()
    elif isinstance(source, str) and os.path.isfile(source):
        with open(source, "rb") as handle:
            raw = handle.read()
    else:
        raise XHCYError("无法读取参考视频的内容（不支持的 VIDEO 来源）")

    # 站点只接受 MP4；WebM/AVI 会被上游以 "media metadata is invalid" 拒掉，
    # 而那一步已经是真实请求了。只在能确定格式时提前拦，避免误杀少见封装。
    if raw[:4] == b"\x1a\x45\xdf\xa3":
        raise XHCYError(
            "参考视频是 WebM 格式，站点只接受 MP4（其他封装会被拒：media metadata is invalid）。\n"
            "请先用 MP4 重编码再连接。"
        )
    if raw[:4] == b"RIFF" and raw[8:12] == b"AVI ":
        raise XHCYError(
            "参考视频是 AVI 格式，站点只接受 MP4（其他封装会被拒：media metadata is invalid）。\n"
            "请先用 MP4 重编码再连接。"
        )

    # 体积压到能传得动为止。base64 会把字节数放大到 4/3，实测 5.5 MB 的视频
    # 让整包涨到 8.3 MB，站点提交上游 8 分钟传不完，用户只看到「一直转圈」。
    # 先压后判：原先超过 48 MiB 直接拒，可那些视频能压到 2 MiB，等于白拒。
    original_size = len(raw)
    if original_size > REF_VIDEO_COMPRESS_OVER:
        smaller = compress_reference_video(raw, duration, REF_VIDEO_COMPRESS_TARGET)
        if smaller is not None and len(smaller) < original_size:
            raw = smaller
        elif len(raw) > REF_VIDEO_COMPRESS_TARGET * 2:
            raise XHCYError(
                "参考视频有 %.1f MiB，压缩也压不下来，直接提交很可能在上传阶段超时。\n"
                "请先剪短或降低分辨率再连接（目标 2 MiB 以内）。"
                % (original_size / 1024 / 1024)
            )

    _charge_budget(raw, "参考视频")
    return "data:video/mp4;base64," + base64.b64encode(raw).decode("ascii")


def audio_duration(audio) -> float | None:
    """AUDIO 的时长（秒）。结构不完整时返回 None，交给编码阶段报错。"""
    if not isinstance(audio, dict):
        return None
    waveform = audio.get("waveform")
    rate = audio.get("sample_rate")
    if waveform is None or not rate:
        return None
    try:
        shape = waveform.shape
        samples = int(shape[-1])
        return samples / float(rate) if samples > 0 else None
    except Exception:
        return None


def check_reference_audio_durations(
    audios,
    min_seconds: float,
    max_seconds: float,
    max_total_seconds: float,
) -> None:
    """按单段与合计上限校验参考音频；元数据缺失时不误杀。"""
    durations = [value for value in map(audio_duration, audios) if value is not None]
    for duration in durations:
        if not min_seconds <= duration <= max_seconds:
            raise XHCYError(
                "参考音频时长 %.1f 秒，站点只接受 %.0f～%.0f 秒。\n"
                "请先裁剪再连接。" % (duration, min_seconds, max_seconds)
            )
    total = sum(durations)
    if total > max_total_seconds:
        segments = " + ".join("%.1f" % value for value in durations)
        suffix = "（%s）" % segments if len(durations) > 1 else ""
        raise XHCYError(
            "参考音频总时长 %.1f 秒%s，上游要求不超过 %.0f 秒。\n请剪短后再连接。"
            % (total, suffix, max_total_seconds)
        )


def audio_input_to_uri(audio) -> str:
    """ComfyUI AUDIO input ({"waveform", "sample_rate"}) -> WAV data URI."""
    if not isinstance(audio, dict):
        raise XHCYError("参考音频格式无法识别")
    waveform = audio.get("waveform")
    rate = int(audio.get("sample_rate") or 44100)
    if waveform is None:
        raise XHCYError("参考音频缺少 waveform 数据")

    data = waveform.detach().cpu().numpy() if hasattr(waveform, "detach") else np.asarray(waveform)
    if data.ndim == 1:
        data = data[np.newaxis, :]
    if data.ndim != 2:
        raise XHCYError(f"参考音频维度异常：{data.shape}")

    # 统一成 int16 PCM，声道数不超过 2
    channels = min(data.shape[0], 2)
    samples = np.clip(data[:channels], -1.0, 1.0)
    pcm = (samples * 32767.0).astype("<i2")

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    raw = buffer.getvalue()
    if len(raw) > MAX_MATERIAL_BYTES:
        raise XHCYError(
            "参考音频超过 %d MiB（约 6 分钟 44.1kHz 立体声），请剪短后再连接"
            % (MAX_MATERIAL_BYTES // (1024 * 1024))
        )
    _charge_budget(raw, "参考音频")
    return "data:audio/wav;base64," + base64.b64encode(raw).decode("ascii")


def check_public_media_url(url: str, label: str) -> str:
    """站点对视频/音频素材只接受公网 http(s) 地址（data URI 会被拒）。

    提交前先在本机拦下明显不合格的地址，报错带原文，不静默丢弃。
    """
    from urllib.parse import urlparse

    value = (url or "").strip()
    if value.startswith("data:"):
        raise XHCYError(
            f"{label} 不能填 data URI：站点只接受公网 http/https 地址"
            "（或改填 source_task_id 用平台已有任务）。本次不会提交。"
        )
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in ("http", "https") or not host:
        raise XHCYError(f"{label} 必须是公网 http/https 地址，你填的是：{value or '（空）'}")
    if parsed.username or parsed.password:
        raise XHCYError(f"{label} 不能带账号密码，请填可匿名访问的公网地址。")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise XHCYError(f"{label} 的主机 {host} 不是公网地址，站点拉不到。本次不会提交。")
    return value


def image_batch_uris(batch, label: str) -> list[str]:
    """ComfyUI IMAGE（可为 batch）-> data URI 列表，逐张保留不丢弃。"""
    if batch is None:
        return []
    if not hasattr(batch, "ndim"):
        raise XHCYError(f"{label} 必须是 ComfyUI 的 IMAGE 输入")
    items = batch if batch.ndim == 4 else batch.unsqueeze(0)
    return [image_tensor_to_uri(item) for item in items]


def first_image_uri(batch, label: str) -> str:
    """单图输入：batch 多于 1 张时报错，不静默只取第一张。"""
    uris = image_batch_uris(batch, label)
    if len(uris) != 1:
        raise XHCYError(f"{label} 需要恰好 1 张图，你接了 {len(uris)} 张。本次不会提交。")
    return uris[0]


# ---------------------------------------------------------------------- #
# Base node
# ---------------------------------------------------------------------- #

class XHCYVideoBase:
    """Shared behaviour for every XHCY video node."""

    VARIANT_MODELS: list[str] = []
    RESOLUTION_LIMITS: dict[str, list[str]] = {}
    RATIO_LIMITS: dict[str, list[str]] = {}
    DURATION_LIMITS: dict[str, tuple[int, int]] = {}
    # 各模型的素材数量上限，逐项对齐站点 /api/video/models 返回的 limits。
    # 键名与站点一致：
    #   reference_images / reference_videos / reference_audios   单项上限
    #   mixed_media                                             三项合计上限
    # 值为 0 表示该模型不支持这类素材（例如 MiniMax-H3-Lite 没有参考视频）。
    MEDIA_LIMITS: dict[str, dict[str, int]] = {}
    # 站点 prompt_max：H3 与 Seedance 都是 7000 字符
    PROMPT_MAX_CHARS = 7000
    DEFAULT_MODEL = ""
    DEFAULT_RESOLUTION = "768P"
    DEFAULT_DURATION = 5
    DEFAULT_RATIO = "16:9"
    RESOLUTIONS: list[str] = ["480P", "768P", "1080P", "2K"]
    RATIOS: list[str] = ["adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"]
    PROMPT_TOOLTIP = "视频描述（提示词）。留空会直接报错，不会发出请求。"
    DURATION_TOOLTIP = "时长（秒）。超出所选模型范围时会自动收进合法区间并提示。"
    # 以下开关默认保持老节点行为；新模型按站点 contract 逐项声明：
    # prompt 可选/拒收、ratio 不发送、时长越界直接报错（不静默收进区间）。
    PROMPT_REQUIRED = True
    SEND_RATIO = True
    STRICT_DURATION = False
    DURATION_WIDGET_MAX = 60
    NODE_ID = "xhcy_video_base"
    OUTPUT_PREFIX = "xhcy_video"
    CATEGORY = "XHCY/Video"
    DESCRIPTION = ""

    # 第 4 个输出是本次任务号，可接到超分节点的 source_task_id。
    # 前 3 个插槽顺序固定，不要改名或调换。
    RETURN_TYPES = ("VIDEO", "STRING", "STRING", "STRING")
    RETURN_NAMES = ("video", "status", "video_path", "task_id")
    FUNCTION = "generate"
    OUTPUT_NODE = False

    # ------------------------------------------------------------------ #

    @classmethod
    def all_resolutions(cls) -> list[str]:
        """下拉候选 = 各模型支持项取并集（改 RESOLUTION_LIMITS 即自动同步）。"""
        seen: list[str] = []
        for values in cls.RESOLUTION_LIMITS.values():
            for value in values:
                if value not in seen:
                    seen.append(value)
        return seen or list(cls.RESOLUTIONS)

    @classmethod
    def all_ratios(cls) -> list[str]:
        """下拉候选 = 各模型支持比例取并集。"""
        seen: list[str] = []
        for values in cls.RATIO_LIMITS.values():
            for value in values:
                if value not in seen:
                    seen.append(value)
        return seen or list(cls.RATIOS)

    @classmethod
    def material_inputs(cls) -> dict:
        """素材输入，由子类声明；默认没有。"""
        return {}

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": (
                    "STRING",
                    {"multiline": True, "default": "", "tooltip": cls.PROMPT_TOOLTIP},
                ),
                "model": (
                    list(cls.VARIANT_MODELS),
                    {
                        "default": cls.DEFAULT_MODEL or (cls.VARIANT_MODELS[0] if cls.VARIANT_MODELS else ""),
                        "tooltip": "同一家族的变体，切换即可换模型。",
                    },
                ),
                "api_key": (
                    "STRING",
                    {
                        "default": "",
                        "multiline": False,
                        "defaultInput": True,
                        "tooltip": "XHCY AI 访问密钥。每个节点单独填。",
                    },
                ),
                "resolution": (
                    cls.all_resolutions(),
                    {"default": cls.DEFAULT_RESOLUTION, "tooltip": "输出分辨率，按所选模型自动校验。"},
                ),
                "duration": (
                    "INT",
                    {
                        "default": cls.DEFAULT_DURATION,
                        "min": 1,
                        "max": cls.DURATION_WIDGET_MAX,
                        "tooltip": cls.DURATION_TOOLTIP,
                    },
                ),
                "ratio": (
                    cls.all_ratios(),
                    {"default": cls.DEFAULT_RATIO, "tooltip": "画面比例，adaptive 由服务端决定。"},
                ),
                "seed": (
                    "INT",
                    {
                        "default": 0, "min": 0, "max": 2147483647,
                        "control_after_generate": True,
                        "tooltip": "重抽控制（本地缓存开关，不发给接口）：新建节点默认 randomize，每次 Queue 换 seed 真跑并扣费；切回 fixed 且参数不变时走 ComfyUI 缓存，不重新生成、不扣费（防重复扣费）。平台 seed 参数未核实，所以 seed 不保证同片复现。",
                    },
                ),
                "max_poll_attempts": (
                    "INT",
                    {"default": 120, "min": 1, "max": 600, "tooltip": "最多查询多少次结果。"},
                ),
                "poll_interval": (
                    "INT",
                    {"default": 5, "min": 1, "max": 60, "tooltip": "每次查询之间等几秒。"},
                ),
                "base_url": (
                    "STRING",
                    {
                        "default": DEFAULT_BASE_URL,
                        "multiline": False,
                        "tooltip": "站点地址，一般不用改。",
                    },
                ),
            },
            "optional": {
                **cls.material_inputs(),
                "settings": (
                    "XHCY_SETTINGS",
                    {"tooltip": "可选：连 XHCY API Settings 节点，api_key 留空时用那里的。"},
                ),
            },
        }

    # ------------------------------------------------------------------ #

    @classmethod
    def build_content(cls, prompt: str, kwargs: dict) -> list:
        """由子类实现：组装 content 数组。"""
        return [{"type": "text", "text": prompt}]

    @classmethod
    def build_payload_extra(cls, kwargs: dict) -> dict:
        """子类可覆盖：往提交体里追加平台支持的额外字段。

        默认什么都不加，保证老节点行为不变。
        """
        return {}

    @classmethod
    def validate_media_limits(cls, model: str, content: list) -> None:
        """按站点 limits 校验参考素材数量。

        站点的 limits 是逐模型的：MiniMax-H3 允许 9 图 + 3 视频 + 3 音频、
        合计不超过 12；MiniMax-H3-Lite 干脆没有参考视频这一项。
        这些约束在提交后才由上游拒绝，会白白消耗一次请求，所以在本地先算。
        """
        limits = cls.MEDIA_LIMITS.get(model)
        if not limits:
            return

        counts = {"image": 0, "video": 0, "audio": 0}
        for item in content:
            role = str(item.get("role") or "")
            if not role.startswith("reference_"):
                # first_frame / last_frame / 纯文本不占参考素材配额
                continue
            kind = role[len("reference_"):]
            if kind in counts:
                counts[kind] += 1

        labels = {"image": "参考图", "video": "参考视频", "audio": "参考音频"}
        for kind, key in (
            ("image", "reference_images"),
            ("video", "reference_videos"),
            ("audio", "reference_audios"),
        ):
            cap = limits.get(key)
            if cap is None:
                continue
            if cap == 0 and counts[kind] > 0:
                raise XHCYError(
                    f"{model} 不支持{labels[kind]}。\n"
                    f"请断开 {labels[kind]}的连线，或把 model 换成支持它的变体。"
                )
            if counts[kind] > cap:
                raise XHCYError(
                    f"{model} 最多支持 {cap} 个{labels[kind]}，你接了 {counts[kind]} 个。"
                )

        if limits.get("reference_image_required") and counts["image"] == 0:
            raise XHCYError(
                f"{model} 必须接至少 1 张参考图（reference 模式），当前一张都没接。"
                "本次不会提交。"
            )
        mixed_cap = limits.get("mixed_media")
        total = sum(counts.values())
        if mixed_cap is not None and total > mixed_cap:
            raise XHCYError(
                f"{model} 的参考素材合计最多 {mixed_cap} 个"
                f"（图 {counts['image']} + 视频 {counts['video']} + 音频 {counts['audio']}"
                f" = {total}）。请减少一些再提交。"
            )

    def validate_request(self, prompt, model, resolution, seconds, ratio, kwargs) -> None:
        """子类可覆盖：提交前按 contract 校验组合，非法直接报错、不静默丢弃。"""
        return None

    @classmethod
    def adjust_payload(cls, payload: dict, kwargs: dict) -> dict:
        """子类可覆盖：删改提交体字段（如某模式拒收 ratio 时移除）。"""
        return payload

    def guard_request(self, model) -> None:
        """提交前的最后一道检查。子类在这里拦住已下线等不该发出的请求。"""
        return None

    def generate(self, prompt, model, api_key, resolution, duration, ratio,
                 max_poll_attempts, poll_interval, base_url=DEFAULT_BASE_URL, **kwargs):
        prompt = (prompt or "").strip()
        if not prompt and self.PROMPT_REQUIRED:
            raise XHCYError("提示词（prompt）不能为空")
        try:
            from .nodes_settings import settings_credentials as _settings_credentials
        except ImportError:
            from nodes_settings import settings_credentials as _settings_credentials  # type: ignore
        kwargs.pop("seed", None)  # 本地缓存控制，不进请求体
        api_key, base_url = _settings_credentials(kwargs.pop("settings", None), api_key, base_url)
        api_key, base_url = resolve_credentials(api_key, base_url)

        # 站点 prompt_max = 7000，超了会被上游拒，先在本地挡掉
        if self.PROMPT_MAX_CHARS and len(prompt) > self.PROMPT_MAX_CHARS:
            raise XHCYError(
                "提示词太长：%d 字，上限 %d 字（站点 prompt_max）。\n"
                "请精简后再提交。" % (len(prompt), self.PROMPT_MAX_CHARS)
            )

        if self.VARIANT_MODELS and model not in self.VARIANT_MODELS:
            raise XHCYError(f"未知的模型：{model}")
        self.guard_request(model)

        allowed_res = self.RESOLUTION_LIMITS.get(model, self.RESOLUTIONS)
        if resolution not in allowed_res:
            raise XHCYError(f"{model} 不支持 {resolution}；可选：{'、'.join(allowed_res)}")
        allowed_ratio = self.RATIO_LIMITS.get(model, self.RATIOS)
        if self.SEND_RATIO and ratio not in allowed_ratio:
            raise XHCYError(f"{model} 不支持 {ratio} 比例；可选：{'、'.join(allowed_ratio)}")

        low, high = self.DURATION_LIMITS.get(model, (1, 15))
        # 控件允许填 1~15 秒，但各模型下限不同（H3 最少 4 秒、Max 最少 5 秒、
        # Lite 最少 1 秒）。填到范围外时自动收进合法区间并提示，而不是直接报错，
        # 省掉用户一次白跑。
        requested = _int_param(duration, "时长（秒）", 1, max(60, high, self.DURATION_WIDGET_MAX))
        if self.STRICT_DURATION and not low <= requested <= high:
            raise XHCYError(
                f"{model} 时长必须在 {low}～{high} 秒之间，你填了 {requested} 秒。本次不会提交。"
            )
        seconds = min(max(requested, low), high)
        duration_note = ""
        if seconds != requested:
            duration_note = (
                f"\n时长已自动调整：{requested} 秒 → {seconds} 秒（{model} 支持 {low}～{high} 秒）"
            )
        attempts = _int_param(max_poll_attempts, "最大查询次数", 1, 600)
        interval = _int_param(poll_interval, "查询间隔", 1, 60)

        self.validate_request(prompt, model, resolution, seconds, ratio, kwargs)
        check_interrupt()
        reset_material_budget()
        content = self.build_content(prompt, kwargs)
        self.validate_media_limits(model, content)

        client = XHCYClient(api_key, base_url)
        payload = {
            "model": model,
            "resolution": resolution,
            "duration": seconds,
            "content": content,
            **self.build_payload_extra(kwargs),
            # 让站点把「提交上游」放到后台，请求立刻返回任务号。
            # 带参考素材的请求要等站点把几十 MB 转发给上游建任务，实测会超过
            # Cloudflare 固定的 100 秒上限（返回 524，任务却可能已经建好）。
            # 站点没有这个字段的旧版本会忽略它，行为不变。
            "async": True,
        }
        if self.SEND_RATIO:
            payload["ratio"] = ratio
        payload = self.adjust_payload(payload, kwargs)
        payload["async"] = True

        check_interrupt()
        started_at = time.time()
        try:
            first = client.submit_video(payload)
        except XHCYError as exc:
            first = self._recover_after_gateway_timeout(client, model, started_at, exc)
        status = extract_status(first)
        if status in STATUS_FAILURE:
            raise XHCYError(f"提交失败：{extract_failure_reason(first) or '服务端未给出原因'}")

        task_id = extract_task_id(first)
        if not task_id:
            raise XHCYError("服务端没有返回任务 ID，无法查询视频结果")

        result = self._wait_for_video(client, task_id, attempts, interval)
        video_url = extract_video_url(result)
        if not video_url:
            raise XHCYError("任务已完成，但返回里没有找到视频地址")

        raw = client.media_bytes(video_url, task_id=task_id, kind="video", max_bytes=MAX_VIDEO_BYTES)
        path = self._save_video(raw, task_id)

        summary = (
            f"XHCY 视频生成成功\n"
            f"节点：{self.NODE_ID}\n"
            f"模型：{model}\n"
            f"规格：{resolution} · {payload.get('duration', seconds)} 秒 · {payload.get('ratio', '—')}{duration_note}\n"
            f"任务：{task_id}\n"
            f"文件：{path}"
        )
        return (self._video_object(path), summary, path, task_id)

    # ------------------------------------------------------------------ #

    @staticmethod
    def _video_object(path: str):
        if _VideoFromFile is None:
            return None
        try:
            return _VideoFromFile(path)
        except Exception:
            return None

    # 网关大约只等 100 秒，超时会返回 524，任务可能仍在后台继续。
    # 这时回任务列表把可能已建好的任务找回来。列表按密钥隔离，再加上时间窗口和模型名。
    _TIMEOUT_HINTS = ("http 524", "超时", "timeout", "timed out")

    @classmethod
    def _recover_after_gateway_timeout(cls, client: XHCYClient, model: str,
                                       started_at: float, exc: Exception) -> dict:
        message = str(exc)
        # 上传写出超时不是网关 524。请求体可能已经进了网关，
        # 再去任务列表里捞一条同模型任务，或提示用户立刻重提，都可能重复提交。
        # 保持原来的上传错误，不再提交。
        if UPLOAD_WRITE_TIMEOUT_MARK in message:
            raise exc
        lowered = message.lower()
        # 409 幂等冲突 = 平台已收下这次提交，同样去任务列表找回，
        # 而不是让用户重复提交（会再扣一次）。
        if "idempotency" not in lowered and not any(
            hint in lowered for hint in cls._TIMEOUT_HINTS
        ):
            raise exc

        print("[XHCY] 提交遇到网关超时，正在任务列表里查找可能已创建的任务…")
        for _ in range(4):
            sleep_interruptible(8)
            check_interrupt()
            try:
                listing = client.list_video_tasks(page=1, size=10)
            except XHCYError:
                continue
            items = listing.get("items")
            if not isinstance(items, list):
                data = listing.get("data")
                items = data if isinstance(data, list) else []
            candidates = []
            for item in items:
                if not isinstance(item, dict):
                    continue
                if str(item.get("model") or "") != model:
                    continue
                created = item.get("created_at")
                if not isinstance(created, (int, float)) or created < started_at - 15:
                    continue
                task_id = item.get("task_id") or item.get("id")
                if task_id:
                    candidates.append(item)
            if len(candidates) == 1:
                item = candidates[0]
                task_id = item.get("task_id") or item.get("id")
                print("[XHCY] 已找回任务 %s（状态 %s）" % (task_id, item.get("status")))
                return {"task_id": str(task_id), "status": item.get("status") or "queued"}
            if len(candidates) > 1:
                # 并发同模型多任务时按时间窗捞会串任务（拿到兄弟任务的视频）。
                # 宁可明示失败也不猜：把候选 task_id 全列出来让用户去站点对。
                ids = "、".join(
                    str(c.get("task_id") or c.get("id")) for c in candidates
                )
                raise XHCYError(
                    "提交结果无法确认，且任务列表里同模型、时间窗内有多个候选任务"
                    f"（{ids}），无法判断哪个是这次的，为避免串任务已停下。\n"
                    "这次提交可能已被平台收下并扣费，不要重复提交；"
                    "请到站点的任务列表按上面的 task_id 查看成片。"
                ) from exc

        raise XHCYError(
            "提交时网关超时（HTTP 524，Cloudflare 等待上限约 100 秒），"
            "任务列表里也没找到这次提交的任务。\n"
            "这通常是参考素材太大或太多，站点转发给上游建任务超过了 100 秒。\n"
            "建议：\n"
            "  1) 减少参考素材，尤其是参考视频，或把参考视频剪短；\n"
            "  2) 分辨率先降到 768P 再试一次；\n"
            "  3) 过几分钟到站点的任务列表看看，任务可能已经在后台生成好了。"
        ) from exc

    @staticmethod
    def _wait_for_video(client: XHCYClient, task_id: str, attempts: int, interval: int,
                        poll_fn=None) -> dict:
        """等任务完成。poll_fn 用于超分这类查询路径不同的接口，不传就查生成任务。"""
        last_status = "处理中"
        for _ in range(attempts):
            sleep_interruptible(interval)
            check_interrupt()
            current = XHCYVideoBase._poll_with_retry(client, task_id, poll_fn=poll_fn)
            status = extract_status(current)
            if status:
                last_status = status
            if status in STATUS_SUCCESS:
                return current
            if status in STATUS_FAILURE:
                # 带上任务号：站点只透传一句兜底文案，完整原因得按任务号去
                # 站点任务列表里看，没有任务号就只能靠时间戳猜哪一跑。
                raise XHCYError(
                    "生成失败：%s（任务 %s，状态 %s）"
                    % (extract_failure_reason(current) or "服务端未给出原因", task_id, status)
                )
            if not status and extract_video_url(current):
                return current
        if last_status == "submitted":
            # 站点已经收下请求，但上游还没建出任务。这是上游排队或临时故障
            # （实测上游会直接回 502 Bad Gateway），不是请求本身有问题。
            # 说清楚比只报「等待超时」有用：用户知道该等、该重试，而不是改素材。
            raise XHCYError(
                "等待超时（已查询 %d 次）。任务一直停在「已提交」：站点已经收到请求，"
                "但上游还没有接受建任务。\n"
                "这通常是上游在排队或临时故障（上游会回 502 Bad Gateway），"
                "和你的提示词、参考素材无关。\n"
                "建议：等 1～2 分钟直接重跑；连续几次都这样，就是上游在故障，等它恢复。"
                % attempts
            )
        raise XHCYError(f"等待超时，已查询 {attempts} 次，最后状态：{last_status}")

    @staticmethod
    def _poll_with_retry(client: XHCYClient, task_id: str, retries: int = 2,
                        poll_fn=None) -> dict:
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                if poll_fn is not None:
                    return poll_fn(task_id)
                return client.poll_video(task_id)
            except XHCYError as exc:
                message = str(exc)
                if "HTTP 401" in message or "HTTP 403" in message or "HTTP 404" in message:
                    raise
                last_error = exc
                if attempt < retries:
                    sleep_interruptible(2)
        raise last_error if last_error else XHCYError("视频结果查询失败")

    @classmethod
    def _save_video(cls, raw: bytes, task_id: str) -> str:
        if not raw:
            raise XHCYError("服务端返回了空的视频内容")
        directory = _output_dir()
        os.makedirs(directory, exist_ok=True)
        safe_id = "".join(ch for ch in task_id if ch.isalnum() or ch in "_-") or uuid.uuid4().hex[:8]
        path = os.path.join(directory, f"{cls.OUTPUT_PREFIX}_{safe_id}.mp4")
        with open(path, "wb") as handle:
            handle.write(raw)
        return path
