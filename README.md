# comfyui-xhcyai

XHCY AI（[ai.xhcyai.org](https://ai.xhcyai.org)）的 ComfyUI 节点。

在节点里填写自己的访问密钥，用来调用官方站点。Windows 上密钥也可以只保存在本机（DPAPI），不要写进工作流；Linux/macOS 请直接在节点里填写。

更新后请重启 ComfyUI 并刷新浏览器。随附的前端扩展会在保存工作流和导出 API 格式 JSON 时清空 XHCY 节点直接填写的 `api_key`，包括 API Settings。重新打开后请重新填写，或在 Windows 上通过 `secure_config.py` 配置本机凭据并将生成节点的密钥留空。

执行任务时，手填密钥会发送到 ComfyUI 服务端。请只使用可信服务器，避免用普通文本节点、提示词或备注保存密钥。旧文件、第三方导出工具和服务端历史记录不受此导出保护。分享前请检查文件，已经公开过的密钥应立即撤销并换新。

## 安装

1. 把仓库放到 ComfyUI 的插件目录：

   ```
   ComfyUI/custom_nodes/comfyui-xhcyai/
   ```

2. 安装依赖：

   ```
   pip install -r requirements.txt
   ```

3. 重启 ComfyUI，在节点面板的 **XHCY** 分类里使用。

## 支持的功能

图像、视频、文本各自一个家族一个节点，用下拉里的变体切换。图像节点不接参考图就是文生图，接上参考图就是多图参考。

**图像**

- GPT Image 2、GPT Image 2.5、GPT Image 2.6：文生图 / 多图参考
- Nano Banana：文生图 / 多图参考；NB3 支持 8K 与 mask 局部重绘
- Seedream 5.0 / 5.5：文生图 / 多图参考 / 图层拆分
- Grok Imagine Image 2.0：文生图 / 多图参考，一次最多 10 张

**视频**

- MiniMax H3：文生视频、首尾帧、多模态参考、768P→2K 再生成、提示词增强；含 H3-Lite 与 H3-Manju（漫剧参考）
- magi-2：文生视频、首尾帧、多模态参考
- PixVerse 11 个模型各一个节点：Video（文生/图生/首尾帧/融合/延长/扩图）、肖像动画、对口型、运动控制、多关键帧转场、物业营销、视频音效、主体替换、VibeMV 音乐视频、风格重绘、超分 4K。视频/音频素材填平台任务号或公网地址（站点不接受 data URI），图片可直接接 IMAGE
- Kling 4.5 Preview / Video 4.0 / 4.0 Flash、HappyWan / HappyWan Prime、Wan 3.0 Video / Prime：文生、首尾帧、omni/多模态参考。参考视频填公网地址，图片可直接接 IMAGE
- 音频：语音合成（speech-2.8）、音色设计/复刻、语音识别、音色列表
- 并发提交/收集（图像、视频并行批量；视频默认 4 路）、API Settings 全局设置

示例工作流在 `workflows/` 目录（20 个：文生图、多参考、mask、图像/视频并发批量、视频、TTS/ASR 等），拖进 ComfyUI 即可。图像/视频节点带 seed 重抽控制：新建节点默认 randomize，每次 Queue 真跑扣费；切回 fixed 且参数不变时走缓存不扣费。提交带幂等键，网络重试不会重复扣费。
- Seedance 2.6 / 2.6 Flash：文生、首尾帧、多模态参考（可只接音频），4–30 秒或智能时长；2.6 为 720P/1080P/4K、30 图+10 视频+10 音频，Flash 为 480P/720P/1080P、10 图+5 视频+5 音频。旧 2.0 ID 保留兼容，运行说明已下线
- 视频超分：按任务号或公网视频地址提升分辨率

**文本**

- 文本 / 对话
- 智能分析：按角色产出提示词、分镜或参数建议

各变体支持的分辨率、时长和比例不同。选到当前变体不支持的组合时，节点会在提交前说明。

## 近期更新

- 1.11.0：Seedance 2.6 / Flash 节点复活，含智能时长与并发提交。
- 1.10.0：对话补 4 个新模型，3 个 Claude 重新上架，deepseek-v4-flash 下线。
- 1.9.2：对话补 5 个新模型；导出工作流自动清空 API Key。
- 1.9.1：对话补 gpt-6.3-astra 并放行接图。
- 1.9.0：NB3 自定义尺寸/图层分解、Seedream 大像素框、TTS 异步长文本、hydrogen 接图。
- 1.8.0：新增 PixVerse / Kling / HappyWan / Wan 共 18 个视频节点。
- 1.7.0：图像参数与现网对齐，搜索开关与多张生成。
- 1.6.x：视频并发与幂等键；seed 默认 randomize。
- 1.5.0：图像并发、API Settings、示例工作流。
- 1.4.0：音频节点。1.3.0：H3-Manju、magi-2。1.2.0：NB3、seedream-v5.5、Grok 图像。
- 1.1.0：修复非 Windows 加载；部分旧模型下线保留兼容。

完整版本历史见 CHANGELOG.md。
