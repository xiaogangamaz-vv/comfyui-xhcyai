# 更新日志

升版规则（2026-12-15 定）：加模型/加节点升 minor，修 bug/参数对齐升 patch；
`pyproject.toml` 的 version 与本文件最新一条必须一致，改 version 会触发
Comfy Registry 发布工作流（`publish_action.yml`，需要仓库 secret
`REGISTRY_ACCESS_TOKEN`）。合入前必须过 mock 测试门禁：
`python scripts/run_mock_tests.py`（CI 同款，Linux + Windows 双跑；
Actions 起不来时以本地绿灯为准并写进提交说明）。

## 1.5.0（2026-12-15）

- 并发提交/收集：五个图像节点各有一个「并发提交」孪生节点（输入相同，提交即返回
  句柄，线程池并行），「并发收集」节点等句柄完成并按顺序合并，失败逐项显形。
- API Settings 全局设置节点：填一次 key，连到图像/视频/音频节点的 settings 输入。
- 新增示例工作流 workflows/（NB3 mask、并发批量、TTS）。
- 图像节点新增 seed 重抽控制（本地缓存开关，不发给接口）：参数与 seed 都不变
  走缓存不扣费，改 seed 或设 randomize/increment 重新生图并再次扣费。
- 并发收集节点 IS_CHANGED 恒变，每次 Queue 真收集，避免吃到旧图。
- 示例工作流补齐到 14 个（文生图/多参考/GPT/Seedream/Grok/对话/视频/音频）。

## 1.4.0（2026-12-15）

- 新增音频节点：语音合成 TTS（speech-2.8-hd/turbo）、音色设计、音色复刻、
  语音识别 ASR（Speech-to-Text）、音色列表。AUDIO 输入输出，合成文件同时落盘。

## 1.3.0（2026-12-15）

- H3 参考节点新增 MiniMax-H3-Manju（仅参考模式：必须接参考图、不接音频/参考视频，9:16/16:9）。
- H3-Lite 参数对齐现网：分辨率放开 480P–2K；模式只剩文生/参考，首尾帧节点不再列 Lite。
- 新增 magi-2 三个节点（文生 / 首尾帧 / 多模态参考，1080P，4–30 秒，图≤10/视频≤5/音频≤5）。

## 1.2.0（2026-12-15）

- Nano Banana 节点新增 gemini-nano-banana-3（NB3）：1K/2K/4K/8K、mask 局部重绘
  （白=编辑区，需恰好 1 张参考图）、thinking_level、background、output_format。
  2.1 同步开放 thinking_level（minimal/high）。
- Seedream 节点新增 seedream-v5.5：background/output_format/watermark（仅 5.5）。
- 新增 Grok Imagine Image 2.0 节点：五组精确像素框、quality 四档、一次 1–10 张。
- 选了当前变体不支持的额外参数会在提交前停下说明，不静默丢弃、不自动换模。

## 1.1.0（2026-12-15）

- 修复非 Windows（Linux/macOS）上整个节点包加载失败：DPAPI 改为懒加载，
  非 Windows 时凭据保存功能降级为可读报错，节点照常使用（在节点里填 api_key）。
- 文本/对话节点新增 `gpt-6.2-sol`、`gemini-4-hydrogen`（看图能力未确认，
  接图会在提交前停下，不自动换模）。
- GPT Image 节点新增 `gpt-image-2.6-flare`、`gpt-image-2.6-sunburst`。
- Nano Banana 预留 1:4 / 4:1 / 1:8 / 8:1 比例（站点尚未开放，选中不提交）。
- `gemini-2.5-flash-image` 已下线：ID 保留兼容旧工作流，运行在提交前停下并要求重选。
- Seedance 2.0 节点已下线：节点保留兼容旧工作流，运行在提交前停下；请改用 MiniMax-H3。
- CI 改为 Linux + Windows 双跑，去掉过期的测试排除项；新增本地门禁脚本。

## 1.0.0（2026-11-16）

- 首个 Comfy Registry 发布版：图像（GPT Image 2 / 2.5、Nano Banana、Seedream 5.0）、
  视频（MiniMax H3 家族、Seedance 2.0、视频超分）、文本（对话、智能分析）节点。
