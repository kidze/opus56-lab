"""The nine rules of the blank helpers (ideas/blank_helpers.json), coded as written, with their own grids and their own price-only versions. All decide once a day at 01:00 UTC (they asked for 00:00 to 02:00) on days that are over.
Departures, all needed by the data: forced closures come in coins, multiplied by the price; open contracts are already in coins; `known` times are the ones of scripts/outside.py."""
import numpy as np, warnings
from numba import njit
from .families import FAMILIES, grid
from .world import _roll
warnings.filterwarnings("ignore", message="Mean of empty|All-NaN|invalid value|divide by zero|Degrees of freedom")


class Days:
    """daily tables [day x coin] at the midnights; `known(x)` = the newest value at 01:00"""
    def __init__(s, d):
        s.d = d; s.r = np.flatnonzero(d.t.hour == 0); s.r = s.r[s.r + 1 < d.T]; s.n = len(s.r); s.N = d.N; s.c = {}
    def get(s, k, f):
        if k not in s.c: s.c[k] = f()
        return s.c[k]
    @property
    def lp(s): return s.get("lp", lambda: s.d.lp[s.r])
    @property
    def list(s): return s.get("list", lambda: (s.d.liquid if s.d.wide else s.d.big)[s.r])
    def day_sum(s, x): c = np.cumsum(np.nan_to_num(x), 0)[s.r]; return np.diff(c, axis=0, prepend=np.zeros((1, s.N)))
    def total(s, f): return s.get(("total", f), lambda: s.day_sum(getattr(s.d, f)))
    def known(s, f): return s.get(("known", f), lambda: np.asarray(getattr(s.d, f), float)[s.r + 1])
    def hours(s, f, how):
        """mean or median of the 24 hourly values up to the midnight, at least 18 of them"""
        def g():
            x = np.asarray(getattr(s.d, f), float); o = np.full((s.n, s.N), np.nan); b = s.r[1:]; q = np.stack([x[b - i] for i in range(24)]); ok = np.isfinite(q).sum(0) >= 18; o[1:] = np.where(ok, np.nanmean(q, 0) if how == "mean" else np.nanmedian(q, 0), np.nan); return o
        return s.get((how, f), g)
    def lag(s, x, w): o = np.full_like(x, np.nan); o[w:] = x[:-w]; return o
    def chg(s, x, w): return x - s.lag(x, w)
    def sd(s, w=60, least=40): return s.get(("sd", w), lambda: _roll(s.chg(s.lp, 1), w, least, 1))
    def contracts(s): return s.get("Q", lambda: (s.hours("oi", "median"), s.hours("byb_oi", "median")))
    def built(s, w):
        """log change of the open contracts over w days, Binance's where known at both ends, else Bybit's"""
        a, b = [s.chg(np.log(np.where(q > 0, q, np.nan)), w) for q in s.contracts()]; return np.where(np.isfinite(a), a, b)


def mean(x, w, least=1): return _roll(np.ascontiguousarray(np.asarray(x, float)), w, least, 0)
def median(x, w, least):
    o = np.full_like(x, np.nan)
    for i in range(len(x)):
        q = x[max(0, i - w + 1):i + 1]; ok = np.isfinite(q).sum(0) >= least
        if ok.any(): o[i, ok] = np.nanmedian(q[:, ok], 0)
    return o
def pct(x, w, least):
    """share of the previous w days' values (today not counted) that lie below today's"""
    o = np.full_like(x, np.nan)
    for i in range(1, len(x)): q = x[max(0, i - w):i]; n = np.isfinite(q).sum(0); o[i] = np.where((n >= least) & np.isfinite(x[i]), (q < x[i]).sum(0) / np.maximum(n, 1), np.nan)
    return o
def ranks(x, on, half=True):
    """(place - 0.5) / n - 0.5 among the coins that have a value, ties share a place"""
    import pandas as pd
    y = pd.DataFrame(np.where(on, x, np.nan)).rank(axis=1).to_numpy(); n = np.isfinite(y).sum(1, keepdims=True); return (y - 0.5) / np.maximum(n, 1) - (0.5 if half else 0), n
def without(y, m):
    """what a straight line through m does not explain, day by day"""
    ok = np.isfinite(y) & np.isfinite(m); f = lambda q: np.where(ok, q, np.nan); a, b = np.nanmean(f(m), 1, keepdims=True), np.nanmean(f(y), 1, keepdims=True); k = np.nansum(f((m - a) * (y - b)), 1, keepdims=True) / np.maximum(np.nansum(f((m - a) ** 2), 1, keepdims=True), 1e-12); return f(y - b - k * (m - a))
@njit(cache=True)
def sticky(x, step, zero):
    """the position moves only when the target is `step` away, has the other sign, or is (nearly) zero"""
    T, N = x.shape; o = np.zeros((T, N))
    for j in range(N):
        p = 0.0
        for t in range(T):
            v = x[t, j]; v = 0.0 if v != v else v
            if abs(v - p) >= step or v * p < 0 or (abs(v) <= zero and p != 0): p = 0.0 if abs(v) <= zero else v
            o[t, j] = p
    return o


def out(D, W):
    """decided at 01:00, in force until the next 01:00"""
    d = D.d; k = np.searchsorted(D.r + 1, np.arange(d.T), side="right") - 1; return np.where((k >= 0)[:, None], np.nan_to_num(W)[np.maximum(k, 0)], 0.0)


def days(d):
    if ("days",) not in d._a: d._a[("days",)] = Days(d)
    return d._a[("days",)]


class Rule:
    OTHERS = ()
    @classmethod
    def raw(c, world_, field=None, **s): world_.wide = getattr(c, "COINS", "big") == "liquid"; D = days(world_); return out(D, np.where(D.list, np.nan_to_num(c.rule(D, getattr(world_, "twin", False), **s)), 0.0))
liquid = staticmethod(lambda d: d.liquid)


class paid_for_nothing(Rule):
    COINS = "liquid"; ON = liquid; GRID = grid(W=(7, 14, 28), g=(0.05, 0.10, 0.20), k=(0.05, 0.11, 0.22)); FIELDS = ("fund", "oi", "byb_oi")
    @staticmethod
    def rule(D, twin, W, g, k):
        r = D.chg(D.lp, W)
        if twin: s = np.where(r > 0, 1.0, -1.0)
        else: B, F = D.built(W), mean(D.total("fund"), W, W) * 365; s = np.where((B >= g) & (F >= 0.1095 + k) & (r <= 0), -1.0, np.where((B >= g) & (F <= 0.1095 - k) & (r >= 0), 1.0, 0.0))
        return mean(np.where(np.isfinite(r) & D.list, s, 0.0), 5)


class flush_rebound(Rule):
    GRID = grid(k=(3, 5, 8), d=(1.0, 1.5, 2.0), H=(3, 7, 14)); FIELDS = ("liq_l", "liq_s", "oi", "byb_oi")
    @staticmethod
    def rule(D, twin, k, d, H):
        z = D.chg(D.lp, 3) / (D.lag(D.sd(60, 30), 3) * np.sqrt(3)); go = z <= -d
        if not twin: p = np.exp(D.lp); L, S = D.known("liq_l") * p, D.known("liq_s") * p; M = D.get("liq_med", lambda: D.lag(median(L, 60, 30), 1)); C = D.built(3); go &= (M > 0) & (L >= k * M) & (L >= 2 * S) & ~(C > -0.05)
        go &= D.list; o = np.zeros(go.shape)
        for i in range(H): o[i:] = np.maximum(o[i:], go[:len(go) - i])
        return o


class big_against_small(Rule):
    COINS = "liquid"; ON = liquid; GRID = grid(W=(7, 14, 28), h=(0.25, 0.5, 1.0)); FIELDS = ("acc", "byb", "gate", "bin_pos", "oi")
    @staticmethod
    def rule(D, twin, W, h):
        rms = lambda x: np.sqrt(mean(x * x, 180, 60)); P = D.hours("bin_pos", "mean"); dP = D.chg(P, W); q = [D.chg(D.hours(f, "mean"), W) for f in ("acc", "byb", "gate")]; dA = np.nanmean(np.stack(q), 0); zP, zA = dP / rms(dP), dA / rms(dA); B = D.chg(np.log(np.where(D.contracts()[0] > 0, D.contracts()[0], np.nan)), W); ok = np.isfinite(zP) & np.isfinite(zA) & np.isfinite(B)
        if twin: m = D.chg(D.lp, W) / (D.sd() * np.sqrt(W)); s = np.where(ok & (m >= h), 1.0, np.where(ok & (m <= -h), -1.0, 0.0))
        else: s = np.where((B > 0) & (zP >= h) & (zA <= -h), 1.0, np.where((B > 0) & (zP <= -h) & (zA >= h), -1.0, 0.0))
        return mean(s, 5)


def crowd_out(D, u, H):
    """biggest retail surge short, biggest retreat long; mean of the last H targets; no short that pays more than 0.3% in 3 days"""
    p, n = ranks(u, D.list, False); t = np.where(n >= 10, -np.clip((p - 0.5) / 0.3, -1, 1), 0.0); q = mean(np.nan_to_num(t), H); q = np.where((q < 0) & (mean(D.total("fund"), 3) * 3 < -0.003), 0.0, q); return sticky(np.where(D.list, q, 0.0), 0.2, 0.0)


class tourist_volume(Rule):
    COINS = "liquid"; ON = liquid; GRID = grid(S=(3, 7, 14), H=(3, 7, 14)); FIELDS = ("try_v", "turk_v", "lt_binance_l", "lt_binance_s", "lt_gate_l", "lt_gate_s", "lt_bybit_l", "lt_bybit_s")
    @staticmethod
    def rule(D, twin, S, H):
        m, _ = ranks(D.chg(D.lp, S), D.list)
        if twin: return crowd_out(D, D.chg(D.lp, S), H)
        def surge(r): x = mean(r, S, int(np.ceil(2 * S / 3))) - D.lag(D.get(("base", id(r), S), lambda: median(r, 90, 60)), S); return np.clip(x, -2, 2)
        lg = lambda x: np.log(np.where(x > 0, x, np.nan)); day = D.total("qv"); W = D.get("W", lambda: D.day_sum(D.d.qv / D.d.close))
        R = D.get("tourist", lambda: [lg(D.known(f)) - lg(W) for f in ("try_v", "turk_v")] + [lg(np.nan_to_num(D.known(f"lt_{v}_l")) + np.nan_to_num(D.known(f"lt_{v}_s"))) - lg(day) for v in ("binance", "gate", "bybit")]); X = D.get(("surge", S), lambda: [surge(r) for r in R])
        F = [np.nanmean(np.stack(X[a:b]), 0) for a, b in ((0, 2), (2, 5))]; q = []
        for f in F: y, n = ranks(f, D.list); q.append(np.where(n >= 8, y, np.nan))
        return crowd_out(D, without(np.nanmean(np.stack(q), 0), m), H)


class fever_rotation(Rule):
    COINS = "liquid"; GRID = grid(L=(7, 14, 28), N=(240, 365, 540)); FIELDS = ("wiki_bitcoin", "wiki_cryptocurrency", "wiki_ethereum", "wiki_dogecoin", "wiki_binance", "wiki_coinbase", "wiki_blockchain", "wiki_robinhood_markets")
    @staticmethod
    def rule(D, twin, L, N):
        d = D.d; btc = d.i("BTC"); big = d.big[D.r]; alt = big.copy(); alt[:, btc] = False; ra = D.chg(D.lp, 1); G = np.nancumsum(np.nan_to_num(np.nanmean(np.where(alt, ra, np.nan), 1) - ra[:, btc])); p1 = lambda x: pct1(x, N)
        def pct1(x, N):
            o = np.full(len(x), np.nan)
            for i in range(len(x)):
                q = x[max(0, i - N + 1):i + 1]; q = q[np.isfinite(q)]
                if len(q) >= 180 and np.isfinite(x[i]): o[i] = (q <= x[i]).mean()
            return o
        if twin: g = np.full(len(G), np.nan); g[L:] = G[L:] - G[:-L]; F = p1(g)
        else:
            WV = sum(np.nan_to_num(getattr(d, f)[D.r + 1]) for f in fever_rotation.FIELDS); one = lambda x: np.log(mean(np.where(x > 0, x, np.nan)[:, None], L, int(np.ceil(2 * L / 3)))[:, 0]); F = p1(one(WV))
        raw = np.nan_to_num(np.clip((F - 0.5) / 0.3, -1, 1)); raw = np.where(raw < 0, 0.5 * raw, raw); raw = np.where((raw > 0) & (G > mean(G[:, None], 14)[:, 0]), 0.5 * raw, raw); s = sticky(mean(raw[:, None], 3), 0.15, 0.0)[:, 0]
        W = np.where(alt, -s[:, None] / np.maximum(alt.sum(1), 1)[:, None], 0.0); W[:, btc] = s; return np.where(big, W, 0.0)


class local_premium(Rule):
    COINS = "liquid"; ON = liquid; GRID = grid(S=(3, 7, 14), B=(30, 90), H=(5, 10)); FIELDS = ("try_p", "turk_p", "cb_p")
    @staticmethod
    def rule(D, twin, S, B, H):
        m, _ = ranks(D.chg(D.lp, S), D.list)
        if twin: return crowd_out(D, D.chg(D.lp, S), H)
        def prem(f, back):
            p = D.known(f); ref = D.d.lp[np.maximum(D.r - back, 0)]; g = np.log(np.where(p > 0, p, np.nan)) - ref; ok = np.isfinite(g) & np.isfinite(D.lp); k = np.round(np.nanmedian(np.where(ok, g, np.nan), 0) / np.log(10) * 0); g = np.where(ok, g, np.nan)
            u = np.array([np.log(1000.0) if c.startswith("1000") else 0.0 for c in D.d.coins]); g = g + u; h = g - np.nanmedian(g, 1, keepdims=True); h[np.isfinite(g).sum(1) < 8] = np.nan; return np.where(np.abs(h) > 0.20, np.nan, h)
        P = D.get("prem", lambda: {f: prem(f, 0) for f in local_premium.FIELDS}); e = {}
        for f, h in P.items(): e[f] = np.clip(mean(h, S, int(np.ceil(2 * S / 3))) - D.lag(D.get(("pm", f, B), lambda: median(h, B, int(np.ceil(2 * B / 3)))), S), -0.10, 0.10)
        q = []
        for x in (np.nanmean(np.stack([e["try_p"], e["turk_p"]]), 0), e["cb_p"]): y, n = ranks(x, D.list); q.append(np.where(n >= 8, y, np.nan))
        return crowd_out(D, without(q[0] - 0.5 * np.nan_to_num(q[1]), m), H)


def slow_trend(D, spans, sd=None):
    sd = D.sd() if sd is None else sd; t = np.stack([np.clip(D.chg(D.lp, L) / (sd * np.sqrt(L)), -1, 1) for L in spans]); return np.where(np.isfinite(t).sum(0) >= 2, np.nanmean(t, 0), np.nan)


class habit(Rule):
    GRID = grid(W=(20, 40, 60), s=(0.5, 1, 1.5)); FIELDS = ("acc", "byb")
    @staticmethod
    def reaction(D, W):
        """q for rises and falls: today's reaction of the crowd per unit of price move, as a place in the coin's own past year; -1 where the crowd chases"""
        d = D.d; lp = d.lp; r = D.r; idx = np.stack([r - 16, r - 8, r]); qs = {1: [], -1: []}; bs = {1: [], -1: []}
        for f in ("acc", "byb"):
            v = np.asarray(getattr(d, f), float); up, dn, vu, vd, nu, nd = [np.zeros((D.n, D.N)) for _ in range(6)]
            for i in idx:
                a = np.maximum(i, 0); b = np.maximum(i - 24, 0); x = np.where((i - 24 >= 0)[:, None], lp[a] - lp[b], np.nan); c = 3 * D.sd(); x = np.clip(x, -c, c); y = np.clip(np.where((i - 24 >= 0)[:, None], v[a] - v[b], np.nan), -1, 1); ok = np.isfinite(x) & np.isfinite(y); u, w = ok & (x > 0), ok & (x < 0)
                up += np.where(u, x * y, 0); vu += np.where(u, x * x, 0); nu += u; dn += np.where(w, x * y, 0); vd += np.where(w, x * x, 0); nd += w
            for k, a, b, n in ((1, up, vu, nu), (-1, dn, vd, nd)): S = lambda q: mean(q, W) * np.minimum(np.arange(1, D.n + 1), W)[:, None]; z = np.where(S(n) >= 12, -S(a) / np.maximum(S(b), 1e-12), np.nan); q = pct(z, 365, 90); bs[k].append(z); qs[k].append(np.where(np.isfinite(z) & ~np.isfinite(q), 0.5, q))
        return {k: np.where(np.nanmean(np.stack(bs[k]), 0) <= 0, -1.0, np.nanmean(np.stack(qs[k]), 0)) for k in (1, -1)}
    @staticmethod
    def rule(D, twin, W, s):
        T = slow_trend(D, [int(round(L * s)) for L in (20, 60, 120)])
        if twin: M = np.full(T.shape, 0.6)
        else: q = D.get(("reaction", W), lambda: habit.reaction(D, W)); M = np.clip((np.where(T > 0, q[1], q[-1]) - 0.10) / 0.50, 0, 1)
        return sticky(np.where(D.list, mean(np.nan_to_num(T * M), 3), 0.0), 0.2, 0.05)


@njit(cache=True)
def _brake(S, G, N, h, g0):
    n, m = S.shape; o = np.ones((n, m))
    for j in range(m):
        on, side, opp, miss = True, 0.0, 0, 0
        for t in range(n):
            if N[t, j] != N[t, j]:
                miss += 1
                if miss > 7: on = True
            else:
                miss = 0
                if on and G[t, j] >= g0 and N[t, j] >= h: on = False; side = S[t, j]; opp = 0
                elif not on:
                    opp = opp + 1 if S[t, j] == -side else 0
                    if N[t, j] <= 0.60 or opp >= 2: on = True
            o[t, j] = 1.0 if on else 0.0
    return o


class loud_exit(Rule):
    GRID = grid(h=(0.75, 0.82, 0.90), g0=(0.75, 1.0, 1.5)); FIELDS = ("n", "lt_binance_l", "lt_binance_s", "lt_gate_l", "lt_gate_s", "lt_bybit_l", "lt_bybit_s")
    @staticmethod
    def noise(D, twin):
        def g(X): X = np.where(X > 0, X, np.nan); return np.log(mean(X, 7, 5)) - D.lag(np.log(median(X, 180, 90)), 7)
        T = slow_trend(D, (20, 60, 120)); S = np.sign(T)
        if twin: hi, lo = [np.stack([x[np.maximum(D.r - i, 0)] for i in range(24)]) for x in (D.d.high, D.d.low)]; x = np.log(np.nanmax(hi, 0) / np.nanmin(lo, 0)); return T, S, pct(mean(x, 7, 5) - D.lag(median(x, 180, 90), 7), 365, 120)
        a = pct(g(D.total("n")), 365, 120)
        c = {s: pct(np.nanmean(np.stack([g(D.known(f"lt_{v}_{s}")) for v in ("binance", "gate", "bybit")]), 0), 365, 120) for s in "ls"}; q = np.stack([a, np.where(S > 0, c["l"], c["s"])]); return T, S, np.where(np.isfinite(q).sum(0) >= 2, np.nanmean(q, 0), np.nan)
    @staticmethod
    def rule(D, twin, h, g0):
        T, S, N = D.get(("noise", twin), lambda: loud_exit.noise(D, twin)); G = S * D.chg(D.lp, 30) / (D.sd() * np.sqrt(30)); o = _brake(np.nan_to_num(S), np.nan_to_num(G, nan=-9), N, h, g0); return sticky(np.where(D.list, mean(np.nan_to_num(T), 3) * o, 0.0), 0.2, 0.0)


class lottery(Rule):
    COINS = "liquid"; ON = liquid; GRID = grid(K=(20, 30, 60), m=(10, 20, 40)); FIELDS = ("n",)
    @staticmethod
    def rule(D, twin, K, m):
        d = D.d; on = D.list & (d.age[D.r] >= 60); on[:, d.i("BTC")] = False; on[:, d.i("ETH")] = False; p = np.exp(D.lp); r1 = D.chg(D.lp, 1)
        def marks():
            a = np.full((D.n, D.N), np.nan)
            for i in range(K, D.n): q = np.sort(np.where(np.isfinite(r1[i - K + 1:i + 1]), r1[i - K + 1:i + 1], -9), 0)[-5:]; a[i] = q.mean(0)
            usd, cnt = mean(D.total("qv"), K, K), mean(D.total("n"), K, K); size = np.log(np.where((usd > 0) & (cnt > 0), usd / np.maximum(cnt, 1e-9), np.nan)); b = -without(np.where(on, size, np.nan), np.log(np.where(usd > 0, usd, np.nan)))
            f = lambda x: (lambda y, n: (np.where(n > 1, (y * n) / np.maximum(n - 1, 1), np.nan), n))(*(lambda y, n: (y - 0.5 / np.maximum(n, 1), n))(*ranks(x, on, False))); (ra, _), (rb, _) = f(a), f(b); return ra, rb
        ra, rs = D.get(("marks", K), marks); Z = ra if twin else 0.5 * ra + 0.5 * rs; top = np.stack([d.high[np.maximum(D.r - i, 0)] for i in range(0, 1)])[0]; hh = D.get("hh", lambda: d.max(d.high, 60)[D.r]); ma = mean(p, m, m); spent = (p < ma) & (p <= 0.80 * hh); fu = mean(D.total("fund"), 7) * 7; mon = d.t[D.r].weekday.to_numpy() == 0
        W = np.zeros((D.n, D.N)); sh, lo = np.zeros(D.N, bool), np.zeros(D.N, bool); held = np.zeros(D.N)
        for i in range(D.n):
            ok = on[i] & np.isfinite(Z[i]); E = int(ok.sum()); changed = False
            if mon[i]:
                if E < 10: sh[:] = lo[:] = False
                else:
                    k = max(2, int(round(0.2 * E))); o = np.argsort(np.where(ok, -Z[i], 9), kind="stable"); place = np.empty(D.N, int); place[o] = np.arange(D.N); back = np.full(D.N, 10**6); back[o[:E]] = np.arange(E)[::-1]
                    s2 = ok & ((sh & (place < 2 * k)) | ((place < k) & spent[i] & (fu[i] >= -0.005))); l2 = ok & ((lo & (back < 2 * k)) | (back < k)); both = s2 & l2; sh, lo = s2 & ~both, l2 & ~both
                changed = True
            q = sh & ((p[i] > 1.05 * ma[i]) | (fu[i] < -0.01) | ~D.list[i]); l3 = lo & ~D.list[i]
            if q.any() or l3.any(): sh = sh & ~q; lo = lo & ~l3; changed = True
            nS, nL = sh.sum(), lo.sum(); w = np.where(sh, -1.0, 0.0)
            if nS == 0 or nL == 0: w[:] = 0.0
            elif nS > nL: w = w * nL / nS + np.where(lo, 1.0, 0.0)
            else: w = w + np.where(lo, nS / nL, 0.0)
            if changed: held = np.where((np.abs(w - held) >= 0.2) | (w == 0) | (w * held < 0), w, held)
            W[i] = held
        return W


FAMILIES.update({c.__name__: c for c in (paid_for_nothing, flush_rebound, big_against_small, tourist_volume, fever_rotation, local_premium, habit, loud_exit, lottery)})
