"""轻量自包含 Property-based Testing（属性测试）引擎：策略组合子 + 确定性种子 + 自动 Shrinking 反例缩减。"""
from __future__ import annotations
import math, random
from typing import Any, Callable


class Strategy:
    def __init__(self, draw_fn: Callable[[random.Random], Any], shrink_fn: Callable[[Any], list[Any]] | None = None):
        self._draw, self._shrink = draw_fn, shrink_fn or (lambda _: [])

    def draw(self, rng: random.Random) -> Any:
        return self._draw(rng)

    def shrink(self, val: Any) -> list[Any]:
        return self._shrink(val)

    def map(self, fn: Callable[[Any], Any]) -> "Strategy":
        return Strategy(lambda rng: fn(self.draw(rng)))

    def filter(self, pred: Callable[[Any], bool], max_tries: int = 200) -> "Strategy":
        def draw(rng):
            for _ in range(max_tries):
                v = self.draw(rng)
                if pred(v): return v
            raise RuntimeError("Strategy.filter 未能在限定次数内采样出满足条件的值")
        return Strategy(draw, lambda v: [c for c in self.shrink(v) if pred(c)])


def just(val: Any) -> Strategy:
    return Strategy(lambda _: val)


def booleans() -> Strategy:
    return Strategy(lambda r: r.choice([False, True]), lambda v: [False] if v else [])


def integers(min_value: int = -100, max_value: int = 100) -> Strategy:
    def shrink(v: int) -> list[int]:
        cands = []
        if v != 0 and min_value <= 0 <= max_value: cands.append(0)
        if v > min_value: cands.extend([min_value, max(min_value, v // 2), v - 1])
        elif v < max_value: cands.extend([max_value, min(max_value, v // 2), v + 1])
        return list(dict.fromkeys(c for c in cands if c != v and min_value <= c <= max_value))
    return Strategy(lambda r: r.randint(min_value, max_value), shrink)


def floats(min_value: float = 0.0, max_value: float = 1.0) -> Strategy:
    def draw(r):
        pick = r.random()
        if pick < 0.05: return float(min_value)
        if pick < 0.10: return float(max_value)
        return r.uniform(min_value, max_value)
    def shrink(v: float) -> list[float]:
        cands = [min_value, (min_value + v) / 2.0, round(v, 2)]
        return [c for c in cands if min_value <= c <= max_value and abs(c - v) > 1e-9]
    return Strategy(draw, shrink)


def sampled_from(seq) -> Strategy:
    items = list(seq)
    return Strategy(lambda r: r.choice(items), lambda v: [items[0]] if items and v != items[0] else [])


def one_of(*strats: Strategy) -> Strategy:
    return Strategy(lambda r: r.choice(strats).draw(r))


def text(alphabet: str, min_size: int = 0, max_size: int = 12) -> Strategy:
    def shrink(s: str) -> list[str]:
        if len(s) <= min_size: return []
        cands = [s[:min_size], s[:len(s) // 2], s[1:], s[:-1]]
        return list(dict.fromkeys(c for c in cands if len(c) >= min_size and c != s))
    return Strategy(lambda r: "".join(r.choice(alphabet) for _ in range(r.randint(min_size, max_size))), shrink)


def lists(elem: Strategy, min_size: int = 0, max_size: int = 8, unique_by: Callable[[Any], Any] | None = None) -> Strategy:
    def draw(r):
        n = r.randint(min_size, max_size); out, seen = [], set()
        for _ in range(n * 8 + 4):
            if len(out) >= n: break
            v = elem.draw(r); k = unique_by(v) if unique_by else None
            if unique_by is None or k not in seen:
                if unique_by: seen.add(k)
                out.append(v)
        return out
    def shrink(xs: list) -> list[list]:
        out = []
        if len(xs) > min_size:
            out.extend([xs[:min_size], xs[:len(xs) // 2], xs[1:], xs[:-1]])
        for i, x in enumerate(xs):
            for sx in elem.shrink(x)[:2]:
                cand = xs[:i] + [sx] + xs[i + 1:]
                if unique_by is None or len({unique_by(z) for z in cand}) == len(cand): out.append(cand)
        return out
    return Strategy(draw, shrink)


def tuples(*strats: Strategy) -> Strategy:
    def shrink(t: tuple) -> list[tuple]:
        out = []
        for i, (s, v) in enumerate(zip(strats, t)):
            for sv in s.shrink(v)[:2]: out.append(t[:i] + (sv,) + t[i + 1:])
        return out
    return Strategy(lambda r: tuple(s.draw(r) for s in strats), shrink)


def hex_colors() -> Strategy:
    return Strategy(lambda r: f"#{r.randint(0, 0xFFFFFF):06X}", lambda c: ["#000000", "#FFFFFF"] if c not in ("#000000", "#FFFFFF") else [])


def forall(strategy: Strategy, examples: int = 120, seed: int = 20261212):
    """属性测试装饰器：随机采样 examples 次，若失败自动 Shrinking 到最小反例并附复现种子。"""
    def deco(prop_fn: Callable[[Any], None]):
        def wrapped(self=None):
            rng = random.Random(seed)
            for idx in range(examples):
                val = strategy.draw(rng)
                try:
                    prop_fn(self, val) if self is not None else prop_fn(val)
                except Exception as exc:
                    # 贪心缩减反例直到找到最小失败输入
                    best, best_err = val, exc
                    for _ in range(60):
                        improved = False
                        for cand in strategy.shrink(best):
                            try:
                                prop_fn(self, cand) if self is not None else prop_fn(cand)
                            except Exception as e2:
                                best, best_err, improved = cand, e2, True; break
                        if not improved: break
                    raise AssertionError(
                        f"属性测试失败（样本 #{idx}, seed={seed}）\n最小反例：{best!r}\n原始异常：{type(best_err).__name__}: {best_err}"
                    ) from best_err
        wrapped.__name__ = prop_fn.__name__
        wrapped.__doc__ = prop_fn.__doc__
        return wrapped
    return deco
