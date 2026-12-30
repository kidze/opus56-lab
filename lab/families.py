"""Two ideas of PROTOCOL.md section 5 that failed (the helpers' nine are in blank.py). The bets of the strategy that was found, and the ideas that share parts with it, are private and are not here. A family = GRID (its settings, fixed before the first run) and raw(d, **setting) -> signal in units of risk (-1 .. +1 a coin; + long).
sized() turns a signal into targets: every listed coin gets the same risk per unit of signal. The constant per family only sets the book's volatility, not its shape."""
import itertools
import numpy as np
from .world import clean


def grid(**k): return [dict(zip(k, v)) for v in itertools.product(*k.values())]
def name(s): return " ".join(f"{k}={'/'.join(map(str, v)) if isinstance(v, tuple) else v}" for k, v in s.items())


def sized(d, s, on=None):
    on = d.big if on is None else on; n = np.maximum(on.sum(1, keepdims=True), 4); return clean(d, d.by_risk(np.nan_to_num(np.where(on, s, 0.0))) / n, on)


FAMILIES = {}


def each_day(d): return np.flatnonzero(d.t.hour == 0)


def held(d, D, r):
    """values decided at the midnights r, held through the day: [day x coin] -> [hour x coin]"""
    k = np.searchsorted(r, np.arange(d.T), side="right") - 1; return np.where((k >= 0)[:, None], D[np.maximum(k, 0)], np.nan)


# 7 ------------------------------------------------ washed out: buy a coin for some days after its crowd was thrown out
class washed_out:
    GRID = grid(sign=("liquidated", "contracts gone", "gave up"), hard=(1.5, 2.5), keep=(3, 7, 14)); FIELDS = ("acc", "liq_l", "oi")
    @staticmethod
    def x(d, sign, field="acc"):
        k = ("washed", sign, field)
        if k in d._a: return d._a[k]
        v = np.maximum(d.vol(30), 0.3); fall = np.clip(-d.ret(3) / (v * np.sqrt(3 / 365)), -4, 4)                                                             # fall of the last 3 days in usual moves
        if sign == "liquidated": q = np.log1p(np.nan_to_num(d.fill_gaps(d.liq_l, 24)) * d.close); y = d.z(q, 180, 0.3)                                       # dollars of longs closed by force yesterday
        elif sign == "contracts gone": q = d.chg(np.log(np.where(d.oi > 0, d.fill_gaps(d.oi, 24), np.nan)), 3); y = np.where(fall > 0.5, -d.z(q, 180, 0.3), 0.0)   # open contracts vanish while the price falls
        else: L = getattr(d, field); q = d.chg(np.where(np.isfinite(L), d.ema(L, 0.25), np.nan), 3); y = np.where(fall > 0.5, -d.z(q, 180, 0.3), 0.0)              # long accounts leave while the price falls (normally they come)
        if getattr(d, "twin", False): y = np.where(np.isfinite(y), d.z(fall, 180, 0.3), np.nan)                                                                  # price-only: a fall just as rare
        d._a[k] = np.maximum(np.nan_to_num(y), 0.0); return d._a[k]
    @staticmethod
    def raw(d, sign, hard, keep, field="acc"): return np.maximum(d.hold(washed_out.x(d, sign, field), hard, -1e9, keep), 0.0)


# 8 ------------------------------------------------ hype: against the coins small traders pile into, among all liquid coins; decided once a day at 00:00 UTC
class hype:
    COINS = "liquid"; GRID = grid(score=(("turnover", "rise"), ("funding", "accounts"), ("turnover", "rise", "funding", "accounts", "small trades")), against=("bitcoin", "cold coins"), slow=(1, 5)); FIELDS = ("acc", "fund", "qv", "n")
    @staticmethod
    def ON(d): return d.liquid
    @staticmethod
    def part(d, p):
        k = ("hype", p); r = each_day(d)
        if k not in d._a:
            q = lambda f: np.nan_to_num(getattr(d, f)); day = lambda x: np.diff(np.cumsum(x, 0)[r], axis=0, prepend=np.zeros((1, d.N)))                                # sums of the 24 hours that end at each midnight
            roll = lambda x, w, m=0.5: d._do(__import__("lab.world", fromlist=["_roll"])._roll, x, w, max(2, int(w * m)), 0)
            if p == "turnover": u = day(q("qv")); u = np.where(u > 0, u, np.nan); y = np.log(roll(u, 3)) - np.log(roll(u, 90, 0.3))
            elif p == "rise": y = d.ret(14)[r] / (np.maximum(d.vol(30)[r], 0.5) * np.sqrt(14 / 365))
            elif p == "funding": y = roll(day(q("fund")), 3)
            elif p == "accounts": y = d.acc[r]
            else: u, n = day(q("qv")), day(q("n")); s = np.log(np.where((u > 0) & (n > 0), u / np.maximum(n, 1), np.nan)); y = -(roll(s, 3) - roll(s, 90, 0.3))   # the average trade gets smaller
            d._a[k] = y
        return d._a[k]
    @staticmethod
    def raw(d, score, against, slow, field=None):
        r = each_day(d); on = d.liquid[r] & (d.age[r] >= 60); S = [d.rank(hype.part(d, p), on) for p in (score if not getattr(d, "twin", False) else ("rise",))]; s = d.avg(*S); a = 1 - 0.5 ** (1 / slow); s = np.where(on, d._do(__import__("lab.world", fromlist=["_ema"])._ema, s, a), np.nan)
        k = d.rank(s, on); n = on.sum(1, keepdims=True); W = np.where(k >= 0.3, -1.0, 0.0) * (n >= 10)                                                        # the hottest fifth
        v = np.maximum(d.vol(30)[r], 0.3); g = np.nansum(np.where(W < 0, 1 / v, 0), 1)                                                                          # dollars short
        if against == "cold coins": c = np.where(k <= -0.3, 1.0, 0.0) * (n >= 10); h = np.nansum(np.where(c > 0, 1 / v, 0), 1); W = W + c * (g / np.maximum(h, 1e-9))[:, None]
        else: W[:, d.i("BTC")] += g * v[:, d.i("BTC")]
        return held(d, np.nan_to_num(W), r)


FAMILIES.update({c.__name__: c for c in (washed_out, hype)})
