"""Where in time does a crowd reading belong? Correlation (x100) of its change over one step with the coin's hourly moves around the stamp."""
import lab.quiet
import numpy as np, pandas as pd
from lab.config import *
from lab.world import World
d = World(["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "BNB", "LINK", "AVAX", "LTC"]); r = d.chg(d.lp, 1 / 24)
def show(name, f, g, hours, since="2021-01-01", until="2025-12-20"):
    o = {}
    for j, c in enumerate(d.coins):
        p = RAW / f / f"{c}.parquet"
        if not p.exists(): continue
        q = pd.read_parquet(p).sort_values("t"); q = q[(q.t >= since) & (q.t < until)]
        if len(q) < 200: continue
        x = np.diff(np.asarray(g(q), float)); k = d.t.searchsorted(pd.DatetimeIndex(q.t))[1:]
        for h in hours: i = k + h; ok = (i > 0) & (i < d.T); o.setdefault(h, []).append(pd.Series(x[ok]).corr(pd.Series(r[i[ok], j]), method="spearman") * 100)
    print(name, {h: round(float(np.nanmean(v)), 1) for h, v in o.items()})
sh = lambda a, b: np.log(a / b)
show("bybit linear 1h", "bybit/account_ratio", lambda q: sh(q.long_acct_share, q.short_acct_share), range(-6, 4))
for y in range(2021, 2026): show(f"  {y}", "bybit/account_ratio", lambda q: sh(q.long_acct_share, q.short_acct_share), range(-4, 3), f"{y}-01-01", f"{y}-12-20")
show("bybit inverse 1h", "bybit/account_ratio_inverse", lambda q: sh(q.long_acct_share, q.short_acct_share), range(-6, 4))
show("gate 1h", "okx_gate/gate", lambda q: np.log(q.ls_account_ratio), range(-4, 4), "2023-10-01")
show("kraken 1h", "venues/kraken_longshort", lambda q: np.log(q.long_share), range(-4, 4), "2023-06-01")
show("okx daily", "okx_gate/okx_1d", lambda q: np.log(q.ls_account_ratio), range(-60, 30, 6), "2024-01-01")
show("okx ccy hourly", "okx_gate/okx_ccy_1h", lambda q: np.log(q.ls_account_ratio_all_contracts), range(-4, 4), "2020-01-01")
