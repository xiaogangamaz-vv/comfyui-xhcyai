"""XHCY AI text / chat node.

语言模型下拉已于 2026-12-15 按
GET https://ai.xhcyai.org/api/public-models 同步。
在 2026-11-24 的清单上补了 gemini-4-hydrogen。
2026-12-18 核对站点公开能力说明：gemini-4-hydrogen 明示文本/图像/音频/视频输入，
接图按多模态消息放行；音频/视频输入与推理强度档位没有公开字段契约，节点不暴露。
gpt-6.2-sol 的看图能力仍没有公开约定，接了图片会在提交前停下，不会改成别的模型。
2026-12-18 补 gpt-6.3-astra（站点公开清单 chat 模型，广场文案明示图文输入）：
进对话下拉末尾并放行接图（image_url 多模态消息）；多模态按平台文案，
未做付费真调用验收，音频/视频输入与推理强度无公开字段契约，节点不暴露。
2026-12-19 补 5 个新对话模型（deepseek-v4.1-flash-1214、gemini-4-argon、
gemini-4-carbon、gemini-4-neon、gpt-6.2-astra，站点公开清单 chat 模型）：
追加下拉末尾不移位旧值。广场文案明示图片/图文输入的
deepseek-v4.1-flash-1214、gemini-4-carbon 放行接图；其余 3 个文案未明示
视觉能力，按 gpt-6.2-sol 同款只进对话、接图提交前阻断明示，不猜。
多模态按平台文案，未做付费真调用验收；音频/视频输入与推理强度
无公开字段契约，节点不暴露。智能分析节点按 1.9.1 同款不新增。
2026-12-28 对账 64 个公开模型：补 claude-fable-5-2、claude-opus-5-6、
claude-sonnet-5-6（公开能力明示图文/vision，放行接图）、
deepseek-v4.1-flash-0910（无文案，接图阻断）；claude-fable-5、-5-1、
claude-opus-5-5 已重新上架解除下线阻断（视觉未明示，接图阻断）；
deepseek-v4-flash 公开清单已无，转已下线保留原 ID 提交前阻断。

这些模型走 OpenAI 兼容的 ``POST /v1/chat/completions``。
一个节点用下拉切换。接了图片时会组装成多模态消息
（``content`` 数组 + data URI）。这条路径只有视觉模型支持；
纯文本模型接了图会被拒绝。

已下线的模型仍以原始 ID 留在下拉值里，避免旧工作流被改成别的模型。
运行时会要求重新选择当前模型。

典型用法：把输出接到文生图 / 文生视频节点的提示词输入，让模型先帮你把想法写细。
"""

from __future__ import annotations

try:
    from .xhcy_client import (
        DEFAULT_BASE_URL,
        XHCYClient,
        XHCYError,
        extract_chat_text,
    )
    from .xhcy_image_base import tensor_to_data_uri
    from .xhcy_credentials import resolve_credentials
except ImportError:  # allow running this file standalone for debugging
    from xhcy_client import (  # type: ignore
        DEFAULT_BASE_URL,
        XHCYClient,
        XHCYError,
        extract_chat_text,
    )
    from xhcy_image_base import tensor_to_data_uri  # type: ignore
    from xhcy_credentials import resolve_credentials  # type: ignore


# 2026-12-15 按 GET https://ai.xhcyai.org/api/public-models 同步。
# gemini-4-hydrogen 公开说明明示图像输入，进对话与分析节点；
# gpt-6.2-sol 看图能力没有公开约定，只进对话节点且接图阻断。
MODEL_LIST = [
    "gemini-3.8-flash",
    "gpt-6.1-sol",
    "kimi-k3.1-pro",
    "gpt-6.2-sol",
    "gemini-4-hydrogen",
    "deepseek-v4.1-flash",
    "deepseek-v4.1-flash-1017",
    "deepseek-v4-pro",
    "gpt-6.3-astra",
    "deepseek-v4.1-flash-1214",
    "gemini-4-argon",
    "gemini-4-carbon",
    "gemini-4-neon",
    "gpt-6.2-astra",
    "claude-fable-5-2",
    "claude-opus-5-6",
    "claude-sonnet-5-6",
    "deepseek-v4.1-flash-0910",
    "claude-fable-5",
    "claude-fable-5-1",
    "claude-opus-5-5",
]
# 广场文案未明示视觉能力的模型：只进对话，接图提交前阻断（同 gpt-6.2-sol）。
TEXT_ONLY_MODELS = (
    "gpt-6.2-sol",
    "gemini-4-argon",
    "gemini-4-neon",
    "gpt-6.2-astra",
    "deepseek-v4.1-flash-0910",
    "claude-fable-5",
    "claude-fable-5-1",
    "claude-opus-5-5",
)

DEFAULT_MODEL = "gemini-3.8-flash"

# 值必须是原始 ID，这样已保存的工作流不会被改成默认模型。
DELISTED_MODEL_IDS = (
    "deepseek-v4-flash",
)


def model_combo_values() -> list[str]:
    values = list(MODEL_LIST)
    for model_id in DELISTED_MODEL_IDS:
        if model_id not in values:
            values.append(model_id)
    return values


def unavailable_model_message(model, current_ids) -> str:
    name = model if isinstance(model, str) and model.strip() else "（空）"
    return (
        f"模型「{name}」已不在当前可用清单中，请重新选择一个当前模型。\n"
        f"当前可用：{' / '.join(current_ids)}"
    )


# 视觉 / 文本按公开模型能力区分，站点清单是最终依据。
_VISION_HINT = (
    "接了图片就会按多模态消息发送（图片转成 data URI 内嵌）。"
    "只有视觉模型支持；纯文本模型接了图会被拒绝。"
    "不在当前清单里的模型会保留原来的 ID，运行前请改选一个当前模型。"
)


class XHCYChat:
    """XHCY text model — chat completion, optionally with an image."""

    CATEGORY = "XHCY/Text"
    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("text", "status")
    FUNCTION = "chat"
    OUTPUT_NODE = False

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "prompt": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "",
                        "tooltip": "你要问模型的内容。留空会直接报错，不会发出请求。",
                    },
                ),
                "model": (
                    model_combo_values(),
                    {
                        "default": DEFAULT_MODEL,
                        "tooltip": (
                            "当前公开的语言 / 对话模型。"
                            "deepseek-v4-flash 不在站点当前公开清单中，"
                            "已按已下线处理：只为旧工作流保留原 ID，选中后提交前"
                            "会停下并要求重选，不会发出请求。"
                            "claude-fable-5-2、claude-opus-5-6、claude-sonnet-5-6 "
                            "按站点公开能力放行接图；claude-fable-5、claude-fable-5-1、"
                            "claude-opus-5-5 已重新上架，视觉能力未明示，接图阻断。"
                            "gpt-6.3-astra、deepseek-v4.1-flash-1214、"
                            "gemini-4-carbon 多模态按平台广场文案放行接图，"
                            "未做付费真调用验收，以实际返回为准。"
                            "gemini-4-argon、gemini-4-neon、gpt-6.2-astra "
                            "广场文案未明示视觉能力，接了图片会在提交前停下。"
                        ),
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
                "system": (
                    "STRING",
                    {
                        "multiline": True,
                        "default": "",
                        "tooltip": "系统提示词（角色设定），可以留空。",
                    },
                ),
                "temperature": (
                    "FLOAT",
                    {
                        "default": 0.7,
                        "min": 0.0,
                        "max": 2.0,
                        "step": 0.05,
                        "tooltip": "随机性。越低越稳定，越高越发散。",
                    },
                ),
                "max_tokens": (
                    "INT",
                    {
                        "default": 0,
                        "min": 0,
                        "max": 65536,
                        "tooltip": "回复长度上限；0 表示不指定，交给服务端默认值。",
                    },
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
                "image": ("IMAGE", {"tooltip": _VISION_HINT}),
            },
        }

    @classmethod
    def VALIDATE_INPUTS(cls, model):
        # 收下任意已保存的模型 ID，避免校验阶段把它判掉或换成默认值。
        # 不在当前清单里的 ID 由 chat() 用中文要求重选。
        return True

    # ------------------------------------------------------------------ #

    def chat(self, prompt, model, api_key, system, temperature, max_tokens,
             base_url=DEFAULT_BASE_URL, **kwargs):
        prompt = (prompt or "").strip()
        if not prompt:
            raise XHCYError("提示词（prompt）不能为空")
        if model not in MODEL_LIST:
            raise XHCYError(unavailable_model_message(model, MODEL_LIST))

        messages: list[dict] = []
        system_text = (system or "").strip()
        if system_text:
            messages.append({"role": "system", "content": system_text})

        batch = kwargs.get("image")
        if batch is not None and model in TEXT_ONLY_MODELS:
            raise XHCYError(
                f"{model} 的看图能力尚未确认，本次不会提交。"
                "请去掉图片后再用这个模型，或改选当前分析节点里的视觉模型。"
            )
        if batch is not None:
            if not hasattr(batch, "ndim"):
                raise XHCYError("image 必须是 ComfyUI 的 IMAGE 输入")
            pieces: list[dict] = [{"type": "text", "text": prompt}]
            items = batch if batch.ndim == 4 else batch.unsqueeze(0)
            for item in items:
                pieces.append(
                    {"type": "image_url", "image_url": {"url": tensor_to_data_uri(item)}}
                )
            messages.append({"role": "user", "content": pieces})
            mode_text = f"多模态（{len(items)} 张图）"
        else:
            messages.append({"role": "user", "content": prompt})
            mode_text = "纯文本"

        payload: dict = {"model": model, "messages": messages}
        if temperature is not None:
            payload["temperature"] = float(temperature)
        if max_tokens:
            payload["max_tokens"] = int(max_tokens)

        api_key, base_url = resolve_credentials(api_key, base_url)
        client = XHCYClient(api_key, base_url)
        response = client.chat(payload)
        text = extract_chat_text(response)
        if not text.strip():
            raise XHCYError("服务端没有返回文本内容")

        usage = response.get("usage")
        usage_text = ""
        if isinstance(usage, dict) and usage:
            usage_text = (
                f"\n用量：输入 {usage.get('prompt_tokens', '-')} / "
                f"输出 {usage.get('completion_tokens', '-')} tokens"
            )
        summary = (
            f"XHCY 对话成功\n"
            f"模式：{mode_text}\n"
            f"模型：{model}\n"
            f"回复长度：{len(text)} 字{usage_text}"
        )
        return (text, summary)


NODE_CLASS_MAPPINGS = {
    "xhcy_chat": XHCYChat,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "xhcy_chat": "XHCY 文本 / 对话（LLM）",
}
