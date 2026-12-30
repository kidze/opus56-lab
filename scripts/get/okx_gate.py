"""Lane okx_gate: free public history of retail-crowd numbers from Gate and OKX (no keys).

Usage (from anywhere):
  python -X utf8 -I okx_gate.py gate   [--minutes N] [--update] [--top N]
  python -X utf8 -I okx_gate.py okx    [--minutes N] [--update] [--top N]
  python -X utf8 -I okx_gate.py tidy   (no network: re-apply the clean-up to all files)

Resumable: a finished parquet is skipped. --update re-fetches and MERGES with the file
on disk (rows already on disk win), which matters because OKX only keeps a rolling window
(1H about 60 days, 4H about 240 days): re-run often to keep the old rows.

t     = END of the period the row covers (both sources stamp the START; checked against
        candle volume). Snapshot fields hold the LAST sample inside the period.
known = t + LAG.
snapshot_age_h (OKX only) = hours before t at which the snapshot fields were really taken.
"""
import argparse, json, os, threading, time
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "raw" / "okx_gate"
UA = "opus56-lab-research/1.0"
LAG = pd.Timedelta(minutes=15)
GATE = "https://api.gateio.ws/api/v4/futures/usdt/contract_stats"
OKX = "https://www.okx.com/api/v5/"
SKIP = {"LUNA"}  # coins.json LUNA is the 2022 coin; today's LUNA contracts are another asset
GATE_SKIP = {"NEIRO"}  # Gate NEIRO_USDT is a different token from Binance NEIROUSDT (price x3.55)
DEADLINE = [1e18]
LOCK = threading.Lock()


class Stop(Exception):
    pass


class Limiter:
    def __init__(self, gap):
        self.gap, self.next, self.lock = gap, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(max(0.0, at - now))


def note(source, msg):
    with LOCK:
        print(f"{time.strftime('%H:%M:%S')} {source}: {msg}", flush=True)
        with open(OUT / f"_log_{source}.txt", "a", encoding="utf8") as f:
            f.write(msg + "\n")


def fetch(sess, lim, url, params):
    """GET with politeness rules; returns (status, json)."""
    for attempt in range(6):
        if time.time() > DEADLINE[0]:
            raise Stop("time limit")
        lim.wait()
        try:
            r = sess.get(url, params=params, timeout=30)
        except requests.RequestException:
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code == 403:
            DEADLINE[0] = 0
            raise Stop(f"403 from {url}: giving up on this host")
        if r.status_code == 429:
            time.sleep(float(r.headers.get("Retry-After", 5)) + attempt * 3)
            continue
        if r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        try:
            j = r.json()
        except ValueError:
            time.sleep(3)
            continue
        if isinstance(j, dict) and j.get("code") == "50011":
            time.sleep(2 + attempt)
            continue
        return r.status_code, j
    raise RuntimeError(f"no answer after retries: {url} {params}")


# OKX serves older rows with a different convention from recent ones (found 2026-12-28 by testing
# against price, candle volume and finer rows). Value: (last t of the old kind, hours it is stale).
#   okx_1d / okx_4h     : snapshot fields were taken at the START of the bar; flows are right.
#   okx_ccy_1d / ccy_1h : the source stamp was the END of the period, so the whole row is stale.
# t is left at stamp + period (late, never early). Whether these edges move is UNKNOWN.
OLD_ROWS = {"okx_1d": ("2026-08-14 00:00", 24.0), "okx_4h": ("2026-08-14 08:00", 4.0),
            "okx_ccy_1d": ("2026-12-08 16:00", 24.0), "okx_ccy_1h": ("2026-12-10 01:00", 1.0)}


def clean(series, out):
    """Idempotent fix-ups on a frame with columns t, known, values."""
    out["known"] = out["t"] + LAG
    if series == "gate":
        # *_new liquidation columns are exact copies of the others
        out = out.drop(columns=["long_liq_usd_new", "short_liq_usd_new"], errors="ignore")
        nz = out.index[out["last_funding_rate"].fillna(0) != 0]
        first = nz[0] if len(nz) else len(out)  # zeros before the field was recorded = missing
        out.loc[out.index < first, "last_funding_rate"] = float("nan")
    if series == "okx_1d" and "taker_buy_contracts" in out:
        none = (out["taker_buy_contracts"] == 0) & (out["taker_sell_contracts"] == 0)
        out.loc[none, ["taker_buy_contracts", "taker_sell_contracts"]] = float("nan")
    if series.startswith("okx"):
        vals = [c for c in out.columns if c not in ("t", "known", "snapshot_age_h")]
        out = out.dropna(subset=vals, how="all").reset_index(drop=True)
        edge, age = OLD_ROWS.get(series, (None, 0.0))
        out["snapshot_age_h"] = (0.0 if edge is None else
                                 (out["t"] <= pd.Timestamp(edge, tz="UTC")).astype("float64") * age)
    return out


def write(path, out):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    out.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def save(path, df, period, update):
    """df indexed by source stamp (UTC, START of period) with float columns."""
    now = pd.Timestamp.now("UTC")
    df = df[df.index + period <= now - LAG]
    if df.empty:
        return 0
    t = (df.index + period).as_unit("ms")
    out = df.astype("float64").reset_index(drop=True)
    out.insert(0, "known", t + LAG)
    out.insert(0, "t", t)
    out = clean(path.parent.name, out)
    if update and path.exists():
        # FIRST PRINT WINS: OKX re-serves old rows differently, so keep what we saw first
        old = pd.read_parquet(path)
        both = old.set_index("t").join(out.set_index("t"), how="inner", suffixes=("", "_new"))
        changed = {c: int(((both[c] - both[c + "_new"]).abs() > 1e-6 * both[c].abs()).sum())
                   for c in out.columns if c + "_new" in both and c != "known"}
        changed = {k: v for k, v in changed.items() if v}
        if changed:
            note("revisions", f"{path.parent.name}/{path.stem} source changed {changed} of {len(both)}")
        out = pd.concat([old, out], ignore_index=True)
    out = out.drop_duplicates("t", keep="first").sort_values("t").reset_index(drop=True)
    write(path, clean(path.parent.name, out))
    return len(out)


def coins(top):
    d = json.loads((ROOT / "data" / "coins.json").read_text(encoding="utf8"))
    return [c for c in d if c["coin"] not in SKIP][: top or None]


# ---------------------------------------------------------------- Gate

GATE_COLS = {
    "lsr_account": "ls_account_ratio", "long_users": "long_users", "short_users": "short_users",
    "lsr_taker": "ls_taker_ratio", "long_taker_size": "taker_buy_contracts",
    "short_taker_size": "taker_sell_contracts", "top_lsr_account": "top_ls_account_ratio",
    "top_long_account": "top_long_accounts", "top_short_account": "top_short_accounts",
    "top_lsr_size": "top_ls_size_ratio", "top_long_size": "top_long_contracts",
    "top_short_size": "top_short_contracts", "long_liq_size": "long_liq_contracts",
    "short_liq_size": "short_liq_contracts", "long_liq_amount": "long_liq_coin",
    "short_liq_amount": "short_liq_coin", "long_liq_usd": "long_liq_usd",
    "short_liq_usd": "short_liq_usd", "long_liq_usd_new": "long_liq_usd_new",
    "short_liq_usd_new": "short_liq_usd_new", "open_interest": "oi_contracts",
    "open_interest_usd": "oi_usd", "mark_price": "mark_price",
    "last_funding_rate": "last_funding_rate",
}


def gate_coin(sess, lim, coin, update):
    name = coin + "_USDT"

    def page(to):
        p = dict(contract=name, interval="1h", limit=2000)
        if to:
            p["to"] = int(to)
        return fetch(sess, lim, GATE, p)

    st, j = page(None)
    if not isinstance(j, list):
        return f"not available ({st} {str(j)[:100]})"
    if not j:  # ended contract: walk back in 60-day steps until rows appear
        now = time.time()
        for k in range(1, 21):
            st, j = page(now - k * 60 * 86400)
            if not isinstance(j, list):
                return f"not available ({st} {str(j)[:100]})"
            if j:
                st, j2 = page(min(now, j[-1]["time"] + 75 * 86400))
                j = (j2 or []) + j if isinstance(j2, list) else j
                break
        if not j:
            return "listed name but no rows since 2023-10"
    rows = {r["time"]: r for r in j}
    while True:
        oldest = min(rows)
        st, j = page(oldest - 1)
        if not isinstance(j, list) or not j:
            break
        new = [r for r in j if r["time"] < oldest]
        if not new:
            break
        rows.update({r["time"]: r for r in new})
    df = pd.DataFrame([rows[k] for k in sorted(rows)])
    df.index = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.reindex(columns=list(GATE_COLS)).rename(columns=GATE_COLS)
    df = df.apply(pd.to_numeric, errors="coerce")
    n = save(OUT / "gate" / f"{coin}.parquet", df, pd.Timedelta(hours=1), update)
    return f"ok {n}"


def run_gate(args):
    sess = requests.Session()
    sess.headers["User-Agent"] = UA
    lim = Limiter(0.12)  # Gate: 200 requests / 10 s per endpoint; we use < half
    todo = [c["coin"] for c in coins(args.top) if c["coin"] not in GATE_SKIP]
    idx = [0]

    def worker():
        s = requests.Session()
        s.headers["User-Agent"] = UA
        while True:
            with LOCK:
                if idx[0] >= len(todo):
                    return
                coin = todo[idx[0]]
                idx[0] += 1
            if not args.update and (OUT / "gate" / f"{coin}.parquet").exists():
                continue
            try:
                note("gate", f"{coin} {gate_coin(s, lim, coin, args.update)}")
            except Stop as e:
                note("gate", f"stopped at {coin}: {e}")
                return
            except Exception as e:
                note("gate", f"{coin} FAILED {type(e).__name__} {e}")

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    note("gate", "done")


# ---------------------------------------------------------------- OKX

# name -> (path, key parameter, extra parameters, columns after the time stamp)
CONTRACT_EP = {
    "ls": ("rubik/stat/contracts/long-short-account-ratio-contract", ["ls_account_ratio"]),
    "topacc": ("rubik/stat/contracts/long-short-account-ratio-contract-top-trader", ["top_ls_account_ratio"]),
    "toppos": ("rubik/stat/contracts/long-short-position-ratio-contract-top-trader", ["top_ls_position_ratio"]),
    "oi": ("rubik/stat/contracts/open-interest-history", ["oi_contracts", "oi_coin", "oi_usd"]),
    "taker": ("rubik/stat/taker-volume-contract", ["taker_sell_contracts", "taker_buy_contracts"]),
}
CCY_EP = {
    "lsccy": ("rubik/stat/contracts/long-short-account-ratio", {}, ["ls_account_ratio_all_contracts"]),
    "loan": ("rubik/stat/margin/loan-ratio", {}, ["margin_loan_ratio"]),
    "spot": ("rubik/stat/taker-volume", {"instType": "SPOT"}, ["spot_taker_sell_coin", "spot_taker_buy_coin"]),
    "con": ("rubik/stat/taker-volume", {"instType": "CONTRACTS"}, ["contract_taker_sell_usd", "contract_taker_buy_usd"]),
    "oivol": ("rubik/stat/contracts/open-interest-volume", {}, ["contract_oi_usd", "contract_volume_usd"]),
}
PERIODS = {"1Dutc": ("1d", pd.Timedelta(days=1)), "4H": ("4h", pd.Timedelta(hours=4)),
           "1H": ("1h", pd.Timedelta(hours=1)), "1D": ("1d", pd.Timedelta(days=1))}


def okx_pages(sess, lim, path, params, cols):
    """All rows of one rubik endpoint, paging back with end=. Returns (frame or None, error)."""
    rows, end = {}, None
    while True:
        p = dict(params)
        if end:
            p["end"] = end
        st, j = fetch(sess, lim, OKX + path, p)
        if j.get("code") != "0":
            if rows:  # 'Illegal time range' style answer past the window
                break
            return None, f"{j.get('code')} {j.get('msg')}"
        data = j.get("data") or []
        new = [r for r in data if int(r[0]) not in rows]
        for r in new:
            rows[int(r[0])] = r[1:]
        if not new or ("limit" in params and len(data) < params["limit"]):
            break
        if path.endswith("taker-volume-contract") and all(float(v) == 0 for r in new for v in r[1:]):
            break  # a whole page of zeros = before the contract existed
        end = str(min(rows))
    if not rows:
        return None, "empty"
    keys = sorted(rows)
    df = pd.DataFrame([rows[k][: len(cols)] for k in keys], columns=cols,
                      index=pd.to_datetime(keys, unit="ms", utc=True))
    return df.apply(pd.to_numeric, errors="coerce"), None


def okx_stage(label, series, period, names, endpoints, params_of, update, lims):
    """One thread per endpoint walks the coin list; a coin is written when all are in."""
    step = PERIODS[period][1]
    todo = [c for c in names if update or not (OUT / series / f"{c}.parquet").exists()]
    parts = {c: {} for c in todo}
    dead = set()
    note("okx", f"stage {label}: {len(todo)} coins")

    def worker(ep):
        sess = requests.Session()
        sess.headers["User-Agent"] = UA
        for coin in todo:
            df = err = None
            try:
                if coin not in dead:
                    path, params, cols = params_of(ep, coin)
                    df, err = okx_pages(sess, lims[ep], path, params, cols)
            except Stop:
                return
            except Exception as e:
                err = f"{type(e).__name__} {e}"
            if err and err.startswith("51001"):
                dead.add(coin)
            with LOCK:
                parts[coin][ep] = (df, err)
                ready = len(parts[coin]) == len(endpoints)
            if ready:
                got = [d for d, _ in parts[coin].values() if d is not None]
                errs = {k: e for k, (_, e) in parts[coin].items() if e}
                if got:
                    wide = pd.concat(got, axis=1, sort=True).sort_index()
                    n = save(OUT / series / f"{coin}.parquet", wide, step, update)
                    note("okx", f"{label} {coin} ok {n} {errs or ''}")
                else:
                    note("okx", f"{label} {coin} none {sorted(set(errs.values()))}")

    ts = [threading.Thread(target=worker, args=(ep,)) for ep in endpoints]
    [t.start() for t in ts]
    [t.join() for t in ts]


def run_okx(args):
    # documented limit 5 requests / 2 s per endpoint; 0.84 s gap is under half of it
    lims = {k: Limiter(0.84) for k in list(CONTRACT_EP) + list(CCY_EP)}
    names = [c["coin"] for c in coins(args.top)]
    first = names[:60]
    rest = names[60:]

    def contract(label, series, period, who):
        def params_of(ep, coin):
            path, cols = CONTRACT_EP[ep]
            return path, {"instId": f"{coin}-USDT-SWAP", "period": period, "limit": 100}, cols
        okx_stage(label, series, period, who, list(CONTRACT_EP), params_of, args.update, lims)

    def ccy(label, series, period, who):
        def params_of(ep, coin):
            path, extra, cols = CCY_EP[ep]
            return path, {"ccy": coin, "period": period, **extra}, cols
        okx_stage(label, series, period, who, list(CCY_EP), params_of, args.update, lims)

    def ccy_all():  # separate endpoints, so they run beside the contract stages
        ccy("ccy1d-top", "okx_ccy_1d", "1D", first)
        ccy("ccy1h-top", "okx_ccy_1h", "1H", first)
        ccy("ccy1d-rest", "okx_ccy_1d", "1D", rest)

    side = threading.Thread(target=ccy_all)
    side.start()
    # most useful first: deep daily for the top coins, finer bars for the top 30, then breadth
    contract("1d-top", "okx_1d", "1Dutc", first)
    contract("4h-top30", "okx_4h", "4H", first[:30])
    contract("1d-rest", "okx_1d", "1Dutc", rest)
    contract("1h-top30", "okx_1h", "1H", first[:30])
    contract("4h-next30", "okx_4h", "4H", first[30:])
    contract("1h-next30", "okx_1h", "1H", first[30:])
    side.join()
    note("okx", "done" if time.time() < DEADLINE[0] else "stopped by time limit or 403; re-run to resume")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("source", choices=["gate", "okx", "tidy"])
    ap.add_argument("--minutes", type=float, default=120)
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--top", type=int, default=0)
    a = ap.parse_args()
    DEADLINE[0] = time.time() + 60 * a.minutes
    OUT.mkdir(parents=True, exist_ok=True)
    if a.source == "tidy":  # re-apply clean() to every file on disk, no network
        for f in OUT.glob("*/*.parquet"):
            write(f, clean(f.parent.name, pd.read_parquet(f)))
    else:
        (run_gate if a.source == "gate" else run_okx)(a)
