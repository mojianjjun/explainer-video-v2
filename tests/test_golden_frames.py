"""金帧回归：4 套主题 × 横竖两版 ×（节点图 / 表格 / 自写画面）+ 动画中途帧，逐像素对照已确认的画面。
只在装有参考字体（微软雅黑 + 思源宋体可变字重）的机器上运行；画面有意改动后用 tests/gen_golden.py 重新生成。
用法：python -m unittest tests.test_golden_frames -v
"""
from __future__ import annotations
import os, pathlib, sys, tempfile, unittest
import av, numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import cv2
from ev.core import PALETTES, compile_timeline
from ev.render import DeckRenderer

GOLDEN = pathlib.Path(__file__).resolve().parent / "golden"
HAVE_FONTS = os.path.exists(r"C:\Windows\Fonts\msyh.ttc") and os.path.exists(r"C:\Windows\Fonts\NotoSerifSC-VF.ttf")

STORY = {
    "title": "金帧样例", "kicker": "样例",
    "nodes": [{"id": "a", "x": 200, "y": 230, "label": "怒", "sub": "肝·木", "color": "#3B6E4F", "icon": "flame", "aliases": ["生气"]},
              {"id": "b", "x": 440, "y": 230, "label": "悲", "sub": "肺·金", "color": "#6E7B8B", "icon": "cloud-rain"},
              {"id": "c", "x": 320, "y": 470, "label": "心", "sub": "心·火", "color": "#B5382A", "icon": "heart"}],
    "edges": [{"id": "e1", "from": "b", "to": "a", "kind": "thin", "label": "克", "flow": True}, {"id": "e2", "from": "a", "to": "c", "kind": "solid", "label": "伤", "curve": 40}],
    "scenes": [
        {"kind": "diagram", "title": "悲能克制怒", "say": ["悲一起来，怒就泄了"], "d": {"base": "dim", "highlight": [{"nodes": ["b"], "edges": ["e1"], "b": 1}]},
         "panel": [{"t": "term", "text": "悲胜怒"}, {"t": "rel", "text": "悲（肺·金）→ 怒（肝·木）"}, {"t": "note", "text": "金克木"}]},
        {"kind": "table", "title": "五味入五脏", "table": {"head": ["味", "脏"], "rows": [["酸", "肝"], ["苦", "心"], ["甘", "脾"]]}, "row": 0, "em": [{"cell": [[1, 1]], "b": 1}],
         "say": ["酸入肝"], "panel": [{"t": "lead", "text": "各有本色"}]},
        {"kind": "custom", "title": "法于阴阳", "say": ["顺天地节拍"], "html": "<style>.q{writing-mode:vertical-rl}</style><p class='q'>法于阴阳</p>", "panel": [{"t": "note", "text": "《素问》"}]},
    ],
}
CASES = [(theme, vertical) for theme in PALETTES for vertical in (False, True)]


def stack_stills(theme: str, vertical: bool) -> np.ndarray:
    """三个场景的终态静帧（带字幕）缩到一半后拼成一张对照图。"""
    r = DeckRenderer(STORY, vertical, vertical, False, theme, None, scale=0.5); ims = []
    for i in range(len(STORY["scenes"])):
        n, t, kw = r._sc_last(i); ims.append(r.render_state_image(i, n, t, kw, as_rgb=True, native=True)[0])
    return cv2.vconcat(ims) if not vertical else cv2.hconcat(ims)


def anim_mid_frame(theme: str, vertical: bool) -> np.ndarray:
    """高亮边生长到一半时的那一帧（节点放大、边画到中途）。"""
    r = DeckRenderer(STORY, vertical, False, False, theme, None, scale=1.0); cues, total = compile_timeline(STORY)
    cues = [c for c in cues if c["scene"] == 0]; total = cues[-1]["end"] if cues else total
    with tempfile.TemporaryDirectory() as td:
        mp4 = pathlib.Path(td) / "a.mp4"; r.render_video(mp4, cues, total, 30, True, None, workers=1)
        with av.open(str(mp4), mode="r") as c:
            vs = c.streams.video[0]; fr = sorted(((abs(float(x.pts * vs.time_base) - 0.867), x) for x in c.decode(vs)), key=lambda z: z[0])
            g = fr[0][1].to_ndarray(format="bgr24")
    return cv2.resize(g, (g.shape[1] // 2, g.shape[0] // 2), interpolation=cv2.INTER_AREA)


def gray_small(img: np.ndarray) -> np.ndarray:
    return cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (img.shape[1] // 2, img.shape[0] // 2), interpolation=cv2.INTER_AREA).astype(np.int16)


def frame_defect(ref: np.ndarray, got: np.ndarray) -> tuple[float, float]:
    """画面差异度量：(整体平均差, 最差 8×8 分块的平均差)。整幅平均会把局部小缺陷摊薄，所以以最差分块为准。"""
    d = np.abs(ref.astype(np.int16) - got.astype(np.int16)); h, w = (x - x % 8 for x in d.shape)
    return float(d.mean()), float(d[:h, :w].reshape(h // 8, 8, w // 8, 8).mean(axis=(1, 3)).max())


def load_golden(path: pathlib.Path) -> np.ndarray:
    return gray_small(cv2.imdecode(np.frombuffer(path.read_bytes(), dtype=np.uint8), cv2.IMREAD_COLOR))


@unittest.skipUnless(HAVE_FONTS and GOLDEN.exists(), "需要参考字体环境与 tests/golden 金帧目录")
class GoldenFrames(unittest.TestCase):
    LIMIT_BLOCK, LIMIT_MEAN = 6.0, 1.0   # 同机确定性渲染的底噪为 0；留余量给抗锯齿与字体微版本差异

    def _compare(self, name: str, img: np.ndarray, ref: np.ndarray | None = None):
        path = GOLDEN / f"{name}.png"; self.assertTrue(path.exists(), f"缺金帧 {path.name}，先运行 tests/gen_golden.py")
        ref = load_golden(path) if ref is None else ref; got = gray_small(img)
        self.assertEqual(ref.shape, got.shape, f"{name} 画面尺寸变了")
        mean, block = frame_defect(ref, got)
        self.assertLessEqual(block, self.LIMIT_BLOCK, f"{name} 局部与已确认画面不一致：最差分块平均相差 {block:.1f}/255（有意改动请重跑 tests/gen_golden.py）")
        self.assertLessEqual(mean, self.LIMIT_MEAN, f"{name} 整体与已确认画面不一致：平均相差 {mean:.2f}/255")

    def test_stills_all_themes_and_orientations(self):
        for theme, vertical in CASES: self._compare(f"{theme}_{'v' if vertical else 'h'}", stack_stills(theme, vertical))

    def test_animation_mid_frame(self):
        for theme, vertical in (CASES[0], CASES[1], CASES[-2], CASES[-1]): self._compare(f"{theme}_{'v' if vertical else 'h'}_anim", anim_mid_frame(theme, vertical))

    def test_comparator_catches_the_regressions_it_was_built_for(self):
        """度量自检：亮条、切字这类局部缺陷必须被判出来，纯抗锯齿底噪不能误报。"""
        ref = load_golden(GOLDEN / "paper_h.png"); h, w = ref.shape
        strip = ref.copy(); strip[12:21, 50:-50] += 17                       # 一条 18px 高的亮带（缩到一半后 9 行）
        cut = ref.copy(); cut[60:66, 50:420] = ref[12, 12]                   # 标题下半截被切掉
        for tag, bad in (("亮条", strip), ("切字", cut)):
            with self.assertRaises(AssertionError, msg=f"度量没有识别出{tag}"): self._compare("paper_h", cv2.cvtColor(ref.astype(np.uint8), cv2.COLOR_GRAY2BGR), ref=bad)
        noise = (ref + np.random.default_rng(7).integers(-1, 2, ref.shape)).astype(np.int16)   # ±1 级抗锯齿底噪
        self.assertLessEqual(frame_defect(ref, noise)[1], 1.0, "±1 级底噪不该被判成缺陷")


if __name__ == "__main__":
    unittest.main(verbosity=2)
