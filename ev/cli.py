"""统一极速 CLI：覆盖原 22 个脚本全部能力，音画/横竖/图文全并发一步出片。"""
from __future__ import annotations
import argparse, json, os, pathlib, sys, time
from concurrent.futures import ThreadPoolExecutor
from .audio import SR, assemble_voice, bgm_pick, encode_aac_blob, lay_voice_track, mix_audio, synth_music, tts_run, write_wav
from .core import SKILL_ROOT, check_say, compile_timeline, dump_json, export_voices, lint, load_json, narrate_text, resolve, scaffold_story, take_snapshot, write_manifest, write_publish, write_srt
from .render import DeckRenderer
from .tools import analyze_video_motion, book_cmd, contact_sheet, export_jianying, review_stills, verify_voice

_rd_lines = lambda p: [tuple(l.split("\t", 1)) for l in pathlib.Path(p).read_text(encoding="utf-8").splitlines() if "\t" in l]


def run_make(a: argparse.Namespace) -> int:
    t0, src, out, name = time.perf_counter(), pathlib.Path(a.input).resolve(), pathlib.Path(a.outdir).resolve(), a.name; out.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".txt": st_raw = narrate_text(src.read_text(encoding="utf-8"), a.title or ""); sf = out / f"{name}.story.json"; dump_json(sf, st_raw)
    else: sf, st_raw = src, load_json(src)
    take_snapshot(sf, out / f"{name}.history"); story = resolve(st_raw, sf); [print(f"WARN  story: @{nm} 未匹配到节点或别名", file=sys.stderr) for nm in sorted(set(story.get("_unresolved") or []))]
    ps = lint(story, not a.no_vertical); [print(f"{l} {w}: {m}", file=sys.stderr) for l, w, m in ps]
    errs = sum(p[0] == "ERROR" for p in ps); print(f"lint: {errs} errors, {len(ps) - errs} warnings", file=sys.stderr)
    if errs: return 2
    pron = load_json(SKILL_ROOT / "assets/pronounce.json") if (SKILL_ROOT / "assets/pronounce.json").exists() else {}; pron.update(story.get("pronounce") or {}); voices = export_voices(story)
    dump_json(out / f"{name}.pronounce.json", pron); dump_json(out / f"{name}.voices.json", voices)
    cues0, total0 = compile_timeline(story); uniq = list(dict.fromkeys((c["line_id"], c["text"]) for c in cues0 if c["beat"] >= 1))
    (out / f"{name}.lines.tsv").write_text("\n".join(f"{lid}\t{t}" for lid, t in uniq) + ("\n" if uniq else ""), encoding="utf-8")
    clips_dir = pathlib.Path(a.clips).resolve() if a.clips else (out / f"{name}.clips")
    if not a.silent:
        if any(not (clips_dir / f"{lid}.mp3").exists() for lid, _ in uniq): tts_run(uniq, clips_dir, a.voice, a.rate, pron, voices)
        cache, durs = assemble_voice(cues0, clips_dir, SR); cues, total_dur = compile_timeline(story, durs); vo = lay_voice_track(cues, cache, total_dur, SR)
    else: cues, total_dur, vo = cues0, total0, None
    dump_json(out / f"{name}.cues.json", cues); write_srt(cues, out / f"{name}.srt")
    h_rend, v_rend = DeckRenderer(story, False, False, a.big_captions, a.theme, sf.parent, scale=1.0 if a.fast else 1.5), (DeckRenderer(story, True, a.douyin, a.big_captions, a.theme, sf.parent, scale=1.0 if a.fast else 1.5) if not a.no_vertical else None)
    with ThreadPoolExecutor(max_workers=3) as pool:
        aud_f = pool.submit(lambda: encode_aac_blob(mix_audio(vo, cues, total_dur, a.bgm, a.mood, a.no_music, a.no_sfx, a.music_db, SR)[0], SR, a.fast))
        h_f = pool.submit(h_rend.render_video, out / f"{name}.mp4", cues, total_dur, a.fps, True, aud_f, a.cfr, out / f"{name}.sheet.jpg", 9, 3, out / f"{name}.src.stills", out / f"{name}-cover.png", 3 if v_rend else 6, None, "", a.fast)
        v_f = pool.submit(v_rend.render_video, out / f"{name}-vertical.mp4", cues, total_dur, a.fps, True, aud_f, a.cfr, out / f"{name}-vertical.sheet.jpg", 6, 6, out / f"{name}.v.src.stills", out / f"{name}-vertical-cover.png", 3, out / f"{name}-carousel" if a.carousel else None, a.watermark or "", a.fast) if v_rend else None
        h_stat, h_ws = h_f.result(); v_res = v_f.result() if v_f else None
    for nm, (st, ws) in [(f"{name}.mp4", (h_stat, h_ws))] + ([(f"{name}-vertical.mp4", v_res)] if v_res else []): [print(f"WARN  layout {w}", file=sys.stderr) for w in ws]; print(f"look: {nm} moving {st['moving_pct']:.1f}%, longest still {st['longest_still_s']:.2f}s ({'pass G2' if st['longest_still_frames'] <= 60 else 'FAIL G2'})")
    if os.environ.get("EV_VLM_API_KEY"): review_stills([str(out / f"{name}.src.stills")] + ([str(out / f"{name}.v.src.stills")] if v_rend else []))
    if a.verify and not a.silent: _, res = verify_voice(uniq, out / f"{name}.mp4", clips_dir=clips_dir); print(f"verify: {sum(r['flagged'] for r in res)} of {len(res)} lines below 75%")
    write_publish(story, out / f"{name}.publish.txt")
    if a.jianying:
        try: export_jianying(str(out / f"{name}.mp4"), cues, str(clips_dir), name, None if a.no_music else (a.bgm or str(SKILL_ROOT / "assets/bgm/qiufengci.mp3")), os.environ.get("JIANYING_DRAFTS"), a.music_db)
        except Exception as e: print(f"note  剪映草稿跳过：{e}", file=sys.stderr)
    write_manifest(sf, out / f"{name}.manifest.json", {"voice": a.voice, "douyin": "--douyin" if a.douyin else "", "big_captions": "--big-captions" if a.big_captions else "", "theme": a.theme, "carousel": "1" if a.carousel else "", "watermark": a.watermark or "", "bgm": a.bgm or "", "mood": a.mood or "", "jianying": "1" if a.jianying else "", "vertical": "0" if a.no_vertical else "1"})
    print(f"done ({time.perf_counter() - t0:.2f}s): {out / (name + '.mp4')}" + (f" and {name}-vertical.mp4" if v_rend else "")); return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ev", description="explainer-video v2 极速原生命令行"); sub = ap.add_subparsers(dest="cmd", required=True); F = lambda *a, **k: (a, k)
    HELP = dict(zip("make lint stills look reference shots narrate story say review publish snapshot srt music bgm-pick verify book batch tts jianying".split(), "分镜或解说词一步出片：横竖双版、封面、字幕与全套闸门|静态检查分镜：结构、对比度、图标名、一致性|导出终态静帧并做版式重叠检查|死帧检测：最长静止不超过两秒|多条成片的节奏与切点对比|抽帧联系表，默认十二帧|纯解说词转分镜骨架|图与论点拼成分镜脚手架，按集号轮换幕序|打出口播稿并标出 AI 味|视觉模型逐帧审静帧，需配置 EV_VLM_*|生成发布单|分镜改动存历史快照|由时间轴生成字幕|合成四种情绪的配乐|按频谱与响度初筛配乐|逐音节核对配音|整本书拆季、查进度、取下一集|批量续跑出片并刷新进度台账|配音合成与音色试听|导出剪映草稿".split("|")))
    def reg(nm, *sp): p = sub.add_parser(nm, help=HELP[nm]); [p.add_argument(*x[0], **x[1]) for x in sp]
    reg("make", F("input"), F("outdir"), F("--name", default="film"), F("--title", default=""), F("--voice", default="zh-CN-YunyangNeural"), F("--rate", default="-4%"), F("--bgm"), F("--mood", choices=["calm", "warm", "bright", "tense"]), F("--clips"), F("--silent", action="store_true"), F("--no-vertical", action="store_true"), F("--douyin", action="store_true"), F("--big-captions", action="store_true"), F("--theme", default=""), F("--jianying", action="store_true"), F("--carousel", action="store_true"), F("--watermark", default=""), F("--no-music", action="store_true"), F("--no-sfx", action="store_true"), F("--music-db", type=float, default=-17.0), F("--fps", type=int, default=30), F("--cfr", action="store_true"), F("--fast", action="store_true"), F("--verify", action="store_true"))
    reg("lint", F("story"), F("--vertical", action="store_true"), F("--strict", action="store_true")); reg("stills", F("story"), F("outdir"), F("--vertical", action="store_true"), F("--douyin", action="store_true"), F("--big-captions", action="store_true"), F("--theme", default=""), F("--clean", action="store_true"), F("--watermark", default=""))
    reg("look", F("film"), F("--fps", type=int, default=30), F("--flat", type=float, default=0.15), F("--max-run", type=int, default=60)); reg("reference", F("films", nargs="+"), F("--fps", type=int, default=30)); reg("shots", F("mp4"), F("out"), F("--at"), F("--n", type=int), F("--cols", type=int, default=3))
    reg("narrate", F("narration"), F("--title", default=""), F("--kicker", default="")); reg("story", F("graph"), F("claims"), F("-o", "--out", default="story.json"), F("--no-lint", action="store_true"), F("--episode", type=int), F("--series", default="series.json"), F("--template", type=int, choices=[0, 1, 2]))
    reg("say", F("story")); reg("review", F("stills", nargs="+")); reg("publish", F("story"), F("out")); reg("snapshot", F("story"), F("hist")); reg("srt", F("cues"), F("out"), F("--lines"))
    reg("music", F("out"), F("--dur", type=float, required=True), F("--mood", choices=["calm", "warm", "bright", "tense"], default="warm"), F("--seed", type=int, default=7), F("--tempo", type=float), F("--mellow", action="store_true"))
    reg("bgm-pick", F("folder"), F("--top", type=int, default=3), F("--min", type=float, default=45.0)); reg("verify", F("lines"), F("media"), F("--model", default="small"), F("--min", type=float, default=0.75), F("--clips"))
    reg("book", F("action", choices=["plan", "status", "next"]), F("paths", nargs="+"), F("--levels", type=int, default=2), F("--offset", type=int), F("--min-chars", type=int, default=400), F("--max-episodes", type=int, default=0), F("--title"), F("--write-progress", action="store_true"))
    reg("batch", F("stories"), F("outdir", nargs="?"), F("--force", action="store_true"), F("--douyin", action="store_true"), F("--carousel", action="store_true"), F("--jianying", action="store_true"), F("--voice", default="zh-CN-YunyangNeural"), F("--mood"), F("--watermark", default=""), F("--no-vertical", action="store_true"), F("--fast", action="store_true"), F("--max-episodes", type=int, default=0))
    reg("tts", F("lines", nargs="?"), F("clips", nargs="?"), F("--voice", default="zh-CN-YunyangNeural"), F("--rate", default="-4%"), F("--pronounce"), F("--voices"), F("--audition"), F("--out", default="audition"))
    reg("jianying", F("raw"), F("cues"), F("clips"), F("--name", default="film"), F("--bgm"), F("--drafts"), F("--music-db", type=float, default=-20.0))
    if (a := ap.parse_args(argv)).cmd == "make": return run_make(a)
    if a.cmd == "lint": ps = lint(resolve(load_json(a.story), a.story), a.vertical); [print(f"{l} {w}: {m}", file=sys.stderr) for l, w, m in ps]; e = sum(x[0] == "ERROR" for x in ps); print(f"lint: {e} errors, {len(ps) - e} warnings", file=sys.stderr); return 2 if e else (1 if a.strict and ps else 0)
    if a.cmd == "stills": ws = DeckRenderer(resolve(load_json(a.story), a.story), a.vertical, a.douyin, a.big_captions, a.theme, pathlib.Path(a.story).resolve().parent).render_stills(pathlib.Path(a.outdir), a.clean, a.watermark); [print(f"WARN  layout {w}", file=sys.stderr) for w in ws]; return 1 if ws else 0
    if a.cmd == "look": s = analyze_video_motion(a.film, a.fps, a.flat); print(f"{a.film}: {s['frames']}f {s['dur']:.1f}s | moving {s['moving_pct']:.1f}% | cuts {s['cuts']} | still {s['longest_still_s']:.2f}s"); return 1 if s["longest_still_frames"] > a.max_run else 0
    if a.cmd == "reference": [print(f"{pathlib.Path(f).name:24s} dur={r['dur']:.0f}s cuts={r['cuts']} ev/10s={10*r['events']/max(r['dur'],1):.1f} mov={r['moving_pct']:.0f}% still={r['longest_still_s']:.1f}s") for f in a.films for r in [analyze_video_motion(f, a.fps)]]; return 0
    if a.cmd == "shots": cnt, dur = contact_sheet(a.mp4, a.out, [float(x) for x in a.at.split(",")] if a.at else None, a.n, a.cols); print(f"wrote {a.out} ({cnt} frames, {dur:.0f}s)"); return 0
    if a.cmd == "narrate": print(json.dumps(narrate_text(pathlib.Path(a.narration).read_text(encoding="utf-8"), a.title, a.kicker), ensure_ascii=False, indent=1)); return 0
    if a.cmd == "story": ser = load_json(pathlib.Path(a.series) if pathlib.Path(a.series).exists() else pathlib.Path(a.out).resolve().parent / a.series) if a.episode is not None else None; st = scaffold_story(load_json(a.graph), load_json(a.claims), a.episode, ser, a.template); dump_json(a.out, st); return (2 if any(x[0] == "ERROR" for x in lint(st, True)) else 0) if not a.no_lint else 0
    if a.cmd == "say": ls, iss = check_say(load_json(a.story)); [print(f"  {i}  {t}") for i, _, t in ls]; print("\n要看的：\n" + "\n".join(iss) if iss else "\n没有 AI 味的固定痕迹，节奏也有变化。"); return 1 if iss else 0
    if a.cmd == "music": write_wav(a.out, synth_music(a.dur, a.mood, a.seed, a.tempo, mellow=a.mellow), SR); return 0
    if a.cmd == "bgm-pick": [print(f"{r['file'][:34]:36}{r['dur']:6.0f}{r['centroid']:8.0f}{100*r['low']:7.0f}{100*r['density']:7.0f}{r['lufs']:7.1f}{r['thick']:6}") for r in bgm_pick(a.folder, a.top, a.min)]; return 0
    if a.cmd == "verify": _, res = verify_voice(_rd_lines(a.lines), a.media, a.model, a.min, clips_dir=a.clips); [print(f"{'ok  ' if not r['flagged'] else 'CHECK'} {r['ratio']:4.0%}  {r['text']}") for r in res]; return 0
    if a.cmd == "review": return 1 if review_stills(a.stills) else 0
    if a.cmd == "book": book_cmd(a.action, a.paths, a.levels, a.offset, a.min_chars, a.max_episodes, a.title, a.write_progress); return 0
    if a.cmd == "batch":
        root = pathlib.Path(a.stories); is_s = (root / "series.json").exists(); sts = [root / e["dir"] / "story.json" for e in load_json(root / "series.json")["episodes"] if (root / e["dir"] / "story.json").exists()] if is_s else sorted(p for p in root.glob("*.json") if not p.name.endswith(("-graph.json", "-claims.json"))); rows, ran = [], 0
        for p in sts:
            nm, od = (p.parent.name, p.parent) if is_s and p.parent != root else (p.stem, pathlib.Path(a.outdir or root / "out") / p.stem)
            if (od / f"{nm}.mp4").exists() and not a.force: rows.append({"name": nm, "skipped": True}); continue
            if a.max_episodes and ran >= a.max_episodes: break
            t0 = time.perf_counter(); rc = main(["make", str(p), str(od), "--name", nm, "--voice", a.voice] + ["--douyin"] * a.douyin + ["--carousel"] * a.carousel + ["--jianying"] * a.jianying + (["--mood", a.mood] if a.mood else []) + (["--watermark", a.watermark] if a.watermark else []) + ["--no-vertical"] * a.no_vertical + ["--fast"] * a.fast); rows.append({"name": nm, "ok": rc == 0, "seconds": round(time.perf_counter() - t0, 2)}); ran += 1
        if is_s: book_cmd("status", [str(root)], write_progress=True)
        dump_json(pathlib.Path(a.outdir or (root if is_s else root / "out"), "batch-report.json"), rows); return 1 if any(r.get("ok") is False for r in rows) else 0
    if a.cmd == "tts": tts_run(_rd_lines(a.lines) if a.lines else [], a.clips or "clips", a.voice, a.rate, load_json(a.pronounce) if a.pronounce else {}, load_json(a.voices) if a.voices else {}, audition=a.audition, out_dir=a.out); return 0
    if a.cmd == "srt": write_srt(load_json(a.cues), a.out, [t for _, t in _rd_lines(a.lines)] if a.lines else None); return 0
    if a.cmd in ("publish", "snapshot"): {"publish": lambda: write_publish(load_json(a.story), a.out), "snapshot": lambda: take_snapshot(a.story, a.hist)}[a.cmd](); return 0
    if a.cmd == "jianying": export_jianying(a.raw, load_json(a.cues), a.clips, a.name, a.bgm, a.drafts, a.music_db); return 0
    return 0
