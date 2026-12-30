"""At which hour was an outside crowd reading true? The daily or hourly series is compared with Binance's own hourly archive at every shift; the best shift tells what the stamp means."""
import lab.quiet, glob, os
import numpy as np, pandas as pd
from lab.config import RAW
from lab.world import World

d = World("big"); t = d.t
def ref(c):
    j = d.i(c) if c in d.coins else None
    return None if j is None else pd.Series(d.raw("ls_all")[:, j], t)
for c in ("BTC", "ETH", "SOL", "XRP", "DOGE", "ADA"):
    f = RAW / f"coinalyze/ls_ratio/{c}.parquet"
    if not f.exists(): print(c, "no coinalyze file"); continue
    x = pd.read_parquet(f); x = x.set_index("t").long_short_account_ratio; r = ref(c); o = []
    for h in (-24, -2, -1, 0, 1, 2, 12, 23, 24, 25, 48):
        y = r.reindex(x.index + pd.Timedelta(hours=h)); y.index = x.index; q = pd.concat([x, y], axis=1).dropna(); q = q[(q.index >= "2022-06-01") & (q.index < "2025-12-20")]; o.append((h, round(float((q.iloc[:, 0] / q.iloc[:, 1] - 1).abs().median() * 100), 3)))
    print(c, "median |difference| % by shift in hours:", o)
    y = r.reindex(x.index); q = pd.concat([x, y], axis=1).dropna(); q.columns = ["ca", "bin"]; q["diff"] = q.ca / q.bin - 1
    m = q["diff"].abs().groupby(q.index.tz_localize(None).to_period("M")).median() * 100; print("   by month 2021-12..2022-07:", m.loc["2021-12":"2022-07"].round(2).to_dict())
