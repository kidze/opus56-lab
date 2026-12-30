"""Lane bybit: free public history from https://api.bybit.com/v5/market (no key).

    python -X utf8 -I scripts/get/bybit.py                  fetch what is missing (finished files are skipped)
    python -X utf8 -I scripts/get/bybit.py --update         also extend finished files to the newest hour
    options: --minutes N (stop cleanly after N minutes; rerun to resume)

Output data/raw/bybit/<series>/<COIN>.parquet with columns t, known, values (float64), sorted, no duplicates.
  account_ratio, account_ratio_inverse   long_acct_share, short_acct_share
  open_interest, open_interest_inverse   open_interest, open_interest_single (linear: contract base units; inverse: USD)
  funding, funding_inverse               funding_rate (t = settlement moment)
Stamps: ratio and open interest rows stamped t are snapshots taken at t; known = t + 5 minutes. Funding known = t + 1 minute.
Every run ends by dropping rows that are not readings (see clean()).
"""
import argparse, asyncio, json, sys, time
from pathlib import Path

import aiohttp
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "raw" / "bybit"
TMP = ROOT / "data" / "tmp" / "bybit"
OLD = Path("C:/market-store/data/raw/bybit")          # linear account ratio 1h already on disk (read only)
API = "https://api.bybit.com/v5/market/"
H = 3_600_000
FLOOR = int(pd.Timestamp("2020-07-01", tz="UTC").value // 10**6)
FUND_FLOOR = int(pd.Timestamp("2018-11-01", tz="UTC").value // 10**6)
RATE = 18.0                                              # requests a second (task limit 25, Bybit allows 120)
N_COINS_OI = 80

ALIAS = {"1000SHIBUSDT": ["SHIB1000USDT"], "PUMPUSDT": ["PUMPFUNUSDT"], "NEIROUSDT": ["NEIROCTOUSDT"],
         "1MBABYDOGEUSDT": ["1000000BABYDOGEUSDT"], "1000XECUSDT": ["1000XECUSDT", "XECUSDT"],
         "RONINUSDT": ["RONINUSDT", "RONUSDT"], "1000SATSUSDT": ["SATSUSDT", "1000SATSUSDT", "10000SATSUSDT"],
         "1000RATSUSDT": ["1000RATSUSDT", "RATSUSDT"], "TURBOUSDT": ["1000TURBOUSDT"], "TSTUSDT": ["TSTBSCUSDT"],
         "LAYERUSDT": ["SOLAYERUSDT"]}
ALIAS["NEIROUSDT"] = ["1000NEIROCTOUSDT"]


# contracts Bybit served rows for before they opened (values frozen at 1/2, 2/3 ... until the first funding)
PRELAUNCH = {"AXSUSDT": "2021-08-31", "THETAUSDT": "2021-08-31", "TRXUSDT": "2021-08-31", "XLMUSDT": "2021-08-31",
             "COMPUSDT": "2021-08-31"}


def clean(series, sym, d, info):
    """drops rows that are not readings: placeholders (share 0 or 1, open interest 0), rows after the contract's
    delivery (frozen or zero), pre-launch test rows, and a 1970 stamp in one funding answer"""
    keep = d.t >= pd.Timestamp("2018-01-01", tz="UTC")
    if series.startswith("account_ratio"):
        keep &= (d.long_acct_share > 0) & (d.long_acct_share < 1) & (d.short_acct_share > 0) & (d.short_acct_share < 1)
    if series.startswith("open_interest"):
        keep &= d.open_interest > 0
    if sym in PRELAUNCH and not series.startswith("funding"):
        keep &= d.t >= pd.Timestamp(PRELAUNCH[sym], tz="UTC")
    x = info.get(sym)
    if x and x["status"] != "Trading" and int(x.get("deliveryTime") or 0) > 0:
        keep &= d.t <= pd.Timestamp(int(x["deliveryTime"]), unit="ms", tz="UTC")
    return d[keep].reset_index(drop=True)


class Stop(Exception):
    pass


class Net:
    def __init__(self, session, minutes):
        self.s, self.next, self.lock = session, 0.0, asyncio.Lock()
        self.deadline, self.n, self.dead = time.time() + 60 * minutes, 0, None

    async def get(self, path):
        for attempt in range(6):
            if self.dead:
                raise Stop(self.dead)
            if time.time() > self.deadline:
                raise Stop("time limit")
            async with self.lock:
                now = time.monotonic()
                self.next = max(self.next + 1 / RATE, now)
                wait = self.next - now
            await asyncio.sleep(wait)
            self.n += 1
            try:
                async with self.s.get(API + path, timeout=aiohttp.ClientTimeout(total=25)) as r:
                    if r.status == 403:
                        self.dead = "HTTP 403: giving up on the host"
                        raise Stop(self.dead)
                    if r.status == 429:
                        await asyncio.sleep(float(r.headers.get("Retry-After", 10)))
                        continue
                    if r.status != 200:
                        await asyncio.sleep(2 + 2 * attempt)
                        continue
                    j = await r.json(content_type=None)
            except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError):
                await asyncio.sleep(2 + 2 * attempt)
                continue
            if j.get("retCode") == 0:
                return j["result"]
            if j.get("retCode") == 10006:                # rate limit
                await asyncio.sleep(5)
                continue
            return {"list": [], "err": f"{j.get('retCode')} {j.get('retMsg')}"}
        raise RuntimeError(f"no answer after retries: {path}")


def windows(a, b, rows):
    """[a, b] in ms cut in pieces of `rows` hours"""
    while a <= b:
        e = min(a + rows * H - 1, b)
        yield a, e
        a = e + 1


async def hourly(net, endpoint, cat, sym, a, b, errors):
    """every hourly row with a <= stamp <= b, asked in explicit windows (holes and delisted symbols need no guessing)"""
    ratio = endpoint == "account-ratio"
    size, per = (500, "period") if ratio else (200, "intervalTime")

    async def one(x, y):
        r = await net.get(f"{endpoint}?category={cat}&symbol={sym}&{per}=1h&limit={size}&startTime={x}&endTime={y}")
        if r.get("err"):
            errors[sym] = r["err"]
        return r.get("list") or []

    got = await asyncio.gather(*(one(x, y) for x, y in windows(a, b, size)))
    rows = [q for part in got for q in part]
    if ratio:
        d = pd.DataFrame([(int(q["timestamp"]), float(q["buyRatio"]), float(q["sellRatio"])) for q in rows],
                         columns=["ms", "long_acct_share", "short_acct_share"])
    else:
        d = pd.DataFrame([(int(q["timestamp"]), float(q["openInterest"]), float(q.get("singleOpenInterest") or "nan"))
                          for q in rows], columns=["ms", "open_interest", "open_interest_single"])
    return finish(d, 5)


def finish(d, lag_min):
    t = pd.to_datetime(d.pop("ms"), unit="ms", utc=True).astype("datetime64[ms, UTC]")
    d.insert(0, "known", t + pd.Timedelta(minutes=lag_min))
    d.insert(0, "t", t)
    return d.drop_duplicates("t", keep="last").sort_values("t").reset_index(drop=True)


def save(d, series, name):
    p = OUT / series / f"{name}.parquet"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".parquet.tmp")
    d.to_parquet(tmp, index=False)
    tmp.replace(p)


def read(series, name):
    p = OUT / series / f"{name}.parquet"
    return pd.read_parquet(p) if p.exists() else None


def ms(t):
    return int(pd.Timestamp(t).value // 10**6) if not isinstance(t, pd.Timestamp) else int(t.timestamp() * 1000)


def span(info, sym, now):
    """life of a contract from instruments-info: (first ms to ask, last ms to ask)"""
    x = info.get(sym)
    if x is None:
        return FLOOR, now
    a = max(FLOOR, int(x.get("launchTime") or 0) - 45 * 24 * H)
    end = int(x.get("deliveryTime") or 0)
    b = min(now, end + 3 * 24 * H) if x["status"] != "Trading" and end > 0 else now
    return a, b


async def ratio_linear(net, coin, symbol, info, now, update, rep):
    """join the file already on disk with the newest days; coins not on disk are fetched whole"""
    have = read("account_ratio", coin)
    if have is not None and not update:
        return
    errors = {}
    old_p = OLD / f"{symbol}.parquet"
    base, sym = None, None
    if have is not None:
        base, sym = have, rep["sym"].get(f"account_ratio/{coin}")
    if old_p.exists():
        o = pd.read_parquet(old_p)
        sym = str(o.sym.iloc[-1])
        if base is None:
            x = o.reset_index()
            d = pd.DataFrame({"ms": [ms(v) for v in x.t], "long_acct_share": x.buy.astype(float),
                              "short_acct_share": x.sell.astype(float)})
            base = finish(d, 5)
    if base is None:                                     # not on disk: whole history
        for sym in ALIAS.get(symbol, [symbol]):
            if sym not in info and sym != symbol:
                continue
            a, b = span(info, sym, now)
            d = await hourly(net, "account-ratio", "linear", sym, a, b, errors)
            if len(d):
                save(d, "account_ratio", coin)
                rep["sym"][f"account_ratio/{coin}"] = sym
                rep["overlap"][coin] = {"source": "api only", "sym": sym, "rows": len(d)}
                return
        rep["empty"][f"account_ratio/{coin}"] = errors or "no rows"
        return
    sym = sym or next((x for x in ALIAS.get(symbol, [symbol]) if x in info), symbol)
    parts = [base]
    a, b = span(info, sym, now)
    last, first = ms(base.t.iloc[-1]), ms(base.t.iloc[0])
    tail = await hourly(net, "account-ratio", "linear", sym, last - 168 * H, max(last, b), errors)
    both = base.merge(tail, on="t", suffixes=("", "_new"))
    bad = both[((both.long_acct_share - both.long_acct_share_new).abs() > 1e-9) |
               ((both.short_acct_share - both.short_acct_share_new).abs() > 1e-9)]
    info_row = {"source": "disk + api", "sym": sym, "overlap": len(both), "differ": len(bad),
                "added": int((tail.t > base.t.iloc[-1]).sum()) if len(tail) else 0}
    parts.append(tail)
    # holes of the stored file, and any days before its first row, are asked again
    step = base.t.diff()
    holes = [(ms(base.t.iloc[i - 1]) + H, ms(base.t.iloc[i]) - H) for i in step.index[step > pd.Timedelta("1h")]]
    if first - a > 45 * 24 * H + H or sym not in info:
        holes.append((a, first - H))
    filled = 0
    for x, y in holes:
        if y >= x:
            d = await hourly(net, "account-ratio", "linear", sym, x, y, errors)
            filled += len(d)
            parts.append(d)
    info_row.update(holes_asked=len(holes), holes_rows_found=filled)
    d = pd.concat([p for p in parts if len(p)]).drop_duplicates("t", keep="last").sort_values("t").reset_index(drop=True)
    save(d, "account_ratio", coin)
    rep["sym"][f"account_ratio/{coin}"] = sym
    rep["overlap"][coin] = info_row


async def plain(net, series, endpoint, cat, sym, name, info, now, update, rep):
    have = read(series, name)
    if have is not None and not update:
        return
    errors = {}
    a, b = span(info, sym, now)
    if have is not None:
        a = max(a, ms(have.t.iloc[-1]) - 72 * H)
    d = await hourly(net, endpoint, cat, sym, a, max(a, b), errors)
    if have is not None:
        d = pd.concat([have, d]).drop_duplicates("t", keep="last").sort_values("t").reset_index(drop=True)
    if len(d):
        save(d, series, name)
        rep["sym"][f"{series}/{name}"] = sym
    else:
        rep["empty"][f"{series}/{name}"] = errors or "no rows"


async def funding(net, series, cat, sym, name, info, now, update, rep):
    have = read(series, name)
    if have is not None and not update:
        return
    stop_at = ms(have.t.iloc[-1]) - 72 * H if have is not None else FUND_FLOOR
    x = info.get(sym)
    end = span(info, sym, now)[1] if x else now
    rows = {}
    while end > stop_at:
        r = await net.get(f"funding/history?category={cat}&symbol={sym}&limit=200&endTime={end}")
        l = r.get("list") or []
        for q in l:
            rows[int(q["fundingRateTimestamp"])] = float(q["fundingRate"])
        if not l:
            break
        new_end = min(int(q["fundingRateTimestamp"]) for q in l) - 1
        if new_end >= end:
            break
        end = new_end
    if not rows:
        if have is None:
            rep["empty"][f"{series}/{name}"] = "no rows"
        return
    d = finish(pd.DataFrame({"ms": list(rows), "funding_rate": list(rows.values())}), 1)
    if have is not None:
        d = pd.concat([have, d]).drop_duplicates("t", keep="last").sort_values("t").reset_index(drop=True)
    save(d, series, name)
    rep["sym"][f"{series}/{name}"] = sym


async def instruments(net, cat):
    out = {}
    for status in ("Closed", "Trading"):                 # Trading last, so a relisted symbol counts as alive
        cur = ""
        while True:
            r = await net.get(f"instruments-info?category={cat}&limit=1000&status={status}" + (f"&cursor={cur}" if cur else ""))
            for q in r.get("list") or []:
                out[q["symbol"]] = q
            cur = r.get("nextPageCursor", "")
            if not cur:
                break
    return out


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--minutes", type=float, default=45)
    arg = ap.parse_args()
    TMP.mkdir(parents=True, exist_ok=True)
    coins = json.loads((ROOT / "data" / "coins.json").read_text(encoding="utf-8"))
    rp = TMP / "report.json"
    rep = json.loads(rp.read_text(encoding="utf-8")) if rp.exists() else {"sym": {}, "overlap": {}, "empty": {}, "failed": {}}
    rep["failed"] = {}
    now = int(time.time() * 1000) - 10 * 60_000
    async with aiohttp.ClientSession(headers={"User-Agent": "opus56-lab-research/1.0"}) as s:
        net = Net(s, arg.minutes)
        lin, inv = await instruments(net, "linear"), await instruments(net, "inverse")
        perps = {k: v for k, v in inv.items() if v.get("contractType") == "InversePerpetual"}
        jobs = []
        for sym in ("BTCUSD", "ETHUSD", "XRPUSD", "EOSUSD"):
            jobs.append((f"funding_inverse/{sym[:-3]}", funding(net, "funding_inverse", "inverse", sym, sym[:-3], inv, now, arg.update, rep)))
        jobs.append(("funding/BTC", funding(net, "funding", "linear", "BTCUSDT", "BTC", lin, now, arg.update, rep)))
        order = sorted(perps, key=lambda k: (k not in ("BTCUSD", "ETHUSD", "XRPUSD", "EOSUSD"), k))
        for sym in order:
            jobs.append((f"account_ratio_inverse/{sym[:-3]}", plain(net, "account_ratio_inverse", "account-ratio", "inverse", sym, sym[:-3], inv, now, arg.update, rep)))
        for sym in order:
            jobs.append((f"open_interest_inverse/{sym[:-3]}", plain(net, "open_interest_inverse", "open-interest", "inverse", sym, sym[:-3], inv, now, arg.update, rep)))
        for c in coins:
            jobs.append((f"account_ratio/{c['coin']}", ratio_linear(net, c["coin"], c["binance"], lin, now, arg.update, rep)))

        def lin_symbol(c):
            old_p = OLD / f"{c['binance']}.parquet"
            known = rep["sym"].get(f"account_ratio/{c['coin']}")
            if known:
                return known
            if old_p.exists():
                return str(pd.read_parquet(old_p, columns=["sym"]).sym.iloc[-1])
            return next((x for x in ALIAS.get(c["binance"], [c["binance"]]) if x in lin), c["binance"])

        for c in coins[:N_COINS_OI]:
            jobs.append((f"open_interest/{c['coin']}", plain(net, "open_interest", "open-interest", "linear", lin_symbol(c), c["coin"], lin, now, arg.update, rep)))
        # bonus: linear funding of the same coins (BTC is above)
        for c in coins[:N_COINS_OI]:
            if c["coin"] != "BTC":
                jobs.append((f"funding/{c['coin']}", funding(net, "funding", "linear", lin_symbol(c), c["coin"], lin, now, arg.update, rep)))

        sem, done, t0, stopped = asyncio.Semaphore(8), 0, time.time(), []

        async def run(name, coro):
            nonlocal done
            async with sem:
                try:
                    await coro
                except Stop as e:
                    stopped.append(str(e))
                except Exception as e:
                    rep["failed"][name] = repr(e)[:300]
            done += 1
            if done % 25 == 0:
                print(f"{done}/{len(jobs)} jobs, {net.n} requests, {time.time() - t0:.0f}s", flush=True)
                rp.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")

        await asyncio.gather(*(run(n, c) for n, c in jobs))

        # relisted symbols: instruments-info gives the newest launch, but older days of the same symbol are served too
        async def backfill(coin):
            ar, oi = read("account_ratio", coin), read("open_interest", coin)
            sym = rep["sym"].get(f"open_interest/{coin}") or rep["sym"].get(f"account_ratio/{coin}")
            if ar is None or oi is None or sym is None or oi.t.iloc[0] - ar.t.iloc[0] <= pd.Timedelta("2D"):
                return
            d = await hourly(net, "open-interest", "linear", sym, ms(ar.t.iloc[0]) - 24 * H, ms(oi.t.iloc[0]) - 1, {})
            if len(d):
                save(pd.concat([d, oi]).drop_duplicates("t", keep="last").sort_values("t").reset_index(drop=True), "open_interest", coin)
                print(f"backfilled open_interest/{coin}: {len(d)} rows", flush=True)

        await asyncio.gather(*(run(f"backfill/{c['coin']}", backfill(c["coin"])) for c in coins[:N_COINS_OI]))
        dropped = {}
        for series in ("account_ratio", "account_ratio_inverse", "open_interest", "open_interest_inverse", "funding", "funding_inverse"):
            info = inv if series.endswith("inverse") else lin
            by_coin = {c["coin"]: c for c in coins}
            for f in sorted((OUT / series).glob("*.parquet")):
                name = f.stem
                sym = name + "USD" if series.endswith("inverse") else "BTCUSDT" if name == "BTC" else lin_symbol(by_coin[name])
                d = pd.read_parquet(f)
                c = clean(series, sym, d, info)
                if len(c) != len(d):
                    dropped[f"{series}/{name}"] = len(d) - len(c)
                    if len(c):
                        save(c, series, name)
                    else:
                        f.unlink()
        if dropped:
            print(f"cleaned: {sum(dropped.values())} placeholder rows in {len(dropped)} files", flush=True)
            (TMP / "dropped.json").write_text(json.dumps(dropped, ensure_ascii=False), encoding="utf-8")
        rp.write_text(json.dumps(rep, ensure_ascii=False), encoding="utf-8")
        print(f"END {done}/{len(jobs)} jobs, {net.n} requests, {time.time() - t0:.0f}s, stopped: {sorted(set(stopped))} x{len(stopped)}, "
              f"failed: {len(rep['failed'])}, empty: {len(rep['empty'])}", flush=True)
        if stopped:
            sys.exit(2)


if __name__ == "__main__":
    asyncio.run(main())
