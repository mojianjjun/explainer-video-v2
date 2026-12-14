#!/usr/bin/env python3
"""重新生成金帧（画面有意改动后运行，并把生成结果一并提交）：python tests/gen_golden.py"""
from __future__ import annotations
import pathlib, sys
import cv2

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from test_golden_frames import CASES, GOLDEN, anim_mid_frame, stack_stills

if __name__ == "__main__":
    GOLDEN.mkdir(exist_ok=True); n = 0
    for theme, vertical in CASES:
        tag = f"{theme}_{'v' if vertical else 'h'}"
        for name, img in ((tag, stack_stills(theme, vertical)), (f"{tag}_anim", anim_mid_frame(theme, vertical))):
            cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 9])[1].tofile(str(GOLDEN / f"{name}.png")); n += 1
    print(f"已生成 {n} 张金帧到 {GOLDEN}")
