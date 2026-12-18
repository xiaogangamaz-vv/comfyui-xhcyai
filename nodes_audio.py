"""XHCY AI audio nodes — TTS / voice design / voice clone / ASR / voice list.

接口（站点 /v1 下，2026-12-15 按平台音频文档核对，异步 2026-12-18 补）：
    POST /v1/t2a_v2          speech-2.8-hd / speech-2.8-turbo，同步 <10000 字符
    POST /v1/t2a_async_v2    同上，异步 ≤50000 字符，创建时计费
    GET  /v1/query/t2a_async_query_v2?task_id=   查询，拿到 file_id 后
    GET  /v1/files/content?file_id=              下载结果（查询/下载不再收费）
    POST /v1/voice_design    prompt + preview_text -> voice_id + trial_audio
    POST /v1/files/upload    purpose=voice_clone -> file_id
    POST /v1/voice_clone     file_id + voice_id（+试听 text/model）
    POST /v1/speech_to_text  multipart file + model=Speech-to-Text
    POST /v1/get_voice       voice_type=all
合成返回的音频是 hex 字符串（data.audio）；试听同理（trial_audio）。
"""

from __future__ import annotations

import base64
import io
import os
import subprocess
import tarfile
import time
import uuid
import wave
import zipfile

import numpy as np
import torch

try:
    import folder_paths  # type: ignore
except ImportError:
    folder_paths = None  # type: ignore

try:
    from .xhcy_client import DEFAULT_BASE_URL, XHCYClient, XHCYError
    from .xhcy_credentials import resolve_credentials
    from .nodes_settings import settings_credentials
    from .xhcy_video_base import _ffmpeg_exe
except ImportError:  # 允许单文件直接运行调试
    from xhcy_client import DEFAULT_BASE_URL, XHCYClient, XHCYError  # type: ignore
    from xhcy_credentials import resolve_credentials  # type: ignore
    from nodes_settings import settings_credentials  # type: ignore
    from xhcy_video_base import _ffmpeg_exe  # type: ignore


def _output_dir() -> str:
    if folder_paths is not None:
        try:
            return folder_paths.get_output_directory()
        except Exception:
            pass
    return os.getcwd()


def decode_audio_payload(value) -> bytes:
    """hex / base64 / data-URI 三种形态都认；认不出就原样报错。"""
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    text = str(value or "").strip()
    if not text:
        raise XHCYError("返回里没有音频数据")
    if text.startswith("data:") and "," in text:
        text = text.split(",", 1)[1]
    compact = "".join(text.split())
    if len(compact) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in compact):
        try:
            return bytes.fromhex(compact)
        except ValueError:
            pass
    try:
        return base64.b64decode(compact, validate=True)
    except Exception as exc:
        raise XHCYError("返回的音频数据既不是 hex 也不是 base64，无法解码") from exc


def audio_bytes_to_comfy(raw: bytes, prefix: str):
    """音频字节 -> (ComfyUI AUDIO, 落盘路径)。用 ffmpeg 转 wav 再读 PCM。"""
    os.makedirs(_output_dir(), exist_ok=True)
    stem = f"{prefix}_{uuid.uuid4().hex[:8]}"
    src = os.path.join(_output_dir(), stem + ".mp3")
    with open(src, "wb") as handle:
        handle.write(raw)
    wav_path = os.path.join(_output_dir(), stem + ".wav")
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        raise XHCYError(
            f"音频已保存到 {src}，但本机找不到 ffmpeg，无法转成 AUDIO 输出。"
            "请安装 ffmpeg 后重试。"
        )
    proc = subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-i", src, "-ac", "1", wav_path],
        capture_output=True, text=True,
    )
    if proc.returncode != 0 or not os.path.exists(wav_path):
        raise XHCYError(f"音频转码失败（文件已保存到 {src}）：{proc.stderr.strip()[:300]}")
    with wave.open(wav_path, "rb") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        frames = handle.readframes(handle.getnframes())
    if width != 2:
        raise XHCYError(f"转码后采样宽度异常：{width}")
    pcm = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    waveform = torch.from_numpy(pcm.reshape(-1, channels).T.copy()).unsqueeze(0)
    return {"waveform": waveform, "sample_rate": rate}, src


def comfy_audio_to_wav_bytes(audio) -> bytes:
    if not isinstance(audio, dict) or audio.get("waveform") is None:
        raise XHCYError("音频输入格式无法识别，需要 ComfyUI 的 AUDIO 输入")
    waveform = audio["waveform"]
    rate = int(audio.get("sample_rate") or 44100)
    data = waveform.detach().cpu().numpy() if hasattr(waveform, "detach") else np.asarray(waveform)
    if data.ndim == 3:
        data = data[0]
    if data.ndim == 1:
        data = data[np.newaxis, :]
    channels = min(data.shape[0], 2)
    pcm = (np.clip(data[:channels], -1.0, 1.0) * 32767.0).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(pcm.tobytes())
    return buffer.getvalue()


_AUDIO_SUFFIXES = (".mp3", ".wav", ".flac", ".m4a", ".ogg", ".opus", ".aac")


def unwrap_audio_archive(raw: bytes) -> bytes:
    """异步下载结果若是 tar/zip 打包，取里面第一个音频成员；否则原样返回。

    站点契约只说「下载结果文件」，没声明容器形态。裸音频直通，
    打包形态在这里解开，避免把已计费的长文本卡在转码一步。
    """
    if zipfile.is_zipfile(io.BytesIO(raw)):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for name in archive.namelist():
                if name.lower().endswith(_AUDIO_SUFFIXES):
                    return archive.read(name)
        raise XHCYError("异步合成下载的是 zip 包，但里面没有音频文件")
    try:
        with tarfile.open(fileobj=io.BytesIO(raw)) as archive:
            for member in archive.getmembers():
                if member.isfile() and member.name.lower().endswith(_AUDIO_SUFFIXES):
                    extracted = archive.extractfile(member)
                    if extracted is not None:
                        return extracted.read()
    except tarfile.TarError:
        return raw
    return raw


def _check_base_resp(result: dict, context: str) -> None:
    base = result.get("base_resp") if isinstance(result, dict) else None
    if isinstance(base, dict):
        code = base.get("status_code")
        if code not in (None, 0, "0"):
            raise XHCYError(f"{context}失败：站点返回 status_code={code}")


def _common_inputs() -> dict:
    return {
        "api_key": ("STRING", {"default": "", "defaultInput": True,
                               "tooltip": "XHCY AI 访问密钥。每个节点单独填。"}),
        "base_url": ("STRING", {"default": DEFAULT_BASE_URL,
                                "tooltip": "站点地址，一般不用改。"}),
    }


class XHCYTTS:
    """speech-2.8-hd / turbo 同步语音合成。"""

    CATEGORY = "XHCY/Audio"
    RETURN_TYPES = ("AUDIO", "STRING", "STRING")
    RETURN_NAMES = ("audio", "status", "saved_path")
    FUNCTION = "synthesize"
    DESCRIPTION = "XHCY AI · 语音合成（speech-2.8-hd / turbo）"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "text": ("STRING", {"multiline": True, "default": "",
                                "tooltip": "要合成的文本。同步 <10000 字符；异步长文本 ≤50000 字符。"}),
            "mode": (["sync", "async"], {"default": "sync",
                     "tooltip": "sync 同步（<10000 字符）；async 异步长文本（≤50000 字符，创建任务时计费，节点轮询到出文件后自动下载。任务创建后失败不自动退字符费）。"}),
            "model": (["speech-2.8-hd", "speech-2.8-turbo"], {"default": "speech-2.8-hd"}),
            "voice_id": ("STRING", {"default": "",
                                    "tooltip": "音色 ID：系统音色（音色列表节点查）、设计或复刻得到的 voice_id。"}),
            "speed": ("FLOAT", {"default": 1.0, "min": 0.5, "max": 2.0, "step": 0.05,
                                "tooltip": "语速，1.0 为原速。"}),
            "vol": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 10.0, "step": 0.1,
                              "tooltip": "音量，1.0 为默认。"}),
            "pitch": ("INT", {"default": 0, "min": -12, "max": 12,
                              "tooltip": "音调偏移（半音），0 为原调。"}),
            "max_poll_attempts": ("INT", {"default": 180, "min": 1, "max": 2000,
                                          "tooltip": "异步模式最多查询多少次结果（同步不用）。"}),
            "poll_interval": ("INT", {"default": 5, "min": 1, "max": 60,
                                      "tooltip": "异步模式每次查询之间等几秒（同步不用）。"}),
            **_common_inputs(),
        }, "optional": {
            "settings": ("XHCY_SETTINGS",
                         {"tooltip": "可选：连 XHCY API Settings 节点，api_key 留空时用那里的。"}),
        }}

    def synthesize(self, text, model, voice_id, speed, vol, pitch,
                   api_key, base_url=DEFAULT_BASE_URL, settings=None,
                   mode="sync", max_poll_attempts=180, poll_interval=5):
        text = (text or "").strip()
        if not text:
            raise XHCYError("合成文本不能为空")
        if mode == "async":
            if len(text) > 50000:
                raise XHCYError(
                    f"异步合成文本上限 50000 字符，当前 {len(text)}。请分段合成。")
        elif len(text) >= 10000:
            raise XHCYError(
                f"同步合成文本需少于 10000 字符，当前 {len(text)}。"
                "长文本请把 mode 切到 async（≤50000 字符），或分段合成。")
        voice_id = (voice_id or "").strip()
        if not voice_id:
            raise XHCYError("请填写 voice_id（可用「XHCY 音色列表」节点查询系统音色）")
        api_key, base_url = settings_credentials(settings, api_key, base_url)
        api_key, base_url = resolve_credentials(api_key, base_url)
        voice_setting: dict = {"voice_id": voice_id}
        if float(speed) != 1.0:
            voice_setting["speed"] = float(speed)
        if float(vol) != 1.0:
            voice_setting["vol"] = float(vol)
        if int(pitch) != 0:
            voice_setting["pitch"] = int(pitch)
        client = XHCYClient(api_key, base_url)
        if mode == "async":
            return self._synthesize_async(
                client, model, text, voice_id, voice_setting,
                max_poll_attempts, poll_interval)
        result = client.tts({
            "model": model, "text": text, "stream": False,
            "voice_setting": voice_setting,
            "audio_setting": {"format": "mp3"},
        })
        _check_base_resp(result, "语音合成")
        data = result.get("data") or {}
        raw = decode_audio_payload(data.get("audio") if isinstance(data, dict) else None)
        audio, path = audio_bytes_to_comfy(raw, "xhcy_tts")
        usage = (result.get("extra_info") or {}).get("usage_characters")
        status = f"XHCY 语音合成成功\n模型：{model}\n音色：{voice_id}\n文件：{path}"
        if usage is not None:
            status += f"\n计费字符：{usage}"
        return (audio, status, path)

    def _synthesize_async(self, client, model, text, voice_id, voice_setting,
                          max_poll_attempts, poll_interval):
        created = client.tts_async_create({
            "model": model, "text": text,
            "voice_setting": voice_setting,
            "audio_setting": {"format": "mp3"},
        })
        _check_base_resp(created, "异步语音合成创建")
        task_id = created.get("task_id")
        if task_id in (None, ""):
            raise XHCYError(
                "异步语音合成创建返回里没有 task_id，无法查询结果。"
                "创建时已可能计费，请先到站点核对，不要立刻重复提交。")
        attempts = max(1, int(max_poll_attempts))
        interval = max(1, int(poll_interval))
        last_status = ""
        file_id = created.get("file_id")
        for attempt in range(attempts):
            if file_id not in (None, ""):
                break
            if attempt:
                time.sleep(interval)
            queried = client.tts_async_query(task_id)
            _check_base_resp(queried, "异步语音合成查询")
            last_status = str(queried.get("status") or last_status)
            file_id = queried.get("file_id")
        if file_id in (None, ""):
            raise XHCYError(
                f"异步语音合成等待超时：已查询 {attempts} 次，最后状态："
                f"{last_status or '未知'}。任务 {task_id} 已创建（创建时计费），"
                "不要重复提交同一文本；稍后可在站点核对该任务。")
        raw = unwrap_audio_archive(client.download_file_content(file_id))
        audio, path = audio_bytes_to_comfy(raw, "xhcy_tts_async")
        status = (f"XHCY 异步语音合成成功\n模型：{model}\n音色：{voice_id}\n"
                  f"任务：{task_id}\n文件：{path}")
        usage = created.get("usage_characters")
        if usage is not None:
            status += f"\n计费字符：{usage}"
        return (audio, status, path)


class XHCYVoiceDesign:
    """音色设计：描述 + 试听文本 -> voice_id + 试听音频。"""

    CATEGORY = "XHCY/Audio"
    RETURN_TYPES = ("STRING", "AUDIO", "STRING")
    RETURN_NAMES = ("voice_id", "trial_audio", "status")
    FUNCTION = "design"
    DESCRIPTION = "XHCY AI · 音色设计（描述生成新音色）"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "prompt": ("STRING", {"multiline": True, "default": "",
                                  "tooltip": "音色描述，例如：温柔的年轻女声，语速适中。"}),
            "preview_text": ("STRING", {"multiline": True, "default": "",
                                        "tooltip": "试听文本，按字符计试听费。"}),
            **_common_inputs(),
        }, "optional": {
            "settings": ("XHCY_SETTINGS",
                         {"tooltip": "可选：连 XHCY API Settings 节点，api_key 留空时用那里的。"}),
        }}

    def design(self, prompt, preview_text, api_key, base_url=DEFAULT_BASE_URL, settings=None):
        if not (prompt or "").strip() or not (preview_text or "").strip():
            raise XHCYError("音色描述和试听文本都不能为空")
        api_key, base_url = settings_credentials(settings, api_key, base_url)
        api_key, base_url = resolve_credentials(api_key, base_url)
        client = XHCYClient(api_key, base_url)
        result = client.voice_design(
            {"prompt": prompt.strip(), "preview_text": preview_text.strip()})
        _check_base_resp(result, "音色设计")
        voice_id = str(result.get("voice_id") or "").strip()
        if not voice_id:
            raise XHCYError("音色设计返回里没有 voice_id")
        raw = decode_audio_payload(result.get("trial_audio"))
        audio, path = audio_bytes_to_comfy(raw, "xhcy_voice_design")
        status = (f"XHCY 音色设计成功\nvoice_id：{voice_id}\n试听文件：{path}\n"
                  "把 voice_id 填到语音合成节点即可使用（首次合成收音色费）。")
        return (voice_id, audio, status)


class XHCYVoiceClone:
    """快速复刻：参考音频 + 自定义 voice_id。"""

    CATEGORY = "XHCY/Audio"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("voice_id", "status")
    FUNCTION = "clone"
    DESCRIPTION = "XHCY AI · 音色复刻（参考音频克隆音色）"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "audio": ("AUDIO", {"tooltip": "参考音频（建议 10 秒以上清晰人声，不超过 20MB）。"}),
            "voice_id": ("STRING", {"default": "",
                                    "tooltip": "给新音色起的 ID（字母开头，8–256 位）。"}),
            "preview_text": ("STRING", {"multiline": True, "default": "",
                                        "tooltip": "可选试听文本；填了会按所选合成模型收试听费。"}),
            "model": (["speech-2.8-hd", "speech-2.8-turbo"], {"default": "speech-2.8-hd",
                       "tooltip": "试听用的合成模型（不填试听文本时不用）。"}),
            **_common_inputs(),
        }, "optional": {
            "settings": ("XHCY_SETTINGS",
                         {"tooltip": "可选：连 XHCY API Settings 节点，api_key 留空时用那里的。"}),
        }}

    def clone(self, audio, voice_id, preview_text, model,
              api_key, base_url=DEFAULT_BASE_URL, settings=None):
        voice_id = (voice_id or "").strip()
        if not voice_id:
            raise XHCYError("请给新音色填写 voice_id")
        raw = comfy_audio_to_wav_bytes(audio)
        if len(raw) > 20 * 1024 * 1024:
            raise XHCYError("参考音频超过 20MB，请剪短后再连接")
        api_key, base_url = settings_credentials(settings, api_key, base_url)
        api_key, base_url = resolve_credentials(api_key, base_url)
        client = XHCYClient(api_key, base_url)
        uploaded = client.upload_audio_file("clone.wav", raw, "voice_clone")
        _check_base_resp(uploaded, "参考音频上传")
        file_id = ((uploaded.get("file") or {}).get("file_id")
                   if isinstance(uploaded.get("file"), dict) else None)
        if file_id is None:
            raise XHCYError("上传返回里没有 file_id")
        payload: dict = {"file_id": file_id, "voice_id": voice_id}
        if (preview_text or "").strip():
            payload["text"] = preview_text.strip()
            payload["model"] = model
        result = client.voice_clone(payload)
        _check_base_resp(result, "音色复刻")
        demo = result.get("demo_audio") or ""
        status = f"XHCY 音色复刻成功\nvoice_id：{voice_id}"
        if demo:
            status += f"\n试听：{demo}"
        status += "\n把 voice_id 填到语音合成节点即可使用（首次合成收音色费）。"
        return (voice_id, status)


class XHCYASR:
    """Speech-to-Text 语音识别。"""

    CATEGORY = "XHCY/Audio"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("text", "status")
    FUNCTION = "transcribe"
    DESCRIPTION = "XHCY AI · 语音识别（Speech-to-Text）"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "audio": ("AUDIO", {"tooltip": "要识别的音频（不超过 50MB）。"}),
            "response_format": (["json", "verbose_json", "srt", "vtt"],
                                {"default": "json"}),
            **_common_inputs(),
        }, "optional": {
            "settings": ("XHCY_SETTINGS",
                         {"tooltip": "可选：连 XHCY API Settings 节点，api_key 留空时用那里的。"}),
        }}

    def transcribe(self, audio, response_format, api_key, base_url=DEFAULT_BASE_URL, settings=None):
        raw = comfy_audio_to_wav_bytes(audio)
        if len(raw) > 50 * 1024 * 1024:
            raise XHCYError("音频超过 50MB，请剪短后再连接")
        api_key, base_url = settings_credentials(settings, api_key, base_url)
        api_key, base_url = resolve_credentials(api_key, base_url)
        client = XHCYClient(api_key, base_url)
        result = client.asr("audio.wav", raw, response_format)
        _check_base_resp(result, "语音识别")
        text = result.get("text")
        if text is None:
            text = result.get("data") or ""
            if not isinstance(text, str):
                text = str(text)
        duration = result.get("duration")
        status = "XHCY 语音识别成功"
        if duration is not None:
            status += f"\n音频时长：{duration} 秒"
        return (str(text), status)


class XHCYVoiceList:
    """音色列表：系统音色 + 自己设计/复刻的音色。"""

    CATEGORY = "XHCY/Audio"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("voices",)
    FUNCTION = "list_voices"
    DESCRIPTION = "XHCY AI · 音色列表（查 voice_id）"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "voice_type": (["all", "system", "voice_cloning", "voice_generation"],
                           {"default": "all"}),
            **_common_inputs(),
        }, "optional": {
            "settings": ("XHCY_SETTINGS",
                         {"tooltip": "可选：连 XHCY API Settings 节点，api_key 留空时用那里的。"}),
        }}

    def list_voices(self, voice_type, api_key, base_url=DEFAULT_BASE_URL, settings=None):
        api_key, base_url = settings_credentials(settings, api_key, base_url)
        api_key, base_url = resolve_credentials(api_key, base_url)
        client = XHCYClient(api_key, base_url)
        result = client.get_voice(voice_type)
        _check_base_resp(result, "音色列表查询")
        lines = []
        for key, label in (("system_voice", "系统音色"),
                           ("voice_cloning", "复刻音色"),
                           ("voice_generation", "设计音色")):
            entries = result.get(key) or []
            if not entries:
                continue
            lines.append(f"【{label}】")
            for entry in entries:
                if isinstance(entry, dict):
                    vid = entry.get("voice_id") or ""
                    name = entry.get("voice_name") or entry.get("name") or ""
                    lines.append(f"{vid}" + (f"（{name}）" if name else ""))
                else:
                    lines.append(str(entry))
        return ("\n".join(lines) or "没有查到音色",)


NODE_CLASS_MAPPINGS = {
    "xhcy_tts": XHCYTTS,
    "xhcy_voice_design": XHCYVoiceDesign,
    "xhcy_voice_clone": XHCYVoiceClone,
    "xhcy_asr": XHCYASR,
    "xhcy_voice_list": XHCYVoiceList,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_tts": "XHCY 语音合成 TTS（speech-2.8）",
    "xhcy_voice_design": "XHCY 音色设计",
    "xhcy_voice_clone": "XHCY 音色复刻",
    "xhcy_asr": "XHCY 语音识别 ASR",
    "xhcy_voice_list": "XHCY 音色列表",
}
