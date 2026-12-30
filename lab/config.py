"""Dates, paths and money constants. PROTOCOL.md is the plain-words version."""
from pathlib import Path
import pandas as pd

ROOT = Path("C:/opus56-lab")
RAW, ARR, RUNS, RES = ROOT / "data/raw", ROOT / "data/arr", ROOT / "runs", ROOT / "results"
STORE = Path("C:/market-store/data/market")          # shared store of Binance candles, funding and positioning (read only)
_t = lambda s: pd.Timestamp(s, tz="UTC")

T0, T1 = _t("2020-01-01"), _t("2026-12-28")             # first and last hourly close of the arrays
R0, EXAM = _t("2020-07-01"), _t("2025-12-28")           # research years; the exam year starts at EXAM and is locked
PHASES = (("boom", "2020-07-01", "2021-11-10"), ("bear", "2021-11-10", "2022-11-21"), ("bull", "2022-11-21", "2025-10-06"), ("bear 2", "2025-10-06", "2026-12-28"))
PIECES = (("2020H2", "2020-07-01", "2021-01-01"), ("2021", "2021-01-01", "2022-01-01"), ("2022", "2022-01-01", "2023-01-01"), ("2023", "2023-01-01", "2024-01-01"), ("2024", "2024-01-01", "2025-01-01"), ("2025", "2025-01-01", "2025-12-28"))

LIQ_IN, LIQ_OUT, LIQ_AGE = 100e6, 50e6, 60              # liquid list: 30-day median turnover, days of history
BIG_IN, BIG_OUT = 10, 14                                # established big coins: places by 365-day median turnover
FEE, FEE_THIN = 0.0010, 0.0020
MAX_GROSS, BAND = 3.0, 0.01
STOP = 0.35
