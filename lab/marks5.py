"""The account seen every 5 minutes: between two hourly closes the contracts stand still, only prices move. worst = every long at its low and every short at its high of the same 5 minutes."""
import numpy as np, pandas as pd
from .config import *


def five(a, names, close, last_row=None):
    """a: account run with keep=True; names: coin lives in column order; close: hourly closes on the account's rows. -> 5-minute series nav, worst"""
    t = a.nav.index; n = len(t); Q = a.held; base = np.repeat(a.nav.to_numpy(), 12); up, lo = np.zeros(n * 12), np.zeros(n * 12); t0 = t[0].value // 10**6; miss = 0
    px = pd.DataFrame(close).ffill().to_numpy()
    for j in np.flatnonzero((Q != 0).any(0)):
        s = names[j].split("~")[0]; c = ["open_time", "high", "low", "close", "qv"]; q = pd.read_parquet(STORE / f"sealed/5m/{s}.parquet", columns=c, filters=[("open_time", ">=", t0), ("open_time", "<", t[-1].value // 10**6)]); f = RAW / f"binance/candles_fix/{s}.parquet"
        if f.exists():
            x = pd.read_parquet(f)
            if len(x): q = pd.concat([q, x[c]]).drop_duplicates("open_time").sort_values("open_time")
        q = q[q.qv > 0]; i = ((q.open_time.to_numpy() - t0) // 300_000); ok = (i >= 0) & (i < n * 12); i = i[ok]; H, L, C = [np.full(n * 12, np.nan) for _ in range(3)]; H[i], L[i], C[i] = q.high.to_numpy()[ok], q.low.to_numpy()[ok], q.close.to_numpy()[ok]
        ref = np.repeat(px[:, j], 12); con = np.repeat(Q[:, j], 12); C = pd.Series(C); C = np.where(np.isfinite(C), C, np.nan); k = np.arange(n * 12) % 12 == 0; C0 = np.where(k & ~np.isfinite(C), ref, C); C = pd.Series(C0).ffill().to_numpy(); e = np.where(con > 0, L, H); e = np.where(np.isfinite(e), e, C); g = con != 0; miss += int((g & ~np.isfinite(H)).sum())
        up += np.where(g, con * (C - ref), 0.0); lo += np.where(g, con * (e - ref), 0.0)
    ix = pd.date_range(t[0] + pd.Timedelta("5min"), periods=n * 12, freq="5min"); m = slice(0, (n - 1) * 12); return pd.Series(base + up, ix)[m], pd.Series(base + np.minimum(lo, up), ix)[m], miss


def drop5(nav, worst):
    x = np.r_[nav.iloc[0], nav.to_numpy()]; top = np.maximum.accumulate(x)[:-1]; d = 1 - worst.to_numpy() / top; i = int(np.argmax(d)); return float(d[i]), nav.index[i], nav.index[max(0, int(np.argmax(nav.to_numpy()[:i + 1])))]
