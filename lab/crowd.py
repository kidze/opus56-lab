"""The price-only twin of a crowd signal: what past prices alone would have said it is. The crowd measures of the strategy that was found are private and are not here."""
import numpy as np


def daily_rows(d): return np.flatnonzero(d.t.hour == 0)


# ------------------------------------------------ the price-only twin
SPANS = (1 / 6, 0.5, 1, 2, 4, 8, 16, 32, 64)


def price_features(d):
    k = ("price_features",)
    if k not in d._a:
        v = np.maximum(d.vol(30), 0.3); F = [np.clip(d.ret(s) / (v * np.sqrt(s / 365)), -4, 4) for s in SPANS] + [np.clip((d.lp - d.mean(d.lp, s, 0.5)) / (v * np.sqrt(s / 365)), -4, 4) for s in (5, 20, 60)] + [np.clip(d.max(d.lp, 30) - d.lp, 0, 1) * 3, np.clip(d.lp - d.min(d.lp, 30), 0, 1) * 3, np.log(v / 0.8)]
        d._a[k] = np.nan_to_num(np.stack([f.astype(np.float32) for f in F], 2))
    return d._a[k]


def twin(d, S, least=60, ridge=10.0):
    """S as past prices alone explain it: one regression for all big coins on midnight values, refitted at the start of every month on everything before it, stretched to the spread S had"""
    X = price_features(d); r = daily_rows(d); ok = d.big[r] & np.isfinite(S[r]); o = np.full(S.shape, np.nan); month = d.t.year.to_numpy() * 12 + d.t.month.to_numpy(); starts = np.flatnonzero(np.r_[True, np.diff(month) != 0]); K = X.shape[2] + 1
    XX, Xy, n, sy, syy = np.zeros((K, K)), np.zeros(K), 0, 0.0, 0.0; done = 0; A = [];
    for i, a in enumerate(starts):
        b = starts[i + 1] if i + 1 < len(starts) else d.T; e = np.searchsorted(r, a, side="right")                 # midnights up to and including row a
        if e > done:
            m = ok[done:e]; Z = np.c_[np.ones(m.sum()), X[r[done:e]][m]].astype(float); y = S[r[done:e]][m]; XX += Z.T @ Z; Xy += Z.T @ y; n += len(y); sy += y.sum(); syy += (y * y).sum(); done = e
        if n < least * 5: continue
        q = np.linalg.solve(XX + ridge * np.diag(np.r_[0, np.ones(K - 1)]), Xy); my = sy / n; vy = max(syy / n - my * my, 1e-9); mf = XX[0] @ q / n; vf = max(q @ XX @ q / n - mf * mf, 1e-9)
        o[a:b] = np.where(np.isfinite(S[a:b]), my + (X[a:b] @ q[1:] + q[0] - mf) * np.sqrt(vy / vf), np.nan)
    return o


