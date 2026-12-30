"""Downloader for lane "usretail": American small investors and on-chain gamblers. Free, keyless sources only.

usage:  python -X utf8 -I usretail.py [sections...] [--refresh] [--max-minutes N]
sections: proshares yahoo etfflows llama stables coinbase coinbase1h   (none = all)

A file that already exists is skipped; --refresh pulls it again (use it to bring the lane up to date).
Columns of every parquet: t (UTC, end of the period), known (UTC, earliest careful moment), values as float64.
"""
import io
import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

LAB = Path(r"C:\opus56-lab")
OUT = LAB / "data" / "raw" / "usretail"
UA = "opus56-lab-research/1.0"
NY = "America/New_York"

ARGS = sys.argv[1:]
REFRESH = "--refresh" in ARGS
MAXMIN = float(ARGS[ARGS.index("--max-minutes") + 1]) if "--max-minutes" in ARGS else 40.0
WANT = [a for a in ARGS if not a.startswith("--") and not a.replace(".", "").isdigit()]
T0 = time.time()
NOW = pd.Timestamp.now(tz="UTC")
FAIL = []

PROSHARES = {  # ticker: (underlying list, leverage)
    "BITO": (["BTC"], 1), "BITI": (["BTC"], -1), "BITU": (["BTC"], 2), "SBIT": (["BTC"], -2),
    "EETH": (["ETH"], 1), "ETHT": (["ETH"], 2), "SETH": (["ETH"], -1), "ETHD": (["ETH"], -2),
    "BETH": (["BTC", "ETH"], 1), "BETE": (["BTC", "ETH"], 1),
    "UXRP": (["XRP"], 2), "SLON": (["SOL"], 2),
}
YAHOO = list(PROSHARES) + (
    "BITX ETHU SOLZ SOLT XRPI XRPT "          # Volatility Shares
    "BTCL BTCZ ETU ETQ MSTU MSTZ "            # T-Rex
    "MSTX SMST CONL MSTY "                    # Defiance, GraniteShares, YieldMax
    "BTFX TXXD DOJE SSK XRPR "                # other crypto funds
    "IBIT FBTC GBTC ETHA ETHE "               # spot funds
    "MSTR COIN HOOD"                          # the retail favourite stocks
).split()

SESS = requests.Session()
SESS.headers["User-Agent"] = UA
_LAST: dict = {}
_BANNED: set = set()


def get(url, gap=0.5, tries=4, timeout=60, **kw):
    host = url.split("/")[2]
    if host in _BANNED:
        raise RuntimeError(f"{host} refused earlier (403)")
    for i in range(tries):
        wait = _LAST.get(host, 0) + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _LAST[host] = time.time()
        try:
            r = SESS.get(url, timeout=timeout, **kw)
        except requests.RequestException:
            if i == tries - 1:
                raise
            time.sleep(3 * (i + 1))
            continue
        if r.status_code == 403:
            _BANNED.add(host)
            raise RuntimeError(f"403 from {host}")
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("Retry-After", "")
            time.sleep(min(float(ra) if ra.isdigit() else 5 * (i + 1), 60))
            if i < tries - 1:
                continue
        r.raise_for_status()
        return r


def out_of_time():
    return time.time() - T0 > MAXMIN * 60


def have(path):
    return path.exists() and not REFRESH


def save(df, path):
    df = df.sort_values("t").drop_duplicates("t", keep="last").reset_index(drop=True)
    for c in df.columns:
        if c in ("t", "known"):
            df[c] = pd.to_datetime(df[c], utc=True).astype("datetime64[ms, UTC]")
        else:
            df[c] = df[c].astype("float64")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


def fail(source, why):
    FAIL.append((source, str(why)[:200]))
    print("FAIL", source, str(why)[:200], flush=True)


# ---------------------------------------------------------------- New York trading days
_CAL = None


def trading_days():
    """Actual NYSE days (from SPY on Yahoo) plus the coming weekdays."""
    global _CAL
    if _CAL is None:
        j = get("https://query1.finance.yahoo.com/v8/finance/chart/SPY?period1=1420070400&period2=%d&interval=1d"
                % int(time.time()), gap=1.0).json()["chart"]["result"][0]
        d = pd.to_datetime(j["timestamp"], unit="s", utc=True).tz_convert(NY).normalize().tz_localize(None)
        ahead = pd.bdate_range(d.max() + pd.Timedelta(days=1), periods=15)
        ahead = ahead[~(((ahead.month == 1) & (ahead.day == 1)) | ((ahead.month == 12) & (ahead.day == 25)))]
        _CAL = pd.DatetimeIndex(d.unique()).append(ahead).sort_values()
    return _CAL


def ny_at(days, hhmm):
    s = pd.DatetimeIndex(days) + pd.Timedelta(hhmm + ":00")
    return s.tz_localize(NY).tz_convert("UTC")


def next_trading_day(days):
    cal = trading_days()
    idx = cal.searchsorted(pd.DatetimeIndex(days), side="right")
    return cal[idx]


# ---------------------------------------------------------------- ProShares
def proshares():
    for tk in PROSHARES:
        p = OUT / "proshares" / f"{tk}.parquet"
        if have(p):
            continue
        try:
            txt = get(f"https://accounts.profunds.com/etfdata/ByFund/{tk}-historical_nav.csv").text
            d = pd.read_csv(io.StringIO(txt), thousands=",")
            d["day"] = pd.to_datetime(d["Date"], format="%m/%d/%Y")
            d = d.sort_values("day").reset_index(drop=True)
            so = d["Shares Outstanding (000)"].astype(float) * 1000.0
            out = pd.DataFrame({
                "t": ny_at(d.day, "16:00"),
                "known": ny_at(next_trading_day(d.day), "09:30"),
                "nav": d["NAV"].astype(float),
                "shares_out": so,
                "aum_usd": d["Assets Under Management"].astype(float),
                "shares_change": so.diff(),
                "flow_usd": so.diff() * d["NAV"].astype(float),
            })
            save(out, p)
            print("proshares", tk, len(out), str(d.day.min().date()), str(d.day.max().date()), flush=True)
        except Exception as e:
            fail(f"proshares {tk}", e)
    # per underlying: what the ProShares crypto funds took in, long and short side
    parts = {}
    for tk, (unders, lev) in PROSHARES.items():
        p = OUT / "proshares" / f"{tk}.parquet"
        if not p.exists():
            continue
        d = pd.read_parquet(p)
        for u in unders:
            w = 1.0 / len(unders)
            x = pd.DataFrame({
                "t": d.t, "known": d.known,
                "long_flow_usd": d.flow_usd * w if lev > 0 else 0.0,
                "short_flow_usd": d.flow_usd * w if lev < 0 else 0.0,
                "net_exposure_flow_usd": d.flow_usd * w * lev,
                "long_aum_usd": d.aum_usd * w if lev > 0 else 0.0,
                "short_aum_usd": d.aum_usd * w if lev < 0 else 0.0,
                "n_funds": 1.0,
            })
            parts.setdefault(u, []).append(x)
    for u, xs in parts.items():
        a = pd.concat(xs).groupby(["t", "known"], as_index=False).sum(min_count=1)
        save(a, OUT / "proshares_by_coin" / f"{u}.parquet")


# ---------------------------------------------------------------- Yahoo prices and volume
def yahoo():
    for sym in YAHOO:
        p = OUT / "yahoo_daily" / f"{sym}.parquet"
        if have(p):
            continue
        if out_of_time():
            return
        try:
            j = get("https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=0&period2=%d&interval=1d&events=split"
                    % (sym, int(time.time())), gap=1.2).json()["chart"]["result"][0]
            q = j["indicators"]["quote"][0]
            day = pd.to_datetime(j["timestamp"], unit="s", utc=True).tz_convert(NY).normalize().tz_localize(None)
            d = pd.DataFrame({k: q[k] for k in ("open", "high", "low", "close", "volume")}, dtype="float64")
            d["adj_close"] = np.array(j["indicators"]["adjclose"][0]["adjclose"], dtype="float64")
            d["dollar_volume"] = d.close * d.volume
            ratios = {pd.to_datetime(v["date"], unit="s", utc=True).tz_convert(NY).date():
                      v["numerator"] / v["denominator"] for v in j.get("events", {}).get("splits", {}).values()}
            d["split_ratio"] = [float(ratios.get(x.date(), 1.0)) for x in day]
            d["day"] = day
            d = d.dropna(subset=["close"])
            d.insert(0, "known", ny_at(d.day, "20:00"))
            d.insert(0, "t", ny_at(d.day, "16:00"))
            d = d[d.known <= pd.Timestamp.now(tz="UTC")].drop(columns="day")
            save(d, p)
            print("yahoo", sym, len(d), str(d.t.min().date()), str(d.t.max().date()), flush=True)
        except Exception as e:
            fail(f"yahoo {sym}", e)


# ---------------------------------------------------------------- spot ETF flows
def cells(row):
    return [re.sub(r"\s+", " ", re.sub("<[^>]+>", "", c)).strip()
            for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]


def money(x):
    x = x.replace(",", "").strip()
    if x in ("", "-"):
        return np.nan
    neg = x.startswith("(") and x.endswith(")")
    v = float(x.strip("()"))
    return (-v if neg else v) * 1e6


def etfflows():
    pages = {"BTC": "https://farside.co.uk/bitcoin-etf-flow-all-data/",
             "ETH": "https://farside.co.uk/ethereum-etf-flow-all-data/",
             "SOL": "https://farside.co.uk/sol/"}
    for coin, url in pages.items():
        p = OUT / "etf_flows_farside" / f"{coin}.parquet"
        if have(p):
            continue
        try:
            html = get(url, gap=3.0).text
            rows = [cells(r) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)]
            is_date = [bool(r) and bool(re.fullmatch(r"\d{2} [A-Z][a-z]{2} \d{4}", r[0])) for r in rows]
            first = is_date.index(True)
            width = len(rows[first])
            head = None
            for r in rows[:first]:
                tick = sum(bool(re.fullmatch(r"[A-Z]{3,5}", c)) for c in r)
                if tick >= 3 and len(r) >= width - 1:
                    head = r
            if head is None:
                raise ValueError("no header row found: %r" % rows[:first])
            names = (head + ["Total"] * width)[:width]
            names[-1] = "total"
            seen = {}
            for i in range(1, width):
                n = names[i] or f"col{i}"
                seen[n] = seen.get(n, 0) + 1
                names[i] = n if seen[n] == 1 else f"{n}_{seen[n]}"
            recs = []
            for r, ok in zip(rows, is_date):
                if not ok or len(r) != width:
                    continue
                vals = [money(c) for c in r[1:]]
                if np.all(np.isnan(vals[:-1])):      # holiday or a day not reported yet
                    continue
                recs.append([pd.to_datetime(r[0], format="%d %b %Y")] + vals)
            d = pd.DataFrame(recs, columns=["day"] + [("total" if n == "total" else n) + "_flow_usd" for n in names[1:]])
            out = d.drop(columns="day")
            out.insert(0, "known", ny_at(next_trading_day(d.day), "12:00"))
            out.insert(0, "t", ny_at(d.day, "16:00"))
            # the page shows the day in progress with placeholder zeros (seen in an archived copy): keep it out
            out = out[out.t + pd.Timedelta(hours=12) <= NOW]
            save(out, p)
            print("farside", coin, len(out), str(d.day.min().date()), str(d.day.max().date()), list(out.columns[2:]), flush=True)
        except Exception as e:
            fail(f"farside {coin}", e)
    ids = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL", "hyperliquid": "HYPE"}
    if not all(have(OUT / "etf_flows_llama" / f"{c}.parquet") for c in ids.values()):
        try:
            x = pd.DataFrame(get("https://etfs.llama.fi/flows").json())
            x["day"] = pd.to_datetime(x.day, utc=True).dt.tz_localize(None).dt.normalize()
            for g, d in x.groupby("gecko_id"):
                d = d.sort_values("day")
                d = d[d.day.isin(trading_days())]
                out = pd.DataFrame({"t": ny_at(d.day, "16:00"), "known": ny_at(next_trading_day(d.day), "12:00"),
                                    "total_flow_usd": d.total_flow_usd.astype(float).values})
                out = out[out.t + pd.Timedelta(hours=12) <= NOW]
                save(out, OUT / "etf_flows_llama" / f"{ids.get(g, g.upper())}.parquet")
                print("llama etf", g, len(out), flush=True)
        except Exception as e:
            fail("etfs.llama.fi/flows", e)


# ---------------------------------------------------------------- DefiLlama fees and volumes
LAG = pd.Timedelta(hours=24)  # after the day has ended: some adapters (Dune based) arrive more than a day late


def day_frame(series_by_name):
    """series_by_name: {column: [[unix_day_start, value], ...]} -> t = end of day, unfinished day dropped."""
    cols = {}
    for name, chart in series_by_name.items():
        cols[name] = pd.Series({int(a): float(b) for a, b in chart}, dtype="float64")
    d = pd.DataFrame(cols).sort_index()
    day = pd.to_datetime(d.index, unit="s", utc=True).floor("D")
    d = d.groupby(day).sum(min_count=1)
    end = d.index + pd.Timedelta(days=1)
    d.insert(0, "known", end + LAG)
    d.insert(0, "t", end)
    # a day whose careful publication time has not come yet is still being filled in by the adapters: leave it out
    return d[d.known <= NOW].reset_index(drop=True)


BOT_CATS = {"Telegram Bot": "telegram_bot", "Trading App": "trading_app", "Launchpad": "launchpad",
            "Luck Games": "luck_games", "Prediction Market": "prediction_market", "NFT Marketplace": "nft_marketplace"}
ALWAYS = ["pump.fun", "axiom", "photon", "bullx", "trojan", "banana-gun", "maestro", "moonshot.money",
          "bonk.fun-launchpad", "bonkbot", "four.meme", "gmgn", "unibot", "pumpswap", "phantom-wallet",
          "metamask-wallet", "launchlab"]


def llama():
    base = "https://api.llama.fi"
    meta_path = OUT / "llama_fees_protocols.parquet"
    try:
        ov = get(base + "/overview/fees?excludeTotalDataChart=true&excludeTotalDataChartBreakdown=true&dataType=dailyFees",
                 gap=0.5).json()["protocols"]
    except Exception as e:
        fail("llama overview/fees", e)
        ov = []
    pick = {}
    for q in ov:
        s, c = q.get("slug"), q.get("category")
        if s in ALWAYS or (c in BOT_CATS and (q.get("totalAllTime") or 0) >= (1e6 if c == "Luck Games" else 1e7)):
            pick[s] = BOT_CATS.get(c, (c or "other").lower().replace(" ", "_"))
    info = []
    for slug, cat in pick.items():
        p = OUT / "llama_fees" / f"{slug.replace('/', '_')}.parquet"
        if have(p):
            continue
        if out_of_time():
            return
        try:
            charts, listed = {}, np.nan
            for kind, col in (("dailyFees", "fees_usd"), ("dailyRevenue", "revenue_usd")):
                try:
                    j = get(f"{base}/summary/fees/{slug}?dataType={kind}", gap=0.4).json()
                    charts[col] = j.get("totalDataChart") or []
                    listed = j.get("listedAt") or listed
                except requests.HTTPError:
                    charts[col] = []
            if not charts["fees_usd"]:
                fail(f"llama fees {slug}", "empty chart")
                continue
            d = day_frame(charts)
            save(d, p)
            info.append({"slug": slug, "category": cat, "listedAt": listed})
            print("fees", slug, cat, len(d), str(d.t.min().date()), str(d.t.max().date()), flush=True)
        except Exception as e:
            fail(f"llama fees {slug}", e)
    # which protocol is in which group, and when DefiLlama first listed it (before that nobody could read it there)
    if info:
        m = pd.DataFrame(info)
        if meta_path.exists():
            m = pd.concat([pd.read_parquet(meta_path), m]).drop_duplicates("slug", keep="last")
        m["listedAt"] = pd.to_numeric(m.listedAt, errors="coerce")
        m.to_parquet(meta_path.with_suffix(".tmp"), index=False)
        os.replace(meta_path.with_suffix(".tmp"), meta_path)
    # sums by group
    if meta_path.exists():
        m = pd.read_parquet(meta_path)
        for cat, g in m.groupby("category"):
            xs = []
            for slug in g.slug:
                p = OUT / "llama_fees" / f"{slug.replace('/', '_')}.parquet"
                if p.exists():
                    xs.append(pd.read_parquet(p))
            if xs:
                a = pd.concat(xs)
                a["n_protocols"] = a.fees_usd.notna().astype(float)
                a = a.groupby(["t", "known"], as_index=False)[["fees_usd", "revenue_usd", "n_protocols"]].sum(min_count=1)
                save(a, OUT / "llama_fees_group" / f"{cat}.parquet")

    jobs = [("llama_dex_volume", "all", "/overview/dexs?excludeTotalDataChartBreakdown=true", "volume_usd")]
    for ch in ("solana", "ethereum", "base", "bsc", "arbitrum", "tron", "ton", "sui", "avalanche", "polygon", "hyperliquid"):
        jobs.append(("llama_dex_volume", ch, f"/overview/dexs/{ch}?excludeTotalDataChartBreakdown=true", "volume_usd"))
    for name, path, col in (("nft_volume", "/overview/nft-volume", "volume_usd"),
                            ("options_volume", "/overview/options", "volume_usd"),
                            ("aggregator_volume", "/overview/aggregators", "volume_usd"),
                            ("perp_open_interest", "/overview/open-interest", "open_interest_usd")):
        jobs.append(("llama_other", name, path + "?excludeTotalDataChartBreakdown=true", col))
    jobs.append(("llama_other", "fees_all_protocols",
                 "/overview/fees?excludeTotalDataChartBreakdown=true&dataType=dailyFees", "fees_usd"))
    for series, name, path, col in jobs:
        p = OUT / series / f"{name}.parquet"
        if have(p):
            continue
        if out_of_time():
            return
        try:
            j = get(base + path, gap=0.5).json()
            d = day_frame({col: j["totalDataChart"]})
            save(d, p)
            print(series, name, len(d), str(d.t.min().date()), str(d.t.max().date()), flush=True)
        except Exception as e:
            fail(f"llama {series}/{name}", e)


def stables():
    base = "https://stablecoins.llama.fi"
    jobs = [("all", "/stablecoincharts/all", None)]
    for ch in ("Ethereum", "Tron", "Solana", "BSC", "Base", "Arbitrum"):
        jobs.append((ch.lower(), f"/stablecoincharts/{ch}", None))
    jobs += [("USDT", "/stablecoincharts/all?stablecoin=1", None), ("USDC", "/stablecoincharts/all?stablecoin=2", None)]
    for name, path, _ in jobs:
        p = OUT / "stablecoin_supply" / f"{name}.parquet"
        if have(p):
            continue
        try:
            j = get(base + path, gap=1.0).json()
            val = lambda r, k: float((r.get(k) or {}).get("peggedUSD", np.nan))
            day = pd.to_datetime([int(r["date"]) for r in j], unit="s", utc=True).floor("D")
            d = pd.DataFrame({"t": day + pd.Timedelta(days=1),
                              "usd_pegged_supply": [val(r, "totalCirculating") for r in j],
                              "usd_pegged_value_usd": [val(r, "totalCirculatingUSD") for r in j]})
            d.insert(1, "known", d.t + pd.Timedelta(hours=12))
            d = d[d.t <= NOW]
            save(d, p)
            print("stables", name, len(d), str(d.t.min().date()), str(d.t.max().date()), flush=True)
        except Exception as e:
            fail(f"stablecoins {name}", e)


# ---------------------------------------------------------------- Coinbase
CB = "https://api.exchange.coinbase.com"


def cb_products():
    j = get(CB + "/products", gap=0.3).json()
    return {x["id"] for x in j}


def cb_candles(product, gran, start):
    step = pd.Timedelta(seconds=gran * 299)
    a, rows = start, []
    now = pd.Timestamp.now(tz="UTC")
    while a < now:
        b = min(a + step, now)
        j = get(f"{CB}/products/{product}/candles?granularity={gran}&start={a:%Y-%m-%dT%H:%M:%SZ}&end={b:%Y-%m-%dT%H:%M:%SZ}",
                gap=0.25).json()
        rows += j
        a = b + pd.Timedelta(seconds=gran)
    if not rows:
        return None
    d = pd.DataFrame(rows, columns=["start", "low", "high", "open", "close", "volume"]).astype("float64")
    d = d.drop_duplicates("start")
    end = pd.to_datetime(d.start, unit="s", utc=True) + pd.Timedelta(seconds=gran)
    out = pd.DataFrame({"t": end, "known": end + pd.Timedelta(minutes=15 if gran == 86400 else 5),
                        "open": d.open, "high": d.high, "low": d.low, "close": d.close,
                        "volume_coin": d.volume, "dollar_volume": d.volume * (d.high + d.low + d.close) / 3.0})
    return out[out.t <= now]


def coin_names():
    c = json.load(open(LAB / "data" / "coins.json", encoding="utf-8"))
    return [x["coin"] for x in c]


# Coinbase tickers that are another asset than the lab's coin of the same name (its JUP ended 2023-09, before Jupiter existed)
CB_OTHER_ASSET = {"JUP"}


def cb_run(sub, coins, gran, start):
    try:
        products = cb_products()
    except Exception as e:
        fail("coinbase /products", e)
        return
    miss_path = OUT / sub / "_not_on_coinbase.json"
    missing = []
    for coin in coins:
        p = OUT / sub / f"{coin}.parquet"
        if coin in CB_OTHER_ASSET or have(p):
            continue
        if out_of_time():
            print("out of time", sub, "before", coin, flush=True)
            break
        base = coin
        if f"{base}-USD" not in products and base.startswith("1000"):
            base = base[4:]
        if f"{base}-USD" not in products:
            missing.append(coin)
            continue
        try:
            d = cb_candles(f"{base}-USD", gran, pd.Timestamp(start, tz="UTC"))
            if d is None or len(d) == 0:
                missing.append(coin)
                continue
            save(d, p)
            print(sub, coin, len(d), str(d.t.min().date()), str(d.t.max().date()), flush=True)
        except Exception as e:
            fail(f"coinbase {sub} {coin}", e)
    if missing:
        miss_path.parent.mkdir(parents=True, exist_ok=True)
        miss_path.write_text(json.dumps(missing))


def coinbase():
    first = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "SHIB"]
    cb_run("coinbase_daily", first + [c for c in coin_names() if c not in first], 86400, "2015-01-01")


def coinbase1h():
    cb_run("coinbase_hourly", ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "SHIB"], 3600, "2017-08-01")


ALL = {"proshares": proshares, "yahoo": yahoo, "etfflows": etfflows, "llama": llama, "stables": stables,
       "coinbase": coinbase, "coinbase1h": coinbase1h}

if __name__ == "__main__":
    for name in (WANT or list(ALL)):
        if out_of_time():
            print("out of time before", name)
            break
        print("=== ", name, flush=True)
        try:
            ALL[name]()
        except Exception as e:
            fail(name, e)
    print("DONE in %.1f min, %d failures" % ((time.time() - T0) / 60, len(FAIL)))
    for f in FAIL:
        print("  ", f)
