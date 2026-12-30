"""What a rule sees: `d`, arrays [hour x coin]. Row k = what was known at the full hour d.t[k] (UTC). The exam year does not exist in World("research"): the arrays end before it."""
import json, zlib
from types import SimpleNamespace
import numpy as np, pandas as pd
from numba import njit
from .config import ARR, EXAM, FEE, FEE_THIN, LIQ_IN, R0, ROOT, T0

PRICE = ("close", "high", "low", "fill", "fund", "qv", "tbqv", "n")
SNAP = {"bin": "ls_all", "bin_top": "ls_top_acc", "bin_pos": "ls_top_pos"}            # Binance: all accounts, top traders by accounts, top traders by dollars; read as log(long / short)


# ------------------------------------------------ tools; every one looks back only
@njit(cache=True)
def _roll(x, w, mp, what):
    T, N = x.shape; o = np.full((T, N), np.nan)
    for j in range(N):
        s = s2 = 0.0; m = 0; off = np.nan
        for t in range(T):
            v = x[t, j]
            if v == v:
                if off != off: off = v
                v -= off; s += v; s2 += v * v; m += 1
            if t >= w:
                u = x[t - w, j]
                if u == u: u -= off; s -= u; s2 -= u * u; m -= 1
            if m >= mp and m > 0:
                if what == 0: o[t, j] = s / m + off
                elif what == 2: o[t, j] = s + m * off
                elif m > 1: q = (s2 - s * s / m) / (m - 1); o[t, j] = np.sqrt(q) if q > 1e-18 else np.nan
    return o


@njit(cache=True)
def _ext(x, w, sign):
    """highest (sign 1) or lowest (-1) value of the last w rows, by a queue"""
    T, N = x.shape; o = np.full((T, N), np.nan); q = np.zeros(T, np.int64)
    for j in range(N):
        a = b = 0
        for t in range(T):
            v = sign * x[t, j]
            if v == v:
                while b > a and sign * x[q[b - 1], j] <= v: b -= 1
                q[b] = t; b += 1
            while b > a and q[a] <= t - w: a += 1
            if b > a: o[t, j] = x[q[a], j]
        
    return o


@njit(cache=True)
def _ema(x, a):
    T, N = x.shape; o = np.full((T, N), np.nan)
    for j in range(N):
        y = np.nan
        for t in range(T):
            v = x[t, j]
            if v == v: y = v if y != y else y + a * (v - y)
            o[t, j] = y
    return o


@njit(cache=True)
def _ffill(x, k):
    T, N = x.shape; o = x.copy()
    for j in range(N):
        last, age = np.nan, 0
        for t in range(T):
            v = x[t, j]
            if v == v: last, age = v, 0
            else:
                age += 1
                if age <= k: o[t, j] = last
    return o


@njit(cache=True)
def _hold(x, en, ex, most):
    """+1 once x > en until x < ex; -1 once x < -en until x > -ex; at most `most` rows (0 = no limit), then not again on that side before x has come back inside"""
    T, N = x.shape; o = np.zeros((T, N))
    for j in range(N):
        s = tired = 0.0; k = 0
        for t in range(T):
            v = x[t, j]; k += 1
            if v != v: s = 0.0; continue
            if (tired > 0 and v <= en) or (tired < 0 and v >= -en): tired = 0.0
            if s != 0 and most > 0 and k > most: tired = s; s = 0.0
            elif (s > 0 and v < ex) or (s < 0 and v > -ex): s = 0.0
            if v > en and s <= 0 and tired <= 0: s = 1.0; k = 1
            elif v < -en and s >= 0 and tired >= 0: s = -1.0; k = 1
            o[t, j] = s
    return o


@njit(cache=True)
def _circle(x, k, least):
    """every column turned in a circle inside its own first .. last value by k rows, at least `least` rows away from its old place"""
    T, N = x.shape; o = np.full((T, N), np.nan)
    for j in range(N):
        a = 0
        while a < T and x[a, j] != x[a, j]: a += 1
        b = T - 1
        while b >= a and x[b, j] != x[b, j]: b -= 1
        L = b - a + 1
        if L <= 1: continue
        s = k % L // 168 * 168
        if min(s, L - s) < least: s = L // 2 // 168 * 168
        for t in range(L): o[a + (t + s) % L, j] = x[a + t, j]
    return o


class World:
    def __init__(self, coins="big", which="research", _rows=None, _arr=None, _cols=None):
        self.which = which
        if which != "research" and not (ROOT / "FREEZE.json").exists(): raise SystemExit("the exam year is locked: there is no FREEZE.json yet")
        self.meta = json.loads((ARR / "meta.json").read_text(encoding="utf-8")); names = self.meta["names"]; n = self.meta["n"]
        t = pd.date_range(T0, periods=n, freq="1h"); end = int(t.searchsorted(EXAM)) + 1 if which == "research" else n
        self.T = end if _rows is None else min(end, _rows); self.t = t[:self.T]
        self._day = np.maximum(0, np.searchsorted(np.flatnonzero(t.hour == 0), np.arange(self.T), side="right") - 1)
        if _cols is not None: self.cols = _cols
        elif isinstance(coins, str): m = np.load(ARR / f"{coins}_day.npy", mmap_mode="r")[:, :self._day[-1] + 1]; self.cols = np.flatnonzero(np.asarray(m).any(1))
        else: self.cols = np.array([names.index(c if c in names else c + "USDT") for c in coins])
        self.names = [names[c] for c in self.cols]; self.coins = [c[:-4] if c.endswith("USDT") else c.replace("USDT~", "~") for c in self.names]; self.N = len(self.cols); self._a = dict(_arr or {})

    # ---------------- data
    def raw(self, k):
        """array as stored, hour x coin"""
        return np.array(np.load(ARR / f"{k}.npy", mmap_mode="r")[self.cols, :self.T], np.float64).T.copy()

    def __getattr__(self, k):
        if k.startswith("_") or k in ("cols", "T", "N", "t"): raise AttributeError(k)
        a = self.__dict__["_a"]
        if k in a: return a[k]
        if k in PRICE: x = self.raw(k)
        elif k in SNAP: x = np.log(self.known(self.raw(SNAP[k])))
        elif k in ("oi", "oi_usd"): x = self.known(self.raw(k))
        elif k in ("big", "liquid"): x = np.asarray(np.load(ARR / f"{k}_day.npy", mmap_mode="r")[self.cols])[:, self._day].T & np.isfinite(self.close)
        elif k in ("m30", "m365", "age"): x = np.asarray(np.load(ARR / f"{k}_day.npy", mmap_mode="r")[self.cols], float)[:, self._day].T
        elif k == "lp": x = np.log(_ffill(self.close, 72))
        elif (ARR / f"x_{k}.npy").exists(): x = np.array(np.load(ARR / f"x_{k}.npy", mmap_mode="r")[self.cols, :self.T], np.float64).T.copy()      # outside sources, already placed at the hour they were known (scripts/outside.py)
        elif (ARR / f"m_{k}.npy").exists(): x = np.array(np.load(ARR / f"m_{k}.npy", mmap_mode="r")[:self.T], np.float64)                                   # market-wide series, one value an hour
        else: raise AttributeError(f"no field {k!r}")
        a[k] = x; return x

    @staticmethod
    def known(x, late=1, keep=6):
        """snapshots stamped on the hour: usable `late` hours after the stamp, for at most `keep` hours"""
        y = np.full_like(x, np.nan); y[late:] = x[:-late]; return _ffill(y, keep - late)

    @property
    def p(self):
        """what the account needs"""
        if "_p" not in self.__dict__:
            last = np.array(self.meta["last"])[self.cols]; f = np.where(np.nan_to_num(self.m30) >= LIQ_IN, FEE, FEE_THIN)
            self.__dict__["_p"] = SimpleNamespace(t=self.t, coins=self.coins, close=self.close, high=self.high, low=self.low, fill=self.fill, fund=np.nan_to_num(self.fund), fee=f, last=np.where(last >= self.T - 1, self.T + 9, last))
        return self.__dict__["_p"]

    def i(self, c): return self.coins.index(c)
    def row(self, s): return int(self.t.searchsorted(pd.Timestamp(s, tz="UTC") if pd.Timestamp(s).tzinfo is None else pd.Timestamp(s)))

    def cut(self, k):
        """the world as it was known at row k, built again from the stored files"""
        return World(which=self.which, _rows=k + 1, _cols=self.cols)

    def swap(self, **a):
        """the same world with some fields replaced"""
        return World(which=self.which, _rows=self.T, _cols=self.cols, _arr={**{k: v for k, v in self._a.items() if not isinstance(k, tuple)}, **a})

    def shifted(self, days, fields):
        """placebo: prices as they were, the crowd's data moved by `days` against them"""
        o = {}
        for k in fields: x = getattr(self, k); y = _circle(np.ascontiguousarray(x if x.ndim == 2 else x[:, None]), int(days * 24), 60 * 24); o[k] = y if x.ndim == 2 else y[:, 0]
        return self.swap(**o)

    # ---------------- tools, windows in days
    @staticmethod
    def _two(x): x = np.asarray(x, np.float64); return (np.ascontiguousarray(x[:, None]), True) if x.ndim == 1 else (np.ascontiguousarray(x), False)
    def _do(self, f, x, *a): x, one = self._two(x); o = f(x, *a); return o[:, 0] if one else o
    def mean(self, x, days, full=0.5): w = max(2, int(round(days * 24))); return self._do(_roll, x, w, max(2, int(w * full)), 0)
    def std(self, x, days, full=0.5): w = max(2, int(round(days * 24))); return self._do(_roll, x, w, max(2, int(w * full)), 1)
    def sum(self, x, days, full=0.5): w = max(1, int(round(days * 24))); return self._do(_roll, x, w, max(1, int(w * full)), 2)
    def z(self, x, days, full=0.5): return (np.asarray(x, float) - self.mean(x, days, full)) / self.std(x, days, full)
    def max(self, x, days): return self._do(_ext, x, max(1, int(round(days * 24))), 1.0)
    def min(self, x, days): return self._do(_ext, x, max(1, int(round(days * 24))), -1.0)
    def ema(self, x, half): return self._do(_ema, x, 1 - 0.5 ** (1 / max(half * 24, 1e-9)))
    def fill_gaps(self, x, hours): return self._do(_ffill, x, int(hours))
    def hold(self, x, enter, leave=0.0, days=0): return self._do(_hold, x, float(enter), float(leave), int(round(days * 24)))

    def lag(self, x, days):
        x = np.asarray(x, float); w = int(round(days * 24)); o = np.full_like(x, np.nan)
        if w == 0: return x.copy()
        if w < len(x): o[w:] = x[:-w]
        return o

    def chg(self, x, days): return np.asarray(x, float) - self.lag(x, days)
    def ret(self, days): return self.chg(self.lp, days)

    def vol(self, days=30):
        """yearly volatility from hourly moves"""
        k = ("vol", days)
        if k not in self._a: w = int(days * 24); r = self.chg(self.lp, 1 / 24); self._a[k] = np.sqrt(_roll(r * r, w, w // 3, 0) * 24 * 365)
        return self._a[k]

    @staticmethod
    def avg(*xs):
        """average of the values that exist"""
        q = np.array(np.broadcast_arrays(*[np.asarray(x, float) for x in xs])); m = np.isfinite(q).sum(0); return np.where(m > 0, np.nansum(q, 0) / np.maximum(m, 1), np.nan)

    def xs(self, x, on=None):
        """x minus the average of the listed coins at that hour"""
        y = np.where(self.big if on is None else on, np.asarray(x, float), np.nan); m = np.isfinite(y).sum(1, keepdims=True); return y - np.where(m > 0, np.nansum(y, 1, keepdims=True) / np.maximum(m, 1), np.nan)

    def across(self, x, on=None):
        """average of the listed coins at that hour, one value an hour"""
        y = np.where(self.big if on is None else on, np.asarray(x, float), np.nan); m = np.isfinite(y).sum(1); return np.where(m > 0, np.nansum(y, 1) / np.maximum(m, 1), np.nan)

    def rank(self, x, on=None):
        """place among the listed coins, -0.5 .. +0.5"""
        y = pd.DataFrame(np.where(self.big if on is None else on, np.asarray(x, float), np.nan)); r = y.rank(axis=1).to_numpy(); m = np.isfinite(r).sum(1, keepdims=True); return np.where(m >= 4, (r - 1) / np.maximum(m - 1, 1) - 0.5, np.nan)

    def trend(self, speeds=(5, 10, 20, 40, 80)):
        """plain trend, -1 .. +1: share of speeds at which the price stands above its own average"""
        k = ("trend", tuple(speeds))
        if k not in self._a: self._a[k] = self.avg(*[np.sign(self.lp - self.mean(self.lp, s, 0.9)) for s in speeds])
        return self._a[k]

    def by_risk(self, s, days=30, floor=0.3):
        """a signal turned into a position of equal risk per unit: s / volatility"""
        return np.asarray(s, float) / np.maximum(self.vol(days), floor)

    def beta(self, days=60):
        k = ("beta", days)
        if k not in self._a:
            r = self.ret(1.0); b = np.repeat(r[:, [self.i("BTC")]], self.N, 1); b = np.where(np.isfinite(r), b, np.nan); w = int(days * 24); m = lambda q: _roll(np.ascontiguousarray(q), w, w // 2, 0); self._a[k] = (m(r * b) - m(r) * m(b)) / np.maximum(m(b * b) - m(b) ** 2, 1e-12)
        return self._a[k]


def clean(d, W, on=None):
    """targets as the account gets them: only listed coins, no missing numbers"""
    W = np.asarray(W, float)
    if W.shape != (d.T, d.N): raise ValueError(f"targets have shape {W.shape}, expected {(d.T, d.N)}")
    if np.isinf(W).any(): raise ValueError("infinite targets")
    return np.where(d.big if on is None else on, np.nan_to_num(W), 0.0)
