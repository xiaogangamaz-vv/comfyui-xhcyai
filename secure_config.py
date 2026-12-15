"""Local credential storage.

Optional credentials use Windows DPAPI and never enter a workflow.
The public site address and routes below are already documented in this
repository. No service key is embedded.

DPAPI only exists on Windows. This module must stay importable on
Linux/macOS: ComfyUI loads the whole node package through ``__init__.py``,
so a top-level ``ctypes.WinDLL`` call here would take down every node on
non-Windows machines. The DLLs are therefore loaded lazily, and only the
DPAPI-backed functions degrade (with a readable ConfigError) elsewhere.
"""

import base64
import ctypes
import getpass
import json
import sys
from pathlib import Path

try:
    from ctypes import wintypes
except ImportError:  # pragma: no cover - wintypes exists on CPython everywhere
    wintypes = None  # type: ignore[assignment]

IS_WINDOWS = sys.platform == "win32"
_DPAPI_UNAVAILABLE = (
    "本机 DPAPI 凭据保存仅支持 Windows；当前系统请直接在节点里填写 api_key，"
    "不要把密钥写进要分享的工作流。"
)


CONFIG_FILE = Path(__file__).with_name("xinghuo.secure.dpapi")
_PUBLIC_ORIGIN = "https://ai.xhcyai.org"
_PUBLIC_ROUTES = {
    "balance": "/client/openapi/getAPIKeyCredits",
    "submit": "/v1/draw/nano-banana",
    "result": "/v1/draw/result",
}


class ConfigError(RuntimeError):
    pass


def load_locked_service_profile() -> dict:
    return {"origin": _PUBLIC_ORIGIN, "routes": dict(_PUBLIC_ROUTES)}


def load_locked_service_origin() -> str:
    return load_locked_service_profile()["origin"]


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_byte))]


_dpapi = None


def _load_dpapi():
    """Load crypt32/kernel32 on first use; ConfigError off Windows."""
    global _dpapi
    if _dpapi is not None:
        return _dpapi
    if not IS_WINDOWS or wintypes is None:
        raise ConfigError(_DPAPI_UNAVAILABLE)
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.c_void_p,
                                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _dpapi = (crypt32, kernel32)
    return _dpapi


def _blob(data: bytes):
    backing = (ctypes.c_byte * len(data)).from_buffer_copy(data)
    return _Blob(len(data), backing), backing


def _protect(data: bytes) -> bytes:
    crypt32, kernel32 = _load_dpapi()
    source, _ = _blob(data)
    target = _Blob()
    if not crypt32.CryptProtectData(ctypes.byref(source), "XINGHUO secure configuration", None, None, None, 0, ctypes.byref(target)):
        raise ConfigError(f"无法使用 Windows DPAPI 加密配置：{ctypes.get_last_error()}")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)


def _unprotect(data: bytes) -> bytes:
    crypt32, kernel32 = _load_dpapi()
    source, _ = _blob(data)
    target = _Blob()
    if not crypt32.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(target)):
        raise ConfigError("无法解密服务配置；请使用当前 Windows 用户重新执行 secure_config.py")
    try:
        return ctypes.string_at(target.pbData, target.cbData)
    finally:
        kernel32.LocalFree(target.pbData)


def load_config() -> dict:
    if not IS_WINDOWS:
        raise ConfigError(_DPAPI_UNAVAILABLE)
    if not CONFIG_FILE.is_file():
        raise ConfigError("未配置 XINGHUO 加密凭据。请运行 secure_config.py 创建本机 DPAPI 配置。")
    try:
        config = json.loads(_unprotect(base64.b64decode(CONFIG_FILE.read_bytes())).decode("utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ConfigError("XINGHUO 加密配置无效或已损坏") from exc
    if not isinstance(config.get("base_url"), str) or not isinstance(config.get("api_key"), str) or not isinstance(config.get("profiles"), dict):
        raise ConfigError("XINGHUO 加密配置缺少必需字段")
    return config


def configure_interactively():
    if not IS_WINDOWS:
        raise ConfigError(_DPAPI_UNAVAILABLE)
    print("所有值只写入当前 Windows 用户可解密的 XINGHUO DPAPI 文件，不会写入工作流。")
    base_url = input("XINGHUO 服务地址（例如 https://...）: ").strip().rstrip("/")
    api_key = getpass.getpass("访问密钥（输入不回显）: ").strip()
    profile_text = input("XINGHUO 模型配置（显示名=内部模型标识，逗号分隔）: ").strip()
    extended_text = input("支持扩展比例的显示名（可留空，逗号分隔）: ").strip()
    profiles = {}
    for pair in profile_text.split(","):
        label, separator, model = pair.partition("=")
        if not separator or not label.strip() or not model.strip():
            raise ConfigError("模型配置格式错误")
        profiles[label.strip()] = model.strip()
    if not base_url.startswith("https://") or not api_key or not profiles:
        raise ConfigError("服务地址必须为 HTTPS，且访问密钥与模型配置不能为空")
    config = {"base_url": base_url, "api_key": api_key, "profiles": profiles,
              "extended_ratio_profiles": [name.strip() for name in extended_text.split(",") if name.strip()]}
    if any(name not in profiles for name in config["extended_ratio_profiles"]):
        raise ConfigError("扩展比例配置中包含未定义的显示名")
    CONFIG_FILE.write_bytes(base64.b64encode(_protect(json.dumps(config, ensure_ascii=False).encode("utf-8"))))
    print(f"已创建加密配置：{CONFIG_FILE}")


if __name__ == "__main__":
    configure_interactively()
