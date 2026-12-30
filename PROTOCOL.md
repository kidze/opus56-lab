# opus56-lab: rules, written 2026-12-28 before any result of this lab existed

*Public copy. The rules and their dated additions are as they were. Only the first section was shortened to its content, and what gives away parts or settings of the strategy that was found was cut, so some numbers in the list of additions are missing.*

Later changes are added at the bottom with a date and a reason. Nothing above is edited once results exist.

## 1. The task
Find the best crypto trading rules on the theme "against the crowd of small traders", with any free data, backtested properly. Focus on the last two cycles, with a look at the one before; it should work from here on.

Earlier crowd and trend rules (older book A, older rule C, older book B) are allowed as building blocks and are the bars to beat.

Standing rules that bind here: crypto only; no tiny coins; nothing that needs speed; a book is closed at 35% under its highest mark; the last 12 months are kept out
of every choice; costs and funding inside every number; Calmar by name in every table; one pick, one size.

## 2. Time
| Window | Dates (UTC) | Use |
|---|---|---|
| Third cycle back | 2017-08 -> 2020-06 | a check only, with the few crowd measures that existed then |
| Research years | 2020-07-01 -> 2025-12-28 | all ideas, all choices |
| Exam year | 2025-12-28 -> 2026-12-28 | locked; opened once, after rules and sizes are frozen and committed |

Inside the research years four stretches are always shown: boom (to 2021-11-10), bear (to 2022-11-21), bull (to 2025-10-06), start of the second bear.

**Who knew what.** The session running this lab has notes from earlier labs: Bitcoin roughly halved in the exam year, shorts paid, older book A made about +60% and older book B's rule +23 to +37% in it, coin-against-coin crowd rules did
badly in 2026. So the exam year is a check, not a blind test. Three answers to that: (a) choices are made by the written rules of section 6, not by taste; (b) part of the ideas come from helpers who start blank and are not told
any outcome; (c) crowds that no earlier rule was built on (other exchanges, other kinds of crowd) are used as separate witnesses. The only fully blind test is the time after 2026-12-28.

## 3. What may be traded, and at what price
- Binance USDT perpetuals of crypto coins (no stocks, metals, indices, stablecoins).
- **Liquid list:** a coin may be held from the day its median daily turnover of the last 30 days is at least $100M until it falls under $50M; at least 60 days of history. Known at the time, dead coins included.
- **Established big coins:** the 10 coins of that list with the largest median daily turnover over the last 365 days and at least 365 days of history (stay until place 14). This replaces "the seven majors", a list chosen with
  hindsight. Before 2021-07 the 365 days are whatever exists, at least 60.
- Decision at a full hour's close, filled at the price 5 minutes later. Cost 10 bps a fill (20 bps under $100M a day). Always shown too: double costs, and orders 1, 4 and 24 hours late.
- Real funding at every settlement. Total position at most 3 times the account. No trade under 1% of the account times the size (a close always goes).
- One account, marked every hour while searching and every 5 minutes, with the worst price inside the bar, for finalists.

## 4. What a number is allowed to know
Every series carries the moment it was published. A decision at hour H uses: candles up to H; account ratios and open contracts stamped at least 1 hour before H; daily figures only after their day has ended plus their real delay.
Checked for every rule by cutting the data at past moments: no earlier position may change.

## 5. The crowd, and the kinds of ideas
The crowd = small traders. Measures: accounts long against short (Binance, Bybit, OKX, Gate ...), the small traders' share of the dollars (what the top traders do not hold), funding, open contracts, leveraged tokens, forced
liquidations, Korean and Turkish markets, borrowed money, attention (searches, posts, page views), small futures traders, leveraged funds.
Families (each with a small grid fixed before its first run):
1. **lean** - each coin alone: against its crowd when that crowd is unusually one-sided (older book A's idea, wider data).
2. **peers** - big coins against each other: short the ones with the longest crowd, buy the ones with the shortest (older rule C's idea).
3. **wrong side** - go with the trend, only or mostly when the crowd stands against it.
4. **trapped** - against the crowd while it is losing.
5. **rush** - sudden moves of the crowd, held for hours to days.
6. **mood** - one index of many crowd measures for the whole market.
7. **washed out** - buy after the crowd was thrown out.
8. **hype** - against single coins that small traders pile into.
9. **learned** - a simple model fed with the same measures, refitted every year on the past only.
Plus whatever the blank helpers write.

## 6. How an idea survives (research years only)
The unit is the FAMILY with all its settings, not its best setting. A family survives if:
 a. the average account over its whole grid has a Sharpe of at least 0.7 over the research years and 0.5 from 2022 on, and 80% of the settings make money;
 b. that average account makes money in at least 4 of the 6 calendar pieces (2020 H2, 2021, 2022, 2023, 2024, 2025);
 c. **the crowd does the work:** it beats 95% of at least 200 placebos (crowd data moved in time against prices), and what is left after taking out its price-only twin (the same rule fed with the part of the crowd that past prices
    explain), Bitcoin and the basket is above zero with t of at least 1.65;
 d. it makes money at double costs and keeps 70% of its Sharpe with orders 4 hours late;
 e. fed with the crowd of another exchange, where that exists, it still makes money;
 f. no look-ahead (section 4).
Families that miss c but pass the rest may serve only as the trend part of a combination and are named trend, not crowd.

**The book:** all surviving families, equal risk, those that move together more than 0.7 counted as one. Inside a family the average of its settings trades, not the best one. No weights fitted.
**Also always computed, beside it:** the same choice made at each New Year on the past alone (walk-forward), and the average of everything that was tried.
**One pick:** the book, or a single family if its Calmar in the research years from 2022 on beats the book's by more than a quarter AND it wins in at least 4 of 6 pieces.

## 7. Size
Fixed before the exam from the research years (5-minute marks): days redrawn in 20-day blocks, three years, the 35% stop applied, with the whole past edge, two thirds, half and a third of it. **The size** = the one with the best typical
growth when half the edge lasts, but never a size at which the stop is hit in more than 25% of those half-edge runs. The next larger step is shown as "aggressive" with its odds.

## 8. The exam
Frozen files, sizes and this protocol are committed first; then the year is opened once for everything together. Marks: **good** = Calmar of at least 1 and a drop inside 35%; **passes** = makes money inside 35%; **fails** = anything else.
No second pick, no repair.

## 9. Past and plan
Every result is given as two numbers: what the backtest made, and what to plan with. Plan = half the Sharpe of the average of settings (not the pick) from 2022 on, or the exam year's Sharpe if that is lower, turned into growth at the
chosen size.

## 10. Checks before any number is read out
1. Money by hand: longs, shorts, funding, costs, positions still open. 2. The account against an independently written slow one, and older book A's known result reproduced. 3. Every input rebuilt on data cut at past moments.
4. Outside series checked for publication time by a helper who did not load them. 5. Code and timing read by someone who did not write it. 6. Finalists rebuilt from words by a helper who has not seen the code.
No order, no paper book and no change to another project comes out of this lab by itself.

---
# Additions (nothing above was changed)

**2026-12-28, before the exam year was opened:**
1. **Families.** Nineteen more were added to the nine of section 5, each with its settings written down before its first run, nine of them rules of the blank helpers. The list was closed at 28 with the fourth batch. *(Which versions passed and what they read is private.)*
2. **Trading threshold.** "1% of the account times the size" is read as: the book at 20% volatility a year is size 1 and has the 1% threshold; both grow together from there.
5. **Worst drop** is read on 5-minute marks with every long at its low and every short at its high of the same five minutes.
6. **Size study, a correction made after seeing its first output.** The first version assumed that the best moment of a day always comes before its worst. On one day (the crash of 2025-10-10) the real order was the other way round, which gave a stop the real account
   never came near (42.7% stopped with the whole edge at size 1.25, where the real worst drop was 26.4%). It was replaced by the real 5-minute order inside each day. The answer of the written rule moved from size 1 to size 1.25; size 1.5 is the "aggressive" step.
7. **What the exam shows.** One script, rehearsed on 2025 before the opening. The pick is the book at the chosen size. The families alone, the ideas that failed, the average of all ideas, older book A, older book B and older rule C are shown beside it for information;
   none of them can become the pick.
8. **Alarm.** Fixed before the opening: the book counts as broken when 365 days in a row have made nothing (at size 1.25 this happens within two years in 11% of redraws with the whole edge, 56% with half, 93% with none), or at the 35% stop.
9. **Data that exists only for coins which still trade today** (found by the publication-time helper; written before anything was run again). No number was used before it was public. But OKX's account ratio and the Korean prices and volumes were downloaded from
   lists of coins the exchanges still carry, and they serve nothing for the ones they dropped. Share of listed coin-days with data, living against dead coins: OKX 68% / 0%, Upbit 54% / 4%, Bithumb 73% / 4%; Binance 100% / 97%, Bybit 90% / 79% (later listings), Gate 99% / 98%.
   So the mere presence of such a number says something about the future. No free source fills the gap (Upbit, Bithumb and OKX asked for dropped coins: nothing; another archive wants a key). Rule: **an input that serves the living and not the dead is thrown out everywhere, by
   plain removal, whatever that does to the result.** All families that used them are judged again by the same marks, with fresh placebos where they apply; the book, the size study and every table are made again. The arrays are moved out of reach so that no rule can load them.
   One gap stays: the old LUNA has no crowd reading before 2021-12 (Binance's archive starts there, the daily source returns nothing); it was on the big list from 2021-03-30 to 06-30 and the rules hold nothing in it then.
10. **The book after addition 9** (written before the opening). The changed families were judged again with fresh placebos. The helpers' six rules still fail. The book at size 1: +50.1% a year, worst drop 22.8% on 5-minute marks, Calmar 2.20, Sharpe 2.12 (from 2022: +53.6%, 2.35, 2.21).
   Section 7 gives **size 1.25** again (half the edge: +24.4% a year typical, 19.8% stopped within three years) and 1.5 as "aggressive" (+24.7%, 40.9%). The alarm of addition 8 at size 1.25 goes off within two years in 9% of redraws with the whole edge, 54% with half, 93% with none.
   Plan before the opening: Sharpe 1.10 (half of 2.21), about +24% a year at size 1.25; the exam's Sharpe replaces it if it is lower.
