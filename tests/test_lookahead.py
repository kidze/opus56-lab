"""Fields and tools of the world on cut data. The coin lists are rebuilt here by a second, slower route from turnover alone; every field and tool is rebuilt on data cut at past moments."""
import numpy as np, pandas as pd, pytest
from lab.config import *
from lab.world import World, clean

T = pd.date_range(T0, T1, freq="1h"); MID = np.flatnonzero(T.hour == 0)


def lists_by_hand(day):
    """liquid and big lists on `day` from hourly turnover up to that midnight only, written as plain loops"""
    k = MID[day]; qv = np.nan_to_num(np.load(ARR / "qv.npy", mmap_mode="r")[:, :k + 1].astype(float)); cl = np.isfinite(np.load(ARR / "close.npy", mmap_mode="r")[:, :k + 1]); N = len(qv)
    first = np.array([np.flatnonzero(r)[0] if r.any() else 10**9 for r in cl]); final = np.array([np.flatnonzero(r)[-1] if r.any() else -1 for r in cl])
    usd = np.array([qv[:, (MID[i - 1] + 1 if i else 0):MID[i] + 1].sum(1) for i in range(day + 1)]); liq, big = np.zeros(N, bool), np.zeros(N, bool)
    for i in range(day + 1):
        h = MID[i]; age = (h - first) / 24
        # a coin is alive at a midnight if it traded in the day before; at past midnights that is seen from the hours up to then
        here = np.array([cl[c, max(0, h - 24):h + 1].any() for c in range(N)]); m30, m365 = np.full(N, np.nan), np.full(N, np.nan)
        for c in np.flatnonzero(here & (age > 0)):
            born = int(np.searchsorted(MID, first[c], side="right")) if first[c] not in MID else int(np.searchsorted(MID, first[c])) + 1
            x = usd[max(born, i - 29):i + 1, c]; m30[c] = np.median(x) if len(x) == 30 else np.nan
            y = usd[max(born, i - 364):i + 1, c]; m365[c] = np.median(y) if len(y) >= 60 else np.nan
        liq = here & (age >= 60) & np.isfinite(m30) & np.where(liq, m30 >= 50e6, m30 >= 100e6)
        ok = liq & (age >= (365 if T[h] >= pd.Timestamp("2021-07-01", tz="UTC") else 60)) & np.isfinite(m365); order = sorted(np.flatnonzero(ok), key=lambda c: -m365[c]); place = {c: r + 1 for r, c in enumerate(order)}
        big = np.array([c in place and place[c] <= (14 if big[c] else 10) for c in range(N)])
    return liq, big


@pytest.mark.parametrize("day", ["2021-02-03", "2021-09-15"])
def test_lists(day):
    i = int(np.searchsorted(T[MID], pd.Timestamp(day, tz="UTC"))); liq, big = lists_by_hand(i)
    assert (np.load(ARR / "liquid_day.npy")[:, i] == liq).all(); assert (np.load(ARR / "big_day.npy")[:, i] == big).all()


def everything(d):
    l = d.bin; tr = d.trend(); z = d.z(d.ema(l, 2), 45)
    o = {"close": d.close, "fund": d.fund, "big": d.big.astype(float), "liquid": d.liquid.astype(float), "m30": d.m30, "bin": l, "top": d.bin_pos, "oi": d.oi_usd, "z": z, "trend": tr, "hold": d.hold(z, 1.5, 0.5, 10), "ema": d.ema(l, 3), "vol": d.vol(30),
         "std": d.std(l, 30), "sum": d.sum(np.nan_to_num(d.fund), 3), "max": d.max(d.lp, 20), "min": d.min(d.lp, 20), "chg": d.chg(l, 3), "ret": d.ret(7), "xs": d.xs(z), "rank": d.rank(z), "beta": d.beta(60), "gaps": d.fill_gaps(l, 24)}
    o["w"] = clean(d, tr * d.by_risk(np.ones_like(tr))); return o


@pytest.mark.parametrize("when", ["2021-03-07 13:00", "2022-04-01 00:00", "2023-10-24 05:00", "2025-10-10 21:00"])
def test_cut(when):
    d = World("big"); k = d.row(when); a, b = everything(d), everything(d.cut(k))
    for n in a:
        x, y = a[n][k - 47:k + 1], b[n][-48:]; assert x.shape == y.shape, n
        assert np.allclose(x, y, rtol=1e-6, atol=1e-7, equal_nan=True), n                                  # running sums differ in the last digits only
        assert b[n].shape[0] == k + 1


def test_exam_is_locked():
    d = World("big"); assert d.t[-1] == EXAM


def test_snapshots_are_late():
    """a reading stamped H may not be seen before H + 1 hour"""
    d = World(["BTC"]); raw = d.raw("ls_all")[:, 0]; seen = np.exp(d.bin[:, 0]); k = np.flatnonzero(np.isfinite(raw[:-1]))[-5000:]
    assert np.allclose(seen[k + 1], raw[k], rtol=1e-9)
