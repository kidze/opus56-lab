"""The book on 5-minute marks (research years)."""
import lab.quiet, json, time
import numpy as np, pandas as pd
from lab.config import *
from lab.engine import account
from lab.marks5 import drop5, five
from lab.stats import curve, drop
from lab.world import World
st = time.time(); d = World("liquid"); W = np.load(ARR.parent / "book/BOOK.npy").astype(np.float64); a = account(d.p, W, R0, EXAM, keep=True); i0 = d.row(R0); n, w, miss = five(a, d.names, d.close[i0:]); x, when, top = drop5(n, w); g = curve(a.nav)["growth"]; h = drop(a.nav, a.worst)
print("hourly strict drop", round(h * 100, 1), "% | hourly closes", round(drop(a.nav) * 100, 1), "% | 5-minute strict", round(x * 100, 1), "% (", top, "->", when, ") | 5-minute closes", round(drop5(n, n)[0] * 100, 1), "% | growth", round(g * 100, 1), "% calmar", round(g / x, 2)); y = n.index >= "2022"; x2, w2, t2 = drop5(n[y], w[y]); g2 = curve(a.nav[a.nav.index >= "2022"])["growth"]; print("from 2022: growth", round(g2 * 100, 1), "drop", round(x2 * 100, 1), "calmar", round(g2 / x2, 2), "(", t2, "->", w2, ")"); print("5-minute close at the full hours equals the hourly account:", float(np.abs(n.iloc[11::12].to_numpy() / a.nav.iloc[1:].to_numpy() - 1).max()), "(funding and trades of that hour are the difference) | missing candles", miss)
pd.DataFrame({"nav": n, "worst": w}).to_parquet(ARR.parent / "book/BOOK.five.parquet"); print(round(time.time() - st), "s")
for y in (.05, .10, .15): 
    dd = 1 - n.to_numpy() / np.maximum.accumulate(n.to_numpy()); print(f"time more than {y:.0%} under the high: {np.mean(dd > y):.0%}", end="  ")
