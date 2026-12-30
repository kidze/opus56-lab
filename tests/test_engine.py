"""Money by hand, then the fast engine against a slow, separately written one."""
import numpy as np, pandas as pd, pytest
from types import SimpleNamespace as NS
from lab.engine import account


def world(close, high=None, low=None, fill=None, fund=None, fee=0.001, last=None):
    close = np.asarray(close, float); n, m = close.shape
    return NS(t=pd.date_range("2024-01-01", periods=n, freq="1h", tz="UTC"), coins=[f"C{i}" for i in range(m)], close=close, high=close if high is None else np.asarray(high, float), low=close if low is None else np.asarray(low, float),
              fill=np.full((n, m), np.nan) if fill is None else np.asarray(fill, float), fund=np.zeros((n, m)) if fund is None else np.asarray(fund, float), fee=np.full((n, m), fee), last=np.full(m, n + 5) if last is None else np.asarray(last))


def test_long_win_by_hand():
    a = account(world([[100.], [110.], [120.]]), np.array([[0.5], [np.nan], [0.]]))
    # 0.5 of the account = 0.005 contracts at 100, fee 0.0005; at 120 worth 0.6; closing fee 0.0006
    assert a.nav.iloc[0] == pytest.approx(1 - 0.0005); assert a.nav.iloc[1] == pytest.approx(1 - 0.0005 + 0.05); assert a.nav.iloc[2] == pytest.approx(1 + 0.1 - 0.0005 - 0.0006)
    assert len(a.trades) == 1 and a.trades.ret[0] == pytest.approx(0.1 - 0.0011)


def test_short_loss_with_funding_and_late_fill_by_hand():
    # short 1.0 of the account at close 100, filled at 99: 0.01 contracts sold for 0.99; funding +0.1% at the next close (110) is RECEIVED by the short: 0.01*110*0.001
    p = world([[100.], [110.], [110.]], fill=[[99.], [np.nan], [112.]], fund=[[0.5], [0.001], [0.]]); a = account(p, np.array([[-1.], [np.nan], [0.]]))
    f0, f1 = 0.001 * 0.99, 0.001 * 0.01 * 112
    assert a.nav.iloc[0] == pytest.approx(1 + 0.99 - f0 - 1.0); assert a.nav.iloc[1] == pytest.approx(1 + 0.99 - f0 - 1.1 + 0.0011); assert a.nav.iloc[2] == pytest.approx(1 + 0.99 - f0 - 1.12 + 0.0011 - f1)
    assert a.coins.price_short.iloc[0] == pytest.approx(0.99 - 1.12) and a.coins.fund_short.iloc[0] == pytest.approx(0.0011) and a.coins.price_long.iloc[0] == 0


def test_open_position_is_marked_and_worst_uses_the_bar():
    a = account(world([[100.], [100.]], high=[[100.], [130.]], low=[[100.], [80.]]), np.array([[-0.5], [np.nan]])); assert a.nav.iloc[1] == pytest.approx(1 - 0.0005); assert a.worst.iloc[1] == pytest.approx(1 - 0.0005 - 0.15)


def test_band_cap_and_leave_alone():
    p = world([[100.]] * 4); a = account(p, np.array([[0.5], [0.505], [0.52], [0.]]), band=0.01); assert a.fills == 3
    p = world([[100., 100.]] * 2); a = account(p, np.array([[3., -3.], [np.nan, np.nan]]), max_gross=3.0); assert a.gross.iloc[1] == pytest.approx(3.0, rel=0.01)


def test_death_of_a_coin_and_of_the_account():
    p = world([[100.], [50.], [np.nan], [np.nan]], last=[1]); a = account(p, np.array([[0.5], [0.5], [0.5], [0.5]])); assert a.q[0] == 0 and a.nav.iloc[3] == pytest.approx(1 - 0.0005 - 0.25 - 0.00025)
    p = world([[100.], [250.], [100.]]); a = account(p, np.array([[-1.], [-1.], [-1.]])); assert a.dead and a.nav.iloc[2] == 0


def test_stop():
    p = world([[100.], [60.], [30.]]); a = account(p, np.array([[1.], [np.nan], [np.nan]]), stop=0.35); assert a.halted == p.t[1] and a.nav.iloc[2] == a.nav.iloc[1]


def slow(p, W, band, cap, lag=0):
    """the same rules written as plain bookkeeping with a ledger of cash flows"""
    n, m = p.close.shape; pos = [0.0] * m; mark = [None] * m; ledger = [1.0]; out = []
    for k in range(n):
        for c in range(m):
            if p.close[k, c] == p.close[k, c]: mark[c] = p.close[k, c]
        pay = sum(-pos[c] * mark[c] * p.fund[k, c] for c in range(m) if pos[c] and p.fund[k, c] == p.fund[k, c]) if k else 0.0
        ledger.append(pay); equity = sum(ledger) + sum(pos[c] * mark[c] for c in range(m) if pos[c])
        if k - lag >= 0:
            tg = [W[k - lag, c] for c in range(m)]; g = sum(abs(x) if x == x else abs(pos[c] * (mark[c] or 0)) / equity for c, x in enumerate(tg)); f = min(1.0, cap / g) if g else 1.0
            for c in range(m):
                over = p.last[c] <= k
                if over: want = 0.0
                elif tg[c] != tg[c] or p.close[k, c] != p.close[k, c]: continue
                else: want = tg[c] * f
                if mark[c] is None: continue
                new = want * equity / mark[c]; d = new - pos[c]
                if d == 0: continue
                if want != 0 and pos[c] * new >= 0 and abs(d) * mark[c] < band * equity: continue
                px = p.fill[k, c] if p.fill[k, c] == p.fill[k, c] and not over else mark[c]
                ledger.append(-d * px); ledger.append(-abs(d) * px * p.fee[k, c]); pos[c] = new
        out.append(sum(ledger) + sum(pos[c] * mark[c] for c in range(m) if pos[c]))
    return np.array(out)


@pytest.mark.parametrize("seed", range(12))
def test_against_the_slow_one(seed):
    g = np.random.default_rng(seed); n, m = 400, 5; c = 100 * np.exp(np.cumsum(g.normal(0, 0.01, (n, m)), 0)); hole = g.random((n, m)) < 0.03; hole[0] = False; last = np.array([n + 5, n + 5, 250, n + 5, 100]); 
    for j in range(m): hole[last[j] + 1:, j] = True; hole[min(last[j], n - 1), j] = False
    c = np.where(hole, np.nan, c); W = np.where(g.random((n, m)) < 0.3, g.normal(0, 0.4, (n, m)), np.nan); W[g.random((n, m)) < 0.05] = 0.0
    p = world(c, fill=c * np.exp(g.normal(0, 0.002, (n, m))), fund=np.where(g.random((n, m)) < 0.1, g.normal(0, 0.001, (n, m)), 0), last=last); lag = seed % 3
    a = account(p, W, band=0.02, max_gross=1.5, lag=lag); b = slow(p, W, 0.02, 1.5, lag); assert np.abs(a.nav.to_numpy() - b).max() < 1e-9
    assert a.nav.iloc[-1] - 1 == pytest.approx(a.coins.total.sum(), abs=1e-9)                       # the parts add up to the whole
