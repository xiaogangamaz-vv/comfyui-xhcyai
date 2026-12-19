# 更新日志

升版规则（2026-12-15 定）：加模型/加节点升 minor，修 bug/参数对齐升 patch；
`pyproject.toml` 的 version 与本文件最新一条必须一致，改 version 会触发
Comfy Registry 发布工作流（`publish_action.yml`，需要仓库 secret
`REGISTRY_ACCESS_TOKEN`）。合入前必须过 mock 测试门禁：
`python scripts/run_mock_tests.py`（CI 同款，Linux + Windows 双跑；
Actions 起不来时以本地绿灯为准并写进提交说明）。

## 1.9.2（2026-12-19）

- 对话节点补 5 个新对话模型（站点公开清单 chat 模型）：
  deepseek-v4.1-flash-1214、gemini-4-argon、gemini-4-carbon、
  gemini-4-neon、gpt-6.2-astra，追加下拉末尾不移位旧值。
  广场文案明示图片/图文输入的 deepseek-v4.1-flash-1214、
  gemini-4-carbon 放行接图（image_url 多模态消息）；其余 3 个
  文案未明示视觉能力，按 gpt-6.2-sol 同款只进对话、接图提交前
  阻断明示。tooltip 明示多模态按平台文案、未做付费真调用验收。
  音频/视频输入与推理强度无公开字段契约，未暴露。智能分析节点
  按 1.9.1 同款不新增。零付费 mock 门禁验证。

## 1.9.1（2026-12-18）

- 对话节点补 gpt-6.3-astra（站点公开清单新上 chat 模型）：
  追加下拉末尾不移位旧值，按广场文案视觉能力放行接图
  （image_url 多模态消息），tooltip 明示多模态按平台文案、
  未做付费真调用验收。音频/视频输入与推理强度无公开字段
  契约，未暴露。零付费 mock 门禁验证。

## 1.9.0（2026-12-18）

C 批参数大件（零付费 mock 门禁验证，未做付费真调用验收）：

- Nano Banana 3：新增 custom_size 自定义像素尺寸（填了只发
  size，不发比例/档位；非 NB3 填了提交前报错）与 task 下拉
  （auto / svg_layering 图层分解）。svg_layering 响应分流：
  SVG 落盘并新增第四输出 svg_text，PNG 预览进 image，旧三
  输出顺序不变。小体积 SVG 不再被结果过滤丢弃。
- Seedream：新增 custom_size 大像素框，逐变体校验上限
  （pro 边长/像素 ≤4096、flash ≤2048、5.5 像素
  921600–8294400 且比例 1:16–16:1），超限提交前报错并指路；
  填了只发 size，比例/档位忽略。
- TTS：新增 mode（sync 默认 / async）、max_poll_attempts、
  poll_interval。async 走异步长文本（≤50000 字符，创建时
  计费，查询/下载不再收费；创建后失败不自动退字符费，
  tooltip 已明示），轮询到结果下载转 AUDIO，超时报错带
  task_id 并提示勿重复提交。同步超限报错指路 async。
- gemini-4-hydrogen：对话节点放行接图（image_url 多模态
  消息），智能分析节点按 vision 加入。推理强度与音频/视频
  输入无公开字段契约，未暴露，不猜。
- 新增输入与第四输出均为追加，默认值保持旧行为，旧工作流
  不受影响。

## 1.8.0（2026-12-18）

新增 18 个视频节点（零付费 mock 门禁验证，未做付费真调用验收）：

- PixVerse 11 个模型各一个节点，规格按现网
  `GET /api/video/models` 的 contract 对齐：pixverse-video
  （text/img/transition/fusion/extend/expand 六模式、版本
  v3.5–v6-max/c1、旧版本固定时长档、generate_audio/multi_clip/
  template_id/platform_seed）、image-avatar、lipsync、
  motion-control、multi-transition（可填分段时长）、
  real-estate-agent（pro/fast、房源链接二选一）、sound-effect、
  subject-swap（keyframe/mask）、vibemv-agent、video-restyle、
  video-upscale。
- Kling 3 个（4.5 Preview 含 prompt_mode 与草稿转正片、Video 4.0
  omni 参考图/视频/元素/音色与 hdr、4.0 Flash）与 HappyWan /
  HappyWan Prime、Wan 3.0 Video / Prime 4 个节点，规格按后端
  PR #364 的 contract 施工（该 PR 合并部署前现网规格目录尚无登记）。
- 素材口径按站点校验：图片接 IMAGE 内嵌；视频/音频素材站点只收
  公网地址或 source_task_id，节点用文本框填写并在提交前校验，
  data URI/本地地址直接报错说明，不静默丢弃。非法组合（模式与
  素材不匹配、版本/时长/比例越界、二选一冲突等）全部提交前报错。
- 视频基类新增向后兼容钩子（prompt 可选、ratio 可不发送、时长
  严格校验、payload 调整），老节点行为不变。seed 仍为本地缓存
  开关，settings 可选输入照旧。
- 示例工作流新增 pixverse-video / kling-45-preview / happywan，
  共 19 个。

## 1.7.0（2026-12-17）

节点参数与现网对账修复批（A+B 两批一次发布，含 1.6.1 的 seed randomize）：

- 修复 gpt-image-2.6 画质 xhigh / max 被节点守卫误拦（站点已登记这两档）；
  基版 gpt-image-2.5 仍只到 high，选 xhigh / max 提交前停下。
- GPT-Image 家族补齐额外参数：gpt-image-2 新增 quality（auto/low/medium/high）
  与 background / output_format / output_compression / moderation；
  2.5 / 2.6 家族补 background / output_format / output_compression /
  moderation，2.6 另加 complexity（low/medium/high，不选时站点默认 high）。
  默认 auto / -1 表示不传，老工作流行为不变。gpt-image-2-vip 未在站点
  参数表单独登记，暂按基版同集开放（未核实，节点提示已明示）。
- gemini-nano-banana-2.1 新增 google_search / image_search 开关
  （开启不另收费；其它变体选了会在提交前停下）。
- Seedream flash / pro 新增 count（一次 1–10 张，按张计费）；
  图层拆分与 5.5 的 count 固定 1。flash 图层拆分分辨率新增 auto 档
  （按输入图决定）。
- 旧兼容节点（comfyui_xinghuo_gpt_image_2 / _nano_banana_v3）补齐
  gemini-nano-banana-3 与 8K 档（下拉末尾追加，旧工作流值不移位）。
- 对话 / 分析节点的 claude-fable-5、claude-fable-5-1、claude-opus-5-5
  明示为已下线（不在站点公开清单，只保留旧工作流 ID，提交前停下）。
- magi-2 提示词上限按站点声明为 15000 字（此前误用 H3 的 7000 上限）。
- MiniMax-H3 时长提示增加计费说明：超过 15 秒输出与参考素材按 2 倍计
  （再生成与 Context IR 不按该倍数）。
- 上游通道鉴权失败（401/403 upstream provider authentication failed）
  的报错文案改为明示与本地 api_key 无关，不再误导用户换 key。

## 1.6.1（2026-12-16）

- 新建节点 seed 默认 randomize（web/xhcy_seed_randomize.js，nodeCreated 时设）：
  每次 Queue 换 seed 真跑并扣费，不用手动改 seed 重跑。只对新建节点生效，
  已保存工作流里的 fixed 设置加载时不变；切回 fixed 恢复防重复扣费缓存。

## 1.6.0（2026-12-16）

- 视频并发提交/收集：H3 文生/首尾帧/多模态参考/再生成、magi-2 三节点、视频超分
  共 8 个「并发提交」孪生节点 + 视频并发收集（8 个 VIDEO 槽 + status + saved_paths，
  失败逐项显形带 task_id）。独立视频线程池默认 4 路、未完成上限 8，
  环境变量 XHCY_VIDEO_CONCURRENT_WORKERS / XHCY_VIDEO_CONCURRENT_MAX_PENDING 可调。
  点取消停池中全部任务；已提交到平台的任务取消不了、照常扣费。
- 幂等键：所有 post_json 提交带 Idempotency-Key（一逻辑提交一 UUID，
  502/503/504 自动重试复用同键），平台已收下时第二次被 409 拦住不重复扣费，
  409 文案明示「已被平台收下，不要重复提交」。
- 素材预算改 thread-local（并发不串账）；网关超时/409 找回任务时，
  同模型时间窗内多个候选宁可明示失败列出 task_id，也不猜兄弟任务。
- 视频节点新增 seed 重抽控制（本地缓存开关，不发给接口，同图像口径）。
- 示例工作流补齐到 16 个（新增视频并发批量、H3 参考并发）。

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
