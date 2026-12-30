# opus56-lab

> **Status: finished on 29 December 2026. Research only: no real money.**
>
> **Found: 1 promising strategy.**

## What this was
One question, asked with free data: can you make money by betting against small traders in crypto? Small traders are read from public numbers, mainly how many accounts are long and how many are short in each coin.
The test rules were written first, then 23 ideas were run on July 2020 to December 2025. Everything that passed was frozen, and the last twelve months were opened once.

- **Market:** 281 Binance perpetuals that were liquid at some time, dead coins included.
- **Costs:** 0.10% of every order (0.20% in thinner coins) plus every funding payment. Worst drops are read every five minutes, with every position at its worst price of those five minutes.

## The strategy it found
Calmar = growth a year divided by the worst drop.

| The strategy, size 1.25 | Growth a year | Worst drop | Calmar | Sharpe |
|---|---|---|---|---|
| Years used to build it (July 2020 to December 2025) | +64.5% | 26.6% | 2.43 | 2.11 |
| **Locked year** (28 December 2025 to 28 December 2026, Bitcoin -46%) | **+57.7%** | 15.4% | **3.74** | 1.96 |
| **What to plan with** | about +24% | about 29% | about 0.85 | 1.10 |

![The book against Bitcoin](results/book.png)

Promising, not proven. The plan assumes that half of the past strength is left. That was fixed before the locked year was opened. With it, a stop at 35% below the highest value is hit within three years in about one case in five.

## What did not work
18 of the 23 ideas failed the marks written beforehand, among them: sudden moves of the crowd, a mood index for the whole market, shorting the coins whose longs pay most, a learning model fed with crowd data, buying after forced selling, coins in hype,
young coins, lottery-like coins, big traders against small ones, Turkish and token volume, local price premiums, page views. In the locked year they lost about 5% each on average. The full table is in [REPORT.md](REPORT.md), section 8.

## What we learned
- **The theme as a whole did not pay in 2026; one reading of the crowd did.** All 23 ideas together, set to 20% volatility, made +35.1% a year in the build years and +0.6% in the locked year.
- **Watch for data that exists only for coins still trading today.** One exchange's crowd numbers and the Korean volumes were like that. It gives away part of the future. Both were thrown out before the locked year was opened, and everything was run again.
- **The profit is concentrated.** Five coins made 80% of it, and in most years the ten best days made most of it.
- **The locked year was a check, not a blind test.** From earlier labs it was already known that 2026 was a falling year in which shorts paid. Only the time from now on is blind.

## What is where

| Path | Content |
|---|---|
| [REPORT.md](REPORT.md) | the full report, with what speaks against the strategy |
| [PROTOCOL.md](PROTOCOL.md) | the test rules, written first, and every later addition with its reason |
| `lab/`, `tests/` | account engine, data views, statistics, luck tests, price-only twins, and their tests |
| `lab/blank.py`, `lab/families.py`, `runs/` | eleven of the failed ideas as code, with their results |
| `scripts/get/` | downloaders for most of the free data that was tried |
| `scripts/` | checking time stamps, the study of the size, the alarm |
| `results/` | the chart and the table behind the choice of size |

This is a cleaned copy with a fresh history: the strategy's code, its settings and everything that shares parts with it were taken out. So some scripts name files that are not here, and the data cannot be built from this copy alone.

## Data
The data is not in this repository, so tests that read it do not run without it. Candles, funding and long/short ratios come from Binance's free public archive, the rest from the sources in `scripts/get/`. The code expects to live in `C:\opus56-lab`.

Nothing here is investment advice.
