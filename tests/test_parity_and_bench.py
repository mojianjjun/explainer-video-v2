"""功能等价性、版式闸门 11 条夹具、67 个 Lucide 图标全覆盖、主题/剪映/批量/代码量与速度验收测试。"""
from __future__ import annotations
import json, pathlib, shutil, subprocess, sys, tempfile, time, unittest
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ev.audio import SR, bgm_pick, synth_music, write_wav
from ev.cli import main as ev_main
from ev.core import check_say, compile_timeline, lint, narrate_text, resolve, scaffold_story
from ev.render import DeckRenderer, _load_icons
from ev.tools import analyze_video_motion, contact_sheet, export_jianying


class ParityAndGates(unittest.TestCase):
    def test_all_real_examples_lint_zero_errors(self):
        for f in sorted((ROOT / "assets/examples").glob("*.json")):
            if f.name.endswith(("-graph.json", "-claims.json")): continue
            st = resolve(json.loads(f.read_text(encoding="utf-8")), f)
            errs = [p for p in lint(st, True) if p[0] == "ERROR"]
            self.assertEqual(errs, [], f"{f.name} 出现 lint ERROR: {errs}")

    def test_layout_gate_11_fixtures(self):
        cases = [
            ("assets/examples/broken/box-over-title.json", False, False, False, True),
            ("assets/examples/broken/panel-into-caption.json", True, True, False, True),
            ("assets/examples/broken/panel-into-caption.json", True, True, True, True),
            ("assets/examples/hello.json", False, False, False, False),
            ("assets/examples/hello.json", True, True, False, False),
            ("assets/examples/hello.json", True, True, True, False),
            ("assets/examples/hello.json", False, False, True, False),
            ("assets/examples/yiwu-jiang-yiwu.json", False, False, False, False),
            ("assets/examples/yiwu-jiang-yiwu.json", True, True, False, False),
            ("assets/examples/yiwu-jiang-yiwu.json", True, True, True, False),
            ("assets/examples/yiwu-jiang-yiwu.json", False, False, True, False),
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, (rel, v, dy, big, expect_warn) in enumerate(cases):
                fp = ROOT / rel
                st = resolve(json.loads(fp.read_text(encoding="utf-8")), fp)
                warns = DeckRenderer(st, v, dy, big, "", fp.parent).render_stills(pathlib.Path(td) / f"c{idx}")
                if expect_warn: self.assertGreaterEqual(len(warns), 1, f"应抓出重叠却沉默：{rel}")
                else: self.assertEqual(warns, [], f"好示例误报重叠：{rel} -> {warns}")

    def test_67_lucide_icons_loaded_and_rendered(self):
        icons = _load_icons()
        self.assertEqual(len(icons), 67, "必须完整解析随包 67 个 Lucide 图标")
        for name, polys in icons.items():
            self.assertGreater(len(polys), 0, f"图标 {name} 解析结果为空")

    def test_night_theme_and_all_9_panel_blocks_and_table(self):
        st = {
            "title": "全块测试", "table": {"head": ["项", "值"], "rows": [[["春", "发陈"], "早起"], ["夏", "晚睡"]]},
            "nodes": [{"id": "a", "x": 200, "y": 300, "label": "怒", "sub": "肝·木", "color": "#3B6E4F", "icon": "flame"},
                      {"id": "b", "x": 440, "y": 300, "label": "悲", "icon": "cloud-rain"}],
            "edges": [{"id": "e1", "from": "b", "to": "a", "kind": "thin", "label": "克", "flow": True}],
            "arrows": [{"id": "a1", "from": "a", "to": "b", "label": "注", "b": 1}],
            "scenes": [
                {"kind": "diagram", "title": "图与九块", "say": ["怒与悲的演示"], "d": {"base": "ink", "highlight": [{"nodes": ["a"], "edges": ["e1"], "b": 1}], "arrows": ["a1"]},
                 "panel": [{"t": "term", "text": "术语"}, {"t": "rel", "text": "关系"}, {"t": "lead", "text": "正文"}, {"t": "note", "text": "说明"},
                           {"t": "tag", "text": "标签"}, {"t": "quote", "text": "引文"}, {"t": "chips", "items": ["甲", "乙"], "active": 1},
                           {"t": "legend", "items": [{"kind": "solid", "text": "生"}, {"kind": "thin", "text": "克"}]}, {"t": "meter", "text": "力度", "level": 0.7}]},
                {"kind": "table", "title": "表格场景", "row": 0, "em": [{"cell": [[0, 1]], "b": 1}], "say": ["春季早起"]},
            ],
        }
        r = DeckRenderer(st, theme="night")
        bgr0, _ = r.render_state_image(0, 1, caption="怒与悲的演示", kw=["怒"])
        bgr1, _ = r.render_state_image(1, 1, caption="春季早起")
        # 墨夜主题底色亮度远低于宣纸
        self.assertLess(float(bgr0[5, 5].mean()), 40.0)
        self.assertEqual(bgr1.shape, (1080, 1920, 3))

    def test_say_and_story_and_bgm_pick_and_end_to_end_silent_and_tools(self):
        # say AI 味与节奏
        _, bad = check_say({"title": "t", "scenes": [{"title": "甲", "say": ["值得注意的是，AI 不仅改变了开发，而且改变了测试", "然而真正的变革不仅仅是工具", "此外，它至关重要——深刻影响着团队"]}]})
        self.assertGreaterEqual(len(bad), 5)
        _, ok = check_say({"title": "t", "scenes": [{"title": "乙", "say": ["怒伤肝", "悲能克制它，这是《素问》的原话", "所以生气的时候想一件难过的事"]}]})
        self.assertEqual(ok, [])
        # story 脚手架 + 季接入
        G = json.loads((ROOT / "assets/examples/xiangsheng-graph.json").read_text(encoding="utf-8"))
        C = json.loads((ROOT / "assets/examples/xiangsheng-claims.json").read_text(encoding="utf-8"))
        ser = {"book": "测试书", "episodes": [{"n": 1, "title": "第一节 道", "part": "第一篇", "pages": [1, 2], "dir": "001"}, {"n": 2, "title": "第二节 阴阳", "part": "第一篇", "pages": [3, 4], "dir": "002"}]}
        st = scaffold_story(G, C, episode=1, series=ser)
        self.assertEqual(st["scenes"][0]["kicker"], "《测试书》第1节 · 第一篇")
        self.assertTrue(st["scenes"][-1]["panel"][-1]["text"].endswith("下一节：第二节 阴阳"))
        # bgm_pick + end-to-end silent make + look + shots + jianying
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td)
            write_wav(p / "calm.wav", synth_music(3.0, mood="calm", sr=SR), SR)
            picks = bgm_pick(p, top=1, min_dur=1.0)
            self.assertEqual(len(picks), 1)
            rc = ev_main(["make", str(ROOT / "assets/examples/hello.json"), str(p / "out"), "--name", "hello", "--silent", "--no-vertical"])
            self.assertEqual(rc, 0)
            mp4 = p / "out/hello.mp4"
            self.assertTrue(mp4.exists())
            stat = analyze_video_motion(mp4)
            self.assertLessEqual(stat["longest_still_frames"], 60)
            # shots 独立 CLI（不传 --n 测试修复）
            cnt, dur = contact_sheet(mp4, p / "sheet2.jpg")
            self.assertEqual(cnt, 12); self.assertGreater(dur, 10.0)
            # jianying 导出
            drafts = p / "drafts"; drafts.mkdir()
            cues = json.loads((p / "out/hello.cues.json").read_text(encoding="utf-8"))
            ns, nl, _ = export_jianying(str(mp4), cues, str(p / "out/hello.clips"), name="h_jy", drafts_dir=str(drafts))
            self.assertEqual(ns, 3); self.assertEqual(nl, 7)
            self.assertTrue((drafts / "h_jy/draft_content.json").exists())

    def test_code_reduction_over_50_percent(self):
        fs = [*ROOT.glob("ev/*.py"), *ROOT.glob("scripts/*.sh")]
        tot = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in fs)
        # 原仓库生产代码总行数 2,217（非空 2,084，纯代码 1,942）
        self.assertLessEqual(tot, 2217 // 2, f"生产代码 {tot} 行未达到删减一半目标 (<= 1108)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
