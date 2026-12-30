"""One account on hourly (or any) bars. Money rules, proved by hand and against a slow second version in tests/test_engine.py:
1. Row k = a bar's close. First the account is marked (cash + contracts x close), then funding settled in the bar that ends there is paid on the contracts held over it
   (contracts x close x rate; longs pay a positive rate), then the targets decided at that close are traded.
2. W[k, c] = target as a share of the account at that close (+ long, - short). NaN = leave the coin's contracts alone. New contracts = target x account / close.
   They are bought or sold at fill[k, c] (the price 5 minutes later; the close itself where no fill price is given or known), and marked at the close.
3. Fee = fee[k, c] x traded contracts x fill price, on every fill.
4. A change smaller than `band` (share of the account) is left alone; going flat always trades. If the sum of |targets| is above max_gross all are cut alike.
5. No price, no trade: the coin keeps its contracts at its last price. When its life ends (last[c] <= k) the position is closed at the last price, with the fee.
6. Account at or below zero = dead. Optional stop: at the first close at or under (1 - stop) x the highest earlier close everything is closed at that close's fill and stays closed.
7. worst[k] = the account if every long stood at its low and every short at its high of the bar at the same moment: the real account can never have been lower."""
import numpy as np, pandas as pd
from dataclasses import dataclass
from numba import njit


@njit(cache=True)
def _run(close, high, low, fill, fund, W, fee, last, lag, band, max_gross, stop, keep):
    n, m = close.shape; hist = np.zeros((n, m) if keep else (0, 0), np.float64)
    nav, worst, gross, net = np.ones(n), np.ones(n), np.zeros(n), np.zeros(n)
    q, px = np.zeros(m), np.full(m, np.nan)
    pl = np.zeros((m, 2)); fu = np.zeros((m, 2)); fe = np.zeros((m, 2))                    # price, funding, fees per coin and side (0 long, 1 short), in units of the first account value
    tr = np.zeros((1024, 6)); nt = 0                                                       # finished trades: coin, first bar, last bar, side, result / account at entry, largest size
    k_in, v_in, t_pl, t_max = np.zeros(m, np.int64), np.ones(m), np.zeros(m), np.zeros(m)
    cash, peak, turn, fills, halted, dead = 1.0, 1.0, 0.0, 0, -1, False
    for k in range(n):
        v, w, g, s = cash, cash, 0.0, 0.0
        for c in range(m):
            if q[c] == 0.0: continue
            p = close[k, c]; side = 0 if q[c] > 0 else 1
            if p == p:
                x = q[c] * (p - px[c]); pl[c, side] += x; t_pl[c] += x; px[c] = p
                e = low[k, c] if side == 0 else high[k, c]
                if e != e: e = p
            else:
                p = px[c]; e = p
            v += q[c] * p; w += q[c] * e; g += abs(q[c] * p); s += q[c] * p
        for c in range(m):
            r = fund[k, c]
            if q[c] != 0.0 and r == r and r != 0.0:
                x = q[c] * px[c] * r; side = 0 if q[c] > 0 else 1
                cash -= x; v -= x; w -= x; fu[c, side] -= x; t_pl[c] -= x
        if v <= 0.0 or w <= 0.0:
            nav[k:] = 0.0; worst[k:] = 0.0; dead = True; break
        worst[k] = min(w, v); gross[k] = g / v; net[k] = s / v
        stopping = stop > 0.0 and halted < 0 and v <= peak * (1.0 - stop)
        if stopping: halted = k
        src = k - lag
        gw = 0.0
        if halted < 0 and src >= 0:
            for c in range(m):
                x = W[src, c]
                gw += abs(x) if x == x else abs(q[c] * px[c]) / v if q[c] != 0.0 else 0.0
        cut = max_gross / gw if gw > max_gross else 1.0
        for c in range(m):
            p = close[k, c]; end = last[c] <= k
            if q[c] == 0.0 and end: continue
            if end or stopping: x = 0.0
            elif halted >= 0 or src < 0: continue
            else:
                x = W[src, c]
                if x != x: continue
                x *= cut
            if p != p:
                if not end: continue
                p = px[c]
            if x == 0.0 and q[c] == 0.0: continue
            old = q[c]; new = x * v / p; dq = new - old
            if dq == 0.0 or (x != 0.0 and old * new > 0.0 and abs(dq) * p < band * v) or (old == 0.0 and abs(dq) * p < band * v): continue
            f = fill[k, c]
            if f != f or end: f = p
            cost = fee[k, c] * abs(dq) * f; slip = dq * (p - f)                                 # contracts are marked at the close p
            cash -= dq * f + cost; turn += abs(dq) * p / v; fills += 1
            closing = min(abs(dq), abs(old)) if old * dq < 0.0 else 0.0; share = closing / abs(dq)
            if old != 0.0 and share > 0.0:
                a = 0 if old > 0 else 1; pl[c, a] += slip * share; fe[c, a] -= cost * share
            if share < 1.0:
                a = 0 if dq > 0 else 1; pl[c, a] += slip * (1 - share); fe[c, a] -= cost * (1 - share)
            if old != 0.0 and old * new <= 0.0:
                t_pl[c] += (slip - cost) * share
                if nt == len(tr): tr = np.concatenate((tr, np.zeros_like(tr)))
                tr[nt, 0] = c; tr[nt, 1] = k_in[c]; tr[nt, 2] = k; tr[nt, 3] = 1.0 if old > 0 else -1.0; tr[nt, 4] = t_pl[c] / v_in[c]; tr[nt, 5] = t_max[c]; nt += 1
                if new != 0.0: k_in[c] = k; v_in[c] = v; t_pl[c] = (slip - cost) * (1 - share); t_max[c] = abs(new) * p / v
            elif old == 0.0: k_in[c] = k; v_in[c] = v; t_pl[c] = slip - cost; t_max[c] = abs(new) * p / v
            else: t_pl[c] += slip - cost; t_max[c] = max(t_max[c], abs(new) * p / v)
            q[c] = new; px[c] = p
        a = cash
        for c in range(m):
            if q[c] != 0.0: a += q[c] * px[c]
        nav[k] = a; worst[k] = min(worst[k], a)
        if keep: hist[k] = q
        if v > peak: peak = v
    return nav, worst, gross, net, pl, fu, fe, tr[:nt], turn, fills, halted, dead, q, hist


@dataclass
class Account:
    nav: pd.Series; worst: pd.Series; gross: pd.Series; net: pd.Series
    coins: pd.DataFrame        # per coin: price, funding, fees, for longs and shorts
    trades: pd.DataFrame
    turnover: float; fills: int; halted: object; dead: bool; q: np.ndarray; held: np.ndarray = None          # held: contracts after the trades of every row, on request


def account(p, W, start=None, end=None, size=1.0, fee_mult=1.0, lag=0, band=0.01, max_gross=3.0, stop=0.0, funding=True, keep=False):
    """p: anything with t, coins, close, high, low, fill, fund, fee, last (arrays time x coin). W: targets on the same rows. start, end: closes at which the account opens and ends.
    size multiplies the targets AND the band, so a bigger size is the same book made bigger (until max_gross binds)."""
    a = 0 if start is None else int(p.t.searchsorted(pd.Timestamp(start))); b = len(p.t) if end is None else int(p.t.searchsorted(pd.Timestamp(end), side="right"))
    if W.shape != p.close.shape: raise ValueError(f"targets {W.shape}, prices {p.close.shape}")
    c = lambda x, ty=np.float64: np.ascontiguousarray(np.asarray(x[a:b], ty))
    fu = c(p.fund) if funding else np.zeros((b - a, W.shape[1]))
    fu = fu.copy(); fu[0] = 0.0
    r = _run(c(p.close), c(p.high), c(p.low), c(p.fill), fu, c(W) * size, c(p.fee) * fee_mult, np.asarray(p.last, np.int64) - a, int(lag), float(band * size), float(max_gross), float(stop), bool(keep))
    t = p.t[a:b]; nav, worst, gross, net, pl, f, fe, tr, turn, fills, halted, dead, q, hist = r
    k = pd.DataFrame({"price_long": pl[:, 0], "price_short": pl[:, 1], "fund_long": f[:, 0], "fund_short": f[:, 1], "fee_long": fe[:, 0], "fee_short": fe[:, 1]}, p.coins); k["total"] = k.sum(axis=1)
    d = pd.DataFrame(tr, columns=["coin", "i", "o", "side", "ret", "size"])
    if len(d): d["t_in"], d["t_out"], d["coin"] = t[d.i.astype(int)], t[d.o.astype(int)], [p.coins[int(x)] for x in d.coin]
    return Account(pd.Series(nav, t), pd.Series(worst, t), pd.Series(gross, t), pd.Series(net, t), k, d, float(turn), int(fills), None if halted < 0 else t[halted], bool(dead), q, hist if keep else None)
