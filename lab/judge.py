"""The marks of PROTOCOL.md section 6 for one family: all settings, their average as one account, and the attempts to explain it away."""
import json
import numpy as np, pandas as pd
from .config import *
from .engine import account
from .families import FAMILIES, name, sized
from .stats import curve, daily, full, line, phases, pieces, sharpe, split
from .world import World

VOL = 0.20                                                       # yearly volatility every family is set to while they are compared
Y22 = pd.Timestamp("2022-01-01", tz="UTC")


def run(d, W, k=1.0, **a): return account(d.p, W * k, R0, d.t[-1], **a)
def rets(a): return daily(a.nav)
def scale(d, W):
    """one constant: the book gets VOL a year over the research years"""
    a = run(d, W, 1.0, band=0.0, fee_mult=0.0, max_gross=99); k = VOL / max(rets(a).std() * np.sqrt(365), 1e-9); b = run(d, W, k, fee_mult=0.0, max_gross=99); return k * VOL / max(rets(b).std() * np.sqrt(365), 1e-9)


def targets(d, fam, settings=None, **over):
    f = FAMILIES[fam] if isinstance(fam, str) else fam; on = getattr(f, "ON", None); o = {}
    for s in (settings or f.GRID): o[name(s)] = sized(d, f.raw(d, **s, **over), None if on is None else on(d))
    return o


def average(T): return sum(T.values()) / len(T)


def nw(y, X, lags=10):
    """regression with a constant; t values that allow for days that lean on each other (Newey-West)"""
    X = np.column_stack([np.ones(len(y)), X]); XX = np.linalg.inv(X.T @ X); b = XX @ X.T @ y; e = y - X @ b; u = X * e[:, None]; S = u.T @ u
    for l in range(1, lags + 1): g = u[l:].T @ u[:-l]; S += (1 - l / (lags + 1)) * (g + g.T)
    se = np.sqrt(np.diag(XX @ S @ XX)); return b, b / se


def basket(d):
    """all listed big coins held long, equal risk"""
    return sized(d, np.ones((d.T, d.N)))


def bitcoin(d): w = np.zeros((d.T, d.N)); w[:, d.i("BTC")] = 1.0; return w


def explain(r, others):
    """what is left of the daily returns r after the others: yearly, t"""
    q = pd.concat([r, *others], axis=1).dropna(); y = q.iloc[:, 0].to_numpy(); X = q.iloc[:, 1:].to_numpy(); b, t = nw(y, X); return {"left_yr": float(b[0] * 365), "t": float(t[0]), "betas": [round(float(x), 2) for x in b[1:]], "r2": float(1 - (y - np.column_stack([np.ones(len(y)), X]) @ b).var() / y.var())}


def one(a): r = rets(a); s = full(a); s["sharpe22"] = sharpe(r[r.index >= Y22]); x = a.nav[a.nav.index >= Y22]; c = curve(x, a.worst[a.worst.index >= Y22]); s["calmar22"], s["growth22"], s["drop22"] = c["calmar"], c["growth"], c["drop"]; s["pieces"] = pieces(a.nav); s["phases"] = phases(a.nav); return s


def judge(fam, coins="big", fields=("byb", "gate"), d=None, verbose=True):
    d = World(coins) if d is None else d; T = targets(d, fam); A = average(T); k = scale(d, A); o = {"family": fam if isinstance(fam, str) else fam.__name__, "k": k, "settings": {}}; say = print if verbose else (lambda *x: None)
    for n, W in T.items(): a = run(d, W, scale(d, W)); o["settings"][n] = one(a); say(line(n, o["settings"][n], a.nav) + f" sh22 {o['settings'][n]['sharpe22']:5.2f}")
    a = run(d, A, k); r = rets(a); o["average"] = one(a); say(line("== AVERAGE OF ALL SETTINGS", o["average"], a.nav) + f" sh22 {o['average']['sharpe22']:5.2f} cal22 {o['average']['calmar22']:5.2f}")
    o["sides"] = {c: float(v) for c, v in a.coins.sum().items()}; S = {n: x["sharpe"] for n, x in o["settings"].items()}; o["share_up"] = float(np.mean([x["growth"] > 0 for x in o["settings"].values()])); o["mean_setting_sharpe"] = float(np.mean(list(S.values())))
    for n, kw in (("double_cost", {"fee_mult": 2.0}), ("late_1h", {"lag": 1}), ("late_4h", {"lag": 4}), ("late_24h", {"lag": 24})): o[n] = one(run(d, A, k, **kw)); say(line("   " + n, o[n]) + f" sh22 {o[n]['sharpe22']:5.2f}")
    if fam in FAMILIES and FAMILIES[fam].FIELDS:
        for f in fields:                                          # the same rule on another exchange's crowd, compared over the days that crowd exists
            B = average(targets(d, fam, field=f)); live = np.flatnonzero((np.isfinite(getattr(d, f)) & d.big).sum(1) >= 4); t0 = max(R0, d.t[live[0]] + pd.Timedelta(days=45)); b = account(d.p, B * scale_from(d, B, t0), t0, d.t[-1]); m = account(d.p, A * k, t0, d.t[-1]); rb, rm = rets(b), rets(m); o["on_" + f] = {"from": str(t0)[:10], "sharpe": sharpe(rb), "growth": curve(b.nav, b.worst)["growth"], "same_days_main": sharpe(rm), "corr": float(rb.corr(rm)), "pieces": pieces(b.nav)}
            say(f"   crowd of {f}: from {o['on_' + f]['from']} sharpe {o['on_' + f]['sharpe']:.2f} (main crowd, same days {o['on_' + f]['same_days_main']:.2f}), correlation {o['on_' + f]['corr']:.2f} | " + " ".join(f"{q[-4:]}:{v*100:+.0f}" for q, v in o['on_' + f]['pieces'].items()))
    if fam in FAMILIES and FAMILIES[fam].FIELDS:
        w = d.swap(); w.twin = True; B = average(targets(w, fam)); b = run(d, B, scale(d, B)); rb = rets(b); o["twin"] = one(b); say(line("   PRICE-ONLY TWIN", o["twin"], b.nav) + f" sh22 {o['twin']['sharpe22']:5.2f} corr {rb.corr(r):.2f}")
        ba, bt = rets(run(d, basket(d), scale(d, basket(d)), fee_mult=0)), rets(run(d, bitcoin(d), 0.4, fee_mult=0)); o["left"] = explain(r, [rb, bt, ba]); o["left22"] = explain(r[r.index >= Y22], [rb, bt, ba]); o["left_market"] = explain(r, [bt, ba])
        say(f"   left after twin, Bitcoin, basket: {o['left']['left_yr']*100:+.1f}% a year, t {o['left']['t']:.2f}, betas {o['left']['betas']}, r2 {o['left']['r2']:.2f} | from 2022 t {o['left22']['t']:.2f} | after the market only t {o['left_market']['t']:.2f}")
    RUNS.mkdir(exist_ok=True); np.save(RUNS / f"{o['family']}.nav.npy", a.nav.to_numpy()); r.to_frame("r").to_parquet(RUNS / f"{o['family']}.daily.parquet"); json.dump(o, open(RUNS / f"{o['family']}.json", "w"), default=float, indent=0); return o


def scale_from(d, W, t0):
    a = account(d.p, W, t0, d.t[-1], band=0.0, fee_mult=0.0, max_gross=99); return VOL / max(rets(a).std() * np.sqrt(365), 1e-9)


def placebo(fam, seeds, coins="big", d=None):
    """the family's average account with the crowd's data turned in time against the prices"""
    d = World(coins) if d is None else d; f = FAMILIES[fam]; k = scale(d, average(targets(d, fam))); o = []
    for s in seeds:
        g = np.random.default_rng(1000 + s); w = f.fake(d, g) if hasattr(f, "fake") else d.shifted(float(g.uniform(60, d.T / 24 - 60)), f.FIELDS); a = run(d, average(targets(w, fam)), k); r = rets(a); o.append((s, sharpe(r), sharpe(r[r.index >= Y22]), curve(a.nav)["growth"]))
    return np.array(o)
