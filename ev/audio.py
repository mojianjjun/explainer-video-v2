"""纯内存 NumPy DSP 音频管线：44.1kHz 立体声 160kbps、4x 真峰防削波、EBU R128 饱满响度、向量化混音。"""
from __future__ import annotations
import asyncio, io, math, os, pathlib, subprocess, wave
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
import av, numpy as np
from .core import SKILL_ROOT, apply_pronounce, canonical_text

SR, _BGM_CACHE, _VOICE_CACHE = 44100, {}, {}

def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    if (n := len(x)) < 8: return x.astype(np.float32)
    nfft = 1 << (min(n, 8192) - 1).bit_length(); z1 = np.exp(-2j * np.pi * np.fft.rfftfreq(nfft, 1.0)).astype(np.complex64); z2 = z1 * z1
    k1, q1, vh = math.tan(math.pi * 1681.974450955533 / sr), 0.7071752369554196, 10.0 ** (3.999843853973347 / 20.0)
    vb, a0, k2, q2 = vh ** 0.4996667741545416, 1 + k1 / 0.7071752369554196 + k1 * k1, math.tan(math.pi * 38.13547087602444 / sr), 0.5003270373238773; a02 = 1 + k2 / q2 + k2 * k2
    H = (((vh + vb * k1 / q1 + k1 * k1) + 2 * (k1 * k1 - vh) * z1 + (vh - vb * k1 / q1 + k1 * k1) * z2) / (a0 + 2 * (k1 * k1 - 1) * z1 + (1 - k1 / q1 + k1 * k1) * z2)) * ((1 - 2 * z1 + z2) / (a02 + 2 * (k2 * k2 - 1) * z1 + (1 - k2 / q2 + k2 * k2) * z2))
    out, xf = np.empty(n, dtype=np.float32), x.astype(np.float32)
    for i in range(0, n, nfft): seg = xf[i:i + nfft]; out[i:i + len(seg)] = np.fft.irfft(np.fft.rfft(seg, nfft) * H, nfft)[:len(seg)]
    return out

def true_peak_db(pcm: np.ndarray) -> float:
    arr = np.atleast_2d(np.asarray(pcm, dtype=np.float32))
    if arr.shape[1] == 0: return -180.0
    pk = float(np.max(np.abs(arr)))
    if arr.shape[1] >= 4: pk = max(pk, float(np.max(np.abs(0.5625 * (arr[:, 1:-2] + arr[:, 2:-1]) - 0.0625 * (arr[:, :-3] + arr[:, 3:])))))
    return 20.0 * math.log10(max(pk, 1e-9))

def measure_lufs(pcm: np.ndarray, sr: int = SR) -> tuple[float, float]:
    arr = np.atleast_2d(np.asarray(pcm, dtype=np.float32)); tp = true_peak_db(arr)
    if arr.shape[1] == 0 or tp < -130.0: return -70.0, tp
    dec = 4 if (sr >= 40000 and arr.shape[1] > sr * 8) else (2 if (sr >= 22000 and arr.shape[1] > sr * 8) else 1)
    work, wsr = (arr[:, :(arr.shape[1] // dec) * dec].reshape(arr.shape[0], -1, dec).mean(axis=2), sr // dec) if dec > 1 else (arr, sr)
    sq, win, hop = sum((_k_weight(ch, wsr) ** 2) for ch in work), max(1, int(0.4 * wsr)), max(1, int(0.1 * wsr))
    if len(sq) < win: return -0.691 + 10.0 * math.log10(max(float(np.mean(sq)), 1e-12)), tp
    cs = np.concatenate([[0.0], np.cumsum(sq, dtype=np.float64)]); idx = np.arange(0, len(sq) - win + 1, hop)
    z = (cs[idx + win] - cs[idx]) / win; l = -0.691 + 10.0 * np.log10(np.maximum(z, 1e-12)); ab = z[l > -70.0]
    if not ab.size: return -70.0, tp
    rel = z[l > (-0.691 + 10.0 * math.log10(float(np.mean(ab))) - 10.0)]
    return -0.691 + 10.0 * math.log10(max(float(np.mean(rel if rel.size else ab)), 1e-12)), tp

def normalize_pcm(pcm: np.ndarray, sr: int = SR, target_lufs: float = -20.0, limit: float = 0.5) -> tuple[np.ndarray, float]:
    cur, _ = measure_lufs(pcm, sr)
    return (np.clip(pcm, -1.0, 1.0).astype(np.float32), cur) if (cur <= -69.5 or abs(cur - target_lufs) < 0.5) else (np.clip(pcm.astype(np.float32) * float(10.0 ** ((target_lufs - cur) / 20.0)), -limit, limit), cur)

def decode_audio(path: str | os.PathLike, sr: int = SR, mono: bool = True, max_sec: float | None = None) -> np.ndarray:
    res, chunks, got, cap = av.audio.resampler.AudioResampler(format="fltp", layout="mono" if mono else "stereo", rate=sr), [], 0, (int(max_sec * sr) if max_sec else 0)
    with av.open(str(path), mode="r") as c:
        for fr in c.decode(audio=0):
            for rf in res.resample(fr): a = rf.to_ndarray(); chunks.append(a); got += a.shape[1]
            if cap and got >= cap: break
        if not (cap and got >= cap): chunks += [rf.to_ndarray() for rf in res.resample(None)]
    arr = np.concatenate(chunks, axis=1).astype(np.float32) if chunks else np.zeros((0,) if mono else (2, 0), dtype=np.float32); arr = arr[:, :cap] if (cap and arr.shape[1] > cap) else arr
    return arr[0] if mono else arr

def _encode_pcm(target, pcm: np.ndarray, codec: str, sr: int, fmt: str | None = None, opts: dict | None = None, bitrate: int | None = None):
    arr = np.atleast_2d(np.clip(pcm, -1.0, 1.0)).astype(np.float32); layout = "mono" if arr.shape[0] == 1 else "stereo"
    with av.open(target, mode="w", **({"format": fmt} if fmt else {})) as c:
        s = c.add_stream(codec, rate=sr, layout=layout); s.time_base = Fraction(1, sr)
        if bitrate: s.bit_rate = bitrate
        if opts: s.options = opts
        af = av.AudioFrame.from_ndarray(np.ascontiguousarray(arr), format="fltp", layout=layout); af.sample_rate = sr; af.pts = 0; af.time_base = Fraction(1, sr); [c.mux(pkt) for pkt in [*s.encode(af), *s.encode()]]

def write_wav(path: str | os.PathLike, pcm: np.ndarray, sr: int = SR):
    arr = np.clip(pcm, -1.0, 1.0); ch, data = (arr.shape[0], (arr.T * 32767.0).astype("<i2").tobytes()) if arr.ndim == 2 else (1, (arr * 32767.0).astype("<i2").tobytes())
    with wave.open(str(path), "wb") as w: w.setnchannels(ch); w.setsampwidth(2); w.setframerate(sr); w.writeframes(data)

def _lp(x: np.ndarray, alpha: float) -> np.ndarray:
    nfft = 1 << max(1, len(x) - 1).bit_length(); return x.astype(np.float32).copy() if len(x) < 2 else np.fft.irfft(np.fft.rfft(x.astype(np.float32), nfft) * (alpha / (1 - (1 - alpha) * np.exp(-2j * np.pi * np.fft.rfftfreq(nfft, 1.0)))), nfft)[:len(x)].astype(np.float32)

def limit_peaks(x: np.ndarray, ceil: float = 0.84, sr: int = SR) -> np.ndarray:
    """前视限幅器：5ms 块峰值取 3 邻块最小增益（含前视与保持）再做块宽滑动平均平滑，稀疏真峰透明压到 ceil 之下且绝不过冲。"""
    arr = np.atleast_2d(x); b, N = max(1, int(0.005 * sr)), x.shape[-1]; nb = -(-N // b)
    pk = np.pad(np.abs(arr), ((0, 0), (0, nb * b - N))).reshape(arr.shape[0], nb, b).max(axis=2).max(axis=0)
    r = np.pad(np.minimum(1.0, ceil / np.maximum(pk, 1e-9)), (1, 1), constant_values=1.0); G = np.minimum(np.minimum(r[:-2], r[1:-1]), r[2:])
    cs = np.cumsum(np.pad(np.pad(np.repeat(G, b), (0, b)), (1, 0))); ma = ((cs[b:] - cs[:-b])[:N] / b)[None, :]
    y = arr * ma; return y if true_peak_db(y) <= 20.0 * math.log10(ceil) else y * (ceil / max(10.0 ** (true_peak_db(y) / 20.0), 1e-6))

def synth_music(dur: float, mood: str = "warm", seed: int = 7, tempo: float | None = None, sr: int = SR, mellow: bool = False) -> np.ndarray:
    dur, is_calm = max(0.05, float(dur)), mellow or mood == "calm"
    t_def, shift, pad_g, spc, echo = {"calm": (1.0, -1, 0.10, (2.4, 4.6), True), "warm": (1.0, 0, 0.10, (1.8, 3.4), False), "bright": (1.15, 1, 0.08, (1.3, 2.6), False), "tense": (0.8, 0, 0.17, (0.9, 1.9), True)}["calm" if is_calm else mood]
    tp, n, rng = tempo or t_def, max(1, int((dur + 3.0) * sr)), np.random.default_rng(seed); t, mix = np.arange(n, dtype=np.float32) / sr, np.zeros((2, n), dtype=np.float32)
    sc = [146.83, 164.81, 185.00, 220.00, 246.94, 293.66, 329.63, 369.99, 440.00, 493.88]; sc = ([f / 2 for f in sc[1:7]] + sc[1:4]) if is_calm else (([f * 2 for f in sc[1:7]] + sc[5:8]) if shift else sc)
    def pluck(fr, st, g, pan):
        L = 4.2 if is_calm else 2.6; i0, i1 = int(st * sr), min(int((st + L) * sr), n)
        if i0 >= i1: return
        x = np.arange(i1 - i0, dtype=np.float32) / sr; w = (np.sin(2 * np.pi * fr * x) + (0.18 if is_calm else (0.5 if mood == "bright" else 0.35)) * np.sin(4 * np.pi * fr * x) * np.exp(-x * 3) + 0.12 * np.sin(6 * np.pi * fr * x) * np.exp(-x * 6)) * (1 - np.exp(-x * 180)) * np.exp(-x * 2.4 / L * 2.6) * g
        mix[0, i0:i1] += w * math.sqrt(0.5 * (1 - pan)); mix[1, i0:i1] += w * math.sqrt(0.5 * (1 + pan))
    pos, k = 0.8, 0
    while pos < dur - 1.5:
        k = int(np.clip(k + int(rng.integers(-2, 3)), 0, len(sc) - 1)); g = 0.5 if is_calm else (0.42 if k < 5 else 0.34); pluck(sc[k], pos, g, float(rng.uniform(-0.35, 0.35)))
        if rng.random() < (0.5 if mood == "tense" else 0.3): pluck(sc[max(0, k - 2)], pos + 0.12, g * 0.5, float(rng.uniform(-0.3, 0.3)))
        pos += float(rng.uniform(*spc)) * tp
    pad = np.sin(2 * np.pi * 73.42 * t) * (pad_g + 0.03 * np.sin(2 * np.pi * 0.07 * t)) + (0.06 * np.sin(2 * np.pi * 74.1 * t) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.11 * t)) if mood == "tense" else 0)
    fade = np.minimum(1.0, t / 2.0) * np.minimum(1.0, np.maximum(0.0, (dur + 2.5 - t) / 2.5)); mix += (pad * fade)[None, :]
    if echo:
        if is_calm: mix[0], mix[1] = _lp(mix[0], 0.16), _lp(mix[1], 0.16)
        dry = mix.copy(); [mix.__setitem__((slice(None), slice(kd, None)), mix[:, kd:] + dry[:, :n - kd] * g) for d, g in ((0.19, 0.30), (0.37, 0.20), (0.61, 0.12)) if 0 < (kd := int(d * sr)) < n]
    mix *= fade[None, :]; return (mix / (float(np.max(np.abs(mix))) or 1.0) * 0.7).astype(np.float32)

def duck_gain(env: np.ndarray) -> np.ndarray:  # 侧链压低：人声包络每高 10 dB 配乐退 8 dB，且最深只退 8 dB——人声下琴声变轻但不会消失
    return np.maximum(np.maximum(env / 0.04, 1.0) ** (-0.8), 0.398)

def mix_audio(voice_pcm: np.ndarray | None, cues: list[dict], dur: float, bgm_path: str | None = None, mood: str | None = None, no_music: bool = False, no_sfx: bool = False, music_db: float = -17.0, sr: int = SR) -> tuple[np.ndarray, float]:
    n = max(1, int(round(max(0.05, dur) * sr))); vo = np.zeros(n, dtype=np.float32)
    if voice_pcm is not None: v0 = np.asarray(voice_pcm, dtype=np.float32); v0 = v0.mean(axis=0) if v0.ndim == 2 else v0; vo[:min(n, len(v0))] = v0[:min(n, len(v0))]
    out = np.stack([vo, vo], axis=0)
    if not no_music:
        mus = synth_music(dur, mood=mood, sr=sr) if mood else None
        if mus is None and (bp := pathlib.Path(bgm_path) if bgm_path else SKILL_ROOT / "assets/bgm/qiufengci.mp3").exists():
            ck = (str(bp.resolve()), sr, int(math.ceil(dur + 1)))
            if ck not in _BGM_CACHE: _BGM_CACHE[ck] = decode_audio(bp, sr=sr, mono=False, max_sec=ck[2])
            mus = _BGM_CACHE[ck]
        if mus is not None and mus.shape[1] > 0:
            mus = np.tile(mus, (1, (n + mus.shape[1] - 1) // mus.shape[1]))[:, :n] if mus.shape[1] < n else mus[:, :n]
            t, fd1, fd2, blk = np.arange(n, dtype=np.float32) / sr, max(1e-3, min(1.5, dur * 0.4)), max(1e-3, min(2.5, dur * 0.4)), max(1, int(0.02 * sr)); nb = (n + blk - 1) // blk
            env = _lp(np.sqrt(np.pad(vo * vo, (0, nb * blk - n)).reshape(nb, blk).mean(axis=1)), 0.25)
            out += mus * (np.minimum(1.0, t / fd1) * np.minimum(1.0, np.maximum(0.0, (dur - t) / fd2)) * float(10.0 ** (music_db / 20.0)) * np.repeat(duck_gain(env), blk)[:n])[None, :]
    if not no_sfx:
        sfx, starts, rng = np.zeros(n, dtype=np.float32), sorted({float(c["t"]) for c in cues if c.get("beat", 0) == 0}), np.random.default_rng(7)
        for k, t0 in enumerate(starts):
            last = k == len(starts) - 1; x = np.arange(int((1.4 if last else 0.22) * sr), dtype=np.float32) / sr
            w = ((np.sin(2 * np.pi * 659.25 * x) + 0.5 * np.sin(2 * np.pi * 987.77 * x) * np.exp(-x * 3)) * np.exp(-x * 2.6) * 0.28 if last else (np.sin(2 * np.pi * 1174.66 * x) + 0.4 * np.sin(2 * np.pi * 1760 * x)) * np.exp(-x * 34) * 0.2)
            if 0 <= (i0 := int(t0 * sr)) < n: sfx[i0:i0 + min(len(w), n - i0)] += w[:min(len(w), n - i0)]
        L = max(8, int(0.55 * sr)); x = np.arange(L, dtype=np.float32) / sr; ns = rng.standard_normal(L).astype(np.float32); sw = np.exp(-x * 5.5)  # whoosh 仅计算一次，所有聚焦点复用
        y = (sw * _lp(ns, 1 - math.exp(-2 * math.pi * 2800 / sr)) + (1 - sw) * _lp(ns, 1 - math.exp(-2 * math.pi * 350 / sr))) * (np.maximum(0.0, np.sin(np.pi * x / max(float(x[-1]), 1e-6))) ** 1.5) * 0.12
        for c in cues:
            if c.get("focus") and 0 <= (i0 := int(float(c["t"]) * sr)) < n: sfx[i0:i0 + min(L, n - i0)] += y[:min(L, n - i0)]
        out += (sfx * 0.9)[None, :]
    # 两遍 EBU R128：线性推子到 -15.5 LUFS，再由前视限幅器把稀疏真峰透明压到 -1.5 dBTP（不做全局真峰让步，响度饱满不削波）
    in_i, _ = measure_lufs(out, sr)
    if in_i > -69.5: out = limit_peaks(out * float(10.0 ** ((-15.5 - in_i) / 20.0)), 0.84, sr).astype(np.float32)
    idx = np.arange(n, dtype=np.uint32); out += ((((idx * np.uint32(2654435761)) >> np.uint32(16)) % np.uint32(3)).astype(np.float32) - 1.0)[None, :] / 32768.0
    np.clip(out, -0.84, 0.84, out=out); return out, in_i

def assemble_voice(cues: list[dict], clips_dir: str | os.PathLike | None, sr: int = SR) -> tuple[dict[str, np.ndarray], dict[str, float]]:
    if not clips_dir or not pathlib.Path(clips_dir).exists(): return {}, {}
    files = {p.stem: p for p in pathlib.Path(clips_dir).iterdir() if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac")}
    lids = list(dict.fromkeys(c["line_id"] for c in cues if c.get("beat", 0) >= 1))
    if miss := [lid for lid in lids if lid not in files]: raise FileNotFoundError(f"缺少配音片段 {miss[0]}.mp3")
    def load_one(lid):
        p = files[lid]; key = (str(p.resolve()), p.stat().st_mtime_ns, sr)
        if key not in _VOICE_CACHE:  # 读入即归一到 -20 LUFS（峰值不破 0.5，纯增益不削波），兼容历史遗留的过轻配音片段
            pcm = decode_audio(p, sr=sr, mono=True); cur, tp = measure_lufs(pcm, sr)
            _VOICE_CACHE[key] = pcm * min(10.0 ** ((-20.0 - cur) / 20.0), 0.5 / max(10.0 ** (tp / 20.0), 1e-6)) if cur > -69.5 else pcm
        return _VOICE_CACHE[key]
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(lids)))) as ex: pcms = list(ex.map(load_one, lids))
    return dict(zip(lids, pcms)), {lid: len(p) / sr for lid, p in zip(lids, pcms)}

def lay_voice_track(cues: list[dict], cache: dict[str, np.ndarray], total_dur: float, sr: int = SR) -> np.ndarray:
    n = max(1, int(math.ceil(total_dur * sr))); track = np.zeros(n, dtype=np.float32)
    for c in cues:
        if c.get("beat", 0) >= 1 and (pcm := cache.get(c["line_id"])) is not None and (m := min(len(pcm), n - (i0 := int(round(c["t"] * sr))))) > 0: track[i0:i0 + m] = pcm[:m]
    return track

def encode_aac_blob(pcm: np.ndarray, sr: int = SR, fast: bool = False) -> tuple[bytes, str]:
    """44.1kHz 立体声 160kbps 高保真 AAC（--fast 为单声道 128kbps 预览音轨），优先 Windows MediaFoundation 编码器。"""
    arr = np.atleast_2d(np.clip(pcm, -1.0, 1.0)); st, ch, br = (arr[:1], 1, "128k") if fast else ((np.repeat(arr, 2, axis=0) if arr.shape[0] == 1 else arr[:2]), 2, "160k")
    if os.name == "nt":
        r = subprocess.run(["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(sr), "-ac", str(ch), "-i", "pipe:0", "-c:a", "aac_mf", "-b:a", br, "-f", "matroska", "pipe:1"], input=(st.T * 32767.0).astype("<i2").tobytes(), capture_output=True)
        if r.returncode == 0 and r.stdout: return r.stdout, "matroska"
    buf = io.BytesIO(); _encode_pcm(buf, st, "aac", sr, fmt="matroska", opts={"aac_coder": "fast"}, bitrate=int(br[:-1]) * 1000); return buf.getvalue(), "matroska"

def tts_run(lines: list[tuple[str, str]], clips_dir: str | os.PathLike, voice: str = "zh-CN-YunyangNeural", rate: str = "-4%", pronounce: dict | None = None, voices: dict | None = None, target_lufs: float = -20.0, audition: str | None = None, out_dir: str = "audition"):
    import edge_tts
    pron, vmap = pronounce or {}, {canonical_text(k): v for k, v in (voices or {}).items()}
    async def synth_one(text, v, rt, pitch, dst):
        sp = apply_pronounce(canonical_text(text), pron)
        for k in range(4):
            try: await edge_tts.Communicate(sp, v, **({"rate": rt, **({"pitch": pitch} if pitch else {})})).save(str(dst) + ".tmp"); os.replace(str(dst) + ".tmp", str(dst)); return
            except Exception:
                if k == 3: raise
                await asyncio.sleep(1.5 * (k + 1))
    def norm_file(p: pathlib.Path):
        out_p, cur = normalize_pcm(decode_audio(p, sr=24000, mono=True), sr=24000, target_lufs=target_lufs, limit=0.5)
        if abs(cur - target_lufs) >= 0.5 and cur > -69.5: tmp = p.with_suffix(".norm.mp3"); _encode_pcm(str(tmp), out_p[None, :], "libmp3lame", 24000); os.replace(tmp, p)
    async def run():
        if audition:
            od = pathlib.Path(out_dir); od.mkdir(parents=True, exist_ok=True); vs = [v["ShortName"] for v in await edge_tts.list_voices() if v["Locale"] == "zh-CN"]
            await asyncio.gather(*(synth_one(audition, v, "-4%", None, od / f"{v}.mp3") for v in vs)); return len(vs), vs
        cd = pathlib.Path(clips_dir); cd.mkdir(parents=True, exist_ok=True)
        async def one(lid, t):
            p, dst = vmap.get(canonical_text(t), {}), cd / f"{lid}.mp3"
            if not dst.exists(): await synth_one(t, p.get("voice", voice), p.get("rate", rate), p.get("pitch"), dst)
            norm_file(dst)
        if bad := [r for r in await asyncio.gather(*(one(lid, t) for lid, t in lines), return_exceptions=True) if isinstance(r, Exception)]: raise bad[0]
        return len(lines), []
    return asyncio.run(run())

def bgm_pick(folder: str | os.PathLike, top: int = 3, min_dur: float = 45.0) -> list[dict]:
    sr, rows = 22050, []
    for p in sorted(pathlib.Path(folder).glob("*")):
        if p.suffix.lower() not in (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac"): continue
        try: x = decode_audio(p, sr=sr, mono=True)
        except Exception: continue
        if len(x) < sr: continue
        hop = sr // 20; fr = x[:(len(x) // hop) * hop].reshape(-1, hop); spec = np.abs(np.fft.rfft(fr * np.hanning(hop), axis=1)).mean(axis=0); freqs = np.fft.rfftfreq(hop, 1 / sr); tot = float(spec.sum()) or 1.0
        cent, low, dens = float((spec * freqs).sum() / tot), float(spec[freqs < 150].sum() / tot), float((np.sqrt((fr ** 2).mean(axis=1) + 1e-12) > 0.01).mean())
        rows.append({"file": p.name, "dur": len(x) / sr, "centroid": cent, "low": low, "density": dens, "lufs": measure_lufs(x, sr)[0], "thick": round(100 * (max(0.0, 1 - (cent - 200) / 800) + min(1.0, low / 0.25) + min(1.0, dens / 0.7)) / 3, 1)})
    return sorted(rows, key=lambda r: -r["thick"])
