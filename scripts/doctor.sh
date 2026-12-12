#!/usr/bin/env bash
# 检查 explainer-video v2 运行依赖（无需 Chromium / Node / Playwright）
set -euo pipefail
miss=0
for mod in av cv2 numpy PIL; do
  python3 -c "import $mod" 2>/dev/null && echo "ok    python:$mod" || { echo "MISSING python:$mod -> pip install av opencv-python pillow numpy"; miss=1; }
done
for opt in edge_tts pypinyin faster_whisper pymupdf pyJianYingDraft; do
  python3 -c "import $opt" 2>/dev/null && echo "ok    optional:$opt" || echo "note  optional:$opt 未安装（按需安装）"
done
exit $miss
