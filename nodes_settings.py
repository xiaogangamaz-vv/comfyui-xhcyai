"""XHCY API Settings node — fill the key once, wire it into every node.

The settings value travels on a wire (custom type XHCY_SETTINGS), so the
key is stored in the workflow JSON of the settings node itself. That is
the same exposure as typing the key into any node: do not share a
workflow that contains your key. On Windows you can instead leave every
api_key empty and save the key once with secure_config.py (DPAPI).
"""

from __future__ import annotations

try:
    from .xhcy_client import DEFAULT_BASE_URL, XHCYError
except ImportError:
    from xhcy_client import DEFAULT_BASE_URL, XHCYError  # type: ignore


def settings_credentials(settings, api_key, base_url):
    """Node-local values win; settings fill the blanks."""
    if isinstance(settings, dict):
        api_key = (api_key or "").strip() or str(settings.get("api_key") or "").strip()
        base = (base_url or "").strip()
        if not base or base == DEFAULT_BASE_URL:
            base_url = str(settings.get("base_url") or "").strip() or base_url
    return api_key, base_url


class XHCYAPISettings:
    CATEGORY = "XHCY"
    RETURN_TYPES = ("XHCY_SETTINGS",)
    RETURN_NAMES = ("settings",)
    FUNCTION = "build"
    DESCRIPTION = "XHCY AI · 全局设置（填一次 key，连到各节点的 settings 输入）"

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {
            "api_key": ("STRING", {"default": "", "defaultInput": True,
                                   "tooltip": "XHCY AI 访问密钥。会保存在工作流里，分享工作流前请删掉。"}),
            "base_url": ("STRING", {"default": DEFAULT_BASE_URL,
                                    "tooltip": "站点地址，一般不用改。"}),
        }}

    def build(self, api_key, base_url=DEFAULT_BASE_URL):
        if not (api_key or "").strip():
            raise XHCYError("请在 API Settings 节点里填写 api_key")
        return ({"api_key": api_key.strip(),
                 "base_url": (base_url or DEFAULT_BASE_URL).strip().rstrip("/")},)


NODE_CLASS_MAPPINGS = {"xhcy_api_settings": XHCYAPISettings}
NODE_DISPLAY_NAME_MAPPINGS = {"xhcy_api_settings": "XHCY API Settings（全局设置）"}
