# explainer-video (v2)

[![测试与形式化验证](https://github.com/mojianjjun/explainer-video-v2/actions/workflows/test.yml/badge.svg)](https://github.com/mojianjjun/explainer-video-v2/actions/workflows/test.yml)

**把一份分镜 JSON（或一段纯解说词）变成配音、带字幕、有动画的 16:9 与 9:16 讲解视频——纯原生确定性渲染引擎：极速档比原版浏览器截图快约 100 倍，默认质感档以约 50–65 倍的速度交付 15fps 抗锯齿动画、44.1kHz 立体声高保真音轨与 1080p 封面/图文卡；生产代码删减一半，并附带 28 条历史/新发现 Bug 的属性测试（PBT）、16 张金帧对照与 13 条隐含不变量的形式化证明。**

**Turn a storyboard JSON (or plain narration) into 16:9 and 9:16 animated explainer MP4s with voice, captions, ducked music, 1080p covers, picture posts, SRT, JianYing drafts, and automated quality gates — a native deterministic engine with a `--fast` tier (~100x) and a default quality tier (~50–65x: 15fps anti-aliased motion, 44.1kHz stereo AAC, 1080p stills), 50% less production code, property-based tests and formal invariant proofs.**

---

## 核心成果（全部本机实测）

### 1. 运行速度：双档引擎（同机、同缓存配音、进程内热缓存计时，各 5 次取中位数）

彻底淘汰原版「多次启动无头 Chromium + Playwright + GSAP + 逐帧 CDP 截图 + 多次 ffmpeg 落盘重编码」架构，改用 **纯原生 OpenCV 亚像素抗锯齿矢量排版 + 正交无驻点双光晕脏矩形 + 动画补丁并行预绘 + 单流多线程 `libx264` 直写 MP4 + 纯内存 44.1kHz EBU R128 DSP 音画并发 + 管线内联 `stills`/`shots`/`look`**。

| 实测场景 | 原版 `explainer-video` | 极速档 `--fast` | 默认质感档 | 说明 |
|---|---:|---:|---:|---|
| `hello.json` 16:9 完整管线 | **98.688 s** | **≈ 0.99 s（约 100×）** | **≈ 1.6 s（约 60×）** | 极速档 2fps 光晕 + 单声道预览音轨 + 720p 静帧；质感档 15fps 动效（6.4fps 平均出帧）+ 44.1kHz 立体声 160kbps + 1080p 封面 |
| `yiwu-jiang-yiwu.json` 双版 + 7 张图文卡 `--carousel` | **~282 s** | **≈ 2.9–3.4 s（约 85–100×）** | **≈ 5.0–5.6 s（约 50–60×）** | 两档均 `ffmpeg -v error` 0 错、原版 `look.py` G2 PASS |

> 说明：上表为引擎热缓存计时（配音片段已解码）；真实命令行冷启动（Python 启动 + 依赖导入 + 首次解码配音）在此基础上再多约 0.6–1 s。受 Windows 实时杀毒扫描新写出媒体文件等影响，单次测量上下浮动约 ±20%。画质、字重层级、音质与封面清晰度的提升，是以质感档比极速档多花约 60% 时间换来的；需要批量预览或 CI 回归时用 `--fast`。

### 2. 代码精简：不破坏任何功能，生产代码删减一半

将原版 27 个碎片化脚本与浏览器桥接文件（`scripts/*.py`、`scripts/vendor/*.mjs|js`、`assets/deck.js|css`）统一收束为 5 个高内聚 Python 模块 + 2 个薄入口脚本：

| 统计口径 | 原版生产代码 | 新版生产代码 | 删减比例 |
|---|---:|---:|---:|
| 生产代码总行数（`wc -l`） | **2,217 行**（27 文件） | **1,108 行**（9 文件） | **-50.0%** |
| 非空行（`non_blank`） | **2,084 行** | **1,037 行** | **-50.2%** |
| 有效代码行（去注释 `code_only`） | **1,942 行** | **1,030 行** | **-47.0%** |
| 外部浏览器/JS 运行时依赖 | Chromium + Node + Playwright + GSAP | **0（纯 Python 原生）** | **-100%** |

保留全部 19 项 CLI 子命令与完整功能：`make`、`lint`（21 条规则 / WCAG / 图标名校验 / 一致性）、`stills`（墨迹级版式碰撞）、`look`、`shots`、`reference`、`verify`、`review`、`say`、`narrate`、`story`（含 `--episode`）、`book`（`plan`/`status --write-progress`/`next`）、`batch`（含 `--max-episodes`/`--fast`）、`tts`、`music`、`bgm-pick`、`srt`、`publish`、`snapshot`、`jianying`。

### 2.1 基于 45 集真实成片审片落地的 11 项质量升级

| 类别 | 升级内容 | 修复的真实瑕疵 |
|---|---|---|
| 矢量精度 | W3C SVG 椭圆弧标准参数化（`F.6.5`）+ OpenCV `LINE_AA` 4 倍亚像素抗锯齿绘制全部边/箭头/节点圆/图标 | `moon` 只剩折钩、`leaf`/`brain` 锯齿、圆环与斜边发毛 |
| 字体层级 | 可变字体字重轴：标题与大词 700 粗衬线，正文与说明常规无衬线 | 标题细弱、正文全是粗黑块的主次倒置 |
| 动效 | 质感档 15fps 连续边生长/节点落定/标题右栏滑入 + 5fps 光晕，动画补丁与编码并行预绘 | 2fps 幻灯片感（在动帧仅 6% → 现 22%） |
| 音频 | 44.1kHz 立体声 160kbps + 4× 过采样真峰 + 5ms 前视限幅器（目标 -15.5 LUFS，真峰 ≤ -1.5 dBTP）+ 读入即归一遗留轻声片段 | 32kbps 单声道闷糊、-18 LUFS 偏轻、+0.5 dBTP 削波 |
| 版式 | 两行字幕均衡折行、竖版封面标题自动下推避让节点、向下出边避让副标、表格单元格垂直居中 | 2 字孤尾、封面标题压节点、连线穿副标、表格贴底线 |
| 高清输出 | 封面与图文卡原生 1080×1920 / 1920×1080 直出 | 720p 封面发虚 |
| 主题 | 新增 `celadon` 青瓷、`ink-gold` 黛金两套配色（共 4 套，全部过 WCAG AA） | 45 集同一种宣纸底的模板同质化 |
| 词典 | 内置中医高频多音字/生僻字词典（`调和/少阳/天癸/膻中/长夏…`） | 44/45 集重复手写 `pronounce` |
| 工程 | `lint` 校验 `icon` 名称；`ev book status --write-progress` 由磁盘实况生成进度台账；`batch --max-episodes` 限流 | 拼错图标名静默无图、台账漏记成片集、5 路并发打穿上游额度 |

### 2.2 第二轮审片后落地的 9 项内容与工程升级

第二轮审片先用成片抽帧抓到了上一轮升级带进来的三处画面回归（分句起始闪亮条、首帧标题切字、高亮粗线顶到副标），已修复并重渲全季；随后落地：

| 类别 | 升级内容 | 修复的真实问题 |
|---|---|---|
| 配乐 | 默认电平 -20 → -17 dB，人声下压低封顶 8 dB | 琴声被压到 -40 dB，等于没有配乐 |
| 图文卡 | `--carousel` 改用满版竖版版式 | 沿用抖音安全区版式，底部空白 29–37% |
| 封面 | 钩子标题 64 → 76px | 缩略图上不够醒目 |
| 开场底图 | 淡显节点不透明度 17% → 26% | 手机上几乎看不见 |
| 结构 | `ev story` 三种幕序按集号轮换（`--template` 可指定）；`references/shots.md` 增补结构配方与钩子句式轮换 | 45 集里 26 集共用同一套幕序 |
| 文档 | `references/storyboard.md` 补 67 个图标名清单、4 套主题、共用的角色表、配音响度、合规与发布产物；加一致性测试 | 技能说明写着“详见参考文档”，文档里却没有这些内容 |
| 命令行 | 20 个子命令各配一句中文说明 | `ev --help` 只列出命令名 |
| 连线标签 | 标签沿法线外移，且始终落在连线弯曲的外侧 | “生”“行”这类标签被高亮粗线夹住 |
| 回归 | 16 张金帧（4 主题 × 横竖 × 图/表/自写画面 + 动画中途帧）按最差分块对照；像素级动效回归；7 条内容升级回归 | 三处画面回归都是靠人眼抓到的 |

---

## 快速开始

```bash
# 1. 检查依赖（仅需 Python 3.10+ 及 av / opencv-python / pillow / numpy）
bash scripts/doctor.sh

# 2. 一条命令出片（横竖双版 + 封面 + 联系表 + 图文卡 + SRT + 发布单 + 清单 + 全套闸门）
bash scripts/make.sh assets/examples/yiwu-jiang-yiwu.json out --name yiwu --douyin --big-captions --carousel

# 3. 仅测无网无配音纯渲染流程
python3 -m ev make assets/examples/hello.json out --name hello --silent --no-vertical

# 4. 质感档可选主题：--theme paper|night|celadon|ink-gold；批量预览加 --fast
python3 -m ev book status 季目录/ --write-progress   # 由磁盘成片实况自动生成 PROGRESS.md

# 5. 运行全部测试（49 条：33 条属性测试 + 6 条功能等价与版式闸门 + 7 条内容升级回归 + 3 条金帧对照；另 13 条形式化不变量）
python3 -m unittest discover -s tests -v
python3 formal/verify_invariants.py
```

## 目录结构

```
ev/
├── core.py         分镜解析(@/别名/cast/cta)、20+条 lint、时间轴编译、narrate/story/say/srt/publish/snapshot/manifest
├── render.py       原生确定性矢量+排版+动画引擎、67 Lucide 图标、custom HTML/竖排经文、墨迹版式闸门、单流直写 MP4
├── audio.py        纯内存 24kHz DSP：ITU-R BS.1770-4 EBU R128、单遍多音字、多声部 TTS、向量化配乐/混音、bgm_pick
├── tools.py        PyAV 高速共用 look/reference、shots、verify、review、多卷修复 book、剪映草稿 jianying
└── cli.py          统一 CLI 入口（覆盖原 22 个脚本全部 19 个命令与 batch 续跑）
scripts/            薄兼容入口（make.sh、doctor.sh）
tests/              自包含 Shrinking PBT 引擎（pbt.py）、28 条 Bug 属性测试、功能等价与 11 条版式闸门测试
formal/             13 条隐含不变量形式化证明文档（INVARIANTS.md）与机器验证/原版反例复现器（verify_invariants.py）
assets/             公有领域古琴《秋风词》、67 个 Lucide 图标（ISC）、多音字词典、示例与坏夹具
references/         镜头配方卡、分镜格式、原文提图、一本书拆一季、检查清单、设计说明
```

## 许可

MIT。第三方静态资产声明见 `THIRD-PARTY-NOTICES.md`。
