# 第三方声明

本仓库核心引擎为纯 Python 原生重写（MIT 许可，见 `LICENSE`），已彻底移除原版随包的 Chromium / Playwright / GSAP / visual-explainer Node 渲染桥，仅随包以下两项静态资产：

## assets/vendor/icons.js —— ISC 许可

Lucide 1.90.0 的 67 个矢量图标子集，许可文本见 `assets/vendor/LUCIDE-LICENSE.txt`。

## assets/bgm/qiufengci.mp3 —— 公有领域

《秋风词》古琴录音，公有领域；说明见 `assets/bgm/README.txt`。

## 运行时依赖（用户自行安装，不随包）

- 核心：`av`（PyAV / FFmpeg，LGPL/GPL）、`opencv-python`（Apache-2.0）、`pillow`（MIT-CMU）、`numpy`（BSD-3）。
- 可选：`edge-tts`（GPL-3.0，配音）、`faster-whisper` + `pypinyin`（MIT，语音逐音节核对）、`pymupdf`（AGPL，书目拆季）、`pyJianYingDraft`（MIT，剪映草稿导出）。
