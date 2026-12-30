"""Binance's public file archive only: daily spot candles 2017-08 .. 2020-06 of every coin quoted in bitcoin (dead ones included) -> data/raw/binance/spot_old.parquet"""
import asyncio, io, re, sys, time, zipfile
from pathlib import Path
from urllib.parse import quote
import aiohttp, pandas as pd
ROOT = Path("C:/opus56-lab"); S3, CDN = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision", "https://data.binance.vision/"; MONTHS = [str(m) for m in pd.period_range("2017-07", "2020-07", freq="M")]
async def main():
    st = time.time(); sem = asyncio.Semaphore(30)
    async with aiohttp.ClientSession(headers={"User-Agent": "opus56-lab-research/1.0"}) as s:
        async def get(u):
            for k in range(5):
                async with sem:
                    try:
                        async with s.get(u, timeout=aiohttp.ClientTimeout(total=40)) as r:
                            if r.status == 200: return await r.read()
                            if r.status == 404: return None
                    except (aiohttp.ClientError, asyncio.TimeoutError): pass
                await asyncio.sleep(1.5 ** k)
            raise RuntimeError(u)
        syms, mark = [], ""
        while True:
            t = (await get(f"{S3}?delimiter=/&prefix=data/spot/monthly/klines/&marker={quote(mark)}")).decode(); p = re.findall(r"<Prefix>data/spot/monthly/klines/([^/<]+)/</Prefix>", t); syms += p
            if "<IsTruncated>true" not in t or not p: break
            mark = f"data/spot/monthly/klines/{p[-1]}/"
        want = [x for x in syms if re.fullmatch(r"[A-Z0-9]+BTC", x)] + ["BTCUSDT", "ETHUSDT"]; print(len(syms), "pairs in the archive,", len(want), "against bitcoin", round(time.time() - st), "s", flush=True)
        async def one(x):
            t = (await get(f"{S3}?prefix=data/spot/monthly/klines/{x}/1d/")).decode(); k = [f for f in re.findall(r"<Key>([^<]+\.zip)</Key>", t) if f[-11:-4] in MONTHS]; q = []
            for b in await asyncio.gather(*(get(CDN + f) for f in k)):
                if b is None: continue
                with zipfile.ZipFile(io.BytesIO(b)) as z: d = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), header=None)
                q.append(d[d[0].astype(str).str.isdigit()].iloc[:, [0, 2, 3, 4, 5, 7, 8, 10]])
            if not q: return None
            d = pd.concat(q); d.columns = ["open_time", "high", "low", "close", "vol", "qv", "n", "tbqv"]; d.insert(0, "sym", x); return d
        o = [x for x in await asyncio.gather(*(one(x) for x in want)) if x is not None]
    d = pd.concat(o, ignore_index=True); d[d.columns[1:]] = d[d.columns[1:]].astype(float); d["t"] = pd.to_datetime(d.open_time, unit="ms", utc=True) + pd.Timedelta("1D"); p = ROOT / "data/raw/binance/spot_old.parquet"; d.to_parquet(p, index=False); print(d.sym.nunique(), "pairs", len(d), "days", d.t.min(), "->", d.t.max(), round(time.time() - st), "s")
asyncio.run(main())
