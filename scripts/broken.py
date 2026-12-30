"""How would we notice that the edge is gone? Days of the pick redrawn in 20-day blocks with the whole edge, half and none; how often each simple alarm goes off within two years, and when."""
import lab.quiet, sys
import numpy as np, pandas as pd
from numba import njit
from lab.config import *
s = float(sys.argv[1]) if len(sys.argv) > 1 else 1.25; r = pd.read_parquet(ARR.parent / f"book/days_{s:g}.parquet").r.to_numpy(); m = r.mean()


@njit(cache=True)
def paths(r, n, days, block, seed):
    np.random.seed(seed); o = np.empty((n, days))
    for i in range(n):
        for t in range(days):
            if t % block == 0: j = np.random.randint(0, len(r))
            o[i, t] = r[(j + t % block) % len(r)]
    return o


X = paths(r, 10000, 1096, 20, 3); print(f"size {s}: chance that the alarm goes off within 1 / 2 / 3 years")
for name, w, lim in (("180 days in a row made nothing", 180, 0.0), ("270 days made nothing", 270, 0.0), ("365 days made nothing", 365, 0.0), ("365 days made less than +10%", 365, np.log(1.10))):
    L = []
    for f in (1, .5, 1 / 3, 0):
        c = np.cumsum(np.log1p(X - (1 - f) * m), axis=1); c = np.c_[np.zeros(len(c)), c]; b = (c[:, w:] - c[:, :-w]) < lim; first = np.where(b.any(1), b.argmax(1) + w, 9999); L.append(" / ".join(f"{np.mean(first <= y)*100:3.0f}%" for y in (366, 731, 1096)))
    print(f"   {name:34s} whole edge {L[0]} | half {L[1]} | a third {L[2]} | none {L[3]}")
for f, n in ((1, "whole edge"), (.5, "half"), (0, "none")): c = np.log1p(X - (1 - f) * m); y = np.expm1(c[:, :365].sum(1)); print(f"   one year, {n}: middle {np.median(y)*100:+.0f}%, one in ten below {np.quantile(y,.1)*100:+.0f}%, one in ten above {np.quantile(y,.9)*100:+.0f}%, loses money {np.mean(y<0)*100:.0f}%")
