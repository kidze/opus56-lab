"""PROTOCOL section 7. Days of the real account at each size (5-minute marks) redrawn in 20-day blocks, three years, closed for good at 35% under the highest mark; the edge = whole, two thirds, half, a third (the average day is lowered, the swings stay).
Inside a day the real 5-minute order of highs and lows counts (table `fall`: the deepest fall of that day for any height of the old top).   python scripts/size.py"""
import lab.quiet, json, glob
import numpy as np, pandas as pd
from numba import njit
from lab.config import *


@njit(cache=True)
def sim(r, hi, fall, c, n, days, block, stop, seed):
    np.random.seed(seed); T = len(r); end = np.ones(n); hit = np.zeros(n); dd = np.zeros(n)
    for i in range(n):
        v = 1.0; top = 1.0; k = 0; j = 0; m = 0.0
        for t in range(days):
            if k == 0: j = np.random.randint(0, T); k = block
            f = fall[j, min(int((top / v - 1) / 0.005 + 0.5), fall.shape[1] - 1)]; m = max(m, f)
            if f >= stop: v = max(top, v * (1 + max(hi[j], 0.0))) * (1 - stop) * 0.99 if v * (1 + hi[j]) > top else top * (1 - stop) * 0.99; hit[i] = 1; break
            top = max(top, v * (1 + hi[j])); v = v * (1 + r[j] - c); j = (j + 1) % T; k -= 1
        end[i] = v; dd[i] = m
    return end, hit, dd


O = []; F = {float(p.split("falls_")[1][:-4]): p for p in glob.glob(str(ARR.parent / "book/falls_*.npz"))}; N = 20000
print("typical growth a year over three years / chance of the 35% stop / typical worst drop"); print(f"{'size':>5s} {'vol':>4s} | " + " | ".join(f"{n:^22s}" for n in ("whole edge", "two thirds", "half", "a third", "none")))
for s in sorted(F):
    q = np.load(F[s]); r, hi, fall = q["r"], q["hi"], q["fall"].astype(np.float64); m = r.mean(); L = []
    for f in (1, 2 / 3, 0.5, 1 / 3, 0):
        c = (1 - f) * m; e, h, d = sim(r, hi, fall, c, N, 1096, 20, STOP, 7); g = np.median(e) ** (1 / 3) - 1; L.append((g, h.mean(), np.median(d))); O.append({"size": s, "edge": f, "growth": g, "stop": h.mean(), "drop": np.median(d), "p10": np.quantile(e, .1) ** (1 / 3) - 1, "p90": np.quantile(e, .9) ** (1 / 3) - 1, "loss3y": float((e < 1).mean())})
    print(f"{s:5g} {r.std()*np.sqrt(365)*100:3.0f}% | " + " | ".join(f"{g*100:+6.1f}% {h*100:5.1f}% {d*100:5.1f}%" for g, h, d in L))
O = pd.DataFrame(O); RES.mkdir(exist_ok=True); O.to_csv(RES / "size.csv", index=False); h = O[(np.isclose(O.edge, 0.5)) & (O.stop <= 0.25)]; b = h.loc[h.growth.idxmax()]; print("the size by the rule:", b["size"], "| next larger step:", sorted(F)[min(len(F) - 1, sorted(F).index(b["size"]) + 1)]); print("half edge, chance that three years end below the start:", O[np.isclose(O.edge, .5)].set_index("size").loss3y.round(3).to_dict())
