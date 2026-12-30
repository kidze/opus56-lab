"""PROTOCOL section 6 for every family that has run: a b c d e, with the placebos where they exist."""
import lab.quiet, glob, json, sys
import numpy as np
from lab.config import RUNS
F = sys.argv[1:] or sorted(p.stem for p in RUNS.glob("*.json"))
print(f"{'family':18s} {'n':>3s} {'sharpe':>6s} {'fr 22':>6s} {'up':>5s} {'pieces':>6s} | {'placebo beaten':>14s} {'left t':>6s} | {'2x cost':>7s} {'4h kept':>7s} | {'Bybit':>6s} {'Gate':>6s} | {'yr':>6s} {'drop':>5s} {'calmar':>6s} {'cal 22':>6s} verdict")
for f in F:
    o = json.load(open(RUNS / f"{f}.json")); a = o["average"]; P = [np.load(p) for p in glob.glob(str(RUNS / "placebo" / f"{f}.*of[68].npy"))]; p = np.concatenate(P) if P else None
    pc = {k: v for k, v in a["pieces"].items() if k != "2026"}; up = sum(v > 0 for v in pc.values()); A = a["sharpe"] >= 0.7 and a["sharpe22"] >= 0.5 and o["share_up"] >= 0.8; B = up >= 4; beat = float((p[:, 1] < a["sharpe"]).mean()) if p is not None else np.nan; C1 = beat >= 0.95 if p is not None else None; C2 = o.get("left", {}).get("t", np.nan) >= 1.65
    D = o["double_cost"]["growth"] > 0 and o["late_4h"]["sharpe"] >= 0.7 * a["sharpe"]; others = [k for k in ("on_byb", "on_gate") if k in o]; E = all(o[k]["growth"] > 0 for k in others); v = "FAILS a" if not A else "FAILS b" if not B else "FAILS d" if not D else "FAILS e" if not E else "trend only (c)" if (C1 is False or not C2) else ("SURVIVES" if C1 else "passes, placebos open") + ("" if others else ", e not tested")
    g = lambda k: f"{o[k]['sharpe']:6.2f}" if k in o else "     -"
    print(f"{f:18s} {len(o['settings']):3d} {a['sharpe']:6.2f} {a['sharpe22']:6.2f} {o['share_up']*100:4.0f}% {up}/{len(pc)}    | {'' if p is None else f'{beat*100:5.1f}% of {len(p)}':>14s} {o.get('left', {}).get('t', np.nan):6.2f} | {o['double_cost']['sharpe']:7.2f} {o['late_4h']['sharpe']/a['sharpe']*100 if a['sharpe'] else 0:6.0f}% | {g('on_byb')} {g('on_gate')} | {a['growth']*100:+5.1f}% {a['drop']*100:4.1f}% {a['calmar']:6.2f} {a['calmar22']:6.2f} {v}")
    if p is not None and "-v" in sys.argv: print("     placebo sharpe: mean", round(p[:, 1].mean(), 2), "5/50/95/99%", np.quantile(p[:, 1], (.05, .5, .95, .99)).round(2), "best", round(p[:, 1].max(), 2), "| from 2022: beaten", round((p[:, 2] < a["sharpe22"]).mean() * 100, 1), "%")
