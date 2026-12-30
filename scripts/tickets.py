"""Net aggressive buying in big and in small tickets, hour by hour, from 5-minute candles: a candle is big (small) when its average ticket stands half a spread above (below) the coin's own middle of the last 30 days, known a day earlier.
-> data/arr/x_big_flow.npy, x_small_flow.npy (dollars, hour that ends at the row; known at the row like the candles themselves)      python scripts/tickets.py"""
import lab.quiet, json, sys, time
import numpy as np, pandas as pd
from lab.config import ARR, RAW, STORE, T0
st = time.time(); M = json.loads((ARR / "meta.json").read_text(encoding="utf-8")); n = M["n"]; t0 = T0.value // 10**6; big = np.load(ARR / "big_day.npy").any(1); B, S = [np.full((len(M["names"]), n), np.nan, np.float32) for _ in range(2)]
for j in np.flatnonzero(big):
    s = M["names"][j].split("~")[0]; c = ["open_time", "qv", "n", "tbqv"]; q = pd.read_parquet(STORE / f"sealed/5m/{s}.parquet", columns=c); f = RAW / f"binance/candles_fix/{s}.parquet"
    if f.exists():
        x = pd.read_parquet(f)
        if len(x): q = pd.concat([q, x[c]]).drop_duplicates("open_time").sort_values("open_time", ignore_index=True)
    a, b = M["first"][j], M["last"][j]; h = ((q.open_time - t0) // 3_600_000 + 1); q = q[(h >= a) & (h <= b) & (q.n > 0) & (q.qv > 0)]; h = ((q.open_time - t0) // 3_600_000 + 1).to_numpy()
    k = np.log(q.qv / q.n); r = k.rolling(288 * 30, min_periods=288 * 10); z = ((k - r.median().shift(288)) / r.std().shift(288)).to_numpy(); fl = (2 * q.tbqv - q.qv).to_numpy(); ok = np.isfinite(z); seen = np.bincount(h, ok, n)[:n] > 0
    B[j] = np.where(seen, np.bincount(h, np.where(ok & (z > 0.5), fl, 0), n)[:n], np.nan); S[j] = np.where(seen, np.bincount(h, np.where(ok & (z < -0.5), fl, 0), n)[:n], np.nan)
np.save(ARR / "x_big_flow.npy", B); np.save(ARR / "x_small_flow.npy", S); print(int(big.sum()), "coins", round(time.time() - st), "s")
