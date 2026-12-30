"""Lane oldcycle: crowd measures that already existed in 2017-2020, free and keyless.

    python -X utf8 -I oldcycle.py <part> [--minutes N] [--fresh]
parts: bfxpos | usdfund | usdlent | rates | bitstamp | cftc | gbtc (after bitstamp) | deribit | bybit
Bitfinex parts need several runs or a long --minutes (one request every 8 s); each run carries on where the last one stopped.
Every part is resumable: finished files are skipped or extended, never re-fetched; files are written to .tmp and renamed.
No Binance API host is ever contacted. BitMEX (www.bitmex.com) answered 403 on 2026-12-28 and is left out.
"""
import io, sys, time, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
import requests

ROOT = Path("C:/opus56-lab/data")
OUT, TMP = ROOT / "raw" / "oldcycle", ROOT / "tmp" / "oldcycle"
DISK = Path("C:/market-store/data/raw")          # read-only: newer Bitfinex parts already downloaded
UA = {"User-Agent": "opus56-lab-research/1.0"}
FRESH = "--fresh" in sys.argv
MIN = float(sys.argv[sys.argv.index("--minutes") + 1]) if "--minutes" in sys.argv else 1.8
END_AT = time.monotonic() + MIN * 60
H = pd.Timedelta("1h")
ms = lambda t: int(pd.Timestamp(t).timestamp() * 1000)
utc = lambda x, u="ms": pd.to_datetime(x, unit=u, utc=True)
left = lambda: END_AT - time.monotonic()
NOW = pd.Timestamp.now(tz="UTC")


class Net:
    def __init__(self, gap):
        self.gap, self.next, self.s = gap, 0.0, requests.Session()
        self.s.headers.update(UA)

    def get(self, url, raw=False, tries=5):
        for k in range(tries):
            w = self.next - time.monotonic()
            if w > 0:
                time.sleep(w)
            self.next = time.monotonic() + self.gap
            try:
                r = self.s.get(url, timeout=60)
            except requests.RequestException as e:
                print("net", e, flush=True); time.sleep(3 * (k + 1)); continue
            if r.status_code == 200 and not (b"ERR_RATE" in r.content[:200] or b"ratelimit" in r.content[:200]):
                return r.content if raw else r.json()
            if r.status_code == 403:
                raise SystemExit(f"403, giving up on host: {url[:140]}")
            if r.status_code == 429 or b"ERR_RATE" in r.content[:200] or b"ratelimit" in r.content[:200]:
                w = int(r.headers.get("Retry-After") or 65) + 2
                print("slow down", w, flush=True)
                if w > left():
                    raise SystemExit("rate limited past the deadline")
                time.sleep(w); continue
            print("http", r.status_code, url[:140], r.content[:120], flush=True)
            if r.status_code in (400, 404):
                return None
            time.sleep(3 * (k + 1))
        raise SystemExit(f"gave up {url[:140]}")


def save(d, rel):
    """d has column t; sorted, unique, values float64"""
    p = OUT / (rel + ".parquet"); p.parent.mkdir(parents=True, exist_ok=True)
    d = d.drop_duplicates("t").sort_values("t").reset_index(drop=True)
    for c in d.columns:
        if c not in ("t", "known"):
            d[c] = d[c].astype("float64")
    d = d[["t", "known"] + [c for c in d.columns if c not in ("t", "known")]]
    q = p.with_suffix(".tmp"); d.to_parquet(q, index=False); q.replace(p)
    return d


def load(rel):
    p = OUT / (rel + ".parquet")
    return pd.read_parquet(p) if p.exists() and not FRESH else None


# ---------------------------------------------------------------- Bitfinex: coins held long / short on margin
BFX = {"BTC": "tBTCUSD", "ETH": "tETHUSD", "XRP": "tXRPUSD", "LTC": "tLTCUSD", "EOS": "tEOSUSD"}
POS_FIRST = pd.Timestamp("2016-11-07", tz="UTC")     # the 1m key starts 2016-11-06 21:12


def disk_series(c, side):
    parts, checks = [], ""
    a, b = DISK / "bitfinex_old" / f"{c}_{side}.parquet", DISK / "bitfinex" / f"{c}_{side}.parquet"
    a = pd.read_parquet(a).set_index("t").v if a.exists() else None
    b = pd.read_parquet(b).set_index("t").v if b.exists() else None
    if a is not None and b is not None:
        j = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
        d = (j.a / j.b - 1).abs()
        print(f"overlap {c} {side}: n={len(j)} equal={float((d < 1e-9).mean()):.3f} max_rel_diff={d.max():.2e}", flush=True)
    for s in (b, a):
        if s is not None:
            parts.append(s)
    if not parts:
        return pd.Series(dtype="float64")
    s = parts[0]
    for p in parts[1:]:
        s = s.combine_first(p)
    return s


def bfxpos():
    net = Net(8.3)                                   # 7.2 a minute, documented limit 15
    data = {}
    for c in BFX:
        old = load(f"bfx_pos/{c}")
        for side in ("long", "short"):
            s = old.set_index("t")[side].dropna() if old is not None else pd.Series(dtype="float64")
            if not len(s):
                s = disk_series(c, side)
            data[c, side] = s

    def write(c):
        d = pd.concat([data[c, "long"].rename("long"), data[c, "short"].rename("short")], axis=1).sort_index()
        d.index.name = "t"; d = d.reset_index()
        if len(d):
            d["known"] = d.t + pd.Timedelta("5min")
            save(d, f"bfx_pos/{c}")

    for c, pair in BFX.items():                      # newer end: 1h key, stamp = moment of the snapshot
        for side in ("long", "short"):
            s = data[c, side]
            if len(s) and NOW - s.index.max() < pd.Timedelta("12h"):
                continue
            a = (s.index.max() - pd.Timedelta("2D")) if len(s) else pd.Timestamp("2021-02-22", tz="UTC")
            while left() > 15:
                j = net.get(f"https://api-pub.bitfinex.com/v2/stats1/pos.size:1h:{pair}:{side}/hist?limit=10000&sort=1&start={ms(a)}")
                if not j:
                    break
                n = pd.Series([x[1] for x in j], index=utc([x[0] for x in j]), dtype="float64")
                k = pd.concat([s, n], axis=1, keys=["a", "b"]).dropna()
                if len(k):
                    d = (k.a / k.b - 1).abs()
                    print(f"tail overlap {c} {side}: n={len(k)} equal={float((d < 1e-9).mean()):.3f} max={d.max():.2e}", flush=True)
                s = s.combine_first(n); data[c, side] = s
                if len(j) < 10000:
                    break
                a = n.index.max() + H
        write(c)

    def back(c, side, stop):                          # one older chunk from the 1m key, thinned to the last value of each hour
        s = data[c, side]
        if (c, side) in dead or not len(s) or s.index.min() <= stop:
            return False
        end = s.index.min() - H
        j = net.get(f"https://api-pub.bitfinex.com/v2/stats1/pos.size:1m:{BFX[c]}:{side}/hist?limit=10000&sort=-1&end={ms(end)}")
        if not j:
            dead.add((c, side)); return False
        n = pd.Series([x[1] for x in j], index=utc([x[0] for x in j]), dtype="float64").sort_index()
        n = n.groupby(n.index.ceil("h")).last()
        data[c, side] = s.combine_first(n)
        write(c)
        print(f"{c} {side} back to {data[c, side].index.min():%Y-%m-%d} rows+{len(n)}", flush=True)
        return True

    dead = set()
    s2017 = pd.Timestamp("2017-08-01", tz="UTC")
    for coins, stop in ((["BTC"], s2017), (["ETH"], s2017), (["BTC"], POS_FIRST), (["XRP"], s2017), (["LTC"], s2017), (["EOS"], s2017), (["ETH", "XRP", "LTC", "EOS"], POS_FIRST)):
        go = True
        while go and left() > 20:
            go = False
            for c in coins:
                for side in ("long", "short"):
                    if left() > 20:
                        go = back(c, side, stop) or go
    print("DONE bfxpos", "deadline" if left() <= 20 else "complete", flush=True)


# ---------------------------------------------------------------- Bitfinex: dollars lent (funding statistics)
def usdfund():
    net = Net(8.5)
    old = load("bfx_usd_funding")
    cols = ["frr_daily", "avg_period_days", "amount", "amount_used", "below_threshold"]

    def frame(j):
        return pd.DataFrame([[x[0], (x[3] or np.nan) * 365 if x[3] is not None else np.nan, x[4], x[7], x[8], x[11] if len(x) > 11 else None] for x in j],
                            columns=["t"] + cols).assign(t=lambda d: utc(d.t))

    d = old.drop(columns="known") if old is not None else frame([])

    def keep(n):
        nonlocal d
        d = n if not len(d) else pd.concat([d, n]).drop_duplicates("t")
        return save(d.assign(known=d.t + pd.Timedelta("5min")), "bfx_usd_funding")

    # this file is the OLD part only (to April 2021); later dollars lent come from credits.size in usdlent()
    first = pd.Timestamp("2017-05-29 12:00", tz="UTC")   # the statistics start 2017-05-29; nothing older is served
    k = 0
    while left() > 15 and (not len(d) or d.t.min() > first):
        end = (d.t.min() - pd.Timedelta("1s")) if len(d) else pd.Timestamp("2021-04-20", tz="UTC")
        j = net.get(f"https://api-pub.bitfinex.com/v2/funding/stats/fUSD/hist?limit=250&end={ms(end)}")
        if not j:
            break
        keep(frame(j)); k += 1
        if k % 20 == 0:
            print("usd funding back to", d.t.min(), flush=True)
    print("DONE usdfund", d.t.min() if len(d) else None, d.t.max() if len(d) else None, "complete" if len(d) and d.t.min() <= first else "deadline", flush=True)


def usdlent():
    """one hourly series of dollars lent and in use in margin positions: funding statistics to April 2021 (stamp hh:05, moved to the whole hour
    AFTER it), then credits.size 1h (disk copy, extended to now)"""
    a = pd.read_parquet(OUT / "bfx_usd_funding.parquet").set_index("t").amount_used
    a.index = a.index.ceil("h"); a = a[~a.index.duplicated()]
    p = DISK / "bitfinex" / "usd_lent.parquet"
    b = pd.read_parquet(p).set_index("t").v if p.exists() else pd.Series(dtype="float64")
    old = load("bfx_usd_lent")
    if old is not None:
        o = old[old.t >= pd.Timestamp("2021-04-07 16:00", tz="UTC")].set_index("t").amount_used
        b = o.combine_first(b)
    net = Net(8.3); start = (b.index.max() - pd.Timedelta("2D")) if len(b) else pd.Timestamp("2021-04-07", tz="UTC")
    while left() > 12:
        j = net.get(f"https://api-pub.bitfinex.com/v2/stats1/credits.size:1h:fUSD/hist?limit=10000&sort=1&start={ms(start)}")
        if not j:
            break
        n = pd.Series([x[1] for x in j], index=utc([x[0] for x in j]), dtype="float64")
        b = b.combine_first(n)
        if len(j) < 10000:
            break
        start = n.index.max() + H
    k = pd.concat([a, b], axis=1, keys=["a", "b"], sort=True).dropna()
    if len(k):
        d = (k.a / k.b - 1).abs()
        print(f"usd lent overlap: n={len(k)} median diff={d.median():.2e} max={d.max():.2e}", flush=True)
    v = b.combine_first(a)
    d = save(pd.DataFrame({"t": v.index, "known": v.index + pd.Timedelta("10min"), "amount_used": v.values}), "bfx_usd_lent")
    print("usd lent", len(d), d.t.min(), d.t.max(), flush=True)


def rates():
    """daily funding candles (price of borrowed dollars / coins); candle stamp = start of the day"""
    net = Net(5.0)
    for name, key in (("bfx_rate_usd_p2", "fUSD:p2"), ("bfx_rate_usd_a30", "fUSD:a30:p2:p30"), ("bfx_rate_btc_a30", "fBTC:a30:p2:p30"), ("bfx_rate_eth_a30", "fETH:a30:p2:p30")):
        if load(name) is not None:
            continue
        j = net.get(f"https://api-pub.bitfinex.com/v2/candles/trade:1D:{key}/hist?limit=10000&sort=1&start=1262304000000")
        d = pd.DataFrame(j, columns=["mts", "open", "close", "high", "low", "volume"])
        d["t"] = utc(d.mts) + pd.Timedelta("1D"); d = d[d.t <= NOW].drop(columns="mts")
        d["known"] = d.t + pd.Timedelta("10min")
        d = save(d, name)
        print(name, len(d), d.t.min(), d.t.max(), flush=True)


# ---------------------------------------------------------------- Bitstamp hourly candles
def bitstamp():
    net = Net(0.4)
    for c, start in (("BTC", "2015-01-01"), ("ETH", "2017-08-01"), ("XRP", "2017-01-01"), ("LTC", "2017-01-01")):
        old = load(f"bitstamp_1h/{c}")
        d = old.drop(columns="known") if old is not None else None
        a = int((d.t.max() if d is not None else pd.Timestamp(start, tz="UTC")).timestamp())
        rows = []
        while a < NOW.timestamp() - 3600 and left() > 10:
            j = net.get(f"https://www.bitstamp.net/api/v2/ohlc/{c.lower()}usd/?step=3600&limit=1000&start={a}")
            o = (j or {}).get("data", {}).get("ohlc") or []
            if not o:
                a += 1000 * 3600; continue
            rows += o
            last = int(o[-1]["timestamp"])
            if last + 1 <= a:
                break
            a = last + 1
        if rows:
            n = pd.DataFrame(rows)
            n["t"] = utc(n.timestamp.astype("int64"), "s") + H          # source stamp = start of the hour
            n = n[n.t <= NOW][["t", "open", "high", "low", "close", "volume"]]
            d = n if d is None else pd.concat([d, n])
        d = save(d.assign(known=d.t + pd.Timedelta("2min")), f"bitstamp_1h/{c}")
        print(c, len(d), d.t.min(), d.t.max(), "" if NOW - d.t.max() < 3 * H else "INCOMPLETE", flush=True)


# ---------------------------------------------------------------- CFTC: small (non-reportable) traders in crypto futures
# US federal holidays plus the extra closures; a holiday from Wednesday to Friday of the release week moves the release
EXTRA = ["2018-12-05", "2018-12-24", "2019-12-24", "2020-12-24", "2024-12-24", "2025-01-09", "2025-12-24", "2025-12-26", "2026-12-24"]
# real release days after interruptions, from cftc.gov (press release 7864-19 and the historical special announcements)
REAL = {"2018-12-24": "2019-02-01", "2018-12-31": "2019-02-05", "2019-01-08": "2019-02-08", "2019-01-15": "2019-02-12", "2019-01-22": "2019-02-15", "2019-01-29": "2019-02-19",
        "2019-02-05": "2019-02-22", "2019-02-12": "2019-02-26", "2019-02-19": "2019-03-01", "2019-02-26": "2019-03-05", "2019-03-05": "2019-03-08",
        "2023-01-31": "2023-02-24", "2023-02-07": "2023-03-03", "2023-02-14": "2023-03-08", "2023-02-21": "2023-03-10", "2023-02-28": "2023-03-14", "2023-03-07": "2023-03-16", "2023-03-14": "2023-03-21",
        "2025-09-30": "2025-11-19", "2025-10-07": "2025-11-21", "2025-10-14": "2025-11-25", "2025-10-21": "2025-12-02", "2025-10-28": "2025-12-05", "2025-11-04": "2025-12-09", "2025-11-10": "2025-12-10",
        "2025-11-18": "2025-12-12", "2025-11-25": "2025-12-15", "2025-12-02": "2025-12-17", "2025-12-09": "2025-12-19", "2025-12-16": "2025-12-23", "2025-12-23": "2025-12-29"}


def release_day(day, hol):
    k = day.strftime("%Y-%m-%d")
    if k in REAL:
        return pd.Timestamp(REAL[k])
    mon = day - pd.Timedelta(days=day.day_of_week)
    fri = mon + pd.Timedelta(days=4)
    # from December 2026 (cftc.gov release schedule): Monday's positions come out Wednesday, Wednesday's on Friday
    if day >= pd.Timestamp("2026-12-14") and day.day_of_week == 0:
        r = mon + pd.Timedelta(days=2)
        return r + pd.Timedelta(days=2) if any(mon + pd.Timedelta(days=i) in hol for i in (0, 1, 2)) else r
    if day >= pd.Timestamp("2026-12-14") and day.day_of_week == 2:
        if any(mon + pd.Timedelta(days=i) in hol for i in (3, 4)):
            r = mon + pd.Timedelta(days=7)
            while r in hol:
                r += pd.Timedelta(days=1)
            return r
        return fri
    if any(mon + pd.Timedelta(days=i) in hol for i in (2, 3, 4)):
        r = fri + pd.Timedelta(days=3)
        while r in hol:
            r += pd.Timedelta(days=1)
        return r
    return fri


def cftc():
    from pandas.tseries.holiday import USFederalHolidayCalendar
    hol = set(USFederalHolidayCalendar().holidays("2017-01-01", "2027-12-31")) | {pd.Timestamp(x) for x in EXTRA}
    net = Net(2.0)
    zdir = TMP / "cftc"; zdir.mkdir(parents=True, exist_ok=True)
    pat = r"BITCOIN|\bETHER\b|SOLANA|\bSOL\b|\bXRP\b|CARDANO|CHAINLINK|LITECOIN|DOGECOIN|AVALANCHE|POLKADOT|HEDERA|SHIBA|STELLAR|\bSUI\b"
    for kind, url in (("legacy", "https://www.cftc.gov/files/dea/history/deacot{y}.zip"), ("tff", "https://www.cftc.gov/files/dea/history/fut_fin_txt_{y}.zip")):
        frames = []
        for y in range(2017, NOW.year + 1):
            p = zdir / f"{kind}{y}.zip"
            if not p.exists() or y == NOW.year:
                b = net.get(url.format(y=y), raw=True)
                if not b:
                    print("missing", kind, y); continue
                p.write_bytes(b)
            with zipfile.ZipFile(p) as z:
                x = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), low_memory=False, dtype=str)
            x.columns = [c.strip().lower().replace(" ", "_").replace("-", "_").replace("(", "").replace(")", "") for c in x.columns]
            x = x[x.market_and_exchange_names.str.upper().str.contains(pat, regex=True)]
            frames.append(x)
        x = pd.concat(frames, ignore_index=True)
        dc = next(c for c in x.columns if c.endswith("yyyy_mm_dd"))
        x["day"] = pd.to_datetime(x[dc].str.strip())
        num = lambda c: pd.to_numeric(x[c].str.replace(",", "").str.strip(), errors="coerce")
        if kind == "legacy":
            m = {"open_interest": "open_interest_all", "nonrept_long": "nonreportable_positions_long_all", "nonrept_short": "nonreportable_positions_short_all",
                 "noncomm_long": "noncommercial_positions_long_all", "noncomm_short": "noncommercial_positions_short_all", "noncomm_spread": "noncommercial_positions_spreading_all",
                 "comm_long": "commercial_positions_long_all", "comm_short": "commercial_positions_short_all", "traders_total": "traders_total_all"}
        else:
            m = {"open_interest": "open_interest_all", "nonrept_long": "nonrept_positions_long_all", "nonrept_short": "nonrept_positions_short_all",
                 "lev_long": "lev_money_positions_long_all", "lev_short": "lev_money_positions_short_all", "asset_mgr_long": "asset_mgr_positions_long_all", "asset_mgr_short": "asset_mgr_positions_short_all",
                 "dealer_long": "dealer_positions_long_all", "dealer_short": "dealer_positions_short_all", "other_long": "other_rept_positions_long_all", "other_short": "other_rept_positions_short_all",
                 "traders_total": "traders_tot_all"}
        miss = [v for v in m.values() if v not in x.columns]
        if miss:
            print("columns missing", miss, list(x.columns)[:40]); return
        v = pd.DataFrame({k: num(c) for k, c in m.items()})
        v["code"] = x.cftc_contract_market_code.str.strip(); v["name"] = x.market_and_exchange_names.str.strip(); v["day"] = x.day
        for code, g in v.groupby("code"):
            g = g.sort_values("day").drop_duplicates("day")
            nm = g.name.iloc[-1].upper()
            left_, _, exch = nm.rpartition(" - ")
            slug = "".join(ch if ch.isalnum() else "_" for ch in left_).strip("_").lower() + "_" + {"CHICAGO MERCANTILE EXCHANGE": "cme", "CBOE FUTURES EXCHANGE": "cboe", "COINBASE DERIVATIVES, LLC": "coinbase", "LMX LABS, LLC": "lmx"}.get(exch.strip(), "".join(ch for ch in exch if ch.isalpha())[:10].lower())
            t = (g.day + pd.Timedelta(hours=17)).dt.tz_localize("America/New_York").dt.tz_convert("UTC")
            rel = pd.Series([release_day(d, hol) for d in g.day], index=g.index)
            known = (rel + pd.Timedelta(hours=16)).dt.tz_localize("America/New_York").dt.tz_convert("UTC")
            d = g.drop(columns=["code", "name", "day"]).assign(t=t, known=known)
            save(d, f"cftc_{kind}/{slug}_{code}")
            print(kind, slug, code, len(d), str(g.day.min())[:10], str(g.day.max())[:10], "last known", known.iloc[-1], "|", nm, flush=True)


# ---------------------------------------------------------------- Grayscale Bitcoin Trust premium
def gbtc():
    """price: Yahoo chart API; bitcoin per share: SEC XBRL (bitcoin held / shares, quarter ends from 2017-12-31) carried forward by the daily fee;
    bitcoin price: the Bitstamp hour that ends at the stock close"""
    net = Net(1.5)
    j = net.get(f"https://query1.finance.yahoo.com/v8/finance/chart/GBTC?period1=1430438400&period2={int(NOW.timestamp())}&interval=1d&events=split")["chart"]["result"][0]
    q = pd.DataFrame(j["indicators"]["quote"][0], index=utc(j["timestamp"], "s")).dropna(subset=["close"])
    day = q.index.tz_convert("America/New_York").normalize().tz_localize(None)
    f = net.get("https://data.sec.gov/api/xbrl/companyfacts/CIK0001588489.json")["facts"]["us-gaap"]

    def item(k):
        x = pd.DataFrame(list(f[k]["units"].values())[0]).sort_values(["end", "filed"]).drop_duplicates("end", keep="last")
        return pd.Series(x.val.values, index=pd.to_datetime(x.end), dtype="float64")

    anchor = (item("InvestmentOwnedBalanceContracts") / item("SharesOutstanding")).dropna().sort_index()
    spin = pd.Timestamp("2024-07-30")                # first day the price is without the Mini Trust spin-off
    etf = pd.Timestamp("2024-01-11")                 # fee 2.0% a year before, 1.5% from here

    def decay(a, b):                                 # factor of bitcoin per share from the end of day a to the end of day b
        sign = 1
        if b < a:
            a, b, sign = b, a, -1
        n2 = max((min(b, etf) - a).days, 0); n15 = (b - a).days - n2
        return ((1 - 0.02 / 365) ** n2 * (1 - 0.015 / 365) ** n15) ** sign

    for x, y in zip(anchor.index[:-1], anchor.index[1:]):
        if not (x < spin <= y):
            e = anchor[x] * decay(x, y) / anchor[y] - 1
            if abs(e) > 2e-4:
                print(f"anchor check {x.date()} -> {y.date()}: error {e:.2e}")
    first_after = anchor.index[anchor.index >= spin][0]

    def bps(d):
        prev = anchor.index[anchor.index <= d]
        if not len(prev):
            return anchor.iloc[0] * decay(anchor.index[0], d)          # before 2017-12-31: the fee run backwards
        if d >= spin and prev[-1] < spin:
            return anchor[first_after] * decay(first_after, d)
        return anchor[prev[-1]] * decay(prev[-1], d)

    b = pd.read_parquet(OUT / "bitstamp_1h" / "BTC.parquet").set_index("t").close
    early = {d for d in day if (d.month == 11 and d.dayofweek == 4 and 23 <= d.day <= 29) or (d.month == 12 and d.day == 24) or (d.month == 7 and d.day == 3)}
    t = pd.DatetimeIndex([d + pd.Timedelta(hours=13 if d in early else 16) for d in day]).tz_localize("America/New_York").tz_convert("UTC")
    # Yahoo rewrote every price before the spin-off by this factor (with it the old prices are whole cents again)
    close = np.where(day < spin, q.close.values / 0.903342, q.close.values)
    d = pd.DataFrame({"t": t, "gbtc_close_usd": close, "btc_per_share": [bps(x) for x in day], "btc_usd": b.reindex(t, method="ffill").values, "volume_shares": q.volume.values})
    d["premium"] = d.gbtc_close_usd / (d.btc_per_share * d.btc_usd) - 1
    d["known"] = d.t + H
    d = save(d[d.known <= NOW], "gbtc_premium")
    print("gbtc", len(d), d.t.min(), d.t.max(), "premium min/med/max", d.premium.min().round(3), d.premium.median().round(3), d.premium.max().round(3), flush=True)
    s_ = d.set_index("t").premium
    print(s_.resample("YE").mean().round(3).to_dict())
    print(s_.loc["2024-07-24":"2024-08-05"].round(4).to_string())


# ---------------------------------------------------------------- Deribit hourly funding (substitute witness, 2019-)
def deribit():
    net = Net(0.3)
    for c in ("BTC", "ETH"):
        old = load(f"deribit_funding/{c}")
        d = old.drop(columns="known") if old is not None else None
        a = d.t.max() if d is not None else pd.Timestamp("2019-01-01", tz="UTC")
        rows = []
        while a < NOW - H and left() > 10:
            b = a + pd.Timedelta("30D")
            j = net.get(f"https://www.deribit.com/api/v2/public/get_funding_rate_history?instrument_name={c}-PERPETUAL&start_timestamp={ms(a)}&end_timestamp={ms(b)}")
            rows += (j or {}).get("result") or []
            a = b
        if rows:
            n = pd.DataFrame(rows)
            n = pd.DataFrame({"t": utc(n.timestamp), "funding_1h": n.interest_1h, "funding_8h": n.interest_8h, "index_price": n.index_price})
            d = n if d is None else pd.concat([d, n])
        if d is None:
            print(c, "deadline, nothing yet"); continue
        d = d[d.t <= NOW]
        d = save(d.assign(known=d.t + pd.Timedelta("5min")), f"deribit_funding/{c}")
        print(c, len(d), d.t.min(), d.t.max(), "" if NOW - d.t.max() < 3 * H else "INCOMPLETE", flush=True)


# ---------------------------------------------------------------- Bybit inverse perpetual funding (substitute witness, late 2018-)
def bybit():
    net = Net(0.25)
    for c in ("BTC", "ETH", "XRP", "EOS"):
        old = load(f"bybit_inverse_funding/{c}")
        d = old.drop(columns="known") if old is not None else None
        floor = d.t.max() if d is not None else pd.Timestamp("2018-01-01", tz="UTC")
        end, rows = NOW, []
        while left() > 10 and end > floor:
            j = net.get(f"https://api.bybit.com/v5/market/funding/history?category=inverse&symbol={c}USD&limit=200&endTime={ms(end)}")
            l = ((j or {}).get("result") or {}).get("list") or []
            if not l:
                break
            rows += [(int(x["fundingRateTimestamp"]), float(x["fundingRate"])) for x in l]
            end = utc(min(int(x["fundingRateTimestamp"]) for x in l)) - pd.Timedelta("1s")
        complete = left() > 10
        if rows and complete:
            n = pd.DataFrame(rows, columns=["t", "funding_rate"]); n["t"] = utc(n.t)
            d = n if d is None else pd.concat([d, n])
        if d is not None:
            d = save(d.assign(known=d.t + pd.Timedelta("5min")), f"bybit_inverse_funding/{c}")
            print(c, len(d), d.t.min(), d.t.max(), flush=True)
        if not complete:
            print(c, "deadline"); break


if __name__ == "__main__":
    TMP.mkdir(parents=True, exist_ok=True)
    {"bfxpos": bfxpos, "usdfund": usdfund, "usdlent": usdlent, "rates": rates, "bitstamp": bitstamp, "cftc": cftc, "gbtc": gbtc, "deribit": deribit, "bybit": bybit}[sys.argv[1]]()
