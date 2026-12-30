"""One picture: the pick at its size against holding Bitcoin, and its falls; the exam year is shaded.   python scripts/chart.py [research|full] <out.png>"""
import lab.quiet, sys
import numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt, matplotlib.dates as md
from matplotlib.ticker import FuncFormatter, FixedLocator, NullLocator
from lab.config import *
from lab.world import World
which, out = sys.argv[1], sys.argv[2]; H = ARR.parent / ("book_full" if which == "full" else "book"); q = pd.read_parquet(H / "PICK.nav.parquet"); n = q.nav; d = World(["BTCUSDT"], which); b = pd.Series(d.close[:, 0], d.t).reindex(n.index).ffill(); b = b / b.iloc[0]
INK, SOFT, GRID, BLUE, ORANGE = "#191919", "#666666", "#e6e6e6", "#257de0", "#f47230"; plt.rcParams.update({"font.family": "Segoe UI", "font.size": 11, "axes.edgecolor": GRID, "text.color": INK, "axes.labelcolor": SOFT, "xtick.color": SOFT, "ytick.color": SOFT})
f, (a, c) = plt.subplots(2, 1, figsize=(11, 7.2), dpi=150, sharex=True, gridspec_kw={"height_ratios": [2.6, 1], "hspace": 0.16}); f.patch.set_facecolor("#ffffff"); day = lambda s: s[s.index.hour == 0]; N, Bt = day(n), day(b)
for x in (a, c):
    x.grid(axis="y", color=GRID, lw=1); x.set_axisbelow(True); [x.spines[s].set_visible(False) for s in ("top", "right", "left")]; x.tick_params(length=0)
    if which == "full": x.axvspan(EXAM, T1, color="#f1f1f1", lw=0, zorder=0)
a.plot(Bt.index, Bt, color=ORANGE, lw=2, solid_joinstyle="round"); a.plot(N.index, N, color=BLUE, lw=2, solid_joinstyle="round"); a.set_yscale("log"); top = max(N.max(), Bt.max()); t = [x for x in (0.5, 1, 2, 5, 10, 20, 50) if x <= top * 1.3]; a.yaxis.set_major_locator(FixedLocator(t)); a.yaxis.set_minor_locator(NullLocator()); a.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}x")); a.set_ylim(0.6, top * 1.35)
end = N.index[-1] + pd.Timedelta("12D"); a.text(end, N.iloc[-1], f"The book\n{N.iloc[-1]:.1f}x", va="center", color=INK, fontweight="bold"); a.text(end, Bt.iloc[-1], f"Bitcoin held\n{Bt.iloc[-1]:.1f}x", va="center", color=INK)
if which == "full": a.text(EXAM + (T1 - EXAM) / 2, top * 1.18, "exam year", ha="center", va="top", color=SOFT)
v = pd.read_parquet(H / "PICK.five.parquet") if (H / "PICK.five.parquet").exists() else q          # falls on 5-minute marks, as in the tables
# the worst price of a bar against the high before it, its close against the high so far
top = v.nav.cummax().clip(lower=1.0); dd = -np.maximum(1 - v.worst / top.shift(1).fillna(1.0), 1 - v.nav / top).clip(lower=0) * 100; print("deepest fall in the picture", round(dd.min(), 1)); dd = dd.resample("1D").min(); c.fill_between(dd.index, dd, 0, color=BLUE, alpha=.18, lw=0); c.plot(dd.index, dd, color=BLUE, lw=1.2); c.axhline(-35, color=SOFT, lw=1.5, ls=(0, (6, 4))); c.text(end, -35, "stop 35%", va="center", color=SOFT); c.set_ylim(-40, 0); c.yaxis.set_major_locator(FixedLocator([0, -10, -20, -30])); c.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%")); c.set_title("Fall from the last high", loc="left", fontsize=11, color=SOFT, pad=6)
a.set_title("Fading small traders: 1 grew to (log scale, all costs in)", loc="left", fontsize=13, color=INK, pad=12); c.xaxis.set_major_locator(md.YearLocator()); c.xaxis.set_major_formatter(md.DateFormatter("%Y")); a.set_xlim(N.index[0], N.index[-1]); f.subplots_adjust(left=.06, right=.87, top=.93, bottom=.06); f.savefig(out); print("saved", out)
