# 更新日志

升版规则：加模型/加节点升 minor，修 bug/参数对齐升 patch；
`pyproject.toml` 的 version 与本文件最新一条必须一致。

## 1.10.0（2026-12-28）

- 对话节点补 claude-fable-5-2、claude-opus-5-6、claude-sonnet-5-6、
  deepseek-v4.1-flash-0910；前三款按公开能力放行接图并进智能分析。
- claude-fable-5、-5-1、claude-opus-5-5 重新上架，解除下线阻断
  （视觉未明示，接图提交前说明）。
- deepseek-v4-flash 已不在公开清单，转已下线保留原 ID。

## 1.9.2（2026-12-19）

- 对话节点补 5 个新对话模型：deepseek-v4.1-flash-1214、gemini-4-argon、
  gemini-4-carbon、gemini-4-neon、gpt-6.2-astra。文案明示视觉能力的
  两个放行接图，其余只进对话、接图提交前说明。
- 导出工作流时自动清空填写的 API Key；补齐敏感文件忽略规则。

## 1.9.1（2026-12-18）

- 对话节点补 gpt-6.3-astra，按平台文案放行接图。

## 1.9.0（2026-12-18）

- Nano Banana 3 新增自定义像素尺寸与图层分解（SVG 输出）。
- Seedream 新增大像素尺寸框，超限提交前说明。
- TTS 新增异步长文本模式（最长 50000 字符）。
- gemini-4-hydrogen 对话/智能分析放行接图。

## 1.8.0（2026-12-18）

- 新增 18 个视频节点：PixVerse 11 个模型、Kling 3 个、
  HappyWan / Wan 3.0 共 4 个，参数与站点规格对齐，
  不支持的组合提交前说明，不静默丢弃。
- 示例工作流补到 19 个。

## 1.7.0（2026-12-17）

- 参数与现网对齐：GPT-Image 家族补齐画质/背景/格式等参数，
  2.6 的 xhigh / max 画质不再误拦。
- Nano Banana 2.1 新增联网/识图搜索开关；Seedream 支持一次多张。
- 旧兼容节点补齐 NB3 与 8K；已下线模型明示，提交前停下。
- 上游鉴权失败的报错改为明示与本地密钥无关。

## 1.6.1（2026-12-16）

- 新建节点 seed 默认 randomize，每次 Queue 真跑；
  切回 fixed 且参数不变时走缓存不扣费。

## 1.6.0（2026-12-16）

- 视频并发提交/收集节点；提交带幂等键，网络重试不重复扣费。
- 视频节点新增 seed 重抽控制；示例工作流补到 16 个。

## 1.5.0（2026-12-15）

- 图像并发提交/收集节点、API Settings 全局设置节点。
- 图像节点新增 seed 重抽控制；示例工作流补到 14 个。

## 1.4.0（2026-12-15）

- 新增音频节点：语音合成、音色设计/复刻、语音识别、音色列表。

## 1.3.0（2026-12-15）

- 新增 MiniMax-H3-Manju 与 magi-2 节点；H3-Lite 参数对齐现网。

## 1.2.0（2026-12-15）

- 新增 Nano Banana 3（8K、mask 局部重绘）、seedream-v5.5、
  Grok Imagine Image 2.0 节点。

## 1.1.0（2026-12-15）

- 修复 Linux/macOS 上节点包加载失败。
- 文本下拉增加 gpt-6.2-sol、gemini-4-hydrogen；
  GPT Image 增加 2.6 flare / sunburst。
- gemini-2.5-flash-image 与 Seedance 2.0 已下线，
  保留兼容旧工作流，运行在提交前停下。

## 1.0.0（2026-11-16）

- 首个 Comfy Registry 发布版：图像、视频、文本节点。
