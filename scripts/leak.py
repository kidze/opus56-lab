"""Is a source stamped earlier than it was true? A crowd reading moves WITH the price of the same hours. If its change lines up as well with the price move AFTER its `known` time as with the move before, the stamp is wrong.
Research years only. Columns: correlation (x100) of the change between two readings with the coin's move (a) between the two stamps, (b) in the same span ending at `known`, (c) the span that starts at the first full hour after `known`."""
import lab.quiet, sys
import numpy as np, pandas as pd
from lab.config import *
from lab.world import World

d = World(["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "BNB", "LINK", "AVAX", "LTC"]); lp = d.lp; row = lambda x: d.t.searchsorted(pd.DatetimeIndex(x))
lr = lambda a, b: np.log((a.where(a > 0) / b.where(b > 0)).astype(float)); lg = lambda c: np.log(c.where(c > 0).astype(float))
S = [("coinalyze/ls_ratio", lambda q: lg(q.long_short_account_ratio)), ("bybit/account_ratio", lambda q: lr(q.long_acct_share, q.short_acct_share)), ("bybit/account_ratio_inverse", lambda q: lr(q.long_acct_share, q.short_acct_share)),
     ("okx_gate/gate", lambda q: lg(q.ls_account_ratio)), ("okx_gate/okx_1d", lambda q: lg(q.ls_account_ratio)), ("okx_gate/okx_1d", lambda q: lg(q.top_ls_position_ratio)), ("venues/kraken_longshort", lambda q: lg(q.long_share)), ("venues/binance_busd", lambda q: lg(q.account_ls_ratio)), ("venues/binance_usdc", lambda q: lg(q.account_ls_ratio)),
     ("bybit/open_interest", lambda q: lg(q.open_interest)), ("coinalyze/liquidations", lambda q: lr(q.long_liq_coin + 1, q.short_liq_coin + 1).cumsum()), ("okx_gate/gate", lambda q: (np.log1p(q.long_liq_usd_new.fillna(0)) - np.log1p(q.short_liq_usd_new.fillna(0))).cumsum()),
     ("asia/upbit_day", lambda q: lg(q.close)), ("asia/bithumb_day", lambda q: lg(q.close)), ("asia/btcturk_day", lambda q: lg(q.close)), ("asia/binance_try_day", lambda q: lg(q.close)), ("asia/upbit_hour", lambda q: lg(q.close)), ("asia/coinone_day", lambda q: lg(q.close)), ("asia/korbit_day", lambda q: lg(q.close)), ("asia/bitbank_day", lambda q: lg(q.close)), ("asia/gmo_day", lambda q: lg(q.close)),
     ("usretail/coinbase_daily", lambda q: lg(q.close)), ("levtokens/binance", lambda q: lg(q.long_close) if "long_close" in q else None), ("levtokens/gate", lambda q: lg(q.long_close)), ("levtokens/bybit", lambda q: lg(q.long_close)), ("levtokens/kucoin", lambda q: lg(q.long_close)),
     ("oldcycle/bfx_pos", lambda q: lr(q.long, q.short)), ("venues/bitfinex_margin", lambda q: lr(q.margin_long_base, q.margin_short_base)), ("venues/binance_coinm", lambda q: lg(q.toptrader_account_ls_ratio))]
print(f"{'source':34s} {'step h':>6s} {'n':>7s} {'(a) stamps':>10s} {'(b) before':>10s} {'(c) after':>10s}")
for f, g in S:
    A = []
    for j, c in enumerate(d.coins):
        p = RAW / f / f"{c}.parquet"
        if not p.exists(): continue
        q = pd.read_parquet(p).sort_values("t"); x = g(q)
        if x is None: continue
        if len(q) < 100: continue
        x = np.asarray(x, float); step = np.median(np.diff(q.t.to_numpy()).astype("timedelta64[m]").astype(float)) / 60; s = max(1, int(round(step))); r1 = row(q.t); r0 = r1 - s; k = row(q.known); ok = (r0 >= 0) & (k + s < d.T) & (q.t >= R0).to_numpy(); L = lp[:, j]
        i = np.flatnonzero(ok)[1:]; i = i[(np.diff(q.t.to_numpy())[i - 1] == np.timedelta64(int(step * 60), "m"))]
        z = np.c_[x[i] - x[i - 1], L[r1[i]] - L[r0[i]], L[k[i]] - L[np.maximum(k[i] - s, 0)], L[k[i] + s] - L[k[i]]]; z = z[np.isfinite(z).all(1)]
        if len(z) > 100: A.append((len(z), step, *[pd.Series(z[:, 0]).corr(pd.Series(z[:, m]), method="spearman") * 100 for m in (1, 2, 3)]))
    if A: a = np.array(A); w = a[:, 0] / a[:, 0].sum(); print(f"{f:34s} {a[0,1]:6.1f} {int(a[:,0].sum()):7d} {(a[:,2]*w).sum():10.1f} {(a[:,3]*w).sum():10.1f} {(a[:,4]*w).sum():10.1f}" + ("   <-- LOOK" if abs((a[:, 4] * w).sum()) > 8 else ""))
    else: print(f"{f:34s} nothing to compare")
