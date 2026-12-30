"""Binance's public file archive only (no API): what the shared store in C:/market-store/data/market lacks.
    python scripts/get/binance.py metrics    positioning days that are new, or that Binance re-issued after the store was built (Last-Modified), hourly snapshots
    python scripts/get/binance.py holes      5-minute candle days missing in the monthly files but present as daily files
Output: data/raw/binance/metrics_fix/<SYM>.parquet, data/raw/binance/candles_fix/<SYM>.parquet. The shared store is only read."""
import asyncio, io, json, re, sys, time, zipfile
from pathlib import Path
from urllib.parse import quote
import aiohttp, numpy as np, pandas as pd

ROOT = Path("C:/opus56-lab"); OUT = ROOT / "data/raw/binance"; STORE = Path("C:/market-store/data/market")
S3, CDN = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision", "https://data.binance.vision/"
END = pd.Timestamp("2026-12-28", tz="UTC"); BUILT = pd.Timestamp("2026-12-21 20:00", tz="UTC")
SYMS = [x["binance"] for x in json.loads((ROOT / "data/coins.json").read_text(encoding="utf-8"))] + ["ANTUSDT"]


class Net:
    def __init__(self, s, conc): self.s, self.sem = s, asyncio.Semaphore(conc)
    async def get(self, u):
        for k in range(6):
            async with self.sem:
                try:
                    async with self.s.get(u, timeout=aiohttp.ClientTimeout(total=60)) as r:
                        if r.status == 200: return await r.read()
                        if r.status == 404: return None
                except (aiohttp.ClientError, asyncio.TimeoutError): pass
            await asyncio.sleep(2 ** k)
        raise RuntimeError("gave up " + u[:150])


async def listing(n, prefix, marker=""):
    o = []
    while True:
        t = (await n.get(f"{S3}?prefix={quote(prefix)}&marker={quote(marker)}")).decode()
        o += re.findall(r"<Key>([^<]*\.zip)</Key><LastModified>([^<]*)</LastModified>", t)
        if "<IsTruncated>true" not in t: return o
        marker = re.findall(r"<Key>([^<]*)</Key>", t)[-1]


def put(d, p):
    p.parent.mkdir(parents=True, exist_ok=True); q = p.with_suffix(".tmp"); d.to_parquet(q, compression="zstd", index=False); q.replace(p)


async def metrics(n):
    rep = []
    async def one(sym):
        p = OUT / "metrics_fix" / f"{sym}.parquet"
        if p.exists() and "--fresh" not in sys.argv: return
        old = STORE / "raw/metrics_h1" / f"{sym}.parquet"
        last = pd.read_parquet(old, columns=["t"]).t.iloc[-1] if old.exists() else pd.Timestamp("2020-01-01", tz="UTC")
        ls = await listing(n, f"data/futures/um/daily/metrics/{sym}/")
        want = []
        for k, m in ls:
            q = re.search(r"-(20\d\d-\d\d-\d\d)\.zip$", k)
            if not q: continue
            day = pd.Timestamp(q.group(1), tz="UTC")
            if day < END and (pd.Timestamp(m) > BUILT or day + pd.Timedelta("23h") > last): want.append((k, m, day))
        got = await asyncio.gather(*(n.get(CDN + quote(k)) for k, _, _ in want)); q = []
        for (k, m, day), b in zip(want, got):
            if b is None: continue
            with zipfile.ZipFile(io.BytesIO(b)) as z: d = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
            d["t"] = pd.to_datetime(d.create_time, utc=True); d = d[d.t.dt.minute == 0].drop(columns=["create_time", "symbol"]); d["file_day"], d["modified"] = day, pd.Timestamp(m); q.append(d)
        d = pd.concat(q, ignore_index=True) if q else pd.DataFrame({"t": pd.Series(dtype="datetime64[us, UTC]")})
        put(d, p); rep.append((sym, len(want), str(min((x[2] for x in want), default=""))[:10], len(ls)))
    await asyncio.gather(*(one(s) for s in SYMS))
    x = pd.DataFrame(rep, columns=["sym", "days", "first", "listed"]); print(len(x), "coins; days fetched", int(x.days.sum())); print(x.sort_values("days", ascending=False).head(12).to_string())


async def holes(n):
    """a day is a hole when the stored 5-minute file has under 288 candles on a day strictly inside its life"""
    rep = []
    async def one(sym):
        p = OUT / "candles_fix" / f"{sym}.parquet"
        if p.exists() and "--fresh" not in sys.argv: return
        f = STORE / "sealed/5m" / f"{sym}.parquet"
        if not f.exists(): rep.append((sym, -1, 0)); return
        t = await asyncio.to_thread(lambda: pd.read_parquet(f, columns=["open_time"]).open_time.to_numpy()); day = t // 86_400_000
        c = np.bincount(day - day[0]); miss = [int(k) for k in np.flatnonzero(c < 288) if 0 < k < len(c) - 1]
        async def f1(k):
            dt = pd.Timestamp((day[0] + k) * 86_400_000, unit="ms"); b = await n.get(CDN + quote(f"data/futures/um/daily/klines/{sym}/5m/{sym}-5m-{dt:%Y-%m-%d}.zip"))
            if b is None: return None
            with zipfile.ZipFile(io.BytesIO(b)) as z: x = z.read(z.namelist()[0])
            return pd.read_csv(io.BytesIO(x), header=0 if x[:4] == b"open" else None, names=["open_time", "open", "high", "low", "close", "vol", "ct", "qv", "n", "tb", "tbqv", "ig"], usecols=["open_time", "open", "high", "low", "close", "qv", "n", "tbqv"])
        got = [g for g in await asyncio.gather(*(f1(k) for k in miss[:400])) if g is not None]; have = set(t.tolist())
        d = pd.concat(got, ignore_index=True) if got else pd.DataFrame({"open_time": pd.Series(dtype="int64")}); d = d[~d.open_time.isin(have)]
        put(d, p); rep.append((sym, len(miss), len(d)))
    for i in range(0, len(SYMS), 6): await asyncio.gather(*(one(s) for s in SYMS[i:i + 6]))
    x = pd.DataFrame(rep, columns=["sym", "short_days", "bars_added"]); print(len(x), "coins; short days", int(x.short_days.clip(lower=0).sum()), "bars added", int(x.bars_added.sum()), "coins fixed", int((x.bars_added > 0).sum())); print(x.sort_values("bars_added", ascending=False).head(12).to_string())


async def main():
    global SYMS
    t0 = time.time()
    if len(sys.argv) > 2 and "/" in sys.argv[2]: a, b = map(int, sys.argv[2].split("/")); SYMS = SYMS[a::b]        # a share of the coins, so that several can run side by side
    async with aiohttp.ClientSession(headers={"User-Agent": "opus56-lab-research/1.0"}, connector=aiohttp.TCPConnector(limit=40)) as s:
        await globals()[sys.argv[1]](Net(s, 40))
    print(f"{sys.argv[1]} done in {time.time() - t0:.0f} s")

if __name__ == "__main__": asyncio.run(main())
