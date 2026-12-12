"""原生确定性矢量+排版+动画渲染引擎（单流 libx264 直写、光晕脏矩形、音画真并发，实测 >115 倍）。"""
from __future__ import annotations
import io, json, math, os, pathlib, re
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import av, cv2, numpy as np
from PIL import Image, ImageDraw, ImageFont
from .core import PALETTES, SKILL_ROOT, canonical_text, split_keywords

cv2.setNumThreads(1)
_FONT_CACHE, _ICON_CACHE, _PR, _NO_START = {}, None, 256, set("，。！？、：；,.!?:;）》」】")
_YY, _XX = np.mgrid[-_PR:_PR, -_PR:_PR].astype(np.float32)
_GLOW_PATCH = (np.maximum(0.0, 1.0 - (_XX * _XX + _YY * _YY) / (_PR * _PR)) ** 1.35 * 18.0).astype(np.uint8)
hex_rgb = lambda h, d=(43, 38, 34): (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)) if isinstance(h, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", h) else d
mix_rgb = lambda a, b, t: tuple(int(round(a[i] * max(0.0, min(1.0, t)) + b[i] * (1 - max(0.0, min(1.0, t))))) for i in range(3))
ease_out_quad = lambda u: 1.0 - (1.0 - max(0.0, min(1.0, float(u)))) ** 2

def imwrite_utf8(path: str | os.PathLike, img: np.ndarray, params: list[int] | None = None, is_rgb: bool = False):
    p = pathlib.Path(path)
    if p.suffix.lower() == ".png": Image.fromarray(img if is_rgb else cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).save(p, compress_level=1); return
    ok, buf = cv2.imencode(p.suffix or ".jpg", cv2.cvtColor(img, cv2.COLOR_RGB2BGR) if is_rgb else img, params or [])
    if not ok: raise IOError(f"imencode failed: {p}")
    p.write_bytes(buf.tobytes())

def _font(size: int, serif: bool = False) -> ImageFont.FreeTypeFont:
    key = (serif, max(8, int(size)))
    if key not in _FONT_CACHE:
        p = next((x for x in ([r"C:\Windows\Fonts\NotoSerifSC-VF.ttf", r"C:\Windows\Fonts\simsun.ttc", r"C:\Windows\Fonts\msyhbd.ttc", "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"] if serif else [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\NotoSansSC-VF.ttf", "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]) if os.path.exists(x)), None)
        _FONT_CACHE[key] = ImageFont.truetype(p, key[1]) if p else ImageFont.load_default()
    return _FONT_CACHE[key]

def geom_edge(a: dict, b: dict, R: float = 48.0, curve: float = 0.0, head: float = 16.0) -> dict:
    dx, dy = float(b["x"]) - float(a["x"]), float(b["y"]) - float(a["y"]); dist = math.hypot(dx, dy)
    if dist < 1e-6: p = (float(a["x"]), float(a["y"])); return {"s": p, "c": p, "e": p, "m": p, "degenerate": True}
    ux, uy, g0, g1 = dx / dist, dy / dist, R + 10.0, R + head
    if g0 + g1 >= dist * 0.92: k = (dist * 0.85) / max(g0 + g1, 1e-6); g0, g1 = g0 * k, g1 * k
    sx, sy, ex, ey = a["x"] + ux * g0, a["y"] + uy * g0, b["x"] - ux * g1, b["y"] - uy * g1; cx, cy = (sx + ex) / 2 - uy * curve, (sy + ey) / 2 + ux * curve
    return {"s": (sx, sy), "c": (cx, cy), "e": (ex, ey), "m": ((sx + 2 * cx + ex) / 4, (sy + 2 * cy + ey) / 4), "degenerate": False}

def sample_quad(s, c, e, frac: float = 1.0, steps: int = 24) -> list[tuple[float, float]]:
    if (frac := max(0.0, min(1.0, float(frac)))) <= 0.0: return []
    n = max(2, int(round(steps * frac)))
    return [((1 - (t := frac * i / n)) ** 2 * s[0] + 2 * (1 - t) * t * c[0] + t * t * e[0], (1 - t) ** 2 * s[1] + 2 * (1 - t) * t * c[1] + t * t * e[1]) for i in range(n + 1)]

def fit_nodes(cfg: dict, nodes: list[dict], whole: bool = False) -> tuple[float, float, float]:
    W, H, R = float(cfg.get("width") or 640), float(cfg.get("height") or 640), float(cfg.get("r") or 48)
    if not nodes: return 0.0, 0.0, 1.0
    pad, xs, ys = 30.0 + R, [float(n["x"]) for n in nodes], [float(n["y"]) for n in nodes]
    k = max(1e-3, min(max(1.0, W - 20) / max(max(xs) - min(xs) + 2 * pad, 1), max(1.0, H - 20) / max(max(ys) - min(ys) + 2 * pad + 40, 1), 1.12 if whole else 1.25))
    return W / 2 - k * ((max(xs) + min(xs)) / 2), H / 2 - k * ((max(ys) + min(ys)) / 2 + 10), k

def layout_overlaps(items: list[tuple[float, float, float, float, str, int]], thresh: float = 12.0) -> list[str]:
    v = [it for it in items if (it[2] - it[0]) >= thresh and (it[3] - it[1]) >= thresh]
    return [f"{v[i][4]} × {v[j][4]} ({round(iw)}×{round(ih)} px)" for i in range(len(v)) for j in range(i + 1, len(v)) if not (v[i][5] >= 0 and v[i][5] == v[j][5]) and (iw := min(v[i][2], v[j][2]) - max(v[i][0], v[j][0])) >= thresh and (ih := min(v[i][3], v[j][3]) - max(v[i][1], v[j][1])) >= thresh]

def _load_icons() -> dict[str, list[np.ndarray]]:
    global _ICON_CACHE
    if _ICON_CACHE is not None: return _ICON_CACHE
    _ICON_CACHE = {}; p = SKILL_ROOT / "assets/vendor/icons.js"
    if not (p.exists() and (m := re.search(r"window\.ICONS\s*=\s*(\{.*\})\s*;?", p.read_text(encoding="utf-8"), re.S))): return _ICON_CACHE
    tok_re = re.compile(r"[a-zA-Z]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
    for name, body in json.loads(m.group(1)).items():
        polys = []
        for d in re.findall(r'd="([^"]+)"', body):
            toks, i, cx, cy, sx, sy, cmd, cur = tok_re.findall(d), 0, 0.0, 0.0, 0.0, 0.0, "", []
            def f(): nonlocal i; v = float(toks[i]); i += 1; return v
            while i < len(toks):
                if toks[i].isalpha():
                    cmd = toks[i]; i += 1
                    if cmd in "Zz": (cur.append((sx, sy)), polys.append(np.array(cur, dtype=np.float32))) if cur else None; cur, cx, cy = [], sx, sy
                    continue
                rel, C = cmd.islower(), cmd.upper(); pt = lambda: ((cx + f(), cy + f()) if rel else (f(), f()))
                if C == "M": (polys.append(np.array(cur, dtype=np.float32)) if cur else None); cx, cy = pt(); sx, sy, cur, cmd = cx, cy, [(cx, cy)], ("l" if rel else "L")
                elif C in "LT": cx, cy = pt(); cur.append((cx, cy))
                elif C == "H": cx = cx + f() if rel else f(); cur.append((cx, cy))
                elif C == "V": cy = cy + f() if rel else f(); cur.append((cx, cy))
                elif C == "Q": p1, p2 = pt(), pt(); cur += sample_quad((cx, cy), p1, p2, 1.0, 6)[1:]; cx, cy = p2
                elif C == "C": p1, p2, p3 = pt(), pt(), pt(); cur += [((1-t)**3*cx+3*(1-t)**2*t*p1[0]+3*(1-t)*t**2*p2[0]+t**3*p3[0], (1-t)**3*cy+3*(1-t)**2*t*p1[1]+3*(1-t)*t**2*p2[1]+t**3*p3[1]) for t in (k/6 for k in range(1, 7))]; cx, cy = p3
                elif C == "S": p2, p3 = pt(), pt(); cur += [((cx+p2[0])/2, (cy+p2[1])/2), p3]; cx, cy = p3
                elif C == "A": rx, ry, _, _, sw = f(), f(), f(), f(), f(); nx, ny = pt(); dx, dy = nx - cx, ny - cy; dl = math.hypot(dx, dy) or 1.0; bg = (1 if sw else -1) * min(max(rx, ry), dl * 0.45) * 0.5; cur += [((cx+nx)/2 - dy/dl*bg, (cy+ny)/2 + dx/dl*bg), (nx, ny)]; cx, cy = nx, ny
                else: i += 1
            if len(cur) >= 2: polys.append(np.array(cur, dtype=np.float32))
        polys += [np.stack([float(c0) + float(r0) * np.cos(a := np.linspace(0, 2 * math.pi, 17)), float(c1) + float(r0) * np.sin(a)], axis=1).astype(np.float32) for c0, c1, r0 in re.findall(r'<circle[^>]*cx="([^"]+)"[^>]*cy="([^"]+)"[^>]*r="([^"]+)"', body)] + [np.array([[float(x1), float(y1)], [float(x2), float(y2)]], dtype=np.float32) for x1, y1, x2, y2 in re.findall(r'<line[^>]*x1="([^"]+)"[^>]*y1="([^"]+)"[^>]*x2="([^"]+)"[^>]*y2="([^"]+)"', body)]
        for m_r in re.finditer(r"<rect\b([^>]+)>", body):
            ga = lambda k: float(mm.group(1)) if (mm := re.search(rf'\b{k}="([^"]+)"', m_r.group(1))) else 0.0
            rx0, ry0, rw, rh = ga("x"), ga("y"), ga("width"), ga("height"); polys.append(np.array([[rx0, ry0], [rx0 + rw, ry0], [rx0 + rw, ry0 + rh], [rx0, ry0 + rh], [rx0, ry0]], dtype=np.float32))
        _ICON_CACHE[name] = polys
    return _ICON_CACHE

def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: float) -> list[str]:
    lines = []
    for para in str(text).split("\n"):
        cur = ""
        for ch in para:
            if cur and ch not in _NO_START and draw.textlength(cur + ch, font=font) > max_w: lines.append(cur); cur = ch
            else: cur += ch
        lines.append(cur)
    return lines or [""]

class DeckRenderer:
    def __init__(self, story: dict, vertical: bool = False, douyin: bool = False, big_captions: bool = False, theme: str = "", base_dir: pathlib.Path | None = None, scale: float = 1.0):
        self.story, self.vertical, self.douyin, self.big = story, vertical, douyin and vertical, big_captions
        self.LW, self.LH, self.S = (720, 1280, scale) if vertical else (1280, 720, scale)
        self.W, self.H, self.RW, self.RH, self.base_dir = int(round(self.LW * 1.5)), int(round(self.LH * 1.5)), int(round(self.LW * scale)), int(round(self.LH * scale)), base_dir or pathlib.Path(".")
        pal = dict(PALETTES["night" if theme == "night" else "paper"])
        if not theme:
            [pal.__setitem__(k, story[sk]) for k, sk in (("paper", "bg"), ("ink", "ink"), ("accent", "accent")) if story.get(sk)]
            if story.get("bg"): pal["node_bg"] = story["bg"]
        self.pal, self.rgb, self.icons = pal, {k: hex_rgb(pal[k]) for k in ("paper", "ink", "dim", "hair", "accent", "cap_fg", "cap_kw", "node_bg")}, _load_icons()

    def _cfg(self, sc: dict) -> dict: return {"nodes": sc.get("nodes") or self.story.get("nodes") or [], "edges": sc.get("edges") or self.story.get("edges") or [], "arrows": sc.get("arrows") or self.story.get("arrows") or [], "width": self.story.get("width", 640), "height": self.story.get("height", 640), "r": self.story.get("nodeR", 48)}
    def _geo(self) -> dict: return ({"pad": (48, 92 if self.douyin else 44), "tbl": (48, 240 if self.douyin else 256, 590 if self.douyin else 624), "fig": (130, 196, 460, 460) if (self.douyin and self.big) else ((120, 215, 480, 480) if self.douyin else (80, 222, 560, 560)), "col": (48, 668 if (self.douyin and self.big) else (715 if self.douyin else 812), 590 if self.douyin else 624), "cap": (244 if (self.douyin and self.big) else (236 if self.big else (250 if self.douyin else 36)), 620 if self.big else (600 if self.douyin else 640), 50 if self.big else 32)} if self.vertical else {"pad": (64, 48), "tbl": (28, 166, 600), "fig": (88, 140, 480, 480) if self.big else (28, 72, 600, 600), "col": (664, 176, 552), "cap": (18 if self.big else 30, 760 if self.big else 900, 46 if self.big else 28)})

    def _state(self, sc_idx: int, beat: int) -> dict:
        d, on = self.story["scenes"][sc_idx].get("d") or {}, (lambda o: isinstance(o, dict) and (o.get("b", 0) or 0) <= beat)
        sn, se, hn, he, fn = None, None, set(), set(), set()
        for s in (d.get("show") or []):
            if on(s): sn = (sn or set()) | set(s["nodes"]) if s.get("nodes") else sn; se = (se or set()) | set(s["edges"]) if s.get("edges") else se
        for h in (d.get("highlight") or []):
            if on(h): hn.update(h.get("nodes") or []); he.update(h.get("edges") or [])
        for f in (d.get("fill") or []):
            if on(f): fn.update(f.get("nodes") or [])
        return {"d": d, "sn": sn, "se": se, "hn": hn, "he": he, "fn": fn}

    def _draw_diagram(self, draw: ImageDraw.ImageDraw, cfg: dict, sc_idx: int, beat: int, fbox: tuple, is_ghost: bool, boxes: list | None, ep: dict, ns_map: dict, fp: float):
        fx, fy, fw, fh = fbox; S, W0, H0, R0 = self.S, float(cfg["width"]), float(cfg["height"]), float(cfg["r"])
        nodes, edges, arrows = cfg["nodes"], cfg["edges"], cfg["arrows"]; by = {n["id"]: n for n in nodes}
        st = self._state(sc_idx, beat) if not is_ghost else {"d": {}, "sn": None, "se": None, "hn": set(), "he": set(), "fn": set()}
        d = st["d"]; focus = [nid for nid in (d.get("focus") or []) if nid in by] if not is_ghost else []
        seen = [by[i] for i in focus] if focus else (nodes if (is_ghost or d.get("skeleton") or not st["sn"]) else [n for n in nodes if n["id"] in st["sn"]])
        tx, ty, k = fit_nodes(cfg, seen or nodes, whole=True if is_ghost else (False if focus else bool(d.get("skeleton"))))
        sx, sy = fw / W0, fh / H0; rs, am = k * min(sx, sy), (0.17 if is_ghost else 1.0)
        px, lg = (lambda x, y: ((fx + (tx + k * x) * sx) * S, (fy + (ty + k * y) * sy) * S)), (lambda x, y: (fx + (tx + k * x) * sx, fy + (ty + k * y) * sy))
        base_m, only = d.get("base") or "dim", d.get("only") or ["solid", "thin"]
        for e in edges:
            eid, ek = e["id"], e.get("kind") or "solid"
            vis = True if is_ghost else ((not st["se"] or eid in st["se"]) and (ek in only) and (not focus or eid in st["he"]) and not (d.get("anim") and base_m == "ink" and beat < 2))
            is_hl, is_ink = (not is_ghost and eid in st["he"]), (vis and not is_ghost and base_m != "none" and (base_m == "ink" or eid in st["he"]))
            if not vis or e["from"] not in by or e["to"] not in by or (g := geom_edge(by[e["from"]], by[e["to"]], R0, float(e.get("curve") or 0.0)))["degenerate"]: continue
            pr = float(ep.get(eid, 1.0)) if is_hl else 1.0; pts = [px(*pt) for pt in sample_quad(g["s"], g["c"], g["e"], pr)]
            if len(pts) < 2: continue
            ca = (*(self.rgb["accent"] if is_hl else (self.rgb["ink"] if is_ink else self.rgb["hair"])), int(255 * am))
            draw.line(pts, fill=ca, width=max(1, int(round((4.5 if is_hl else (3.0 if is_ink and ek != "thin" else 2.0)) * rs * S))), joint="curve")
            if (is_ink or is_hl) and pr >= 0.999:
                p0, p1 = pts[-2], pts[-1]; dx, dy = p1[0] - p0[0], p1[1] - p0[1]; dl = math.hypot(dx, dy) or 1.0; ux, uy, ah = dx / dl, dy / dl, 11 * rs * S; tip = (p1[0] + ux * ah * 0.3, p1[1] + uy * ah * 0.3)
                draw.polygon([tip, (tip[0]-ux*ah-uy*ah*0.55, tip[1]-uy*ah+ux*ah*0.55), (tip[0]-ux*ah+uy*ah*0.55, tip[1]-uy*ah-ux*ah*0.55)], fill=((*self.rgb["paper"], int(255 * am)) if ek == "thin" and not is_hl else ca), outline=ca)
            if not is_ghost and e.get("flow") and (e["flow"] == "always" or is_hl) and pr >= 0.999:
                fpts, dr = sample_quad(g["s"], g["c"], g["e"], 1.0, 20), max(2.5, 4.0 * rs * S); [draw.ellipse([fxp - dr, fyp - dr, fxp + dr, fyp + dr], fill=(*self.rgb["accent"], 220)) for sl in range(4) for fxp, fyp in [px(*fpts[min(len(fpts) - 1, int(((fp + sl * 0.25) % 1.0) * (len(fpts) - 1)))])]]
            if not is_ghost and e.get("label") and is_ink: mxp, myp = px(*g["m"]); fe = _font(int(17 * rs * S), True); draw.text((mxp - draw.textlength(e["label"], font=fe) / 2, myp - 9 * rs * S), e["label"], fill=self.rgb["ink"], font=fe, stroke_width=max(2, int(3 * S)), stroke_fill=self.rgb["paper"])
        if not is_ghost:
            for a in arrows:
                if a["id"] in (d.get("arrows") or []) and a.get("b", 0) <= beat and a["from"] in by and a["to"] in by and not (g := geom_edge(by[a["from"]], by[a["to"]], R0, float(a.get("curve") or 0.0)))["degenerate"]:
                    draw.line([px(*pt) for pt in sample_quad(g["s"], g["c"], g["e"], 1.0)], fill=self.rgb["accent"], width=max(2, int(5 * rs * S)))
                    if a.get("label"): mxp, myp = px(*g["m"]); fa = _font(int(22 * rs * S), True); draw.text((mxp - draw.textlength(a["label"], font=fa) / 2, myp - 11 * rs * S), a["label"], fill=self.rgb["accent"], font=fa, stroke_width=max(2, int(3 * S)), stroke_fill=self.rgb["paper"])
        for n in nodes:
            nid = n["id"]
            if is_ghost: na, is_hl, is_fl = int(255 * 0.17), False, False
            else:
                vr = not st["sn"] or nid in st["sn"]
                if (not vr and not d.get("skeleton")) or (focus and nid not in focus): continue
                na, is_fl, is_hl = (int(255 * 0.24) if not vr else 255), (nid in st["fn"]), (nid in st["hn"] and nid not in st["fn"])
            cxp, cyp = px(n["x"], n["y"]); cxl, cyl = lg(n["x"], n["y"]); nsc = float(ns_map.get(nid, 1.0)) if not is_ghost else 1.0; rad, n_acc = R0 * rs * S * nsc, (hex_rgb(n["color"], self.rgb["accent"]) if n.get("color") else self.rgb["accent"])
            draw.ellipse([cxp - rad, cyp - rad, cxp + rad, cyp + rad], fill=(*(n_acc if is_fl else (mix_rgb(n_acc, self.rgb["paper"], 0.14) if is_hl else self.rgb["node_bg"])), na), outline=(*(n_acc if (is_fl or is_hl) else self.rgb["ink"]), na), width=max(2, int(round((4.0 if is_hl else 2.5) * rs * S))))
            if ic_p := (self.icons.get(n.get("icon", "")) if n.get("icon") else None):
                ics = min(1.25, 30 / 24) * rs * S * nsc; ox, oy, ic_c = cxp - 12 * ics, cyp - (30 if n.get("sub") else 26) * rs * S * nsc - 12 * ics, (*(self.rgb["paper"] if is_fl else (n_acc if is_hl else self.rgb["ink"])), na)
                [draw.line([(ox + float(x) * ics, oy + float(y) * ics) for x, y in poly], fill=ic_c, width=max(2, int(round(2 * ics))), joint="curve") for poly in ic_p if len(poly) >= 2]
            fl1, lbl = _font(int(32 * rs * S * nsc), True), str(n.get("label", ""))
            draw.text((cxp - draw.textlength(lbl, font=fl1) / 2, cyp + (((20 if n.get("sub") else 24) if ic_p else (9 if n.get("sub") else 12)) - 24) * rs * S * nsc), lbl, fill=(*(self.rgb["paper"] if is_fl else self.rgb["ink"]), na), font=fl1)
            if n.get("sub"): fl2 = _font(int(20 * rs * S * nsc), False); draw.text((cxp - draw.textlength(str(n["sub"]), font=fl2) / 2, cyp + (R0 + 10) * rs * S * nsc), str(n["sub"]), fill=(*(n_acc if is_hl else self.rgb["dim"]), na), font=fl2)
            if boxes is not None and not is_ghost and na >= 128: rl = R0 * rs * nsc; boxes.append((cxl - rl, cyl - rl, cxl + rl, cyl + rl + (28 * rs if n.get("sub") else 0), f'.n «{lbl}»', -1))

    def render_state_image(self, sc_idx: int, beat: int, caption: str = "", kw: list[str] | None = None, clean: bool = False, cover: bool = False, watermark: str = "", edge_prog: dict | None = None, node_scale: dict | None = None, flow_phase: float = 0.0, as_rgb: bool = False, native: bool = False) -> tuple[np.ndarray, list]:
        S, geo, sc = self.S, self._geo(), self.story["scenes"][sc_idx]; img = Image.new("RGB", (self.RW, self.RH), self.rgb["paper"]); draw = ImageDraw.Draw(img, "RGBA"); boxes = []
        px, py = geo["pad"]; cur_y, kicker = py, (sc.get("kicker") if "kicker" in sc else self.story.get("kicker", ""))
        if kicker: fk = _font(int(18 * S), False); draw.text((px * S, cur_y * S), str(kicker), fill=self.rgb["dim"], font=fk); boxes.append((px, cur_y, px + draw.textlength(str(kicker), font=fk) / S, cur_y + 20, f'.kicker «{str(kicker)[:10]}»', -1)); cur_y += 32
        tfs = 64 if cover else 44; ft = _font(int(tfs * S), True); tt = re.sub(r"([，：])", r"\1\n", str(sc.get("title", "")), count=1) if cover else str(sc.get("title", "")); ty, mw = cur_y, 0.0
        for ln in _wrap(draw, tt, ft, (self.LW - 2 * px) * S): draw.text((px * S, ty * S), ln, fill=self.rgb["ink"], font=ft); mw = max(mw, draw.textlength(ln, font=ft) / S); ty += tfs * 1.2
        boxes.append((px, cur_y, px + mw, ty, f'h2 «{tt[:10]}»', -1)); kind, fbox, cfg = sc.get("kind"), geo["fig"], self._cfg(sc)
        if kind == "diagram" or (sc.get("ghost") and cfg["nodes"]): self._draw_diagram(draw, cfg, sc_idx, beat, fbox, kind != "diagram", boxes, edge_prog or {}, node_scale or {}, flow_phase)
        elif kind == "table" and (tbl := sc.get("table") or self.story.get("table")):
            tx, ty_t, tw = geo["tbl"]; heads, rows_t = tbl.get("head") or [], tbl.get("rows") or []; nc, c0 = max(1, len(heads)), (112 if self.vertical else 104); cws, fh_t, xt = ([c0] + [(tw - c0) / max(1, nc - 1)] * (nc - 1) if nc > 1 else [tw]), _font(int(19 * S), False), tx
            for ci, h in enumerate(heads): draw.text((xt * S, ty_t * S), str(h), fill=self.rgb["dim"], font=fh_t); xt += cws[ci]
            yt = ty_t + 32; draw.line([(tx * S, yt * S), ((tx + tw) * S, yt * S)], fill=self.rgb["ink"], width=max(2, int(1.5 * S))); em_s = {(r_i, c_i) for e in (sc.get("em") or []) if (e.get("b", 0) or 0) <= beat for r_i, c_i in (e.get("cell") or [])}
            for ri, row in enumerate(rows_t):
                on_r, rh, xt = sc.get("row") is not None and sc["row"] == ri, (74 if any(isinstance(c, list) for c in row) else 58), tx
                if on_r: draw.rectangle([tx * S, yt * S, (tx + tw) * S, (yt + rh) * S], fill=mix_rgb(self.rgb["accent"], self.rgb["paper"], 0.14))
                for ci, cell in enumerate(row[:nc]):
                    mn, sb = (cell[0], cell[1]) if isinstance(cell, list) else (cell, None)
                    draw.text((xt * S, (yt + 14) * S), str(mn), fill=(self.rgb["accent"] if ((ri, ci) in em_s or (on_r and ci == 0)) else (self.rgb["ink"] if (on_r or ci == 0) else self.rgb["dim"])), font=_font(int((34 if ci == 0 else (25 if self.vertical else 23)) * S), ci == 0))
                    if sb: draw.text((xt * S, (yt + 48) * S), str(sb), fill=self.rgb["dim"], font=fh_t)
                    xt += cws[ci]
                yt += rh; draw.line([(tx * S, yt * S), ((tx + tw) * S, yt * S)], fill=self.rgb["hair"], width=max(1, int(S)))
            boxes.append((tx, ty_t, tx + tw, yt, ".tbl", -1))
        elif kind == "custom" and sc.get("html"): self._draw_custom(img, draw, sc["html"], beat, fbox, boxes)
        cx, y, cw = geo["col"]
        for gid, b in enumerate(sc.get("panel") or [], 1):
            if not isinstance(b, dict): continue
            bt, vis = b.get("t", "note"), (b.get("b", 0) or 0) <= beat; al = 255 if vis else 51
            if bt == "chips":
                its, act = b.get("items") or [], b.get("active"); nc = max(1, len(its)); bw, bh, fc = (cw - 12 * (nc - 1)) / nc, (56 if self.vertical else 64), _font(int((25 if self.vertical else 28) * S), True)
                for ic, it in enumerate(its):
                    bx0, on_c = cx + ic * (bw + 12), ic == act; draw.rectangle([bx0 * S, y * S, (bx0 + bw) * S, (y + bh) * S], fill=(*(mix_rgb(self.rgb["accent"], self.rgb["paper"], 0.14) if on_c else self.rgb["paper"]), al), outline=(*(self.rgb["accent"] if on_c else self.rgb["hair"]), al), width=max(2, int(1.5 * S)))
                    draw.text(((bx0 + (bw - draw.textlength(str(it), font=fc) / S) / 2) * S, (y + (bh - 28) / 2) * S), str(it), fill=(*(self.rgb["accent"] if on_c else (self.rgb["ink"] if act is not None and ic < act else self.rgb["dim"])), al), font=fc)
                if vis: boxes.append((cx, y, cx + cw, y + bh, ".chips", gid))
                y += bh + 18
            elif bt == "legend":
                fl, y0 = _font(int(22 * S), False), y
                for it in b.get("items") or []:
                    th, ly = it.get("kind") == "thin", (y + 12) * S; draw.line([(cx * S, ly), ((cx + 54) * S, ly)], fill=(*self.rgb["ink"], al), width=int((2 if th else 3) * S))
                    draw.polygon([((cx + 54) * S, (y + 6) * S), ((cx + 62) * S, ly), ((cx + 54) * S, (y + 18) * S)], fill=(*(self.rgb["paper"] if th else self.rgb["ink"]), al), outline=(*self.rgb["ink"], al)); draw.text(((cx + 76) * S, y * S), str(it.get("text", "")), fill=(*self.rgb["dim"], al), font=fl); y += 32
                if vis: boxes.append((cx, y0, cx + cw, y, ".legend", gid))
                y += 10
            elif bt == "meter":
                fm, lbl = _font(int(24 * S), False), str(b.get("text", "")); draw.text((cx * S, y * S), lbl, fill=(*self.rgb["ink"], al), font=fm); lx, mc, lv = cx + draw.textlength(lbl, font=fm) / S + 14, max(1, int(b.get("max", 3))), float(b.get("level", 0)); fcn = int(round(lv * mc)) if 0 < lv < 1 else int(lv)
                [draw.rectangle([(lx + ci * 68) * S, (y + 5) * S, (lx + ci * 68 + 54) * S, (y + 21) * S], fill=((*self.rgb["accent"], al) if ci < fcn else None), outline=(*(self.rgb["accent"] if ci < fcn else self.rgb["hair"]), al), width=max(2, int(1.5 * S))) for ci in range(mc)]
                if vis: boxes.append((cx, y, lx + mc * 68, y + 28, f".meter «{lbl[:10]}»", gid))
                y += 42
            else:
                fs, lhm, ser, rgb_c, mb = {"term": (72 if self.vertical else 96, 1.1, True, self.rgb["accent"], 10), "rel": (30, 1.5, False, self.rgb["ink"], 12), "lead": (30 if self.vertical else 29, 1.55, False, self.rgb["ink"], 14), "note": (26, 1.5, False, self.rgb["dim"], 8), "tag": (20, 1.2, False, self.rgb["ink"], 16), "quote": (60 if self.vertical else 72, 1.25, True, self.rgb["ink"], 14)}.get(bt, (26, 1.5, False, self.rgb["ink"], 8))
                fnt, txt, pt = _font(int(fs * S), ser), str(b.get("text", "")), (12 if bt == "tag" else 0); lbs = _wrap(draw, txt, fnt, (cw - 2 * pt) * S); bwm, bht = max((draw.textlength(ln, font=fnt) / S for ln in lbs), default=0.0), len(lbs) * fs * lhm
                if bt == "tag": draw.rectangle([cx * S, y * S, (cx + bwm + 24) * S, (y + bht + 12) * S], outline=(*self.rgb["ink"], al), width=max(2, int(1.5 * S)))
                [draw.text(((cx + pt) * S, (y + pt / 2 + li * fs * lhm) * S), ln, fill=(*rgb_c, al), font=fnt) for li, ln in enumerate(lbs)]
                if vis: boxes.append((cx, y, cx + bwm + 2 * pt, y + bht + pt, f'.{bt} «{txt[:10]}»', gid))
                y += bht + pt + mb
        if caption and not clean and not cover:
            cb, cw_c, cfs = geo["cap"]; fc = _font(int(cfs * S), False); lhc = cfs * (1.3 if self.big else 1.4); cls_t = _wrap(draw, canonical_text(caption) + "。", fc, (cw_c - 32) * S)
            bw_c, bh_c = min(cw_c, max((draw.textlength(ln, font=fc) / S for ln in cls_t), default=0.0) + (16 if self.big else 32)), len(cls_t) * lhc + (4 if self.big else 16); bx0, by1 = (self.LW - bw_c) / 2, self.LH - cb; by0 = by1 - bh_c
            if not self.big: draw.rectangle([bx0 * S, by0 * S, (bx0 + bw_c) * S, by1 * S], fill=self.pal["cap_bg"])
            fg_c, kw_c = (self.rgb["ink"], self.rgb["accent"]) if self.big else (self.rgb["cap_fg"], self.rgb["cap_kw"])
            for li, ln in enumerate(cls_t):
                sx_c, sy_c = (self.LW - draw.textlength(ln, font=fc) / S) / 2, by0 + (2 if self.big else 8) + li * lhc
                for seg, is_k in split_keywords(ln, kw or []):
                    if self.big: [draw.text(((sx_c + ox) * S, (sy_c + oy) * S), seg, fill=self.rgb["paper"], font=fc) for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2))]
                    draw.text((sx_c * S, sy_c * S), seg, fill=(kw_c if is_k else fg_c), font=fc); sx_c += draw.textlength(seg, font=fc) / S
            boxes.append((bx0, by0, bx0 + bw_c, by1, ".ve-caption", -1))
        if watermark: fwm = _font(int(18 * S), False); draw.text(((self.LW - 28 - draw.textlength(watermark, font=fwm) / S) * S, (self.LH - 46) * S), watermark, fill=self.rgb["dim"], font=fwm)
        arr = np.asarray(img)
        if not native and (self.RW, self.RH) != (self.W, self.H): arr = cv2.resize(arr, (self.W, self.H), interpolation=cv2.INTER_LINEAR)
        return (arr if as_rgb else cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)), boxes

    def _draw_custom(self, img: Image.Image, draw: ImageDraw.ImageDraw, html_s: str, beat: int, fbox: tuple, boxes: list):
        fx, fy, fw, fh = fbox; S = self.S
        styles = {sel.strip(): {k.strip().lower(): v.strip() for k, v in (kv.split(":", 1) for kv in r.group(2).split(";") if ":" in kv)} for sm in re.finditer(r"<style[^>]*>(.*?)</style>", html_s, re.S | re.I) for r in re.finditer(r"([^{}]+)\{([^{}]+)\}", sm.group(1)) for sel in r.group(1).split(",")}
        body, pv = re.sub(r"<style[^>]*>.*?</style>", "", html_s, flags=re.S | re.I), (lambda v, d=0.0: float(m.group(0)) if (v and (m := re.search(r"-?\d+(?:\.\d+)?", v))) else d)
        for im_m in re.finditer(r'<img\b[^>]*src=["\']([^"\']+)["\'][^>]*>', body, re.I):
            if (ip := self.base_dir / im_m.group(1)).exists(): im = Image.open(ip).convert("RGBA"); im.thumbnail((int(fw * S), int(fh * S)), Image.Resampling.LANCZOS); ox, oy = int((fx + fw / 2) * S - im.width / 2), int((fy + fh / 2) * S - im.height / 2); img.paste(im, (ox, oy), im); boxes.append((ox / S, oy / S, (ox + im.width) / S, (oy + im.height) / S, "img", -1))
        is_vj, vcols = "writing-mode:vertical-rl" in html_s.replace(" ", "").lower(), []
        for em in re.finditer(r'<(div|p|span)\b([^>]*)>([^<]+)</\1>', body, re.I):
            tag, attrs, txt = em.group(1).lower(), em.group(2), em.group(3).strip()
            if not txt: continue
            clss = cm.group(1).split() if (cm := re.search(r'class=["\']([^"\']+)["\']', attrs)) else []
            al = 255 if next((int(c[1:]) for c in clss if re.fullmatch(r"p\d+", c)), 0) <= beat else 51; p = {k: v for sel, pr in styles.items() if sel.endswith(tag) or any(f".{c}" in sel for c in clss) for k, v in pr.items()}
            if p.get("position") == "absolute" and "seal" not in clss:
                lx, ly, bw, bh = fx + pv(p.get("left")), fy + pv(p.get("top")), pv(p.get("width"), 200), pv(p.get("height"), 60); draw.rectangle([lx * S, ly * S, (lx + bw) * S, (ly + bh) * S], fill=(*hex_rgb(p.get("background", ""), self.rgb["accent"]), al)); draw.text(((lx + 10) * S, (ly + 10) * S), txt, fill=(*hex_rgb(p.get("color", ""), (255, 255, 255)), al), font=_font(int(24 * S), False))
                if al >= 128: boxes.append((lx, ly, lx + bw, ly + bh, f'.{clss[0] if clss else tag} «{txt[:10]}»', -1))
            elif "seal" in clss and is_vj:
                swb, shb = 38, len(txt) * 25 + 20; sx0, sy0 = fx + fw - 28 - swb, fy + fh - 36 - shb; draw.rounded_rectangle([sx0 * S, sy0 * S, (sx0 + swb) * S, (sy0 + shb) * S], radius=4 * S, fill=(*self.rgb["paper"], al), outline=(*self.rgb["accent"], al), width=max(2, int(2 * S)))
                [draw.text(((sx0 + 9) * S, (sy0 + 10 + ci * 25) * S), ch, fill=(*self.rgb["accent"], al), font=_font(int(20 * S), True)) for ci, ch in enumerate(txt)]
                if al >= 128: boxes.append((sx0, sy0, sx0 + swb, sy0 + shb, f'.seal «{txt}»', -1))
            elif is_vj and tag == "p": vcols.append((txt, al))
        if vcols:
            fs = 72 if self.vertical else 84; fnt = _font(int(fs * S), True); sx_v = fx + (fw + len(vcols) * fs + (len(vcols) - 1) * 40) / 2 - fs
            for idx_v, (txt, al) in enumerate(vcols):
                cx_v, ch_v = sx_v - idx_v * (fs + 40), len(txt) * fs * 1.18; cy_v = fy + (fh - ch_v) / 2; [draw.text((cx_v * S, (cy_v + ci * fs * 1.18) * S), ch, fill=(*self.rgb["ink"], al), font=fnt) for ci, ch in enumerate(txt)]
                if al >= 128: boxes.append((cx_v, cy_v, cx_v + fs, cy_v + ch_v, f'p «{txt}»', -1))

    def _sc_last(self, i: int):
        sc = self.story["scenes"][i]; say = sc.get("say") if isinstance(sc.get("say"), list) else ([sc["say"]] if sc.get("say") else [])
        return len(say), ((say[-1]["text"] if isinstance(say[-1], dict) else say[-1]) if say else ""), ((say[-1].get("kw") if isinstance(say[-1], dict) else []) if say else [])

    def render_stills(self, out_dir: pathlib.Path, clean: bool = False, watermark: str = "") -> list[str]:
        out_dir.mkdir(parents=True, exist_ok=True); warns = []
        for i in range(len(self.story["scenes"])):
            nb, lt, lk = self._sc_last(i); rgb, boxes = self.render_state_image(i, nb, lt, lk, clean=clean, watermark=watermark, as_rgb=True, native=True)
            warns += [f"scene {i + 1}: {w}" for w in layout_overlaps(boxes)]; imwrite_utf8(out_dir / f"scene-{i + 1:02d}.png", rgb, is_rgb=True)
        return warns

    def render_cover(self, out_path: pathlib.Path): imwrite_utf8(out_path, self.render_state_image(0, self._sc_last(0)[0], cover=True, as_rgb=True, native=True)[0], is_rgb=True)

    def render_video(self, out_path: pathlib.Path, cues: list[dict], total_dur: float, fps: int = 30, captions: bool = True, audio_blob=None, cfr: bool = False, sheet_path: pathlib.Path | None = None, sheet_n: int = 9, sheet_cols: int = 3, stills_dir: pathlib.Path | None = None, cover_path: pathlib.Path | None = None, workers: int = 6, carousel_dir: pathlib.Path | None = None, watermark: str = "") -> tuple[dict, list[str]]:
        n_total, tw_s, th_s = max(1, int(math.ceil(total_dur * fps))), *((360, 640) if self.vertical else (640, 360))
        prev_n, prev_e, new_n, new_e, uniq_st = {}, {}, {}, {}, {}
        last_b = {i: self._sc_last(i)[0] for i in range(len(self.story["scenes"]))}
        for ci, c in enumerate(cues):
            si, bi = c["scene"], c["beat"]; st = self._state(si, bi); new_n[ci], new_e[ci] = sorted(st["hn"] - prev_n.get(si, set())), sorted(st["he"] - prev_e.get(si, set()))
            prev_n[si], prev_e[si] = set(st["hn"]), set(st["he"]); uniq_st.setdefault((si, bi), (c["text"] if captions else "", c.get("kw")))
        fx, fy, fw, fh = self._geo()["fig"]; bx0, by0 = int(fx * 1.5) & ~3, int(fy * 1.5) & ~3
        pw_p, ph_p = (min(self.W, bx0 + ((int(fw * 1.5) + 3) & ~3)) - bx0) & ~3, (min(self.H, by0 + ((int(fh * 1.5) + 3) & ~3)) - by0) & ~3
        bx1, by1, D, stride = bx0 + pw_p, by0 + ph_p, 2 * _PR, max(1, self.W // 160)
        def to_yuv_full(rgb_n):
            y0 = cv2.cvtColor(rgb_n, cv2.COLOR_RGB2YUV_I420)
            if (self.RW, self.RH) == (self.W, self.H): return y0[:self.H], y0[self.H:self.H + self.H // 4].reshape(self.H // 2, self.W // 2), y0[self.H + self.H // 4:].reshape(self.H // 2, self.W // 2)
            return cv2.resize(y0[:self.RH], (self.W, self.H), interpolation=cv2.INTER_LINEAR), cv2.resize(y0[self.RH:self.RH + self.RH // 4].reshape(self.RH // 2, self.RW // 2), (self.W // 2, self.H // 2), interpolation=cv2.INTER_LINEAR), cv2.resize(y0[self.RH + self.RH // 4:].reshape(self.RH // 2, self.RW // 2), (self.W // 2, self.H // 2), interpolation=cv2.INTER_LINEAR)
        def build_st(it):
            (si, bi), (cap, kw) = it; rgb_n, boxes = self.render_state_image(si, bi, cap, kw, as_rgb=True, native=True); is_l = stills_dir is not None and bi == last_b[si]
            return (si, bi), to_yuv_full(rgb_n), (cv2.cvtColor(cv2.resize(rgb_n, (tw_s, th_s), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR) if sheet_path else None), (rgb_n if is_l else None), (layout_overlaps(boxes) if is_l else [])
        anim_ids = [ci for ci, c in enumerate(cues) if (new_e[ci] or new_n[ci]) and self.story["scenes"][c["scene"]].get("kind") == "diagram"]
        def build_anim(ci):
            c = cues[ci]; si, bi = c["scene"], c["beat"]; sc = self.story["scenes"][si]; gs = float((sc.get("d") or {}).get("stagger", 0.3))
            ep, nsm = {e: ease_out_quad((0.25 - j * gs) / 0.55) for j, e in enumerate(new_e[ci])}, {n: 1.0 + 0.08 * (1.0 - ease_out_quad((0.25 - j * gs) / 0.45)) for j, n in enumerate(new_n[ci])}
            rp_w, rp_h = int(round(pw_p * self.S / 1.5)), int(round(ph_p * self.S / 1.5)); patch = Image.new("RGB", (rp_w, rp_h), self.rgb["paper"]); self._draw_diagram(ImageDraw.Draw(patch, "RGBA"), self._cfg(sc), si, bi, (0.0, 0.0, pw_p / 1.5, ph_p / 1.5), False, None, ep, nsm, 0.25)
            pa = np.asarray(patch); pa = cv2.resize(pa, (pw_p, ph_p), interpolation=cv2.INTER_LINEAR) if (rp_w, rp_h) != (pw_p, ph_p) else pa; py = cv2.cvtColor(pa, cv2.COLOR_RGB2YUV_I420)
            return ci, (py[:ph_p], py[ph_p:ph_p + ph_p // 4].reshape(ph_p // 2, pw_p // 2), py[ph_p + ph_p // 4:].reshape(ph_p // 2, pw_p // 2))
        bg = ThreadPoolExecutor(max_workers=max(2, workers))
        cov_f = bg.submit(self.render_cover, cover_path) if cover_path else None
        car_f = bg.submit(lambda: (self.render_stills(carousel_dir, True, watermark), [p.replace(carousel_dir / f"{i:02d}.png") for i, p in enumerate(sorted(carousel_dir.glob("scene-*.png")), 1)])) if carousel_dir else None
        st_futs, an_futs = [bg.submit(build_st, it) for it in uniq_st.items()], [bg.submit(build_anim, ci) for ci in anim_ids]
        state_yuv, state_thumb, stills_warns, wr_f = {}, {}, [], []
        for f_s in st_futs:
            (si, bi), yuv, th, srgb, sws = f_s.result(); state_yuv[(si, bi)] = yuv
            if th is not None: state_thumb[(si, bi)] = th
            if srgb is not None: stills_dir.mkdir(parents=True, exist_ok=True); stills_warns += [f"scene {si + 1}: {w}" for w in sws]; wr_f.append(bg.submit(imwrite_utf8, stills_dir / f"scene-{si + 1:02d}.png", srgb, None, True))
        anim_patches, ct, pts_list, f, ci = dict(f_a.result() for f_a in an_futs), [c["t"] for c in cues], [], 0, 0
        while f < n_total:
            t_s = f / fps
            while ci + 1 < len(ct) and ct[ci + 1] <= t_s: ci += 1
            dt = t_s - ct[ci]; pts_list.append((f, ci, dt)); f = (f + 1) if cfr else max(f + 1, min(f + (6 if dt < 0.40 and ci in anim_patches else 18), int(math.ceil(ct[ci + 1] * fps)) if ci + 1 < len(ct) else n_total))
        if pts_list[-1][0] < n_total - 1:
            t_l = (n_total - 1) / fps
            while ci + 1 < len(ct) and ct[ci + 1] <= t_l: ci += 1
            pts_list.append((n_total - 1, ci, t_l - ct[ci]))
        vbuf, grays, lkey, p1, p2 = io.BytesIO(), [], None, None, None
        with av.open(vbuf, mode="w", format="matroska") as vc:
            vs = vc.add_stream("libx264", rate=fps); vs.width, vs.height, vs.pix_fmt, vs.time_base = self.W, self.H, "yuv420p", Fraction(1, fps)
            vs.options = {"preset": "ultrafast", "crf": "21", "threads": str(workers), "rc-lookahead": "0", "sync-lookahead": "0", "aq-mode": "0", "scenecut": "0", "x264-params": "cabac=0:ref=1:deblock=0,0:analyse=none:me=dia:subme=0:trellis=0"}
            vf = av.VideoFrame(self.W, self.H, "yuv420p"); yp, up, vp = np.frombuffer(vf.planes[0], dtype=np.uint8).reshape(self.H, vf.planes[0].line_size), np.frombuffer(vf.planes[1], dtype=np.uint8).reshape(self.H // 2, vf.planes[1].line_size), np.frombuffer(vf.planes[2], dtype=np.uint8).reshape(self.H // 2, vf.planes[2].line_size)
            for p_i, c_i, dt in pts_list:
                c = cues[c_i]; si, bi, t_s = c["scene"], c["beat"], p_i / fps; sy, su, sv = state_yuv[(si, bi)]
                if dt < 0.35 and (pa := anim_patches.get(c_i)) is not None:
                    yp[:, :self.W], up[:, :self.W // 2], vp[:, :self.W // 2] = sy, su, sv; yp[by0:by1, bx0:bx1], up[by0 // 2:by0 // 2 + ph_p // 2, bx0 // 2:bx0 // 2 + pw_p // 2], vp[by0 // 2:by0 // 2 + ph_p // 2, bx0 // 2:bx0 // 2 + pw_p // 2] = pa; lkey = p1 = p2 = None
                elif lkey != (si, bi): yp[:, :self.W], up[:, :self.W // 2], vp[:, :self.W // 2] = sy, su, sv; lkey, p1, p2 = (si, bi), None, None
                else:
                    if p1: yp[p1[1]:p1[1] + D, p1[0]:p1[0] + D] = sy[p1[1]:p1[1] + D, p1[0]:p1[0] + D]
                    if p2: yp[p2[1]:p2[1] + D, p2[0]:p2[0] + D] = sy[p2[1]:p2[1] + D, p2[0]:p2[0] + D]
                a1, a2 = 2 * math.pi * t_s / 9, 2 * math.pi * t_s / 11
                x1, y1 = max(0, min(self.W - D, int(self.W * (0.5 + 0.30 * math.cos(a1))) - _PR)), max(0, min(self.H - D, int(self.H * (0.5 + 0.26 * math.sin(a1))) - _PR))
                x2, y2 = max(0, min(self.W - D, int(self.W * (0.5 + 0.30 * math.sin(a2))) - _PR)), max(0, min(self.H - D, int(self.H * (0.5 - 0.26 * math.cos(a2))) - _PR))
                cv2.add(yp[y1:y1 + D, x1:x1 + D], _GLOW_PATCH, dst=yp[y1:y1 + D, x1:x1 + D]); cv2.subtract(yp[y2:y2 + D, x2:x2 + D], _GLOW_PATCH, dst=yp[y2:y2 + D, x2:x2 + D]); p1, p2 = (x1, y1), (x2, y2)
                vf.pts = p_i; [vc.mux(pkt) for pkt in vs.encode(vf)]; grays.append((p_i, yp[::stride, :self.W:stride].copy()))
            [vc.mux(pkt) for pkt in vs.encode()]
        ab = audio_blob.result() if hasattr(audio_blob, "result") else audio_blob
        with av.open(str(out_path), mode="w", options={"movflags": "+faststart"}) as out_c, av.open(io.BytesIO(vbuf.getvalue()), mode="r", format="matroska") as vin:
            ovs = out_c.add_stream_from_template(vin.streams.video[0]); ain = av.open(io.BytesIO(ab[0]), mode="r", format=ab[1]) if ab is not None else None; oas = out_c.add_stream_from_template(ain.streams.audio[0]) if ain is not None else None
            [out_c.mux(setattr(pkt, "stream", ovs) or pkt) for pkt in vin.demux(vin.streams.video[0]) if pkt.dts is not None]
            if ain is not None and oas is not None: [out_c.mux(setattr(pkt, "stream", oas) or pkt) for pkt in ain.demux(ain.streams.audio[0]) if pkt.dts is not None]; ain.close()
        if sheet_path is not None:
            cv_s = np.full((((sheet_n + sheet_cols - 1) // sheet_cols) * th_s, sheet_cols * tw_s, 3), 255, dtype=np.uint8)
            for k_s in range(sheet_n):
                ts = total_dur * (k_s + 0.5) / sheet_n; ch = next((c for c in reversed(cues) if c["t"] <= ts), cues[0]); th = state_thumb[(ch["scene"], ch["beat"])].copy()
                cv2.rectangle(th, (6, 6), (72, 36), (255, 255, 255), -1); cv2.putText(th, f"{ts:.0f}s", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 220), 2, cv2.LINE_AA)
                r_s, c_s = divmod(k_s, sheet_cols); cv_s[r_s * th_s:(r_s + 1) * th_s, c_s * tw_s:(c_s + 1) * tw_s] = th
            imwrite_utf8(sheet_path, cv_s, [cv2.IMWRITE_JPEG_QUALITY, 88])
        [wf.result() for wf in wr_f]; (cov_f.result() if cov_f else None); (car_f.result() if car_f else None); bg.shutdown(wait=True)
        gh_s, gw_s = grays[0][1].shape; fg = np.empty((n_total, gh_s, gw_s), dtype=np.int16)
        for idx_g, (p0, g0) in enumerate(grays): fg[p0:(grays[idx_g + 1][0] if idx_g + 1 < len(grays) else n_total)] = g0
        diffs = np.abs(fg[1:] - fg[:-1]).mean(axis=(1, 2)) if n_total > 1 else np.zeros(0); flat = diffs < 0.15; cur = best = best_at = 0
        for i_d, x_f in enumerate(flat):
            cur = cur + 1 if x_f else 0
            if cur > best: best, best_at = cur, i_d - cur + 1
        return {"frames": n_total, "dur": n_total / fps, "moving_pct": float(100 * (1 - flat.mean())) if len(flat) else 0.0, "median_change": float(np.median(diffs)) if len(diffs) else 0.0, "cuts": int((diffs > 8).sum()) if len(diffs) else 0, "longest_still_frames": int(best), "longest_still_s": best / fps, "longest_at_s": best_at / fps}, stills_warns
