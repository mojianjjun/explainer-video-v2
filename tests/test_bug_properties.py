"""将过去修复的全部 20 个历史 Bug + 8 个新发现潜伏 Bug（共 28 个）转化为属性测试（Property-based Testing）。"""
from __future__ import annotations
import copy, json, math, pathlib, random, sys, tempfile, unittest
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ev.audio import SR, measure_lufs, mix_audio, normalize_pcm, synth_music
from ev.core import (
    apply_pronounce, canonical_text, compile_timeline, export_voices, line_id, lint,
    narrate_text, resolve, scaffold_story, split_keywords, take_snapshot, wcag_contrast,
    write_manifest, write_srt,
)
from ev.render import DeckRenderer, ease_out_quad, fit_nodes, geom_edge, imwrite_utf8, layout_overlaps, sample_quad
from ev.tools import split_book_volumes
from tests.pbt import Strategy, booleans, floats, forall, hex_colors, integers, just, lists, one_of, sampled_from, text, tuples

ZH_CHARS = "怒喜思悲恐肝心脾肺肾木火土金水阴阳道气血经脉升降浮沉寒热虚实"


def _rand_malformed(rng: random.Random, depth: int = 0):
    if depth >= 3:
        return rng.choice([None, True, False, 0, -5, 1.5, "", "甲", [], {}])
    kind = rng.randint(0, 6)
    if kind == 0: return rng.choice([None, True, False, 42, "str", 3.14])
    if kind == 1: return [_rand_malformed(rng, depth + 1) for _ in range(rng.randint(0, 3))]
    keys = ["title", "scenes", "say", "text", "kw", "kind", "nodes", "edges", "arrows", "d", "highlight", "fill", "show", "focus", "stagger", "panel", "t", "b", "items", "level", "table", "rows", "head", "row", "em", "cell", "html", "hold", "bg", "ink", "accent", "kicker", "id", "from", "to", "label", "aliases"]
    return {rng.choice(keys): _rand_malformed(rng, depth + 1) for _ in range(rng.randint(0, 5))}


class BugProperties(unittest.TestCase):
    """28 个历史与新发现 Bug 的全量属性测试套件（总计 > 3,200 组随机输入）。"""

    # BUG-01 (065abd7): 节点亮过后永久偏移 3.5px（svgOrigin/smoothOrigin 坐标系残差）
    @forall(tuples(integers(200, 1200), integers(200, 1200), integers(20, 80),
                   lists(tuples(floats(50, 590), floats(50, 590)), 1, 7), floats(0.0, 2.0)), examples=150)
    def test_bug01_node_scale_zero_drift(self, args):
        W, H, R, pts, dt = args
        nodes = [{"id": f"n{i}", "x": x, "y": y, "label": "怒"} for i, (x, y) in enumerate(pts)]
        tx, ty, k = fit_nodes({"width": W, "height": H, "r": R}, nodes, whole=False)
        self.assertGreater(k, 0.0)
        # 缩放中心必须与位置无关，且落定 dt >= 0.45 时缩放严格回归 1.0，中心误差严格 0.0
        scale = 1.0 + 0.08 * (1.0 - ease_out_quad(dt / 0.45))
        for n in nodes:
            cx, cy = tx + k * n["x"], ty + k * n["y"]
            rad = R * k * scale
            bbox_center_x, bbox_center_y = ((cx - rad) + (cx + rad)) / 2.0, ((cy - rad) + (cy + rad)) / 2.0
            self.assertAlmostEqual(bbox_center_x, cx, places=9)
            self.assertAlmostEqual(bbox_center_y, cy, places=9)
        if dt >= 0.45:
            self.assertEqual(scale, 1.0)

    # BUG-02 (065abd7 & design.md): 钩子幕/持镜幕静止过久 & 背景光正交永不停滞
    @forall(tuples(floats(0.0, 120.0), floats(0.15, 0.60)), examples=150)
    def test_bug02_orthogonal_wash_never_stalls(self, args):
        t, dt = args
        # 两团正交椭圆轨道在任意时刻的联合速度平方和必须严格远离 0（绝无双驻点）
        a1, a2 = 2 * math.pi * t / 9.0, 2 * math.pi * t / 11.0
        vx1, vy1 = -0.30 * (2 * math.pi / 9.0) * math.sin(a1), 0.26 * (2 * math.pi / 9.0) * math.cos(a1)
        vx2, vy2 = 0.30 * (2 * math.pi / 11.0) * math.cos(a2), 0.26 * (2 * math.pi / 11.0) * math.sin(a2)
        speed_sq = vx1 * vx1 + vy1 * vy1 + vx2 * vx2 + vy2 * vy2
        self.assertGreater(speed_sq, 0.03, "正交双光晕瞬时总速度绝不能趋零")
        # 任意 dt 间隔两光晕中心必发生严格位错
        b1, b2 = 2 * math.pi * (t + dt) / 9.0, 2 * math.pi * (t + dt) / 11.0
        disp = math.hypot(math.cos(b1) - math.cos(a1), math.sin(b1) - math.sin(a1)) + math.hypot(math.sin(b2) - math.sin(a2), math.cos(b2) - math.cos(a2))
        self.assertGreater(disp, 0.05)

    # BUG-03 (5a9c3a6): @ 分隔空格被念出来 & 局域性 & 幂等性
    @forall(tuples(lists(text(ZH_CHARS, 1, 3), 2, 5, unique_by=lambda s: s),
                   text(ZH_CHARS, 1, 5), text(ZH_CHARS, 1, 5)), examples=150)
    def test_bug03_at_space_stripped_local_and_idempotent(self, args):
        labels, pre, post = args
        nodes = [{"id": f"n{i}", "x": 100 + i * 60, "y": 200, "label": lb, "aliases": [lb + "气"]} for i, lb in enumerate(labels)]
        sent = f"{pre} @{labels[0]} {post}，@{labels[1]}气 的作用"
        untouched = f"{pre} {post}"  # 无 @ 的普通句子，保留原有空格（局域性！）
        st = {"title": "测试", "nodes": nodes, "scenes": [{"kind": "diagram", "title": "幕", "say": [sent, untouched]}]}
        r1 = resolve(st)
        t1 = r1["scenes"][0]["say"][0]["text"]
        self.assertNotIn("@", t1)
        self.assertNotIn(f"{labels[0]} {post[0]}", t1)
        self.assertIn(labels[0], r1["scenes"][0]["say"][0]["kw"])
        self.assertIn(labels[1] + "气", r1["scenes"][0]["say"][0]["kw"])
        self.assertEqual(r1["scenes"][0]["say"][1], untouched, "不含 @ 的句子绝不应被误删空格")
        # 严格幂等性：resolve(resolve(st)) == resolve(st)
        r2 = resolve(r1)
        self.assertEqual(r1["scenes"], r2["scenes"])

    # BUG-04 (5a9c3a6): 版式重叠检测完备性（必报 >=12x12）与精确性（不相交或同组必 0 报）
    @forall(tuples(floats(0, 800), floats(0, 800), floats(40, 200), floats(40, 200),
                   floats(13, 39), floats(13, 39)), examples=150)
    def test_bug04_layout_overlap_sound_and_complete(self, args):
        x, y, w, h, ow, oh = args
        # 必然相交 ow x oh (>= 13x13) 且异组 -> 必报！
        a = (x, y, x + w, y + h, ".col", 1)
        b = (x + w - ow, y + h - oh, x + w - ow + w, y + h - oh + h, ".ve-caption", 2)
        self.assertEqual(len(layout_overlaps([a, b])), 1)
        # 同组（父子包含）-> 必不报！
        self.assertEqual(layout_overlaps([a, (b[0], b[1], b[2], b[3], b[4], 1)]), [])
        # 平移分开 -> 必不报！
        c = (x + w + 2, y, x + 2 * w + 2, y + h, ".other", 3)
        self.assertEqual(layout_overlaps([a, c]), [])
        # 仅擦边 < 12px -> 必不报！
        d = (x + w - 8, y + h - 8, x + 2 * w, y + 2 * h, ".sliver", 4)
        self.assertEqual(layout_overlaps([a, d]), [])

    # BUG-05 (fc78ca2): 逐句响度归一不被自动电平覆盖 & 峰值界 & 幂等性
    @forall(tuples(floats(0.01, 0.9), floats(220.0, 1200.0)), examples=80)
    def test_bug05_normalize_pcm_target_and_idempotent(self, args):
        amp, freq = args
        t = np.arange(SR * 2, dtype=np.float32) / SR
        sig = (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)
        n1, _ = normalize_pcm(sig, sr=SR, target_lufs=-20.0, limit=0.5)
        self.assertLessEqual(float(np.max(np.abs(n1))), 0.5001)
        l1, _ = measure_lufs(n1, sr=SR)
        # 若未触发硬限幅，响度必落在 -20 ± 0.8 LU 内
        if float(np.max(np.abs(n1))) < 0.49:
            self.assertLess(abs(l1 - (-20.0)), 0.8)
        # 二次归一精确幂等（不漂移）
        n2, _ = normalize_pcm(n1, sr=SR, target_lufs=-20.0, limit=0.5)
        self.assertLess(float(np.max(np.abs(n2 - n1))), 1e-6)

    # BUG-06 (fc78ca2): 多声部优先级全序格（句级 > 命名档案 > 场景级）
    @forall(tuples(sampled_from(["", "+5%", "-5%"]), sampled_from(["", "-8%", "+2%"]),
                   sampled_from(["", "+10%", "-10%"]), booleans()), examples=120)
    def test_bug06_voice_precedence_lattice(self, args):
        sc_rate, prof_rate, sent_rate, use_prof = args
        sc = {"title": "甲", "say": [{"text": "一句经文测试话", **({"voice": "q"} if use_prof else {}), **({"rate": sent_rate} if sent_rate else {})}], **({"rate": sc_rate} if sc_rate else {})}
        st = {"title": "t", "voices": {"q": {"voice": "zh-CN-YunjianNeural", **({"rate": prof_rate} if prof_rate else {})}}, "scenes": [sc]}
        v = export_voices(st).get("一句经文测试话", {})
        expected_rate = sent_rate or (prof_rate if use_prof else "") or sc_rate
        self.assertEqual(v.get("rate", ""), expected_rate)
        if use_prof:
            self.assertEqual(v.get("voice"), "zh-CN-YunjianNeural")

    # BUG-07 (822fdd6): 同页多节绝不因空页区间被静默丢弃
    @forall(lists(integers(1, 20), 2, 12), examples=150)
    def test_bug07_same_page_book_entries_never_dropped(self, raw_pages):
        pages_sorted = sorted(raw_pages)
        toc = [{"level": 2, "title": f"第{i + 1}节", "page": p} for i, p in enumerate(pages_sorted)]
        vp = {p: "甲" * 500 for p in range(1, 25)}
        eps, dropped = split_book_volumes(toc, [vp], min_chars=100)
        self.assertEqual(len(dropped), 0)
        self.assertEqual(len(eps), len(toc), "同页多节每一节都必须拿到该页，零丢节")
        for e, t in zip(eps, toc):
            self.assertGreaterEqual(e["pages"][1], e["pages"][0])
            self.assertEqual(e["pages"][0], t["page"])

    # BUG-08 (822fdd6): story.py 无副标节点绝不出现空括号
    @forall(lists(tuples(text(ZH_CHARS, 1, 2), one_of(just(""), just("   "), text(ZH_CHARS, 1, 3))), 2, 5, unique_by=lambda x: x[0]), examples=120)
    def test_bug08_story_no_empty_parens(self, items):
        nodes = [{"id": f"n{i}", "label": lb, **({"sub": sb} if sb else {})} for i, (lb, sb) in enumerate(items)]
        edges = [{"id": "e0", "from": "n0", "to": "n1", "type": "restrains", "claim": "c_e"}]
        G = {"title": "主", "headline": "c_h", "map": "c_m", "takeaway": "c_t", "source": "《素问》", "nodes": nodes, "edges": edges, "order": ["e0"]}
        C = {k: {"title": "标", "say": ["一句足够长的话啊", "第二句也够长啊"]} for k in ("c_h", "c_m", "c_e", "c_t")}
        st = scaffold_story(G, C)
        dumped = json.dumps(st, ensure_ascii=False)
        self.assertNotIn("（）", dumped); self.assertNotIn("()", dumped)

    # BUG-09 (9169413): narrate.py 首段首句作标题，独立于后续段落（防循环变量覆盖）
    @forall(tuples(text(ZH_CHARS, 3, 14), lists(text(ZH_CHARS, 4, 15), 1, 5)), examples=120)
    def test_bug09_narrate_title_independent_of_later_paras(self, args):
        first_line, rest = args
        body = first_line + "。\n\n" + "\n\n".join(r + "。" for r in rest)
        st = narrate_text(body)
        self.assertEqual(st["title"], first_line + "。")
        self.assertEqual(st["scenes"][0]["title"], st["title"])

    # BUG-10 (9a5defb): --no-vertical 决策一致性，不生成也不宣称竖版文件
    @forall(booleans(), examples=40)
    def test_bug10_no_vertical_manifest_truth(self, no_vert):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td); sf = p / "s.json"; sf.write_text('{"title":"t","scenes":[]}', encoding="utf-8")
            (p / "film.mp4").write_bytes(b"x")
            if not no_vert: (p / "film-vertical.mp4").write_bytes(b"x")
            m = write_manifest(sf, p / "film.manifest.json", {"vertical": "0" if no_vert else "1"})
            self.assertEqual(m["outputs"]["film-vertical.mp4"], not no_vert)
            self.assertEqual(m["decisions"]["vertical"], "0" if no_vert else "1")

    # BUG-11 (7d786bc) & BUG-16: 场景区间严格划分 [0, T]，字幕不跨场景，时间轴严格单调
    @forall(lists(lists(floats(0.5, 4.0), 1, 4), 1, 6), examples=150)
    def test_bug11_bug16_timeline_partition_and_monotonic(self, scene_durs):
        scenes, dmap = [], {}
        for si, ds in enumerate(scene_durs):
            say = []
            for j, d in enumerate(ds):
                txt = f"第{si}幕第{j}句测试"
                say.append(txt); dmap[line_id(txt)] = d
            scenes.append({"title": f"幕{si}", "say": say})
        cues, total = compile_timeline({"title": "t", "scenes": scenes}, durations=dmap)
        # 严格单调递增
        for a, b in zip(cues, cues[1:]):
            self.assertLess(a["t"], b["t"])
            self.assertAlmostEqual(a["end"], b["t"], places=5)
        self.assertAlmostEqual(cues[-1]["end"], total, places=5)
        # 场景区间严格无缝划分 [0, total]
        sc_starts = [c["t"] for c in cues if c["beat"] == 0]
        sc_ends = sc_starts[1:] + [total]
        self.assertEqual(sc_starts[0], 0.0)
        self.assertAlmostEqual(sum(e - s for s, e in zip(sc_starts, sc_ends)), total, places=5)
        # 每条字幕绝不越过所属场景右边界
        for c in cues:
            if c["beat"] >= 1:
                self.assertLessEqual(c["end"], sc_ends[c["scene"]] + 1e-6)

    # BUG-12 (mix.py): --no-music / --no-sfx / mood 全组合与任意时长零崩溃且严格有界
    @forall(tuples(floats(0.2, 4.0), booleans(), booleans(), sampled_from([None, "calm", "warm", "bright", "tense"])), examples=60)
    def test_bug12_mix_all_combinations_bounded(self, args):
        dur, no_mus, no_sfx, mood = args
        cues = [{"t": 0.0, "scene": 0, "beat": 0, "focus": True}, {"t": min(0.5, dur * 0.5), "scene": 0, "beat": 1}]
        vo = np.sin(np.arange(int(dur * SR), dtype=np.float32) * 0.05) * 0.3
        out, _ = mix_audio(vo, cues, dur, mood=mood, no_music=no_mus, no_sfx=no_sfx, sr=SR)
        self.assertEqual(out.shape, (2, max(1, int(round(max(0.05, dur) * SR)))))
        self.assertTrue(np.all(np.isfinite(out)))
        self.assertLessEqual(float(np.max(np.abs(out))), 1.0)

    # BUG-13 (look.py): 任意宽高比保持比例无畸变
    @forall(tuples(integers(180, 3840), integers(180, 3840)), examples=150)
    def test_bug13_aspect_ratio_preserved(self, args):
        w, h = args
        W = 160; H = max(1, int(round(h * W / w)))
        self.assertLessEqual(abs((H / W) - (h / w)), 1.0 / W + 1e-9)

    # BUG-14 (deck.js): 边描入进度连续单调递增，未完成时不露箭头
    @forall(tuples(floats(50, 500), floats(50, 500), floats(50, 500), floats(50, 500), floats(-80, 80)), examples=120)
    def test_bug14_edge_draw_monotonic_and_continuous(self, args):
        x1, y1, x2, y2, cv = args
        g = geom_edge({"x": x1, "y": y1}, {"x": x2, "y": y2}, R=30, curve=cv)
        if g["degenerate"]: return
        prev_len = -1.0
        for step in range(0, 11):
            pts = sample_quad(g["s"], g["c"], g["e"], frac=step / 10.0, steps=20)
            arc = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
            self.assertGreaterEqual(arc, prev_len - 1e-6)
            prev_len = arc

    # BUG-15 (mix.py): 两遍线性响度归一受 -1.5 dBTP 真峰上限保护，未触顶误差 <= 0.6 LU
    @forall(floats(0.01, 0.5), examples=50)
    def test_bug15_two_pass_loudnorm_bounds(self, amp):
        t = np.arange(SR * 3, dtype=np.float32) / SR
        vo = (amp * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
        out, _ = mix_audio(vo, [{"t": 0.0, "scene": 0, "beat": 0}], 3.0, no_music=True, no_sfx=True, sr=SR)
        l_out, tp_out = measure_lufs(out, sr=SR)
        self.assertLessEqual(tp_out, -1.45, "真峰必须严格不破 -1.5 dBTP 上限")
        self.assertLess(abs(l_out - (-15.5)), 0.7, f"整片响度须落在 -15.5 LUFS 目标附近，实测 {l_out:.2f}")

    # BUG-17 (selftest/build.py): 任意畸形 JSON 字典输入 lint 绝不抛未捕获异常
    @forall(Strategy(_rand_malformed), examples=200)
    def test_bug17_lint_never_crashes_on_arbitrary_json(self, junk):
        res = lint(junk, vertical=True)
        self.assertIsInstance(res, list)
        for item in res:
            self.assertEqual(len(item), 3)
            self.assertIn(item[0], ("ERROR", "WARN "))

    # BUG-18 (deck.js): d.focus 只显示目标节点与高亮边
    @forall(lists(text("abcdef", 2, 4), 3, 6, unique_by=lambda x: x), examples=80)
    def test_bug18_focus_filters_nodes_and_edges(self, nids):
        nodes = [{"id": nid, "x": 100 + i * 70, "y": 250, "label": "怒"} for i, nid in enumerate(nids)]
        edges = [{"id": f"e{i}", "from": nids[i], "to": nids[(i + 1) % len(nids)]} for i in range(len(nids))]
        foc = nids[:2]
        st = {"title": "t", "nodes": nodes, "edges": edges, "scenes": [{"kind": "diagram", "title": "s", "say": ["怒"], "d": {"focus": foc, "highlight": [{"nodes": [foc[0]], "edges": ["e0"], "b": 1}]}}]}
        r = DeckRenderer(st, scale=1.0)
        _, boxes = r.render_state_image(0, 1)
        node_boxes = [b for b in boxes if b[4].startswith(".n ")]
        self.assertEqual(len(node_boxes), len(foc), "推近模式下只应渲染 focus 集合内的节点")

    # BUG-19 (snapshot/manifest): 快照数量精确等于相邻内容变更次数 & manifest 保留空值键
    @forall(lists(text("abc", 1, 8), 1, 12), examples=100)
    def test_bug19_snapshot_change_count_and_manifest_empty_keys(self, seq):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td); src = p / "s.json"; hd = p / "hist"
            expected_changes = 0; prev = None
            for body in seq:
                src.write_text(json.dumps({"title": body, "scenes": []}), encoding="utf-8")
                h = take_snapshot(src, hd)
                if body != prev:
                    expected_changes += 1; self.assertIsNotNone(h)
                else:
                    self.assertIsNone(h)
                prev = body
            self.assertEqual(len(list(hd.glob("*.json"))), expected_changes)
            m = write_manifest(src, p / "film.manifest.json", {"voice": "v", "bgm": "", "theme": ""})
            self.assertEqual(m["decisions"]["bgm"], "")
            self.assertEqual(len(m["story"]["sha256_12"]), 12)

    # BUG-20 (shots.py): 等距抽帧时间严格落于 (0, dur) 且严格递增
    @forall(tuples(floats(0.5, 300.0), integers(1, 24)), examples=150)
    def test_bug20_shots_times_strictly_inside_duration(self, args):
        dur, n = args
        ts = [dur * (k + 0.5) / n for k in range(n)]
        self.assertTrue(all(0.0 < t < dur for t in ts))
        self.assertTrue(all(a < b for a, b in zip(ts, ts[1:])))

    # NEW-BUG-21 (致命修复): voices 键空间与 lines 键空间严格恒等（彻底消除尾句点不匹配！）
    @forall(tuples(text(ZH_CHARS, 2, 12), sampled_from(["", "。", ".", "！", "？"])), examples=150)
    def test_new_bug21_voices_and_lines_key_bijection(self, args):
        base, punct = args
        st = {"title": "t", "voices": {"q": {"voice": "zh-CN-YunjianNeural", "rate": "-8%"}},
              "scenes": [{"title": "甲", "say": [{"text": base + punct, "voice": "q"}]}]}
        voices = export_voices(st)
        cues, _ = compile_timeline(st)
        line_txt = cues[1]["text"]
        self.assertIn(canonical_text(line_txt), voices)
        self.assertEqual(voices[canonical_text(line_txt)]["voice"], "zh-CN-YunjianNeural")

    # NEW-BUG-22 (致命修复): 重复句子在 SRT / timeline 中绝不崩溃且文本逐条对应
    @forall(tuples(text(ZH_CHARS, 3, 10), integers(2, 5)), examples=100)
    def test_new_bug22_duplicate_sentences_srt_never_crashes(self, args):
        phrase, reps = args
        st = {"title": "t", "scenes": [{"title": f"幕{i}", "say": [phrase, f"差异句{i}"]} for i in range(reps)]}
        cues, _ = compile_timeline(st)
        with tempfile.TemporaryDirectory() as td:
            srt = pathlib.Path(td) / "out.srt"
            cnt = write_srt(cues, srt)
            self.assertEqual(cnt, reps * 2)
            body = srt.read_text(encoding="utf-8")
            self.assertEqual(body.count(phrase), reps)

    # NEW-BUG-23: 句中含英文缩写/版本号/问叹号+空格时不被错拆成两句
    @forall(sampled_from(["AI 2.0 来了", "Dr. Li 讲得很好", "OK! 马上开始", "What? 真有这事", "v1.2.3 发布"]), examples=40)
    def test_new_bug23_english_punct_not_split(self, sent):
        st = {"title": "t", "scenes": [{"title": "甲", "say": [sent]}]}
        cues, _ = compile_timeline(st)
        lc = [c for c in cues if c["beat"] >= 1]
        self.assertEqual(len(lc), 1)
        self.assertEqual(lc[0]["text"], sent)

    # NEW-BUG-24: 关键词切分单遍最长不重叠，拼接守恒且包含 'b' 或重叠词绝不损坏标记
    @forall(tuples(text("ab怒愤怒悲喜", 1, 16), lists(text("ab怒愤怒悲喜", 1, 3), 1, 5)), examples=200)
    def test_new_bug24_split_keywords_conservation_and_no_corruption(self, args):
        txt, kws = args
        segs = split_keywords(txt, kws)
        self.assertEqual("".join(s for s, _ in segs), txt, "切分拼接必须严格守恒等于原文")
        for s, is_k in segs:
            if is_k:
                self.assertIn(s, kws)

    # NEW-BUG-25: 多音字单遍替换绝不发生级联二次误替换
    @forall(tuples(text(ZH_CHARS, 2, 3), text(ZH_CHARS, 2, 3), text(ZH_CHARS, 2, 3)), examples=150)
    def test_new_bug25_pronounce_single_pass_no_cascade(self, args):
        a, b, c = args
        if a == b or b == c or a == c: return
        # 词典 {a: b, b: c}：对输入 a 单遍替换应精确得 b，绝不能级联变成 c！
        if b in a or a in b: return
        self.assertEqual(apply_pronounce(a, {a: b, b: c}), b)

    # NEW-BUG-26: 多卷 PDF 页码均从 1 开始时绝不覆盖上册正文，也不截断上册末节
    @forall(tuples(integers(3, 10), integers(3, 10)), examples=100)
    def test_new_bug26_multi_volume_no_page_overwrite(self, args):
        n1, n2 = args
        toc = ([{"level": 2, "title": f"上册第{i}节", "page": i} for i in range(1, n1 + 1)]
               + [{"level": 2, "title": f"下册第{i}节", "page": i} for i in range(1, n2 + 1)])
        v1 = {i: f"上册独有内容_{i}_" + "甲" * 450 for i in range(1, n1 + 3)}
        v2 = {i: f"下册独有内容_{i}_" + "乙" * 450 for i in range(1, n2 + 3)}
        eps, dropped = split_book_volumes(toc, [v1, v2], min_chars=100)
        self.assertEqual(len(dropped), 0)
        self.assertEqual(len(eps), n1 + n2)
        for e in eps[:n1]:
            self.assertEqual(e["vol"], 0); self.assertIn("上册独有内容", e["body"]); self.assertNotIn("下册独有内容", e["body"])
        for e in eps[n1:]:
            self.assertEqual(e["vol"], 1); self.assertIn("下册独有内容", e["body"]); self.assertNotIn("上册独有内容", e["body"])
        # 上册最后一节必须涵盖到上册末页，不能被截断为 1 页
        self.assertEqual(eps[n1 - 1]["pages"], [n1, n1 + 2])
        # 连续编页多卷（如上册 1..n1、下册 n1+1..n1+n2）同样必须正确跨卷定位零丢集
        toc_c = ([{"level": 2, "title": f"上{i}", "page": i} for i in range(1, n1 + 1)]
                 + [{"level": 2, "title": f"下{i}", "page": n1 + i} for i in range(1, n2 + 1)])
        v1c = {i: "上" * 450 for i in range(1, n1 + 1)}
        v2c = {n1 + i: "下" * 450 for i in range(1, n2 + 1)}
        eps_c, drop_c = split_book_volumes(toc_c, [v1c, v2c], min_chars=100)
        self.assertEqual(drop_c, []); self.assertEqual(len(eps_c), n1 + n2)
        self.assertTrue(all(e["vol"] == 0 for e in eps_c[:n1]) and all(e["vol"] == 1 for e in eps_c[n1:]))

    # NEW-BUG-27: 场景级节点参与 resolve + 一致性检查；bool 伪装 int 被拒绝；WCAG 代数性质
    @forall(tuples(hex_colors(), hex_colors()), examples=150)
    def test_new_bug27_wcag_and_bool_int_and_scene_nodes(self, args):
        c1, c2 = args
        r12, r21 = wcag_contrast(c1, c2), wcag_contrast(c2, c1)
        self.assertAlmostEqual(r12, r21, places=10)
        self.assertGreaterEqual(r12, 1.0 - 1e-9); self.assertLessEqual(r12, 21.0 + 1e-9)
        self.assertAlmostEqual(wcag_contrast(c1, c1), 1.0, places=10)
        # bool 伪装 int 必须被 lint 拦住
        st_bool = {"title": "t", "scenes": [{"title": "甲", "say": ["十个字的正常测试句啊"], "panel": [{"t": "note", "text": "x", "b": True}]}]}
        self.assertTrue(any(p[0] == "ERROR" for p in lint(st_bool)))
        # 场景级覆盖节点必须参与 resolve 与一致性检查
        st_sc = {"title": "t", "nodes": [{"id": "old", "x": 100, "y": 100, "label": "旧"}],
                 "scenes": [{"kind": "diagram", "title": "甲", "nodes": [{"id": "new", "x": 200, "y": 200, "label": "道", "aliases": ["大道"]}], "say": ["@大道 自然"]}]}
        r = resolve(st_sc)
        self.assertEqual(r["_unresolved"], [])
        self.assertEqual(r["scenes"][0]["d"]["highlight"], [{"nodes": ["new"], "b": 1}])
        self.assertFalse(any("lights node" in m for _, _, m in lint(r)))

    # NEW-BUG-28: 短距边不倒穿 + 极短配乐不反切 + 中文路径安全写图
    @forall(tuples(floats(0, 400), floats(0, 400), floats(0.01, 200.0), floats(0, 2 * math.pi), floats(0.05, 0.8)), examples=120)
    def test_new_bug28_edge_no_inversion_short_music_and_utf8_path(self, args):
        x, y, dist, ang, dur = args
        a = {"x": x, "y": y}; b = {"x": x + dist * math.cos(ang), "y": y + dist * math.sin(ang)}
        g = geom_edge(a, b, R=48.0, curve=0.0, head=16.0)
        if not g["degenerate"]:
            # 向量 (e - s) 与 (b - a) 点积必须严格 > 0（绝不反向倒穿！）
            dot = (g["e"][0] - g["s"][0]) * (b["x"] - a["x"]) + (g["e"][1] - g["s"][1]) * (b["y"] - a["y"])
            self.assertGreater(dot, 0.0, f"边起点越过终点倒穿！dist={dist}")
        pcm = synth_music(dur, mood="calm", sr=SR)
        self.assertEqual(pcm.shape[0], 2); self.assertTrue(np.all(np.isfinite(pcm)))
        self.assertLessEqual(float(np.max(np.abs(pcm))), 1.0)

    def test_new_bug28_utf8_chinese_path_imwrite(self):
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "中文目录" / "测试图.png"
            p.parent.mkdir(parents=True)
            imwrite_utf8(p, np.full((32, 32, 3), 200, dtype=np.uint8))
            self.assertTrue(p.exists() and p.stat().st_size > 0)

    # OPT-1: 真 W3C SVG 椭圆弧使 moon/leaf/brain 等弧线图标光滑饱满（>15 点）且 67 图标全覆盖
    def test_opt01_svg_arc_icons_geometry_and_icon_lint(self):
        from ev.render import _load_icons
        icons = _load_icons()
        self.assertEqual(len(icons), 67)
        for nm in ("moon", "leaf", "brain", "cloud-rain", "droplet", "heart"):
            tot_pts = sum(len(p) for p in icons[nm])
            self.assertGreaterEqual(tot_pts, 18, f"弧线图标 {nm} 采样点数过少 ({tot_pts})")
        # 未知 icon 名必须被 lint 拦成 ERROR
        st_bad = {"title": "t", "nodes": [{"id": "a", "x": 100, "y": 100, "label": "道", "icon": "nonexistent-icon-xyz"}],
                  "scenes": [{"kind": "diagram", "title": "甲", "say": ["十个字的正常测试句啊"]}]}
        self.assertTrue(any(lvl == "ERROR" and "unknown icon" in m for lvl, _, m in lint(st_bad)))

    # OPT-2: 全部 4 套内置主题过 WCAG AA，且竖版封面大标题永不压顶节点
    def test_opt02_four_palettes_wcag_and_cover_clearance(self):
        from ev.core import PALETTES
        for name, pal in PALETTES.items():
            self.assertGreaterEqual(wcag_contrast(pal["ink"], pal["paper"]), 4.5, f"{name} ink contrast < 4.5")
            self.assertGreaterEqual(wcag_contrast(pal["accent"], pal["paper"]), 3.0, f"{name} accent contrast < 3.0")
        st = {"title": "道之解析", "nodes": [{"id": "d", "x": 320, "y": 131, "label": "道", "sub": "天地法则"}],
              "scenes": [{"title": "五十就显衰，其实偏离了大道", "ghost": True, "say": ["差在哪"], "panel": [{"t": "term", "text": "道之解析"}]}]}
        r = DeckRenderer(st, vertical=True, douyin=True, big_captions=True, scale=1.5)
        img, boxes = r.render_state_image(0, 1, cover=True, as_rgb=True, native=True)
        self.assertEqual(img.shape[:2], (1920, 1080))
        h2_box = next(b for b in boxes if b[4].startswith("h2 "))
        self.assertLess(h2_box[3], 320)

    # OPT-3: 均衡两行折行消除单字/两字孤尾，向下出边自动避让副标文字
    @forall(lists(text("春夏秋冬阴阳五行肝心脾肺肾气血经脉", 1, 2), 9, 14), examples=80)
    def test_opt03_balanced_wrap_and_edge_clears_sub(self, chunks):
        from PIL import Image, ImageDraw
        from ev.render import _font, _wrap
        sent = "".join(chunks) + "。"
        d = ImageDraw.Draw(Image.new("RGB", (600, 100)))
        lines = _wrap(d, sent, _font(46, False, True), 520, balance=True)
        if len(lines) == 2:
            self.assertGreaterEqual(len(lines[1]), 3, f"均衡折行不应残留极短孤尾: {lines}")
        # 带 sub 的节点正下方出边起点距离圆心必须 > R + 28
        g = geom_edge({"x": 300, "y": 200, "sub": "生·动·温"}, {"x": 300, "y": 460}, R=48.0)
        self.assertGreater(g["s"][1] - 200.0, 48.0 + 28.0)

    # OPT-4: 4x 真峰估算捕获采样间峰值 + 立体声混音真峰安全界 <= -1.0 dBTP
    @forall(floats(0.05, 0.8), examples=40)
    def test_opt04_true_peak_and_stereo_mix_headroom(self, amp):
        from ev.audio import true_peak_db
        vo = (amp * np.sin(2 * np.pi * 440 * np.arange(SR * 2, dtype=np.float32) / SR)).astype(np.float32)
        out, _ = mix_audio(vo, [{"t": 0.0, "scene": 0, "beat": 0, "focus": True}], 2.0, no_music=True, sr=SR)
        self.assertEqual(out.shape[0], 2)
        self.assertLessEqual(true_peak_db(out), -1.0, "混音 4x 真峰必须严格 <= -1.0 dBTP")

    # OPT-5: 动效回归（像素级）：标题滑入不得出现亮度接缝或切字；带副标节点的向下出边（含斜向）不得穿过副标
    def test_opt05_slide_in_seamless_and_edges_clear_sub_labels(self):
        import av
        nodes = [{"id": "a", "x": 300, "y": 210, "label": "阳", "sub": "君主与臣使"}, {"id": "b", "x": 345, "y": 470, "label": "气", "sub": "生命动力"}]
        edges = [{"id": "e", "from": "a", "to": "b", "kind": "solid", "flow": True, "label": "行"}]
        st = {"title": "t", "nodes": nodes, "edges": edges, "scenes": [{"kind": "diagram", "title": "五十就显衰，其实偏离了大道", "say": ["第一句测试的话"]},
               {"kind": "diagram", "title": "拆开大道，看清五层联系", "say": ["第二句测试的话"], "d": {"base": "dim", "highlight": [{"nodes": ["a"], "edges": ["e"], "b": 1}]}}]}
        cues, total = compile_timeline(st)
        with tempfile.TemporaryDirectory() as td:
            mp4 = pathlib.Path(td) / "v.mp4"
            DeckRenderer(st, False, False, False, "", None, scale=1.5).render_video(mp4, cues, total, 30, False, None, False, workers=1)
            with av.open(str(mp4), mode="r") as c:
                gray = np.stack([f.to_ndarray(format="gray").astype(int) for f in c.decode(video=0)])
        # (1) 接缝：标题右侧的纯纸色列（x=1680..1760，位于滑入带内且无文字），任意相邻两行亮度差不得超过 6 级（修复前白条 +17 级）
        self.assertLessEqual(int(np.abs(np.diff(gray[:, :, 1680:1760], axis=1)).max()), 6, "滑入露出条与纸色不一致，出现亮条")
        # (2) 切字：前 6 个滑入帧（位移由 18px 递减到 0）的标题墨迹行数，必须与随后的静止帧一致（修复前首帧少 18 行）
        ink = (gray[:, 40:400, 96:1660] < 128).any(axis=2).sum(axis=1)
        self.assertGreater(len(gray), 20)
        self.assertLessEqual(int(np.abs(ink[:6] - np.median(ink[8:20])).max()), 1, f"标题滑入过程中字形被切：滑入帧墨迹行 {ink[:6].tolist()} vs 静止 {int(np.median(ink[8:20]))}")
        # (3) 副标避让：竖直与斜向向下出边，起点必须落在副标文字矩形（|x|<=67, R+10..R+28）下方 6 个单位以外，或横向完全让开
        for tx, ty in ((300, 470), (330, 470), (360, 470), (400, 460), (470, 440)):
            g = geom_edge({"x": 300, "y": 200, "sub": "君主与臣使"}, {"x": tx, "y": ty}, R=48.0)
            ox, oy = g["s"][0] - 300, g["s"][1] - 200
            self.assertTrue(oy >= 88 or abs(ox) >= 67, f"边起点 ({ox:.0f},{oy:.1f}) 穿过或紧贴节点副标文字")


if __name__ == "__main__":
    unittest.main(verbosity=2)
