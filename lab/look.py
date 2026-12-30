"""First looks at a crowd measure: does it say anything about the days that follow? Research years only. No account, no costs: a map, not a result."""
import numpy as np, pandas as pd


def forward(d, days, wait=1):
    """log move of the price from the fill (5 minutes after the hour) over the next `days`"""
    f = np.log(np.where(np.isfinite(d.fill), d.fill, d.close)); o = np.full_like(f, np.nan); w = int(days * 24); o[:-w] = f[w:] - f[:-w]; return o


def table(d, a, b, days=3, cuts=(-0.5, 0.5), on=None, by=("2020", "2021", "2022", "2023", "2024", "2025"), every=8):
    """average next move (in units of the coin's own volatility over that span, x100) by group of a (rows) and b (columns)"""
    on = d.big if on is None else on; f = forward(d, days) / (np.maximum(d.vol(30), 0.3) * np.sqrt(days / 365)); k = np.arange(0, d.T, every)
    A, B, F, O, Y = a[k], b[k], f[k], on[k], np.repeat(d.t.year.to_numpy()[k][:, None], d.N, 1); ok = O & np.isfinite(A) & np.isfinite(B) & np.isfinite(F) & (d.t[k] >= pd.Timestamp("2020-07-01", tz="UTC"))[:, None]
    q = pd.DataFrame({"a": np.digitize(A[ok], cuts), "b": np.digitize(B[ok], cuts), "f": F[ok] * 100, "y": Y[ok]}); return q


def strength(d, s, days=3, on=None, every=24):
    """rank correlation of a signal with the next move, each coin alone (pooled, both in own units) and across coins, by year"""
    on = d.big if on is None else on; f = forward(d, days) / (np.maximum(d.vol(30), 0.3) * np.sqrt(days / 365)); k = np.arange(0, d.T, every); o = {}
    S, F, O = np.where(on[k], s[k], np.nan), f[k], on[k]; y = d.t.year.to_numpy()[k]; own, cross = {}, {}
    for yr in list(range(2020, 2026)) + ["all"]:
        m = (y == yr) if yr != "all" else np.ones(len(k), bool); a, b = S[m].ravel(), F[m].ravel(); ok = np.isfinite(a) & np.isfinite(b)
        own[yr] = pd.Series(a[ok]).corr(pd.Series(b[ok]), method="spearman") if ok.sum() > 200 else np.nan
        x = pd.DataFrame(S[m]).rank(axis=1); z = pd.DataFrame(np.where(np.isfinite(S[m]), F[m], np.nan)).rank(axis=1); cross[yr] = x.corrwith(z, axis=1).mean()
    return own, cross
