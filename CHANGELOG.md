# 更新日志

升版规则（2026-12-15 定）：加模型/加节点升 minor，修 bug/参数对齐升 patch；
`pyproject.toml` 的 version 与本文件最新一条必须一致，改 version 会触发
Comfy Registry 发布工作流（`publish_action.yml`，需要仓库 secret
`REGISTRY_ACCESS_TOKEN`）。合入前必须过 mock 测试门禁：
`python scripts/run_mock_tests.py`（CI 同款，Linux + Windows 双跑；
Actions 起不来时以本地绿灯为准并写进提交说明）。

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
