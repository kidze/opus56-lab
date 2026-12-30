# Fading small traders: one book, tested from July 2020 to December 2026

*Public copy of the lab's report. "The book" is the strategy that was found. The description of its exact rule was cut; every figure is as it was.*

Written 2026-12-28. Data end 2026-12-28 00:00 UTC. All figures are after trading costs (0.10% of every order, 0.20% in thinner coins) and real funding, in one account.

Words used: **Calmar** = growth a year divided by the worst drop. **Sharpe** = return against its swings. **The stop** = the book is closed for good once it is 35% below its highest value. **The locked year** = the last 12 months, kept away from every choice and opened once.
**older book A** and **older book B** = two books from earlier labs.

## 1. The pick

**One book of four bets against small traders, at size 1.25** (about 25% volatility a year).

| | Years used to build it (2020-07 to 2025-12) | Locked year (2025-12-28 to 2026-12-28) | Whole history | **Plan with** |
|---|---|---|---|---|
| Growth a year | +64.5% | **+57.7%** | +63.6% | **about +24%** |
| Worst drop | 26.6% | 15.4% | 28.2% | **about 29%** |
| Calmar | 2.43 | **3.74** | 2.25 | **about 0.85** |
| Sharpe | 2.11 | 1.96 | 2.09 | 1.10 |
| Sortino | 3.79 | 3.69 | 3.78 | |
| Profit factor | 1.45 | 1.34 | 1.43 | |
| Trades | 4,522 | 799 | 5,332 | |
| Months in profit | 52 of 66 | 8 of 13 | 60 of 78 | |
| Time above 1x the account | 54% | 72% | 56% | |
| Chance of the 35% stop within three years | | | | **1 in 5** |

- **"Plan with" assumes that half of the past strength is left.** That was fixed before the locked year was opened. The locked year's Sharpe was 93% of the build years' (1.96 against 2.11), but it is one year.
- The worst drop is read every five minutes, with every long at its low and every short at its high. The 28.2% starts at a top that stood for about five minutes, in the crash of 10 October 2025, when the book was up 40% for a moment. On hourly closes the worst drop is 17.1%.
- The 15.4% counts from a fresh start on 28 December 2025. An account running since 2020 began that year 24% below its brief October top, was 28% below it on 29 January 2026 and passed it in late August.
- **It needs futures and borrowing.** Longs plus shorts are usually about 1.1 times the account and have reached 2.9 times. The largest coin is usually about 18% of the account and has reached 55% (Bitcoin).

![The book against Bitcoin](results/book.png)

## 2. Year by year, size 1.25

| Year | Growth | Worst drop | Calmar | Sharpe | Bitcoin |
|---|---|---|---|---|---|
| 2020, second half | +35.9% | 8.0% | 10.41 | 2.94 | +217% |
| 2021 | +40.5% | 15.2% | 2.66 | 1.48 | +60% |
| 2022 | +58.3% | 10.9% | 5.33 | 2.03 | -64% |
| 2023 | +84.3% | 23.3% | 3.62 | 2.08 | +156% |
| 2024 | +68.6% | 17.3% | 3.95 | 2.24 | +121% |
| 2025 | +58.4% | 27.1% | 2.16 | 2.36 | -6% |
| 2026, to 28 December | +64.1% | 15.4% | 4.22 | 2.14 | -44% |

2026 here is the calendar year; the locked year also holds the last days of December 2025, hence 57.7% there and 64.1% here. 2020 shows the growth of the half year; its Calmar uses the yearly rate.

**It earns in bursts.** In every year since 2021 the ten best days made most or all of the profit; without them the locked year would have ended at zero. The same is true of older book A and older book B. Weeks of nothing are normal, and the book has to be running on the wild days.

## 3. What it does

The crowd is read from one public number: how many accounts are long against how many are short in each coin. Every account counts once, so it is the small traders' vote.

The book bets against that crowd in four ways that earn at different times: some in the biggest coins one by one, some between coins. The four get equal risk in one account and opposite orders cancel. No setting was tuned to the best value. Decisions once an hour, a position lasts about two weeks.
It held 32 coins in a typical hour of the build years and 24 in the locked year, about half long and half short; the net position is close to zero on average.

**The exact rule is kept private and is not in this repository.**

## 4. Why it may last, and what speaks against it

For it:
- Small traders buy what has risen and hold on to losers; the other side is paid for taking those positions. That comes from how people behave, not from a trick of one exchange.
- The plain reading, without any rule around it, pointed the right way in every year since 2021 on Binance and Bybit, on Gate since its data begins, and on all of them again in the locked year. Coin by coin it was about as strong as before; between coins it was weaker.
- It does not need speed: orders four hours late still give Sharpe 2.05, a day late 1.84 (2.12 as it is, build years). Double costs leave 1.83; in the locked year they leave +44%.
- 23 ideas on this theme were tried and 5 passed the marks written beforehand. All 5 made money in the locked year (+5% to +46%). The 18 that failed lost about 5% each on average, 7 of them gained.

Against it:
- **The locked year held up for another reason than usual.** Before costs it made 56 points: 37 from being net long or net short at the right times, 18 from choosing coins. In the years before, the choice of coins was the larger part; its Sharpe fell to 0.89 (1.6 to 2.8 before).
  Longs made about +5% and shorts about +61%, in a year when Bitcoin lost 46%. The coin-against-coin bet made nothing (+4.9% and -4.5% in its two versions).
- **The profit is concentrated.** BTC, ETH, SOL, BNB and ZEC made 80% of it. Without BTC, ETH, BNB and SOL the Sharpe of the build years falls from 2.1 to 1.3; without the five coins that earned most, picked with hindsight, to 0.6 (+11% a year).
- About half of the return can also be had from ordinary styles such as trend, momentum and carry, if they cost nothing to trade. The other half cannot (+22% a year, t 3.9).
- **The locked year was a check, not a blind test.** From earlier labs I already knew that 2026 was a falling year in which shorts paid, that older book A had made about +60% in it, and that coin-against-coin crowd rules had done badly. The rules and the size were frozen first, but only the time from now on is blind.
- In the crash of 10 October 2025 exchanges closed many winning shorts by force. The test assumes that nobody did that to us; that day gave +10.7%.

## 5. How we would see that it broke

**The alarm: the account is no higher than it was 365 days earlier.** The worst such year so far still made +25%. The alarm was fixed before the locked year was opened, and it is blunt: within two years it goes off in 9% of redrawn histories if the whole edge lasts, in 54% if half is left, in 93% if nothing is left.
So with half the edge it may fire although the book is still worth having, and with none it often needs more than a year. The 35% stop is the hard protection behind it.

Sharper is the crowd reading itself: once a quarter, does it still point the right way on the exchanges used? If it fails on all of them for a year, the reason for the book is gone.

For scale: on hourly closes the longest stretch below a high was 189 days; counted from the brief October 2025 top it was 318 days.

## 6. Size, and the odds of the stop

Three years ahead, past days redrawn in blocks of 20 days, 20,000 histories each. Typical growth a year / chance of the stop:

| Size | Whole edge lasts | Two thirds | **Half** | Nothing left |
|---|---|---|---|---|
| 1.00 | +50% / 0.2% | +30% / 2% | +21% / 6% | -3% / 55% |
| **1.25** | **+64% / 1.9%** | **+37% / 10%** | **+24% / 20%** | -5% / 78% |
| 1.50 | +78% / 8.8% | +41% / 25% | +25% / 41% | -5% / 91% |

The rule for the size was written first: the best growth when half the edge is left, as long as the stop is hit in no more than a quarter of those cases. That gives 1.25.
- It is not a free step. Against 1.00 it adds about 3 points of growth in the half case and raises the stop from 1 in 17 to 1 in 5. If the stop matters more than growth, 1.00 is the calmer choice.
- 1.50 earns no more in the half case and is stopped twice as often. In the past its worst drop was 31.9%, three points from the stop.
- An error in the first version of this study had given 1.00; the corrected one, made before the locked year was opened, gives 1.25 (PROTOCOL.md, addition 6).
- With half the edge left, one year in six loses money at size 1.25, and in 10% of cases the account is still below its start after three years.

## 7. Beside the books that already run

Same account, each at 20% volatility. These drops are read once a day and only serve to compare the books with each other: watched every five minutes, this book at the same size fell 24%, not 12.6%.

| | Whole history: growth a year | Worst drop | Calmar | Sharpe | Locked year: growth | Calmar | Sharpe |
|---|---|---|---|---|---|---|---|
| older book A | +29.8% | 21.3% | 1.40 | 1.38 | +48.7% | 3.51 | 1.91 |
| older book B | +46.4% | 13.2% | 3.52 | 2.00 | +37.4% | 4.54 | 1.67 |
| **this book** | **+48.7%** | **12.6%** | **3.88** | **2.09** | **+45.9%** | **4.08** | **2.01** |
| older book A + older book B | +50.3% | 13.3% | 3.77 | 2.09 | +56.7% | 5.52 | 2.05 |
| this book + older book B | +64.3% | 12.4% | 5.16 | 2.54 | +55.3% | 5.58 | 2.09 |
| all three | +59.0% | 12.6% | 4.67 | 2.37 | +62.2% | 5.89 | 2.24 |

- Over the whole history it is the best of the three on its own, and the best pair is this book with older book B.
- **In the locked year swapping older book A for this book would have gained nothing** (+55.3% against +56.7%). Adding it as a third book helped a little (Sharpe 2.24 against 2.05).
- Its days are partly older book A's (correlation 0.55). With older book B the correlation is 0.30, but it was 0.55 in the locked year.
- Two of older book B's settings were chosen with the locked year in view, so its figures are flattered.

## 8. What was tried and thrown out

| Idea | Sharpe, build years | Locked year | Why it failed |
|---|---|---|---|
| sudden moves of the crowd | 0.63 | -27% | too weak |
| one mood index for the whole market | 0.38 | +62% | too weak, no better than luck |
| shorting coins whose longs pay most | 1.07 | +2% | 0.49 from 2022 on, 49% drop |
| a learning model fed with the crowd | 0.63 | +23% | too weak |
| buying after forced selling (two versions) | 0.49, 0.56 | -21%, -2% | too weak |
| coins in hype | 0.23 | -10% | too weak |
| young coins | -0.16 | -14% | squeezed in 2021 |
| lottery-like coins | -0.22 | -55% | loses |
| big traders against small ones | 0.33 | +2% | too weak |
| big tickets | -0.17 | -16% | loses |
| Turkish and token volume | -0.58 | -35% | loses |
| local price premiums | -0.15 | -1% | loses |
| how the crowd reacts to moves | 0.71 | +10% | plain trend does the same |
| noise before the exit | 0.56 | +7% | too weak |
| trapped, coin against coin | 0.43 | -19% | too weak |
| page views; longs who pay for nothing | 0.05, 0.29 | -5%, +4% | too weak |

All 23 ideas together, set to 20% volatility, made +35.1% a year in the build years (Sharpe 1.60, Calmar 2.03) and **+0.6% in the locked year**. The theme as a whole did not pay in 2026; the account ratio did.

## 9. How it was tested

- 281 coins that were liquid at some time, dead ones included; the lists use only what was known on each day. Orders fill five minutes after the hour.
- All rules, marks and the size were written and committed before the locked year was opened ([PROTOCOL.md](PROTOCOL.md)). It was opened once.
- Luck test: 200 copies of every bet with the crowd's data shifted in time. The five ideas beat all of them (their three-exchange versions 97 to 100%).
- Picking the ideas at each New Year on the past alone gives +40.8% a year for 2022 to 2025 (Sharpe 1.73), against +45.1% (1.94) for the book added up the same simple way, at 20% volatility.
- Random halves of the coins: Sharpe 1.10 to 1.83. Eight changes to choices that had been made once and never varied: 1.85 to 2.19.
- The rule was rebuilt from its description by a helper who had not seen the code: +48.5% against +46.0% in the locked year at size 1, daily results 99.7% alike.
- Before mid-2020 the account ratio did not exist, so the main signal could not be tested on the cycle before.

**A mistake found and fixed before the opening:** OKX's account ratio and the Korean volumes were only available for coins that still trade today, which gives away part of the future. Both were thrown out and everything was run again. The result did not get worse.

## 10. What it needs to run

Hourly account ratios of several exchanges; market data of all liquid coins (20 to 41 in the locked year, up to 91 before); about 100 orders a week. When this report was written it had never traded, not even on paper. It has run on paper since 29 December 2026.
