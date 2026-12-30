"""Leveraged-token candles (retail only) from free public sources. No keys, no logins.

Stages (run separately, each resumable):  gate | gate_hourly | kucoin | bybit | binance | build
  python -X utf8 -I levtokens.py <stage> [--max-minutes N]     ('all' = every stage, then build)
First full run took about 25 minutes; the minute limit is per stage, a cut run resumes.

Sources
  Gate    listed pairs: api.gateio.ws spot candlesticks (exact quote volume)
          delisted pairs: download.gatedata.org monthly 1h CSV (BASE volume only; quote estimated)
  KuCoin  historical-data.kucoin.com 1h daily zips (the 1d files there are PARTIAL days: not used)
  Bybit   public.bybit.com/spot trade files
  Binance data.binance.vision monthly klines (the archive only; never the Binance API)

Per-token caches: data/raw/levtokens/_tokens/<source>/<PAIR>.parquet
Outputs:          data/raw/levtokens/<exchange>/<COIN>.parquet, <exchange>_1h/<COIN>.parquet,
                  <exchange>_market.parquet
"""
import argparse, gzip, io, json, os, re, sys, threading, time, zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np
import pandas as pd
import requests

ROOT = 'C:/opus56-lab/data/raw/levtokens'
TOK = ROOT + '/_tokens'
COINS = [c['coin'] for c in json.load(open('C:/opus56-lab/data/coins.json', encoding='utf-8'))]
UA = 'opus56-lab-research/1.0'
NOW = int(time.time())
DEADLINE = [time.time() + 3600]
KNOWN_LAG = pd.Timedelta(minutes=5)
LOCAL = threading.local()


class Host:
    """Shared rate limiter. 429/503: obey Retry-After. 403: give up on the host."""

    def __init__(self, rps):
        self.gap, self.next, self.lock, self.dead = 1.0 / rps, 0.0, threading.Lock(), False

    def get(self, url, params=None, ok404=True, ok400=False):
        err = None
        for attempt in range(5):
            if self.dead:
                raise RuntimeError('host gave 403, stopped')
            with self.lock:
                t = max(time.time(), self.next)
                self.next = t + self.gap
            time.sleep(max(0.0, t - time.time()))
            if not hasattr(LOCAL, 's'):
                LOCAL.s = requests.Session()
                LOCAL.s.headers['User-Agent'] = UA
            try:
                r = LOCAL.s.get(url, params=params, timeout=40)
            except requests.RequestException as e:
                err = e
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code == 200:
                return r
            if r.status_code == 404 and ok404:
                return None
            if r.status_code == 400 and ok400:
                return r
            if r.status_code == 403:
                self.dead = True
                raise RuntimeError('403 from ' + url)
            if r.status_code in (429, 500, 502, 503, 504):
                wait = float(r.headers.get('Retry-After') or 5 * (attempt + 1))
                with self.lock:
                    self.next = max(self.next, time.time() + wait)
                err = RuntimeError(f'{r.status_code} {url}')
                continue
            raise RuntimeError(f'{r.status_code} {url} {r.text[:200]}')
        raise RuntimeError(f'gave up: {err}')


def save(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_parquet(path + '.tmp', index=False)
    os.replace(path + '.tmp', path)


def save_json(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'w', encoding='utf-8') as f:
        json.dump(obj, f)
    os.replace(path + '.tmp', path)


def load_json(path, default):
    return json.load(open(path, encoding='utf-8')) if os.path.exists(path) else default


def late():
    return time.time() > DEADLINE[0]


def run_pool(fn, items, workers, label):
    fails, done = [], 0
    with ThreadPoolExecutor(workers) as ex:
        fut = {ex.submit(fn, i): i for i in items}
        for f in as_completed(fut):
            done += 1
            try:
                f.result()
            except Exception as e:
                fails.append([str(fut[f]), str(e)[:200]])
            if done % 100 == 0:
                print(f'{label} {done}/{len(items)} fails={len(fails)}', flush=True)
    print(f'{label} finished {done}/{len(items)} fails={len(fails)}', fails[:8], flush=True)
    save_json(fails, f'{TOK}/_fails_{label}.json')
    return fails


# ---------------------------------------------------------------- token names
def classify(base, universe=None):
    """base asset name -> (coin, side, kind) or None."""
    if base in ('BULL', 'BEAR'):
        return ('BTC', 'long' if base == 'BULL' else 'short', base)
    m = re.match(r'^(.+?)(2L|2S|3L|3S|4L|4S|5L|5S|UP|DOWN|BULL|BEAR)$', base)
    if not m:
        return None
    coin, kind = m[1], m[2]
    if kind in ('UP', 'DOWN', 'BULL', 'BEAR') and universe is not None:
        other = {'UP': 'DOWN', 'DOWN': 'UP', 'BULL': 'BEAR', 'BEAR': 'BULL'}[kind]
        if coin + other not in universe:          # JUP, SYRUP, CUP ...
            return None
    side = 'long' if kind.endswith('L') and kind != 'BULL' or kind in ('UP', 'BULL') else 'short'
    coin = {'GALAX': 'GALA'}.get(coin, coin)
    return (coin, side, kind)


# ---------------------------------------------------------------- Gate
GATE_API = 'https://api.gateio.ws/api/v4/spot/'
GATE_ARCH = 'https://download.gatedata.org/spot/candlesticks_1h/{m}/{p}-{m}.csv.gz'
gate_api = Host(9)        # documented 200 requests / 10 s
gate_dl = Host(30)        # file CDN, no documented limit
CANDLE = ['ts', 'quote_usd', 'close', 'high', 'low', 'open', 'base_vol']


def gate_universe():
    pairs = gate_api.get(GATE_API + 'currency_pairs').json()
    ccys = gate_api.get(GATE_API + 'currencies').json()
    listed = {p['base'] for p in pairs if p['quote'] == 'USDT'}
    name = {c['currency']: c.get('name', '') for c in ccys}
    crypto = lambda b: bool(re.search(r'(x\s?Long|x\s?Short|三倍[多空]|五倍[多空]|^FTX-)', name.get(b, ''), re.I))
    lev_ccy = {b for b in name if crypto(b) and classify(b)}
    live = sorted(b for b in lev_ccy if b in listed)
    gone_known = sorted(b for b in lev_ccy if b not in listed)
    gone_guess = sorted({c + s for c in COINS for s in ('3L', '3S', '5L', '5S')} - set(name) - listed)
    return live, gone_known, gone_guess


def gate_api_candles(pair, interval, start, step):
    rows = []
    a = start
    while a < NOW:
        b = min(a + step * 999, NOW)
        r = gate_api.get(GATE_API + 'candlesticks', ok400=True,
                         params={'currency_pair': pair, 'interval': interval, 'from': a, 'to': b})
        if r.status_code == 400:
            if 'INVALID_CURRENCY_PAIR' in r.text:
                return None
            raise RuntimeError(r.text[:200])
        rows += [x[:7] for x in r.json() if len(x) < 8 or x[7] == 'true']
        a = b + step
    df = pd.DataFrame(rows, columns=CANDLE).astype(float)
    return df.drop_duplicates('ts').sort_values('ts')


LAST_MONTH = str(pd.Timestamp(NOW, unit='s').to_period('M') - 1)     # newest finished month


def months(a='2019-12', b=LAST_MONTH):
    return [p.strftime('%Y%m') for p in pd.period_range(a, b, freq='M')]


def gate_month(pair, m):
    r = gate_dl.get(GATE_ARCH.format(m=m, p=pair))
    if r is None:
        return None
    d = pd.read_csv(io.BytesIO(gzip.decompress(r.content)), header=None).iloc[:, :6]
    d.columns = ['ts', 'base_vol', 'close', 'high', 'low', 'open']
    d = d.astype(float)
    d['quote_usd'] = d.base_vol * (d.open + d.high + d.low + d.close) / 4     # estimate
    return d[CANDLE]


def gate_arch_pair(pair, probe):
    """probe a few months, then fill every month around the hits."""
    allm = months()
    got = {}
    for m in probe:
        d = gate_month(pair, m)
        if d is not None:
            got[m] = d
    if not got:
        return None
    lo, hi = allm.index(min(got)), allm.index(max(got))
    for m in allm[max(0, lo - 5): hi + 6]:
        if m not in got:
            d = gate_month(pair, m)
            if d is not None:
                got[m] = d
    return pd.concat(got.values()).drop_duplicates('ts').sort_values('ts')


def stage_gate():
    live, gone_known, gone_guess = gate_universe()
    print('gate listed', len(live), 'delisted in currency list', len(gone_known), 'guessed', len(gone_guess), flush=True)
    save_json({'live': live, 'gone_known': gone_known}, f'{TOK}/_gate_universe.json')

    def do_live(b):
        path = f'{TOK}/gate_1d/{b}_USDT.parquet'
        start, old = 1575158400, None
        if os.path.exists(path):
            old = pd.read_parquet(path)
            if len(old) and old.ts.max() >= NOW // 86400 * 86400 - 86400:
                return
            start = int(old.ts.max()) - 86400 if len(old) else start
        if late():
            raise RuntimeError('deadline')
        d = gate_api_candles(b + '_USDT', '1d', start, 86400)
        if d is None:
            raise RuntimeError('listed pair rejected')
        if old is not None:
            d = pd.concat([old, d]).drop_duplicates('ts', keep='last').sort_values('ts')
        save(d, path)

    run_pool(do_live, live, 6, 'gate_live')

    nonepath = f'{TOK}/_gate_none.json'
    none = set(load_json(nonepath, []))
    lock = threading.Lock()
    allm = months('2020-01')
    q = [m for m in allm if m[4:] in ('02', '05', '08', '11')]
    h = [m for m in allm if m >= '202101' and m[4:] in ('01', '07')]
    probes = {b: q for b in gone_known}
    probes.update({b: h for b in gone_guess})

    def do_gone(b):
        path = f'{TOK}/gate_1h_arch/{b}_USDT.parquet'
        if os.path.exists(path) or b in none:
            return
        if late():
            raise RuntimeError('deadline')
        d = gate_arch_pair(b + '_USDT', probes[b])
        if d is None:
            with lock:
                none.add(b)
        else:
            save(d, path)

    try:
        for i in range(0, len(probes), 100):
            run_pool(do_gone, list(probes)[i:i + 100], 12, f'gate_gone_{i // 100:02d}')
            save_json(sorted(none), nonepath)
            if late():
                break
    finally:
        save_json(sorted(none), nonepath)


def stage_gate_hourly():
    """hourly for the listed tokens of the first 40 coins: archive months + API for the open month."""
    live = load_json(f'{TOK}/_gate_universe.json', {'live': []})['live']
    top = set(COINS[:40])
    want = [b for b in live if classify(b)[0] in top]

    def do(b):
        path = f'{TOK}/gate_1h_live/{b}_USDT.parquet'
        daily = f'{TOK}/gate_1d/{b}_USDT.parquet'
        if not os.path.exists(daily):
            return
        first = pd.to_datetime(pd.read_parquet(daily).ts.min(), unit='s').strftime('%Y-%m')
        old = pd.read_parquet(path) if os.path.exists(path) else None
        if old is not None and len(old) and old.ts.max() >= NOW - 2 * 86400:
            return
        if old is not None and len(old):
            first = pd.to_datetime(old.ts.max(), unit='s').strftime('%Y-%m')
        if late():
            raise RuntimeError('deadline')
        parts = [] if old is None else [old]
        for m in months(first):
            d = gate_month(b + '_USDT', m)
            if d is not None:
                parts.append(d.assign(exact=0.0))
        # the API reaches back 10,000 hours: it covers whatever the monthly files do not have yet
        have = max((int(p.ts.max()) for p in parts if len(p)), default=0)
        cur = gate_api_candles(b + '_USDT', '1h', max(have, NOW // 3600 * 3600 - 9500 * 3600), 3600)
        if cur is not None:
            parts.append(cur.assign(exact=1.0))
        save(pd.concat(parts).drop_duplicates('ts', keep='last').sort_values('ts'), path)

    run_pool(do, want, 10, 'gate_hourly')


# ---------------------------------------------------------------- KuCoin
KC = 'https://historical-data.kucoin.com/'
kc = Host(70)             # static S3 files, no documented limit


def s3_list(host, url, prefix, delim='/'):
    keys, pre, marker = [], [], ''
    while True:
        x = host.get(url, params={'delimiter': delim, 'prefix': prefix, 'marker': marker}).text
        k = re.findall(r'<Key>([^<]+)</Key>', x)
        p = re.findall(r'<CommonPrefixes><Prefix>([^<]+)</Prefix>', x)
        keys += k
        pre += p
        if '<IsTruncated>true' not in x:
            return keys, pre
        m = re.search(r'<NextMarker>([^<]+)', x)
        marker = m[1] if m else (k or p)[-1]


def read_zip_csv(content, **kw):
    z = zipfile.ZipFile(io.BytesIO(content))
    return pd.read_csv(z.open(z.namelist()[0]), **kw)


def stage_kucoin():
    _, syms = s3_list(kc, KC, 'data/spot/daily/klines/')
    names = [s.split('/')[-2] for s in syms]
    bases = {n[:-4] for n in names if n.endswith('USDT')}
    lev = sorted(b for b in bases if classify(b, bases))
    lev.sort(key=lambda b: (classify(b, bases)[0] not in COINS,
                            COINS.index(classify(b, bases)[0]) if classify(b, bases)[0] in COINS else 0, b))
    save_json(lev, f'{TOK}/_kucoin_universe.json')
    print('kucoin lev symbols', len(lev), flush=True)
    with ThreadPoolExecutor(12) as ex:
        keys = dict(zip(lev, ex.map(lambda b: s3_list(kc, KC, f'data/spot/daily/klines/{b}USDT/1h/', '')[0], lev)))
    keys = {b: [k for k in v if k.endswith('.zip')] for b, v in keys.items()}
    total = sum(map(len, keys.values()))
    print('kucoin hourly day files', total, flush=True)
    cols = ['ts', 'open', 'close', 'high', 'low', 'base_vol', 'quote_usd']

    with ThreadPoolExecutor(40) as ex:
        for n, b in enumerate(lev):
            if late():
                print('deadline, stopped at', n, flush=True)
                break
            path = f'{TOK}/kucoin_1h/{b}USDT.parquet'
            old, have = None, set()
            if os.path.exists(path):
                old = pd.read_parquet(path)
                have = set(old.file_day)
            todo = [k for k in keys[b] if k[-14:-4] not in have]
            if not todo:
                continue

            def one(k):
                r = kc.get(KC + k)
                if r is None:
                    return None
                d = read_zip_csv(r.content)
                d.columns = cols
                return d.astype(float).assign(file_day=k[-14:-4])

            parts = [p for p in ex.map(one, todo) if p is not None]
            if old is not None:
                parts.append(old)
            if parts:
                save(pd.concat(parts).drop_duplicates('ts').sort_values('ts'), path)
            print(f'kucoin {n + 1}/{len(lev)} {b} +{len(todo)}', flush=True)


# ---------------------------------------------------------------- Bybit
BY = 'https://public.bybit.com/spot/'
by = Host(12)


def stage_bybit():
    html = by.get(BY).text
    bases = {s[:-4] for s in re.findall(r'href="([A-Z0-9]+USDT)/?"', html)}
    lev = sorted(b for b in bases if classify(b, bases))
    save_json(lev, f'{TOK}/_bybit_universe.json')
    print('bybit lev symbols', len(lev), flush=True)

    def hourly(url):
        r = by.get(url)
        if r is None:
            return None
        # some files gain a sixth field (rpi) part-way through, under a five-field header
        d = pd.read_csv(io.BytesIO(gzip.decompress(r.content)), skiprows=1,
                        names=['id', 'timestamp', 'price', 'volume', 'side', 'rpi'])
        d = d.sort_values(['timestamp', 'id'], kind='stable')
        d['ts'] = d.timestamp // 3600000 * 3600
        d['usd'] = d.price * d.volume
        d['buy'] = np.where(d.side.str.lower() == 'buy', d.usd, 0.0)
        g = d.groupby('ts').agg(quote_usd=('usd', 'sum'), buy_usd=('buy', 'sum'), close=('price', 'last'),
                                open=('price', 'first'), high=('price', 'max'), low=('price', 'min'),
                                base_vol=('volume', 'sum'), trades=('price', 'size')).reset_index()
        return g.astype(float)

    def do(b):
        path = f'{TOK}/bybit_1h/{b}USDT.parquet'
        if os.path.exists(path):
            return
        if late():
            raise RuntimeError('deadline')
        files = sorted(set(re.findall(r'href="(' + b + r'USDT[-_][0-9-]+\.csv\.gz)"', by.get(BY + b + 'USDT/').text)))
        monthly = [f for f in files if re.search(r'-\d{4}-\d{2}\.csv', f)]
        last = max((re.search(r'-(\d{4}-\d{2})\.csv', f)[1] for f in monthly), default='0000-00')
        daily = [f for f in files if (m := re.search(r'_(\d{4}-\d{2})-\d{2}\.csv', f)) and m[1] > last]
        parts = [hourly(BY + b + 'USDT/' + f) for f in monthly + daily]
        d = pd.concat([p for p in parts if p is not None])
        # an hour split over two files (file cut not exactly UTC) is merged back
        d = d.groupby('ts', as_index=False).agg({'quote_usd': 'sum', 'buy_usd': 'sum', 'close': 'last',
                                                 'open': 'first', 'high': 'max', 'low': 'min',
                                                 'base_vol': 'sum', 'trades': 'sum'})
        save(d, path)

    run_pool(do, lev, 8, 'bybit')


# ---------------------------------------------------------------- Binance public archive
BN_LIST = 'https://s3-ap-northeast-1.amazonaws.com/data.binance.vision'
BN = 'https://data.binance.vision/'
bn = Host(25)


def stage_binance():
    _, syms = s3_list(bn, BN_LIST, 'data/spot/monthly/klines/')
    names = [s.split('/')[-2] for s in syms]
    bases = {n[:-4] for n in names if n.endswith('USDT')}
    lev = sorted(b for b in bases if classify(b, bases))
    save_json(lev, f'{TOK}/_binance_universe.json')
    print('binance lev symbols', len(lev), ' '.join(lev), flush=True)
    cols = ['open_ms', 'open', 'high', 'low', 'close', 'base_vol', 'close_ms', 'quote_usd', 'trades',
            'buy_base', 'buy_usd', 'ignore']

    def one(k):
        r = bn.get(BN + k)
        d = read_zip_csv(r.content, header=None)
        d.columns = cols
        d = d[pd.to_numeric(d.open_ms, errors='coerce').notna()].astype(float)
        for c in ('open_ms', 'close_ms'):
            d[c] = np.where(d[c] > 1e14, d[c] / 1000, d[c])      # microsecond files
        d['ts'] = d.open_ms // 1000
        return d[['ts', 'open', 'high', 'low', 'close', 'base_vol', 'quote_usd', 'trades', 'buy_usd']]

    def do(item):
        b, iv = item
        path = f'{TOK}/binance_{iv}/{b}USDT.parquet'
        if os.path.exists(path):
            return
        if late():
            raise RuntimeError('deadline')
        keys, _ = s3_list(bn, BN_LIST, f'data/spot/monthly/klines/{b}USDT/{iv}/', '')
        parts = [one(k) for k in keys if k.endswith('.zip')]
        if parts:
            save(pd.concat(parts).drop_duplicates('ts').sort_values('ts'), path)

    run_pool(do, [(b, iv) for iv in ('1d', '1h') for b in lev], 8, 'binance')


# ---------------------------------------------------------------- build
def tokens(folder, universe=None):
    d = f'{TOK}/{folder}'
    out = {}
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith('.parquet'):
                b = f[:-8].replace('_USDT', '')
                b = b[:-4] if b.endswith('USDT') else b
                out[b] = pd.read_parquet(f'{d}/{f}')
    return out


def to_period(df, sec):
    """candle start ts -> one row per period of `sec`, indexed by period END (UTC)."""
    df = df.sort_values('ts')
    end = (df.ts.astype('int64') // sec + 1) * sec
    agg = {c: 'sum' for c in ('quote_usd', 'buy_usd', 'trades', 'est_usd') if c in df}
    agg['close'] = 'last'
    g = df.groupby(end.values).agg(agg)
    g.index = pd.to_datetime(g.index, unit='s', utc=True)
    return g[g.index <= pd.Timestamp(NOW, unit='s', tz='UTC')]


ORDER_L = ['3L', '2L', 'UP', '4L', '5L', 'BULL']
ORDER_S = ['3S', '2S', 'DOWN', '4S', '5S', 'BEAR']


def assemble(exchange, per_token, sec, outdir, market=True):
    """per_token: {base: candle frame with ts = candle START}."""
    by_coin, frames = {}, []
    for b, df in per_token.items():
        c = classify(b)
        if c is None or not len(df):
            continue
        coin, side, kind = c
        g = to_period(df, sec)
        by_coin.setdefault(coin, []).append((side, kind, b, g))
        frames.append((coin, side, g))
    n = 0
    for coin, lst in by_coin.items():
        if coin not in COINS:
            continue
        idx = lst[0][3].index
        for x in lst[1:]:
            idx = idx.union(x[3].index)
        idx = idx.sort_values()
        out = pd.DataFrame({'t': idx, 'known': idx + KNOWN_LAG})
        extra = {}
        for side, order in (('long', ORDER_L), ('short', ORDER_S)):
            mine = sorted([x for x in lst if x[0] == side], key=lambda x: (order.index(x[1]), x[2]))
            for col, name in (('quote_usd', f'{side}_usd'), ('buy_usd', f'{side}_buy_usd'), ('trades', f'{side}_trades')):
                have = [x[3][col].reindex(idx) for x in mine if col in x[3]]
                if have or col == 'quote_usd':
                    # NaN = no token of that side has a candle in the period; 0 = listed, not traded
                    v = pd.concat(have, axis=1).sum(axis=1, min_count=1) if have else pd.Series(np.nan, idx)
                    target = out if col == 'quote_usd' else extra
                    target[name] = v.to_numpy(float)
            out[f'{side}_close'] = mine[0][3].close.reindex(idx).to_numpy(float) if mine else np.nan
            extra[f'{side}_tokens'] = (pd.concat([x[3].close.reindex(idx) for x in mine], axis=1).notna().sum(axis=1)
                                       .to_numpy(float) if mine else np.zeros(len(idx)))
        est = [x[3].est_usd.reindex(idx) for x in lst if 'est_usd' in x[3]]
        if est:                      # part of long_usd + short_usd that is base volume x price, not reported turnover
            extra['est_usd'] = pd.concat(est, axis=1).sum(axis=1).to_numpy(float)
        out = out[['t', 'known', 'long_usd', 'short_usd', 'long_close', 'short_close']]
        for k, v in extra.items():
            out[k] = v
        save(out, f'{ROOT}/{outdir}/{coin}.parquet')
        n += 1
    if market and frames:
        cols = {}
        for label, keep in (('', None), ('_coinlist', set(COINS))):
            for side in ('long', 'short'):
                for col, name in (('quote_usd', 'usd'), ('buy_usd', 'buy_usd')):
                    s = [g[col] for coin, sd, g in frames if sd == side and col in g and (keep is None or coin in keep)]
                    if s:
                        cols[f'{side}_{name}{label}'] = pd.concat(s).groupby(level=0).sum()
                s = [g.close for coin, sd, g in frames if sd == side and (keep is None or coin in keep)]
                if s:
                    cols[f'{side}_tokens{label}'] = pd.concat(s).groupby(level=0).count()
        est = [g.est_usd for coin, sd, g in frames if 'est_usd' in g]
        if est:
            cols['est_usd'] = pd.concat(est).groupby(level=0).sum()
        m = pd.DataFrame(cols).sort_index().astype(float)
        m.insert(0, 'known', m.index + KNOWN_LAG)
        m.insert(0, 't', m.index)
        save(m.reset_index(drop=True), f'{ROOT}/{exchange}_market{"_1h" if sec == 3600 else ""}.parquet')
    print(outdir, 'coins written', n, 'tokens used', len(frames),
          'first40', sum(c in by_coin for c in COINS[:40]), flush=True)


def stage_build():
    gate = tokens('gate_1d')                              # listed: exact daily
    arch = tokens('gate_1h_arch')                         # delisted: hourly estimate
    merged = {b: d.assign(est_usd=0.0) for b, d in gate.items()}
    for b, d in arch.items():
        if b not in merged:
            merged[b] = d.assign(est_usd=d.quote_usd)
    assemble('gate', merged, 86400, 'gate')
    hourly = {b: d.assign(est_usd=d.quote_usd * (1 - d.exact)) for b, d in tokens('gate_1h_live').items()}
    hourly.update({b: d.assign(est_usd=d.quote_usd) for b, d in arch.items()
                   if classify(b) and classify(b)[0] in COINS[:40] and b not in hourly})
    if hourly:
        assemble('gate', hourly, 3600, 'gate_1h', market=False)
    for ex in ('kucoin', 'bybit'):
        t = tokens(f'{ex}_1h')
        if t:
            assemble(ex, t, 86400, ex)
            assemble(ex, t, 3600, f'{ex}_1h', market=False)
    t = tokens('binance_1d')
    if t:
        assemble('binance', t, 86400, 'binance')
    t = tokens('binance_1h')
    if t:
        assemble('binance', t, 3600, 'binance_1h', market=False)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['gate', 'gate_hourly', 'kucoin', 'bybit', 'binance', 'build', 'all'])
    ap.add_argument('--max-minutes', type=float, default=40)
    a = ap.parse_args()
    for stage in (['gate', 'gate_hourly', 'kucoin', 'bybit', 'binance', 'build'] if a.stage == 'all' else [a.stage]):
        DEADLINE[0] = time.time() + a.max_minutes * 60
        globals()['stage_' + stage]()
    print('DONE', a.stage, flush=True)
