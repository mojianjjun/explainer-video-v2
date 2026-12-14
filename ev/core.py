"""核心模型：分镜解析（@/别名/cast/cta）、21条静态lint（含图标校验）、时间轴编译、4套WCAG主题及文本工具。"""
from __future__ import annotations
import copy, datetime, hashlib, json, math, os, pathlib, re, shutil, time

SKILL_ROOT = pathlib.Path(__file__).resolve().parent.parent
LEAD, GAP, TAIL, BARE, BLOCKS = 0.5, 0.3, 0.9, 3.0, ("term", "rel", "lead", "note", "tag", "quote", "chips", "legend", "meter")
PALETTES = {
    "paper": {"paper": "#F4EFE4", "ink": "#2B2622", "dim": "#7A7268", "hair": "#D9D0BF", "accent": "#B5382A", "cap_bg": (43, 38, 34, 220), "cap_fg": "#F4EFE4", "cap_kw": "#FF9C82", "node_bg": "#F4EFE4"},
    "night": {"paper": "#15171C", "ink": "#ECE6D8", "dim": "#8E8A82", "hair": "#2C2F36", "accent": "#E2694A", "cap_bg": (236, 230, 216, 235), "cap_fg": "#15171C", "cap_kw": "#B5382A", "node_bg": "#1C1F26"},
    "celadon": {"paper": "#EDF2EE", "ink": "#1E2A26", "dim": "#5A6C66", "hair": "#C8D6CE", "accent": "#2B6E57", "cap_bg": (30, 42, 38, 224), "cap_fg": "#EDF2EE", "cap_kw": "#88E0BF", "node_bg": "#F5F9F6"},
    "ink-gold": {"paper": "#F5F0E3", "ink": "#26211A", "dim": "#736857", "hair": "#DCD1BA", "accent": "#9E6A1F", "cap_bg": (38, 33, 26, 224), "cap_fg": "#F5F0E3", "cap_kw": "#F2C166", "node_bg": "#FAF6EC"},
}
EDGE_STYLE = {k: ("thin", False) if k in ("contrasts_with", "commonly_confused_with", "restrains") else ("solid", k in ("generates", "flows_to")) for k in ("part_of", "prerequisite_of", "generates", "flows_to", "harms", "leads_to", "applies_to", "contrasts_with", "commonly_confused_with", "restrains")}
TYPES_CN = {"restrains": "克", "harms": "伤", "leads_to": "致", "generates": "生", "flows_to": "生", "part_of": "属", "prerequisite_of": "前提", "applies_to": "适用", "contrasts_with": "反", "commonly_confused_with": "易混"}
AI_TELLS = [(r"不仅.{0,8}(而且|更|还)", "「不仅…而且」"), (r"(不是|并非).{0,10}而是", "「不是…而是」"), (r"不仅仅是", "「不仅仅是」"), (r"^(此外|然而|总而言之|综上所述|由此可见)", "连接词开头"), (r"值得注意的是", "「值得注意的是」"), (r"^(首先|其次|最后)[，,]", "首先其次最后"), (r"(至关重要|极其重要|深刻|深入探讨|凸显|彰显|赋能)", "AI高频词"), (r"真正的.{0,6}是", "「真正的X是」"), (r"——", "破折号"), (r"令人.{0,4}的是", "「令人…的是」"), (r"在.{1,8}的世界里", "「在…的世界里」"), (r"作为.{0,8}的(证明|体现|见证)", "「作为…的证明」")]
_HEX, _AT = re.compile(r"#[0-9a-fA-F]{6}"), re.compile(r"@([^\s，。！？、：；,.!?:;@]+)( (?=[\u4e00-\u9fff，。！？、：；]))?")
is_int, is_num = (lambda x: isinstance(x, int) and not isinstance(x, bool)), (lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x))
_ls, _dc = (lambda x: x if isinstance(x, list) else []), (lambda x: x if isinstance(x, dict) else {}); canonical_text, line_id = (lambda t: str(t).strip().rstrip("。.!！？?")), (lambda t: hashlib.sha256((str(t).strip().rstrip("。.!！？?") + ".").encode("utf-8")).hexdigest()[:12])
_say_list = lambda sc: [sc["say"]] if isinstance(sc.get("say"), str) else _ls(sc.get("say")); load_json, dump_json = (lambda p: json.loads(pathlib.Path(p).read_text(encoding="utf-8"))), (lambda p, o: pathlib.Path(p).write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8"))
_VALID_ICONS: set[str] | None = None

def valid_icon_names() -> set[str]:
    global _VALID_ICONS
    if _VALID_ICONS is None:
        p = SKILL_ROOT / "assets/vendor/icons.js"
        m = re.search(r"window\.ICONS\s*=\s*(\{.*\})\s*;?", p.read_text(encoding="utf-8"), re.S) if p.exists() else None
        _VALID_ICONS = set(json.loads(m.group(1)).keys()) if m else set()
    return _VALID_ICONS

def wcag_contrast(c1: str, c2: str) -> float:
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    lum = lambda h: sum(w * f(int(h.lstrip("#")[i:i + 2], 16) / 255.0) for w, i in ((0.2126, 0), (0.7152, 2), (0.0722, 4)))
    la, lb = sorted((lum(c1), lum(c2)), reverse=True); return (la + 0.05) / (lb + 0.05)

def apply_pronounce(text: str, pron: dict[str, str]) -> str:
    clean = {k: v for k, v in _dc(pron).items() if k and not k.startswith("_")}
    return re.compile("|".join(re.escape(k) for k in sorted(clean, key=len, reverse=True))).sub(lambda m: clean[m.group(0)], text) if clean else text

def split_keywords(text: str, keywords: list[str]) -> list[tuple[str, bool]]:
    kws = [k for k in dict.fromkeys(keywords or []) if isinstance(k, str) and k]
    if not kws or not text: return [(text, False)] if text else []
    out, pos = [], 0
    for m in re.compile("|".join(re.escape(k) for k in sorted(kws, key=len, reverse=True))).finditer(text):
        if m.start() > pos: out.append((text[pos:m.start()], False))
        out.append((m.group(0), True)); pos = m.end()
    return out + ([(text[pos:], False)] if pos < len(text) else [])

def resolve(story: dict, path: str | os.PathLike | None = None) -> dict:
    st = copy.deepcopy(story) if isinstance(story, dict) else {}
    if isinstance(st.get("cast"), str) and path is not None: cp = pathlib.Path(path).resolve().parent / st["cast"]; st["cast"] = load_json(cp) if cp.exists() else {}
    [n.setdefault(k, v) for n in _ls(st.get("nodes")) if isinstance(n, dict) and "id" in n for k, v in _dc(_dc(st.get("cast")).get(n["id"])).items()]
    if not isinstance(scenes := st.get("scenes"), list): return st
    if isinstance(st.get("cta"), str) and st["cta"].strip() and scenes and isinstance(scenes[-1], dict):
        ct, last = st["cta"].strip(), scenes[-1]; nb, pl = max(1, len(_say_list(last))), last.setdefault("panel", [])
        if isinstance(pl, list) and not any(isinstance(b, dict) and b.get("t") == "tag" and b.get("text") == ct and b.get("b") == nb for b in pl): pl.append({"t": "tag", "text": ct, "b": nb})
    unres = []
    for sc in scenes:
        if not isinstance(sc, dict) or not isinstance(sc.get("say"), list): continue
        ns = sc["nodes"] if isinstance(sc.get("nodes"), list) else _ls(st.get("nodes"))
        names = {a: (n["id"], a) for n in ns if isinstance(n, dict) and n.get("id") for a in [n.get("label", ""), *_ls(n.get("aliases"))] if isinstance(a, str) and a}
        for j, s in enumerate(sc["say"]):
            t = s.get("text") if isinstance(s, dict) else s
            if not isinstance(t, str) or "@" not in t: continue
            hits = []; t2 = _AT.sub(lambda m: (hits.append(names[m.group(1)]) if m.group(1) in names else unres.append(m.group(1))) or m.group(1), t)
            if isinstance(s, dict): s["text"] = t2
            else: sc["say"][j] = {"text": t2}; s = sc["say"][j]
            kw = s.setdefault("kw", [])
            for nid, word in hits:
                if word not in kw: kw.append(word)
                if sc.get("kind") == "diagram":
                    hl = sc.setdefault("d", {}).setdefault("highlight", [])
                    if (ent := next((e for e in hl if isinstance(e, dict) and e.get("b") == j + 1), None)) is None: hl.append({"nodes": [nid], "b": j + 1})
                    elif nid not in _ls(ent.get("nodes")): ent.setdefault("nodes", []).append(nid)
    st["_unresolved"] = unres; return st

def export_voices(story: dict) -> dict[str, dict]:
    named, data = _dc(story.get("voices")), {}
    for sc in _ls(story.get("scenes")):
        if not isinstance(sc, dict): continue
        for s in _say_list(sc):
            if not isinstance(t := (s.get("text") if isinstance(s, dict) else s), str) or not t.strip(): continue
            p = {k: sc[k] for k in ("rate", "pitch") if sc.get(k)}
            if isinstance(s, dict):
                if s.get("voice"): prof = _dc(named.get(s["voice"])); p["voice"] = prof.get("voice", s["voice"]); p.update({k: prof[k] for k in ("rate", "pitch") if prof.get(k)})
                p.update({k: s[k] for k in ("rate", "pitch") if s.get(k)})
            if p: data[canonical_text(t)] = p
    return data

def lint(story: dict, vertical: bool = False) -> list[tuple[str, str, str]]:
    if not isinstance(story, dict): return [("ERROR", "story", "分镜顶层必须是 JSON 对象")]
    if not isinstance(scenes := story.get("scenes"), list) or not scenes: return [("ERROR", "story", "has no scenes list")]
    P, g_tbl, total, icons = [], (story.get("table") if isinstance(story.get("table"), dict) else None), 0.0, valid_icon_names()
    err, warn = (lambda w, m: P.append(("ERROR", w, m))), (lambda w, m: P.append(("WARN ", w, m)))
    for i, sc in enumerate(scenes, 1):
        w = f"scene {i}"
        if not isinstance(sc, dict): err(w, "is not an object"); continue
        if not isinstance(title := sc.get("title"), str) or not title.strip(): err(w, "missing title")
        else: w = f'scene {i} "{title[:12]}"'; (warn(w, f"title is {len(title)} characters (>16)") if vertical and len(title) > 16 else None)
        say, texts = _say_list(sc), []
        if not say: err(w, "missing say")
        for s in say:
            if not isinstance(t := (s.get("text") if isinstance(s, dict) else s), str) or not t.strip(): err(w, "a say item has no text"); continue
            texts.append(t)
            if len(t) > 20: warn(w, f"sentence is {len(t)} characters (>20): {t[:20]}…")
            if vertical and len(t) > 18 and i == len(scenes): warn(w, f"the last caption is {len(t)} characters (>18)")
            [warn(w, f'kw "{k}" is not in its sentence, cannot be highlighted') for k in (_ls(s.get("kw")) if isinstance(s, dict) else []) if isinstance(k, str) and k not in t]
        if len(texts) > 3: warn(w, f"has {len(texts)} sentences")
        kind = sc.get("kind")
        if kind == "table":
            if (tbl := sc.get("table") if isinstance(sc.get("table"), dict) else g_tbl) is None: err(w, 'kind is table but no "table"')
            else:
                rl = _ls(tbl.get("rows")); nr = len(rl)
                if sc.get("row") is not None and not (is_int(sc["row"]) and 0 <= sc["row"] < nr): err(w, f"row {sc.get('row')!r} outside 0..{nr - 1}")
                for e in _ls(sc.get("em")):
                    if not isinstance(e, dict): err(w, "em must be object"); continue
                    cs = e.get("cell") or []
                    if not isinstance(cs, list) or (cs and not all(isinstance(c, list) and len(c) == 2 and is_int(c[0]) and is_int(c[1]) for c in cs)): err(w, "em.cell must be list of [row, col]")
                    elif any(not (0 <= r < nr and isinstance(rl[r], list) and 0 <= c < len(rl[r])) for r, c in cs): err(w, "em.cell outside table")
                    if "b" in e and not is_int(e["b"]): err(w, "em.b must be int")
        elif kind == "custom":
            if not isinstance(sc.get("html"), str) or not sc["html"].strip(): err(w, "kind is custom but no html")
        elif kind == "diagram":
            ns = [n for n in (sc["nodes"] if isinstance(sc.get("nodes"), list) else _ls(story.get("nodes"))) if isinstance(n, dict) and "id" in n]
            [err(w, f'node "{n["id"]}" has unknown icon "{n["icon"]}"') for n in ns if n.get("icon") and icons and n["icon"] not in icons]
            nodes, edges, arrows = {n["id"] for n in ns}, [e for e in (sc["edges"] if isinstance(sc.get("edges"), list) else _ls(story.get("edges"))) if isinstance(e, dict)], [a for a in (sc["arrows"] if isinstance(sc.get("arrows"), list) else _ls(story.get("arrows"))) if isinstance(a, dict)]
            eids, aids, d = {e.get("id") for e in edges if e.get("id") is not None}, {a.get("id") for a in arrows if a.get("id") is not None}, _dc(sc.get("d"))
            [err(w, f'{e.get("id", "?")} {end} "{e.get(end)}" not a node id') for e in [*edges, *arrows] for end in ("from", "to") if e.get(end) not in nodes]
            [err(w, f'd.{k} node "{x}" not a node id') for k in ("highlight", "fill", "show") for h in _ls(d.get(k)) if isinstance(h, dict) for x in _ls(h.get("nodes")) if x not in nodes]
            [err(w, f'd.{k} edge "{x}" not an edge id') for k in ("highlight", "show") for h in _ls(d.get(k)) if isinstance(h, dict) for x in _ls(h.get("edges")) if x not in eids]
            [err(w, f'd.arrows "{x}" not an arrow id') for x in _ls(d.get("arrows")) if x not in aids]; [err(w, f'd.focus "{x}" not a node id') for x in _ls(d.get("focus")) if x not in nodes]
            if "stagger" in d and not (is_num(d["stagger"]) and d["stagger"] >= 0): err(w, "d.stagger must be non-negative")
            said, labels = "".join(texts), {n["id"]: [n.get("label", ""), *_ls(n.get("aliases"))] for n in ns}
            [warn(w, f'lights node "{x}" ({labels[x][0]}) but no sentence says it or an alias') for x in ({x for k in ("highlight", "fill") for h in _ls(d.get(k)) if isinstance(h, dict) for x in _ls(h.get("nodes"))} | set(_ls(d.get("focus")))) if labels.get(x) and not any(isinstance(a, str) and a and a in said for a in labels[x])]
        elif kind is not None: err(w, f"unknown kind {kind!r}")
        for b in _ls(sc.get("panel")):
            if not isinstance(b, dict) or b.get("t") not in BLOCKS: err(w, "panel block unknown t"); continue
            if "b" in b and not is_int(b["b"]): err(w, f"panel {b['t']}: b must be int")
            if (b["t"] in ("chips", "legend") and not b.get("items")) or (b["t"] == "meter" and "level" not in b) or (b["t"] not in ("chips", "legend", "meter") and not isinstance(b.get("text"), str)): err(w, f"panel {b['t']} missing content")
            if vertical and b["t"] == "quote": warn(w, "quote renders as two giant lines in vertical")
        hold = sc["hold"] if is_num(sc.get("hold")) else 0.0; sec = 0.5 + sum(max(1.5, 0.22 * len(t)) + 0.3 for t in texts) + 0.6 + hold if texts else 3.0
        if texts and sec < 5: warn(w, f"lasts about {sec:.0f} s; stay five seconds")
        if hold > 1.5: warn(w, f"hold is {hold} s (>1.5)")
        ev_c = sum(1 for b in _ls(sc.get("panel")) if isinstance(b, dict) and is_int(b.get("b")) and b["b"] >= 1) + sum(1 for k in ("highlight", "fill", "show") for h in _ls(_dc(sc.get("d")).get(k)) if isinstance(h, dict) and is_int(h.get("b", 0)) and h.get("b", 0) >= 1)
        if len(texts) > 1 and ev_c < len(texts) - 1: warn(w, f"{len(texts)} sentences but only {ev_c} events")
        total += sec; [warn(w, f"digits in sentence: {t}") for t in texts if re.search(r"\d", t)]
    if not (60 <= total <= 100): warn("story", f"runs about {total:.0f} s (rule 60 to 100 s)")
    if isinstance(bg := story.get("bg", "#F4EFE4"), str) and _HEX.fullmatch(bg): [warn("story", f"{k} {c} on bg {bg} contrast {wcag_contrast(c, bg):.1f}:1 < WCAG {fl}:1") for k, fl in (("ink", 4.5), ("accent", 3.0)) if isinstance(c := story.get(k), str) and _HEX.fullmatch(c) and wcag_contrast(c, bg) < fl]
    if len(scenes) >= 4 and (story.get("kicker") or sum(bool(isinstance(s, dict) and s.get("kicker")) for s in scenes) == len(scenes)): warn("story", "a kicker on every scene is a slop tell")
    if len(scenes) >= 5 and not any(isinstance(s, dict) and _dc(s.get("d")).get("focus") for s in scenes) and not ({s.get("kind") for s in scenes if isinstance(s, dict)} & {"custom", "table"}): warn("story", "every scene is the same wide shot")
    if len({s.get("bg") for s in scenes if isinstance(s, dict) and s.get("bg")}) >= 3: warn("story", "different flat colour per scene")
    return P

def compile_timeline(story: dict, durations: dict[str, float] | None = None) -> tuple[list[dict], float]:
    cues, t, durs = [], 0.0, durations or {}
    for i, sc in enumerate(_ls(story.get("scenes"))):
        cues.append({"t": round(t, 6), "scene": i, "beat": 0, "text": "", "line_id": "", "kw": [], **({"focus": True} if _dc(sc.get("d")).get("focus") else {})})
        say, at = _say_list(sc), t + LEAD
        for j, s in enumerate(say):
            raw_t = s.get("text") if isinstance(s, dict) else str(s); lid = line_id(raw_t)
            dur = durs.get(lid) or durs.get(canonical_text(raw_t)) or max(1.5, len(raw_t.split()) / 2.5 if re.search(r"[a-zA-Z]", raw_t) else 0.22 * len(raw_t))
            cues.append({"t": round(at, 6), "scene": i, "beat": j + 1, "text": raw_t, "line_id": lid, "kw": list(_ls(s.get("kw"))) if isinstance(s, dict) else [], "dur": round(dur, 6)}); at += dur + GAP
        t = (at - GAP + TAIL if say else t + BARE) + float(sc.get("hold") or 0.0)
    total = round(t, 6); [c.__setitem__("end", cues[k + 1]["t"] if k + 1 < len(cues) else total) for k, c in enumerate(cues)]; return cues, total

def narrate_text(text: str, title: str = "", kicker: str = "") -> dict:
    if not (paras := [p.strip().replace("\n", "") for p in re.split(r"\n\s*\n", text) if p.strip()]): raise ValueError("narration is empty")
    sp = lambda p: [s for s in re.split(r"(?<=[。！？])", p) if s.strip()]; first = sp(paras[0])[0].strip()
    hook, scenes = title or (first if len(first) <= 16 else first[:15].rstrip("，,、") + "…"), []
    for i, p in enumerate(paras):
        sents = sp(p); sents = sents[1:] if i == 0 and len(sents) > 1 and sents[0].strip("。！？") == hook.strip("。！？") else sents
        scenes.append({"kicker": kicker, "title": hook if i == 0 else (sents[0][:14] if len(sents[0]) > 16 else sents[0].rstrip("。！？")), "say": sents, "panel": [{"t": "lead", "text": s.rstrip("。！？")[:12], "b": k + 1} for k, s in enumerate(sents[1:])] if len(sents) > 1 else [], **({"hold": 1.2} if i == len(paras) - 1 else {})})
    return {"title": hook, "kicker": kicker, "scenes": scenes}

def scaffold_story(G: dict, C: dict, episode: int | None = None, series: dict | None = None, template: int | None = None) -> dict:
    G = copy.deepcopy(G); ids, eids = {n["id"] for n in G.get("nodes", [])}, {e["id"] for e in G.get("edges", [])}
    if probs := [*(f'edge {e.get("id")} {end} not node' for e in G.get("edges", []) for end in ("from", "to") if e.get(end) not in ids), *(f'edge {e.get("id")} bad type' for e in G.get("edges", []) if e.get("type") not in EDGE_STYLE), *(f'edge {e.get("id")} no claim' for e in G.get("edges", []) if e.get("claim") and e["claim"] not in C), *(f'{k} no claim' for k in ("headline", "map", "takeaway") if G.get(k) and G[k] not in C), *(f'order {eid} missing' for eid in G.get("order", []) if eid not in eids)]: raise ValueError("\n".join("ERROR " + p for p in probs))
    nodes = G["nodes"]
    if any("x" not in n or "y" not in n for n in nodes): [n.setdefault("x", round(320 + 189 * math.cos(a := -math.pi / 2 + 2 * math.pi * i / max(1, len(nodes))), 1)) or n.setdefault("y", round(326 + 189 * math.sin(a), 1)) for i, n in enumerate(nodes)]
    N, E, say_of, nm = {n["id"]: n for n in nodes}, {e["id"]: e for e in G["edges"]}, (lambda cid: C[cid].get("say") or [C[cid]["text"]]), (lambda n: f'{n["label"]}（{n["sub"]}）' if (n.get("sub") or "").strip() else n["label"])
    order, ch, cm, ct = G.get("order") or [e["id"] for e in G["edges"]], C[G["headline"]], C[G["map"]], C[G["takeaway"]]
    scenes = [{"kicker": "", "title": ch["title"], "ghost": True, "say": say_of(G["headline"]), "panel": ch.get("panel") or [{"t": "term", "text": G["title"]}, {"t": "note", "text": G.get("kicker", ""), "b": 2}]}, {"kind": "diagram", "kicker": "先认位置", "title": cm["title"], "say": say_of(G["map"]), "d": {"base": "dim", "skeleton": True, "stagger": 0.2, "highlight": [{"nodes": [n["id"] for n in nodes], "b": 1}]}, "panel": cm.get("panel") or [{"t": "lead", "text": "　".join((n["sub"].split("·")[-1] + n["label"]) if (n.get("sub") or "").strip() else n["label"] for n in nodes)}]}, *[{"kind": "diagram", "kicker": "", "title": C[E[eid]["claim"]]["title"], "say": say_of(E[eid]["claim"]), "d": {"base": "dim", "focus": [E[eid]["from"], E[eid]["to"]], "highlight": [{"nodes": [E[eid]["from"]], "edges": [eid], "b": 1}], "fill": [{"nodes": [E[eid]["to"]], "b": 2}]}, "panel": C[E[eid]["claim"]].get("panel") or [{"t": "term", "text": C[E[eid]["claim"]].get("term", C[E[eid]["claim"]]["title"])}, {"t": "rel", "text": f"{nm(N[E[eid]['from']])} → {nm(N[E[eid]['to']])}\n{E[eid].get('note') or TYPES_CN.get(E[eid]['type'], '')}"}, *([{"t": "note", "text": C[E[eid]["claim"]]["action"], "b": 2}] if C[E[eid]["claim"]].get("action") else [])]} for eid in order[:10]], {"title": ct["title"], "ghost": True, "say": say_of(G["takeaway"]), "hold": 1.4, "panel": [{"t": "lead", "text": ct.get("lead", G["title"])}, {"t": "note", "text": "\n".join([G["source"]] + (["中医理论讲解，不构成医疗建议"] if G.get("medical") else [])), "b": 2}]}]
    tpl = (episode or 0) % 3 if template is None else template  # 结构模板按集号轮换：0 先认位置再逐条关系；1 先给一条关系再认位置；2 讲完再回顾全图
    scenes = [scenes[0], scenes[2], scenes[1], *scenes[3:-1], scenes[-1]] if tpl == 1 else ([scenes[0], *scenes[2:-1], scenes[1], scenes[-1]] if tpl == 2 else scenes)
    edges = [{"id": e["id"], "from": e["from"], "to": e["to"], "kind": EDGE_STYLE[e["type"]][0], **({"flow": True} if EDGE_STYLE[e["type"]][1] else {}), **({"curve": e["curve"]} if "curve" in e else {})} for e in G["edges"]]
    if len(thin := [e for e in edges if e["kind"] == "thin"]) >= 5: [e.setdefault("curve", 60 if k % 2 == 0 else -60) for k, e in enumerate(thin)]
    story = {"title": G["title"], "kicker": G.get("kicker", ""), "width": 640, "height": 640, "edges": edges, "scenes": scenes, "nodes": [{k: n[k] for k in ("id", "x", "y", "label", "sub", "aliases", "color", "icon") if k in n and (k != "sub" or (n["sub"] or "").strip())} for n in nodes]}
    if episode is not None and series is not None:
        if (ep := next((x for x in series["episodes"] if x["n"] == episode), None)) is None: raise ValueError(f"episode {episode} not in series")
        story["scenes"][0]["kicker"] = f"《{series['book']}》第{ep['n']}节 · {ep['part']}".rstrip(" ·"); nxt, note = next((x for x in series["episodes"] if x["n"] == ep["n"] + 1), None), story["scenes"][-1]["panel"][-1]
        note["text"] = (note["text"] + "\n" if note.get("text") else "") + (f"下一节：{nxt['title']}" if nxt else "本系列到这一节完"); story["cast"], story["episode"], story["series"] = "../cast.json", ep["n"], series["book"]
    return story

def check_say(story: dict) -> tuple[list[tuple[int, str, str]], list[str]]:
    lines = [(i, sc.get("title", ""), _AT.sub(lambda m: m.group(1), s["text"] if isinstance(s, dict) else str(s))) for i, sc in enumerate(_ls(story.get("scenes")), 1) for s in _say_list(sc)]
    issues = [f"  第 {i} 幕 «{ti[:12]}»  「{m.group(0)}」  {why}" for i, ti, t in lines for pat, why in AI_TELLS if (m := re.search(pat, t))]; lens = [len(t) for _, _, t in lines]
    if hit := next((k for k in range(2, len(lens)) if max(lens[k - 2:k + 1]) - min(lens[k - 2:k + 1]) <= 2), None): issues.append(f"  第 {lines[hit][0]} 幕附近 连续三句约 {lens[hit]} 字，节奏像数拍子")
    if hit2 := next((k for k in range(1, len(lines)) if lines[k][2][:2] == lines[k - 1][2][:2] and len(lines[k][2]) > 4), None): issues.append(f"  第 {lines[hit2][0]} 幕 「{lines[hit2][2][:2]}」和上一句开头一样")
    return lines, issues

def write_srt(cues: list[dict], out_path: str | os.PathLike, lines_tsv: list[str] | None = None) -> int:
    lc, starts = [c for c in cues if c.get("beat", 0) >= 1], sorted(c["t"] for c in cues)
    ts = lambda s: (lambda ms: f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}")(int(round(s * 1000)))
    pathlib.Path(out_path).write_text("".join(f"{i}\n{ts(c['t'])} --> {ts(c.get('end') or next((t for t in starts if t > c['t']), c['t'] + 4.0))}\n{c.get('text') or (lines_tsv[i - 1] if lines_tsv and i - 1 < len(lines_tsv) else '')}\n\n" for i, c in enumerate(lc, 1)), encoding="utf-8"); return len(lc)

def write_publish(story: dict, out_path: str | os.PathLike) -> str:
    pub, hook = _dc(story.get("publish")), (_ls(story.get("scenes")) or [{}])[0].get("title", ""); title = pub.get("title") or f"{hook}｜{story.get('title', '')}".strip("｜")
    pathlib.Path(out_path).write_text("\n".join(["发布信息 / publish sheet", "", f"标题（{len(title)} 字，抖音上限 55）：{title}", f"话题：{' '.join(pub.get('tags') or []) or '（建议 3 个）'}", f"简介：{pub.get('note', hook)}", "", "⚠ 发布时勾选「内容由 AI 生成」：本片配音为合成语音，画面为程序生成。", "  《人工智能生成合成内容标识办法》2025-09-01 起施行；抖音 2026-02-13 公告：未标识的 AI 视频限制传播。"] + (["  片尾已带「不构成医疗建议」。"] if story.get("medical") else [])) + "\n", encoding="utf-8"); return title

def take_snapshot(src_path: str | os.PathLike, hist_dir: str | os.PathLike) -> str | None:
    src, hist = pathlib.Path(src_path), pathlib.Path(hist_dir); h, last = hashlib.md5(src.read_bytes()).hexdigest()[:8], hist / "last.hash"
    if last.exists() and last.read_text(encoding="utf-8").strip() == h: return None
    hist.mkdir(parents=True, exist_ok=True); seq = len(list(hist.glob("*.json"))) + 1
    shutil.copy(src, hist / f"{seq:04d}-{time.strftime('%m%d-%H%M%S')}-{h}.json"); last.write_text(h + "\n", encoding="utf-8"); return h

def write_manifest(story_path: str | os.PathLike, out_path: str | os.PathLike, decisions: dict) -> dict:
    sp, out = pathlib.Path(story_path), pathlib.Path(out_path)
    try: S = load_json(sp)
    except Exception: S = {}
    stem = out.name.replace(".manifest.json", ""); hist = out.parent / f"{stem}.history"
    m = {"story": {"file": str(sp), "sha256_12": hashlib.sha256(sp.read_bytes()).hexdigest()[:12], "title": S.get("title"), "episode": S.get("episode"), "series": S.get("series")}, "decisions": {k.replace("-", "_"): v for k, v in decisions.items()}, "made_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "outputs": {k: (out.parent / k).exists() for k in (f"{stem}.mp4", f"{stem}-vertical.mp4", f"{stem}.srt", f"{stem}.publish.txt")}, "history": sorted(p.name for p in hist.glob("*.json")) if hist.exists() else []}
    dump_json(out, m); return m
