"""The book at one size: real account (cap 3x, band grows with the size), 5-minute marks -> per day: result, highest and lowest mark against the day's opening.   python scripts/size_series.py <size> [research|full]"""
import lab.quiet, sys
import numpy as np, pandas as pd
from lab.config import *
from lab.engine import account
from lab.marks5 import drop5, five
from lab.stats import curve, sharpe
from lab.judge import rets
from lab.world import World
s = float(sys.argv[1]); d = World("liquid"); W = np.load(ARR.parent / "book/BOOK.npy").astype(np.float64); a = account(d.p, W, R0, EXAM, size=s, keep=True); n, w, _ = five(a, d.names, d.close[d.row(R0):]); x, when, top = drop5(n, w); c = curve(a.nav); y = n.index >= "2022"; x2 = drop5(n[y], w[y])[0]; g2 = curve(a.nav[a.nav.index >= "2022"])["growth"]
day = (n.index - pd.Timedelta("1min")).floor("D"); e = n.groupby(day).last(); o = e.shift(1).fillna(1.0); q = pd.DataFrame({"r": e / o - 1, "hi": n.groupby(day).max() / o - 1, "lo": w.groupby(day).min() / o - 1}); (ARR.parent / "book").mkdir(exist_ok=True); q.to_parquet(ARR.parent / f"book/days_{s:g}.parquet")
# exact fall inside each day for any height x of the old top over the day's opening: max over time of 1 - worst / max(x, running high of the day so far)
X = np.arange(1.0, 1.6001, 0.005); N5, W5 = (n / o.reindex(day).to_numpy()).to_numpy(), (w / o.reindex(day).to_numpy()).to_numpy(); b = np.flatnonzero(np.r_[True, day[1:] != day[:-1]]); b = np.r_[b, len(N5)]; T = np.zeros((len(b) - 1, len(X)), np.float32)
for i in range(len(b) - 1): h = np.maximum(np.r_[1.0, np.maximum.accumulate(N5[b[i]:b[i + 1]])[:-1]], 1.0); l = W5[b[i]:b[i + 1]]; T[i] = np.array([(1 - l / np.maximum(h, x)).max() for x in X])
np.savez(ARR.parent / f"book/falls_{s:g}.npz", r=q.r.to_numpy(), hi=q.hi.to_numpy(), fall=np.maximum(T, 0), x=X)
print(f"size {s:4g}: growth {c['growth']*100:6.1f}% drop {x*100:4.1f}% calmar {c['growth']/x:4.2f} sharpe {sharpe(rets(a)):4.2f} | from 2022 {g2*100:6.1f}% drop {x2*100:4.1f}% calmar {g2/x2:4.2f} | volatility {rets(a).std()*np.sqrt(365)*100:3.0f}% gross mean {a.gross.mean():.2f} max {a.gross.max():.2f} | worst day {q.r.min()*100:.1f}%", flush=True)
