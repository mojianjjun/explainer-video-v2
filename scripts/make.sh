#!/usr/bin/env bash
# 兼容原入口：一条命令生成横竖双版讲解视频与全套质量闸门
set -euo pipefail
PYTHONPATH="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m ev make "$@"
