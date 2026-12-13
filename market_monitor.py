"""Daily US Treasury Market Monitor for BQuant Desktop.

Run %run market_monitor.py, then e.g.
figures = main(report_date="2026-12-10", close_time_et="15:00")
Use "17:00" on the same mock date to see a synthetic 16:00 ET benchmark roll.
figures[0].layout.meta["benchmarks"] contains the three change measures.
run_self_tests() uses synthetic observations only. Use show=False to build
without displaying. Inspect figure.layout.meta for snapshot diagnostics.

Bloomberg mode reads daily PX_LAST and calendars. See print(BQUANT_CHECKS).
There is no automatic substitution of daily prices, proxies or mock data.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import math
import re
import warnings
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
ALLOW_UNVERIFIED_CLOSE = False  # Prior-day equity index and Bitcoin PX_LAST preview only.
EARLY_CLOSE_POLICY = "actual"  # "actual" or "unavailable"
FIGURE_WIDTH = 800
PNG_SCALE = 2
HEIGHTS = (350, 300, 366)
RENDERER = "plotly_mimetype+notebook"
MOCK_SEED = 372
MOCK_FINALIZATION_MINUTES = 10
MOCK_PUBLICATION_SECONDS = 15
# Fixed simulation clocks. Moving an analytical marker must never reprice a yield.
MOCK_START_JST = "07:00"
MOCK_LONDON_ACTIVITY = "08:00"
MOCK_NY_ACTIVITY = "08:00"
MOCK_ROLL_DATE = "2026-12-10"
MOCK_ROLL_TIME_ET = "16:00"
MOCK_WI_HISTORY_DAYS = 3  # Fictional feed coverage, independent of auction and issue.
ROLL_COLOR = "#AC792D"

# Rolling candidate names only. Extend to other tenors only after verification.
BENCHMARK_ALIASES = {
    "10Y": {"CT10 Govt": "current", "CT10A Govt": "current",
            "CT10B Govt": "old", "CT10C Govt": "double-old"},
}
# One attested mapping per exact effective snapshot. Include the UTC offset.
# Example key: ("10Y", "2026-12-10T15:00:00-05:00"). Value: verified CUSIP.
MANUAL_CUSIPS: dict[tuple[str, str], str] = {}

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
    "Bitcoin": Instrument("bitcoin", "%", 2, 95000),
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
    "bitcoin": "16:00",  # Illustrative daily mark, seven days a week.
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
# Public S&P 500 price-index identifiers supplied for this monitor. ID, entitlement
# and historical coverage still need to be checked in the local BQuant session.
SPX_PRICE_INDICES = {
    "SPX": "SPX Index",
    "Information Technology": "S5INFT Index",
    "Financials": "S5FINL Index",
    "Health Care": "S5HLTH Index",
    "Consumer Discretionary": "S5COND Index",
    "Communication Services": "S5TELS Index",
    "Industrials": "S5INDU Index",
    "Consumer Staples": "S5CONS Index",
    "Energy": "S5ENRS Index",
    "Real Estate": "S5RLST Index",
    "Materials": "S5MATR Index",
    "Utilities": "S5UTIL Index",
}
# Daily identifiers only. Calendar, source, quote basis and publication lag
# require independent confirmation. Generic CDX IDs do not identify roll dates.
CROSS_ASSET_TICKERS = {
    "SPX": SPX_PRICE_INDICES["SPX"],
    "NDX": "NDX Index",
    "RTY": "RTY Index",  # Russell 2000
    "VIX": "VIX Index",
    "MOVE": "MOVE Index",
    "DXY": "DXY Index",
    "USDJPY": "USDJPY Curncy",
    "EURUSD": None,
    "WTI": None,
    "Gold": None,
    "CDX IG": "CDX IG CDSI GEN 5Y Corp",
    "CDX HY": "CDX HY CDSI GEN 5Y PRC Corp",
    "Bitcoin": "XBTUSD Curncy",
}
# None means unmapped, never a query for the display name. Keep the live
# mapping independent from mock IDs to preserve the synthetic data fixtures.
BLOOMBERG_TICKERS = {**SPX_PRICE_INDICES, **CROSS_ASSET_TICKERS}
DAILY_PREVIEW_IDS = {name: ticker for name, ticker in BLOOMBERG_TICKERS.items()
                     if ASSETS[name].market in {"equity", "bitcoin"} and ticker}
# Market -> (settlement reference, regular session boundary ET). The Treasury
# boundary determines scheduling only. It is not a USGG pricing assertion.
MARKET_RULES = {"treasury": ("US", "17:00"), "equity": ("#A", "16:00")}


@dataclass(frozen=True)
class DailyConvention:
    """Local sign-off on a specific ticker, PX_LAST basis, source and publication lag."""
    ticker: str
    pricing_source: str
    basis: str  # price_index, level, spread_bp or price_points
    finalization_minutes: int


# Add entries only after the checks in BQUANT_CHECKS. The equity rule applies
# to SPX, NDX, RTY and all 11 sector price indices. Rolling instruments require dated IDs.
VERIFIED_DAILY: dict[str, DailyConvention] = {}

# Independent published 2026 sessions, used to reconcile settlement exceptions.
# https://www.sifma.org/resources/general/holiday-schedule/
# https://www.nyse.com/markets/hours-calendars
_US_2026 = {"01-01", "01-19", "02-16", "05-25", "06-19", "07-03", "09-07", "11-26", "12-25"}
TRADING_CLOSED_2026 = {
    "treasury": _US_2026 | {"10-12", "11-11"},
    "equity": _US_2026 | {"04-03"},
}
TRADING_EARLY_2026 = {
    "treasury": {"04-03": "12:00", "05-22": "14:00", "07-02": "14:00",
                 "11-27": "14:00", "12-24": "14:00", "12-31": "14:00"},
    "equity": {"11-27": "13:00", "12-24": "13:00"},
}

# Local overrides, resolved to the built-ins below when unset.
TRADING_CALENDAR_OVERRIDE: Callable | None = None
DAILY_ADAPTER_OVERRIDE: Callable | None = None
# No supported BQL call for these remaining feeds has been established.
INTRADAY_ADAPTER: Callable | None = None
SNAPSHOT_ADAPTER: Callable | None = None
ALIAS_ADAPTER: Callable | None = None
BENCHMARK_ADAPTER: Callable | None = None
# Local interfaces, not BQL parameters. Both yield adapters receive
# (bq, session_date, target_utc, as_of_utc, {tenor: cusip}). Return normalized
# input for normalize_ticks with source_ticker equal to the actual CUSIP.
SECURITY_SNAPSHOT_ADAPTER: Callable | None = None
SECURITY_INTRADAY_ADAPTER: Callable | None = None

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


def session(market: str, day: date, mode: str, calendars=None, *, preview=False) -> Session:
    key = day.isoformat()
    if market == "bitcoin" and mode == "bloomberg" and preview:
        # Restrict date-only preview to elapsed NY calendar days. This is an
        # eligibility boundary, never stored as a Bloomberg observation time.
        return Session(day, clock(day+DAY, "00:00"))
    if market == "bitcoin" and mode == "mock":
        opened, hours, short, lag = True, MOCK_CLOSE_ET[market], False, MOCK_FINALIZATION_MINUTES
    elif mode == "mock":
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


def previous(market: str, day: date, mode: str, calendars=None, *, preview=False) -> Session:
    for n in range(1, 32):
        s = session(market, day-n*DAY, mode, calendars, preview=preview)
        if s.close:
            return s
    raise ValueError(f"No previous {market} session within 31 days")


def completed(as_of: datetime, mode: str, calendars=None) -> date:
    """Wait for the whole daily report, even for a midday Treasury snapshot."""
    day = as_of.astimezone(TZ_NY).date()
    if mode == "bloomberg":
        # The verified daily range ends at -1d. Without a verified lag, do
        # not infer same-day finalization from a date row.
        if not VERIFIED_DAILY or day >= datetime.now(TZ_NY).date():
            day -= DAY
    for n in range(32):
        d = day - n*DAY
        if mode == "bloomberg":
            try:
                anchor = session("treasury", d, mode, calendars)
            except (KeyError, ValueError):
                anchor = session("equity", d, mode, calendars)
                calendars["_errors"]["report_date"] = "Treasury calendar unavailable. Equity anchor used."
            if not anchor.close or anchor.close + timedelta(minutes=anchor.lag_minutes) > as_of:
                continue
            for name, rule in VERIFIED_DAILY.items():
                if name not in ASSETS or not daily_approval(name, BLOOMBERG_TICKERS.get(name)):
                    continue
                try:
                    s = session(ASSETS[name].market, d, mode, calendars)
                except (ValueError, KeyError):
                    continue  # An unsupported market will be marked unavailable.
                if s.close and s.close + timedelta(minutes=rule.finalization_minutes) > as_of:
                    break
            else:
                return d
            continue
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
Run in BQuant after %run market_monitor.py. Keep all output local.

import bql
bq = bql.Service()
print(validate_tickers(bq, CROSS_ASSET_TICKERS, check_calendars=True))
print(validate_tickers(bq, SPX_PRICE_INDICES, check_calendars=True))
frames = fetch_calendars(bq, date(2026,1,1), date(2026,12,31))
for code, frame in frames.items():
    print(code, frame.index.names, frame.dtypes)
    print(len(normalize_calendar(frame, date(2026,1,1), date(2026,12,31))))

# Pass locally sourced candidates to validate_tickers(bq, {"Gold": candidate}).
# A match does not establish index identity, quote units or close convention.
# Confirm price index (no ETF or total return), currency, source, time and lag.
# Then configure BLOOMBERG_TICKERS[name] and sign off each daily convention:
# VERIFIED_DAILY[name] = DailyConvention(ticker, confirmed_source, "price_index", lag_minutes)
# Configure MARKET_RULES and trading exceptions for any additional market.
# Check CDX IG spread in bp and HY price in points, including the underlying
# series on both dates. Supply dated contract IDs through DAILY_ADAPTER_OVERRIDE.
# Verify XBTUSD USD units, weekend history, date boundary, source and publication lag.
# If a fixed NY daily mark is confirmed, configure MARKET_RULES["bitcoin"] = (None, time_et)
# and VERIFIED_DAILY["Bitcoin"] with basis "level". Otherwise use a verified local adapter.
# Date-only preview for completed equity index and Bitcoin sessions, clearly labeled:
# preview = main(mode="bloomberg", report_date="2026-12-10", allow_unverified_close=True)

print([s for s in dir(bq.data) if any(w in s.lower()
       for w in ("intraday", "snapshot", "benchmark"))])
print(fetch_daily_data(bq).dtypes)  # A daily DATE cannot establish a cutoff.
# BLPAPI Developer's Guide sections 7.2.3-4 document a separate API, not BQL.
# Neither that API nor its USGG coverage is assumed available in BQuant.
# After wiring a locally documented adapter, check coverage without printing yields:
# print(check_treasury_coverage(bq, "2026-12-10"))

Open verification items
1-3. USGG daily pricing source/time, publication and revisions, yield unit.
4-6. Native USGG 15:00/17:00, GT alternatives and entitled BQuant intraday interface.
7-10. Timestamp zone, start/end semantics, five-minute coverage and retention.
11. Confirm historical CUSIPs, effective intervals, auction/issue and when-issued
    coverage, reopenings, yield basis and source. CT aliases are discovery aids only.
    ALIAS_ADAPTER(bq, tenor, alias_roles, as_of_utc) may return a mapping of
    aliases to candidate CUSIPs. No identity is inferred from alias rank.
    BENCHMARK_ADAPTER(bq, tenor, day, at_utc, as_of_utc, candidate_ids) must return
    Benchmark records from a dated archive, including off-alias history. Require
    verified intervals or exact point evidence. Use SECURITY_SNAPSHOT_ADAPTER
    and SECURITY_INTRADAY_ADAPTER for immutable-ID data. Generic probes above
    cannot establish a same-security comparison. For a manual override:
    # ids = {("10Y", "2026-12-10T15:00:00-05:00"): confirmed_cusip}
    # figures = main(mode="bloomberg", report_date="2026-12-10",
    #                close_time_et="15:00", manual_cusips=ids)
12-14. Price-index identities, other cross-asset IDs, settlements, contracts and CDX units.
15-17. Dedicated trading calendars, early closes and actual calendar response schema.
18. Browser camera download and Outlook insertion in BQuant.
Discovery via dir proves neither support nor absence. Compare documented native
snapshots with eligible same-series bars around each cutoff. Never export data.
"""


def bql_ids(tickers) -> str:
    """Restrict inputs to plain security identifiers, never BQL expressions."""
    if not tickers or any(not isinstance(t, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9 ._+:/-]{0,95}", t) or t != t.strip() for t in tickers):
        raise ValueError("Check Bloomberg identifiers")
    return ", ".join(repr(t) for t in tickers)


def fetch_daily_data(bq, tickers=None, start: date | None = None,
                     end: date | None = None) -> pd.DataFrame:
    """Use negative relative days only. Match returned DATEs explicitly.

    Padding absorbs differences between the service date and the local clock.
    No assumption about the timezone or intraday meaning of DATE is needed.
    """
    if start and end and start > end:
        raise ValueError("Invalid daily range")
    ids = bql_ids(list(TREASURY_TICKERS.values()) if tickers is None else list(tickers))
    today = datetime.now(UTC).date()
    first = max(7, (today-start).days+2) if start else 7
    last = max(1, (today-end).days-2) if end else 1
    first = max(first, last+1)
    query = f"get(px_last) for([{ids}]) with(dates=range(-{first}d,-{last}d))"
    df = bq.execute(query)[0].df()
    if (df.index.name != "ID" or not df.columns.is_unique or
            not {"DATE", "CURRENCY", "px_last"} <= set(df.columns) or
            not pd.api.types.is_datetime64_ns_dtype(df.DATE) or df.DATE.dt.tz is not None
            or not df.DATE.eq(df.DATE.dt.normalize()).all()):
        raise ValueError("Unexpected daily schema or session date")
    if start:
        df = df[df.DATE >= pd.Timestamp(start)]
    if end:
        df = df[df.DATE <= pd.Timestamp(end)]
    return df.copy()


def fetch_calendars(bq, start: date, end: date, errors: dict | None = None) -> dict:
    """One settlement request per distinct validated code. Retain raw frames for inspection."""
    import bql
    ids = bql_ids(CALENDAR_CODES)
    codes = bq.execute(f"get(calendar_code) for([{ids}])")[0].df()["calendar_code"]
    frames = {}
    for ticker, code in CALENDAR_CODES.items():
        rows = codes.loc[codes.index == ticker]
        if len(rows) != 1 or pd.isna(rows.iloc[0]) or rows.iloc[0] != code:
            if errors is None:
                raise ValueError(f"Calendar code not confirmed for {ticker}")
            errors[code] = "Calendar code not confirmed"
            continue
        if code in frames:
            continue
        try:
            item = bq.data.calendar_non_settlement_dates(
                calendar_start_date=start.isoformat(), calendar_end_date=end.isoformat(),
                settlement_calendar_code=code)
            frames[code] = bq.execute(bql.Request("USD Curncy", item))[0].df()
        except Exception as exc:
            if errors is None:
                raise
            errors[code] = type(exc).__name__
    return frames


def normalize_calendar(frame: pd.DataFrame, start: date, end: date) -> frozenset[date]:
    """Accept only unambiguous date columns or date indexes. Never parse IDs as dates."""
    if start > end or not frame.columns.is_unique:
        raise ValueError("Invalid calendar range or duplicate fields")
    fields = [(str(k), frame[k]) for k in frame]
    for i, name in enumerate(frame.index.names):
        if name != "ID":
            fields.append((str(name), pd.Series(frame.index.get_level_values(i))))
    specific, generic = [], []
    for name, col in fields:
        key = re.sub(r"[^a-z]", "", name.lower())
        if key.startswith(("calendarnonsettlementdate", "nonsettlementdate")):
            specific.append(col)
        elif key in {"date", "dates"} or pd.api.types.is_datetime64_any_dtype(col):
            generic.append(col)
    candidates = specific or generic
    if len(candidates) != 1:
        raise ValueError("Unknown or ambiguous settlement date field")
    dates = set()
    for value in candidates[0]:
        items = value if isinstance(value, (tuple, list, np.ndarray, pd.Series)) else [value]
        for item in items:
            if isinstance(item, str) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", item):
                raise ValueError("Expected ISO settlement dates")
            if not isinstance(item, (str, date, np.datetime64)) or pd.isna(item):
                raise ValueError("Invalid settlement date")
            ts = pd.Timestamp(item)
            if ts.tzinfo is not None or ts != ts.normalize() or not start <= ts.date() <= end:
                raise ValueError("Ambiguous or out-of-range settlement date")
            dates.add(ts.date())
    return frozenset(dates)


def bloomberg_context(anchor: date, bq=None):
    if bq is None:
        import bql
        bq = bql.Service()
    start = anchor-62*DAY
    errors, calendars = {}, {}
    try:
        raw = fetch_calendars(bq, start, anchor, errors)
    except Exception as exc:
        raw = {}
        errors["codes"] = type(exc).__name__
    for code, frame in raw.items():
        try:
            calendars[code] = normalize_calendar(frame, start, anchor)
        except (TypeError, ValueError, OverflowError) as exc:
            errors[code] = f"Calendar schema rejected ({type(exc).__name__})"
    calendars["_errors"] = errors
    return bq, calendars


def bloomberg_trading_calendar(market: str, day: date, calendars: dict):
    """Trading overrides take precedence over settlement and observation calendars."""
    code, regular = MARKET_RULES[market]
    if market == "bitcoin":
        return True, regular, False, 0
    key = day.strftime("%m-%d")
    documented = day.year == 2026 and market in TRADING_CLOSED_2026
    manual = (day.isoformat() in EXCEPTIONAL_OPEN.get(market, ()) or
              day.isoformat() in EXCEPTIONAL_CLOSED.get(market, ()))
    if code not in calendars and not (documented or manual or day.weekday() >= 5):
        raise ValueError("No usable market calendar")
    opened = day.weekday() < 5 and day not in calendars.get(code, ())
    hours = regular
    if documented:
        expected = day.weekday() < 5 and key not in TRADING_CLOSED_2026[market]
        if expected != opened and code in calendars:
            calendars.setdefault("_errors", {})[f"{market} {day}"] = "Published trading schedule overrides settlement"
        opened = expected
        hours = TRADING_EARLY_2026[market].get(key, regular)
    elif day.weekday() < 5 and not manual:
        calendars.setdefault("_errors", {})[market] = (
            "Provisional settlement-based schedule. Verify trading days and early closes.")
        if market == "treasury" and day == good_friday(day.year):
            raise ValueError("Confirm Good Friday trading hours")
    return opened, hours, hours != regular, 0


def mapping_status(name: str, ticker, mapping: dict) -> str:
    if not ticker:
        return "Unmapped"
    try:
        bql_ids([ticker])
    except ValueError:
        return "Invalid ID"
    ids = [v.casefold() for v in mapping.values() if isinstance(v, str)]
    if (ids.count(ticker.casefold()) != 1
            or ticker.casefold() in {v.casefold() for v in TREASURY_TICKERS.values()}):
        return "Duplicate ID"
    if ((name in SECTORS or name in {"SPX", "NDX", "RTY", "VIX", "MOVE", "DXY"})
            and not ticker.lower().endswith(" index")):
        return "Check index"
    if name in {"USDJPY", "EURUSD", "Bitcoin"} and not ticker.lower().endswith(" curncy"):
        return "Check ID"
    if name in {"CDX IG", "CDX HY"} and not ticker.lower().endswith(" corp"):
        return "Check CDX ID"
    return ""


def daily_batches(bq, mapping: dict, start=None, end=None) -> tuple[pd.DataFrame, dict]:
    """Split failed batches to prevent one entitlement or identifier poisoning the rest."""
    frames, status = [], {}

    def query(keys):
        try:
            batch = fetch_daily_data(bq, [mapping[k] for k in keys], start, end)
        except Exception:
            if len(keys) == 1:
                status[keys[0]] = "Query failed"
                return
            half = len(keys)//2
            query(keys[:half])
            query(keys[half:])
            return
        for key in keys:
            part = batch[batch.index.map(str).str.casefold() == mapping[key].casefold()].copy()
            part.index = pd.Index([mapping[key]] * len(part), name="ID")
            if part.empty:
                status[key] = "No rows"
            elif not pd.api.types.is_numeric_dtype(part.px_last):
                status[key] = "Bad unit"
            else:
                frames.append(part)
                status[key] = ""

    for name, ticker in mapping.items():
        status[name] = mapping_status(name, ticker, mapping)
    active = [k for k in mapping if not status[k]]
    if active:
        query(active)
    empty = pd.DataFrame({"DATE": pd.Series(dtype="datetime64[ns]"), "CURRENCY": [],
                          "px_last": []}, index=pd.Index([], name="ID"))
    return (pd.concat(frames) if frames else empty), status


def validate_tickers(bq, candidates: dict | None = None, *, check_calendars=False) -> pd.DataFrame:
    """Local preflight. Return diagnostics only, never observations or inferred approvals."""
    mapping = dict(BLOOMBERG_TICKERS if candidates is None else candidates)
    raw, status = daily_batches(bq, mapping)
    codes = {}
    valid = [mapping[k] for k, issue in status.items() if not issue]
    if check_calendars and valid:
        try:
            frame = bq.execute(f"get(calendar_code) for([{bql_ids(valid)}])")[0].df()
            for idx, code in frame["calendar_code"].items():
                key = idx.casefold()
                codes[key] = code if key not in codes else "Duplicate"
        except Exception:
            codes = {}
    checks = []
    for name, ticker in mapping.items():
        part = raw[raw.index == ticker]
        issue = status[name]
        if not issue:
            if part.DATE.duplicated().any():
                issue = "Duplicate"
            elif not np.isfinite(part.px_last.dropna()).any():
                issue = "No observations"
            else:
                issue = "ID returned"
        row = dict(name=name, ID=ticker, check=issue, rows=len(part),
                   non_null=int(part.px_last.count()), currency=tuple(part.CURRENCY.dropna().unique()))
        if check_calendars:
            row["settlement_code"] = codes.get(str(ticker).casefold(), "Unavailable")
        checks.append(row)
    return pd.DataFrame(checks)


def bloomberg_daily_data(bq, start: date, end: date, as_of: datetime) -> pd.DataFrame:
    """Fetch generic daily history separately. Its DATE never becomes a Treasury timestamp."""
    end = min(end, as_of.astimezone(TZ_NY).date())
    raw, status = daily_batches(bq, BLOOMBERG_TICKERS, start, end)
    # USGG availability is diagnostic only. Never feed PX_LAST to the snapshot engine.
    try:
        generic = fetch_daily_data(bq, start=start, end=end)
        coverage = {t: int(generic.loc[generic.index == ticker, "px_last"].count())
                    for t, ticker in TREASURY_TICKERS.items()}
    except Exception as exc:
        coverage = {"error": type(exc).__name__}
    raw.attrs.update(status=status, generic_daily_counts=coverage)
    return raw


# Resolve optional overrides once, after defining the two built-in adapters.
TRADING_CALENDAR = TRADING_CALENDAR_OVERRIDE or bloomberg_trading_calendar
DAILY_ADAPTER = DAILY_ADAPTER_OVERRIDE or bloomberg_daily_data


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


def check_treasury_coverage(bq, report_date: str) -> pd.DataFrame:
    """Inspect locally configured adapters without printing market values."""
    d = date.fromisoformat(report_date)
    now = datetime.now(UTC)
    _, calendars = bloomberg_context(d, bq)
    s = session("treasury", d, "bloomberg", calendars)
    rows = []
    for method in ("native", "intraday"):
        feed = None
        for hhmm in ("15:00", "17:00"):
            at = clock(d, hhmm)
            count, status = 0, "Closed or after early close"
            if (SNAPSHOT_ADAPTER if method == "native" else INTRADAY_ADAPTER) is None:
                status = "Adapter not configured"
            elif s.close and at <= s.close and at <= now:
                try:
                    if method == "native":
                        feed = fetch_snapshot(bq, d, at, now)
                    elif feed is None:
                        feed = fetch_intraday_data(bq, d, now)
                    ticks = normalize_ticks(feed, s, now, "bloomberg")
                    chosen, status = extract_snapshot(ticks, s, at, at, now, SNAPSHOT_MAX_AGE_MINUTES)
                    count = len(chosen)
                except Exception as exc:
                    status = type(exc).__name__
            elif at > now:
                status = "Future"
            rows.append((method, hhmm, count, status or "Eligible"))
    return pd.DataFrame(rows, columns=["method", "ET", "tenors", "status"])


# ----- Historical Treasury security identity --------------------------------
@dataclass(frozen=True)
class Benchmark:
    """An independently verified half-open interval or a single attested instant.

    Auction and issue information is descriptive only. Neither establishes when
    the security became the benchmark. A reopening can retain the same CUSIP.
    """
    tenor: str
    cusip: str
    resolution_source: str
    resolution_status: str
    isin: str | None = None
    coupon: float | None = None  # Percentage points
    maturity_date: date | None = None
    auction_date: date | None = None
    issue_date: date | None = None
    benchmark_effective_from: datetime | None = None
    benchmark_effective_to: datetime | None = None
    verified_at: datetime | None = None
    available_timestamp: datetime | None = None
    auction_timestamp: datetime | None = None

    def covers(self, at: datetime, as_of: datetime) -> bool:
        if self.resolution_status not in {"verified", "manual"} or not self.resolution_source.strip():
            return False
        if at > as_of or (self.available_timestamp and aware(self.available_timestamp) > as_of):
            return False
        start, stop = self.benchmark_effective_from, self.benchmark_effective_to
        if start is not None and at < aware(start):
            return False
        if stop is not None and at >= aware(stop):
            return False
        if self.verified_at is not None:
            return at == aware(self.verified_at)
        # An undated or open-ended current alias is never historical evidence.
        return start is not None and stop is not None

    def metadata(self) -> dict:
        return {k: v.isoformat() if isinstance(v, date) else v for k, v in asdict(self).items()}


def cusip_check_digit(body: str) -> str:
    if not re.fullmatch(r"[0-9A-Z]{8}", body):
        raise ValueError("Expected an eight-character Treasury CUSIP body")
    total = 0
    for i, char in enumerate(body):
        value = int(char, 36) * (1 + i % 2)
        total += value//10 + value % 10
    return str(-total % 10)


def checked_cusip(value: str) -> str:
    code = value.strip().upper()
    if len(code) != 9 or cusip_check_digit(code[:8]) != code[-1]:
        raise ValueError("Invalid CUSIP or check digit")
    return code


def manual_mapping(entries: dict) -> dict:
    result = {}
    for (tenor, stamp), code in entries.items():
        key = tenor, aware(stamp)
        if tenor not in TENORS or key in result:
            raise ValueError("Invalid tenor or duplicate manual snapshot")
        result[key] = checked_cusip(code)
    return result


def mock_benchmarks(tenor: str, day: date) -> list[Benchmark]:
    """Fictional quarterly issues. The archive extends beyond the three aliases."""
    origin = date.fromisoformat(MOCK_ROLL_DATE)
    if tenor not in {"2Y", "10Y", "30Y"}:
        origin += 14*DAY
    cycle = (day-origin).days//91
    records = []
    for serial in range(cycle-4, cycle+1):
        d = origin + 91*serial*DAY
        start = clock(d, MOCK_ROLL_TIME_ET)
        stop = clock(d+91*DAY, MOCK_ROLL_TIME_ET)
        body = f"M{int(tenor[:-1]):02d}{serial+20000:05d}"
        auction = d-2*DAY
        records.append(Benchmark(
            tenor, body+cusip_check_digit(body), "Synthetic archive", "verified",
            coupon=3.5 + .125*((serial+TENORS.index(tenor)) % 8),
            maturity_date=date(d.year+int(tenor[:-1]), d.month, 15),
            auction_date=auction, auction_timestamp=clock(auction, "13:00"), issue_date=d+5*DAY,
            benchmark_effective_from=start, benchmark_effective_to=stop))
    return records


def resolve_alias_candidates(tenor: str, as_of: datetime, mode: str, bq=None) -> dict:
    """Discovery only. An archive must independently establish the historical role."""
    names = dict(BENCHMARK_ALIASES.get(tenor, {}))
    if not names:
        return {}
    cutoff = aware(as_of)
    if mode == "mock":
        archive = mock_benchmarks(tenor, cutoff.astimezone(TZ_NY).date())
        known = [r for r in archive if r.benchmark_effective_from <= cutoff]
        ranks = {"current": -1, "old": -2, "double-old": -3}
        return {alias: known[ranks[role]].cusip for alias, role in names.items()}
    if ALIAS_ADAPTER is None:
        return {}
    mapped = ALIAS_ADAPTER(bq, tenor, names, cutoff)
    return {alias: checked_cusip(code) for alias, code in mapped.items()
            if alias in names and code}


def resolve_historical_benchmark(tenor: str, day: date, at: datetime, *, mode: str,
                                 as_of: datetime, bq=None, cache=None, overrides=None,
                                 adapter=None) -> Benchmark | None:
    """Resolve a NY snapshot. Cache is scoped to one execution and one as-of cutoff.

    The adapter must independently verify dated candidate identities, consulting
    historical records even when today's aliases no longer cover the date.
    A point record can confirm identity without asserting a transition time.
    """
    at, as_of = aware(at), aware(as_of)
    if tenor not in TENORS or at.astimezone(TZ_NY).date() != day:
        raise ValueError("Benchmark tenor or NY session mismatch")
    if at > as_of:
        return None
    manual = (overrides or {}).get((tenor, at))
    if manual is not None:
        return Benchmark(tenor, checked_cusip(manual), "Manual CUSIP", "manual", verified_at=at)
    cache = {} if cache is None else cache
    key = (mode, tenor, as_of)
    records, attempted = cache.setdefault(key, ([], set()))

    def matching():
        return [r for r in records if r.tenor == tenor and r.covers(at, as_of)]

    matches = matching()
    if not matches and at not in attempted:
        attempted.add(at)
        if mode == "mock" and adapter is None:
            rows = mock_benchmarks(tenor, day)
        else:
            loader = adapter or BENCHMARK_ADAPTER
            if loader is None:
                return None
            alias_key = ("candidates", tenor, as_of)
            if alias_key not in cache:
                try:
                    cache[alias_key] = resolve_alias_candidates(tenor, as_of, mode, bq)
                except Exception:
                    # Alias discovery is optional. The dated archive is authoritative.
                    cache[alias_key] = {}
            rows = loader(bq, tenor, day, at, as_of, dict(cache[alias_key]))
        for record in rows or ():
            if not isinstance(record, Benchmark) or record.tenor != tenor:
                raise ValueError("Invalid benchmark response")
            if record.resolution_status == "verified":
                records.append(replace(record, cusip=checked_cusip(record.cusip)))
        matches = matching()
    if len({r.cusip for r in matches}) != 1:
        return None
    # Conflicting start times cannot justify a timestamped chart marker.
    selected = matches[0]
    starts = {r.benchmark_effective_from for r in matches}
    if len(starts) > 1:
        selected = replace(selected, benchmark_effective_from=None, verified_at=at)
    return selected


def benchmark_comparison(old: Benchmark | None, new: Benchmark | None,
                         old_yield: float | None, same_yield: float | None,
                         latest_yield: float | None, start: datetime, end: datetime) -> dict:
    """All three changes use percentage-point yield inputs and return basis points."""
    status = "unknown"
    if old and new:
        status = "roll" if old.cusip != new.cusip else "unchanged"
    transition = None
    if status == "roll" and new.benchmark_effective_from is not None:
        ts = aware(new.benchmark_effective_from)
        if start < ts <= end:
            transition = ts.isoformat()
    same = benchmark = effect = None
    if new and latest_yield is not None:
        if same_yield is not None:
            same = bp(latest_yield, same_yield)
        if old and old_yield is not None:
            benchmark = bp(latest_yield, old_yield)
        if same is not None and benchmark is not None:
            effect = benchmark-same
    return dict(previous=old.metadata() if old else None, current=new.metadata() if new else None,
                roll_status=status, transition_timestamp=transition, same_security_change_bp=same,
                benchmark_change_bp=benchmark, roll_effect_bp=effect)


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
        # Append Bitcoin to the draw order to preserve the existing sector series.
        order = [k for k in ASSETS if k != "Bitcoin"] + ["Bitcoin"]
        shocks = dict(zip(order, draws[1:]))
        shocks["SPX"] = np.average([shocks[t] for t in SECTORS], weights=MOCK_SECTOR_WEIGHTS)
        if "NDX" in shocks:
            shocks["NDX"] = .7*shocks[SECTORS[0]] + .3*shocks["NDX"]
        for name, spec in ASSETS.items():
            risk = draws[0] if spec.market == "equity" else 0
            scale = {"fx": .003, "vol": .055, "rates": .027, "oil": .014,
                     "metal": .009, "bitcoin": .022}.get(spec.market, .006)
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


def synthetic_ticks(s: Session, proxy: bool = False, securities: dict | None = None) -> pd.DataFrame:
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
        ticker = TREASURY_TICKERS[name]
        if proxy:
            ticker = resolve_historical_benchmark(name, d, s.close, mode="mock", as_of=s.close).cusip
        if securities is not None:
            ticker = securities.get(name)
            # Simulated security-specific levels, never prices for arbitrary manual IDs.
            security = next((r for r in mock_benchmarks(name, d+91*DAY) if r.cusip == ticker), None)
            if security is None:
                continue
            first_print = security.benchmark_effective_from - MOCK_WI_HISTORY_DAYS*DAY
            if first_print > times[-1]:
                continue
            spread = {"2Y": .7, "10Y": 2.3, "30Y": 1.5}.get(name, 1.1)
            y = np.where(times >= first_print, y - (int(ticker[3:8]) % 2)*spread/100, np.nan)
        rows.append(pd.DataFrame(dict(
            instrument=name, session_date=d, timestamp=times, semantics="tick", minutes=0,
            available_timestamp=times + pd.Timedelta(seconds=MOCK_PUBLICATION_SECONDS),
            value=y.round(5), unit="percent", source_ticker=ticker,
            pricing_source="Synthetic", snapshot_method="intraday", is_proxy=proxy)))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def daily_approval(name: str, ticker: str) -> DailyConvention | None:
    """Check sign-off against the current mapping and the financial calculation."""
    convention = VERIFIED_DAILY.get(name)
    if not convention or convention.ticker != ticker:
        return None
    basis = {"CDX IG": "spread_bp", "CDX HY": "price_points"}.get(name, "level")
    if name in SECTORS or name in {"SPX", "NDX", "RTY"}:
        basis = "price_index"
    if (convention.basis != basis or not isinstance(convention.pricing_source, str)
            or not convention.pricing_source.strip()
            or not isinstance(convention.finalization_minutes, int)
            or convention.finalization_minutes < 0):
        return None
    return convention


def normalize_daily(raw: pd.DataFrame, mode: str, calendars=None, *,
                    allow_unverified_close: bool = False, day: date | None = None) -> pd.DataFrame:
    """Normalize date-level observations. A clock requires separate local sign-off."""
    df = raw.reset_index()
    if df.DATE.dt.tz is not None or not df.DATE.eq(df.DATE.dt.normalize()).all():
        raise ValueError("Expected timezone-naive session dates at midnight")
    rows, statuses, previews = [], dict(raw.attrs.get("status", {})), set()
    for name, spec in ASSETS.items():
        if mode == "mock":
            ticker = spec.ticker or name
        else:
            ticker = BLOOMBERG_TICKERS.get(name)
            issue = mapping_status(name, ticker, BLOOMBERG_TICKERS) or statuses.get(name)
            if issue:
                statuses[name] = issue
                continue
            convention = daily_approval(name, ticker)
            if convention is None:
                if (allow_unverified_close and ticker == DAILY_PREVIEW_IDS.get(name)
                        and name not in VERIFIED_DAILY):
                    previews.add(name)
                else:
                    statuses[name] = "Unverified"
                    continue
        group = df.loc[df.ID == ticker]
        if day is not None and mode == "bloomberg":
            try:
                prev = previous(spec.market, day, mode, calendars, preview=name in previews)
            except (KeyError, ValueError, TypeError):
                statuses[name] = "Calendar"
                continue
            group = group[(group.DATE == pd.Timestamp(day)) | (group.DATE == pd.Timestamp(prev.day))]
        if mode == "bloomberg" and group.CURRENCY.dropna().nunique() > 1:
            statuses[name] = "Currency"
            continue
        for r in group.itertuples():
            d = r.DATE.date()
            try:
                s = session(spec.market, d, mode, calendars, preview=name in previews)
                if not s.close:
                    continue
                actual = s.close
                if mode == "mock":
                    published = actual + timedelta(minutes=s.lag_minutes)
                    source, contract = "Synthetic", name
                elif name in previews:
                    # No fabricated tick or publication time for date-only PX_LAST.
                    actual, source, contract = pd.NaT, "PX_LAST", ticker
                    published = getattr(r, "available_timestamp", pd.NaT)
                    if pd.notna(published):
                        published = aware(published)
                else:
                    source = getattr(r, "pricing_source", convention.pricing_source)
                    if source != convention.pricing_source:
                        raise ValueError("Pricing source mismatch")
                    contract = getattr(r, "contract", None)
                    if pd.isna(contract) or not str(contract).strip():
                        if spec.market in {"oil", "metal", "credit"}:
                            statuses[name] = "Check roll"
                            break
                        contract = ticker
                    published = getattr(r, "available_timestamp", pd.NaT)
                    if pd.notna(published):
                        published = aware(published)
                        if published < actual:
                            raise ValueError("Publication before observation")
                rows.append((name, d, actual, published, r.px_last, source, contract))
            except (KeyError, ValueError, TypeError, OverflowError):
                if mode == "mock":
                    raise
                statuses[name] = "Invalid"
                break
    result = pd.DataFrame(rows, columns=["instrument", "session_date", "actual_timestamp",
                                         "available_timestamp", "value", "pricing_source", "contract"])
    result.attrs.update(status=statuses, previews=previews)
    return result


# ----- Validation and financial calculations --------------------------------
def normalize_ticks(raw: pd.DataFrame, s: Session, as_of: datetime, mode: str,
                    allow_proxy: bool = False, *, securities: dict | None = None) -> pd.DataFrame:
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
    if securities is not None:
        if df.is_proxy.iloc[0] or not df.source_ticker.eq(df.instrument.map(securities)).all():
            raise ValueError("Security request returned a different CUSIP or a proxy")
    elif df.is_proxy.iloc[0]:
        if not allow_proxy:
            raise PermissionError("Security proxy requires explicit approval")
        for name, subset in df.groupby("instrument"):
            expected = resolve_historical_benchmark(name, s.day, s.close, mode=mode, as_of=as_of)
            if not expected or not subset.source_ticker.eq(expected.cusip).all():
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


def unavailable_asset(status: str) -> dict:
    return dict(last=None, change=None, status=status, previous=None, early=False)


def asset_results(df: pd.DataFrame, day: date, as_of: datetime, mode: str,
                  calendars=None) -> dict:
    values = {}
    for name, spec in ASSETS.items():
        problem = df.attrs.get("status", {}).get(name)
        preview = name in df.attrs.get("previews", ())
        try:
            cur = session(spec.market, day, mode, calendars, preview=preview)
            if not cur.close and mode == "bloomberg":
                values[name] = unavailable_asset("Closed")
                continue
            if problem:
                values[name] = unavailable_asset(problem)
                values[name]["early"] = cur.early
                continue
            prev = previous(spec.market, day, mode, calendars, preview=preview)
        except (KeyError, ValueError, TypeError):
            if mode == "mock":
                raise
            values[name] = unavailable_asset(problem or "Calendar")
            continue
        obs = df.loc[df.instrument == name]
        status, last, change = "", None, None
        pair = []
        for s in (cur, prev):
            lag = s.lag_minutes
            if mode == "bloomberg" and not preview:
                lag = max(lag, VERIFIED_DAILY[name].finalization_minutes)
            if not s.close:
                status = "Closed"
            elif s.close > as_of or (preview and s.day >= as_of.astimezone(TZ_NY).date()):
                status = "Pending"
            else:
                row = obs[obs.session_date == s.day]
                if len(row) > 1:
                    status = "Duplicate"
                elif row.empty or (not preview and row.actual_timestamp.iloc[0] != s.close):
                    status = "Missing"
                elif (row.available_timestamp.iloc[0] if pd.notna(row.available_timestamp.iloc[0])
                      else s.close + timedelta(minutes=lag)) > as_of:
                    status = "Pending"
                elif pd.isna(row.value.iloc[0]) or not np.isfinite(row.value.iloc[0]):
                    status = "Missing"
                else:
                    pair.append(next(row.itertuples(index=False)))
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
        if mode == "bloomberg":
            values[name].update(ticker=BLOOMBERG_TICKERS[name], daily_preview=preview,
                                source=pair[0].pricing_source if pair else None)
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
                  tokyo: str, london: str, ny: str, allow_proxy: bool, strict: bool,
                  manual_cusips: dict | None = None) -> dict:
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

    cache = {}
    overrides = manual_mapping(MANUAL_CUSIPS if manual_cusips is None else manual_cusips)
    errors = calendars.setdefault("_errors", {}) if calendars is not None else {}

    def identities(s, at):
        result = {}
        for t in TENORS:
            try:
                record = resolve_historical_benchmark(
                    t, at.astimezone(TZ_NY).date(), at, mode=mode, as_of=as_of,
                    bq=bq, cache=cache, overrides=overrides)
            except Exception as exc:
                if mode == "mock":
                    raise
                errors[f"Benchmark {t} {s.day}"] = type(exc).__name__
                record = None
            if record:
                result[t] = record
        if len({r.cusip for r in result.values()}) != len(result):
            raise ValueError("Duplicate benchmark CUSIP across tenors")
        return result

    def observations(s, at, ids):
        """Price only the requested immutable identities, even before benchmark entry."""
        if not ids:
            return {}, pd.DataFrame()
        if mode == "mock":
            raw = synthetic_ticks(s, securities=ids)
            ticks = normalize_ticks(raw, s, as_of, mode, securities=ids)
            frames = [ticks]
        else:
            def read(method, loader):
                if loader is None:
                    return pd.DataFrame()
                try:
                    raw = loader(bq, s.day, min(at, as_of), as_of, dict(ids))
                    return normalize_ticks(raw, s, as_of, mode, securities=ids)
                except Exception as exc:
                    errors[f"{method} {s.day}"] = type(exc).__name__
                    return pd.DataFrame()

            native = read("snapshot", SECURITY_SNAPSHOT_ADAPTER) if at <= as_of else pd.DataFrame()
            ticks = read("intraday", SECURITY_INTRADAY_ADAPTER)
            frames = [native, ticks]
        best = {}
        for frame in frames:
            snap, _ = extract_snapshot(frame, s, clock(s.day, convention), at, as_of, max_age)
            if len(snap) > len(best):
                best = snap
            if len(best) == len(ids):
                break
        for t, record in best.items():
            record["cusip"] = ids[t]
        return best, ticks

    # Before a requested cutoff, only the partial intraday figure may use the
    # security known at AS_OF. Never resolve a future benchmark to plot history.
    old = identities(prev, baseline)
    new = identities(cur, min(end, as_of)) if as_of >= opening else {}
    fixed = {t: r.cusip for t, r in new.items()}
    changed = {t: r.cusip for t, r in old.items() if fixed.get(t) != r.cusip}
    current, ticks = observations(cur, end, fixed)
    prior, _ = observations(prev, baseline, fixed)
    previous_benchmark = {t: prior[t] for t in prior if t in old and t not in changed}
    if changed:
        old_prices, _ = observations(prev, baseline, changed)
        previous_benchmark.update(old_prices)

    def comparable(t, prices):
        if t in prices and t in current and prices[t]["pricing_source"] == current[t]["pricing_source"]:
            return prices[t]["yield"]
        return None

    comparisons = {}
    for t in TENORS:
        comparisons[t] = benchmark_comparison(
            old.get(t), new.get(t) if as_of >= end else None,
            comparable(t, previous_benchmark), comparable(t, prior),
            current.get(t, {}).get("yield"), baseline, end)
    data.update(current=current, prior=prior, previous_benchmark=previous_benchmark,
                benchmarks=comparisons)
    if any(r.resolution_status == "manual" for r in (*old.values(), *new.values())):
        data["notes"].append("Manual CUSIP")
    unknown = [t for t, r in comparisons.items() if r["roll_status"] == "unknown"]
    if unknown and as_of >= end:
        data["notes"].append("Roll status unknown" + (" · " + ", ".join(unknown)
                                                      if len(unknown) < len(TENORS) else ""))
    missing = [t for t in TENORS if t not in fixed]
    absent = [t for t in TENORS if t not in current]
    incomplete = [t for t in TENORS if t not in prior and comparisons[t]["roll_status"] != "roll"]
    if end > as_of:
        data["curve_status"] = "Snapshot after as-of"
    elif missing:
        data["curve_status"] = "Historical benchmark unavailable · " + ", ".join(missing)
    elif absent:
        data["curve_status"] = "Missing or stale snapshot · " + ", ".join(absent)
    elif incomplete:
        data["curve_status"] = "Previous snapshot unavailable · " + ", ".join(incomplete)
    elif any(compatible(current[t], prior[t]) for t in prior):
        data["curve_status"] = "Inconsistent same-security source"

    if not bounds:
        data["line_status"] = "Session has not started"
    elif not fixed:
        data["line_status"] = "Historical benchmark unavailable"
    elif ticks.empty:
        data["line_status"] = "Security intraday history unavailable"
    else:
        try:
            series = intraday_changes(ticks, prior, *bounds, interval, max_age)
        except ValueError as exc:
            data["line_status"] = str(exc)
            return data
        gaps = [t for t in TENOR_COLORS if series[t].isna().all()]
        # A missing when-issued baseline suppresses only that tenor, never
        # substitutes the previous benchmark or flattens the series to zero.
        unexplained = [t for t in gaps if comparisons[t]["roll_status"] != "roll"]
        if (strict and unexplained) or len(gaps) == len(TENOR_COLORS):
            data["line_status"] = "Intraday unavailable · " + ", ".join(gaps)
        else:
            if gaps:
                data["line_note"] = "Unavailable " + ", ".join(gaps)
            if bounds[1] == end:
                for t in TENOR_COLORS:
                    final = series[t].iloc[-1]
                    if t in current and t in prior and np.isfinite(final) and not np.isclose(
                            final, bp(current[t]["yield"], prior[t]["yield"]), atol=1e-7):
                        data["line_status"] = "Intraday endpoint differs from snapshot"
            data["series"] = series
    age = max((r["observation_age"] for r in (*current.values(), *prior.values())), default=0)
    if age:
        data["notes"].append(f"Prints up to {age:g} min before cutoff")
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
    extra = footer.count("<br>")*14
    b += extra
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
        note(fig, 1, 0, footer, r-16, 13-b+extra/2, 10, GREY, "right")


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


def roll_footer(notes: list, text: str) -> str:
    """Keep roll information in the exported plot, clear of the source note."""
    normal = "  ·  ".join(notes)
    if not text:
        return normal
    gold = f'<span style="color:{ROLL_COLOR}">{text}</span>'
    if not normal:
        return gold
    return normal + ("<br>" if len(normal)+len(text) > 86 else "  ·  ") + gold


def benchmark_hover(record: dict) -> str:
    """Describe the two historical benchmark identities and the three changes."""
    if not record:
        return ""
    parts = []
    for key in ("previous", "current"):
        bond = record[key]
        value = "unknown"
        if bond:
            value = bond["cusip"]
            if bond["coupon"] is not None:
                value += f" · {bond['coupon']:g}%"
            if bond["maturity_date"]:
                value += " · " + bond["maturity_date"]
        parts.append(f"{key.title()} benchmark  {value}")
    if record["roll_status"] == "roll":
        stamp = record["transition_timestamp"]
        when = (aware(stamp).astimezone(TZ_NY).strftime("%d %b %Y %H:%M:%S ET")
                if stamp else "unknown")
        parts.append("Transition  " + when)
    for label, key in (("Same security", "same_security_change_bp"),
                       ("Benchmark change", "benchmark_change_bp"), ("Roll effect", "roll_effect_bp")):
        value = record[key]
        parts.append(label + "  " + (signed(value, 2)+" bp" if value is not None else "unavailable"))
    return "<br>" + "<br>".join(parts)


def curve_label_shifts(lines: np.ndarray, i: int, bar: float, height: int,
                       spacing: float) -> tuple[float, float]:
    """Place both labels in screen pixels, accounting for nearby sloping segments."""
    # Measure from the plot bottom. Reserve half the text width on either side
    # of each marker so a steep segment cannot cut through a number.
    centers = np.arange(10, height-9)
    clear = np.ones(len(centers), dtype=bool)
    for line in lines:
        if not np.isfinite(line[i]):
            continue
        edges = line[i] + (line[max(i-1, 0):i+2] - line[i]) * (19 / spacing)
        clear &= (centers < np.nanmin(edges)-10) | (centers > np.nanmax(edges)+10)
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
    comparisons = data.get("benchmarks", {})
    rolls = {t: r["roll_effect_bp"] for t, r in comparisons.items() if r["roll_status"] == "roll"}
    effects = [f"{t} ({signed(v)} bp)" if v is not None else f"{t} (unavailable)"
               for t, v in rolls.items()]
    foot = "* Benchmark roll · " + ", ".join(effects) if rolls else ""
    style(fig, 0, data["day"], mode, width, snapshot_title(data), roll_footer(data["notes"], foot))
    if data["curve_status"]:
        return unavailable(fig, data["curve_status"])
    hover = [benchmark_hover(comparisons.get(t, {})) for t in TENORS]
    latest = np.array([data["current"][t]["yield"] for t in TENORS])
    prior = np.array([data["prior"].get(t, {}).get("yield", np.nan) for t in TENORS])
    changes = bp(latest, prior)
    lo, hi = np.nanmin([latest, prior]), np.nanmax([latest, prior])
    margin = fig.layout.margin
    height = fig.layout.height - margin.t - margin.b
    spacing = (width - margin.l - margin.r) / len(TENORS)
    # Independent scales on the same canvas, with room for the outermost labels.
    mid = (lo+hi)/2
    half = max(hi-lo, .04)/2 * height/(height-54)
    cap = max(.5, np.max(np.abs(changes[np.isfinite(changes)]), initial=0.) * height/(height-54))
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
    if rolls:
        fig.update_xaxes(tickmode="array", tickvals=list(TENORS),
                         ticktext=[f'<span style="color:{ROLL_COLOR}">{t}*</span>' if t in rolls
                                   else t for t in TENORS])
    for y, s, at, current in [(prior, data["prev"], data["baseline"], False),
                              (latest, data["cur"], data["end"], True)]:
        label = session_label(s, at)
        if not current and (rolls or any(r["roll_status"] == "unknown" for r in comparisons.values())):
            label += " · same securities"
        fig.add_trace(go.Scatter(
            x=TENORS, y=y, name=label, mode="lines+markers" if current else "lines",
            connectgaps=False, customdata=hover,
            marker=dict(size=6, color=NAVY), legendrank=1 if current else 2,
            zorder=2 if current else 1,
            line=dict(color=NAVY if current else COLORS["previous"], width=2 if current else 1.4,
                      dash="solid" if current else "dash", shape="linear"),
            hovertemplate="%{x}   %{y:.3f}%%{customdata}<extra>%{fullData.name}</extra>"), secondary_y=False)
    fig.add_trace(go.Bar(x=TENORS, y=changes, width=.44, name="1D change (bp)",
                         opacity=.66, zorder=0, marker_color=[direction(v if np.isfinite(v) else None)
                                                            for v in changes],
                         showlegend=False, customdata=hover,
                         hovertemplate="%{x}   %{y:+.1f} bp%{customdata}<extra></extra>"), secondary_y=True)
    lines = (1 + (np.array([latest, prior])-mid)/half) * height/2
    for i, v in enumerate(changes):
        valid = np.isfinite(v)
        bar = (1 + (v/cap if valid else 0)) * height/2
        dy, db = curve_label_shifts(lines, i, bar, height, spacing)
        fig.add_annotation(x=TENORS[i], y=latest[i], text=f"<b>{latest[i]:.3f}</b>",
                           yshift=dy, showarrow=False, font=dict(size=12, color=NAVY),
                           bgcolor="rgba(255,255,255,.88)", borderpad=0)
        fig.add_annotation(x=TENORS[i], y=v if valid else 0, yref="y2", text=signed(v) if valid else "N/A",
                           yshift=db, showarrow=False, bgcolor="rgba(255,255,255,.88)", borderpad=0,
                           font=dict(color=direction(v, True) if valid else GREY, size=12))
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
    comparisons = data.get("benchmarks", {})
    transitions, untimed = {}, []
    for t in TENOR_COLORS:
        record = comparisons.get(t, {})
        if record.get("roll_status") == "roll":
            stamp = record["transition_timestamp"]
            if stamp:
                transitions.setdefault(aware(stamp), []).append(t)
            else:
                untimed.append(t)
    if data.get("line_note"):
        notes.append(data["line_note"])
    if data["baseline"] and not data["line_status"]:
        notes.append("vs " + session_label(data["prev"], data["baseline"]))
    if data["bounds"] and data["end"] and data["bounds"][1] < data["end"]:
        notes.append("Through " + et(data["bounds"][1]) + " ET")
        if data["curve_status"] == "Snapshot after as-of":
            notes.append("Snapshot pending")
    foot = "Roll time unavailable · " + ", ".join(untimed) if untimed else ""
    style(fig, 1, data["day"], mode, width, snapshot_title(data), roll_footer(notes, foot))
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
    labels_at = []
    for marker, key in [("LDN", "london"), ("NY", "ny")]:
        pos = (data[key]-grid[0]).total_seconds()/60
        if 0 <= pos <= x[-1]:
            fig.add_shape(type="line", x0=pos, x1=pos, yref="paper", y0=0, y1=.9,
                          line=dict(color=COLORS["zero_line"], width=.9, dash="dash"), layer="below")
            note(fig, pos/x[-1], .96, marker, size=10, anchor="center")
            labels_at.append(pos/x[-1])
    for timestamp in sorted(transitions):
        if grid[0] <= timestamp <= grid[-1]:
            pos = (timestamp-grid[0]).total_seconds()/60
            fig.add_shape(type="line", x0=pos, x1=pos, yref="paper", y0=0, y1=.9,
                          line=dict(color=ROLL_COLOR, width=.9, dash="dash"), layer="below")
            frac = pos/x[-1]
            if not any(abs(p-frac) < .05 for p in labels_at):
                note(fig, frac, .96, "Roll", size=10, color=ROLL_COLOR, anchor="center")
                labels_at.append(frac)
            elif any(abs((data[k]-timestamp).total_seconds()/60) < .05*x[-1]
                     for k in ("ny", "london")):
                note(fig, frac, .96, "Roll", dy=12, size=10, color=ROLL_COLOR, anchor="center")
    finals = df.iloc[-1].dropna().to_dict()
    positions = separated(finals, low+.05*(high-low), high-.05*(high-low),
                          (high-low)*16/(HEIGHTS[1]-fig.layout.margin.t-fig.layout.margin.b))
    for t, color in TENOR_COLORS.items():
        if df[t].isna().all():
            continue
        actual = df.attrs["times"].get(t, grid)
        times = actual.tz_convert(TZ_TOKYO).strftime("%d %b %H:%M JST")
        fig.add_trace(go.Scatter(x=(actual-grid[0]).total_seconds()/60, y=df[t],
                                 mode="lines", name=t, connectgaps=False,
                                 line=dict(color=color, width=1.7, shape="linear", simplify=False),
                                 customdata=times, hovertemplate="%{customdata}   %{y:+.2f} bp"
                                 + benchmark_hover(comparisons.get(t, {}))
                                 + "<extra>%{fullData.name}</extra>"))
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
    preview = any(row.get("daily_preview") for row in values.values())
    if preview:
        footer = "Daily PX_LAST preview · close times unverified"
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
        header=dict(values=["<b>Instrument</b>", "<b>Last</b>" if preview else "<b>CLS</b>", "<b>1D</b>"], align=align,
                    height=28, fill_color=WHITE, line_width=0, font=dict(color=GREY, size=11)),
        cells=dict(values=[names, levels, moves], align=align, height=row_height,
                   fill_color=WHITE, line_width=0, font=dict(color=[NAVY, NAVY, ink], size=12))),
        row=1, col=1)
    for i in range(len(names)+1):
        y = 1-(28+i*row_height)/(HEIGHTS[2]-78)
        fig.add_shape(type="line", xref="paper", yref="paper", x0=0, x1=.415,
                      y0=y, y1=y, line=dict(color=GRID, width=.65))
    if not any(values[t]["change"] is not None for t in SECTORS):
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
        reason = next(iter(sector_status)) if len(sector_status) == 1 else "Unavailable"
        note(fig, .735, .5, "Equity close · " + reason, anchor="center", size=13)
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
         manual_cusips: dict | None = None,
         allow_unverified_close: bool = ALLOW_UNVERIFIED_CLOSE,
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
    diagnostics = {}
    try:
        data = treasury_data(day, cutoff, mode, bq, calendars, close_time_et, early_close_policy,
                             intraday_interval_minutes, snapshot_max_age_minutes,
                             intraday_start_override, intraday_end_override, tokyo_start_jst,
                             london_start_local, ny_start_local, allow_proxy_series, strict_data_validation,
                             manual_cusips)
    except Exception as exc:
        if mode == "mock":
            raise
        calendars["_errors"]["treasury"] = type(exc).__name__
        status = "Treasury session or feed unavailable"
        data = dict(day=day, convention=close_time_et, cur=Session(day, None),
                    current={}, prior={}, end=None, baseline=None, bounds=None,
                    notes=[], curve_status=status, line_status=status)
    if mode == "mock":
        start = min(previous(m, day, mode, calendars).day for m in MOCK_CLOSE_ET)
        raw = synthetic_daily(start, day)
        values = asset_results(normalize_daily(raw, mode), day, cutoff, mode)
    else:
        try:
            raw = DAILY_ADAPTER(bq, day-31*DAY, day, cutoff)
            diagnostics["generic_daily_counts"] = raw.attrs.get("generic_daily_counts", {})
            normalized = normalize_daily(raw, mode, calendars, day=day,
                                         allow_unverified_close=allow_unverified_close)
            values = asset_results(normalized, day, cutoff, mode, calendars)
        except Exception as exc:
            calendars["_errors"]["daily"] = type(exc).__name__
            values = {k: unavailable_asset("Data error") for k in ASSETS}
        diagnostics["issues"] = calendars["_errors"]
        if diagnostics["issues"]:
            warnings.warn("Bloomberg report issues. Inspect figures[2].layout.meta['bloomberg'] "
                          "and print(BQUANT_CHECKS).", stacklevel=2)
    figures = (figure_curve(data, mode, figure_width), figure_intraday(data, mode, figure_width),
               figure_cross(values, day, mode, figure_width))
    tag = {"15:00": "3PM", "17:00": "5PM"}.get(close_time_et, close_time_et.replace(":", "")+"ET")
    if data["end"] and et(data["end"]) != close_time_et:
        tag += "_Early_" + et(data["end"]).replace(":", "")
    for i, fig in enumerate(figures):
        file_tag = tag if i < 2 else "Instrument_Closes"
        if i == 2 and any(row.get("daily_preview") for row in values.values()):
            file_tag = "Daily_PX_LAST"
        meta = dict(mode=mode, report_date=day.isoformat(), as_of=cutoff.isoformat(),
                    filename=f"{FILE_NAMES[i]}_{day:%Y%m%d}_{file_tag}")
        if mode == "bloomberg":
            meta["bloomberg"] = diagnostics
        if i < 2:
            meta.update(current=data["current"], prior=data["prior"],
                        previous_benchmark=data.get("previous_benchmark", {}),
                        benchmarks=data.get("benchmarks", {}),
                        status=data["curve_status" if i == 0 else "line_status"])
        else:
            meta.update(assets=values)
        fig.update_layout(meta=meta)
        if show:
            fig.show(renderer=RENDERER, config=export_config(fig, png_scale))
    return figures


# ----- Synthetic regression suite ------------------------------------------
def test_benchmark_rolls(check, rejects) -> None:
    """Exercise dated resolution, return decomposition and static Plotly content."""
    d = date.fromisoformat(MOCK_ROLL_DATE)
    early, late = clock(d, "15:00"), clock(d, "17:00")
    cutoff = late+DAY
    start = clock(d-DAY, "17:00")
    transition = clock(d, MOCK_ROLL_TIME_ET)

    def resolve(ts, **options):
        return resolve_historical_benchmark("10Y", ts.astimezone(TZ_NY).date(), ts,
                                            mode="mock", as_of=cutoff, **options)

    aliases = resolve_alias_candidates("10Y", cutoff, "mock")
    new, old = resolve(late), resolve(early)
    check(new.cusip == aliases["CT10 Govt"] == aliases["CT10A Govt"], "current aliases")
    check(old.cusip == aliases["CT10B Govt"], "today's old was current at 15:00")
    check(resolve(late-182*DAY).cusip == aliases["CT10C Govt"], "double-old was current")
    check(resolve(late-455*DAY).cusip not in aliases.values(), "archive outside current aliases")
    check(len({resolve(late-n*91*DAY).cusip for n in range(6)}) == 6, "multiple historical rolls")
    check(resolve(transition).cusip == new.cusip and
          resolve(transition-timedelta(seconds=1)).cusip == old.cusip, "half-open intervals")
    check(new.auction_timestamp < early < transition and new.issue_date > d,
          "auction and issue do not determine benchmark transition")
    check(resolve(cutoff+DAY) is None, "no future identity")
    rejects(lambda: resolve_historical_benchmark("10Y", d-DAY, late, mode="mock", as_of=cutoff))
    rejects(lambda: manual_mapping({("10Y", late): "CT10A Govt"}))
    rejects(lambda: manual_mapping({("10Y", late): new.cusip[:-1]+str((int(new.cusip[-1])+1)%10)}))
    calls = []

    def archive(*args):
        calls.append(args)
        return [old, new]

    cache = {}
    for ts in (start, late, late):
        check(resolve(ts, cache=cache, adapter=archive) is not None, "cached interval lookup")
    check(len(calls) == 1 and calls[0][-1] == aliases, "archive reused per execution")
    check(resolve(start, adapter=lambda *_: [new]) is None, "no current-security substitution")
    check(resolve(late, adapter=lambda *_: [replace(new, available_timestamp=cutoff+DAY)]) is None,
          "unpublished mapping")
    check(resolve(late, adapter=lambda *_: [new, replace(new, cusip=old.cusip)]) is None,
          "reject conflicting intervals")
    undated = replace(new, benchmark_effective_from=None, benchmark_effective_to=None)
    check(resolve(late, adapter=lambda *_: [undated]) is None, "reject undated alias")
    check(resolve(late, adapter=lambda *_: [replace(undated, verified_at=late)]) is not None,
          "verified point evidence")
    manual = manual_mapping({("10Y", late.isoformat()): new.cusip})
    check(resolve(late, overrides=manual).resolution_status == "manual" and
          resolve(early, overrides=manual).cusip == old.cusip, "exact override only")
    reopening = replace(old, auction_date=d, auction_timestamp=clock(d, "13:00"), issue_date=d+DAY,
                        benchmark_effective_from=transition, benchmark_effective_to=new.benchmark_effective_to)
    reopened = resolve(late, adapter=lambda *_: [old, reopening])
    record = benchmark_comparison(resolve(start), reopened, 4., 4., 4.1, start, late)
    check(record["roll_status"] == "unchanged" and record["roll_effect_bp"] == 0,
          "same-CUSIP reopening")
    unknown = benchmark_comparison(None, new, None, 4., 4.1, start, late)
    check(unknown["roll_status"] == "unknown" and unknown["roll_effect_bp"] is None,
          "unknown previous identity")
    check(benchmark_comparison(old, None, 4., None, None, start, late)["roll_status"] == "unknown",
          "unknown current identity")
    record = benchmark_comparison(old, new, 4., 4.023, 4.050, start, late)
    check(np.allclose([record["benchmark_change_bp"], record["same_security_change_bp"],
                       record["roll_effect_bp"]], [5., 2.7, 2.3]), "change decomposition")

    def scenario(hhmm, overrides=None):
        return treasury_data(d, cutoff, "mock", None, None, hhmm, "actual", 5, 5,
                             None, None, "08:00", "08:00", "08:00", False, True,
                             manual_cusips=overrides or {})

    before, after = scenario("15:00"), scenario("17:00")
    check(before["current"]["10Y"]["cusip"] == old.cusip and
          after["current"]["10Y"]["cusip"] == new.cusip, "15:00 vs 17:00 benchmark")
    check(after["prior"]["10Y"]["cusip"] == new.cusip and
          after["previous_benchmark"]["10Y"]["cusip"] == old.cusip, "two distinct baselines")
    comparison = after["benchmarks"]["10Y"]
    i = TENORS.index("10Y")
    curve, lines = figure_curve(after, "mock", 800), figure_intraday(after, "mock", 800)
    check(np.isclose(curve.data[-1].y[i], comparison["same_security_change_bp"]) and
          np.isclose(after["series"]["10Y"].iloc[-1], comparison["same_security_change_bp"]),
          "fixed security reconciliation")
    check("same securities" in curve.data[0].name and "10Y*" in curve.layout.xaxis.ticktext[i],
          "visible roll legend and tick")
    check(any("10Y (+2.3 bp)" in a.text and ROLL_COLOR in a.text for a in curve.layout.annotations),
          "static roll footnote")
    check(all(x in curve.data[1].customdata[i] for x in (old.cusip, new.cusip, "Transition", "Roll effect")),
          "hover detail")
    check(any(sh.line.color == ROLL_COLOR and sh.x0 == (transition-after["bounds"][0]).total_seconds()/60
              for sh in lines.layout.shapes), "verified intraday marker position")
    check(not any("roll" in a.text.lower() for f in (figure_curve(before, "mock", 800),
              figure_intraday(before, "mock", 800)) for a in f.layout.annotations), "clean non-roll day")

    overrides = {(t, late.isoformat()): r["current"]["cusip"] for t, r in after["benchmarks"].items()
                 if r["roll_status"] == "roll"}
    untimed = figure_intraday(scenario("17:00", overrides), "mock", 800)
    check(not any(sh.line.color == ROLL_COLOR and sh.line.dash == "dash" for sh in untimed.layout.shapes) and
          any("Roll time unavailable" in a.text for a in untimed.layout.annotations), "unknown transition")
    ids = {"10Y": new.cusip}
    before_coverage = session("treasury", d-7*DAY, "mock")
    check(synthetic_ticks(before_coverage, securities=ids).empty, "no pre-coverage WI history")
    raw = synthetic_ticks(after["cur"], securities=ids)
    rejects(lambda: normalize_ticks(raw.assign(source_ticker=old.cusip), after["cur"],
                                    cutoff, "mock", securities=ids))
    ticks = normalize_ticks(raw[raw.timestamp >= transition], after["cur"], cutoff, "mock", securities=ids)
    gap = intraday_changes(ticks, after["prior"], *after["bounds"], 5, 5)
    check(gap.loc[gap.index < transition, "10Y"].isna().all() and
          gap.loc[transition:, "10Y"].notna().all(), "no pre-transition extrapolation")
    after["prior"].pop("10Y")
    after["benchmarks"]["10Y"] = benchmark_comparison(old, new, 4., None, 4.05, start, late)
    missing = figure_curve(after, "mock", 800)
    check(np.isnan(missing.data[0].y[i]) and np.isnan(missing.data[-1].y[i]) and
          any("10Y (unavailable)" in a.text for a in missing.layout.annotations),
          "missing when-issued comparison and effect")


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
    saturday = raw[raw.DATE.dt.weekday == 5]
    check(saturday.drop(index="Bitcoin").px_last.isna().all(), "weekend NaNs on closed markets")
    check(np.isfinite(saturday.loc["Bitcoin", "px_last"]), "Bitcoin weekend mark")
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
    benchmark = resolve_historical_benchmark(
        "2Y", d-DAY, clock(d-DAY, "17:00"), mode="mock", as_of=after).cusip
    check(p.iloc[0].source_ticker != benchmark, "dated benchmark")
    check(compatible(p.iloc[0], dict(p.iloc[0], source_ticker=benchmark)) == "Benchmark roll",
          "roll cannot enter P&L")
    check(compatible(p.iloc[0], exact["2Y"]), "no proxy mixing")
    check(callable(TRADING_CALENDAR) and callable(DAILY_ADAPTER), "daily and calendar adapters")
    dates = pd.to_datetime(["2026-04-03", "2026-11-26"])
    expected = frozenset(dates.date)
    for frame in (pd.DataFrame({"DATE": dates}), pd.DataFrame(index=dates),
                  pd.DataFrame({"calendar_non_settlement_dates": [list(dates)]}),
                  pd.DataFrame({"DATE": [after], "NON_SETTLEMENT_DATE": ["2026-04-03"]})):
        check(normalize_calendar(frame, date(2026, 1, 1), d) ==
              (expected if len(frame.columns) < 2 else {dates[0].date()}), "calendar normalization")
    for frame in (pd.DataFrame({"unknown": ["US"]}), pd.DataFrame({"DATE": [1]}),
                  pd.DataFrame({"DATE": [after]}), pd.DataFrame({"DATE": ["2025-12-31"]}),
                  pd.DataFrame({"DATE": dates, "DATES": dates})):
        rejects(lambda: normalize_calendar(frame, date(2026, 1, 1), d))
    calendars = {"US": expected, "#A": expected}
    gf = date(2026, 4, 3)
    check(bloomberg_trading_calendar("treasury", gf, calendars)[:3] == (True, "12:00", True),
          "trading override of non-settlement")
    check(not bloomberg_trading_calendar("equity", gf, calendars)[0], "equity holiday")
    check(not bloomberg_trading_calendar("treasury", date(2026, 11, 11), calendars)[0],
          "SIFMA closure without settlement flag")
    check(bloomberg_trading_calendar("equity", early.day, calendars)[1] == "13:00",
          "NYSE shortened session")
    rejects(lambda: bql_ids(["invalid')"]))
    check(mapping_status("Energy", "Fixture Equity", {"Energy": "Fixture Equity"}),
          "reject equity security as a sector index")
    check(mapping_status("Energy", "SPX Index", {"Energy": "SPX Index", "SPX": "SPX Index"}),
          "reject duplicate benchmark")
    check(set(SPX_PRICE_INDICES) == set(SECTORS) | {"SPX"} and
          len(set(SPX_PRICE_INDICES.values())) == 12, "distinct SPX and sector IDs")
    check(set(CROSS_ASSET_TICKERS) == set(CROSS), "cross-asset mapping coverage")
    check(mapping_status("USDJPY", "Fixture Index", {"USDJPY": "Fixture Index"}),
          "reject index as an FX pair")
    check(mapping_status("CDX HY", "Fixture Equity", {"CDX HY": "Fixture Equity"}),
          "reject equity as a credit index")

    class DailyFixture:
        """Synthetic ID-indexed response, including Bloomberg-style suffix capitalization."""
        def execute(self, query):
            if "get(px_last)" not in query or "with(dates=range(-" not in query:
                raise AssertionError("Unexpected daily request")
            return [self]

        def df(self):
            rows = [(ticker.upper(), pd.Timestamp(day), "USD", 100. + i)
                    for ticker in BLOOMBERG_TICKERS.values() if ticker
                    for i, day in enumerate((d-DAY, d, d+DAY))]
            return pd.DataFrame(rows, columns=["ID", "DATE", "CURRENCY", "px_last"]).set_index("ID")

    fixture = DailyFixture()
    preflight = validate_tickers(fixture)
    check(all(r.check == ("ID returned" if r.ID else "Unmapped") for r in preflight.itertuples()),
          "daily identifier coverage across asset classes")
    check(validate_tickers(fixture, SPX_PRICE_INDICES)["check"].eq("ID returned").all(),
          "schema and case-insensitive identifier validation")
    daily, status = daily_batches(fixture, BLOOMBERG_TICKERS, d-DAY, d)
    check(len(daily) == 2*sum(bool(v) for v in BLOOMBERG_TICKERS.values())
          and daily.DATE.max().date() == d,
          "bound daily range using DATE")
    if not VERIFIED_DAILY and all(BLOOMBERG_TICKERS.get(k) == t for k, t in SPX_PRICE_INDICES.items()):
        confirmed = normalize_daily(daily, "bloomberg", calendars, day=d)
        check(confirmed.empty, "no implicit approval of daily closes")
        preview = normalize_daily(daily, "bloomberg", calendars, day=d, allow_unverified_close=True)
        check(preview.actual_timestamp.isna().all(), "daily dates are not intraday timestamps")
        assets = asset_results(preview, d, after+DAY, "bloomberg", calendars)
        check(all(np.isclose(assets[k]["change"], 1.) for k in DAILY_PREVIEW_IDS),
              "daily preview covers equity indices and Bitcoin")
        check(all(assets[k]["change"] is None for k in CROSS if k not in DAILY_PREVIEW_IDS),
              "ticker-only mapping cannot authorize other returns")
        check(asset_results(preview, d, after, "bloomberg", calendars)["SPX"]["status"] == "Pending",
              "preview excludes current session")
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
    btc = cross.layout.meta["assets"]["Bitcoin"]
    check(btc["previous"] == "2026-12-11" and btc["change"] is not None, "Bitcoin Saturday return")
    check(previous("bitcoin", date(2026, 12, 14), "mock").day == date(2026, 12, 13),
          "Monday Bitcoin return uses Sunday")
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
    test_benchmark_rolls(check, rejects)
    return f"{count} synthetic checks passed"


if __name__ == "__main__":
    figures = main()
