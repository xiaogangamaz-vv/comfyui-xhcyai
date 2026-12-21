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

示例工作流在 `workflows/` 目录（19 个：文生图、多参考、mask、图像/视频并发批量、视频、TTS/ASR 等），拖进 ComfyUI 即可。图像/视频节点带 seed 重抽控制：新建节点默认 randomize，每次 Queue 真跑扣费；切回 fixed 且参数不变时走缓存不扣费。提交带幂等键，网络重试不会重复扣费。
- Seedance 2.0：已下线，节点保留只为旧工作流能打开，运行会在提交前说明
- 视频超分：按任务号或公网视频地址提升分辨率

**文本**

- 文本 / 对话
- 智能分析：按角色产出提示词、分镜或参数建议

各变体支持的分辨率、时长和比例不同。选到当前变体不支持的组合时，节点会在提交前说明。

## 近期更新

- 1.9.2（2026-12-19）：对话节点补 5 个新对话模型（deepseek-v4.1-flash-1214、gemini-4-argon、gemini-4-carbon、gemini-4-neon、gpt-6.2-astra）；广场文案明示图片/图文输入的两个放行接图，其余三个未明示视觉能力、接图提交前阻断（多模态未真调用验收，tooltip 明示）。详见 CHANGELOG.md。

- 1.9.1（2026-12-18）：对话节点补 gpt-6.3-astra，按广场文案放行接图（多模态未真调用验收，tooltip 明示）。详见 CHANGELOG.md。

- 1.9.0（2026-12-18）：C 批参数大件——NB3 自定义像素尺寸与 svg_layering 图层分解（新增 svg_text 输出），Seedream 大像素框（pro ≤4096、flash ≤2048、5.5 像素/比例区间校验），TTS 异步长文本模式（≤50000 字符），gemini-4-hydrogen 对话/智能分析接图。非法组合提交前报错，默认值保持旧行为。详见 CHANGELOG.md。

- 1.8.0（2026-12-18）：新增 PixVerse 11 个模型节点与 Kling 3 个、HappyWan/Wan 3.0 4 个模型节点（共 18 个），参数按站点 contract 对齐，非法组合提交前报错不静默丢弃；示例工作流补 PixVerse/Kling/HappyWan。详见 CHANGELOG.md。

- 1.7.0（2026-12-17）：参数与现网对账修复——2.6 画质 xhigh/max 不再误拦，GPT 家族补齐 background/格式/压缩/审核（2.6 另加 complexity），NB2.1 联网/识图搜索开关，Seedream count 与 flash 图层 auto 档，旧兼容节点补 NB3+8K，magi-2 提示词上限 15000，H3 超 15 秒 2 倍计费提示。含 1.6.1 的 seed randomize。详见 CHANGELOG.md。

- 1.6.1（2026-12-16）：新建节点 seed 默认 randomize（每次 Queue 真跑），切 fixed 防重复扣费。详见 CHANGELOG.md。

- 1.6.0（2026-12-16）：视频并发提交/收集、幂等键防重复扣费、视频 seed。详见 CHANGELOG.md。

- 1.5.0（2026-12-15）：并发提交/收集、API Settings、示例工作流。详见 CHANGELOG.md。

- 1.4.0（2026-12-15）：音频节点（TTS/音色设计/复刻/ASR/音色列表）。详见 CHANGELOG.md。

- 1.3.0（2026-12-15）：H3-Manju、magi-2 节点，H3-Lite 参数对齐现网。详见 CHANGELOG.md。

- 1.2.0（2026-12-15）：NB3（含 mask/8K）、seedream-v5.5、Grok Imagine Image 2.0 节点。详见 CHANGELOG.md。

- 1.1.0（2026-12-15）：修复 Linux/macOS 上整个节点包加载失败；文本下拉增加 gemini-4-hydrogen；gemini-2.5-flash-image 与 Seedance 2.0 已下线（保留兼容旧工作流，运行在提交前停下）。详见 CHANGELOG.md。
- 大参考视频上传不再被握手阶段的短超时打断。
- 部分网络下调用网关时，未完成的握手会重试，已发出的请求不会再提交一次。
- Nano Banana 图像结果支持内嵌图片，并改为提交后轮询。
- 增加视频超分节点；访问密钥留空时可以使用本机已保存的密钥。
- 文本下拉增加 gpt-6.2-sol。看图能力未确认，接了图片不会提交。
- GPT Image 下拉增加 gpt-image-2.6-flare 与 gpt-image-2.6-sunburst。画幅 auto 提交 size=auto；画质只提交 auto / low / medium / high。
- nano-banana-2 与 gemini-nano-banana-2.1 预留 1:4、4:1、1:8、8:1。站点尚未开放，选中后不会提交。nano-banana-pro 与 gemini-2.5-flash-image 不接受这些比例，也不会换模。
