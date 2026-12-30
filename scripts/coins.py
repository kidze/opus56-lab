"""data/coins.json: crypto perps that were ever on the liquid list (30-day median turnover of at least $100M), most days first. Used by the downloaders."""
import json, re
import numpy as np, pandas as pd
H = "C:/market-store/data/market/sealed/h1/"
m = json.load(open(H + "meta.json")); coins, n = m["coins"], m["n"]
qv = np.load(H + "qv.npy", mmap_mode="r"); D = n // 24
day = np.concatenate([np.nansum(np.asarray(qv[i * 24:min(D, i + 200) * 24], float).reshape(-1, 24, len(coins)), 1) for i in range(0, D, 200)])
t = pd.date_range(pd.Timestamp(m["start"]) + pd.Timedelta("1D"), periods=D, freq="1D")
med = pd.DataFrame(day, t, coins).replace(0, np.nan).rolling(30, min_periods=30).median().loc["2020-07-01":]
info = json.load(open("C:/market-store/data/market/raw/exchangeInfo_latest.json", encoding="utf-8"))
trad = {x["symbol"] for x in info["symbols"] if x["contractType"].startswith("TRADIFI") or x.get("underlyingType") not in ("COIN",)}
trad |= {"XAUUSDT", "XAGUSDT", "PAXGUSDT", "XAUTUSDT", "USDCUSDT", "BTCDOMUSDT", "DEFIUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT", "ALLUSDT"}
days = (med >= 100e6).sum().sort_values(ascending=False); days = days[(days > 0) & ~days.index.isin(trad)]
base = lambda c: re.sub(r"^(1000000|1000|1M)(?=[A-Z])", "", c[:-4])
out = [{"coin": base(c), "binance": c, "liquid_days": int(k), "first": str(med[c].dropna().index[0].date()), "last_liquid": str(med.index[med[c] >= 100e6][-1].date())} for c, k in days.items()]
json.dump(out, open("C:/opus56-lab/data/coins.json", "w", encoding="utf-8"), ensure_ascii=False, indent=0)
print(len(out)); print(" ".join(f"{x['coin']}:{x['liquid_days']}" for x in out[:130]))
