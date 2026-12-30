"""Numbers of one account curve. Calmar = growth a year / worst drop (worst price inside the bar)."""
import numpy as np, pandas as pd
from .config import PHASES, PIECES

YEAR = 365.25


def drop(nav, worst=None):
    """deepest fall from an earlier high; the opening value counts as a high"""
    nav = np.asarray(nav, float); low = nav if worst is None else np.minimum(nav, np.asarray(worst, float)); top = np.maximum.accumulate(nav); top = np.r_[top[0], top[:-1]]
    return float(max(0.0, (1 - low / np.maximum(top, 1e-300)).max()))


def daily(nav):
    d = nav[nav.index.hour == 0] if nav.index[1] - nav.index[0] <= pd.Timedelta("1h") else nav
    d = d[d.index.minute == 0]; return d.pct_change().dropna()


def sharpe(r): s = r.std(); return float(r.mean() / s * np.sqrt(365)) if s > 0 else 0.0
def sortino(r): s = np.sqrt((np.minimum(r, 0) ** 2).mean()); return float(r.mean() / s * np.sqrt(365)) if s > 0 else 0.0


def curve(nav, worst=None):
    y = (nav.index[-1] - nav.index[0]) / pd.Timedelta("1D") / YEAR; tot = float(nav.iloc[-1] / nav.iloc[0]); g = tot ** (1 / y) - 1 if tot > 0 else -1.0; dd = drop(nav, worst); r = daily(nav)
    under = nav.to_numpy() < np.maximum.accumulate(nav.to_numpy()) * (1 - 1e-9); e = np.flatnonzero(np.diff(np.r_[False, under, False].astype(int))); long = (e[1::2] - e[::2]).max() if len(e) else 0
    return {"growth": g, "total": tot - 1, "drop": dd, "calmar": g / dd if dd > 0 else np.nan, "sharpe": sharpe(r), "sortino": sortino(r), "vol": float(r.std() * np.sqrt(365)), "under_days": float(long * ((nav.index[1] - nav.index[0]) / pd.Timedelta("1D"))), "years": y}


def full(a):
    """everything about one account"""
    s = curve(a.nav, a.worst); d = a.trades; w = s["years"] * YEAR / 7; s["trades"] = len(d); s["orders_wk"] = a.fills / w; s["turn_yr"] = a.turnover / s["years"]
    if len(d): u, l = d.ret[d.ret > 0].sum(), -d.ret[d.ret < 0].sum(); s["win"] = float((d.ret > 0).mean()); s["pf"] = float(u / l) if l > 0 else np.nan; s["hold_days"] = float((d.t_out - d.t_in).mean() / pd.Timedelta("1D"))
    s["gross"], s["gross_max"], s["net"], s["over_1x"] = float(a.gross.mean()), float(a.gross.max()), float(a.net.mean()), float((a.gross > 1).mean())
    m = daily(a.nav); mo = (1 + m).groupby(m.index.tz_localize(None).to_period("M")).prod() - 1; s["months_up"] = float((mo > 0).mean()); s["worst_month"] = float(mo.min())
    return s


def split(nav, cuts):
    o = {}
    for k, a, b in cuts:
        x = nav[(nav.index >= pd.Timestamp(a, tz="UTC")) & (nav.index <= pd.Timestamp(b, tz="UTC"))]
        if len(x) > 24 * 20: o[k] = float(x.iloc[-1] / x.iloc[0] - 1) if x.iloc[0] > 0 else -1.0
    return o


def pieces(nav): return split(nav, PIECES + (("2026", "2025-12-28", "2026-12-28"),))
def phases(nav): return split(nav, PHASES)
def line(name, s, nav=None):
    x = f"{name:40s} yr {s['growth']*100:+6.1f}% dd {s['drop']*100:4.1f}% calmar {s['calmar']:5.2f} sh {s['sharpe']:5.2f} so {s['sortino']:5.2f}" + (f" ord/wk {s['orders_wk']:5.1f} gross {s['gross']:4.2f} pf {s.get('pf', np.nan):4.2f}" if "orders_wk" in s else "")
    return x + (" | " + " ".join(f"{k[-4:] if k[0]=='2' else k}:{v*100:+.0f}" for k, v in pieces(nav).items()) if nav is not None else "")
