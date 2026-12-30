"""Lane "asia": what small traders do in Korea, Japan and Turkey (free public data, no keys).

  python asia.py get [--minutes N] [--only upbit_day,...] [--refresh]   download (resumable; a full run is about 30 min)
  python asia.py build                                                asia/premium.parquet, premium_hour.parquet
  python asia.py check                                                stamp tests and coverage

t = END of the period a row covers (UTC); known = t + 5 min for exchange candles,
17:00 Frankfurt for the ECB reference rate. No request is ever sent to a Binance API host:
Binance data comes only from the public file archive.
"""
import argparse, io, json, re, sys, threading, time, zipfile
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path("C:/opus56-lab/data")
OUT = ROOT / "raw" / "asia"
COINS = [c["coin"] for c in json.load(open(ROOT / "coins.json", encoding="utf-8"))]
UA = "opus56-lab-research/1.0"
NOW = pd.Timestamp.now(tz="UTC")
TODAY = NOW.floor("D")
LAG = pd.Timedelta("5min")
DEADLINE = float("inf")
REFRESH = False
PRINT = threading.Lock()


def log(*a):
    with PRINT:
        print(dt.datetime.now().strftime("%H:%M:%S"), *a, flush=True)


class Dead(Exception):
    pass


class Host:
    """One polite client per host: fixed spacing, 429 obeys Retry-After, 403/418 gives up."""

    def __init__(self, name, per_sec):
        self.name, self.gap, self.next, self.dead, self.n = name, 1.0 / per_sec, 0.0, None, 0
        self.lock, self.local = threading.Lock(), threading.local()

    def get(self, url, params=None, ok=(200,)):
        for attempt in range(6):
            if self.dead:
                raise Dead(self.dead)
            if time.monotonic() > DEADLINE:
                raise Dead("time limit of this run reached")
            with self.lock:
                now = time.monotonic()
                wait = max(0.0, self.next - now)
                self.next = max(now, self.next) + self.gap
            time.sleep(wait)
            s = getattr(self.local, "s", None)
            if s is None:
                s = self.local.s = requests.Session()
                s.headers["User-Agent"] = UA
            try:
                r = s.get(url, params=params, timeout=30)
            except requests.RequestException:
                time.sleep(2 + 3 * attempt)
                continue
            self.n += 1
            if r.status_code in (403, 418, 451):
                self.dead = f"HTTP {r.status_code} from {self.name}"
                raise Dead(self.dead)
            if r.status_code == 429:
                time.sleep(min(60.0, float(r.headers.get("Retry-After") or 2 + 3 * attempt)))
                continue
            if r.status_code >= 500 and r.status_code != 501:
                time.sleep(2 + 3 * attempt)
                continue
            return r
        raise RuntimeError(f"gave up on {url} {params}")


H = {n: Host(n, r) for n, r in [("upbit", 5), ("bithumb", 8), ("korbit", 5), ("coinone", 4), ("bitflyer", 1.5),
                                ("bitbank", 4), ("btcturk", 3), ("binance_files", 20), ("bitstamp", 5), ("frankfurter", 2), ("gmo", 1)]}


def save(df, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".parquet.tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def frame(rows, start_col, step, cols):
    """rows: dicts with a UTC start time; returns finished periods only, t = end of period."""
    df = pd.DataFrame(rows)
    start = pd.to_datetime(df[start_col], utc=True).dt.as_unit("ms")
    end = start + pd.Timedelta(step)
    out = pd.DataFrame({"t": end, "known": end + LAG})
    for new, old in cols.items():
        out[new] = pd.to_numeric(df[old], errors="coerce").astype("float64") if old in df else np.nan
    out = out[out.t <= NOW]
    if "close" in out:      # BtcTurk has a few old days with price 0: not a price
        out = out[~(out.close <= 0)]
    return out.drop_duplicates("t").sort_values("t").reset_index(drop=True)


def done(path):
    """A file is finished if it exists and no --refresh was asked (then it is rewritten whole)."""
    return path.exists() and not REFRESH


# ---------------- Upbit and Bithumb (same candle API shape) ----------------
UPCOLS = {"open": "opening_price", "high": "high_price", "low": "low_price", "close": "trade_price",
          "volume": "candle_acc_trade_volume", "quote_volume": "candle_acc_trade_price"}


def krw_markets(host, base):
    x = H[host].get(base + "/v1/market/all", {"isDetails": "false"}).json()
    return [m["market"][4:] for m in x if m["market"].startswith("KRW-")]


def ordered(symbols):
    rank = {c: i for i, c in enumerate(COINS)}
    return sorted(symbols, key=lambda s: (rank.get(s, 10 ** 6), s))


def candles_v1(host, base, unit, coin, since=None):
    url = base + ("/v1/candles/days" if unit == "day" else "/v1/candles/minutes/60")
    rows, to = [], None
    while True:
        p = {"market": f"KRW-{coin}", "count": 200}
        if to:
            p["to"] = to
        x = H[host].get(url, p).json()
        if isinstance(x, dict):
            if rows:
                raise RuntimeError(f"{host} {coin}: {x}")
            return None
        if not x:
            break
        rows += x
        last = x[-1]
        new_to = (last["candle_date_time_utc"] + "Z") if host == "upbit" else last["candle_date_time_kst"].replace("T", " ")
        if new_to == to or len(x) < 2:
            break
        to = new_to
        if since and pd.Timestamp(last["candle_date_time_utc"], tz="UTC") < since:
            break
    if not rows:
        return None
    df = frame(rows, "candle_date_time_utc", "1D" if unit == "day" else "1h", UPCOLS)
    return df[df.t > since] if since else df


def job_candles(host, base, unit, coins, since=None):
    folder = OUT / f"{host}_{unit}"
    for coin in coins:
        p = folder / f"{coin}.parquet"
        if done(p):
            continue
        try:
            df = candles_v1(host, base, unit, coin, since)
        except Dead:
            raise
        except Exception as e:
            log("FAIL", host, unit, coin, repr(e)[:200])
            continue
        if df is not None and len(df):
            save(df, p)
            if coin in COINS[:8] or coins.index(coin) % 50 == 0:
                log(host, unit, coin, len(df), df.t.iloc[0], df.t.iloc[-1], f"{coins.index(coin) + 1}/{len(coins)}")
    log("DONE", host, unit, "requests", H[host].n)


def job_upbit_day():
    b = "https://api.upbit.com"
    job_candles("upbit", b, "day", ordered(krw_markets("upbit", b)))


def job_upbit_hour():
    b = "https://api.upbit.com"
    have = set(krw_markets("upbit", b))
    coins = [c for c in COINS[:40] if c in have] + ["USDT"]
    miss = [c for c in COINS[:40] if c not in have]
    log("upbit hour: no KRW market for", miss)
    job_candles("upbit", b, "hour", coins, pd.Timestamp("2020-06-01", tz="UTC"))


def job_bithumb_day():
    b = "https://api.bithumb.com"
    have = krw_markets("bithumb", b)
    extra = [c for c in COINS if c not in have and c.isascii()]   # try dead coins too
    job_candles("bithumb", b, "day", ordered(have) + extra)


# ---------------- Korbit, Coinone ----------------
def job_korbit():
    for coin in COINS[:70]:
        p = OUT / "korbit_day" / f"{coin}.parquet"
        if done(p):
            continue
        rows, end = [], int(NOW.timestamp() * 1000)
        while True:
            x = H["korbit"].get("https://api.korbit.co.kr/v2/candles", {"symbol": f"{coin.lower()}_krw", "interval": "1D",
                                "start": 1356998400000, "end": end, "limit": 200}).json()
            d = x.get("data") if x.get("success") else None
            if not d:
                break
            rows += d
            new = min(int(r["timestamp"]) for r in d) - 1
            if new >= end:
                break
            end = new
        if not rows:
            continue
        for r in rows:
            r["start"] = pd.Timestamp(int(r["timestamp"]), unit="ms", tz="UTC")
        df = frame(rows, "start", "1D", {"open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume"})
        df["quote_volume_est"] = df.volume * (df.open + df.high + df.low + df.close) / 4
        save(df, p)
        if coin in COINS[:4]:
            log("korbit", coin, len(df), df.t.iloc[0], df.t.iloc[-1])
    log("DONE korbit requests", H["korbit"].n)


def job_coinone():
    for coin in COINS[:70]:
        p = OUT / "coinone_day" / f"{coin}.parquet"
        if done(p):
            continue
        rows, before = [], None
        while True:
            q = {"interval": "1d"}
            if before:
                q["timestamp"] = before
            x = H["coinone"].get(f"https://api.coinone.co.kr/public/v2/chart/KRW/{coin}", q).json()
            d = x.get("chart") if x.get("result") == "success" else None
            if not d:
                break
            rows += d
            new = min(int(r["timestamp"]) for r in d) - 1
            if x.get("is_last") or (before and new >= before):
                break
            before = new
        if not rows:
            continue
        for r in rows:
            r["start"] = pd.Timestamp(int(r["timestamp"]), unit="ms", tz="UTC")
        df = frame(rows, "start", "1D", {"open": "open", "high": "high", "low": "low", "close": "close",
                                         "volume": "target_volume", "quote_volume": "quote_volume"})
        # early rows repeat the coin volume in the won column: not a won figure
        bad = np.isclose(df.quote_volume, df.volume) & (df.close > 2)
        df.loc[bad, "quote_volume"] = np.nan
        save(df, p)
        if coin in COINS[:4]:
            log("coinone", coin, len(df), df.t.iloc[0], df.t.iloc[-1], "rows without won volume", int(bad.sum()))
    log("DONE coinone requests", H["coinone"].n)


# ---------------- Japan ----------------
def bf_pages(symbol, period):
    """lightchart returns one page per year (d) or month (h): rows with ts <= before, ts = start."""
    # pages end at year (d) or month (h) starts; the running year/month is asked for with before = now, floored
    if period == "d":
        marks = list(pd.date_range("2016-01-01", f"{NOW.year}-01-01", freq="YS", tz="UTC")) + [TODAY]
    else:
        marks = list(pd.date_range("2015-07-01", NOW.strftime("%Y-%m-01"), freq="MS", tz="UTC")) + [NOW.floor("h")]
    rows, empty = [], []
    for m in marks:
        r = H["bitflyer"].get("https://lightchart.bitflyer.com/api/ohlc",
                              {"symbol": symbol, "period": period, "type": "full", "before": int(m.timestamp() * 1000), "grouping": 1})
        if r.status_code != 200:
            empty.append((str(m.date()), r.status_code))
            continue
        rows += r.json()
    if empty:
        log("bitflyer", symbol, period, "pages without data", len(empty), empty[:3], empty[-3:])
    d = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume", "depth_1", "depth_2", "vol_1", "vol_2"])
    d["start"] = pd.to_datetime(d.ts, unit="ms", utc=True)
    return frame(d, "start", "1D" if period == "d" else "1h",
                 {c: c for c in ["open", "high", "low", "close", "volume", "depth_1", "depth_2", "vol_1", "vol_2"]})


def job_bitflyer():
    for period, name in [("d", "bitflyer"), ("h", "bitflyer_hour")]:
        p = OUT / f"{name}.parquet"
        if done(p):
            continue
        spot, fx = bf_pages("BTC_JPY", period), bf_pages("FX_BTC_JPY", period)
        cols = ["open", "high", "low", "close", "volume", "depth_1", "depth_2", "vol_1", "vol_2"]
        m = spot.rename(columns={c: f"spot_{c}" for c in cols}).merge(
            fx.rename(columns={c: f"fx_{c}" for c in cols}), on=["t", "known"], how="outer").sort_values("t")
        for s in ("spot", "fx"):
            m[f"{s}_quote_volume_est"] = m[f"{s}_volume"] * (m[f"{s}_open"] + m[f"{s}_high"] + m[f"{s}_low"] + m[f"{s}_close"]) / 4
        m["fx_premium"] = m.fx_close / m.spot_close - 1
        # side of the volume split is not documented: vol_2 rises with the price, so read as taker buys
        m = m.rename(columns={f"{s}_{a}": f"{s}_{b}" for s in ("spot", "fx") for a, b in (("vol_1", "sell_vol_inferred"), ("vol_2", "buy_vol_inferred"))})
        save(m.reset_index(drop=True), p)
        log("bitflyer", period, len(m), m.t.iloc[0], m.t.iloc[-1])
    log("DONE bitflyer requests", H["bitflyer"].n)


def job_bitbank():
    t = H["bitbank"].get("https://public.bitbank.cc/tickers_jpy").json()["data"]
    have = [x["pair"][:-4].upper() for x in t if x["pair"].endswith("_jpy")]
    for coin in ordered(set(have) | {c for c in COINS[:45]}):
        p = OUT / "bitbank_day" / f"{coin}.parquet"
        if done(p):
            continue
        rows = []
        for y in range(2017, NOW.year + 1):
            r = H["bitbank"].get(f"https://public.bitbank.cc/{coin.lower()}_jpy/candlestick/1day/{y}")
            x = r.json() if r.status_code == 200 else {}
            if x.get("success") == 1:
                rows += x["data"]["candlestick"][0]["ohlcv"]
        if not rows:
            continue
        d = pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume", "ts"])
        d["start"] = pd.to_datetime(d.ts.astype("int64"), unit="ms", utc=True)
        df = frame(d, "start", "1D", {c: c for c in ["open", "high", "low", "close", "volume"]})
        df = df[df.volume > 0].reset_index(drop=True)
        if len(df):
            df["quote_volume_est"] = df.volume * (df.open + df.high + df.low + df.close) / 4
            save(df, p)
            if coin in COINS[:4]:
                log("bitbank", coin, len(df), df.t.iloc[0], df.t.iloc[-1])
    log("DONE bitbank requests", H["bitbank"].n)


def job_gmo():
    """GMO Coin: spot (BTC) and leveraged (BTC_JPY) klines; its day starts 06:00 JST = 21:00 UTC."""
    for base in ["BTC", "ETH", "XRP", "LTC", "BCH", "DOGE", "SOL", "ADA", "DOT", "LINK", "XLM", "XTZ", "ATOM"]:
        for symbol, name in [(base, f"{base}"), (f"{base}_JPY", f"{base}_LEV")]:
            p = OUT / "gmo_day" / f"{name}.parquet"
            if done(p):
                continue
            rows = []
            for y in range(2018, NOW.year + 1):
                x = H["gmo"].get("https://api.coin.z.com/public/v1/klines", {"symbol": symbol, "interval": "1day", "date": y}).json()
                if x.get("status") == 0:
                    rows += x.get("data") or []
            if not rows:
                continue
            for r in rows:
                r["start"] = pd.Timestamp(int(r["openTime"]), unit="ms", tz="UTC")
            df = frame(rows, "start", "1D", {c: c for c in ["open", "high", "low", "close", "volume"]})
            df["quote_volume_est"] = df.volume * (df.open + df.high + df.low + df.close) / 4
            save(df, p)
            log("gmo", name, len(df), df.t.iloc[0], df.t.iloc[-1])
    log("DONE gmo requests", H["gmo"].n)


# ---------------- Turkey ----------------
def job_btcturk():
    x = H["btcturk"].get("https://api.btcturk.com/api/v2/server/exchangeinfo").json()["data"]["symbols"]
    have = [s["numerator"] for s in x if s["denominator"] == "TRY"]
    for coin in ordered(set(have) | {c for c in COINS[:60]}):
        p = OUT / "btcturk_day" / f"{coin}.parquet"
        if done(p):
            continue
        d = H["btcturk"].get("https://graph-api.btcturk.com/v1/ohlcs",
                             {"pair": f"{coin}_TRY", "from": 1262304000, "to": int(NOW.timestamp())}).json()
        if not isinstance(d, list) or not d:
            continue
        for r in d:
            r["start"] = pd.Timestamp(int(r["time"]), unit="s", tz="UTC")
        df = frame(d, "start", "1D", {"open": "open", "high": "high", "low": "low", "close": "close",
                                      "volume": "volume", "quote_volume": "total"})
        if len(df):
            save(df, p)
            if coin in COINS[:4]:
                log("btcturk", coin, len(df), df.t.iloc[0], df.t.iloc[-1])
    log("DONE btcturk requests", H["btcturk"].n)


S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
VISION = "https://data.binance.vision/"


def s3_list(prefix):
    keys, dirs, marker = [], [], None
    while True:
        q = {"delimiter": "/", "prefix": prefix}
        if marker:
            q["marker"] = marker
        t = H["binance_files"].get(S3, q).content.decode("utf-8")
        k = re.findall(r"<Key>([^<]+)</Key>", t)
        d = re.findall(r"<CommonPrefixes><Prefix>([^<]+)</Prefix>", t)
        keys += k
        dirs += d
        if "<IsTruncated>true</IsTruncated>" not in t:
            return keys, dirs
        n = re.search(r"<NextMarker>([^<]+)</NextMarker>", t)
        marker = n.group(1) if n else (k + d)[-1]


def kline_zip(key):
    r = H["binance_files"].get(VISION + key)
    if r.status_code != 200:
        return []
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:      # read in memory, nothing extracted
        txt = z.read(z.namelist()[0]).decode()
    return [ln.split(",")[:8] for ln in txt.splitlines() if ln[:1].isdigit()]


def binance_klines(symbol, interval, pool):
    mk, _ = s3_list(f"data/spot/monthly/klines/{symbol}/{interval}/")
    mk = [k for k in mk if k.endswith(".zip")]
    last = max((re.search(r"(\d{4}-\d{2})\.zip", k).group(1) for k in mk), default="2000-01")
    nxt = (pd.Timestamp(last + "-01") + pd.DateOffset(months=1)).strftime("%Y-%m")
    dk = []
    if nxt >= (TODAY - pd.Timedelta("70D")).strftime("%Y-%m"):
        dk, _ = s3_list(f"data/spot/daily/klines/{symbol}/{interval}/")
        dk = [k for k in dk if k.endswith(".zip") and re.search(r"(\d{4}-\d{2})-\d{2}\.zip", k).group(1) >= nxt]
    rows = [r for part in pool.map(kline_zip, mk + dk) for r in part]
    if not rows:
        return None
    d = pd.DataFrame(rows, columns=["ot", "open", "high", "low", "close", "volume", "ct", "quote_volume"])
    ot = d.ot.astype("int64")
    ot = ot.where(ot < 10 ** 14, ot // 1000)            # spot files use microseconds from 2025
    d["start"] = pd.to_datetime(ot, unit="ms", utc=True)
    return frame(d, "start", "1D" if interval == "1d" else "1h",
                 {c: c for c in ["open", "high", "low", "close", "volume", "quote_volume"]})


def job_binance():
    with ThreadPoolExecutor(12) as pool:
        for sym in ["USDTTRY", "BTCUSDT", "ETHUSDT", "XRPUSDT"]:
            p = OUT / "binance_spot_hour" / f"{sym}.parquet"
            if not done(p):
                df = binance_klines(sym, "1h", pool)
                save(df, p)
                log("binance 1h", sym, len(df), df.t.iloc[0], df.t.iloc[-1])
        _, dirs = s3_list("data/spot/monthly/klines/")
        syms = [d.rstrip("/").split("/")[-1] for d in dirs]
        syms = [s for s in syms if s.endswith("TRY")]
        log("binance TRY pairs in archive", len(syms))
        for i, sym in enumerate(sorted(syms, key=lambda s: (s != "USDTTRY", s))):
            p = OUT / "binance_try_day" / f"{sym[:-3]}.parquet"
            if done(p):
                continue
            df = binance_klines(sym, "1d", pool)
            if df is not None and len(df):
                save(df, p)
            if i % 60 == 0:
                log("binance TRY", sym, i + 1, len(syms))
    log("DONE binance files requests", H["binance_files"].n)


# ---------------- reference: dollar price and exchange rates ----------------
def job_bitstamp():
    for coin, start in [("BTC", "2013-01-01"), ("ETH", "2017-08-01"), ("XRP", "2017-01-01")]:
        p = OUT / "ref_usd_hour" / f"{coin}.parquet"
        if done(p):
            continue
        ts, rows = int(pd.Timestamp(start, tz="UTC").timestamp()), []
        if coin == "BTC":
            ts = int(pd.Timestamp("2014-01-01", tz="UTC").timestamp())
        while ts < NOW.timestamp():
            x = H["bitstamp"].get(f"https://www.bitstamp.net/api/v2/ohlc/{coin.lower()}usd/",
                                  {"step": 3600, "limit": 1000, "start": ts}).json()["data"]["ohlc"]
            x = [r for r in x if int(r["timestamp"]) >= ts]
            if not x:
                ts += 3600 * 1000
                continue
            rows += x
            ts = int(x[-1]["timestamp"]) + 3600
        for r in rows:
            r["start"] = pd.Timestamp(int(r["timestamp"]), unit="s", tz="UTC")
        df = frame(rows, "start", "1h", {"open": "open", "high": "high", "low": "low", "close": "close", "volume": "volume"})
        df["quote_volume_est"] = df.volume * df.close
        save(df, p)
        log("bitstamp", coin, len(df), df.t.iloc[0], df.t.iloc[-1])
    log("DONE bitstamp requests", H["bitstamp"].n)


def job_fx():
    p = OUT / "fx.parquet"
    if done(p):
        return
    rates = {}
    for y in range(2013, NOW.year + 1):
        x = H["frankfurter"].get(f"https://api.frankfurter.dev/v1/{y}-01-01..{y}-12-31",
                                 {"base": "USD", "symbols": "KRW,JPY,TRY"}).json()
        rates.update(x["rates"])
    days = pd.DatetimeIndex(sorted(rates)).as_unit("ms")
    local = lambda h: (days + pd.Timedelta(h)).tz_localize("Europe/Berlin").tz_convert("UTC")
    df = pd.DataFrame({"t": local("14h15min"), "known": local("17h")})
    for c in ("KRW", "JPY", "TRY"):
        df[f"usd{c.lower()}"] = np.array([rates[d].get(c, np.nan) for d in sorted(rates)], dtype="float64")
    df = df[df.known <= NOW].reset_index(drop=True)
    save(df, p)
    log("fx", len(df), df.t.iloc[0], df.t.iloc[-1])


JOBS = {"upbit_day": job_upbit_day, "upbit_hour": job_upbit_hour, "bithumb_day": job_bithumb_day,
        "korbit": job_korbit, "coinone": job_coinone, "bitflyer": job_bitflyer, "bitbank": job_bitbank, "gmo": job_gmo,
        "btcturk": job_btcturk, "binance": job_binance, "bitstamp": job_bitstamp, "fx": job_fx}


def run_job(name):
    try:
        JOBS[name]()
    except Dead as e:
        log("STOPPED", name, e)
    except Exception as e:
        log("CRASH", name, repr(e)[:400])


# ---------------- build and check ----------------
def read(*parts):
    p = OUT.joinpath(*parts)
    return pd.read_parquet(p) if p.exists() else None


def venues(coin):
    """name -> (currency, daily closes indexed by the real end of the venue's day)."""
    out = {}
    for name, cur, folder in [("upbit", "krw", "upbit_day"), ("bithumb", "krw", "bithumb_day"), ("korbit", "krw", "korbit_day"),
                              ("coinone", "krw", "coinone_day"), ("bitbank", "jpy", "bitbank_day"), ("gmo", "jpy", "gmo_day"),
                              ("btcturk", "try", "btcturk_day"), ("binance", "try", "binance_try_day")]:
        d = read(folder, f"{coin}.parquet")
        if d is not None:
            out[name] = (cur, d.set_index("t").close)
    if coin == "BTC":
        lev = read("gmo_day", "BTC_LEV.parquet")
        if lev is not None:
            out["gmolev"] = ("jpy", lev.set_index("t").close)
        b = read("bitflyer.parquet")
        if b is not None:
            out["bitflyer"] = ("jpy", b.set_index("t").spot_close.dropna())
            out["bitflyerfx"] = ("jpy", b.set_index("t").fx_close.dropna())
    return out


def build():
    fx = read("fx.parquet").set_index("t")
    fx.index = fx.index.as_unit("ms")
    days = pd.date_range("2014-01-02", TODAY.tz_localize(None), freq="1D", tz="UTC").as_unit("ms")
    out = pd.DataFrame(index=days)
    known = pd.Series(days + LAG, index=days)

    def rate(moments, cur):
        # latest ECB rate fixed at or before the moment of the price
        moments = pd.DatetimeIndex(moments).as_unit("ms")
        s = pd.merge_asof(pd.DataFrame({"m": moments}), fx[[f"usd{cur}"]].reset_index(), left_on="m", right_on="t")
        return pd.Series(s[f"usd{cur}"].to_numpy(), index=moments)

    def at_day(series):
        """value of the venue day that ended last at or before 00:00 UTC (never older than 24 h)."""
        s = series.dropna()
        m = pd.merge_asof(pd.DataFrame({"d": days}), pd.DataFrame({"t": s.index.as_unit("ms"), "v": s.to_numpy()}),
                          left_on="d", right_on="t", direction="backward", tolerance=pd.Timedelta("23h"))
        return pd.Series(m.v.to_numpy(), index=days)

    for coin in ("BTC", "ETH", "XRP"):
        usd = read("ref_usd_hour", f"{coin}.parquet").set_index("t").close
        usdt = read("binance_spot_hour", f"{coin}USDT.parquet").set_index("t").close
        c = coin.lower()
        for name, (cur, s) in venues(coin).items():
            ends = s.index.as_unit("ms")
            local = pd.Series(s.to_numpy(), index=ends)
            p_usd = usd.reindex(ends)                 # dollar price at the same moment
            prem = local / (p_usd * rate(ends, cur)) - 1
            out[f"{c}_{cur}_{name}"] = at_day(prem)
            if cur == "try":
                ttry = read("binance_spot_hour", "USDTTRY.parquet").set_index("t").close
                out[f"{c}_{cur}_{name}_vs_usdt"] = at_day(local / (usdt.reindex(ends) * ttry.reindex(ends)) - 1)
        out[f"{c}_usd_bitstamp"] = usd.reindex(days)
    for name, (cur, folder) in {"upbit": ("krw", "upbit_day"), "bithumb": ("krw", "bithumb_day"),
                                "btcturk": ("try", "btcturk_day"), "binance": ("try", "binance_try_day")}.items():
        d = read(folder, "USDT.parquet")
        if d is not None:
            s = d.set_index("t").close
            ends = s.index.as_unit("ms")
            out[f"usdt_{cur}_{name}"] = at_day(pd.Series(s.to_numpy(), index=ends) / rate(ends, cur) - 1)
    for cur in ("krw", "jpy", "try"):
        out[f"usd{cur}_ecb"] = rate(days, cur).to_numpy()
    b = read("bitflyer.parquet")
    out["bitflyer_fx_over_spot"] = at_day(b.set_index("t").fx_premium)
    prem_cols = [c for c in out.columns if not c.endswith(("_bitstamp", "_ecb"))]
    # a premium beyond -50% / +150% is a broken print (first-day junk on a new pair), not a market price
    wild = (out[prem_cols] > 1.5) | (out[prem_cols] < -0.5)
    log("premium values dropped as broken prints", int(wild.sum().sum()))
    out[prem_cols] = out[prem_cols].mask(wild)
    out = out[out[prem_cols].notna().any(axis=1)].astype("float64")
    out.insert(0, "known", known.reindex(out.index))
    out.insert(0, "t", out.index)
    save(out.reset_index(drop=True), OUT / "premium.parquet")
    log("premium", out.shape, out.t.iloc[0], out.t.iloc[-1])
    yr = out.groupby(out.t.dt.year)[[c for c in prem_cols if c.startswith(("btc_", "usdt_", "bitflyer"))]].median()
    pd.set_option("display.width", 250)
    for i in range(0, yr.shape[1], 8):
        print((yr.iloc[:, i:i + 8] * 100).round(2).to_string())


def build_hour():
    """asia/premium_hour.parquet: the same premium every hour, with the ECB rate already PUBLISHED at t."""
    fx = read("fx.parquet")
    parts = {}
    for coin in ("BTC", "ETH", "XRP", "USDT"):
        d = read("upbit_hour", f"{coin}.parquet")
        if d is not None:
            parts[f"{coin.lower()}_krw_upbit"] = (coin, "krw", pd.Series(d.close.to_numpy(), index=d.t.dt.as_unit("ms")))
    b = read("bitflyer_hour.parquet")
    for col, name in [("spot_close", "btc_jpy_bitflyer"), ("fx_close", "btc_jpy_bitflyerfx")]:
        parts[name] = ("BTC", "jpy", pd.Series(b[col].to_numpy(), index=b.t.dt.as_unit("ms")).dropna())
    idx = pd.date_range("2015-07-01", NOW.floor("h").tz_localize(None), freq="1h", tz="UTC").as_unit("ms")
    out = pd.DataFrame(index=idx)
    known_fx = fx.assign(k=fx.known.dt.as_unit("ms"))
    for cur in ("krw", "jpy"):
        m = pd.merge_asof(pd.DataFrame({"m": idx}), known_fx[["k", f"usd{cur}"]], left_on="m", right_on="k")
        out[f"usd{cur}_ecb"] = m[f"usd{cur}"].to_numpy()
    for name, (coin, cur, s) in parts.items():
        usd = 1.0 if coin == "USDT" else read("ref_usd_hour", f"{coin}.parquet").set_index("t").close.reindex(idx)
        p = s.reindex(idx) / (usd * out[f"usd{cur}_ecb"]) - 1
        out[name] = p.where((p < 1.5) & (p > -0.5))
    out["bitflyer_fx_over_spot"] = b.set_index(b.t.dt.as_unit("ms")).fx_premium.reindex(idx)
    out = out[out[list(parts)].notna().any(axis=1)].astype("float64")
    out.insert(0, "known", out.index + LAG)
    out.insert(0, "t", out.index)
    save(out.reset_index(drop=True), OUT / "premium_hour.parquet")
    log("premium_hour", out.shape, out.t.iloc[0], out.t.iloc[-1])


def check():
    ref = read("ref_usd_hour", "BTC.parquet").set_index("t").close     # price AT the index moment
    print("== stamp test: hours from the START of the source's day to the dollar price its close matches best ==")
    for name, (cur, s) in venues("BTC").items():
        start = s.index - pd.Timedelta("1D")
        res = []
        for year, g in pd.Series(s.to_numpy(), index=start).groupby(start.year):
            if len(g) < 40:
                continue
            step1 = g.index.to_series().diff() == pd.Timedelta("1D")
            y = np.log(g).diff().where(step1.to_numpy())
            score = {}
            for h in range(0, 49):
                x = np.log(pd.Series(ref.reindex(g.index + pd.Timedelta(hours=h)).to_numpy(), index=g.index)).diff()
                e = (y - x).dropna()
                score[h] = e.abs().median() if len(e) > 30 else np.nan
            sc = pd.Series(score).dropna()
            if len(sc):
                two = sc.nsmallest(2)
                res.append(f"{year}:{int(two.index[0])}h({two.iloc[0] * 1e4:.0f}bp vs {int(two.index[1])}h {two.iloc[1] * 1e4:.0f}bp)")
        print(name, " ".join(res))
    k5 = pd.read_parquet("C:/market-store/data/market/sealed/5m/BTCUSDT.parquet", columns=["open_time", "close"])
    p5 = pd.Series(k5.close.to_numpy(), index=pd.to_datetime(k5.open_time, unit="ms", utc=True) + pd.Timedelta("5min")).astype(float)
    print("== hourly stamp test against 5m candles: minutes from bar START to the matching price (median abs return error, bp) ==")
    for name, s in [("upbit_hour", read("upbit_hour", "BTC.parquet")), ("bitflyer_hour", read("bitflyer_hour.parquet"))]:
        if s is None:
            continue
        s = s.set_index("t")["close" if "close" in s else "spot_close"].dropna()
        start = s.index - pd.Timedelta("1h")
        y = np.log(pd.Series(s.to_numpy(), index=start)).diff()
        sc = {}
        for m in range(0, 125, 5):
            x = np.log(pd.Series(p5.reindex(start + pd.Timedelta(minutes=m)).to_numpy(), index=start)).diff()
            sc[m] = (y - x).abs().median() * 1e4
        print(name, {k: round(float(v), 2) for k, v in pd.Series(sc).nsmallest(4).items()})
    b = read("bitflyer.parquet").dropna(subset=["fx_buy_vol_inferred", "fx_close"])
    buy, sell = b.fx_buy_vol_inferred, b.fx_sell_vol_inferred
    ok = (buy + sell) > 0
    imb = ((buy - sell) / (buy + sell))[ok]
    print("bitflyer FX: corr(inferred buy minus sell share, same-day return) =",
          round(float(np.corrcoef(imb, (b.fx_close / b.fx_open - 1)[ok])[0, 1]), 3),
          "| (buy+sell)/volume median", round(float(((buy + sell) / b.fx_volume)[ok].median()), 4))
    print("== upbit day against the sum of its own hours (BTC) ==")
    d, h = read("upbit_day", "BTC.parquet"), read("upbit_hour", "BTC.parquet")
    if d is not None and h is not None:
        g = h.groupby((h.t - pd.Timedelta("1h")).dt.floor("D") + pd.Timedelta("1D")).agg(q=("quote_volume", "sum"), c=("close", "last"), n=("close", "size"))
        j = d.set_index("t").join(g, how="inner")
        j = j[j.n == 24]
        print("days", len(j), "quote ratio p1/p50/p99", [round(float(v), 5) for v in (j.quote_volume / j.q).quantile([.01, .5, .99])],
              "close equal share", round(float((j.close == j.c).mean()), 4))
    print("== coverage ==")
    for p in sorted(OUT.iterdir()):
        files = list(p.glob("*.parquet")) if p.is_dir() else ([p] if p.suffix == ".parquet" else [])
        if not files:
            continue
        first, last, rows, stale, holes, unsorted = [], [], 0, 0, 0, 0
        for f in files:
            t = pd.read_parquet(f, columns=["t"]).t
            first.append(t.iloc[0]); last.append(t.iloc[-1]); rows += len(t)
            unsorted += int(not (t.is_monotonic_increasing and t.is_unique))
            stale += int(t.iloc[-1] < NOW - pd.Timedelta("3D"))
            step = pd.Timedelta("1h") if "hour" in p.name else pd.Timedelta("4D" if p.name.startswith("fx") else "1D")
            holes += int(((t.diff() > step)).sum()) if "premium" not in p.name else 0
        top = set(f.stem for f in files) & set(COINS[:40])
        print(f"{p.name:22s} files {len(files):4d} top40 {len(top):2d} rows {rows:8d} {min(first)} .. {max(last)} stale {stale} gaps {holes} unsorted {unsorted}")
        key = OUT / p.name / "BTC.parquet" if p.is_dir() else p
        if key.exists():
            d = pd.read_parquet(key)
            gap = d.t.diff()
            step = pd.Timedelta("1h") if "hour" in p.name else pd.Timedelta("1D")
            big = gap[gap > step]
            worst = f"worst {big.max()} ending {d.t[big.idxmax()]}" if len(big) else "none"
            print(f"    BTC/main first {d.t.iloc[0]} rows {len(d)} gaps {len(big)} {worst}; columns {list(d.columns)[:14]}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["get", "build", "check"])
    ap.add_argument("--minutes", type=float, default=90)
    ap.add_argument("--only", default=",".join(JOBS))
    ap.add_argument("--refresh", action="store_true", help="refetch finished files too (to bring data up to date)")
    a = ap.parse_args()
    REFRESH = a.refresh
    if a.what == "get":
        DEADLINE = time.monotonic() + a.minutes * 60
        names = a.only.split(",")
        # upbit_day and upbit_hour share one host limiter, so running them together stays at 5 requests a second
        with ThreadPoolExecutor(len(names)) as ex:
            list(ex.map(run_job, names))
        log("ALL DONE", {h.name: h.n for h in H.values()}, "dead:", {h.name: h.dead for h in H.values() if h.dead})
    elif a.what == "build":
        build()
        build_hour()
    else:
        check()
