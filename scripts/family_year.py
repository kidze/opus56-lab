"""Every family that was tried, at its research constant, over the year being examined (and before, for the check).   python scripts/family_year.py <rehearse|open> <family> [family ...]"""
import lab.quiet, json, sys
import numpy as np, pandas as pd
from lab import blank, judge
from lab.config import *
from lab.engine import account
from lab.families import FAMILIES
from lab.judge import rets
from lab.stats import curve, sharpe
from lab.world import World
real = sys.argv[1] == "open"; A, B = (EXAM, T1) if real else (pd.Timestamp("2024-12-28", tz="UTC"), EXAM); (RUNS / "year").mkdir(exist_ok=True); last = None
for f in sys.argv[2:]:
    c = getattr(FAMILIES[f], "COINS", "big")
    if last is None or last[0] != c: last = (c, World(c, "full" if real else "research"))
    d = last[1]; k = json.load(open(RUNS / f"{f}.json"))["k"]; W = judge.average(judge.targets(d, f)); a = account(d.p, W * k, A, B); r = rets(a); s = curve(a.nav, a.worst); r.to_frame("r").to_parquet(RUNS / f"year/{f}.{sys.argv[1]}.parquet"); print(f"{f:18s} {s['total']*100:+6.1f}% drop {s['drop']*100:4.1f}% calmar {s['calmar']:5.2f} sharpe {s['sharpe']:5.2f}", flush=True)
