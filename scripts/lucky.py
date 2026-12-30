"""Does the book live on a few days? Research years at size 1.25: without the best days, without the crash day, and how much a random other year start changes the picture."""
import lab.quiet
import numpy as np, pandas as pd
from lab.config import *
from lab.stats import sharpe
q = pd.read_parquet(ARR.parent / "book/days_1.25.parquet"); r = q.r; gr = lambda x, n=len(r): (np.prod(1 + x) ** (365 / n) - 1) * 100
print("all days", round(gr(r), 1), "% a year | without the best 5 / 10 / 20 days", [round(gr(r.sort_values()[:-k]), 1) for k in (5, 10, 20)], "| without the worst 5 / 10 / 20", [round(gr(r.sort_values()[k:]), 1) for k in (5, 10, 20)]); print("best days", {str(k)[:10]: round(v * 100, 1) for k, v in r.nlargest(8).items()}); print("worst days", {str(k)[:10]: round(v * 100, 1) for k, v in r.nsmallest(8).items()})
c = r.copy(); c[(c.index >= "2025-10-10") & (c.index < "2025-10-12")] = 0; print("crash of 2025-10-10/11 taken out:", round(gr(c), 1), "% a year, sharpe", round(sharpe(c), 2), "| those two days", r["2025-10-10":"2025-10-11"].round(3).tolist())
y = (1 + r).rolling(365).apply(np.prod, raw=True).dropna() - 1; print("any 365 days in a row: worst", round(y.min() * 100), "% (ending", str(y.idxmin())[:10], ") one in ten below", round(y.quantile(.1) * 100), "middle", round(y.median() * 100), "best", round(y.max() * 100)); h = (1 + r).rolling(182).apply(np.prod, raw=True).dropna() - 1; print("any half year: worst", round(h.min() * 100), "% ending", str(h.idxmin())[:10], "| made money", round((h > 0).mean() * 100), "%")
m = (1 + r).groupby(r.index.tz_localize(None).to_period("M")).prod() - 1; print("months up", int((m > 0).sum()), "of", len(m), "worst five", {str(k): round(v * 100, 1) for k, v in m.nsmallest(5).items()})
