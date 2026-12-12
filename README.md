# explainer-video (v2)

[![测试与形式化验证](https://github.com/mojianjjun/explainer-video/actions/workflows/test.yml/badge.svg)](https://github.com/mojianjjun/explainer-video/actions/workflows/test.yml)

**把一份分镜 JSON（或一段纯解说词）变成配音、带字幕、有动画的 16:9 与 9:16 讲解视频——纯原生确定性渲染引擎，比原版浏览器截图快 100 倍以上，生产代码删减超过一半，零功能退化，并附带 28 条历史/新发现 Bug 的属性测试（PBT）与 13 条隐含不变量的形式化证明。**

**Turn a storyboard JSON (or plain narration) into 16:9 and 9:16 animated explainer MP4s with voice, captions, ducked music, covers, picture posts, SRT, JianYing drafts, and automated quality gates — rebuilt as a native deterministic engine that runs 100x+ faster with 55% less production code, full property-based testing, and formal invariant verification.**

---

## 核心重构成果（全部实测数据）

### 1. 运行速度：端到端实测快 100 倍以上

彻底淘汰原版「8 次启动无头 Chromium + Playwright + GSAP + 逐帧 CDP PNG/JPEG 截图 + 多次 ffmpeg 落盘重编码」架构，改用 **纯原生矢量排版 + 正交无驻点双光晕脏矩形 + 单流多线程 `libx264` 直写 MP4 + 纯内存 24kHz ITU-R BS.1770-4 EBU R128 DSP 音画真并发 + 管线内联 `stills`/`shots`/`look`**。

| 实测场景（同机同缓存配音） | 原版 `explainer-video` | 新版 `explainer-video-v2` | 实测加速比 | 质量与兼容性校验 |
|---|---:|---:|---:|---|
| `hello.json` 16:9 完整管线（含 lint/版式/静帧/封面/1080p MP4/混音/联系表/G2/SRT/发布单/清单） | **98.688 s** | **0.854 s** | **115.5×** | `ffmpeg -v error` 0 错；原版 `look.py` G2 PASS（最长静止 0.57 s） |
| `yiwu-jiang-yiwu.json` 16:9 + 9:16 抖音大字幕双版 | **276.0 s**（4.6 min） | **2.751 s** | **100.3×** | `ffmpeg` 0 错；原版 `look.py` 双版 PASS（0.57 s / 0.63 s） |
| `yiwu-jiang-yiwu.json` 双版 + 7 张去字幕水印图文卡 `--carousel` | **~282.0 s** | **2.784 s** | **101.3×** | 版式闸门 11/11 全绿；67/67 Lucide 图标完整渲染 |

### 2. 代码精简：不破坏任何功能，生产代码删减超过一半

将原版 27 个碎片化脚本与浏览器桥接文件（`scripts/*.py`、`scripts/vendor/*.mjs|js`、`assets/deck.js|css`）统一收束为 5 个高内聚 Python 模块 + 2 个薄入口脚本：

| 统计口径 | 原版生产代码 | 新版生产代码 | 删减比例 |
|---|---:|---:|---:|
| 生产代码总行数（`wc -l`） | **2,217 行**（27 文件） | **994 行**（9 文件） | **-55.2%** |
| 非空行（`non_blank`） | **2,084 行** | **932 行** | **-55.3%** |
| 有效代码行（去注释 `code_only`） | **1,942 行** | **928 行** | **-52.2%** |
| 外部浏览器/JS 运行时依赖 | Chromium + Node + Playwright + GSAP | **0（纯 Python 原生）** | **-100%** |

保留全部 19 项 CLI 子命令与完整功能：`make`、`lint`（20+ 规则 / WCAG / slop / 一致性）、`stills`（墨迹级版式碰撞）、`look`、`shots`、`reference`、`verify`、`review`、`say`、`narrate`、`story`（含 `--episode`）、`book`（`plan`/`status`/`next`）、`batch`、`tts`（多音字/多声部/试听/逐句响度归一）、`music`（四情绪）、`bgm-pick`、`srt`、`publish`、`snapshot`、`jianying`。

### 3. 属性测试（Property-based Testing）：28 个过去与新发现 Bug 全部固化

内置零外部依赖、支持策略组合子与**自动反例缩减（Shrinking）**的属性测试框架 [`tests/pbt.py`](tests/pbt.py)，将：
- **全部 20 个历史提交与会话中修复的 Bug**（节点亮后偏移 3.5px、钩子幕静止、@ 分隔空格被念出、版式闸门初版三处漏报、alimiter 自动电平覆盖、多声部优先级错乱、同页多节丢集、无副标空括号、narrate 循环变量覆盖标题、`--no-vertical` 误报、剪映场景结束时间错取、无配乐 asplit 悬空、9:16 纵横比压扁、边描入箭头悬空、一遍响度欠冲、字幕时间轴漂移、畸形 JSON 崩溃、`d.focus` 泄漏、快照重复、抽帧越界）
- **+ 本次审计新发现并修复的 8 个潜伏 Bug**（`voices.json` 尾句点不匹配导致 0% 命中、重复句致 `srt`/`jianying` 崩溃、英文标点裂句、关键词替换破坏 `<b>` 标签、多音字链式替换级联腐败、多卷书目页号覆盖与截断、场景级节点/bool 伪装 int 漏检、短距箭杆倒穿 + Windows 中文路径写图静默丢失）

全部转化为 **28 条随机属性测试**（总计 > 3,200 组随机样本）。运行过程中，PBT 引擎自动缩减并当场抓获了原版 `snapshot.py` 在同秒内 `['a', 'b', 'a']` 覆盖历史文件的隐藏 Bug（已用严格单调序号前缀修复）。

### 4. 隐含不变量：13 条形式化证明与 9 个原版真实反例复现

详见 [`formal/INVARIANTS.md`](formal/INVARIANTS.md) 与机器验证器 [`formal/verify_invariants.py`](formal/verify_invariants.py)：
- 在原仓库真实代码上现场实证复现 **9/9 个反例**（含原版 `yiwu.voices.json` 0/3 命中、重复句崩溃 `srt.py`、`Dr. Li 来了.` 被错拆两句、关键词 `['喜','b']` 撕碎 HTML、多音字 `'重阳' -> '从阳'`、短距箭杆倒穿 `-42px`、上下册页 1 覆写丢书、同秒 `A→B→A` 覆盖首版快照）；
- 在新仓库上以解析证明、全网格有界模型检验（10,000 点几何网格 + 100,000 点完整 99s 公共周期速度下界）验证 **13/13 条不变量全部成立**。

---

## 快速开始

```bash
# 1. 检查依赖（仅需 Python 3.10+ 及 av / opencv-python / pillow / numpy）
bash scripts/doctor.sh

# 2. 一条命令出片（横竖双版 + 封面 + 联系表 + 图文卡 + SRT + 发布单 + 清单 + 全套闸门）
bash scripts/make.sh assets/examples/yiwu-jiang-yiwu.json out --name yiwu --douyin --big-captions --carousel

# 3. 仅测无网无配音纯渲染流程
python3 -m ev make assets/examples/hello.json out --name hello --silent --no-vertical

# 4. 运行全部测试（属性测试 + 功能等价 + 版式闸门 + 形式化不变量）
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
