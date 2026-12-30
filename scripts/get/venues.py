"""Retail-crowd history from venues other than the main Binance USDT book. No keys, public hosts only.
usage: venues.py {kraken|bitfinex_pos|bitfinex_liq|binance|deribit|hl} [minutes]
Resumable: finished files are skipped (deribit and bitfinex_liq extend what they have). No Binance API host is ever called."""
import io, json, os, re, sys, threading, time, zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd, requests

ROOT = "C:/opus56-lab/data"
RAW, TMP = ROOT + "/raw/venues", ROOT + "/tmp/venues"
T0 = time.time()
MIN = float(sys.argv[2]) if len(sys.argv) > 2 else 40.0
late = lambda: time.time() - T0 > MIN * 60
COINS = [c["coin"] for c in json.load(open(ROOT + "/coins.json", encoding="utf-8"))]
NOW = int(time.time())
_local = threading.local()


class Stop(Exception):
    pass


class Host:
    def __init__(self, rps):
        self.gap, self.next, self.lock, self.dead = 1.0 / rps, 0.0, threading.Lock(), False

    def get(self, url, raw=False, **params):
        for k in range(6):
            if self.dead:
                raise Stop("403 from host")
            with self.lock:
                w = max(self.next, time.time())
                self.next = w + self.gap
            time.sleep(max(0, w - time.time()))
            if not hasattr(_local, "s"):
                _local.s = requests.Session()
                _local.s.headers["User-Agent"] = "opus56-lab-research/1.0"
            try:
                r = _local.s.get(url, params=params, timeout=60)
            except requests.RequestException:
                time.sleep(3 * (k + 1)); continue
            if r.status_code == 403:
                self.dead = True; raise Stop("403 " + url)
            if r.status_code == 429 or r.status_code >= 500:
                ra = r.headers.get("Retry-After", "")
                print("backoff", r.status_code, ra, url.split("/")[-2:], flush=True)
                time.sleep(float(ra) if ra.isdigit() else 20 * (k + 1)); continue
            if r.status_code == 404:
                return None
            if raw:
                r.raise_for_status(); return r.content
            return r.json()
        raise RuntimeError("retries exhausted " + url)


def ts(sec):
    return pd.to_datetime(np.asarray(sec, "int64"), unit="s", utc=True)


def save(df, path, lag_min=5):
    """df has t (tz-aware). Adds known, float64 values, sorted, unique, atomic write."""
    if df is None or not len(df):
        return
    df = df.sort_values("t").drop_duplicates("t", keep="last").reset_index(drop=True)
    df["t"] = df["t"].astype("datetime64[ms, UTC]")
    if "known" not in df:
        df.insert(1, "known", df["t"] + pd.Timedelta(minutes=lag_min))
    for c in df.columns[2:]:
        df[c] = df[c].astype("float64")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_parquet(path + ".tmp", index=False)
    os.replace(path + ".tmp", path)


# ---------------------------------------------------------------- Kraken Futures analytics
KH = Host(7)
KU = "https://futures.kraken.com/api/charts/v1/analytics/%s/%s"


def k_pages(sym, typ):
    """hourly rows as (starts, data) pages; only finished hours are kept by the callers"""
    d = KH.get(KU % (sym, typ), since=1500000000, to=NOW, interval=86400)
    d = (d or {}).get("result")
    if not d or not d["timestamp"]:
        return
    since = d["timestamp"][0] - 86400
    while since < NOW:
        j = KH.get(KU % (sym, typ), since=since, to=min(NOW, since + 1999 * 3600), interval=3600)
        r = (j or {}).get("result")
        if r is None:
            raise RuntimeError(str(j)[:200])
        if r["timestamp"]:
            yield r["timestamp"], r["data"]
            since = max(r["timestamp"][-1] + 3600, since + 3600)
        else:
            since += 2000 * 3600


def k_frame(sym, typ, fn):
    out = []
    for st, data in k_pages(sym, typ):
        cols = fn(data)
        out.append(pd.DataFrame({"s": st, **cols}))
    if not out:
        return None
    df = pd.concat(out).drop_duplicates("s", keep="last")
    df = df[df.s + 3600 <= NOW]
    df.insert(0, "t", ts(df.pop("s").values + 3600))  # API stamp = start of hour; t = end
    return df


def num(x):
    return pd.to_numeric(pd.Series(x, dtype="object"), errors="coerce").values


def k_one(sym, coin, prefix, series):
    path = f"{RAW}/{prefix}_{series}/{coin}.parquet"
    mark = f"{TMP}/empty/{prefix}_{series}_{coin}"
    if os.path.exists(path) or os.path.exists(mark) or late():
        return
    if series == "longshort":
        df = k_frame(sym, "long-short-info", lambda d: {"long_accounts": num(d["longCount"]), "short_accounts": num(d["shortCount"]), "long_share": num(d["longPercent"]) / 100})
    elif series == "toptraders":
        df = k_frame(sym, "top-traders", lambda d: (lambda x: {"top20_open_interest": num(x["openInterest"]), "top20_long_accounts": num(x["longCount"]), "top20_short_accounts": num(x["shortCount"]), "top20_long_share": num(x["longPercent"]) / 100})(d["top20Percent"]))
    elif series == "liquidations":
        df = k_frame(sym, "liquidation-volume", lambda d: {"liq_volume_base": num(d)})
    elif series == "oi":
        df = k_frame(sym, "open-interest", lambda d: {n: num([r[i] for r in d]) for i, n in enumerate(["oi_open", "oi_high", "oi_low", "oi_close"])})
    else:
        df = k_frame(sym, "cvd", lambda d: {"taker_buy_base": num(d["buy_volume"]), "taker_sell_base": num(d["sell_volume"])})
        n = k_frame(sym, "trade-count", lambda d: {"trade_count": num(d)})
        if df is not None and n is not None:
            df = df.merge(n, on="t", how="left")
    if df is None or not len(df):
        os.makedirs(os.path.dirname(mark), exist_ok=True); open(mark, "w").close(); return
    save(df, path)
    print(prefix, series, coin, len(df), df.t.iloc[0], df.t.iloc[-1], flush=True)


def kraken():
    name = lambda c: "XBT" if c == "BTC" else c
    series = ["longshort", "liquidations", "toptraders", "flow", "oi"]

    def coin_job(args):
        sym, coin, prefix, ser = args
        for s in ser:
            try:
                k_one(sym, coin, prefix, s)
            except Stop:
                return
            except Exception as e:
                print("ERR", sym, s, repr(e)[:200], flush=True)

    jobs = [(f"PF_{name(c)}USD", c, "kraken", series) for c in COINS[:8]]
    jobs += [(f"PI_{name(c)}USD", c, "kraken_inverse", ["longshort", "liquidations", "flow"]) for c in ["BTC", "ETH", "XRP", "LTC", "BCH"]]
    jobs += [(f"PF_{name(c)}USD", c, "kraken", series) for c in COINS[8:]]
    with ThreadPoolExecutor(14) as ex:
        list(ex.map(coin_job, jobs))


# ---------------------------------------------------------------- Bitfinex
BF = "https://api-pub.bitfinex.com/v2/"


def bf_stat(host, key, start):
    rows = []
    while start < NOW * 1000:
        a = host.get(BF + f"stats1/{key}/hist", limit=10000, sort=1, start=start)
        if not isinstance(a, list) or (a and a[0] == "error"):
            raise RuntimeError(str(a)[:200])
        if not a:
            break
        rows += a
        if len(a) < 10000:
            break
        start = a[-1][0] + 1
    return pd.DataFrame(rows, columns=["ms", "v"]).drop_duplicates("ms")


def bitfinex_pos():
    host = Host(7 / 60)  # documented 15/min on stats
    start = 1500000000000
    pairs = set(host.get(BF + "conf/pub:list:pair:margin")[0])
    alias = {"BCH": "BCHN", "DASH": "DSH", "ATOM": "ATO", "IOTA": "IOT", "ALGO": "ALG", "DOGE": "DOGE"}

    def sym(c):
        for b in (c, alias.get(c, c)):
            for p in (b + "USD", b + ":USD"):
                if p in pairs:
                    return "t" + p
        return None

    def finish(df):
        h = df.ms.values // 1000
        keep = (h % 3600 == 0)
        df = df[keep].drop(columns="ms")
        df.insert(0, "t", ts(h[keep]))
        return df

    for key, name, col in [("funding.size:1h:fUSD", "bitfinex_funding_usd", "usd_borrowed"), ("funding.size:1h:fBTC", "bitfinex_funding_btc", "btc_borrowed")]:
        path = f"{RAW}/{name}.parquet"
        if not os.path.exists(path) and not late():
            d = bf_stat(host, key, start)
            if len(d):
                save(finish(d.rename(columns={"v": col})), path); print(name, len(d), flush=True)
    seen = 0
    for c in COINS:
        if late():
            break
        path = f"{RAW}/bitfinex_margin/{c}.parquet"
        s = sym(c)
        if not s or os.path.exists(path):
            continue
        try:
            a = bf_stat(host, f"pos.size:1h:{s}:long", start)
            b = bf_stat(host, f"pos.size:1h:{s}:short", start)
        except Stop:
            break
        except Exception as e:
            print("ERR", c, repr(e)[:200], flush=True); continue
        if not len(a) or not len(b):
            print("empty", c, s, flush=True); continue
        d = a.rename(columns={"v": "margin_long_base"}).merge(b.rename(columns={"v": "margin_short_base"}), on="ms", how="outer")
        d["margin_short_base"] = d["margin_short_base"].abs()
        d = finish(d)
        save(d, path); seen += 1
        print("pos", c, len(d), d.t.min(), d.t.max(), flush=True)


def bitfinex_liq():
    host = Host(2 / 60)  # 6-7 a minute drew 429 with 250-300 s bans on 2026-12-28
    ev = f"{RAW}/bitfinex_liq_events.parquet"
    cols = ["pos_id", "ms", "symbol", "amount", "base_price", "is_match", "price_acquired"]
    old = pd.read_parquet(ev) if os.path.exists(ev) else pd.DataFrame(columns=cols)
    new = []

    def flush():
        nonlocal old, new
        if new:
            add = pd.DataFrame(new, columns=cols)
            for c in ["base_price", "price_acquired", "amount"]:
                add[c] = pd.to_numeric(add[c], errors="coerce").astype("float64")
            old = (pd.concat([old, add]) if len(old) else add).drop_duplicates(["pos_id", "ms", "symbol", "amount", "is_match"])
            old = old.astype({"pos_id": "int64", "ms": "int64", "is_match": "int64"}).sort_values("ms").reset_index(drop=True)
            new = []
            os.makedirs(RAW, exist_ok=True)
            old.to_parquet(ev + ".tmp", index=False); os.replace(ev + ".tmp", ev)

    def walk(end, stop):
        n = 0
        while end > stop and not late():
            a = host.get(BF + "liquidations/hist", limit=500, sort=-1, end=end)
            if not isinstance(a, list) or (a and a[0] == "error"):
                raise RuntimeError(str(a)[:200])
            if not a:
                return
            for w in a:
                r = w[0]
                new.append([r[1], r[2], r[4], r[5], r[6], r[8], r[11]])
            m = min(w[0][2] for w in a)
            end = m if m < end else end - 1
            n += 1
            if n % 5 == 0:
                flush(); print("liq page", n, pd.to_datetime(end, unit="ms"), flush=True)

    start = int(pd.Timestamp("2019-01-01").value // 10**6)
    try:
        if len(old):
            hi, lo = int(old.ms.max()), int(old.ms.min())
            walk(NOW * 1000, hi)
            walk(lo, start)
        else:
            walk(NOW * 1000, start)
    finally:
        flush()
        bitfinex_liq_build(old)


def bitfinex_liq_build(e):
    """one liquidation = rows of one (pos_id, symbol) less than 1h apart; size = largest amount seen; time = last row"""
    if not len(e):
        return
    e = e.sort_values(["symbol", "pos_id", "ms"]).copy()
    new = (e.symbol != e.symbol.shift()) | (e.pos_id != e.pos_id.shift()) | (e.ms - e.ms.shift() > 3600000)
    e["g"] = new.cumsum()
    e["abs"] = e.amount.abs()
    e["px"] = e.price_acquired.where(e.price_acquired > 0, e.base_price)
    g = e.groupby("g").agg(symbol=("symbol", "first"), ms=("ms", "max"), size=("abs", "max"), amount=("amount", "first"), px=("px", "median"))
    m = g.symbol.str.extract(r"^t([A-Z0-9]+?)(F0)?:?(USD|UST|USTF0|USDF0)$")
    g["coin"], g["deriv"] = m[0], m[1].notna()
    g = g.dropna(subset=["coin"])
    g["coin"] = g.coin.replace({"BCHN": "BCH", "DSH": "DASH", "ATO": "ATOM", "IOT": "IOTA", "ALG": "ALGO", "XBT": "BTC"})
    hour = (g.ms // 3600000 + 1) * 3600
    g = g.assign(h=hour.values)
    g = g[g.h <= NOW]
    lo = int(e.ms.min() // 3600000 + 2) * 3600  # first fully covered hour
    g = g[g.h >= lo]
    lg = g.amount > 0
    g["long_liq_base"] = np.where(lg, g["size"], 0.0); g["short_liq_base"] = np.where(~lg, g["size"], 0.0)
    g["long_liq_usd"] = g.long_liq_base * g.px; g["short_liq_usd"] = g.short_liq_base * g.px
    g["long_liq_count"] = lg.astype(float); g["short_liq_count"] = (~lg).astype(float)
    g["deriv_long_liq_usd"] = np.where(g.deriv, g.long_liq_usd, 0.0); g["deriv_short_liq_usd"] = np.where(g.deriv, g.short_liq_usd, 0.0)
    cols = ["long_liq_base", "short_liq_base", "long_liq_usd", "short_liq_usd", "long_liq_count", "short_liq_count", "deriv_long_liq_usd", "deriv_short_liq_usd"]
    grid = np.arange(lo, NOW // 3600 * 3600 + 1, 3600)

    def emit(d, path):
        a = d.groupby("h")[cols].sum().reindex(grid, fill_value=0.0)
        a.insert(0, "t", ts(a.index.values))
        save(a.reset_index(drop=True), path)

    n = 0
    for c in COINS:
        d = g[g.coin == c]
        if len(d) >= 50:
            emit(d, f"{RAW}/bitfinex_liquidations/{c}.parquet"); n += 1
    a = g.groupby("h")[[c for c in cols if not c.endswith("_base")]].sum().reindex(grid, fill_value=0.0)
    a.insert(0, "t", ts(a.index.values))
    save(a.reset_index(drop=True), f"{RAW}/bitfinex_liquidations_all.parquet")
    print("liq coins", n, "events", len(g), ts([lo])[0], flush=True)


# ---------------------------------------------------------------- Binance public file archive (not the API)
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
DV = "https://data.binance.vision/"
BH = Host(150)
MCOLS = {"sum_open_interest": "open_interest", "sum_open_interest_value": "open_interest_value",
         "count_toptrader_long_short_ratio": "toptrader_account_ls_ratio", "sum_toptrader_long_short_ratio": "toptrader_position_ls_ratio",
         "count_long_short_ratio": "account_ls_ratio", "sum_taker_long_short_vol_ratio": "taker_buy_sell_ratio_5m"}


def s3_list(prefix, what):
    out, marker = [], ""
    while True:
        x = BH.get(S3, raw=True, delimiter="/", prefix=prefix, marker=marker).decode()
        keys = re.findall(r"<Key>([^<]*)</Key>", x)
        pre = re.findall(r"<CommonPrefixes><Prefix>([^<]*)</Prefix>", x)
        out += keys if what == "keys" else pre
        if "<IsTruncated>true</IsTruncated>" not in x:
            return out
        nm = re.findall(r"<NextMarker>([^<]*)</NextMarker>", x)
        marker = nm[0] if nm else (keys or pre)[-1]


def m_day(key):
    for k in range(3):
        try:
            b = BH.get(DV + key, raw=True)
            z = zipfile.ZipFile(io.BytesIO(b))
            d = pd.read_csv(z.open(z.namelist()[0]))
            d["create_time"] = pd.to_datetime(d.create_time, utc=True, format="mixed")
            d = d[(d.create_time.dt.minute == 0) & (d.create_time.dt.second == 0)]
            return d[["create_time", *[c for c in MCOLS if c in d]]]
        except Exception:
            time.sleep(2)
    return key


def binance():
    jobs = []
    for market, series, pat in [("cm", "binance_coinm", r"^([A-Z0-9]+)USD_PERP$"), ("um", "binance_usdc", r"^([A-Z0-9]+)USDC$"), ("um", "binance_busd", r"^([A-Z0-9]+)BUSD$")]:
        root = f"data/futures/{market}/daily/metrics/"
        for p in s3_list(root, "prefixes"):
            sym = p[len(root):].strip("/")
            m = re.match(pat, sym)
            if m:
                coin = re.sub(r"^(1000000|1000|1M)(?=[A-Z])", "", m[1])
                rank = COINS.index(coin) if coin in COINS else 10000
                jobs.append((rank, series, coin, p, sym))
    jobs.sort()
    print("symbols", len(jobs), flush=True)
    with ThreadPoolExecutor(64) as ex:
        for rank, series, coin, prefix, sym in jobs:
            path = f"{RAW}/{series}/{coin}.parquet"
            if os.path.exists(path):
                continue
            if late():
                break
            keys = [k for k in s3_list(prefix, "keys") if k.endswith(".zip")]
            if len(keys) < 540:  # under 18 months
                print("short", series, sym, len(keys), keys[:1] and keys[0][-14:-4], keys[-1:] and keys[-1][-14:-4], flush=True); continue
            res = list(ex.map(m_day, keys))
            bad = [r for r in res if isinstance(r, str)]
            if len(bad) > 0.01 * len(keys):
                print("FAIL", sym, len(bad), flush=True); continue
            d = pd.concat([r for r in res if not isinstance(r, str)]).rename(columns={"create_time": "t", **MCOLS})
            for c in MCOLS.values():
                if c not in d:
                    d[c] = np.nan
            d = d[["t", *MCOLS.values()]]
            for c in MCOLS.values():
                d[c] = pd.to_numeric(d[c], errors="coerce")
            save(d, path)
            print(series, coin, len(keys), "files", len(bad), "bad", len(d), "rows", flush=True)


# ---------------------------------------------------------------- Deribit options by trade size, and DVOL
DH = Host(4)
HIST = "https://history.deribit.com/api/v2/public/get_last_trades_by_currency_and_time"
SMALL = {"BTC": 0.5, "ETH": 5.0}


def der_day(cur, day):
    a, b = int(day.value // 10**6), int(day.value // 10**6) + 86400000
    rows, start, seen = [], a, set()
    while True:
        j = DH.get(HIST, currency=cur, kind="option", start_timestamp=start, end_timestamp=b - 1, count=10000, sorting="asc")
        tr = j["result"]["trades"]
        fresh = [x for x in tr if x["trade_id"] not in seen]
        for x in fresh:
            seen.add(x["trade_id"])
            rows.append((x["timestamp"], x["instrument_name"][-1], x["direction"], x["amount"], x["price"] * x["amount"], "liquidation" in x, "block_trade_id" in x))
        if not j["result"]["has_more"] or not fresh:
            break
        start = tr[-1]["timestamp"]
    if not rows:
        return None  # history.deribit.com serves only about the last 25 months
    d = pd.DataFrame(rows, columns=["ms", "cp", "dir", "amt", "prem", "liq", "block"])
    hours = np.arange(a // 1000 + 3600, b // 1000 + 1, 3600)
    d["h"] = (d.ms // 3600000 + 1) * 3600
    d["small"] = (d.amt <= SMALL[cur]) & ~d.block
    out = {}
    for cp, n in (("C", "call"), ("P", "put")):
        for di in ("buy", "sell"):
            m = (d.cp == cp) & (d["dir"] == di)
            for pre, mm in (("small", m & d.small), ("all", m)):
                g = d[mm].groupby("h")
                out[f"{pre}_{n}_{di}_amount"] = g.amt.sum()
                out[f"{pre}_{n}_{di}_premium_coin"] = g.prem.sum()
                if pre == "small":
                    out[f"small_{n}_{di}_trades"] = g.size()
    out["trades"] = d.groupby("h").size()
    out["liquidation_amount"] = d[d.liq].groupby("h").amt.sum()
    o = pd.DataFrame(out).reindex(hours).fillna(0.0)
    o.insert(0, "t", ts(hours))
    return o.reset_index(drop=True)


def dvol(cur):
    path = f"{RAW}/deribit_dvol/{cur}.parquet"
    if os.path.exists(path):
        return
    rows, end = [], NOW * 1000
    while True:
        r = DH.get("https://www.deribit.com/api/v2/public/get_volatility_index_data", currency=cur, start_timestamp=1500000000000, end_timestamp=end, resolution=3600)["result"]
        rows += r["data"]
        if not r.get("continuation"):
            break
        end = r["continuation"]
    d = pd.DataFrame(rows, columns=["ms", "dvol_open", "dvol_high", "dvol_low", "dvol_close"]).drop_duplicates("ms")
    s = d.pop("ms").values // 1000
    d.insert(0, "t", ts(s + 3600))
    save(d[s + 3600 <= NOW], path, 1); print("dvol", cur, len(d), flush=True)


def deribit():
    for c in SMALL:
        dvol(c)
    today = pd.Timestamp(NOW, unit="s", tz="UTC").floor("D")
    days = pd.date_range(pd.Timestamp("2020-01-01", tz="UTC"), today - pd.Timedelta("1D"), freq="D")[::-1]
    have = {}
    for c in SMALL:
        p = f"{RAW}/deribit_options/{c}.parquet"
        have[c] = pd.read_parquet(p).drop(columns="known") if os.path.exists(p) else None
    done = {c: set() if have[c] is None else set((have[c].t - pd.Timedelta("1h")).dt.floor("D")) for c in SMALL}
    parts = {c: [] if have[c] is None else [have[c]] for c in SMALL}

    def flush():
        for c in SMALL:
            if parts[c]:
                parts[c] = [pd.concat(parts[c])]
                save(parts[c][0].copy(), f"{RAW}/deribit_options/{c}.parquet")

    jobs = [(c, d) for d in days for c in SMALL if d not in done[c]]

    def run(j):
        if late() or DH.dead:
            return j, None
        try:
            return j, der_day(*j)
        except Exception as e:
            print("ERR", j, repr(e)[:150], flush=True); return j, None

    # fixed-size blocks, newest first: a failed day stops the walk older than it, so no silent holes
    with ThreadPoolExecutor(4) as ex:
        for i in range(0, len(jobs), 60):
            if late() or DH.dead:
                break
            res = list(ex.map(run, jobs[i:i + 60]))
            for (c, d), o in res:
                if o is not None:
                    parts[c].append(o)
            flush()
            if all(o is None for _, o in res) and not late():
                break
            print("deribit back to", jobs[i:i + 60][-1][1].date(), int(time.time() - T0), "s", flush=True)


# ---------------------------------------------------------------- Hyperliquid HLP vault (the mirror of HL takers)
def hl():
    j = requests.post("https://api.hyperliquid.xyz/info", json={"type": "vaultDetails", "vaultAddress": "0xdfc24b077bc1425ad1dea75bcb6f8158e10df303"}, headers={"User-Agent": "opus56-lab-research/1.0"}, timeout=60).json()
    p = dict(j["portfolio"])
    for key, name in (("allTime", "hyperliquid_hlp_all"), ("perpAllTime", "hyperliquid_hlp_perp")):
        a = pd.DataFrame(p[key]["pnlHistory"], columns=["ms", "cum_pnl_usd"])
        b = pd.DataFrame(p[key]["accountValueHistory"], columns=["ms", "account_value_usd"])
        d = a.merge(b, on="ms")
        d.insert(0, "t", pd.to_datetime(d.pop("ms"), unit="ms", utc=True))
        save(d, f"{RAW}/{name}.parquet"); print(name, len(d), flush=True)


if __name__ == "__main__":
    try:
        {"kraken": kraken, "bitfinex_pos": bitfinex_pos, "bitfinex_liq": bitfinex_liq, "binance": binance, "deribit": deribit, "hl": hl}[sys.argv[1]]()
    finally:
        print("END", sys.argv[1], int(time.time() - T0), "s", flush=True)
