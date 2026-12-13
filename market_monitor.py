"""Daily US Treasury Market Monitor for BQuant Desktop.

Run %run market_monitor.py, then e.g.
figures = main(report_date="2026-12-10", close_time_et="15:00")
run_self_tests() uses synthetic observations only. Use show=False to build
without displaying. Inspect figure.layout.meta for snapshot diagnostics.

Bloomberg mode requires locally verified adapters. See BQUANT_CHECKS below.
There is no automatic substitution of daily prices, proxies or mock data.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import math
from typing import Callable
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


# ----- User settings --------------------------------------------------------
MODE = "mock"
REPORT_DATE = None
AS_OF = None
CLOSE_TIME_ET = "17:00"
TOKYO_START_JST = "08:00"
LONDON_START_LOCAL = "08:00"
NY_START_LOCAL = "08:00"
INTRADAY_INTERVAL_MINUTES = 5
INTRADAY_START_OVERRIDE = None
INTRADAY_END_OVERRIDE = None
SNAPSHOT_MAX_AGE_MINUTES = 5
STRICT_DATA_VALIDATION = True
ALLOW_PROXY_SERIES = False
ALLOW_UNVERIFIED_CLOSE = False  # Reserved. Never relax unit/time/source checks.
EARLY_CLOSE_POLICY = "actual"  # "actual" or "unavailable"
FIGURE_WIDTH = 800
PNG_SCALE = 2
HEIGHTS = (350, 300, 346)
RENDERER = "plotly_mimetype+notebook"
MOCK_SEED = 372
MOCK_FINALIZATION_MINUTES = 10
MOCK_PUBLICATION_SECONDS = 15
# Fixed simulation clocks. Moving an analytical marker must never reprice a yield.
MOCK_START_JST = "07:00"
MOCK_LONDON_ACTIVITY = "08:00"
MOCK_NY_ACTIVITY = "08:00"
MOCK_ROLL_DATE = "2026-12-10"

TZ_TOKYO = ZoneInfo("Asia/Tokyo")
TZ_LONDON = ZoneInfo("Europe/London")
TZ_NY = ZoneInfo("America/New_York")
UTC = timezone.utc
DAY = timedelta(days=1)

TREASURY_TICKERS = {
    "2Y": "USGG2YR Index", "3Y": "USGG3YR Index", "5Y": "USGG5YR Index",
    "7Y": "USGG7YR Index", "10Y": "USGG10YR Index",
    "20Y": "USGG20YR Index", "30Y": "USGG30YR Index",
}
TENORS = tuple(TREASURY_TICKERS)
TENOR_COLORS = {
    "2Y": "#172B3A", "5Y": "#477EA4", "10Y": "#16816B", "30Y": "#AC792D",
}
SECTORS = (
    "Information Technology", "Communication Services", "Consumer Discretionary",
    "Financials", "Industrials", "Materials", "Health Care", "Real Estate",
    "Consumer Staples", "Utilities", "Energy",
)
SHORT_NAMES = dict(zip(SECTORS, (
    "Technology", "Comm. Services", "Discretionary", "Financials", "Industrials",
    "Materials", "Health Care", "Real Estate", "Staples", "Utilities", "Energy",
)))


@dataclass(frozen=True)
class Instrument:
    market: str
    unit: str  # Change unit. The mock spread level is already in bp.
    precision: int
    mock_level: float
    ticker: str | None = None
    pricing_source: str | None = None


CROSS = {
    "SPX": Instrument("equity", "%", 2, 6750, "SPX Index"),
    "NDX": Instrument("equity", "%", 2, 24810),
    "RTY": Instrument("equity", "%", 2, 2365),
    "VIX": Instrument("vol", "pt", 2, 17),
    "MOVE": Instrument("rates", "pt", 2, 79),
    "DXY": Instrument("fx", "%", 2, 101),
    "USDJPY": Instrument("fx", "%", 2, 153),
    "EURUSD": Instrument("fx", "%", 4, 1.15),
    "WTI": Instrument("oil", "%", 2, 64),
    "Gold": Instrument("metal", "%", 2, 3910),
    "CDX IG": Instrument("credit", "bp", 1, 56),
    "CDX HY": Instrument("credit", "pt", 2, 104),
}
SECTOR_INDICES = {s: Instrument("equity", "%", 2, 800 + 90*i)
                  for i, s in enumerate(SECTORS)}
ASSETS = {**CROSS, **SECTOR_INDICES}
# Simulation only. Relative sector weights in SECTORS order, not index data.
MOCK_SECTOR_WEIGHTS = (33, 10, 10, 14, 8, 2, 10, 2, 6, 2, 3)
# Illustrative clocks only. No implied settlement convention for Bloomberg.
MOCK_CLOSE_ET = {
    "treasury": "17:00", "equity": "16:00", "vol": "16:15", "rates": "17:00",
    "fx": "17:00", "oil": "14:30", "metal": "13:30", "credit": "16:00",
}
CALENDAR_CODES = {
    "USGG10YR Index": "US", "SPX Index": "#A", "TY1 Comdty": "CB", "USD Curncy": "FD",
}
# Add market -> ISO date sets, or market -> {ISO date: HH:MM ET}.
EXCEPTIONAL_OPEN = {"treasury": {"2026-04-03"}}
EXCEPTIONAL_CLOSED = {
    "treasury": {"2026-11-11", "2026-11-26"},
    "equity": {"2026-04-03", "2026-11-26"},
}
EARLY_CLOSE_ET = {
    "treasury": {"2026-11-27": "14:00"}, "equity": {"2026-11-27": "13:00"},
}
# Optional local adapters. Leave unset until verified in BQuant.
TRADING_CALENDAR: Callable | None = None
DAILY_ADAPTER: Callable | None = None
INTRADAY_ADAPTER: Callable | None = None
SNAPSHOT_ADAPTER: Callable | None = None
BENCHMARK_ADAPTER: Callable | None = None

COLORS = {
    "background": "#FFFFFF", "primary": "#172B3A", "positive": "#19815D",
    "negative": "#BD4749", "positive_text": "#14734F", "negative_text": "#AA3338",
    "neutral": "#A2A9B0", "previous": "#A2A9B0", "grid": "#E3E6E9",
    "zero_line": "#919AA2", "secondary_text": "#59636D", "muted_text": "#727B84",
}
NAVY, WHITE, GREY, GRID = (COLORS[k] for k in ("primary", "background", "secondary_text", "grid"))
FONT = "Arial, Helvetica, sans-serif"
TITLES = ("Treasury Curve", "Treasury Intraday", "Cross Asset")
FILE_NAMES = ("Treasury_Curve", "Treasury_Intraday", "Cross_Asset_SPX_Sectors")


# ----- Session clocks and calendars ----------------------------------------
def aware(value) -> datetime:
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError("An explicit timezone or UTC offset is required")
    return stamp.tz_convert("UTC").to_pydatetime(warn=False)


def clock(day: date, hhmm: str, zone=TZ_NY) -> datetime:
    t = time.fromisoformat(hhmm)
    if hhmm != t.strftime("%H:%M"):
        raise ValueError("Use HH:MM in 24-hour time")
    local = datetime.combine(day, t, zone)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise ValueError("Ambiguous or nonexistent local time")
    return local.astimezone(UTC)


def et(ts: datetime) -> str:
    return ts.astimezone(TZ_NY).strftime("%H:%M")


def date_text(day: date) -> str:
    return day.strftime("%d %b %Y").lstrip("0")


def nth_weekday(day: date, weekday: int, n: int = 1) -> date:
    return day + DAY*((weekday-day.weekday()) % 7 + 7*(n-1))


def observed(day: date) -> date:
    return day + DAY*{5: -1, 6: 1}.get(day.weekday(), 0)


def good_friday(year: int) -> date:
    # Gregorian computus
    a, b, c = year % 19, year // 100, year % 100
    h = (19*a + b - b//4 - (b-(b+8)//25+1)//3 + 15) % 30
    k = (32 + 2*(b % 4) + 2*(c//4) - h - c % 4) % 7
    month, d = divmod(h + k - 7*((a + 11*h + 22*k)//451) + 114, 31)
    return date(year, month, d+1) - 2*DAY


@lru_cache(None)
def mock_holidays(year: int, market: str) -> tuple[set, dict]:
    """Illustrative US rules. Neither a historical exchange calendar nor live input."""
    def md(m, d):
        return date(year, m, d)
    thanks = nth_weekday(md(11, 1), 3, 4)
    friday = good_friday(year)
    closed = {md(1, 1), observed(md(12, 25))}
    if md(1, 1).weekday() == 6:
        closed.add(md(1, 2))
    early = {}
    if market == "fx":
        return closed, early
    closed.update({thanks, friday, observed(md(7, 4)), nth_weekday(md(1, 1), 0, 3),
                   nth_weekday(md(2, 1), 0, 3), nth_weekday(md(5, 25), 0),
                   nth_weekday(md(9, 1), 0)})
    if year >= 2022:
        closed.add(observed(md(6, 19)))
    if market in {"treasury", "rates", "credit"}:
        closed.update({observed(md(11, 11)), nth_weekday(md(10, 1), 0, 2)})
        early.update({d: "14:00" for d in (thanks+DAY, md(12, 24), md(12, 31),
                                          observed(md(7, 4))-DAY, friday-DAY,
                                          nth_weekday(md(5, 25), 0)-3*DAY)})
        if year == 2026:  # Time is a mock assumption. Only shortened status was verified.
            closed.discard(friday)
            early[friday] = "12:00"
            early.pop(friday-DAY)
    else:
        early.update({d: "13:00" for d in (thanks+DAY, md(12, 24), md(7, 3))})
    return closed, early


@dataclass(frozen=True)
class Session:
    day: date
    close: datetime | None
    early: bool = False
    lag_minutes: int = 0


def session(market: str, day: date, mode: str, calendars=None) -> Session:
    key = day.isoformat()
    if mode == "mock":
        holidays, early = mock_holidays(day.year, market)
        hours = early.get(day, MOCK_CLOSE_ET[market])
        opened = day.weekday() < 5 and day not in holidays
        short, lag = day in early, MOCK_FINALIZATION_MINUTES
    else:
        # Adapter must resolve trading status separately from settlement and observations.
        opened, hours, short, lag = TRADING_CALENDAR(market, day, calendars)
        if not isinstance(opened, bool) or not isinstance(short, bool) or lag < 0:
            raise ValueError("Unverified trading calendar or publication lag")
    if key in EXCEPTIONAL_OPEN.get(market, ()):
        opened = True
    if key in EXCEPTIONAL_CLOSED.get(market, ()):
        opened = False
    if key in EARLY_CLOSE_ET.get(market, {}):
        short, hours = True, EARLY_CLOSE_ET[market][key]
    return Session(day, clock(day, hours) if opened else None, opened and short, lag)


def previous(market: str, day: date, mode: str, calendars=None) -> Session:
    for n in range(1, 32):
        s = session(market, day-n*DAY, mode, calendars)
        if s.close:
            return s
    raise ValueError(f"No previous {market} session within 31 days")


def completed(as_of: datetime, mode: str, calendars=None) -> date:
    """Wait for the whole daily report, even for a midday Treasury snapshot."""
    day = as_of.astimezone(TZ_NY).date()
    for n in range(32):
        d = day - n*DAY
        if session("treasury", d, mode, calendars).close:
            sessions = [session(m, d, mode, calendars) for m in MOCK_CLOSE_ET]
            if all(not s.close or s.close + timedelta(minutes=s.lag_minutes) <= as_of
                   for s in sessions):
                return d
    raise ValueError("No completed Treasury session within 31 days")


def target(s: Session, convention: str, policy: str) -> datetime | None:
    requested = clock(s.day, convention)
    if not s.close:
        return None
    if requested <= s.close:
        return requested
    if not s.early:
        raise ValueError("Snapshot is outside the configured Treasury session")
    return s.close if policy == "actual" else None


def window(day: date, end: datetime, as_of: datetime, start_override, end_override,
           tokyo: str) -> tuple[datetime, datetime]:
    start = clock(day, tokyo, TZ_TOKYO)
    left = aware(start_override) if start_override is not None else start
    right = aware(end_override) if end_override is not None else min(end, as_of)
    if left < start or right > end or right > as_of or left >= right:
        raise ValueError("Window must be ordered, within Tokyo start and snapshot, and by AS_OF")
    return left, right


# ----- Bloomberg boundary. No BQL import on any mock path. ------------------
BQUANT_CHECKS = """
Run only in BQuant. Keep output local. These checks display schema, not prices.

import bql
bq = bql.Service()
frame = fetch_daily_data(bq)
print(frame.index.name, frame.dtypes, frame.index.unique().size)
for code, frame in fetch_calendars(bq, date(2026,1,1), date(2026,12,31)).items():
    print(code, frame.index.names, frame.dtypes)
print([name for name in dir(bq.data) if 'intraday' in name.lower()])

Verify in Bloomberg documentation/help and with entitlements before wiring adapters:
1-3. USGG PX_LAST source, close time, finalization, publication/vintages and yield units.
4-6. Historical USGG 15:00/17:00, alternative GT snapshots and BQuant intraday interface.
7-10. Timestamp zone, start/end bar semantics, five-minute coverage and retention.
11. Historical benchmark selection, auction/roll transitions, yield basis and source.
12-14. Sector price indices, cross-asset mappings, settlement times, contract rolls,
       CDX IG spread and HY price quotation.
15-17. Trading vs settlement calendars, early closes and calendar response normalization.
18. Test the camera download and Outlook insertion locally using mock mode.
Discovery via dir alone proves neither support nor absence. Compare documented native
snapshots against eligible same-series bars around each cutoff locally. Never export data.
"""


def fetch_daily_data(bq) -> pd.DataFrame:
    """Verified relative daily probe only. DATE is not an observation timestamp."""
    ids = ", ".join(repr(x) for x in TREASURY_TICKERS.values())
    query = f"get(px_last) for([{ids}]) with(dates=range(-7d,-1d))"
    return bq.execute(query)[0].df()


def fetch_calendars(bq, start: date, end: date) -> dict:
    """Return raw settlement frames once per code for the whole report range."""
    import bql
    ids = ", ".join(repr(x) for x in CALENDAR_CODES)
    codes = bq.execute(f"get(calendar_code) for([{ids}])")[0].df()["calendar_code"]
    if codes.to_dict() != CALENDAR_CODES or not codes.index.is_unique:
        raise ValueError("Calendar mappings changed. Verify before use.")
    frames = {}
    for code in sorted(set(codes)):
        item = bq.data.calendar_non_settlement_dates(
            calendar_start_date=start.isoformat(), calendar_end_date=end.isoformat(),
            settlement_calendar_code=code)
        frames[code] = bq.execute(bql.Request("USD Curncy", item))[0].df()
    return frames


def bloomberg_context(anchor: date):
    if TRADING_CALENDAR is None:
        raise RuntimeError("Bloomberg trading schedules and publication times unverified. "
                           "Run print(BQUANT_CHECKS) in BQuant. No mock fallback.")
    import bql
    bq = bql.Service()
    return bq, fetch_calendars(bq, anchor-62*DAY, anchor)


def fetch_intraday_data(bq, day: date, as_of: datetime) -> pd.DataFrame:
    """Validated same-series yields only. Missing history stays unavailable."""
    if INTRADAY_ADAPTER is None:
        return pd.DataFrame()
    return INTRADAY_ADAPTER(bq, day, as_of)


def fetch_snapshot(bq, day: date, at: datetime, as_of: datetime) -> pd.DataFrame:
    """Optional verified native observations. No assumption about PX_LAST."""
    if SNAPSHOT_ADAPTER is None:
        return pd.DataFrame()
    return SNAPSHOT_ADAPTER(bq, day, at, as_of)


def resolve_historical_benchmark(tenor: str, day: date, mode: str, approved: bool) -> str:
    if not approved:
        raise PermissionError("Security proxy requires explicit approval")
    if mode == "mock":
        return f"mock-{tenor}-{'B' if day >= date.fromisoformat(MOCK_ROLL_DATE) else 'A'}"
    if BENCHMARK_ADAPTER is None:
        raise RuntimeError("Historical benchmark selection and rolls unverified")
    return BENCHMARK_ADAPTER(tenor, day)


# ----- Synthetic feeds ------------------------------------------------------
def rng(day: date, stream: int = 0) -> np.random.Generator:
    return np.random.default_rng([MOCK_SEED, day.toordinal(), stream])


def synthetic_daily(start: date, end: date) -> pd.DataFrame:
    """Raw ID-indexed BQL-shaped fixture, including NaN dates and holiday prints."""
    rows = []
    for stamp in pd.date_range(start, end):
        d = stamp.date()
        draws = rng(d, 1).normal(size=len(ASSETS)+1)
        # Use a synthetic basket so the headline and its constituents co-move.
        shocks = dict(zip(ASSETS, draws[1:]))
        shocks["SPX"] = np.average([shocks[t] for t in SECTORS], weights=MOCK_SECTOR_WEIGHTS)
        if "NDX" in shocks:
            shocks["NDX"] = .7*shocks[SECTORS[0]] + .3*shocks["NDX"]
        for name, spec in ASSETS.items():
            risk = draws[0] if spec.market == "equity" else 0
            scale = {"fx": .003, "vol": .055, "rates": .027, "oil": .014,
                     "metal": .009}.get(spec.market, .006)
            level = spec.mock_level*(1 + scale*(shocks[name] + .65*risk))
            if not session(spec.market, d, "mock").close:
                level = np.nan
            rows.append((spec.ticker or name, stamp, "USD", level))
        for i, ticker in enumerate(TREASURY_TICKERS.values()):
            ref = d-DAY if d.isoformat() == "2026-11-26" else d
            if d.isoformat() == "2026-11-11" and i == 0:
                ref = d-DAY
            level = np.nan if d.weekday() > 4 else 3.6 + i*.12 + rng(ref, 2).normal()*.03
            rows.append((ticker, stamp, "USD", level))
    return pd.DataFrame(rows, columns=["ID", "DATE", "CURRENCY", "px_last"]).set_index("ID")


@lru_cache(24)
def mock_moves(s: Session) -> tuple[pd.DatetimeIndex, np.ndarray]:
    """Session innovations in bp including overnight, parallel and slope shocks."""
    d = s.day
    times = pd.date_range(clock(d, MOCK_START_JST, TZ_TOKYO), s.close, freq="min")
    n = len(times)
    if not n:
        raise ValueError("Tokyo start must precede Treasury close")
    gen = rng(d)
    scale = np.where(times >= clock(d, MOCK_NY_ACTIVITY), .135,
                     np.where(times >= clock(d, MOCK_LONDON_ACTIVITY, TZ_LONDON), .079, .049))
    level, slope = (gen.normal(size=(2, n))*scale).cumsum(axis=1)
    slope *= .60
    for hhmm, size in [("08:30", 2.4), ("10:00", 1.1), ("13:00", .8)]:
        after = times >= clock(d, hhmm)
        level[after] += gen.normal()*size
        slope[after] += gen.normal()*size*.45
    shift = gen.normal(size=2)*[1.2, .6]
    twist = np.linspace(-1, 1, len(TENORS))[:, None]
    noise = (gen.normal(size=(len(TENORS), n))*scale*.28).cumsum(axis=1)
    return times, level + shift[0] + twist*(slope+shift[1]) + noise


def synthetic_ticks(s: Session, proxy: bool = False) -> pd.DataFrame:
    """One minute observations. Draws are independent of query time and display grid."""
    if not s.close:
        return pd.DataFrame()
    d = s.day
    times, moves = mock_moves(s)
    base = np.array([3.684, 3.691, 3.762, 3.875, 4.042, 4.511, 4.579])
    # Carry recent innovations into the next open with gradual mean reversion.
    prior = s
    for weight in np.arange(12, 0, -1)/12:
        prior = previous("treasury", prior.day, "mock")
        base += weight * mock_moves(prior)[1][:, -1]/100
    rows = []
    for i, name in enumerate(TENORS):
        y = base[i] + moves[i]/100
        ticker = resolve_historical_benchmark(name, d, "mock", True) if proxy else TREASURY_TICKERS[name]
        rows.append(pd.DataFrame(dict(
            instrument=name, session_date=d, timestamp=times, semantics="tick", minutes=0,
            available_timestamp=times + pd.Timedelta(seconds=MOCK_PUBLICATION_SECONDS),
            value=y.round(5), unit="percent", source_ticker=ticker,
            pricing_source="Synthetic", snapshot_method="intraday", is_proxy=proxy)))
    return pd.concat(rows, ignore_index=True)


def normalize_daily(raw: pd.DataFrame, mode: str, calendars=None) -> pd.DataFrame:
    """Convert verified daily rows using a separately verified session clock.

    Live adapter must supply instrument IDs for mapped series, available_timestamp
    (nullable), pricing_source and contract (stable index ID or dated contract).
    Daily values must be in instrument units, with comparable contracts on both dates.
    """
    df = raw.reset_index()
    if df.DATE.dt.tz is not None or not df.DATE.eq(df.DATE.dt.normalize()).all():
        raise ValueError("Expected timezone-naive session dates at midnight")
    ids = {v.ticker or k: k for k, v in ASSETS.items() if mode == "mock" or v.ticker}
    rows = []
    for r in df.itertuples():
        if r.ID not in ids:
            continue
        name, d = ids[r.ID], r.DATE.date()
        spec = ASSETS[name]
        s = session(spec.market, d, mode, calendars)
        if not s.close:
            continue
        if mode == "mock":
            published = s.close + timedelta(minutes=s.lag_minutes)
            source, contract = "Synthetic", name
        else:
            if not spec.pricing_source or r.pricing_source != spec.pricing_source:
                raise ValueError(f"Unverified pricing source for {name}")
            published, source, contract = r.available_timestamp, r.pricing_source, r.contract
            if pd.notna(published):
                published = aware(published)
                if published < s.close:
                    raise ValueError(f"Publication precedes close for {name}")
        rows.append((name, d, s.close, published, r.px_last, source, contract))
    return pd.DataFrame(rows, columns=["instrument", "session_date", "actual_timestamp",
                                       "available_timestamp", "value", "pricing_source", "contract"])


# ----- Validation and financial calculations --------------------------------
def normalize_ticks(raw: pd.DataFrame, s: Session, as_of: datetime, mode: str,
                    allow_proxy: bool = False) -> pd.DataFrame:
    """Adapters declare tick, start or end and duration in minutes.

    actual_timestamp is the last information time included in the observation.
    A start-stamped bar becomes eligible only at its end. No guessed timezone.
    """
    if raw.empty or not s.close:
        return pd.DataFrame()
    df = raw.copy()
    if not set(df.semantics.unique()) <= {"tick", "start", "end"}:
        raise ValueError("Unknown timestamp semantics")
    if not ((df.semantics.eq("tick") & df.minutes.eq(0)) |
            (df.semantics.ne("tick") & df.minutes.gt(0))).all():
        raise ValueError("Invalid bar duration")
    if not df.session_date.eq(s.day).all() or not set(df.instrument.unique()) <= set(TENORS):
        raise ValueError("Inconsistent Treasury session or tenor")
    if not df.unit.eq("percent").all():
        raise ValueError("Confirm yield units in percentage points")
    if df.is_proxy.nunique(dropna=False) != 1 or not isinstance(df.is_proxy.iloc[0], (bool, np.bool_)):
        raise ValueError("Mixed or unknown proxy status")
    for col in ("source_ticker", "pricing_source", "snapshot_method"):
        if not df[col].map(lambda x: isinstance(x, str) and bool(x.strip())).all():
            raise ValueError("Missing Treasury provenance")
    if df.is_proxy.iloc[0]:
        for name, subset in df.groupby("instrument"):
            expected = resolve_historical_benchmark(name, s.day, mode, allow_proxy)
            if not subset.source_ticker.eq(expected).all():
                raise ValueError("Incorrect historical benchmark")
    elif not df.source_ticker.eq(df.instrument.map(TREASURY_TICKERS)).all():
        raise ValueError("Unverified generic series")
    if "available_timestamp" not in df:
        df["available_timestamp"] = pd.NaT
    for col in ("timestamp", "available_timestamp"):
        if isinstance(df[col].dtype, pd.DatetimeTZDtype):
            df[col] = df[col].dt.tz_convert("UTC")
        else:
            df[col] = pd.to_datetime([aware(t) if pd.notna(t) else pd.NaT for t in df[col]], utc=True)
    df["actual_timestamp"] = df.timestamp + pd.to_timedelta(
        df.minutes.where(df.semantics.eq("start"), 0), unit="min")
    if df.actual_timestamp.isna().any() or (df.available_timestamp < df.actual_timestamp).any():
        raise ValueError("Invalid observation or publication time")
    eligible = df.actual_timestamp.le(min(as_of, s.close)) & (
        df.available_timestamp.isna() | df.available_timestamp.le(as_of))
    df = df.loc[eligible].sort_values("actual_timestamp")
    if df.duplicated(["instrument", "actual_timestamp"]).any():
        raise ValueError("Duplicate Treasury observations")
    if df.pricing_source.nunique() > 1 or (df.groupby("instrument").source_ticker.nunique() > 1).any():
        raise ValueError("Mixed pricing sources or benchmark roll")
    return df


def extract_snapshot(df: pd.DataFrame, s: Session, requested: datetime, at: datetime | None,
                     as_of: datetime, max_age: float) -> tuple[dict, str]:
    if not s.close:
        return {}, "Closed"
    if at is None:
        return {}, "Unavailable after early close"
    if at > as_of:
        return {}, "Snapshot after as-of"
    if df.empty:
        return {}, "Snapshot unavailable"
    subset = df[df.actual_timestamp <= at].drop_duplicates("instrument", keep="last")
    result = {}
    for r in subset.itertuples():
        age = (at-r.actual_timestamp).total_seconds()/60
        if age > max_age or pd.isna(r.value) or not math.isfinite(r.value):
            continue
        result[r.instrument] = dict(
            instrument=r.instrument, tenor=r.instrument, session_date=s.day.isoformat(),
            requested_timestamp=requested.isoformat(), effective_timestamp=at.isoformat(),
            actual_timestamp=r.actual_timestamp.isoformat(),
            available_timestamp=None if pd.isna(r.available_timestamp) else r.available_timestamp.isoformat(),
            source_ticker=r.source_ticker, pricing_source=r.pricing_source,
            yield_unit=r.unit, snapshot_method=r.snapshot_method, is_proxy=bool(r.is_proxy),
            is_early_close=s.early, observation_age=age,
            quality_status="exact" if not age else "within tolerance", **{"yield": float(r.value)})
    absent = [t for t in TENORS if t not in result]
    status = ("Missing or stale " + ", ".join(absent)) if absent else ""
    return result, status


def compatible(a: dict, b: dict) -> str:
    if a["is_proxy"] != b["is_proxy"]:
        return "Inconsistent proxy status"
    if a["source_ticker"] != b["source_ticker"]:
        return "Benchmark roll" if a["is_proxy"] else "Series changed"
    if a["pricing_source"] != b["pricing_source"]:
        return "Pricing source changed"
    return ""


def bp(latest, prior):
    return (latest-prior)*100


def daily_change(latest: float, prior: float, unit: str) -> float:
    if unit == "%":
        if prior == 0:
            raise ValueError("Zero return denominator")
        return (latest/prior-1)*100
    if unit in {"bp", "pt"}:
        return latest-prior
    raise ValueError("Unknown daily change unit")


def asset_results(df: pd.DataFrame, day: date, as_of: datetime, mode: str,
                  calendars=None) -> dict:
    values = {}
    for name, spec in ASSETS.items():
        cur = session(spec.market, day, mode, calendars)
        prev = previous(spec.market, day, mode, calendars)
        obs = df.loc[df.instrument == name]
        status, last, change = "", None, None
        pair = []
        for s in (cur, prev):
            if not s.close:
                status = "Closed"
            elif s.close > as_of:
                status = "Pending"
            else:
                row = obs[obs.session_date == s.day]
                if len(row) > 1:
                    status = "Duplicate"
                elif row.empty or row.actual_timestamp.iloc[0] != s.close:
                    status = "Missing"
                elif (row.available_timestamp.iloc[0] if pd.notna(row.available_timestamp.iloc[0])
                      else s.close + timedelta(minutes=s.lag_minutes)) > as_of:
                    status = "Pending"
                elif pd.isna(row.value.iloc[0]) or not np.isfinite(row.value.iloc[0]):
                    status = "Missing"
                else:
                    pair.append(row.iloc[0])
            if status:
                break
        if pair:
            last = float(pair[0].value)
        if len(pair) == 2:
            a, b = pair
            if pd.isna(a.contract) or pd.isna(b.contract) or a.contract != b.contract:
                status = "Roll"
            elif a.pricing_source != b.pricing_source:
                status = "Source"
            elif spec.unit == "%" and b.value == 0:
                status = "Invalid"
            else:
                change = daily_change(last, float(b.value), spec.unit)
        values[name] = dict(last=last, change=change, status=status,
                            previous=prev.day.isoformat(), early=cur.early)
    return values


def intraday_changes(ticks: pd.DataFrame, base: dict, left: datetime, right: datetime,
                     interval: int, max_age: float) -> pd.DataFrame:
    """Last print in each interval. A print cannot populate two intervals."""
    if ticks.empty:
        return pd.DataFrame()
    grid = pd.date_range(left, right, freq=f"{interval}min")
    if grid[-1] < right:
        grid = grid.append(pd.DatetimeIndex([right]))
    result = pd.DataFrame(index=grid)
    actual_times = {}
    for name in TENOR_COLORS:
        rows = ticks[(ticks.instrument == name) & (ticks.actual_timestamp >= left) &
                     (ticks.actual_timestamp <= right)]
        if name not in base or rows.empty:
            result[name] = np.nan
            continue
        reason = compatible(rows.iloc[0], base[name])
        if reason:
            raise ValueError(reason)
        stamps = pd.DatetimeIndex(rows.actual_timestamp)
        bins = grid.searchsorted(stamps)
        keep = ~pd.Index(bins).duplicated(keep="last")
        stamps, bins = stamps[keep], bins[keep]
        fresh = grid[bins]-stamps <= pd.Timedelta(minutes=max_age)
        vals = rows.value.to_numpy(dtype=float)[keep][fresh]
        result[name] = np.nan
        result.loc[grid[bins[fresh]], name] = bp(vals, base[name]["yield"])
        # Draw a delayed final print at its actual time, never at the bin edge.
        axis = grid.to_numpy(copy=True)
        axis[bins[fresh]] = stamps[fresh].to_numpy()
        actual_times[name] = pd.DatetimeIndex(axis)
    result = result.replace([np.inf, -np.inf], np.nan)
    result.attrs["times"] = actual_times
    return result


def treasury_data(day: date, as_of: datetime, mode: str, bq, calendars, convention: str,
                  policy: str, interval: int, max_age: float, start_override, end_override,
                  tokyo: str, london: str, ny: str, allow_proxy: bool, strict: bool) -> dict:
    cur = session("treasury", day, mode, calendars)
    prev = previous("treasury", day, mode, calendars)
    end, baseline = (target(s, convention, policy) for s in (cur, prev))
    cutoff = end or cur.close or clock(day, convention)
    opening = clock(day, tokyo, TZ_TOKYO)
    bounds = None
    if start_override is not None or end_override is not None or as_of > opening:
        bounds = window(day, cutoff, as_of, start_override, end_override, tokyo)
    data = dict(day=day, cur=cur, prev=prev, end=end, baseline=baseline, bounds=bounds,
                convention=convention, current={}, prior={}, series=pd.DataFrame(),
                curve_status="", line_status="", london=clock(day, london, TZ_LONDON),
                ny=clock(day, ny), notes=[])
    if not cur.close or end is None or baseline is None:
        reason = "Treasury market closed" if not cur.close else "Early close · snapshot unavailable"
        data.update(curve_status=reason, line_status=reason)
        return data

    def observations(s, at):
        if mode == "mock":
            feed = synthetic_ticks(s)
            native = pd.DataFrame()
        else:
            feed = fetch_intraday_data(bq, s.day, as_of)
            native = fetch_snapshot(bq, s.day, at, as_of) if at <= as_of else pd.DataFrame()
        ticks = normalize_ticks(feed, s, as_of, mode, allow_proxy)
        frames = [ticks]
        if not native.empty:
            frames.insert(0, normalize_ticks(native, s, as_of, mode, allow_proxy))
        for frame in frames:
            snap, reason = extract_snapshot(frame, s, clock(s.day, convention), at, as_of, max_age)
            if not reason:
                break
        return snap, reason, ticks

    try:
        prior, p_reason, _ = observations(prev, baseline)
        current, reason, ticks = observations(cur, end)
        data.update(current=current, prior=prior)
        for name in current.keys() & prior.keys():
            issue = compatible(current[name], prior[name])
            if issue:
                raise ValueError(issue)
        data["curve_status"] = reason or ("Previous · "+p_reason if p_reason else "")
        if not bounds:
            data["line_status"] = "Session has not started"
        elif any(t not in prior for t in TENOR_COLORS):
            data["line_status"] = "Previous snapshot unavailable"
        elif ticks.empty:
            data["line_status"] = "Intraday history unavailable"
        else:
            series = intraday_changes(ticks, prior, *bounds, interval, max_age)
            absent = [t for t in TENOR_COLORS if series[t].isna().all()]
            if absent and (strict or len(absent) == len(TENOR_COLORS)):
                data["line_status"] = "Intraday unavailable · " + ", ".join(absent)
            else:
                if absent:
                    data["notes"].append("Missing " + ", ".join(absent))
                if bounds[1] == end:
                    for t in TENOR_COLORS:
                        final = series[t].iloc[-1]
                        if t in current and np.isfinite(final) and not np.isclose(
                                final, bp(current[t]["yield"], prior[t]["yield"]), atol=1e-7):
                            raise ValueError("Intraday endpoint differs from snapshot")
                data["series"] = series
        records = [*current.values(), *prior.values()]
        if any(r["is_proxy"] for r in records):
            data["notes"].append("Security proxy")
        age = max((r["observation_age"] for r in records), default=0)
        if age:
            data["notes"].append(f"Prints up to {age:g} min before cutoff")
    except (ValueError, PermissionError) as exc:
        data.update(curve_status=str(exc), line_status=str(exc))
    return data


# ----- Plotly design system -------------------------------------------------
def direction(v: float | None, text=False) -> str:
    if v is None or v == 0:
        return COLORS["neutral"]
    return COLORS[("positive" if v > 0 else "negative") + ("_text" if text else "")]


def signed(value: float, digits=1) -> str:
    shown = round(float(value), digits)
    if not shown:
        return f"{0:.{digits}f}"
    return f"{shown:+.{digits}f}".replace("-", "−")


def note(fig, x, y, text, dx=0, dy=0, size=11, color=GREY, anchor="left", **kwargs):
    fig.add_annotation(x=x, y=y, xref="paper", yref="paper", text=text,
                       xanchor=anchor, yanchor="middle", xshift=dx, yshift=dy,
                       showarrow=False, borderpad=0, font=dict(size=size, color=color), **kwargs)


def style(fig, index: int, day: date, mode: str, width: int, header: str, footer: str = ""):
    l, r, t, b = [(58, 54, 66, 48), (42, 65, 68, 48), (16, 16, 48, 30)][index]
    fig.update_layout(
        template="none", width=width, height=HEIGHTS[index], autosize=False,
        margin=dict(l=l, r=r, t=t, b=b, pad=0, autoexpand=False),
        paper_bgcolor=WHITE, plot_bgcolor=WHITE, font=dict(family=FONT, size=12, color=NAVY),
        showlegend=index != 2, legend=dict(orientation="h", x=0, xanchor="left",
            y=1.025, yanchor="bottom", font=dict(size=11), bgcolor="rgba(0,0,0,0)",
            traceorder="normal", itemclick=False, itemdoubleclick=False),
        hoverlabel=dict(font_family=FONT, font_size=12),
    )
    axis = dict(showline=False, ticks="", tickfont=dict(size=11, color=GREY),
                zeroline=False, gridcolor=GRID, gridwidth=.6, fixedrange=True)
    fig.update_xaxes(**axis, showgrid=False)
    fig.update_yaxes(**axis, showgrid=True)
    note(fig, 0, 1, f"<b>{TITLES[index]}</b>", 16-l, t-21, 18, NAVY)
    note(fig, 1, 1, date_text(day) + header, r-36, t-21, 12, GREY, "right")
    label = "Illustrative data" if mode == "mock" else "Historical publication vintages unverified"
    note(fig, 0, 0, label, 16-l, 13-b, 10, COLORS["muted_text"])
    if footer:
        note(fig, 1, 0, footer, r-16, 13-b, 10, GREY, "right")


def unavailable(fig, status: str):
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    note(fig, .5, .5, status, size=14, anchor="center")
    return fig


def snapshot_title(data: dict) -> str:
    convention = data["convention"]
    label = {"15:00": "3pm ET", "17:00": "5pm ET"}.get(convention, convention+" ET snapshot")
    if data["cur"].early:
        if convention > et(data["cur"].close):
            label += " requested"
        label += "  ·  Early close " + et(data["cur"].close) + " ET"
    return "  ·  " + label


def session_label(s: Session, at: datetime) -> str:
    return (s.day.strftime("%d %b").lstrip("0") + "  " + et(at) + " ET" +
            (" (early)" if s.early and s.close == at else ""))


def curve_label_shifts(lines: np.ndarray, i: int, bar: float, height: int,
                       spacing: float) -> tuple[float, float]:
    """Place both labels in screen pixels, accounting for nearby sloping segments."""
    # Measure from the plot bottom. Reserve half the text width on either side
    # of each marker so a steep segment cannot cut through a number.
    centers = np.arange(10, height-9)
    clear = np.ones(len(centers), dtype=bool)
    for line in lines:
        edges = line[i] + (line[max(i-1, 0):i+2] - line[i]) * (19 / spacing)
        clear &= (centers < edges.min()-10) | (centers > edges.max()+10)
    centers = centers[clear]
    rate = lines[0, i]
    outward = 1 if bar >= height/2 else -1
    # Prefer the yield above its marker and the change just outside the bar.
    # Let either label switch sides when the endpoints approach each other.
    def cost(origin, side, offset, flip_penalty):
        delta = (centers-origin)*side
        return np.abs(np.abs(delta)-offset) + flip_penalty*(delta < 0)

    on_bar = (centers > min(height/2, bar)-8) & (centers < max(height/2, bar)+8)
    rate_cost = cost(rate, 1, 14, 5) + 8*on_bar
    score = rate_cost[:, None] + cost(bar, outward, 12, 12)[None, :]
    score[:, np.abs(centers-bar) < 10] = np.inf
    score[np.abs(centers[:, None]-centers) < 19] = np.inf
    y, b = np.unravel_index(score.argmin(), score.shape)
    return float(centers[y]-rate), float(centers[b]-bar)


def figure_curve(data: dict, mode: str, width: int) -> go.Figure:
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    style(fig, 0, data["day"], mode, width, snapshot_title(data), "  ·  ".join(data["notes"]))
    if data["curve_status"]:
        return unavailable(fig, data["curve_status"])
    latest, prior = [np.array([data[key][t]["yield"] for t in TENORS])
                     for key in ("current", "prior")]
    changes = bp(latest, prior)
    lo, hi = min(latest.min(), prior.min()), max(latest.max(), prior.max())
    margin = fig.layout.margin
    height = fig.layout.height - margin.t - margin.b
    spacing = (width - margin.l - margin.r) / len(TENORS)
    # Independent scales on the same canvas, with room for the outermost labels.
    mid = (lo+hi)/2
    half = max(hi-lo, .04)/2 * height/(height-54)
    cap = max(.5, np.max(np.abs(changes)) * height/(height-54))
    fig.update_layout(xaxis=dict(domain=[0, 1], type="category",
                                 categoryorder="array", categoryarray=list(TENORS),
                                 tickfont=dict(size=12, color=NAVY), range=[-.5, 6.5]),
                      yaxis=dict(range=[mid-half, mid+half], nticks=6,
                                 tickformat=".2f", ticksuffix="%"),
                      yaxis2=dict(overlaying="y", side="right",
                                  range=[-cap, cap], showgrid=False, ticksuffix=" bp",
                                  nticks=6, zeroline=False))
    fig.add_shape(type="line", xref="paper", x0=0, x1=.985, yref="y2", y0=0, y1=0,
                  layer="below", line=dict(color=COLORS["zero_line"], width=1, dash="dash"))
    for y, s, at, current in [(prior, data["prev"], data["baseline"], False),
                              (latest, data["cur"], data["end"], True)]:
        fig.add_trace(go.Scatter(
            x=TENORS, y=y, name=session_label(s, at), mode="lines+markers" if current else "lines",
            marker=dict(size=6, color=NAVY), legendrank=1 if current else 2,
            zorder=2 if current else 1,
            line=dict(color=NAVY if current else COLORS["previous"], width=2 if current else 1.4,
                      dash="solid" if current else "dash", shape="linear"),
            hovertemplate="%{x}   %{y:.3f}%<extra>%{fullData.name}</extra>"), secondary_y=False)
    fig.add_trace(go.Bar(x=TENORS, y=changes, width=.44, name="1D change (bp)",
                         opacity=.66, zorder=0, marker_color=[direction(v) for v in changes],
                         showlegend=False,
                         hovertemplate="%{x}   %{y:+.1f} bp<extra></extra>"), secondary_y=True)
    lines = (1 + (np.array([latest, prior])-mid)/half) * height/2
    for i, v in enumerate(changes):
        bar = (1 + v/cap) * height/2
        dy, db = curve_label_shifts(lines, i, bar, height, spacing)
        fig.add_annotation(x=TENORS[i], y=latest[i], text=f"<b>{latest[i]:.3f}</b>",
                           yshift=dy, showarrow=False, font=dict(size=12, color=NAVY),
                           bgcolor="rgba(255,255,255,.88)", borderpad=0)
        fig.add_annotation(x=TENORS[i], y=v, yref="y2", text=signed(v),
                           yshift=db, showarrow=False, bgcolor="rgba(255,255,255,.88)", borderpad=0,
                           font=dict(color=direction(v, True), size=12))
    note(fig, 1, 1, "Yield (%)   /   1D change (bp)", 0, 18, 11, GREY, "right")
    return fig


def separated(values: dict, low: float, high: float, gap: float) -> dict:
    ordered = sorted(values, key=values.get)
    out = {}
    for i, key in enumerate(ordered):
        ceiling = high - gap*(len(ordered)-1-i)
        out[key] = min(ceiling, max(low, values[key]))
        low = out[key]+gap
    return out


def jst_labels(grid: pd.DatetimeIndex) -> tuple[list, list]:
    left, right = grid[0].tz_convert(TZ_TOKYO), grid[-1].tz_convert(TZ_TOKYO)
    minutes = (right-left).total_seconds()/60
    step = next((m for m in [1, 2, 5, 10, 15, 30, 60, 120, 180, 240] if m >= minutes/11), 240)
    ticks = [left]
    for ts in pd.date_range(left.ceil(f"{step}min"), right, freq=f"{step}min"):
        if min(ts-left, right-ts).total_seconds()/60 > .07*minutes:
            ticks.append(ts)
    ticks.append(right)
    labels = [ts.strftime("%H:%M") for ts in ticks]
    for i in range(1, len(ticks)):
        if ticks[i].date() != ticks[i-1].date():
            labels[i] = ticks[i].strftime("%d %b<br>%H:%M")
    return [(t-left).total_seconds()/60 for t in ticks], labels


def figure_intraday(data: dict, mode: str, width: int) -> go.Figure:
    fig = go.Figure()
    notes = list(data["notes"])
    if data["baseline"] and not data["line_status"]:
        notes.append("vs " + session_label(data["prev"], data["baseline"]))
    if data["bounds"] and data["end"] and data["bounds"][1] < data["end"]:
        notes.append("Through " + et(data["bounds"][1]) + " ET")
        if data["curve_status"] == "Snapshot after as-of":
            notes.append("Snapshot pending")
    style(fig, 1, data["day"], mode, width, snapshot_title(data), "  ·  ".join(notes))
    if data["line_status"]:
        return unavailable(fig, data["line_status"])
    df = data["series"]
    grid = df.index
    # Elapsed coordinates avoid browser-dependent timezone conversion.
    x = (grid-grid[0]).total_seconds()/60
    tickvals, labels = jst_labels(grid)
    lo, hi = min(0., df.min().min()), max(0., df.max().max())
    span = max(1., hi-lo)
    low, high = lo-.11*span, hi+.18*span
    fig.update_xaxes(range=[0, x[-1]], tickvals=tickvals, ticktext=labels, tickangle=0)
    fig.update_yaxes(range=[low, high], nticks=6, zeroline=True,
                     zerolinecolor=COLORS["zero_line"], zerolinewidth=1.3)
    note(fig, 1, 1, "Change (bp)   /   JST", 0, 18, 11, GREY, "right")
    for marker, key in [("LDN", "london"), ("NY", "ny")]:
        pos = (data[key]-grid[0]).total_seconds()/60
        if 0 <= pos <= x[-1]:
            fig.add_shape(type="line", x0=pos, x1=pos, yref="paper", y0=0, y1=.9,
                          line=dict(color=COLORS["zero_line"], width=.9, dash="dash"), layer="below")
            note(fig, pos/x[-1], .96, marker, size=10, anchor="center")
    finals = df.iloc[-1].dropna().to_dict()
    positions = separated(finals, low+.05*(high-low), high-.05*(high-low),
                          (high-low)*16/(HEIGHTS[1]-116))
    for t, color in TENOR_COLORS.items():
        actual = df.attrs["times"].get(t, grid)
        times = actual.tz_convert(TZ_TOKYO).strftime("%d %b %H:%M JST")
        fig.add_trace(go.Scatter(x=(actual-grid[0]).total_seconds()/60, y=df[t],
                                 mode="lines", name=t, connectgaps=False,
                                 line=dict(color=color, width=1.7, shape="linear", simplify=False),
                                 customdata=times, hovertemplate="%{customdata}   %{y:+.2f} bp"
                                 "<extra>%{fullData.name}</extra>"))
        if t in finals:
            ya, yb = [(v-low)/(high-low) for v in (finals[t], positions[t])]
            fig.add_shape(type="line", xref="paper", yref="paper",
                          x0=(actual[-1]-grid[0])/(grid[-1]-grid[0]), x1=1+.014,
                          y0=ya, y1=yb, line=dict(color=color, width=.9))
            note(fig, 1, yb, f"<b>{signed(finals[t])}</b>", 13, 0, 12, color)
    return fig


def figure_cross(values: dict, day: date, mode: str, width: int) -> go.Figure:
    fig = make_subplots(rows=1, cols=2, specs=[[{"type": "table"}, {"type": "xy"}]],
                        column_widths=[.415, .355], horizontal_spacing=.23)
    sector_status = {values[t]["status"] for t in SECTORS}
    footer = "Instrument closes" + ("  ·  Early equity close" if values[SECTORS[0]]["early"] else "")
    style(fig, 2, day, mode, width, "", footer)
    note(fig, .477, 1, "<b>SPX Sectors</b>", 0, 27, 18, NAVY)
    names, levels, moves, ink = [], [], [], []
    for name, spec in CROSS.items():
        row = values[name]
        last, move = row["last"], row["change"]
        names.append(name)
        levels.append("—" if last is None else f"{last:,.{spec.precision}f}")
        suffix = "%" if spec.unit == "%" else " " + spec.unit
        moves.append(row["status"] if move is None else signed(move, 1 if spec.unit == "bp" else 2)+suffix)
        ink.append(direction(move, True) if move is not None else GREY)
    row_height = (HEIGHTS[2]-78-28)/len(names)
    align = ["left", "right", "right"]
    fig.add_trace(go.Table(
        columnwidth=[34, 32, 34],
        header=dict(values=["<b>Instrument</b>", "<b>CLS</b>", "<b>1D</b>"], align=align,
                    height=28, fill_color=WHITE, line_width=0, font=dict(color=GREY, size=11)),
        cells=dict(values=[names, levels, moves], align=align, height=row_height,
                   fill_color=WHITE, line_width=0, font=dict(color=[NAVY, NAVY, ink], size=12))),
        row=1, col=1)
    for i in range(len(names)+1):
        y = 1-(28+i*row_height)/(HEIGHTS[2]-78)
        fig.add_shape(type="line", xref="paper", yref="paper", x0=0, x1=.415,
                      y0=y, y1=y, line=dict(color=GRID, width=.65))
    if len(sector_status) == 1 and "" not in sector_status:
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
        note(fig, .735, .5, "Equity close · " + next(iter(sector_status)), anchor="center", size=13)
        return fig
    ordered = sorted(SECTORS, key=lambda t: values[t]["change"]
                     if values[t]["change"] is not None else -math.inf, reverse=True)
    moves = [values[t]["change"] for t in ordered]
    cap = max(.1, max(abs(v) for v in moves if v is not None))*1.78
    fig.update_xaxes(range=[-cap, cap], visible=False)
    fig.update_yaxes(range=[len(ordered)-.5, -.5], visible=False)
    fig.add_shape(type="line", x0=0, x1=0, y0=-.5, y1=len(ordered)-.5,
                  line=dict(color=COLORS["zero_line"], width=.8), layer="below")
    fig.add_trace(go.Bar(x=moves, y=list(range(len(ordered))), orientation="h", width=.52,
                         marker_color=[direction(v) for v in moves], customdata=ordered,
                         hovertemplate="%{customdata}   %{x:+.2f}%<extra></extra>"), row=1, col=2)
    for i, (name, v) in enumerate(zip(ordered, moves)):
        note(fig, .477, 1-(i+.5)/len(ordered), SHORT_NAMES[name], size=12, color=NAVY)
        positive = v is None or v >= 0
        fig.add_annotation(x=v or 0, y=i, text=values[name]["status"] if v is None else signed(v, 2)+"%",
                           xanchor="left" if positive else "right", xshift=4 if positive else -4,
                           showarrow=False, font=dict(color=direction(v, True) if v is not None else GREY,
                                                     size=12))
    return fig


# ----- Rendering ------------------------------------------------------------
def export_config(fig: go.Figure, scale: float = PNG_SCALE) -> dict:
    return dict(displayModeBar=True, displaylogo=False, responsive=False,
                modeBarButtonsToRemove=["select2d", "lasso2d", "autoScale2d", "resetScale2d"],
                toImageButtonOptions=dict(format="png", filename=fig.layout.meta["filename"],
                                          width=fig.layout.width, height=fig.layout.height, scale=scale))


def main(mode: str = MODE, report_date=REPORT_DATE, as_of=AS_OF,
         close_time_et: str = CLOSE_TIME_ET, *, tokyo_start_jst: str = TOKYO_START_JST,
         london_start_local: str = LONDON_START_LOCAL, ny_start_local: str = NY_START_LOCAL,
         intraday_interval_minutes: int = INTRADAY_INTERVAL_MINUTES,
         intraday_start_override=INTRADAY_START_OVERRIDE, intraday_end_override=INTRADAY_END_OVERRIDE,
         snapshot_max_age_minutes: float = SNAPSHOT_MAX_AGE_MINUTES,
         strict_data_validation: bool = STRICT_DATA_VALIDATION,
         allow_proxy_series: bool = ALLOW_PROXY_SERIES,
         early_close_policy: str = EARLY_CLOSE_POLICY, figure_width: int = FIGURE_WIDTH,
         png_scale: float = PNG_SCALE, show: bool = True) -> tuple[go.Figure, ...]:
    """Build three independent figures. An explicit date never rolls back."""
    if mode not in {"mock", "bloomberg"} or early_close_policy not in {"actual", "unavailable"}:
        raise ValueError("Invalid mode or early close policy")
    if (not isinstance(intraday_interval_minutes, int) or intraday_interval_minutes < 1
            or not math.isfinite(snapshot_max_age_minutes) or snapshot_max_age_minutes < 0
            or figure_width < 800 or png_scale <= 0):
        raise ValueError("Check sampling, tolerance, width (minimum 800) and PNG scale")
    now = datetime.now(UTC)
    cutoff = now if as_of is None else min(aware(as_of), now)
    day = date.fromisoformat(str(report_date)) if report_date is not None else None
    anchor = day or cutoff.astimezone(TZ_NY).date()
    bq, calendars = (None, None) if mode == "mock" else bloomberg_context(anchor)
    day = day or completed(cutoff, mode, calendars)
    data = treasury_data(day, cutoff, mode, bq, calendars, close_time_et, early_close_policy,
                         intraday_interval_minutes, snapshot_max_age_minutes,
                         intraday_start_override, intraday_end_override, tokyo_start_jst,
                         london_start_local, ny_start_local, allow_proxy_series, strict_data_validation)
    start = min(previous(m, day, mode, calendars).day for m in MOCK_CLOSE_ET)
    if mode == "mock":
        raw = synthetic_daily(start, day)
    elif DAILY_ADAPTER is not None:
        raw = DAILY_ADAPTER(bq, start, day, cutoff)
    else:
        raise RuntimeError("Instrument closes unverified. See BQUANT_CHECKS.")
    values = asset_results(normalize_daily(raw, mode, calendars), day, cutoff, mode, calendars)
    figures = (figure_curve(data, mode, figure_width), figure_intraday(data, mode, figure_width),
               figure_cross(values, day, mode, figure_width))
    tag = {"15:00": "3PM", "17:00": "5PM"}.get(close_time_et, close_time_et.replace(":", "")+"ET")
    if data["end"] and et(data["end"]) != close_time_et:
        tag += "_Early_" + et(data["end"]).replace(":", "")
    for i, fig in enumerate(figures):
        file_tag = tag if i < 2 else "Instrument_Closes"
        meta = dict(mode=mode, report_date=day.isoformat(), as_of=cutoff.isoformat(),
                    filename=f"{FILE_NAMES[i]}_{day:%Y%m%d}_{file_tag}")
        if i < 2:
            meta.update(current=data["current"], prior=data["prior"],
                        status=data["curve_status" if i == 0 else "line_status"])
        else:
            meta.update(assets=values)
        fig.update_layout(meta=meta)
        if show:
            fig.show(renderer=RENDERER, config=export_config(fig, png_scale))
    return figures


# ----- Synthetic regression suite ------------------------------------------
def run_self_tests() -> str:
    """Run inside BQuant or plain Python. No network, BQL or display required."""
    count = 0

    def check(condition, label):
        nonlocal count
        if not condition:
            raise AssertionError(label)
        count += 1

    def rejects(fn, exc=ValueError):
        try:
            fn()
        except exc:
            check(True, "rejected")
        else:
            raise AssertionError(f"Expected {exc.__name__} at line {fn.__code__.co_firstlineno}")

    def report(d="2026-12-10", **options):
        return main(mode="mock", report_date=d, show=False, **options)

    def us(d, market="treasury"):
        return session(market, date.fromisoformat(d), "mock")

    d = date(2026, 12, 10)
    s = us("2026-12-10")
    at, after = clock(d, "15:00"), clock(d, "18:00")
    minute = timedelta(minutes=1)
    check(np.isclose(bp(4.1, 4.0), 10), "percentage points to bp")
    check(np.isclose(daily_change(99, 100, "%"), -1), "percentage return")
    check(daily_change(56, 55.5, "bp") == .5, "credit spread")
    check(daily_change(99.75, 100, "pt") == -.25, "credit price")
    rejects(lambda: daily_change(100, 0, "%"))
    rejects(lambda: aware("2026-12-10 14:00"))
    rejects(lambda: clock(date(2026, 3, 8), "02:30"))
    rejects(lambda: clock(date(2026, 11, 1), "01:30"))
    for month, day, london_utc, ny_utc in [(3, 6, 8, 13), (3, 9, 8, 12), (3, 30, 7, 12),
                                             (10, 26, 8, 12), (11, 2, 8, 13)]:
        stamp = date(2026, month, day)
        check(clock(stamp, "08:00", TZ_LONDON).hour == london_utc, "UK DST")
        check(clock(stamp, "08:00").hour == ny_utc, "US DST")
    check(at.astimezone(TZ_TOKYO).date() == d+DAY, "JST date rollover")
    check(completed(aware("2026-12-14T08:00:00+09:00"), "mock") == d+DAY, "Monday Tokyo")
    check(completed(at, "mock") == d-DAY, "unfinished day")
    check(completed(s.close+minute, "mock") == d-DAY, "finalization lag")
    check(completed(after, "mock") == d, "completed day")
    check(us("2026-04-03").early and not us("2026-04-03", "equity").close, "Good Friday")
    check(not us("2025-04-18").close, "Good Friday differs by year")
    check(not us("2026-11-11").close and us("2026-11-11", "equity").close, "Veterans Day")
    check(not us("2026-11-26").close and not us("2026-11-26", "equity").close, "Thanksgiving")
    early = us("2026-11-27")
    check(et(early.close) == "14:00" and et(us("2026-11-27", "equity").close) == "13:00",
          "market-specific early closes")
    check(target(early, "17:00", "actual") == early.close, "effective early close")
    check(target(early, "15:00", "unavailable") is None, "early close blocked")
    check(et(target(early, "13:30", "actual")) == "13:30", "pre-close snapshot")
    check(previous("treasury", early.day, "mock").day == early.day-2*DAY, "skip holiday")
    rejects(lambda: target(s, "18:00", "actual"))
    rejects(lambda: window(d, at, after, at, at-minute, "08:00"))
    rejects(lambda: window(d, at, after, None, at+minute, "08:00"))
    rejects(lambda: window(d, at, at-minute, None, at, "08:00"))
    rejects(lambda: window(d, at, after, at-2*DAY, None, "08:00"))

    raw = synthetic_daily(d-DAY, d+2*DAY)
    check(raw.index.name == "ID" and list(raw) == ["DATE", "CURRENCY", "px_last"]
          and raw.DATE.dt.tz is None, "raw BQL-shaped fixture")
    check(raw[raw.DATE.dt.weekday > 4].px_last.isna().all(), "weekend NaNs")
    holiday = synthetic_daily(early.day-2*DAY, early.day-DAY)
    check(holiday.loc[TREASURY_TICKERS["2Y"], "px_last"].nunique() == 1, "holiday print")
    df = normalize_daily(raw, "mock")

    def asset(frame):
        return asset_results(frame, d, after, "mock")["SPX"]

    check(asset(df[df.instrument != "SPX"])["status"] == "Missing", "missing ticker")
    check(asset(df[df.session_date == d])["status"] == "Missing", "missing prior session")
    check(asset(pd.concat([df, df]))["status"] == "Duplicate", "duplicate close")
    damaged = df.copy()
    damaged.loc[damaged.session_date == d, "contract"] = "different"
    check(asset(damaged)["status"] == "Roll", "contract roll")
    damaged.loc[damaged.session_date == d, "actual_timestamp"] = at
    check(asset(damaged)["status"] == "Missing", "wrong close")
    check(asset_results(df, d, clock(d, "16:01"), "mock")["SPX"]["status"] == "Pending",
          "publication lag")

    feed = synthetic_ticks(s)
    sample = feed[feed.timestamp.between(at-10*minute, at+minute)].copy()

    def ticks(frame, cutoff=after):
        return normalize_ticks(frame, s, cutoff, "mock")

    def snap(frame, cutoff=after):
        return extract_snapshot(ticks(frame, cutoff), s, at, at, cutoff, 5)

    exact, status = snap(sample)
    check(not status and len(exact) == 7, "complete snapshot")
    check(all(aware(r["actual_timestamp"]) == at for r in exact.values()), "no later tick")
    check(snap(sample[sample.timestamp > at])[1], "future-only feed")
    check(snap(sample, at-minute)[0] == {}, "future target")
    check(snap(sample, at)[0]["2Y"]["observation_age"] == 1, "publication cutoff")
    check(snap(sample.assign(available_timestamp=after+minute))[1], "unpublished snapshot")
    check(snap(sample[sample.timestamp <= at-5*minute])[0]["2Y"]["observation_age"] == 5,
          "inclusive observation tolerance")
    check(snap(sample[sample.timestamp < at-5*minute])[1], "stale")
    check("7Y" in snap(sample[sample.instrument != "7Y"])[1], "incomplete curve")
    empty_yield = sample.copy()
    empty_yield.loc[(empty_yield.timestamp == at) & (empty_yield.instrument == "2Y"), "value"] = np.nan
    check("2Y" in snap(empty_yield)[1], "explicit NaN is not backfilled")
    check(snap(pd.DataFrame())[1], "missing generic feed")
    rejects(lambda: ticks(pd.concat([sample, sample])))
    rejects(lambda: ticks(sample.assign(session_date=d-DAY)))
    rejects(lambda: ticks(sample.assign(unit="decimal")))
    rejects(lambda: ticks(sample.assign(timestamp=sample.timestamp.dt.tz_localize(None))))
    rejects(lambda: ticks(sample.assign(semantics="unknown")))
    rejects(lambda: ticks(sample.assign(source_ticker="unverified")))
    bars = sample[sample.timestamp == at].assign(minutes=5, available_timestamp=at+6*minute)
    check(snap(bars.assign(semantics="start"))[1], "bar includes future prints")
    check(not snap(bars.assign(semantics="end"))[1], "end-stamped bar")
    check(not snap(bars.assign(semantics="start", timestamp=at-5*minute))[1], "start-stamped bar")
    check(compatible(exact["2Y"], dict(exact["2Y"], pricing_source="Other")), "changed source")
    proxy = synthetic_ticks(s, proxy=True)
    rejects(lambda: ticks(proxy), PermissionError)
    p = normalize_ticks(proxy, s, after, "mock", True)
    benchmark = resolve_historical_benchmark("2Y", d-DAY, "mock", True)
    check(p.iloc[0].source_ticker != benchmark, "dated benchmark")
    check(compatible(p.iloc[0], dict(p.iloc[0], source_ticker=benchmark)) == "Benchmark roll",
          "roll cannot enter P&L")
    check(compatible(p.iloc[0], exact["2Y"]), "no proxy mixing")
    if TRADING_CALENDAR is None:
        rejects(lambda: main(mode="bloomberg", show=False), RuntimeError)
    missing = sample[~sample.timestamp.between(at-9*minute, at-5*minute)]
    gaps = intraday_changes(ticks(missing), exact, at-10*minute, at, 5, 5)
    check(gaps.iloc[1].isna().all() and gaps.iloc[2].eq(0).all(), "unfilled intraday gap")
    check(intraday_changes(pd.DataFrame(), exact, at-minute, at, 5, 5).empty, "no history")

    snapshots = []
    for convention in ("15:00", "17:00", "13:30"):
        curve, lines, cross = report(close_time_et=convention)
        meta = curve.layout.meta
        check([len(f.data) for f in (curve, lines, cross)] == [3, 4, 2], "figure traces")
        check([f.layout.height for f in (curve, lines, cross)] == list(HEIGHTS), "heights")
        check(all(f.layout.width == FIGURE_WIDTH for f in (curve, lines, cross)), "widths")
        check(meta["report_date"] == d.isoformat(), "explicit date")
        for key, day in (("current", d), ("prior", d-DAY)):
            check(all(aware(x["actual_timestamp"]) == clock(day, convention)
                      for x in meta[key].values()), "consistent Treasury convention")
        for trace in lines.data:
            check(np.isclose(trace.y[-1], curve.data[-1].y[TENORS.index(trace.name)]),
                  "reconciled endpoint")
        check(any(trace.y[0] != 0 for trace in lines.data), "Tokyo opening gap")
        check(all(a >= b for a, b in zip(cross.data[1].x, cross.data[1].x[1:])), "sector order")
        check(len(cross.data[1].x) == 11, "all sectors")
        snapshots.append((meta["current"]["10Y"]["yield"], cross.layout.meta["assets"]))
    check(len({x[0] for x in snapshots}) == 3, "distinct yields")
    check(all(x[1] == snapshots[0][1] for x in snapshots), "independent instrument closes")
    check(report(None, as_of=at)[0].layout.meta["report_date"] == (d-DAY).isoformat(),
          "automatic previous completed session")
    delayed = report(close_time_et="15:00", as_of=at)
    check(delayed[0].layout.meta["current"]["2Y"]["observation_age"] == 1 and
          delayed[1].data[0].x[-1] == delayed[1].layout.xaxis.range[1]-1,
          "last eligible print plotted at actual time")
    weekend, _, cross = report("2026-12-12")
    check(not weekend.data and weekend.layout.meta["report_date"] == "2026-12-12", "weekend kept")
    check(cross.layout.meta["assets"]["SPX"]["status"] == "Closed", "weekend equity")
    holiday, _, cross = report("2026-11-11")
    check(not holiday.data and cross.layout.meta["assets"]["SPX"]["last"], "holiday kept")
    curve, _, _ = report("2026-11-30")
    check(et(aware(curve.layout.meta["prior"]["5Y"]["actual_timestamp"])) == "14:00",
          "previous early close")
    curve, lines, cross = report(as_of=at-60*minute, close_time_et="15:00",
                                 intraday_start_override=at-120*minute,
                                 intraday_end_override=at-90*minute)
    check(not curve.data and "after" in curve.layout.meta["status"], "as-of before close")
    check(lines.data[0].x[-1] == 30, "custom intraday bounds")
    check(cross.layout.meta["assets"]["SPX"]["status"] == "Pending", "equity pending")
    check(not report("2026-11-27", early_close_policy="unavailable")[0].data, "strict early close")
    test_data = treasury_data(d, after, "mock", None, None, "15:00", "actual", 5, 5,
                              None, None, "08:00", "08:00", "08:00", False, True)
    test_data["current"]["2Y"]["yield"] += 2.5
    test_data["current"]["3Y"]["yield"] = test_data["prior"]["3Y"]["yield"]
    extreme = figure_curve(test_data, "mock", 800)
    check(extreme.layout.yaxis2.range[1] > max(extreme.data[-1].y), "extreme move")
    check(extreme.data[-1].marker.color[1] == COLORS["neutral"], "flat yield")
    positions = separated(dict.fromkeys(TENORS, 0), -1, 1, .1)
    check(np.min(np.diff(list(positions.values()))) > .099, "label separation")
    assets = asset_results(df, d, after, "mock")
    for v in (5., -5., 0.):
        for name in SECTORS:
            assets[name]["change"] = v
        chart = figure_cross(assets, d, "mock", 800)
        check(set(chart.data[1].marker.color) == {direction(v)}, "one-sided or flat sectors")
    assets["SPX"].update(last=None, change=None, status="Missing")
    assets[SECTORS[0]].update(change=None, status="Missing")
    chart = figure_cross(assets, d, "mock", 800)
    check(chart.data[0].cells.values[2][0] == "Missing" and chart.data[1].x[-1] is None,
          "missing asset and sector labels")
    return f"{count} synthetic checks passed"


if __name__ == "__main__":
    figures = main()
