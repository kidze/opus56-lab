"""python scripts/run_family.py <family> main | placebo i/n [how many, 200]"""
import lab.quiet, sys, time
import numpy as np
from lab.config import RUNS
from lab import judge, blank
fam, what = sys.argv[1:3]; t = time.time()
C = getattr(judge.FAMILIES[fam], "COINS", "big"); F = getattr(judge.FAMILIES[fam], "OTHERS", ("byb", "gate") if C == "big" else ())
if what == "main": print("=" * 20, fam); judge.judge(fam, C, F)
else: i, n = map(int, sys.argv[3].split("/")); m = int(sys.argv[4]) if len(sys.argv) > 4 else 200; p = judge.placebo(fam, range(i, m, n), C); (RUNS / "placebo").mkdir(parents=True, exist_ok=True); np.save(RUNS / "placebo" / f"{fam}.{i}of{n}.npy", p); print(fam, "placebos", len(p), "sharpe mean", round(p[:, 1].mean(), 2), "95%", round(np.quantile(p[:, 1], 0.95), 2))
print(round(time.time() - t), "s")
