"""外围工具：共用帧差引擎 look/reference、PyAV shots、verify、review、多卷修复 book、jianying。"""
from __future__ import annotations
import base64, difflib, json, os, pathlib, re, shutil, urllib.request
import av, cv2, numpy as np
from .audio import decode_audio
from .core import dump_json, load_json
from .render import imwrite_utf8

TOC_LINE, ORD, SKIP_TOC, HDR = re.compile(r"^\s*(.+?)\s*[.…·\-—＿]{3,}\s*(\d+)\s*$"), re.compile(r"^第\s*([零一二三四五六七八九十百\d]+)\s*(篇|章|节|讲|回|部分|卷|课)"), re.compile(r"^(前言|序言|自序|序|目录|附录|索引|后记|结语|参考文献|致谢|出版说明)"), re.compile(r"第\s*((?:\d\s*){1,4})\s*页")

def analyze_video_motion(path: str | os.PathLike, fps: int = 30, flat_thresh: float = 0.15) -> dict:
    W, dec = 160, []
    with av.open(str(path), mode="r") as c:
        vs = c.streams.video[0]; vs.thread_type = "AUTO"; H = max(1, int(round(vs.height * W / max(1, vs.width))))
        dur = float(c.duration / av.time_base) if c.duration else (float(vs.duration * vs.time_base) if vs.duration else 0.0)
        for fr in c.decode(vs): dec.append((float(fr.pts * vs.time_base) if fr.pts is not None else len(dec) / fps, cv2.resize(fr.to_ndarray(format="gray"), (W, H), interpolation=cv2.INTER_AREA)))
    empty = {"frames": 0, "dur": 0.0, "moving_pct": 0.0, "median_change": 0.0, "cuts": 0, "shots": np.array([0.0]), "events": 0, "longest_still_frames": 0, "longest_still_s": 0.0, "longest_at_s": 0.0}
    if not dec: return empty
    n = max(1, int(round(max(dur, dec[-1][0] + 1.0 / fps) * fps))); grid = np.empty((n, H, W), dtype=np.int16); j = 0
    for f in range(n):
        while j + 1 < len(dec) and dec[j + 1][0] <= f / fps + 1e-6: j += 1
        grid[f] = dec[j][1]
    if n <= 1: return {**empty, "frames": n, "dur": n / fps, "shots": np.array([n / fps])}
    d = np.abs(grid[1:] - grid[:-1]).mean(axis=(1, 2)); flat = d < flat_thresh; cuts = np.where(d > 8.0)[0]
    shots = np.diff(np.concatenate([[0], cuts + 1, [n]])) / fps; peaks = [i for i in range(1, len(d) - 1) if d[i] > 1.0 and d[i] >= d[i - 1] and d[i] >= d[i + 1] and all(abs(i - int(c)) > 3 for c in cuts)]
    cur = best = best_at = 0
    for i, x in enumerate(flat):
        cur = cur + 1 if x else 0
        if cur > best: best, best_at = cur, i - cur + 1
    return {"frames": n, "dur": n / fps, "moving_pct": float(100 * (1 - flat.mean())), "median_change": float(np.median(d)), "cuts": int(len(cuts)), "shots": shots, "events": len(peaks), "longest_still_frames": int(best), "longest_still_s": best / fps, "longest_at_s": best_at / fps}

def contact_sheet(mp4_path: str | os.PathLike, out_path: str | os.PathLike, times: list[float] | None = None, n: int | None = None, cols: int = 3) -> tuple[int, float]:
    cnt = n if n is not None else 12
    with av.open(str(mp4_path), mode="r") as c:
        vs = c.streams.video[0]; dur = float(c.duration / av.time_base) if c.duration else float(vs.duration * vs.time_base)
        ts = list(times) if times is not None else [dur * (k + 0.5) / cnt for k in range(cnt)]
        if bad := sorted(t for t in ts if not (0.0 <= t < dur)): raise ValueError(f"video is {dur:.1f}s; times outside: {bad}")
        tw, th = (360, 640) if vs.height > vs.width else (640, 360); cv_s = np.full((((len(ts) + cols - 1) // cols) * th, cols * tw, 3), 255, dtype=np.uint8)
        for k, t in enumerate(ts):
            c.seek(int(t * av.time_base), backward=True); bgr = None
            for fr in c.decode(vs):
                bgr = fr.to_ndarray(format="bgr24")
                if fr.pts is None or float(fr.pts * vs.time_base) >= t - 0.05: break
            if bgr is not None:
                th_im = cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA); cv2.rectangle(th_im, (6, 6), (72, 36), (255, 255, 255), -1); cv2.putText(th_im, f"{t:.0f}s", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 220), 2, cv2.LINE_AA)
                r, col = divmod(k, cols); cv_s[r * th:(r + 1) * th, col * tw:(col + 1) * tw] = th_im
    imwrite_utf8(out_path, cv_s, [cv2.IMWRITE_JPEG_QUALITY, 88]); return len(ts), dur

def verify_voice(lines: list[tuple[str, str]], media_path: str | os.PathLike, model: str = "small", min_ratio: float = 0.75, prompt: str = "以下是普通话讲解，使用简体中文。", clips_dir: str | os.PathLike | None = None) -> tuple[str, list[dict]]:
    os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com"); from faster_whisper import WhisperModel; from pypinyin import Style, lazy_pinyin
    segs, _ = WhisperModel(model, device="cpu", compute_type="int8").transcribe(decode_audio(media_path, sr=16000, mono=True), language="zh", beam_size=5, vad_filter=True, initial_prompt=prompt)
    heard = " ".join(s.text.strip() for s in segs); syl = lambda t: [p for p in lazy_pinyin(t, style=Style.NORMAL) if re.fullmatch(r"[a-z]+", p)]; want, spans = [], []
    for lid, txt in lines: s = syl(txt); spans.append((lid, txt, len(want), len(want) + len(s))); want += s
    matched = {i for b in difflib.SequenceMatcher(None, want, syl(heard), autojunk=False).get_matching_blocks() for i in range(b.a, b.a + b.size)}
    res = [{"id": lid, "text": txt, "ratio": 1.0 - len(ms := [want[i] for i in range(lo, hi) if i not in matched]) / (hi - lo), "miss": ms, "flagged": (1.0 - len(ms) / (hi - lo)) < min_ratio} for lid, txt, lo, hi in spans if hi > lo]
    if any(r["flagged"] for r in res) and clips_dir:
        dest = pathlib.Path(media_path).parent / "check"; dest.mkdir(exist_ok=True); [shutil.copy(src, dest / f"{r['id']}.mp3") for r in res if r["flagged"] and (src := pathlib.Path(clips_dir, r["id"] + ".mp3")).exists()]
    return heard, res

def review_stills(stills_dirs: list[str]) -> int:
    base, key, model = os.environ.get("EV_VLM_BASE_URL"), os.environ.get("EV_VLM_API_KEY"), os.environ.get("EV_VLM_MODEL")
    if not (base and key and model): print(f"review skipped: 未设置 EV_VLM_*，请查看 {stills_dirs[0]}"); return 0
    prompt, bad = "讲解短视频静帧，只看画面返回JSON数组[{issue,where,fix}]：1遮挡 2文字压图 3右栏挤/孤字 4图区全空(留白与淡眉标别报) 5看不清。", 0
    for d in stills_dirs:
        for p in sorted(pathlib.Path(d).glob("scene-*.png")):
            req = urllib.request.Request(base.rstrip("/") + "/chat/completions", headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"}, data=json.dumps({"model": model, "temperature": 0.1, "messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}"}}, {"type": "text", "text": prompt}]}]}).encode())
            try:
                with urllib.request.urlopen(req, timeout=120) as r: txt = json.load(r)["choices"][0]["message"]["content"]
                issues = json.loads((txt[txt.find("["):txt.rfind("]") + 1]) or "[]")
            except Exception as e: print(f"{d}/{p.name}: 失败({str(e)[:60]})"); bad += 1; continue
            if issues: bad += 1; [print(f"{'竖' if '.v.' in d else '横'} {p.stem} {it.get('issue','')} @ {it.get('where','')} → {it.get('fix','')}") for it in issues]
    return bad

def split_book_volumes(toc: list[dict], vol_pages: list[dict[int, str]], min_chars: int = 400, max_episodes: int = 0) -> tuple[list[dict], list[str]]:
    deep, single = max((t["level"] for t in toc), default=1), len({t["level"] for t in toc}) == 1; eps, part, vol, prev = [], "", 0, -1
    for t in toc:
        if "vol" in t: vol = int(t["vol"])
        elif t["page"] < prev and vol + 1 < len(vol_pages): vol += 1
        elif vol < len(vol_pages) and not vol_pages[vol].get(t["page"]):
            vol = next((nv for nv in range(vol + 1, len(vol_pages)) if vol_pages[nv].get(t["page"])), vol)
        prev = t["page"]; part = t["title"] if t["level"] == 1 else part
        if t["level"] == deep or single: eps.append({"title": t["title"], "part": part if t["level"] == deep else "", "page": t["page"], "vol": vol})
    eps, out, dropped = (eps[:max_episodes] if max_episodes else eps), [], []
    for i, e in enumerate(eps):
        vp = vol_pages[e["vol"]] if e["vol"] < len(vol_pages) else {}
        end = eps[i + 1]["page"] if (i + 1 < len(eps) and eps[i + 1]["vol"] == e["vol"]) else (max(vp) + 1 if vp else e["page"] + 1)
        hi = end if end > e["page"] else e["page"] + 1; body = "\n\n".join(f"【书页 {b}】\n{vp[b]}" for b in range(e["page"], hi) if vp.get(b)); chars = len(re.sub(r"\s", "", body))
        (dropped.append(e["title"]) if chars < min_chars else out.append({"title": e["title"], "part": e["part"], "vol": e["vol"], "pages": [e["page"], hi - 1], "chars": chars, "body": body}))
    return out, dropped

def book_cmd(cmd: str, paths: list[str], levels: int = 2, offset: int | None = None, min_chars: int = 400, max_episodes: int = 0, title: str | None = None, write_progress: bool = False):
    if cmd == "plan":
        import pymupdf
        out, files = pathlib.Path(paths[-1]), paths[:-1]; out.mkdir(parents=True, exist_ok=True); rp = lambda fp: [p.get_text("text") for p in pymupdf.open(fp)]; toc = []
        for txt in rp(files[0])[:15]:
            for ln in txt.splitlines():
                if not (m := TOC_LINE.match(ln)) or SKIP_TOC.match(ts := m.group(1).strip()) or len(ts) > 40 or re.search(r"[。！？：:]", ts): continue
                o = ORD.match(ts); toc.append({"level": (1 if (o.group(2) in "篇章讲回卷课部分" or levels == 1) else 2) if o else 1, "title": ts, "page": int(m.group(2))})
        toc = [t for i, t in enumerate(toc) if i == 0 or t != toc[i - 1]]
        if len(toc) < 3: raise ValueError(f"目录仅解析出 {len(toc)} 条")
        fo = next((t for t in toc if ORD.match(t["title"])), toc[0]); probe = re.sub(r"^\s*第\s*[零一二三四五六七八九十百\d]+\s*[篇章节讲回卷课]\s*", "", fo["title"])[:6]; vps, how = [], None
        for fp in files:
            texts = rp(fp); off = offset if offset is not None else next((i + 1 - fo["page"] for i, t in enumerate(texts) if i > 10 and probe and probe in t.replace(" ", "")), 0); bp, bno, seen = {}, None, False
            for i, t in enumerate(texts):
                if (m := HDR.search("\n".join(t.splitlines()[:3]))) and len(m.group(1).replace(" ", "")) <= 4: bno, seen = int(m.group(1).replace(" ", "")), True; t = "\n".join(l for l in t.splitlines() if not HDR.search(l))
                else: bno = (i + 1 + off) if bno is None else bno + 1
                bp[bno] = re.sub(r"\n{2,}", "\n", t).strip()
            vps.append(bp); how = how or ("页眉" if seen else f"标题定位（偏移 {off}）")
        eps, _ = split_book_volumes(toc, vps, min_chars, max_episodes); ser = {"book": title or pathlib.Path(files[0]).stem, "page_mapping": how, "episodes": []}
        for idx, e in enumerate(eps, 1):
            d = out / f"{idx:03d}-{re.sub(r'[\\\\/:*?\"<>|\\s]+', '', e['title'])[:24]}"; d.mkdir(exist_ok=True); (d / "text.txt").write_text(f"# {e['part']} · {e['title']}\n\n{e['body']}\n", encoding="utf-8")
            ser["episodes"].append({"n": idx, "title": e["title"], "part": e["part"], "vol": e["vol"], "pages": e["pages"], "chars": e["chars"], "dir": d.name})
        dump_json(out / "series.json", ser); dump_json(out / "cast.json", {"_说明": "一季共用的角色表"}); return ser
    d = pathlib.Path(paths[0]); ser = load_json(d / "series.json")
    st_of = lambda e: "成片" if list((d / e["dir"]).glob("*.mp4")) else ("分镜" if (d / e["dir"] / "story.json").exists() else ("图" if (d / e["dir"] / "graph.json").exists() and (d / e["dir"] / "claims.json").exists() else "原文"))
    if cmd == "status":
        rows_md, done_cnt = [], 0
        for e in ser["episodes"]:
            st = st_of(e); print(f"  {e['n']:03d}  {st}  {e['title']}")
            if write_progress and st == "成片":
                done_cnt += 1; epd, dn = d / e["dir"], e["dir"]; hm, vm = epd / f"{dn}.mp4", epd / f"{dn}-vertical.mp4"; dur_s = 0.0
                if hm.exists():
                    with av.open(str(hm), mode="r") as cc: dur_s = float(cc.duration / av.time_base) if cc.duration else 0.0
                rows_md.append(f"| {e['n']:03d} | {e['part']} | {e['title']} | 已成片 | `{dn}/{dn}.mp4` ({dur_s:.1f}s) | {'有' if vm.exists() else '无'} | {len(list((epd / f'{dn}-carousel').glob('*.png'))) if (epd / f'{dn}-carousel').exists() else 0}张 | {(load_json(epd / f'{dn}.manifest.json') if (epd / f'{dn}.manifest.json').exists() else {}).get('made_at', '')} |")
        if write_progress:
            nxt = next((x for x in ser["episodes"] if st_of(x) != "成片"), None)
            (d / "PROGRESS.md").write_text("\n".join([f"# 《{ser['book']}》全季动画视频生产进度台账", "", f"- 总集数：{len(ser['episodes'])} 集 | 已出成片：**{done_cnt} / {len(ser['episodes'])}**（由磁盘实况自动生成，单一事实源）", f"- 下一待产：`{nxt['dir'] if nxt else '全部完成'}`", "", "| 集号 | 篇名 | 标题 | 状态 | 16:9 横版 | 9:16 竖版 | 图文卡 | 生成时间 |", "|---:|---|---|---|---|---|---|---|"] + rows_md) + "\n", encoding="utf-8")
            print(f"wrote {d / 'PROGRESS.md'} ({done_cnt}/{len(ser['episodes'])} 成片)")
    else:
        if (e := next((x for x in ser["episodes"] if st_of(x) == "原文"), None)) is None: raise SystemExit("每一集都有 graph.json 了")
        print((d / e["dir"] / "text.txt").read_text(encoding="utf-8"))

def export_jianying(raw_mp4: str, cues: list[dict], clips_dir: str, name: str = "film", bgm: str | None = None, drafts_dir: str | None = None, music_db: float = -20.0):
    import pyJianYingDraft as draft; from pyJianYingDraft import trange, trange_seconds
    drafts = drafts_dir or os.path.expandvars(r"%LOCALAPPDATA%\JianyingPro\User Data\Projects\com.lveditor.draft")
    if not os.path.isdir(drafts): raise FileNotFoundError(f"草稿夹不存在：{drafts}")
    with av.open(raw_mp4, mode="r") as c: dur = float(c.duration / av.time_base)
    sc_c, ln_c, starts = [c for c in cues if c.get("beat", 0) == 0], [c for c in cues if c.get("beat", 0) >= 1], sorted(c["t"] for c in cues)
    sc = draft.DraftFolder(drafts).create_draft(name, 1920, 1080, allow_replace=True); sc.append_tracks([draft.TrackSpec(draft.TrackType.audio, "music"), draft.TrackSpec(draft.TrackType.audio, "voice"), draft.TrackSpec(draft.TrackType.video, "picture"), draft.TrackSpec(draft.TrackType.text, "caption")])
    pic = draft.VideoMaterial(os.path.abspath(raw_mp4)); vdur = min(dur, pic.duration / 1e6)
    [sc.add_segment(draft.VideoSegment(pic, trange(s_us, e_us - s_us), source_timerange=trange(s_us, e_us - s_us)), "picture") for t0, t1 in zip([c["t"] for c in sc_c], [c["t"] for c in sc_c[1:]] + [vdur]) if (e_us := min(pic.duration, int(t1 * 1e6))) > (s_us := min(pic.duration, int(t0 * 1e6)))]
    for c in ln_c:
        t0, t1 = c["t"], c.get("end") or next((t for t in starts if t > c["t"]), dur)
        if os.path.exists(clip := os.path.join(clips_dir, c["line_id"] + ".mp3")): m = draft.AudioMaterial(os.path.abspath(clip)); sc.add_segment(draft.AudioSegment(m, trange(int(t0 * 1e6), m.duration)), "voice")
        sc.add_segment(draft.TextSegment(c.get("text", ""), trange(int(t0 * 1e6), int(max(1, (t1 - t0) * 1e6))), font=draft.FontType.经典雅黑, style=draft.TextStyle(size=7, bold=True), border=draft.TextBorder(width=25), clip_settings=draft.ClipSettings(transform_y=-0.78)), "caption")
    if bgm and os.path.exists(bgm): bm = draft.AudioSegment(os.path.abspath(bgm), trange_seconds(0, duration=dur), volume=10 ** (music_db / 20)); bm.add_fade("0s", "2s"); sc.add_segment(bm, "music")
    sc.save(); return len(sc_c), len(ln_c), dur
