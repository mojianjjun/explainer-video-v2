"""第二轮内容升级的回归：配乐电平、图文卡满版版式、结构模板轮换、命令行中文说明、边标签偏离连线、参考文档与引擎一致。"""
from __future__ import annotations
import contextlib, io, json, math, pathlib, re, sys, tempfile, unittest
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ev.audio import SR, mix_audio
from ev.cli import main as ev_main
from ev.core import PALETTES, scaffold_story
from ev.render import DeckRenderer, _load_icons, geom_edge

ZH = re.compile(r"[\u4e00-\u9fff]")


class ContentUpgrades(unittest.TestCase):
    # A 配乐：默认电平下琴声听得见但不抢人声；人声再响，压低深度也不超过 8 dB
    def test_bgm_audible_and_ducking_capped(self):
        from ev.audio import duck_gain
        g = duck_gain(np.array([0.0, 0.04, 0.07, 0.2, 1.0, 5.0]))
        self.assertTrue((np.diff(g) <= 1e-9).all() and g.min() >= 0.398 - 1e-9, "压低增益应随人声单调下降且不低于 -8 dB")
        cues = [{"t": 0.0, "scene": 0, "beat": 0}, {"t": 0.5, "scene": 0, "beat": 1}]
        W, R = slice(int(1.8 * SR), int(2.3 * SR)), slice(int(6.6 * SR), int(7.0 * SR))   # W：说话中；R：两版混音里都没有人声的参照窗
        def music_db(amp, sl):   # 人声用 6kHz 纯音（古琴能量全在 3kHz 以下）：低通保留 3kHz 以下，两条混音之差里剩下的就是配乐
            t = np.arange(int(8.0 * SR), dtype=np.float32) / SR; vo = (amp * np.sin(2 * np.pi * 6000 * t) * (t > 0.5) * (t < 2.5)).astype(np.float32)
            m, _ = mix_audio(vo, cues, 8.0, None, None, False, True, -17.0, SR); v, _ = mix_audio(vo, cues, 8.0, None, None, True, True, -17.0, SR)
            spec = np.fft.rfft(m[:, sl] - v[:, sl], axis=1); spec[:, np.fft.rfftfreq(m[:, sl].shape[1], 1.0 / SR) >= 3000] = 0
            mus = np.fft.irfft(spec, m[:, sl].shape[1], axis=1); vr = 20 * np.log10(np.sqrt(np.mean(vo[W] ** 2)) + 1e-12)
            return 20 * np.log10(np.sqrt(np.mean(mus ** 2)) + 1e-12) - vr
        speech, quiet = music_db(0.1, W), music_db(0.0, W); loud, ref = music_db(0.5, W), music_db(0.0, R)
        self.assertTrue(-26.0 <= speech <= -12.0, f"说话时配乐比人声低 {speech:.1f} dB，既不该盖过人声也不该听不见")
        # 压低深度 = 同一时间窗里「有人声」相对「无人声」的配乐电平差（各减去自己在参照窗里的电平，抵消整片归一化增益的差异）
        dn = (speech - music_db(0.1, R)) - (quiet - ref); dl = (loud - music_db(0.5, R)) - (quiet - ref)
        self.assertTrue(-9.0 <= dn <= -1.5, f"正常人声下配乐应被压低 1.5–9 dB，实测 {dn:.1f} dB")
        self.assertTrue(-8.3 <= dl <= dn + 0.01, f"人声很响时压低不得深于 8 dB，实测 {dl:.1f} dB（正常人声 {dn:.1f} dB）")

    # B 图文卡：满版竖版版式，内容比抖音安全区版式更靠下，底部空白更少
    def test_posters_use_full_bleed_layout(self):
        sf = ROOT / "assets/examples/yiwu-jiang-yiwu.json"; st = json.loads(sf.read_text(encoding="utf-8"))
        dy, po = DeckRenderer(st, True, True, True, "celadon", sf.parent, 1.0), DeckRenderer(st, True, False, False, "celadon", sf.parent, 1.0)
        def blank(r):
            out = []
            for i in range(len(st["scenes"])):
                img = r.render_state_image(i, r._sc_last(i)[0], clean=True, as_rgb=True, native=True)[0].astype(int); bg = img[2, 2]
                out.append(1 - (np.where((np.abs(img - bg).max(axis=2) > 24).any(axis=1))[0].max() + 1) / img.shape[0])
            return float(np.median(out))
        self.assertLess(blank(po), blank(dy) - 0.04, "图文卡没有用上抖音安全区让出的空间")
        self.assertLessEqual(blank(po), 0.30, f"图文卡底部空白仍有 {blank(po):.0%}")

    # C 结构模板：按集号轮换三种幕序，钩子与收束始终在首尾，显式指定可覆盖
    def test_story_templates_rotate_by_episode(self):
        G = json.loads((ROOT / "assets/examples/xiangsheng-graph.json").read_text(encoding="utf-8")); C = json.loads((ROOT / "assets/examples/xiangsheng-claims.json").read_text(encoding="utf-8"))
        ser = {"book": "样例", "episodes": [{"n": n, "title": f"第{n}节", "part": "上"} for n in range(1, 8)]}
        is_map = lambda sc: sc.get("kind") == "diagram" and bool((sc.get("d") or {}).get("skeleton"))
        for n in range(1, 7):
            sc = scaffold_story(G, C, n, ser)["scenes"]
            self.assertTrue(sc[0].get("ghost") and sc[-1].get("ghost"), "钩子与收束必须留在首尾")
            self.assertEqual(sum(is_map(x) for x in sc), 1)
            pos = next(i for i, x in enumerate(sc) if is_map(x))
            self.assertEqual({0: 1, 1: 2, 2: len(sc) - 2}[n % 3], pos, f"第 {n} 集幕序不对")
        sc2 = scaffold_story(G, C, 4, ser, 2)["scenes"]; self.assertEqual(next(i for i, x in enumerate(sc2) if is_map(x)), len(sc2) - 2, "显式 --template 应覆盖按集号的轮换")

    # G 命令行：每个子命令都有一句中文说明
    def test_cli_help_describes_every_command_in_chinese(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), self.assertRaises(SystemExit): ev_main(["--help"])
        names = ["make", "lint", "stills", "look", "reference", "shots", "narrate", "story", "say", "review", "publish", "snapshot", "srt", "music", "bgm-pick", "verify", "book", "batch", "tts", "jianying"]
        for nm in names:
            m = re.search(rf"^\s*{re.escape(nm)}\s+(\S.*)$", buf.getvalue(), re.M)
            self.assertTrue(m and ZH.search(m.group(1)), f"子命令 {nm} 没有中文说明")

    # 单帧视频（历史 Bug 28）与去掉了特例分支的死帧统计：不得出现 NaN
    def test_motion_stats_single_frame_video_has_no_nan(self):
        from ev.tools import analyze_video_motion
        with tempfile.TemporaryDirectory() as td:
            mp4 = pathlib.Path(td) / "one.mp4"; r = DeckRenderer({"title": "t", "scenes": [{"title": "甲", "say": ["一句话"]}]}, False, False, False, "", None, 1.0)
            r.render_video(mp4, [{"t": 0.0, "scene": 0, "beat": 0, "end": 1 / 30}], 1 / 30, 30, False, None, workers=1)
            s = analyze_video_motion(mp4)
        self.assertEqual(s["frames"], 1); self.assertTrue(all(v is None or not (isinstance(v, float) and v != v) for v in s.values()), f"单帧统计出现 NaN: {s}")

    # I 边标签锚点落在连线凸侧、离开连线至少 13 个单位
    def test_edge_label_anchor_sits_beside_the_line(self):
        for x1, y1, x2, y2, cv in ((300, 200, 300, 470, 0), (200, 230, 440, 230, 60), (320, 130, 520, 420, -50), (500, 500, 510, 505, 0)):
            g = geom_edge({"x": x1, "y": y1}, {"x": x2, "y": y2}, 48.0, cv); mc = ((g["s"][0] + g["e"][0]) / 2, (g["s"][1] + g["e"][1]) / 2)
            ux, uy = (x2 - x1), (y2 - y1); d = math.hypot(ux, uy); nx, ny = -uy / d, ux / d
            proj = (g["m"][0] - mc[0]) * nx + (g["m"][1] - mc[1]) * ny; bulge = cv / 2.0   # 二次贝塞尔中点相对弦中点沿法线的偏移
            self.assertGreaterEqual(abs(proj - bulge), 12.9, "标签离连线太近"); self.assertTrue(cv == 0 or (cv > 0) == ((proj - bulge) > 0), "标签应落在连线弯曲的外侧")

    # D 参考文档与引擎一致：图标清单、主题名、结构配方、技能说明里的命令
    def test_reference_docs_match_engine(self):
        sb = (ROOT / "references/storyboard.md").read_text(encoding="utf-8")
        section = sb[sb.index("## 主题与图标"):sb.index("## 配音、读音与响度")]
        listed = {n for ln in section[section.index("静默没有图标"):].splitlines() if ln.startswith("- **") for n in re.findall(r"`([a-z][a-z0-9-]*)`", ln)}
        self.assertEqual(listed, set(_load_icons()), "参考文档的图标清单与图标文件不一致")
        self.assertTrue(all(t in section for t in PALETTES), "参考文档缺主题名")
        shots = (ROOT / "references/shots.md").read_text(encoding="utf-8"); self.assertEqual(shots.count("| 0 先认位置 |") + shots.count("| 1 先给一条关系 |") + shots.count("| 2 讲完再回顾 |"), 3)
        skill = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        missing = [c for c in ("make", "lint", "stills", "look", "shots", "verify", "story", "book", "batch") if f"ev {c}" not in skill]
        self.assertEqual(missing, [], "技能说明缺常用命令")


if __name__ == "__main__":
    unittest.main(verbosity=2)
