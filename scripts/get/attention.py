"""Lane "attention": free daily history of how much attention small investors pay to crypto.

Usage:  python -X utf8 -I attention.py <source> [<source> ...] [--minutes N] [--refresh]
Sources: fng blockchain wiki gdelt wayback (4chan /biz/ + Bitcointalk from the Internet Archive) trends reddit
Finished files are skipped unless --refresh is given. wayback and reddit resume from what is already on disk.
Every file has t (UTC, end of the period or moment of the snapshot), known (UTC, careful) and float64 values.
No keys, no logins. No Binance API host is contacted.
"""
import gzip, html, json, os, re, sys, time, urllib.parse
from pathlib import Path
import numpy as np, pandas as pd, requests

OUT = Path("C:/opus56-lab/data/raw/attention")
UA = {"User-Agent": "opus56-lab-research/1.0"}
NOW = pd.Timestamp.now(tz="UTC")
TODAY = NOW.floor("D")
DAY = pd.Timedelta("1D")
args = sys.argv[1:]
REFRESH = "--refresh" in args
MINUTES = float(args[args.index("--minutes") + 1]) if "--minutes" in args else 30.0
DEADLINE = time.time() + 60 * MINUTES
SOURCES = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--minutes")]

S = requests.Session()
S.headers.update(UA)
LAST, DEAD = {}, set()


def log(*a):
    print(pd.Timestamp.now(tz="UTC").strftime("%H:%M:%S"), *a, flush=True)


def left():
    return DEADLINE - time.time()


def get(url, gap, params=None, tries=4, timeout=90, session=None, stop_on_403=True):
    """Polite GET: at least `gap` seconds between requests to a host, obeys Retry-After, drops a host after 403."""
    host = urllib.parse.urlparse(url).netloc
    for k in range(tries):
        if host in DEAD or left() <= 0:
            return None
        time.sleep(max(0.0, LAST.get(host, 0) + gap - time.time()))
        try:
            r = (session or S).get(url, params=params, timeout=timeout, allow_redirects=False)
        except requests.RequestException as e:
            LAST[host] = time.time()
            log("net error", host, type(e).__name__)
            time.sleep(min(10 * (k + 1), max(0, left())))
            continue
        LAST[host] = time.time()
        if r.status_code == 403 and stop_on_403:
            log("403, giving up on host", host)
            DEAD.add(host)
            return None
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("Retry-After") or r.headers.get("X-RateLimit-Reset")
            wait = float(ra) if ra and ra.replace(".", "").isdigit() else 15.0 * (k + 1)
            log(r.status_code, host, "wait", wait)
            time.sleep(min(wait, 120, max(0, left())))
            continue
        return r
    return None


def save(path, df):
    """t, known, then float64 values; sorted, unique t; write to .tmp and rename."""
    path = OUT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    df = df.copy()
    for c in ("t", "known"):
        df[c] = pd.to_datetime(df[c], utc=True).astype("datetime64[ms, UTC]")
    vals = [c for c in df.columns if c not in ("t", "known")]
    df[vals] = df[vals].astype("float64")
    df = df[["t", "known"] + vals].sort_values("t").drop_duplicates("t", keep="last").reset_index(drop=True)
    tmp = path.with_name(path.name + ".tmp")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)
    log("saved", path.relative_to(OUT).as_posix(), len(df), str(df.t.iloc[0])[:10] if len(df) else "-", str(df.t.iloc[-1])[:10] if len(df) else "-")


def have(path):
    return (OUT / path).exists() and not REFRESH


# ---------------------------------------------------------------- alternative.me Fear and Greed
def fng():
    if have("fear_greed.parquet"):
        return
    r = get("https://api.alternative.me/fng/?limit=0&format=json", 2)
    d = r.json()["data"]
    t = pd.to_datetime([int(x["timestamp"]) for x in d], unit="s", utc=True)
    # value stamped D 00:00 is published shortly after D 00:00 and describes the day before; 1 hour of margin
    save("fear_greed.parquet", pd.DataFrame({"t": t, "known": t + pd.Timedelta("1h"), "fear_greed": [float(x["value"]) for x in d]}))


# ---------------------------------------------------------------- blockchain.com charts
def blockchain():
    for chart, col in [("n-unique-addresses", "btc_unique_addresses"), ("n-transactions", "btc_transactions"),
                       ("my-wallet-n-users", "blockchain_com_wallets_total")]:
        name = f"blockchain_{chart.replace('-', '_')}.parquet"
        if have(name):
            continue
        v = {}
        for span in ("all", "1year", "60days"):                        # the "all" answer can lag by weeks
            r = get(f"https://api.blockchain.info/charts/{chart}", 8, params={"timespan": span, "sampled": "false", "format": "json"}, tries=3)
            if r is None or r.status_code != 200:
                log("blockchain failed", chart, span, None if r is None else r.status_code)
                continue
            v.update({p["x"]: p for p in r.json()["values"]})
        if not v:
            continue
        if (OUT / name).exists():                                      # never lose history when one answer fails
            for t_, y in zip(pd.read_parquet(OUT / name).t, pd.read_parquet(OUT / name)[col]):
                x_ = int((t_ - DAY).timestamp())
                v.setdefault(x_, {"x": x_, "y": y})
        v = [v[k] for k in sorted(v)]
        x = pd.to_datetime([p["x"] for p in v], unit="s", utc=True).floor("D")
        df = pd.DataFrame({"t": x + DAY, col: [p["y"] for p in v]})     # x = start of the day counted
        df["known"] = df.t + pd.Timedelta("12h")
        save(name, df[df.t <= TODAY])


# ---------------------------------------------------------------- Wikipedia page views
PAGES = {
    "en": ["Bitcoin", "Ethereum", "Cryptocurrency", "Dogecoin", "Solana_(blockchain_platform)", "XRP_Ledger", "Binance", "Coinbase",
           "Blockchain", "Non-fungible_token", "Meme_coin", "Cryptocurrency_bubble", "Cryptocurrency_exchange", "Cryptocurrency_wallet",
           "Bitcoin_halving", "Altcoin", "Stablecoin", "Kraken_(company)", "Robinhood_Markets", "MetaMask"],
    "de": ["Bitcoin", "Ethereum", "Kryptowährung", "Dogecoin"],
    "ko": ["비트코인", "이더리움", "암호화폐", "도지코인"],
    "es": ["Bitcoin", "Ethereum", "Criptomoneda", "Dogecoin"],
    "tr": ["Bitcoin", "Ethereum", "Kripto_para", "Dogecoin"],
    "ru": ["Биткойн", "Криптовалюта"],
    "ja": ["ビットコイン", "暗号通貨"],
    "fr": ["Bitcoin", "Cryptomonnaie"],
    "pt": ["Bitcoin", "Criptomoeda"],
    "vi": ["Bitcoin", "Tiền_mã_hóa"],
    "zh": ["比特币"],
}
# coin -> candidate English article (about that coin or its chain). Missing or off-topic ones are dropped.
COINS = {
    "BTC": "Bitcoin", "ETH": "Ethereum", "LINK": "Chainlink_(blockchain_oracle)", "XRP": "XRP_Ledger", "ADA": "Cardano_(blockchain_platform)",
    "DOGE": "Dogecoin", "SOL": "Solana_(blockchain_platform)", "AVAX": "Avalanche_(blockchain_platform)", "LTC": "Litecoin",
    "FIL": "Filecoin", "DOT": "Polkadot_(cryptocurrency)", "BCH": "Bitcoin_Cash", "NEAR": "NEAR_Protocol", "SHIB": "Shiba_Inu_(cryptocurrency)",
    "PEPE": "Pepe_(cryptocurrency)", "MATIC": "Polygon_(blockchain)", "ETC": "Ethereum_Classic", "SUI": "Sui_(blockchain)",
    "AAVE": "Aave", "EOS": "EOS.IO", "UNI": "Uniswap", "FTM": "Fantom_(blockchain)", "WLD": "World_(blockchain)", "ATOM": "Cosmos_(blockchain)",
    "APE": "ApeCoin", "TRX": "Tron_(blockchain)", "XLM": "Stellar_(payment_network)", "SAND": "The_Sandbox_(2012_video_game)",
    "AXS": "Axie_Infinity", "ZEC": "Zcash", "SUSHI": "SushiSwap", "ICP": "Internet_Computer", "LUNA": "Terra_(blockchain)",
    "TRUMP": "$Trump", "ALGO": "Algorand", "XTZ": "Tezos", "VET": "VeChain", "MKR": "MakerDAO", "TON": "The_Open_Network", "HBAR": "Hedera",
    "XMR": "Monero", "DASH": "Dash_(cryptocurrency)", "NEO": "NEO_(cryptocurrency)", "BSV": "Bitcoin_SV", "FTT": "FTX",
    "BNB": "Binance", "CRV": "Curve_Finance",  "ARB": "Arbitrum", "APT": "Aptos_(blockchain)",
    "DYDX": "DYdX", "ONDO": "Ondo_Finance", "HYPE": "Hyperliquid", "PUMP": "Pump.fun", "IOTA": "IOTA_(technology)",
}
START = "20150701"


WIKI_GAP = 0.9                  # seconds between requests; Wikimedia answered 429 to 8 per second


def views(lang, title):
    """Daily views (agent=user) of one title: {day: n}. {} when the title has none, None on failure."""
    u = (f"https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/{lang}.wikipedia/all-access/user/"
         f"{urllib.parse.quote(title, safe='')}/daily/{START}/{TODAY - DAY:%Y%m%d}")
    r = get(u, WIKI_GAP, tries=6, timeout=40)
    if r is None or r.status_code not in (200, 404):
        return None
    if r.status_code == 404:
        return {}
    return {i["timestamp"][:8]: i["views"] for i in r.json()["items"]}


def resolve(lang, title):
    """(current title, [redirect titles]) or None when there is no such article."""
    api = f"https://{lang}.wikipedia.org/w/api.php"
    q = {"action": "query", "titles": title.replace("_", " "), "redirects": 1, "prop": "redirects", "rdlimit": 60,
         "rdnamespace": 0, "rdprop": "title|fragment", "format": "json", "formatversion": 2}
    r = get(api, WIKI_GAP, params=q, tries=5, timeout=40)
    if r is None or r.status_code != 200:
        return None
    j = r.json()["query"]
    p = j["pages"][0]
    if p.get("missing") or p.get("invalid"):
        return None
    if any(x.get("tofragment") for x in j.get("redirects", [])):
        return None                                                     # only a section of a broader article
    return p["title"].replace(" ", "_"), [x["title"].replace(" ", "_") for x in p.get("redirects", []) if not x.get("fragment")]


def wiki_frame(total, base, n):
    days = sorted(set(base) | set(total or {}))
    d = pd.to_datetime(days, format="%Y%m%d", utc=True)
    df = pd.DataFrame({"t": d + DAY, "known": d + 2 * DAY,
                       "views_current_title": [base.get(k, np.nan) for k in days],
                       "views_all_titles": [total.get(k, np.nan) for k in days] if total is not None else np.nan,
                       "titles_summed": float(n)})
    return df[df.t <= TODAY]


def wiki_list():
    for lang, titles in PAGES.items():
        for title in titles:
            yield lang, title, f"wiki_page/{lang}_{re.sub(r'[^0-9A-Za-z_().-]', lambda m: m.group() if m.group().isalnum() else '_', title)}.parquet"
    for coin, title in COINS.items():
        yield "en", title, f"wiki_coin/{coin}.parquet"


def wiki():
    """Pass 1: the current title of every page. Pass 2: add the views of its redirect titles (old names)."""
    info_path = OUT / "wiki_titles.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() and not REFRESH else {}

    def keep():
        OUT.mkdir(parents=True, exist_ok=True)
        tmp = info_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(info, ensure_ascii=False, indent=0), encoding="utf-8")
        os.replace(tmp, info_path)

    # pages first that matter most: the coin list in priority order, then the market pages
    todo = sorted(wiki_list(), key=lambda x: (0 if x[2].startswith("wiki_page/en_") else 1 if x[2].startswith("wiki_coin/") else 2))
    for lang, title, path in todo:
        if left() <= 0:
            return
        if path in info and (info[path] is None or (OUT / path).exists()):
            continue
        res = resolve(lang, title)
        if res is None:
            if lang + "." not in DEAD:
                log("no article", lang, title)
                info[path] = None
                keep()
            continue
        base = views(lang, res[0])
        if not base:
            log("no views", lang, res[0])
            continue
        save(path, wiki_frame(base if not res[1] else None, base, 1))
        info[path] = {"lang": lang, "title": res[0], "redirects": res[1], "summed": not res[1]}
        keep()
    log("wiki pass 1 done")
    for lang, title, path in todo:
        i = info.get(path)
        if not i or i["summed"]:
            continue
        old = pd.read_parquet(OUT / path)
        base = {(t - DAY).strftime("%Y%m%d"): v for t, v in zip(old.t, old.views_current_title) if v == v}
        total, n = dict(base), 1
        for r_ in i["redirects"][:40]:
            if left() <= 0:
                return                                                  # never save a partial sum
            v = views(lang, r_)
            if v is None:
                break
            for k, x in v.items():
                total[k] = total.get(k, 0) + x
            n += 1
        else:
            save(path, wiki_frame(total, base, n))
            i["summed"] = True
            keep()
    log("wiki pass 2 done")


# ---------------------------------------------------------------- GDELT news volume and tone
QUERIES = {"bitcoin": "bitcoin", "cryptocurrency": "(cryptocurrency OR crypto)", "buy_bitcoin": '"buy bitcoin"'}
COINQ = {"ETH": "ethereum", "XRP": "xrp", "DOGE": "dogecoin", "ADA": "cardano cryptocurrency",
         "SOL": "solana", "BNB": "binance", "LINK": "chainlink cryptocurrency", "LTC": "litecoin", "SHIB": "\"shiba inu\" crypto",
         "AVAX": "avalanche cryptocurrency", "DOT": "polkadot cryptocurrency", "BCH": "\"bitcoin cash\"", "PEPE": "pepe memecoin",
         "FIL": "filecoin", "TRX": "tron cryptocurrency", "MATIC": "polygon cryptocurrency", "LUNA": "terra luna"}


def gdelt_series(query, mode):
    """GDELT asks for 5 s between requests but throttles harder at times: wait long between tries, until the time limit."""
    bad = 0
    while left() > 60 and bad < 2 and "api.gdeltproject.org" not in DEAD:
        r = get("https://api.gdeltproject.org/api/v2/doc/doc", 22, params={"query": query, "mode": mode, "format": "json",
                "startdatetime": "20170101000000", "enddatetime": f"{TODAY:%Y%m%d}000000"}, tries=1, timeout=110)
        if r is None:
            time.sleep(min(50, max(0, left())))
            continue
        try:
            j = r.json()
        except ValueError:
            log("gdelt says:", r.text[:120].replace("\n", " "))
            bad += 1
            continue
        if j.get("query_details", {}).get("date_resolution") != "day":
            log("gdelt resolution", j.get("query_details"))
            return None
        return j["timeline"][0]["data"]
    return None


def gdelt_one(query, path):
    if have(path) and pd.read_parquet(OUT / path, columns=["tone"]).tone.notna().any() or left() <= 0:
        return                                                          # a file without tone is fetched again
    vol = gdelt_series(query, "timelinevolraw")
    tone = gdelt_series(query, "timelinetone")
    if vol is None:
        log("gdelt failed", query)
        return
    idx = lambda data: pd.to_datetime([x["date"] for x in data], format="%Y%m%dT%H%M%SZ", utc=True)
    a = pd.DataFrame({"articles": [x["value"] for x in vol], "articles_all_news": [x["norm"] for x in vol]}, index=idx(vol))
    if tone is not None:
        a = a.join(pd.Series([x["value"] for x in tone], index=idx(tone), name="tone"), how="left")
    else:
        a["tone"] = np.nan
    a["share_pct"] = 100 * a.articles / a.articles_all_news.replace(0, np.nan)
    a.loc[a.articles == 0, "tone"] = np.nan
    a["t"] = a.index + DAY                                              # stamp = start of the UTC day counted
    a["known"] = a.t + pd.Timedelta("2h")
    save(path, a[a.t <= TODAY].reset_index(drop=True))


def gdelt():
    for name, q in QUERIES.items():
        gdelt_one(q, f"gdelt_{name}.parquet")
    for coin, q in COINQ.items():
        gdelt_one(q, f"gdelt_coin/{coin}.parquet")


# ---------------------------------------------------------------- Internet Archive: 4chan /biz/ and Bitcointalk
WB_GAP = 3.2


def cdx(url, **extra):
    r = get("https://web.archive.org/cdx/search/cdx", WB_GAP,
            params={"url": url, "output": "json", "filter": "statuscode:200", **extra}, tries=4, timeout=110, stop_on_403=False)
    j = r.json() if r is not None and r.status_code == 200 and r.text.strip() else []
    return [dict(zip(j[0], x)) for x in j[1:]] if j else []


def wb(ts, url):
    """Original bytes of one archived capture (bytes or None)."""
    u = f"https://web.archive.org/web/{ts}id_/{url}"
    for _ in range(3):
        r = get(u, WB_GAP, tries=3, timeout=60, stop_on_403=False)
        if r is None:
            return None
        if r.status_code in (301, 302) and "/web/" in r.headers.get("Location", ""):
            u = urllib.parse.urljoin(u, r.headers["Location"])
            continue
        if r.status_code != 200:
            return None
        b = r.content
        if b[:2] == b"\x1f\x8b":
            b = gzip.decompress(b)
        return b
    return None


def spread(items):
    """Coarse-first order, so that a run cut off by its time limit still covers the whole range."""
    out, seen, n = [], set(), len(items)
    step = 64
    while step:
        for i in range(0, n, step):
            if i not in seen:
                seen.add(i)
                out.append(items[i])
        step //= 2
    return out


def biz_save(rows):
    df = pd.DataFrame(sorted(rows.items()), columns=["t", "newest_thread_no"])
    df["t"] = pd.to_datetime(df.t, format="%Y%m%d%H%M%S", utc=True)
    df["known"] = df.t + pd.Timedelta("5min")
    df = df.sort_values("t").reset_index(drop=True)
    # post numbers only grow: drop captures that are stale copies of an older state
    df = df[df.newest_thread_no >= df.newest_thread_no.cummax()].reset_index(drop=True)
    save("biz_post_samples.parquet", df)
    if len(df) < 3:
        return
    sec = df.t.astype("datetime64[ms, UTC]").astype("int64").to_numpy() / 1000.0
    no = df.newest_thread_no.to_numpy(float)
    days = pd.date_range(df.t.iloc[0].ceil("D"), df.t.iloc[-1].floor("D"), freq="D")
    edge = days.as_unit("ms").asi8 / 1000.0
    at = np.interp(edge, sec, no)
    hi = np.searchsorted(sec, edge[1:], side="left")                    # first sample at or after the day's end
    lo = np.searchsorted(sec, edge[:-1], side="right") - 1
    out = pd.DataFrame({"t": days[1:], "known": df.t.to_numpy()[hi], "posts": np.diff(at),
                        "sample_span_days": (sec[hi] - sec[lo]) / 86400.0})
    out["known"] = pd.to_datetime(out.known, utc=True) + pd.Timedelta("5min")
    save("biz_posts_per_day.parquet", out)


def biz_iter():
    """Yields once per fetch so that the two Archive jobs can share one rate limit."""
    url = "https://a.4cdn.org/biz/threads.json"
    rows = {}
    if (OUT / "biz_post_samples.parquet").exists() and not REFRESH:
        old = pd.read_parquet(OUT / "biz_post_samples.parquet")
        rows = {t.strftime("%Y%m%d%H%M%S"): v for t, v in zip(old.t, old.newest_thread_no)}
    caps = [c["timestamp"] for c in cdx("a.4cdn.org/biz/threads.json", fl="timestamp,statuscode", collapse="timestamp:8")]
    # at most one capture per 3 days
    pick, last = [], None
    for ts in caps:
        d = pd.Timestamp(ts[:8])
        if last is None or (d - last).days >= 3:
            pick.append(ts)
            last = d
    if caps and caps[-1] not in pick:
        pick.append(caps[-1])
    # today's state from 4chan's own documented read-only API (one request per run)
    r = get("https://a.4cdn.org/biz/threads.json", 2, tries=2, timeout=40)
    if r is not None and r.status_code == 200:
        rows[pd.Timestamp.now(tz="UTC").strftime("%Y%m%d%H%M%S")] = float(max(th["no"] for page in r.json() for th in page["threads"]))
    done = {k[:8] for k in rows}
    todo = [ts for ts in spread(pick) if ts[:8] not in done]
    log("biz captures", len(caps), "chosen", len(pick), "to fetch", len(todo))
    for i, ts in enumerate(todo):
        b = wb(ts, url)
        try:
            no = max(th["no"] for page in json.loads(b) for th in page["threads"])
            rows[ts] = float(no)
        except Exception as e:
            log("biz bad capture", ts, type(e).__name__)
        if i % 20 == 19 and rows:
            biz_save(rows)
            log("biz progress", i + 1, "of", len(todo))
        yield
    if rows:
        biz_save(rows)


def cell(x):
    return float(re.sub(r"[^\d.]", "", html.unescape(re.sub(r"<[^>]+>", "", x))) or "nan")


def bt_rows(page):
    """(month rows, day rows) of one SMF 1.1 statistics page: topics, posts, members, most online, page views."""
    months, days = {}, {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, flags=re.S):
        c = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, flags=re.S)
        if len(c) not in (5, 6):
            continue
        label = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", c[0])).split())
        try:
            vals = [cell(x) for x in c[1:]]
        except ValueError:
            continue
        vals += [np.nan] * (5 - len(vals))
        if re.fullmatch(r"[A-Z][a-z]+ \d{4}", label):
            months[pd.to_datetime(label, format="%B %Y")] = vals
        elif re.fullmatch(r"\d{4}-\d\d-\d\d", label):
            days[pd.Timestamp(label)] = vals
        else:
            m = re.fullmatch(r"([A-Z][a-z]+ \d\d?),? (\d{4})", label)
            if m:
                days[pd.to_datetime(f"{m.group(1)} {m.group(2)}", format="%B %d %Y")] = vals
    return months, days


BT_COLS = ["new_topics", "new_posts", "new_members", "most_online", "page_views"]


def bt_save(name, data, unit):
    if not data:
        return
    keys = sorted(data)
    start = pd.DatetimeIndex(keys).tz_localize("UTC")
    end = start + (pd.offsets.MonthBegin(1) if unit == "month" else DAY)
    df = pd.DataFrame([data[k][0] for k in keys], columns=BT_COLS)
    df.insert(0, "known", end + 2 * DAY)
    df.insert(0, "t", end)
    df["captured_days_after_end"] = [(data[k][1] - e).total_seconds() / 86400 for k, e in zip(keys, end)]
    df.loc[df.most_online == 0, "most_online"] = np.nan
    df.loc[df.page_views == 0, "page_views"] = np.nan
    df = df[df.captured_days_after_end > 0]
    if (OUT / name).exists() and len(pd.read_parquet(OUT / name)) > len(df):
        return                                                          # a cut-off run must not shrink the file
    save(name, df)


def bt_iter():
    if have("bitcointalk_daily.parquet") and have("bitcointalk_monthly.parquet"):
        return
    if have("bitcointalk_daily.parquet") and len(pd.read_parquet(OUT / "bitcointalk_daily.parquet")) >= 2800:
        page = wb("20250120103749", "https://bitcointalk.org/index.php?action=stats")     # monthly table only
        if page:
            mm = bt_rows(page.decode("utf-8", "replace"))[0]
            at = pd.Timestamp("2025-01-20 10:37:49", tz="UTC")
            # the forum stopped keeping these statistics during December 2017: that month is partial
            bt_save("bitcointalk_monthly.parquet", {k: (v, at) for k, v in mm.items() if k < pd.Timestamp("2017-12-01")}, "month")
        return
    caps = cdx("bitcointalk.org/index.php?action=stats;expand", matchType="prefix", fl="timestamp,original")
    best = {}
    for c in caps:
        m = re.search(r"expand=(\d{6})$", c["original"])
        if m:
            best.setdefault(m.group(1), []).append((c["timestamp"], c["original"]))
    log("bitcointalk expanded-month captures for", len(best), "months")
    months, days = {}, {}

    def take(b, ts):
        mm, dd = bt_rows(b.decode("utf-8", "replace"))
        at = pd.Timestamp(ts, tz="UTC")
        for store, rows, unit in ((months, mm, pd.offsets.MonthBegin(1)), (days, dd, DAY)):
            for k, v in rows.items():
                closed = k.tz_localize("UTC") + unit < at                # period already over when captured
                if closed and (k not in store or at > store[k][1]):
                    store[k] = (v, at)
        return len(dd)

    b = wb("20250120103749", "https://bitcointalk.org/index.php?action=stats")
    if b:
        take(b, "20250120103749")
    yield
    for i, m in enumerate(spread(sorted(best))):
        first_full = pd.Timestamp(m + "01") + pd.offsets.MonthBegin(1)
        late = sorted(x for x in best[m] if pd.Timestamp(x[0]) > first_full + 2 * DAY)
        cand = (late or sorted(best[m], reverse=True))[:2]
        for ts, orig in cand:
            b = wb(ts, orig)
            yield
            if b and take(b, ts) > 0:
                break
        if i % 15 == 14:
            bt_save("bitcointalk_daily.parquet", days, "day")
            log("bitcointalk progress", i + 1, "of", len(best), "days", len(days))
    bt_save("bitcointalk_daily.parquet", days, "day")
    bt_save("bitcointalk_monthly.parquet", months, "month")


def wayback():
    jobs = [bt_iter(), biz_iter()]
    turn = 0
    while jobs and left() > 20:
        j = jobs[turn % len(jobs)]
        # biz gets three turns out of four: it covers the years that matter
        if len(jobs) == 2:
            j = jobs[0] if turn % 4 == 0 else jobs[1]
        try:
            next(j)
        except StopIteration:
            jobs.remove(j)
        turn += 1


# ---------------------------------------------------------------- Google Trends
def trends():
    s = requests.Session()
    s.headers.update(UA)
    # the site hands out an anonymous cookie on the first visit (the visit itself may answer 429)
    s.get("https://trends.google.com/trends/explore?geo=&q=bitcoin", timeout=40)
    time.sleep(8)
    end = TODAY - DAY
    jobs = []
    terms = ["bitcoin", "crypto", "buy bitcoin", "ethereum", "dogecoin"]
    for term in terms:
        jobs.append((term, "monthly", "2015-01-01", f"{end:%Y-%m-%d}"))
    for a, b in [("2022-01-01", f"{end:%Y-%m-%d}"), ("2018-07-01", "2023-06-30"), ("2015-01-01", "2019-12-31")]:
        for term in terms:
            jobs.append((term, "weekly", a, b))
    starts = pd.date_range("2019-09-01", (end - 80 * DAY).tz_localize(None), freq="180D").tz_localize("UTC")
    for term in ["bitcoin", "crypto", "buy bitcoin"]:
        for a in starts[::-1]:
            jobs.append((term, "daily", f"{a:%Y-%m-%d}", f"{min(a + 260 * DAY, end):%Y-%m-%d}"))

    def call(url, params):
        time.sleep(12)
        r = s.get(url, params=params, timeout=60)
        if r.status_code != 200:
            log("trends answered", r.status_code, "- stopping")
            return None
        return json.loads(r.text[r.text.index("{"):])

    for term, kind, a, b in jobs:
        path = f"google_trends/{term.replace(' ', '_')}__{kind}__{a}_{b}.parquet"
        if have(path):
            continue
        if left() < 40:
            return
        req = {"comparisonItem": [{"keyword": term, "geo": "", "time": f"{a} {b}"}], "category": 0, "property": ""}
        j = call("https://trends.google.com/trends/api/explore", {"hl": "en-US", "tz": "0", "req": json.dumps(req)})
        if j is None:
            return
        w = next(x for x in j["widgets"] if x["id"] == "TIMESERIES")
        d = call("https://trends.google.com/trends/api/widgetdata/multiline",
                 {"hl": "en-US", "tz": "0", "req": json.dumps(w["request"]), "token": w["token"]})
        if d is None:
            return
        pts = d["default"]["timelineData"]
        res = w["request"].get("resolution")
        t0 = pd.to_datetime([int(p["time"]) for p in pts], unit="s", utc=True)
        step = {"DAY": pd.DateOffset(days=1), "WEEK": pd.DateOffset(weeks=1), "MONTH": pd.DateOffset(months=1)}[res]
        df = pd.DataFrame({"t": t0 + step, "index_0_100": [p["value"][0] for p in pts],
                           "partial": [float(bool(p.get("isPartial"))) for p in pts]})
        df = df[(df.partial == 0) & (df.t <= TODAY)].drop(columns="partial")
        # the 0-100 scale depends on the whole window: not knowable before the window has ended
        df["known"] = np.maximum(df.t, min(pd.Timestamp(b, tz="UTC") + 4 * DAY, NOW))   # never later than this download
        log("trends", term, kind, a, b, res)
        save(path, df)


# ---------------------------------------------------------------- Reddit through the arctic-shift mirror
SUBS = ["CryptoCurrency", "Bitcoin", "ethtrader", "CryptoMoonShots", "dogecoin", "SatoshiStreetBets", "wallstreetbets",
        "BitcoinMarkets", "ethereum", "CryptoMarkets", "solana", "cardano", "Ripple", "XRP", "SHIBArmy", "pepecoin", "altcoin",
        "binance", "Coinbase", "Chainlink"]


def reddit_series(key):
    r = get("https://arctic-shift.photon-reddit.com/api/time_series", 3, params={"key": key, "precision": "day"}, tries=1, timeout=110)
    if r is None or r.status_code != 200:
        return None
    try:
        return r.json().get("data")
    except ValueError:
        return None


def reddit():
    todo = [s for s in SUBS if not have(f"reddit/{s}.parquet")]
    fails = 0
    while todo and left() > 30:
        sub = todo[0]
        parts = {}
        for kind, key in [("posts", "posts/count"), ("comments", "comments/count"), ("subscribers", "subscribers")]:
            d = reddit_series(f"r/{sub}/{key}")
            if d is None:
                break
            parts[kind] = pd.Series({pd.Timestamp(int(x["date"]), unit="s", tz="UTC"): float(x["value"]) for x in d}, dtype="float64")
        if len(parts) == 3:
            df = pd.DataFrame(parts).sort_index()
            start = df.index.floor("D")
            df["t"] = start + DAY
            df["known"] = df.t + DAY                                    # archive fills late: one full day of margin
            save(f"reddit/{sub}.parquet", df[df.t <= TODAY].reset_index(drop=True))
            todo.pop(0)
            fails = 0
        else:
            fails += 1
            log("reddit mirror not answering", sub, "attempt", fails)
            time.sleep(min(100, max(0, left() - 20)))
    log("reddit left", todo)


RUN = {"fng": fng, "blockchain": blockchain, "wiki": wiki, "gdelt": gdelt, "wayback": wayback, "trends": trends, "reddit": reddit}
if __name__ == "__main__":
    for name in SOURCES or list(RUN):
        log("=== start", name)
        try:
            RUN[name]()
        except Exception as e:
            log("FAILED", name, type(e).__name__, str(e)[:300])
        log("=== end", name)
