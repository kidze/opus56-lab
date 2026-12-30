"""Step 1 of the panel: 5-minute candles + funding + positioning of one Binance perp -> one hourly file per LIFE of the name (a name that comes back after 5 days without trade is another coin).
    python scripts/hourly.py i/n        a share of the names
Row = a full hour's CLOSE. fill = price 5 minutes after it. fund = rates settled in the hour that ends there (a settlement at the close itself counts here: it is paid by who held before the trade)."""
import lab.quiet, json, sys, time
import numpy as np, pandas as pd
from lab.config import ARR, RAW, STORE, T0, T1

names = [x["binance"] for x in json.loads((ARR.parent / "coins.json").read_text(encoding="utf-8"))] + ["ANTUSDT"]
a, b = map(int, sys.argv[1].split("/")); names = names[a::b]
OUT = ARR.parent / "hourly"; OUT.mkdir(parents=True, exist_ok=True)
info = {x["symbol"]: x for x in json.loads((STORE / "raw/exchangeInfo_latest.json").read_text(encoding="utf-8"))["symbols"]}
MS5, H = 300_000, 3_600_000
t0, n = T0.value // 10**6, int((T1 - T0) / pd.Timedelta("1h")) + 1
MET = {"count_long_short_ratio": "ls_all", "count_toptrader_long_short_ratio": "ls_top_acc", "sum_toptrader_long_short_ratio": "ls_top_pos", "sum_open_interest": "oi", "sum_open_interest_value": "oi_usd"}
st = time.time()
for s in names:
    d = pd.read_parquet(STORE / "sealed/5m" / f"{s}.parquet", columns=["open_time", "high", "low", "close", "qv", "n", "tbqv"])
    f = RAW / "binance/candles_fix" / f"{s}.parquet"
    if f.exists():
        x = pd.read_parquet(f)
        if len(x): d = pd.concat([d, x[d.columns]]).drop_duplicates("open_time").sort_values("open_time", ignore_index=True)
    d = d[(d.qv > 0)]                                                                                   # candles without a trade (gaps, the flat tail after a delisting) are no prices
    ot = d.open_time.to_numpy(np.int64); cut = np.flatnonzero(np.diff(ot) > 5 * 86_400_000) + 1; lives = np.split(np.arange(len(ot)), cut)
    fu = pd.read_parquet(STORE / "sealed/funding" / f"{s}.parquet") if (STORE / "sealed/funding" / f"{s}.parquet").exists() else pd.DataFrame({"t": np.array([], np.int64), "rate": np.array([], float)})
    m = pd.read_parquet(STORE / "raw/metrics_h1" / f"{s}.parquet") if (STORE / "raw/metrics_h1" / f"{s}.parquet").exists() else pd.DataFrame(columns=["t", *MET])
    g = RAW / "binance/metrics_fix" / f"{s}.parquet"
    if g.exists():
        x = pd.read_parquet(g)
        if len(x): x = x.sort_values("modified"); m = pd.concat([m, x[["t", *MET]]]).drop_duplicates("t", keep="last").sort_values("t")
    for c in MET: m[c] = pd.to_numeric(m[c], errors="coerce")
    mt = pd.DatetimeIndex(m.t).as_unit("ms").asi8 if len(m) else np.array([], np.int64)
    trad = info.get(s, {}).get("contractType", "").startswith("TRADIFI"); born = info.get(s, {}).get("onboardDate", 0)
    for k, ix in enumerate(lives):
        q = d.iloc[ix]; o = q.open_time.to_numpy(np.int64)
        if len(q) < 288 * 30 or (trad and o[0] >= born - 2 * 86_400_000): continue                       # under 30 days of trading; a stock under an old coin's name
        h = (o - t0) // H + 1                                                                            # number of the hourly close that ends the candle's hour
        ok = (h >= 0) & (h < n); q, o, h = q[ok], o[ok], h[ok]
        if not len(q): continue
        e = {c: np.full(n, np.nan) for c in ("close", "high", "low", "fill", "qv", "tbqv", "n")}
        i0 = np.flatnonzero(np.r_[True, np.diff(h) > 0]); hh = h[i0]; i1 = np.r_[i0[1:], len(h)] - 1                    # first and last candle of every hour (candles are in time order)
        v = {c: q[c].to_numpy(float) for c in ("high", "low", "close", "qv", "tbqv", "n")}
        e["close"][hh] = v["close"][i1]; e["high"][hh] = np.maximum.reduceat(v["high"], i0); e["low"][hh] = np.minimum.reduceat(v["low"], i0)
        for c in ("qv", "tbqv", "n"): e[c][hh] = np.add.reduceat(v[c], i0)
        first = (o - t0) % H == 0; e["fill"][((o - t0) // H)[first]] = v["close"][first]                                # close of the candle that opens at the hour = price 5 minutes after it
        lo, hi = h.min(), h.max(); r = np.zeros(n); i = np.ceil((fu.t.to_numpy(float) - t0) / H).astype(np.int64); ok = (i >= lo) & (i <= hi); np.add.at(r, i[ok], fu.rate.to_numpy(float)[ok]); e["fund"] = np.where((np.arange(n) >= lo) & (np.arange(n) <= hi), r, np.nan)
        i = (mt - t0) // H; ok = ((mt - t0) % H == 0) & (i >= lo) & (i <= hi)
        for c, nm in MET.items():
            v = np.full(n, np.nan); x = m[c].to_numpy(float)[ok]; v[i[ok]] = np.where(x > 0, x, np.nan); e[nm] = v
        x = pd.DataFrame({c: v[lo:hi + 1] for c, v in e.items()}); x.insert(0, "row", np.arange(lo, hi + 1)); p = OUT / f"{s if k == len(lives) - 1 and not trad else f'{s}~{k}'}.parquet"; x.to_parquet(p.with_suffix(".tmp"), compression="zstd", index=False); p.with_suffix(".tmp").replace(p)
print(sys.argv[1], len(names), "names", round(time.time() - st), "s")
