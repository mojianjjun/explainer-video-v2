---
name: explainer-video
description: 把一份分镜 JSON（或一段解说词）做成配音、带字幕、有动画的讲解视频 MP4（16:9 和 9:16）：零浏览器纯原生抗锯齿矢量确定性渲染（极速档 --fast 比浏览器截图方案快约 100 倍，默认质感档 15fps 动效 + 44.1kHz 立体声约 50–65 倍），edge-tts 免费配音，内置中医多音字词典，纯内存 EBU R128 + 前视限幅响度与侧链压低配乐，自动出 1080p 封面、图文卡与 SRT，4 套 WCAG AA 主题，全套质量闸门（lint、图标校验、墨迹版式重叠、死帧 G2、逐音节核对、可选 VLM 审图），可选导出剪映草稿。用于"做讲解视频 / 知识点短视频 / 动画图解视频"、从一本书的一节出片、做抖音 / 视频号竖版讲解。不用于实拍剪辑。Make a short narrated, captioned, animated explainer MP4 from a storyboard JSON or plain narration with a 100x faster native deterministic renderer and automatic quality gates.
license: MIT
---

# explainer-video (v2 极速原生重构版)

一条 60 秒讲解片，从一份 JSON（或一段纯解说词）出发：原生确定性矢量渲染引擎直接出片，无需 Chromium / Playwright / Node / GSAP。**默认质感档**（15fps 抗锯齿动效、44.1kHz 立体声 160kbps、1080p 封面与图文卡）横竖双版约 2.5–5 秒出齐，相对原版浏览器逐帧截图方案快约 **50–65 倍**；加 `--fast` 切到**极速档**（约 100 倍，720p 静帧 + 单声道预览音轨）用于批量预览与回归。生产代码删减 **50%**，保留全部功能并修复全部已知与潜伏缺陷。

**主题与轮换**：`--theme paper|night|celadon|ink-gold`（4 套均过 WCAG AA），长系列按篇轮换避免审美疲劳。**长系列续跑**：每轮最多 3 集并发，出片后执行 `python3 -m ev book status 季目录/ --write-progress` 由磁盘实况生成进度台账（不要手写台账）。

## 常用入口

```bash
# 1. 分镜或纯解说词 → 横竖双版、封面、图文卡（满版竖版，不带字幕）、字幕、发布单、清单、全套闸门
bash scripts/make.sh story.json out --name film --douyin [--big-captions] [--theme paper|night|celadon|ink-gold] [--carousel] [--watermark "@账号"] [--jianying] [--mood calm|warm|bright|tense] [--voice zh-CN-XiaoxiaoNeural] [--bgm track.mp3] [--fast]
# 等价于：
python3 -m ev make story.json out --name film --douyin

# 2. 纯解说词（段落 = 场景，句子 = 字幕，标题取首句）
python3 -m ev make narration.txt out --name film --douyin

# 3. 一本书拆成一季 → 逐集写图 → 整季批量续跑
python3 -m ev book plan 上册.pdf 下册.pdf 季目录/ --title "书名"
python3 -m ev book status 季目录/
python3 -m ev book next 季目录/
python3 -m ev story graph.json claims.json -o story.json --episode 1 --series ../series.json [--template 0|1|2]   # 幕序按集号自动轮换
python3 -m ev batch 季目录/ --douyin --carousel --max-episodes 3   # 每轮最多 3 集，结束自动刷新 PROGRESS.md
python3 -m ev book status 季目录/ --write-progress        # 单一事实源进度台账

# 4. 质量检查、口播润色与对标分析
python3 -m ev lint story.json --vertical           # 20+ 条静态结构、WCAG 对比度、一致性、垃圾片检查
python3 -m ev stills story.json out/stills --vertical --douyin   # 终态静帧 + 墨迹级版式重叠闸门
python3 -m ev say story.json                       # 打出口播稿，标 AI 味固定短语与节奏
python3 -m ev look out/film.mp4                    # 死帧检测 G2（最长静止 <= 2 秒）
python3 -m ev shots out/film.mp4 out/sheet.jpg     # 联系表（默认 12 帧）
python3 -m ev reference 竞品.mp4 out/film.mp4      # 节奏与切点并排对比
python3 -m ev verify out/film.lines.tsv out/film.mp4 --clips out/film.clips   # 逐音节核对
python3 -m ev review out/film.src.stills           # 视觉模型逐帧审静帧（需 EV_VLM_*）
python3 -m ev bgm-pick 候选配乐目录/               # 频谱重心/低频/密度/LUFS 客观初筛
python3 -m ev tts --audition "试听一句话" --out 试听/   # 全部中文音色试听
# 多音字：assets/pronounce.json 内置中医高频词典（调和/少阳/天癸/膻中/长夏…），分镜内 "pronounce" 可追加覆盖
```

## 依赖检查与测试

```bash
bash scripts/doctor.sh                             # 检查核心依赖（av / cv2 / numpy / PIL）
python3 -m unittest discover -s tests -v           # 32 条属性测试（28 条 Bug + 4 条升级）+ 功能等价与 11 条版式闸门
python3 formal/verify_invariants.py                # 13 条隐含不变量形式化验证（含原版反例复现）
```

## 写作与版式规范

详见 `references/` 目录：
- `references/storyboard.md`：分镜字段（`@名` 引用、`aliases`、`cast.json` 共用角色表、`voices` 第二声部、`pronounce` 多音字、节点五色、**67 个图标名清单**、**4 套主题**、`table`、`custom` 竖排经文与外部插画），以及响度、合规、图文卡与封面的产物说明。
- `references/shots.md`：12 个镜头配方卡、**按集号轮换的结构配方与钩子句式**、垃圾片避坑清单。
- `references/extract.md` & `references/book.md`：从原文/整本书拆成一季的流程与版权归属纪律。
- `references/checklist.md`：出片前后检查清单。
- `formal/INVARIANTS.md`：全部 13 条隐含不变量的数学规约、证明与原版反例剖析。
