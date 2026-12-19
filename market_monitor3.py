"""BQuant Desktop. Load with %run market_monitor2.py, then call figures = main().

Daily PX_LAST and individually verified security snapshots are separate methods.
Use print(BQUANT_CHECKS) for local verification. No data is requested on import.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
import math
import re
from typing import Callable
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots


# ----- User settings --------------------------------------------------------
MODE = "bloomberg"
TREASURY_DATA_METHOD = "individual"  # USGG only when explicitly selecting generic_daily
# Confirm locally before setting entries. Each approval covers the exact fixing,
# no fill, currency USD, settlement, YTM Mid and units for the candidate expression.
# CONFIRMED_YTM[("15:00","BVN3")] = ("yield", confirmed_unit)
# confirmed_unit is "percent" or "decimal". Keep BGN provisional.
CONFIRMED_YTM = {}
# Add "id_cusip" only after local field-level
# history was verified. These choices do not approve units or membership.
FIELD_DATE_HISTORY = set()
# Only after independent validation across known roll dates at this exact ET time.
# VERIFIED_DATED_ALIASES[("10Y","15:00")] = "CT10 Govt"
VERIFIED_DATED_ALIASES = {}
# Native PX_LAST until the USGG unit is established. Set once, never inferred from magnitude.
USGG_YIELD_UNIT = None  # "percent" for 4.25 or "decimal" for 0.0425
# Input conventions for the configured 5Y generic series. Reconcile in BQuant
# before distribution. The HY PRC ticker is a price, not a spread.
CREDIT_UNITS = {"CDX IG": "bp", "CDX HY": "price_points"}
REPORT_DATE = None
AS_OF = None
CLOSE_TIME_ET = "15:00"
EARLY_CLOSE_POLICY = "actual"  # "actual" or "unavailable"
FIGURE_WIDTH = 800
PNG_SCALE = 2
RENDERER = "plotly_mimetype+notebook"
MOCK_SEED = 372
MOCK_FINALIZATION_MINUTES = 10
MOCK_PUBLICATION_SECONDS = 15
MOCK_ROLL_DATE = "2026-12-10"
MOCK_ROLL_TIME_ET = "16:00"
MOCK_WI_HISTORY_DAYS = 3  # Fictional feed coverage, independent of auction and issue.
ROLL_COLOR = "#AC792D"

# Rolling candidate names only. Extend to other tenors only after verification.
BENCHMARK_ALIASES = {
    "10Y": {"CT10 Govt": "current", "CT10A Govt": "current",
            "CT10B Govt": "old", "CT10C Govt": "double-old", "CT10D Govt": "third-old"},
}
# One attested mapping per exact effective snapshot. Include the UTC offset.
# Example key: ("10Y", "2026-12-10T15:00:00-05:00"). Value: verified CUSIP.
MANUAL_CUSIPS: dict[tuple[str, str], str] = {}

TZ_TOKYO = ZoneInfo("Asia/Tokyo")
TZ_NY = ZoneInfo("America/New_York")
UTC = timezone.utc
DAY = timedelta(days=1)

TREASURY_TICKERS = {
    "2Y": "USGG2YR Index", "3Y": "USGG3YR Index", "5Y": "USGG5YR Index",
    "7Y": "USGG7YR Index", "10Y": "USGG10YR Index",
    "20Y": "USGG20YR Index", "30Y": "USGG30YR Index",
}
TENORS = tuple(TREASURY_TICKERS)
# User-supplied CT pattern. Candidates only. Verify coverage locally per tenor.
CT_CANDIDATES = {tenor: "CT"+tenor[:-1]+" Govt" for tenor in TENORS}
BVN3_UNIT = None  # set to "percent" or "decimal" only after reconciling in BQuant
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
    "XBTUSD": Instrument("crypto", "%", 2, 80000),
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
# Scheduling clocks only. No implied publication or settlement timestamp.
MARKET_CLOSE_ET = {
    "treasury": "17:00", "equity": "16:00", "vol": "16:15", "rates": "17:00",
    "crypto": "17:00",  # provisional reporting gate only, no assumed XBTUSD fixing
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
    "XBTUSD": "XBTUSD Curncy",
    "WTI": "CL1 Comdty",
    "Gold": "XAU Curncy",
    "CDX IG": "CDX IG CDSI GEN 5Y Corp",
    "CDX HY": "CDX HY CDSI GEN 5Y PRC Corp",
}
# None means unmapped, never a query for the display name. Keep the live
# mapping independent from mock IDs to preserve the synthetic data fixtures.
BLOOMBERG_TICKERS = {**SPX_PRICE_INDICES, **CROSS_ASSET_TICKERS}
# Market -> (settlement reference, regular session boundary ET). The Treasury
# boundary determines scheduling only. It is not a USGG pricing assertion.
MARKET_RULES = {m: ({"treasury": "US", "equity": "#A", "vol": "#A", "rates": "US",
                     "oil": "NM", "metal": "P9"}.get(m), hh) for m, hh in MARKET_CLOSE_ET.items()}
# A full year of verified weekday holidays and early closes, or exact date entries.
TRADING_YEARS = {}
TRADING_DATES = {}  # (market, ISO date) -> ET string, None when closed
VERIFIED_GENERIC = {}  # tenor -> DailyConvention with percent or decimal basis
BENCHMARK_ARCHIVE = []
SNAPSHOT_READER = None
HISTORY_READER = None
HISTORICAL_LABEL = "Historical data — vintage not verified"



@dataclass(frozen=True)
class DailyConvention:
    """Local sign-off on a specific ticker, PX_LAST basis, source and publication lag."""
    ticker: str
    pricing_source: str
    basis: str  # price_index, level, spread_bp or price_points
    finalization_minutes: int
    currency: str = "USD"
    close_type: str = "official close"
    vintage_verified: bool = False
    time_et: str | None = None  # Required for verified generic yield histories
    early_verified: bool = False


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
ALIAS_ADAPTER: Callable | None = None
BENCHMARK_ADAPTER: Callable | None = None
SECURITY_SNAPSHOT_ADAPTER: Callable | None = None

# No live source is enabled by default. Approvals are time-specific.
SOURCES = {"15:00": "BVN3", "16:00": "BVN4", "17:00": "BGN"}
VERIFIED_SOURCES = set()  # (effective ET time, source), independently confirmed
CLOSE_TYPES = dict(equity="official close", vol="index publication",
                   rates="index publication", fx="fixed snapshot", oil="settlement",
                   metal="fixed snapshot", credit="evaluated close", crypto="daily PX_LAST")
HEIGHTS = (356, 398)
MARGINS = [(56, 50, 69, 52), (16, 16, 68, 37)]
FONT_SIZE = 12
BAR_OPACITY = 0.68
COLORS = dict(background="#FFFFFF", primary="#243447", current="#183A5A",
              previous="#B8BFC7", positive="#16835D", negative="#C64E52",
              neutral="#A5ADB5", grid="#E8EBEF", secondary_text="#59636D")
NAVY, WHITE, GREY, GRID = (COLORS[k] for k in ("primary", "background", "secondary_text", "grid"))
FONT = "Arial, Helvetica, sans-serif"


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
def indicative_holidays(year: int, market: str) -> tuple[set, dict]:
    """Indicative recurring US holidays. Verified year and date overrides take priority."""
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
    if market == "crypto":
        # Calendar-day comparison. Never substitute Friday for missing Sunday.
        opened, hours, short, lag = True, MARKET_CLOSE_ET[market], False, 0
    elif mode == "mock":
        holidays, early = indicative_holidays(day.year, market)
        hours = early.get(day, MARKET_CLOSE_ET[market])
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
            sessions = [session(m, d, mode, calendars) for m in MARKET_CLOSE_ET]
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

def bql_ids(tickers) -> str:
    """Restrict inputs to plain security identifiers, never BQL expressions."""
    if not tickers or any(not isinstance(t, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9 ._+:/-]{0,95}", t) or t != t.strip() for t in tickers):
        raise ValueError("Check Bloomberg identifiers")
    return ", ".join(repr(t) for t in tickers)


def fetch_daily_data(bq, tickers=None, start: date | None = None,
                     end: date | None = None, *, include_today=False) -> pd.DataFrame:
    """Optionally request 0d for a completed New York session. Match returned DATEs explicitly.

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
    if include_today:
        try:
            df = bq.execute(f"get(px_last) for([{ids}]) with(dates=range(-{first}d,0d))")[0].df()
        except (ConnectionError, TimeoutError):
            raise
        except Exception:
            # Some services reject 0d. The verified -1d request may already
            # include the completed NY day. Always check actual DATE below.
            df = bq.execute(query)[0].df()
    else:
        df = bq.execute(query)[0].df()
    if df.index.name != "ID" and "ID" in df:
        df = df.set_index("ID")
    if (df.index.name != "ID" or not df.columns.is_unique or
            not {"DATE", "CURRENCY", "px_last"} <= set(df.columns) or
            not pd.api.types.is_datetime64_ns_dtype(df.DATE) or df.DATE.dt.tz is not None
            or not df.DATE.eq(df.DATE.dt.normalize()).all()):
        raise ValueError("Unexpected daily schema or session date")
    limit = datetime.now(TZ_NY).date() - (0 if include_today else 1)*DAY
    df = df[df.DATE <= pd.Timestamp(limit)]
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


def bloomberg_context(anchor: date, bq=None, start=None):
    if bq is None:
        import bql
        bq = bql.Service()
    start = start or anchor-62*DAY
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
    if (market, day.isoformat()) in TRADING_DATES:
        hh = TRADING_DATES[market, day.isoformat()]
        return bool(hh), hh or regular, bool(hh and hh != regular), 0
    if (market, day.year) in TRADING_YEARS:
        holidays, early = TRADING_YEARS[market, day.year]
        hh = early.get(day.isoformat(), regular)
        return day.weekday() < 5 and day.isoformat() not in holidays, hh, hh != regular, 0
    key = day.strftime("%m-%d")
    documented = day.year == 2026 and market in TRADING_CLOSED_2026
    manual = (day.isoformat() in EXCEPTIONAL_OPEN.get(market, ()) or
              day.isoformat() in EXCEPTIONAL_CLOSED.get(market, ()))
    if code not in (calendars or {}) and not (documented or manual or day.weekday() >= 5):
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
        raise ValueError("Trading schedule unverified")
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
            or (ticker.casefold() in {v.casefold() for v in TREASURY_TICKERS.values()} and TREASURY_TICKERS.get(name) != ticker)):
        return "Duplicate ID"
    if ((name in SECTORS or name in {"SPX", "NDX", "RTY", "VIX", "MOVE", "DXY"})
            and not ticker.lower().endswith(" index")):
        return "Check index"
    if name in {"USDJPY", "XBTUSD"} and not ticker.lower().endswith(" curncy"):
        return "Check ID"
    if name in {"CDX IG", "CDX HY"} and not ticker.lower().endswith(" corp"):
        return "Check CDX ID"
    return ""


def daily_batches(bq, mapping: dict, start=None, end=None, *, include_today=False, verbose=False) -> tuple[pd.DataFrame, dict]:
    """Split failed batches to prevent one entitlement or identifier poisoning the rest."""
    frames, status = [], {}

    def query(keys):
        try:
            batch = fetch_daily_data(bq, [mapping[k] for k in keys], start, end,
                                     include_today=include_today)
        except Exception as exc:
            if verbose:
                print("BQL", keys, type(exc).__name__, str(exc))
            if isinstance(exc, (ConnectionError, TimeoutError)):
                for k in keys:
                    status[k] = "Connection failed · "+type(exc).__name__
                return
            if len(keys) == 1:
                status[keys[0]] = "Query failed · "+type(exc).__name__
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
            elif not pd.api.types.is_numeric_dtype(part.px_last) and not part.empty:
                part["px_last"] = pd.to_numeric(part.px_last, errors="coerce")
                frames.append(part)
                status[key] = "" if part.px_last.notna().any() else "Non-numeric"
            elif part.px_last.dtype == bool:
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


def validate_tickers(bq, candidates: dict | None = None, *, check_calendars=False, verbose=False) -> pd.DataFrame:
    """Local preflight. Return diagnostics only, never observations or inferred approvals."""
    mapping = dict({**BLOOMBERG_TICKERS, **TREASURY_TICKERS} if candidates is None else candidates)
    raw, status = daily_batches(bq, mapping, verbose=verbose)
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


def bloomberg_daily_data(bq, start, end, as_of, *, generic=True, verbose=False):
    """Isolate daily batches by market, regardless of optional convention approvals."""
    frames, issues = [], {}
    groups = [SPX_PRICE_INDICES.keys(), [k for k in CROSS if k != "SPX"]]
    universes = [{k:BLOOMBERG_TICKERS[k] for k in group} for group in groups]
    if generic:
        universes.append(TREASURY_TICKERS)
    for mapping in universes:
        frame, status = daily_batches(bq, mapping, start, end,
            include_today=end >= as_of.astimezone(TZ_NY).date()-DAY, verbose=verbose)
        issues.update({k:v for k,v in status.items() if v})
        if not frame.empty:
            frames.append(frame)
    raw = pd.concat(frames) if frames else pd.DataFrame()
    raw.attrs["requests"] = issues
    return raw


def current_alias_ids(bq, tenor, aliases, as_of):
    """Current discovery only. Never backdate the resulting IDs."""
    if tenor != "10Y":
        return {}
    query = f"get(id_cusip) for([{bql_ids(aliases)}])"
    frame = bq.execute(query)[0].df()
    return {k: v for k, v in frame.id_cusip.items()
            if k in aliases and pd.notna(v) and int((frame.index == k).sum()) == 1}


# Fixed-security BQL. These are candidate requests for local verification.
# An API response cannot establish a timestamp, side, yield unit or membership.
def _security_history(bq, ticker, field, start, end, *, field_dates=False):
    today = datetime.now(UTC).date()
    first = max(7, (today-start).days+2)
    last = max(0, (today-end).days-2)
    ids = bql_ids([ticker])
    def query(stop):
        if field_dates:
            dates = f"dates=range(-{first}d,{stop}d)"
            expr = field[:-1]+","+dates+")" if field.endswith(")") else field+"("+dates+")"
            return f"get({expr}) for([{ids}])"
        return f"get({field}) for([{ids}]) with(dates=range(-{first}d,{stop}d))"
    stop = "0d" if not last else f"-{last}d"
    try:
        result = bq.execute(query(stop))
    except Exception as exc:
        if last or isinstance(exc, (ConnectionError, TimeoutError)):
            raise
        stop = "-1d"
        result = bq.execute(query(stop))
    frame = result[0].df()
    if field_dates:
        # Only normalize a column matching the precise expression sent.
        expr = query(stop).split(" for(")[0][4:-1]
        if expr in frame and field not in frame:
            frame = frame.rename(columns={expr:field})
    return frame


def _dated_values(frame, ticker, column, start, end):
    f = frame.reset_index() if frame.index.name == "ID" else frame.copy()
    if not f.columns.is_unique or not {"ID","DATE",column} <= set(f.columns):
        raise ValueError("Expected ID, DATE and the confirmed field column")
    if not f.ID.str.upper().eq(ticker.upper()).fillna(False).all():
        raise ValueError("Unexpected returned security")
    dates = f.DATE
    if (not pd.api.types.is_datetime64_ns_dtype(dates) or dates.dt.tz is not None
            or not dates.eq(dates.dt.normalize()).all()):
        raise ValueError("Expected unambiguous daily DATE labels")
    f = f.assign(day=dates.dt.date)
    return f[f.day.between(start,end)]


def _fixed_ticker(bq, code):
    ticker = checked_cusip(code)+" Govt"
    identity = bq.execute(f"get(id_cusip) for([{bql_ids([ticker])}])")[0].df()
    if len(identity)!=1 or checked_cusip(identity["id_cusip"].iloc[0]) != code:
        raise ValueError("Fixed security CUSIP round trip failed")
    return ticker


def _ytm_field(source, start, end):
    """BQuant YIELD history overload. Bound the query and check DATE independently."""
    if source not in SOURCES.values() or start > end:
        raise ValueError("Check yield source and NY session order")
    today = datetime.now(UTC).date()
    # Service date may differ from the UTC date. Discard padded observations.
    first = max(1, (today-start).days+2)
    last = max(0, (today-end).days-2)
    stop = f"-{last}d" if last else "0d"
    return (f"yield(start=-{first}d,end={stop},per=D,fill=NA,"
            f"side=Mid,yield_type=YTM,pricing_source='{source}')")


def _ytm_history(bq, ticker, expression, column="yield"):
    """Request only one item for one fixed security. Preserve the raw response."""
    query = f"get({expression}) for([{bql_ids([ticker])}])"
    raw = bq.execute(query)[0].df()
    # BQL can name the value column after the full expression, including
    # relative dates. Normalize it to a stable name for the daily reader.
    fields = [c for c in raw.columns if re.match(r"^yield(?:\s*\(|$)",str(c),re.I)]
    if len(fields)==1 and (column not in raw or fields[0]==column):
        normalized = raw.rename(columns={fields[0]:column})
    else:
        normalized = raw
    return raw,normalized


def _probe_dates(frame, ticker, field, previous_day, day):
    """Count exact requested dates. Never include observations or IDs in the summary."""
    if frame is None:
        return "REQUEST_FAILED"
    if "DATE" not in frame:
        return "NO_DATE"
    try:
        data = _dated_values(frame,ticker,field,previous_day,day)
        flags = []
        for target_day in (previous_day,day):
            series = data.loc[data.day==target_day,field]
            if len(series)>1:
                return "DUPLICATE"
            ok = len(series)==1 and pd.notna(series.iloc[0])
            if ok:
                if field=="id_cusip":
                    checked_cusip(series.iloc[0])
                else:
                    ok = math.isfinite(float(series.iloc[0]))
            flags.append(ok)
        return {(True,True):"BOTH_DATES", (True,False):"PREVIOUS_ONLY",
                (False,True):"REPORT_ONLY", (False,False):"NEITHER_DATE"}[tuple(flags)]
    except (ValueError,TypeError,AttributeError,KeyError):
        return "CHECK_SCHEMA"


def check_bvn3(report_date=None, *, cusip=None, alias="CT10 Govt", bq=None):
    """Test historical BVN3 marks on ONE fixed bond. Only share summary.

    The current alias is just a test bond unless a confirmed CUSIP is supplied.
    Never register historical benchmark identities or approve pricing here.
    """
    if bq is None:
        import bql
        bq = bql.Service()
    end = date.fromisoformat(str(report_date)) if report_date else datetime.now(TZ_NY).date()
    if not re.fullmatch(r"CT(?:2|3|5|7|10|20|30)[A-D]? Govt",alias):
        raise ValueError("Expected CT Treasury candidate")
    summary = dict(fixed_id_matched=False, benchmark="NOT_TESTED",
                   yield_start_end="NOT_RUN")
    out = {"errors":{}, "summary":summary}
    step = "calendar"
    try:
        calendars = {"_errors":{}}
        current_session = session("treasury",end,"bloomberg",calendars)
        prior = previous("treasury",end,"bloomberg",calendars)
        start = prior.day
        summary["sessions"] = (start.isoformat(),end.isoformat())
        if any(not s.close or s.close < clock(s.day,"15:00") for s in (prior,current_session)):
            summary["calendar"] = "NO_15H_SESSION"
            return out
        step = "fixed_security"
        if cusip is None:
            current = bq.execute(f"get(id_cusip) for([{bql_ids([alias])}])")[0].df()
            if len(current)!=1:
                raise ValueError("Alias did not resolve uniquely")
            cusip = current["id_cusip"].iloc[0]
        ticker = _fixed_ticker(bq,checked_cusip(cusip))
        out["fixed_security"] = ticker
        summary["fixed_id_matched"] = True
        step = "yield_start_end"
        out["expression"] = _ytm_field("BVN3",start,end)
        out["yield"], frame = _ytm_history(bq,ticker,out["expression"])
        summary["rows"] = len(frame)
        summary[step] = _probe_dates(frame,ticker,"yield",start,end)
    except Exception as exc:
        out["errors"][step] = str(exc)
        summary[step] = ("INVALID_PARAMETERS" if "incorrect parameters" in str(exc).lower()
                         else type(exc).__name__)
    return out


def _security_inputs(bq, sessions, times, cutoff, convention, issues, verbose):
    """Build report-scoped dated mappings and a cached fixed-security reader."""
    start, end = sessions[1].day, sessions[0].day
    source = SOURCES[convention]
    key = (convention,source)
    records = {}
    def failed(label, exc):
        issues[label] = type(exc).__name__
        if verbose:
            print(label, type(exc).__name__, str(exc))

    def dated_lookup(service, tenor, day, at, as_of, candidates):
        if BENCHMARK_ADAPTER is not archive_lookup or any(r.tenor == tenor for r in BENCHMARK_ARCHIVE):
            return BENCHMARK_ADAPTER(service,tenor,day,at,as_of,candidates)
        alias = VERIFIED_DATED_ALIASES.get((tenor,convention))
        if not alias or et(at)!=convention:
            return []
        if tenor not in records:
            records[tenor] = []
            try:
                raw = _security_history(bq,alias,"id_cusip",start,end,field_dates="id_cusip" in FIELD_DATE_HISTORY)
                df = _dated_values(raw,alias,"id_cusip",start,end)
                for s,t in zip(sessions,times):
                    part = df[df.day==s.day]
                    if t and t<=cutoff and et(t)==convention and len(part)==1 and pd.notna(part.id_cusip.iloc[0]):
                        code = checked_cusip(part.id_cusip.iloc[0])
                        records[tenor].append(Benchmark(tenor,code,alias+" dated id_cusip",
                                                        "verified",verified_at=t))
            except Exception as exc:
                failed(tenor+" dated membership",exc)
        return records[tenor]

    cache = {}
    def read(service, ident, at, as_of, requested_source):
        if et(at)!=convention or requested_source!=source or at>as_of:
            return []
        if key not in CONFIRMED_YTM:
            return SECURITY_SNAPSHOT_ADAPTER(service,ident,at,as_of,requested_source)
        column, unit = CONFIRMED_YTM[key]
        yield_percent(1.,unit)
        if ident not in cache:
            cache[ident] = None
            try:
                ticker = _fixed_ticker(service,ident)
                _, raw = _ytm_history(service,ticker,_ytm_field(source,start,end),column)
                cache[ident] = _dated_values(raw,ticker,column,start,end)
            except Exception as exc:
                failed(source+" fixed security "+str(len(cache)),exc)
        frame = cache[ident]
        if frame is None:
            raise ValueError("Security or YTM request failed")
        day = at.astimezone(TZ_NY).date()
        rows = frame[frame.day==day]
        if len(rows)>1:
            raise ValueError("Duplicate fixed security mark")
        if rows.empty or pd.isna(rows[column].iloc[0]):
            return []
        row = rows.iloc[0]
        # The approval covers USD Treasury, no fill, Mid YTM and the exact ET
        # source fixing. DATE alone never establishes the observation time.
        return [dict(value=float(row[column]), unit=unit, currency=row.get("CURRENCY","USD"),
                     security_id=ident,cusip=ident,pricing_source=source,quotation_type="mid YTM",
                     observation_date=day.isoformat(),observation_timestamp=at.isoformat(),
                     available_timestamp=None)]
    dated_lookup.dated_only = BENCHMARK_ADAPTER is archive_lookup
    return dated_lookup,read


def archive_lookup(bq, tenor, day, at, as_of, candidates):
    return [r for r in BENCHMARK_ARCHIVE if r.tenor == tenor]


def fixed_snapshot(bq, ident, at, cutoff, source):
    """Use only a locally confirmed reader with exact source/time approval."""
    if not SNAPSHOT_READER or (et(at), source) not in VERIFIED_SOURCES:
        raise ValueError("Source or reader not verified")
    return SNAPSHOT_READER(bq, checked_cusip(ident), at, cutoff, source)


ALIAS_ADAPTER = ALIAS_ADAPTER or current_alias_ids
BENCHMARK_ADAPTER = BENCHMARK_ADAPTER or archive_lookup
SECURITY_SNAPSHOT_ADAPTER = SECURITY_SNAPSHOT_ADAPTER or fixed_snapshot


# Resolve optional overrides once, after defining the two built-in adapters.
TRADING_CALENDAR = TRADING_CALENDAR_OVERRIDE or bloomberg_trading_calendar
DAILY_ADAPTER = DAILY_ADAPTER_OVERRIDE or bloomberg_daily_data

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
        ranks = {"current": -1, "old": -2, "double-old": -3, "third-old": -4}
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
            if loader is None or (loader is archive_lookup and not BENCHMARK_ARCHIVE):
                return None
            alias_key = ("candidates", tenor, as_of)
            if alias_key not in cache and not getattr(loader,"dated_only",False):
                try:
                    cache[alias_key] = resolve_alias_candidates(tenor, as_of, mode, bq)
                except Exception:
                    # Alias discovery is optional. The dated archive is authoritative.
                    cache[alias_key] = {}
            rows = loader(bq, tenor, day, at, as_of, dict(cache.get(alias_key, {})))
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
        order = list(ASSETS)
        shocks = dict(zip(order, draws[1:]))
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
    return pd.DataFrame(rows, columns=["ID", "DATE", "CURRENCY", "px_last"]).set_index("ID")

def daily_approval(name: str, ticker: str) -> DailyConvention | None:
    """Check sign-off against the current mapping and the financial calculation."""
    convention = VERIFIED_DAILY.get(name)
    if not convention or convention.ticker != ticker:
        return None
    basis = {"CDX IG": "spread_bp", "CDX HY": "price_points"}.get(name, "level")
    if name in SECTORS or name in {"SPX", "NDX", "RTY"}:
        basis = "price_index"
    if (convention.basis != basis or not isinstance(convention.pricing_source, str)
            or not convention.pricing_source.strip() or not ticker
            or convention.close_type != CLOSE_TYPES[ASSETS[name].market]
            or (convention.time_et and convention.time_et != MARKET_RULES[ASSETS[name].market][1])
            or not isinstance(convention.finalization_minutes, int)
            or convention.finalization_minutes < 0):
        return None
    return convention


def bp(latest, prior):
    return (latest-prior)*100


def daily_change(latest: float, prior: float, unit: str) -> float:
    if unit == "%":
        if prior <= 0:
            raise ValueError("Nonpositive return denominator")
        return (latest/prior-1)*100
    if unit in {"bp", "pt"}:
        return latest-prior
    raise ValueError("Unknown daily change unit")
# ----- Plotly design system -------------------------------------------------
def direction(v: float | None, text=False) -> str:
    if v is None or pd.isna(v) or v == 0:
        return COLORS["neutral"]
    return COLORS[("positive" if v > 0 else "negative")]


def signed(value: float, digits=1) -> str:
    shown = round(float(value), digits)
    if not shown:
        return f"{0:.{digits}f}"
    return f"{shown:+.{digits}f}".replace("-", "−")


def note(fig, x, y, text, dx=0, dy=0, size=11, color=GREY, anchor="left", **kwargs):
    fig.add_annotation(x=x, y=y, xref="paper", yref="paper", text=text,
                       xanchor=anchor, yanchor="middle", xshift=dx, yshift=dy,
                       showarrow=False, borderpad=0, font=dict(size=size, color=color), **kwargs)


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


# ----- Rendering ------------------------------------------------------------
def export_config(fig: go.Figure, scale: float = PNG_SCALE) -> dict:
    return dict(displayModeBar=True, displaylogo=False, responsive=False,
                modeBarButtonsToRemove=["select2d", "lasso2d", "autoScale2d", "resetScale2d"],
                toImageButtonOptions=dict(format="png", filename=fig.layout.meta["filename"],
                                          width=fig.layout.width, height=fig.layout.height, scale=scale))



BQUANT_CHECKS = """
Inside BQuant only. Keep all outputs local.
import bql
bq = bql.Service()
print(validate_tickers(bq, verbose=True))
print(fetch_daily_data(bq, ["SPX Index","USGG10YR Index"], include_today=True).tail())
print(current_alias_ids(bq, "10Y", BENCHMARK_ALIASES["10Y"], datetime.now(UTC)))
help(bq.data.yield_)

Compare returned DATE and currency against Bloomberg. Check the NY close,
0d before and after publication, revisions, holidays and early closes.
Confirm USGG quotation units before setting USGG_YIELD_UNIT. Verify XBTUSD identity,
daily cutoff and weekend coverage, sector price indices, spot gold and CL1 rolls.
Reconcile CREDIT_UNITS with the IG spread and HY price series and check rolls.
For individual marks confirm historical mapping intervals, WI coverage,
YTM Mid syntax, settlement, BVN3 15:00, BVN4 16:00 and provisional BGN 17:00.
probe = check_bvn3("2026-12-11", bq=bq)
print(probe["summary"])  # No levels or identifiers. Raw frames and errors stay local.
Verify fixed CUSIP round trip, result column, dates, no carry, timestamp,
USD, Mid YTM, settlement and unit before updating CONFIRMED_YTM.
Use manual_cusips for exact dated identifiers unless historical alias semantics
are separately established at 15:00 across multiple known transitions.
A successful alias query or today's identity alone is insufficient.
"""


def yield_percent(value, unit):
    if unit not in ("percent", "decimal") or not math.isfinite(value):
        raise ValueError("Unknown yield unit or nonfinite value")
    result = float(value)*(100 if unit == "decimal" else 1)
    if not math.isfinite(result):
        raise ValueError("Yield overflow")
    return result


def validate(row, at, cutoff, source, basis, currency, security=None, *, historical=False):
    """Check a normalized observation against one exact requested instant."""
    if not at:
        return "MISSING"
    if at > cutoff:
        return "PENDING"
    if not row:
        return "MISSING"
    try:
        t = aware(row["observation_timestamp"])
        pub = row.get("available_timestamp")
        if pd.isna(pub):
            if not historical:
                return "UNVERIFIED"
            pub = None
        else:
            pub = aware(pub)
        if t > cutoff or (pub and pub > cutoff):
            return "PENDING"
        if t < at:
            return "STALE"
        if t != at or (pub and pub < t) or row["observation_date"] != at.astimezone(TZ_NY).date().isoformat():
            return "INVALID"
        if security and (row["cusip"] != security or row["security_id"] != security):
            return "INVALID"
        if not source or row["pricing_source"] != source or row["quotation_type"] != basis:
            return "UNVERIFIED"
        if row["currency"] != currency:
            return "INVALID"
        if row["value"] is None or pd.isna(row["value"]):
            return "MISSING"
        if not math.isfinite(row["value"]):
            return "INVALID"
        if security:
            yield_percent(row["value"], row["unit"])
        return "VALID"
    except (ValueError, KeyError, TypeError, OverflowError):
        return "INVALID"


def treasury_observation(bq, s, at, cutoff, mode, bond, convention, validation_mode=None, reader=None):
    """Local adapter returns one dict per actual observation, never an as-of fill."""
    source = SOURCES.get(convention)
    ident = bond.cusip if bond else None
    info = dict(instrument=bond.tenor if bond else None, security_id=ident, cusip=ident,
                observation_date=s.day.isoformat(), requested_cutoff=clock(s.day, convention).isoformat(),
                effective_cutoff=at.isoformat() if at else None, pricing_source=source,
                value=None, validation_status="UNVERIFIED")
    if not at or not s.close:
        info["validation_status"] = "MISSING"
        return info
    if at > cutoff:
        info["validation_status"] = "PENDING"
        return info
    if not bond:
        return info
    try:
        if mode == "mock":
            known = next((x for x in mock_benchmarks(bond.tenor, s.day+91*DAY)
                          if x.cusip == ident), None)
            if not known or at < known.benchmark_effective_from - MOCK_WI_HISTORY_DAYS*DAY:
                info["validation_status"] = "MISSING"
                return info
            i = TENORS.index(bond.tenor)
            gen = rng(s.day, int(et(at).replace(":", "")))
            level = [3.61, 3.65, 3.76, 3.85, 4.04, 4.42, 4.55][i]
            value = level + gen.normal(0, .016) + gen.normal(0, .032, 7)[i]
            value -= (int(ident[3:8]) % 2)*(.014 + gen.normal(0, .003))
            row = dict(info, value=round(value, 5), observation_timestamp=at.isoformat(),
                       available_timestamp=(at+timedelta(seconds=MOCK_PUBLICATION_SECONDS)).isoformat(),
                       quotation_type="mid YTM", unit="percent", currency="USD")
        else:
            if not (reader and (et(at), source) in CONFIRMED_YTM) and (
                    not SECURITY_SNAPSHOT_ADAPTER or (et(at), source) not in VERIFIED_SOURCES):
                return info
            rows = list((reader or SECURITY_SNAPSHOT_ADAPTER)(bq, ident, at, cutoff, source))
            if len(rows) != 1:
                info["validation_status"] = "INVALID" if rows else "MISSING"
                return info
            row = rows[0]
            if validation_mode == "point_in_time" and row.get("vintage_verified") is not True:
                return info
        status = validate(row, at, cutoff, source, "mid YTM", "USD", ident,
                          historical=validation_mode == "historical")
        info["validation_status"] = status
        if status == "VALID":
            info.update(observation_timestamp=aware(row["observation_timestamp"]).isoformat(),
                        available_timestamp=(aware(row["available_timestamp"]).isoformat()
                                             if pd.notna(row.get("available_timestamp")) else None),
                        vintage_status=("Synthetic" if mode=="mock" else HISTORICAL_LABEL
                                        if validation_mode=="historical" else "Verified"),
                        value=yield_percent(row["value"], row["unit"]), unit="percent",
                        quotation_type="mid YTM", currency="USD")
    except Exception as exc:
        if mode == "mock":
            raise
        info.update(validation_status="INVALID", error=type(exc).__name__)
    return info


def treasury(day, cutoff, mode, bq, calendars, convention, overrides, validation_mode="point_in_time", verbose=False):
    sessions = [session("treasury", day, mode, calendars),
                previous("treasury", day, mode, calendars)]
    times = [target(s, convention, EARLY_CLOSE_POLICY) for s in sessions]
    loader = reader = None
    if mode == "bloomberg" and validation_mode == "historical":
        loader, reader = _security_inputs(bq,sessions,times,cutoff,convention,calendars["_errors"],verbose)
    cache, rows, comparisons = {}, [], {}
    identities = {}
    for tenor in TENORS:
        def identity(s, at):
            if not at or at > cutoff:
                return None
            try:
                return resolve_historical_benchmark(tenor, s.day, at, mode=mode, as_of=cutoff,
                                                    cache=cache, bq=bq, overrides=overrides, adapter=loader)
            except Exception as exc:
                if mode == "mock":
                    raise
                calendars["_errors"][tenor] = type(exc).__name__
                return None
        new, old = [identity(s, t) for s, t in zip(sessions, times)]
        for bond in (new, old):
            if bond and identities.setdefault(bond.cusip, tenor) != tenor:
                raise ValueError("CUSIP assigned to multiple tenors")
        roll = bool(new and old and new.cusip != old.cusip)
        pair = []
        for role, bond in ([("Old", old), ("New", new)] if roll else [("", new)]):
            current, prior = [treasury_observation(bq, s, t, cutoff, mode, bond, convention, validation_mode, reader)
                              for s, t in zip(sessions, times)]
            delta = None
            if current["value"] is not None and prior["value"] is not None:
                if current["cusip"] == prior["cusip"] and current["pricing_source"] == prior["pricing_source"]:
                    delta = bp(current["value"], prior["value"])
            for observation in (current, prior):
                observation["instrument"] = tenor
            item = dict(tenor=tenor, role=role, current=current, prior=prior, change=delta,
                        generic=VERIFIED_DATED_ALIASES.get((tenor,convention)), roll=roll)
            rows.append(item)
            pair.append(item)
        comparisons[tenor] = benchmark_comparison(old, new, pair[0]["prior"]["value"] if old else None,
            pair[-1]["prior"]["value"], pair[-1]["current"]["value"], times[1], times[0])
    return rows, comparisons, sessions, times


def _basis(name):
    if name in TENORS:
        return "generic_yield"
    if ASSETS[name].market == "equity":
        return "price_index"
    return {"CDX IG": "spread_bp", "CDX HY": "price_points"}.get(name, "level")


def _mapping(mode):
    return {**({n: a.ticker or n for n, a in ASSETS.items()} if mode == "mock"
               else BLOOMBERG_TICKERS), **TREASURY_TICKERS}


def _validation(name, day, rec, s, data, mode, validation_mode, cutoff, rule):
    """Validate one actual dated row. Never infer publication from a lag."""
    if s is None:
        return "UNVERIFIED"
    if s.close is None:
        return "CLOSED"
    if s.close > cutoff:
        return "PENDING"
    if mode == "bloomberg":
        if not data["ticker"] or not rule or rule.ticker != data["ticker"] or not rule.pricing_source.strip():
            return "UNVERIFIED"
        if day >= datetime.now(TZ_NY).date():
            return "UNVERIFIED"
        if s.early and not rule.early_verified:
            return "UNVERIFIED"
        if name in TENORS and (not rule.time_et or rule.basis not in ("decimal", "percent") or not rule.close_type):
            return "UNVERIFIED"
    if rec is None:
        return "MISSING"
    if len(rec) != 1:
        return "INVALID"
    row = rec[0]
    v = row["px_last"]
    if pd.isna(v):
        return "MISSING"
    if not math.isfinite(v):
        return "INVALID"
    if row["CURRENCY"] != ("USD" if mode == "mock" else rule.currency):
        return "INVALID"
    for k in ("pricing_source", "quotation_type", "close_type"):
        if row.get(k, data[k]) != data[k]:
            return "UNVERIFIED"
    contract = row.get("contract", row.get("contract_id"))
    if mode == "bloomberg" and name in ("WTI", "CDX IG", "CDX HY"):
        if pd.isna(contract) or not str(contract).strip() or contract == data["ticker"]:
            return "UNVERIFIED"
    if pd.notna(contract):
        data["contract_id"] = str(contract)
        data["security_id"] = str(contract)
    stamp, pub = row.get("observation_timestamp"), row.get("available_timestamp")
    if mode == "mock":
        stamp = row.get("observation_timestamp", s.close)
        pub = row.get("available_timestamp", s.close+timedelta(minutes=s.lag_minutes))
    elif validation_mode == "point_in_time":
        if not rule.vintage_verified or pd.isna(stamp) or pd.isna(pub):
            return "UNVERIFIED"
    if pd.notna(stamp):
        stamp = aware(stamp)
        if stamp < s.close:
            return "STALE"
        if stamp != s.close:
            return "INVALID"
        data["observation_timestamp"] = stamp
    if pd.notna(pub):
        pub = aware(pub)
        if pub > cutoff:
            return "PENDING"
        if pub < s.close:
            return "INVALID"
        data["available_timestamp"] = pub
    if name in TENORS:
        scale = "percent" if mode == "mock" else rule.basis
        if row.get("unit", scale) != scale:
            return "UNVERIFIED"
        v = yield_percent(v, scale)
    elif name == "CDX IG":
        # An adapter may explicitly describe a raw spread in decimal or percent.
        factors = {"bp": 1., "decimal": 10000., "percent": 100.}
        unit = row.get("unit", "bp")
        if unit not in factors:
            return "UNVERIFIED"
        v *= factors[unit]
    elif row.get("unit", data["unit"]) != data["unit"]:
        return "UNVERIFIED"
    data["value"] = float(v)
    return "VALID"


def normalize_history(raw, start, end, names, mode, validation_mode, cutoff, calendars):
    """Return a dense calendar grid. Explicit gaps prevent accidental stale matches."""
    if validation_mode not in ("historical", "point_in_time"):
        raise ValueError("Unknown validation mode")
    records, output, schedule = {}, [], {}
    mapping = _mapping(mode)
    if not raw.empty:
        if raw.index.name != "ID" or not {"DATE","CURRENCY","px_last"} <= set(raw):
            raise ValueError("Expected ID-indexed DATE, CURRENCY and px_last")
        for row in raw.reset_index().to_dict("records"):
            stamp = pd.Timestamp(row["DATE"])
            if pd.isna(stamp) or stamp.tzinfo or stamp != stamp.normalize():
                continue
            records.setdefault((row["ID"], stamp.date()), []).append(row)
    vintage = ("Synthetic" if mode == "mock" else HISTORICAL_LABEL
               if validation_mode == "historical" else "Point-in-time required")
    for name in names:
        generic = name in TENORS
        market = "treasury" if generic else ASSETS[name].market
        ticker = mapping[name]
        rule = None
        if mode == "bloomberg":
            rule = VERIFIED_GENERIC.get(name) if generic else daily_approval(name, ticker)
        for day in pd.date_range(start, end).date:
            key = market, day
            if key not in schedule:
                try:
                    schedule[key] = session(market, day, mode, calendars)
                except (ValueError, KeyError, TypeError):
                    schedule[key] = None
            s = schedule[key]
            if s and s.close and rule and rule.time_et and not s.early:
                try:
                    s = replace(s,close=clock(day,rule.time_et))
                except ValueError:
                    s = None
            row = dict(observation_date=day, asset_class=market, instrument=name, ticker=ticker,
                       security_id=ticker, cusip=None, contract_id=None, value=None,
                       unit="percent" if generic else {"CDX IG":"bp","CDX HY":"price_points"}.get(name,"level"),
                       change_unit="bp" if generic else ASSETS[name].unit,
                       currency="USD" if mode == "mock" else rule.currency if rule else None,
                       pricing_source="Synthetic" if mode == "mock" else rule.pricing_source if rule else None,
                       quotation_type=_basis(name), close_type=rule.close_type if rule else
                       ("generic daily" if generic else CLOSE_TYPES[market]),
                       observation_timestamp=None, available_timestamp=None,
                       requested_cutoff=s.close if s else None, vintage_status=vintage,
                       calendar_status="UNVERIFIED" if not s else "CLOSED" if not s.close else
                       "EARLY" if s.early else "OPEN", validation_mode=validation_mode)
            try:
                status = _validation(name, day, records.get((ticker, day)), s, row, mode,
                                     validation_mode, cutoff, rule)
            except (KeyError, TypeError, ValueError, OverflowError):
                status = "INVALID"
            row["validation_status"] = status
            if status == "VALID" and mode == "bloomberg" and validation_mode == "point_in_time":
                row["vintage_status"] = "Verified"
            output.append(row)
    return pd.DataFrame(output)


def load_market_history(start_date=None, end_date=None, provider="mock", validation_mode="historical",
                        *, instruments=None, bq=None, as_of=None, raw=None, calendars=None):
    """Load once, reuse the returned frame across analyses. No disk caching."""
    if provider not in ("mock","bloomberg"):
        raise ValueError("Unknown provider")
    cutoff = datetime.now(UTC)
    if as_of is not None:
        cutoff = min(aware(as_of), cutoff)
    end = date.fromisoformat(str(end_date)) if end_date else cutoff.astimezone(TZ_NY).date()-DAY
    start = date.fromisoformat(str(start_date)) if start_date else end-365*DAY
    names = list(dict.fromkeys(instruments if instruments is not None else [*ASSETS,*TENORS]))
    if start > end or not names or set(names)-set(_mapping(provider)):
        raise ValueError("Invalid history dates or universe")
    issues = {}
    if provider == "bloomberg":
        if calendars is None:
            bq, calendars = bloomberg_context(end, bq, start=start)
        if raw is None:
            if bq is None:
                raise ValueError("BQL service required")
            mapping = {n:_mapping(provider)[n] for n in names}
            if HISTORY_READER:
                raw = HISTORY_READER(bq, mapping, start, end, cutoff)
            else:
                raw, issues = daily_batches(bq, mapping, start, min(end, cutoff.astimezone(TZ_NY).date()))
    elif raw is None:
        raw = synthetic_daily(start, end)
        rows = []
        for d in pd.date_range(start,end).date:
            shocks = rng(d, 42).normal(size=9)
            for i,t in enumerate(TENORS):
                value = 3.6+i*.13+.045*shocks[0]+.012*(i-3)*shocks[1]+.01*shocks[i+2]
                rows.append((TREASURY_TICKERS[t],pd.Timestamp(d),"USD",value))
        raw = pd.concat([raw,pd.DataFrame(rows,columns=["ID","DATE","CURRENCY","px_last"]).set_index("ID")])
    result = normalize_history(raw,start,end,names,provider,validation_mode,cutoff,calendars)
    result.attrs.update(requests=issues, methodology="Generic benchmarks may include replacement effects",
                        calendar_issues=(calendars or {}).get("_errors", {}))
    return result


def asset_results(raw, day, cutoff, mode, calendars, validation_mode="point_in_time",
                  *, pairs=None, yield_unit=None, generic=True):
    if pairs is not None:
        return _daily_results(raw, pairs, cutoff, yield_unit, generic)
    pairs = {}
    for market in CLOSE_TYPES:
        try:
            pairs[market] = previous(market, day, mode, calendars).day
        except (ValueError, KeyError):
            pass
    frame = normalize_history(raw,min(pairs.values(), default=day),day,ASSETS,
                              mode,validation_mode,cutoff,calendars)
    lookup = {(r["instrument"],r["observation_date"]):r for r in frame.to_dict("records")}
    values = {}
    for name, spec in ASSETS.items():
        current = lookup[name,day]
        prev = lookup.get((name,pairs.get(spec.market)))
        entry = values[name] = dict(instrument=name, ticker=current["ticker"], unit=spec.unit,
            last=None, change=None, observations=[], closed=current["calendar_status"]=="CLOSED",
            validation_status=current["validation_status"], calendar_status=current["calendar_status"])
        for record in (current,prev):
            status = record["validation_status"] if record else "UNVERIFIED"
            entry["validation_status"] = status
            if status != "VALID":
                break
            if record is current:
                entry["last"] = record["value"]
            entry["observations"].append({k:None if pd.isna(v) else v.isoformat()
                                          if isinstance(v,date) else v for k,v in record.items()})
        if len(entry["observations"]) == 2:
            if current["security_id"] != prev["security_id"]:
                entry.update(validation_status="INVALID", reason="Contract or series changed")
            elif spec.unit=="%" and prev["value"] <= 0:
                entry["validation_status"]="INVALID"
            else:
                entry["change"] = daily_change(current["value"],prev["value"],spec.unit)
    return values



def style(fig, index, day, mode, width, title, detail):
    l, r, t, b = MARGINS[index]
    fig.update_layout(template="none", width=width, height=HEIGHTS[index], showlegend=False,
                      margin=dict(l=l, r=r, t=t, b=b, autoexpand=False),
                      paper_bgcolor=WHITE, plot_bgcolor=WHITE,
                      font=dict(family=FONT, size=FONT_SIZE, color=NAVY))
    note(fig, 0, 1, "<b>"+title+"</b>", 15-l, t-20, 17, NAVY)
    note(fig, 1, 1, date_text(day)+detail, r-34, t-20, 12, GREY, "right")
    note(fig, 0, 0, "Illustrative data" if mode == "mock" else "Bloomberg",
         15-l, 13-b, 11)
    fig.update_xaxes(fixedrange=True, showgrid=False, zeroline=False)
    fig.update_yaxes(fixedrange=True, gridcolor=GRID, zeroline=False)


def curve_figure(data, day, mode, width, convention, *, native=False):
    rows, benchmarks, sessions, times = data
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fixed_ct = mode == "current_ct"
    daily = mode == "bloomberg_daily" or fixed_ct
    source = SOURCES[convention] if fixed_ct or not daily else None
    detail = "   ·   Bloomberg Generic Benchmark — Daily" if daily else "   ·   "+convention+" ET   ·   "+source
    if fixed_ct:
        detail = f"   ·   {source} Mid YTM   ·   Current CT"
    if not daily and times[0] and et(times[0]) != convention:
        detail = "   ·   "+et(times[0])+" ET early   ·   "+convention+" "+source+" requested"
    if source == "BGN" and (convention, source) not in VERIFIED_SOURCES:
        detail += " (provisional)"
    style(fig, 0, day, mode, width, "US Treasury Yield Curve", detail)
    labels = [r["tenor"]+("<br>"+r["role"] if r["role"] else "") for r in rows]
    xs = list(range(len(rows)))
    lines = np.array([[r[k]["value"] for r in rows] for k in ("current", "prior")], dtype=float)
    moves = [r["change"] for r in rows]
    finite = lines[np.isfinite(lines)]
    low, high = (finite.min(), finite.max()) if finite.size else (0, 1)
    mid, half = (low+high)/2, max(.0004 if native else .04, (high-low)*.69)
    cap = max([.0005 if native else .5]+[abs(x)*1.36 for x in moves if x is not None])
    fig.update_xaxes(domain=[0, 1], range=[-.5, len(rows)-.5], tickvals=xs, ticktext=labels,
                     tickangle=0, tickfont=dict(size=11))
    fig.update_yaxes(range=[mid-half, mid+half], tickformat=".4f" if native else ".2f", ticksuffix="" if native else "%",
                     nticks=6, showgrid=True, secondary_y=False)
    fig.update_yaxes(range=[-cap, cap], ticksuffix="" if native else " bp", nticks=6, showgrid=False,
                     overlaying="y", side="right", secondary_y=True)
    fig.add_shape(type="line", xref="paper", yref="y2", x0=0, x1=1, y0=0, y1=0,
                  line=dict(color=GREY, dash="dash", width=1), layer="below")
    fig.add_trace(go.Bar(x=xs, y=moves, width=.48, opacity=BAR_OPACITY, zorder=0,
                         marker_color=[direction(v) for v in moves], name="Change" if native else "Change (bp)",
                         showlegend=False, hoverinfo="skip"), secondary_y=True)
    for i in (1, 0):
        s = sessions[i]
        label = s.day.strftime("%d %b")
        if not daily:
            label += "  "+(et(times[i])+" ET" if times[i] else "closed")
        if s.early:
            label += " (early)"
        fig.add_trace(go.Scatter(x=xs, y=lines[i], mode="lines" if i else "lines+markers",
                                 name=label, legendrank=i, marker_size=6, zorder=2-i,
                                 line=dict(color=COLORS["previous" if i else "current"],
                                           width=1.6 if i else 2, dash="dash" if i else "solid"),
                                 connectgaps=False, hoverinfo="skip"), secondary_y=False)
    fig.update_layout(showlegend=True, legend=dict(x=0, y=1.02, orientation="h", yanchor="bottom",
                                                  font_size=11), meta=dict(rows=rows, benchmarks=benchmarks))
    note(fig, 1, 1, "Level / change · Native units" if native else "Yield (%)    /    Change (bp)", dy=17, anchor="right")
    height = HEIGHTS[0]-sum(MARGINS[0][2:])
    pixels = (1+(lines-mid)/half)*height/2
    for i, v in enumerate(moves):
        if np.isfinite(lines[0, i]):
            bar = (1+(v or 0)/cap)*height/2
            dy, db = curve_label_shifts(pixels, i, bar, height, (width-106)/len(rows))
            fig.add_annotation(x=i, y=lines[0, i], yshift=dy, text=f"<b>{lines[0,i]:.5g}</b>" if native else f"<b>{lines[0,i]:.3f}%</b>",
                               bgcolor="rgba(255,255,255,.91)", borderpad=0, showarrow=False,
                               font=dict(size=11, color=NAVY))
        else:
            db = 12
        fig.add_annotation(x=i, y=v or 0, yref="y2", text=(f"{v:+.3g}" if native else signed(v)+"bp") if v is not None else "N/A",
                           yshift=db, showarrow=False, bgcolor="rgba(255,255,255,.93)", borderpad=0,
                           font=dict(size=11, color=direction(v)))
    if daily:
        message = ("Current CT bonds held fixed · Historical membership unverified" if fixed_ct
                   else "Generic benchmarks · Changes may include rolls")
        if not sessions[0].close:
            message = "Treasury market closed"
        elif any(v is None for v in moves):
            message += " · Incomplete data"
        note(fig,1,0,message,32,-39,11,GREY,"right")
        return fig
    rolls = [t for t, rec in benchmarks.items() if rec["roll_status"] == "roll"]
    notes = []
    if rolls:
        notes.append("Benchmark roll · "+", ".join(rolls)+" · same-CUSIP changes")
    if not sessions[0].close:
        notes.append("Treasury market closed")
    elif any(v is None for v in moves):
        states = {r[k]["validation_status"] for r in rows for k in ("current", "prior")}
        notes.append("N/A · "+", ".join(sorted(states-{"VALID"})).lower())
    if sessions[0].close and any(x["roll_status"] == "unknown" for x in benchmarks.values()):
        notes.append("Roll status unknown")
    if any(rec["current"] and rec["current"]["resolution_status"] == "manual" for rec in benchmarks.values()):
        notes.append("Manual ID")
    note(fig, 1, 0, "    /    ".join(notes), 32, -39, 10, ROLL_COLOR if rolls else GREY, "right")
    return fig


def cross_figure(values, day, mode, width):
    fig = go.Figure()
    style(fig, 1, day, mode, width, "Cross Asset", "")
    note(fig, .51, 1, "<b>S&P 500 Sectors</b>", dy=48, size=17, color=NAVY)
    for x, label in [(0, "Asset"), (.279, "Last"), (.452, "Change")]:
        note(fig, x, 1, "<b>"+label+"</b>", dy=15, anchor="right" if x else "left")
    for i, (key, spec) in enumerate(CROSS.items()):
        row = values[key]
        last, v = row.get("last"), row["change"]
        y = 1-(i+.5)/12
        note(fig, 0, y, key, size=12, color=NAVY)
        digits = max(2, spec.precision)
        note(fig, .279, y, f"{last:,.{digits}f}" if last is not None else "N/A",
             size=12, color=NAVY if last is not None else direction(None), anchor="right")
        change = signed(v, 1 if spec.unit == "bp" else 2)+spec.unit if v is not None else "N/A"
        note(fig, .452, y, change, size=12, color=direction(v), anchor="right")
    sectors = sorted(SECTORS, key=lambda k: values[k]["change"] if values[k]["change"] is not None
                     else -math.inf, reverse=True)
    spx = values["SPX"]["change"]
    note(fig, .51, 1, "S&P 500", dy=18)
    note(fig, .51, 1, signed(spx, 2)+"%" if spx is not None else "N/A",
         dx=54, dy=18, color=direction(spx))
    if spx is not None:
        note(fig, .51, 1, "· dashed reference", dx=111, dy=18)
    fig.update_layout(meta=dict(assets=values, sector_order=sectors, spx_return=spx),
                      barmode="overlay", yaxis=dict(range=[0, 1], visible=False, fixedrange=True))
    fig.add_shape(type="line", xref="paper", x0=.484, x1=.484, y0=0, y1=1,
                  line=dict(color=GRID, width=1))
    changes = [values[k]["change"] for k in sectors]
    cap = max([1, abs(spx or 0)]+[abs(v) for v in changes if v is not None])*1.09
    fig.update_xaxes(domain=[.665, .91], range=[-cap, cap], visible=False)
    ys = [1-(i+.5)/11 for i in range(11)]
    for k, v, y in zip(sectors, changes, ys):
        note(fig, .51, y, SHORT_NAMES[k], size=12, color=NAVY)
        note(fig, 1, y, signed(v, 2)+"%" if v is not None else "N/A",
             size=12, anchor="right", color=direction(v))
    fig.add_trace(go.Bar(x=changes, y=ys, orientation="h", width=.043, opacity=BAR_OPACITY, name="Sectors",
                         marker_color=[direction(v) for v in changes], hoverinfo="skip"))
    fig.add_shape(type="line", xref="x", x0=0, x1=0, y0=0, y1=1,
                  line=dict(color=COLORS["neutral"], width=1))
    if spx is not None:
        fig.add_shape(type="line", xref="x", x0=spx, x1=spx, y0=0, y1=1,
                      line=dict(color=GREY, width=1.3, dash="dash"))
    for i in (0, 3, 5, 8, 10):
        fig.add_shape(type="line", xref="paper", x0=0, x1=.465, y0=1-i/12, y1=1-i/12,
                      line=dict(color=GRID, width=1))
    missing = sum(v["change"] is None for v in values.values())
    detail = "Instrument closes   /   IG spread · HY price"
    if missing:
        detail = f"{missing} N/A · closed, pending or unverified   /   IG spread · HY price"
    note(fig, 1, 0, detail, dy=-23, size=11, anchor="right")
    return fig


def _sessions(now, report_date, calendars):
    """Schedule by New York clocks, never infer holidays from missing observations."""
    provisional = {"crypto"}  # XBTUSD daily cutoff is not attested

    def trading(market, d):
        try:
            return session(market, d, "bloomberg", calendars)
        except (ValueError, KeyError):
            provisional.add(market)
            closed, early = indicative_holidays(d.year, market)
            hours = MARKET_RULES[market][1]
            # Do not apply the equity early-close clock to other instruments.
            if market not in {"treasury","equity"}:
                early = {}
            if market in {"oil","metal"}:
                # Futures and spot markets may trade on US equity holidays.
                closed = {date(d.year,1,1),observed(date(d.year,12,25))}
            opened = d.weekday()<5 and d not in closed
            return Session(d, clock(d,early.get(d,hours)) if opened else None,opened and d in early)

    def prior(market, d):
        for n in range(1,32):
            s = trading(market,d-n*DAY)
            if s.close:
                return s
        raise ValueError("No preceding session for "+market)

    today = now.astimezone(TZ_NY).date()
    if report_date is None:
        for n in range(32):
            day = today-n*DAY
            anchors = [trading(m,day) for m in ("treasury","equity")]
            ends = [s.close+timedelta(minutes=s.lag_minutes) for s in anchors if s.close]
            if ends and max(ends)<=now:
                break
        else:
            raise RuntimeError("Check US trading calendars. No completed session found.")
    else:
        day = date.fromisoformat(str(report_date))
        if day>today:
            raise ValueError("Report date is after the New York observation date")
    return day, {m:(trading(m,day),prior(m,day)) for m in MARKET_RULES}, sorted(provisional)


def _daily_results(raw, pairs, now, yield_unit, generic):
    issues = dict(raw.attrs.get("requests",{}))
    quotes = {}
    if not raw.empty:
        for ticker, stamp, ccy, last in raw[["DATE","CURRENCY","px_last"]].itertuples(name=None):
            quotes.setdefault((ticker,stamp.date()),[]).append((ccy,last))

    def read(name, ticker, s):
        matches = quotes.get((ticker,s.day),[])
        value = currency = None
        if not s.close:
            status = "CLOSED"
        elif s.close+timedelta(minutes=s.lag_minutes)>now:
            status = "PENDING"
        elif not matches:
            status = issues.get(name,"MISSING")
        elif len(matches)!=1:
            status = "DUPLICATE"
        else:
            currency, price = matches[0]
            currency = None if pd.isna(currency) else str(currency)
            rule = VERIFIED_DAILY.get(name)
            if pd.isna(price) or not np.isfinite(price):
                status = "MISSING"
            elif rule and rule.ticker==ticker and rule.currency!=currency:
                status = "Currency mismatch"
            else:
                status = "DAILY_ONLY"
                value = float(price)
                if name in TENORS and yield_unit:
                    value = yield_percent(value,yield_unit)
                if name=="CDX IG":
                    value *= {"decimal":10000,"percent":100}.get(CREDIT_UNITS.get(name),1)
        return dict(instrument=name,ticker=ticker,observation_date=s.day.isoformat(),
                    currency=currency,value=value,validation_status=status,
                    observation_timestamp=None,available_timestamp=None,pricing_source=None)

    rows, values = [], {}
    universe = dict(BLOOMBERG_TICKERS)
    if generic:
        universe.update(TREASURY_TICKERS)
    for name,ticker in universe.items():
        treasury_name = name in TENORS
        market = "treasury" if treasury_name else ASSETS[name].market
        a,b = [read(name,ticker,s) for s in pairs[market]]
        x,y = a["value"],b["value"]
        change, reason = None,""
        if x is None or y is None:
            reason = (a if x is None else b)["validation_status"]
        elif a["currency"] != b["currency"]:
            reason = "Currency changed"
        elif treasury_name:
            change = bp(x,y) if yield_unit else x-y
        elif name=="CDX IG" and CREDIT_UNITS.get(name) not in {"bp","decimal","percent"}:
            reason = "Verify IG spread units"
        elif name=="CDX HY" and CREDIT_UNITS.get(name)!="price_points":
            reason = "Verify HY price convention"
        elif ASSETS[name].unit=="%" and y<=0:
            reason = "Invalid return denominator"
        else:
            change = daily_change(x,y,ASSETS[name].unit)
        if reason:
            issues[name] = reason
        if treasury_name:
            rows.append(dict(tenor=name,role="",roll=None,current=a,prior=b,change=change,generic=ticker))
        else:
            values[name] = dict(last=x,change=change,observations=[a,b],ticker=ticker,
                unit=ASSETS[name].unit, quotation_type=_basis(name),
                validation_status=reason or "DAILY_ONLY", intended_close=CLOSE_TYPES[market],
                methodology="Generic series, may include rolls" if name in ("WTI","CDX IG","CDX HY")
                            else "Daily PX_LAST")
    return rows, values, issues


def _current_ct_curve(bq, sessions, now, width, unit, issues, verbose, convention="15:00"):
    """Compare the selected source for today's CT constituents, with no claim of dated membership."""
    day, start = (s.day for s in sessions)
    source = SOURCES[convention]
    field = _ytm_field(source, start, day)
    ids, rows, summary = {}, [], {}
    def status(s):
        if not s.close:
            return "CLOSED"
        requested = clock(s.day,convention)
        if requested > s.close:
            return "AFTER_EARLY_CLOSE"
        if requested > now:
            return "PENDING"
        return "MISSING"
    states = [status(s) for s in sessions]
    eligible = [state=="MISSING" for state in states]

    def fail(tenor, stage, exc):
        issues[tenor] = stage+" "+type(exc).__name__
        if verbose:
            print(tenor, stage, str(exc))

    if eligible[0]:
        for tenor, alias in CT_CANDIDATES.items():
            try:
                f = bq.execute(f"get(id_cusip) for([{bql_ids([alias])}])")[0].df()
                if len(f)!=1 or str(f.index[0]).upper()!=alias.upper():
                    raise ValueError("Check current CT alias")
                ids[tenor] = checked_cusip(f.id_cusip.iloc[0])
            except Exception as exc:
                fail(tenor,"Alias",exc)
    for tenor in TENORS:
        code = ids.get(tenor)
        pair = [dict(instrument=tenor,alias=CT_CANDIDATES[tenor],cusip=code,security_id=code,
                     pricing_source=source,quotation_type="mid YTM",observation_date=s.day.isoformat(),
                     observation_timestamp=None,available_timestamp=None,unit="percent" if unit else "native",
                     value=None,validation_status=state)
                for s,state in zip(sessions,states)]
        if code and list(ids.values()).count(code)>1:
            issues[tenor] = "Duplicate CT identity"
        elif code:
            try:
                ticker = _fixed_ticker(bq,code)
                _, frame = _ytm_history(bq,ticker,field)
                data = _dated_values(frame,ticker,"yield",start,day)
                for obs,s,ok in zip(pair,sessions,eligible):
                    part = data[data.day==s.day]
                    if not ok or part.empty:
                        continue
                    if len(part)!=1 or ("CURRENCY" in part and str(part.CURRENCY.iloc[0])!="USD"):
                        obs["validation_status"]="INVALID"
                        continue
                    value = part["yield"].iloc[0]
                    if pd.isna(value):
                        continue
                    if not math.isfinite(float(value)):
                        obs["validation_status"]="INVALID"
                        continue
                    obs.update(value=yield_percent(float(value),unit) if unit else float(value),
                               validation_status="DATE_MATCHED")
            except Exception as exc:
                fail(tenor,"Fixed "+source,exc)
        current, prior = pair
        a,b = current["value"],prior["value"]
        delta = None
        if a is not None and b is not None:
            delta = bp(a,b) if unit else a-b
        else:
            issues.setdefault(tenor," / ".join(o["validation_status"] for o in pair))
        summary[tenor] = "BOTH_DATES" if delta is not None else issues[tenor]
        rows.append(dict(tenor=tenor,role="",current=current,prior=prior,change=delta,roll=None))
    data = rows,{},sessions,[None,None]
    fig = curve_figure(data,day,"current_ct",width,convention,native=unit is None)
    fig.layout.meta.update(coverage=summary,benchmark="UNKNOWN",ct_as_of=now.isoformat(),
                           pricing_source=source,ct_input_unit=unit or "native",
                           session_status=["OPEN" if ok else state for ok,state in zip(eligible,states)],
                           prior_date=start.isoformat(),source_time_verified=(convention,source) in VERIFIED_SOURCES)
    if not all(eligible):
        reason = {"CLOSED":"Treasury market closed", "PENDING":"Requested close pending",
                  "AFTER_EARLY_CLOSE":"Requested time after early close"}
        idx = eligible.index(False)
        fig.layout.annotations[-1].text = date_text(sessions[idx].day)+" · "+reason[states[idx]]
    elif not any(r["current"]["value"] is not None for r in rows):
        fig.layout.annotations[-1].text = source+" unavailable for current CT bonds on this date"
    return fig


def _individual_curve(day, now, bq, calendars, convention, width, overrides, issues, verbose=False):
    source = SOURCES[convention]
    try:
        data = treasury(day,now,"bloomberg",bq,calendars,convention,
                        manual_mapping(MANUAL_CUSIPS if overrides is None else overrides),"historical",verbose)
        if any(r["current"]["value"] is not None for r in data[0]):
            return curve_figure(data,day,"bloomberg",width,convention)
        if not data[2][0].close:
            problem = "Treasury market closed"
        elif not data[3][0] or et(data[3][0])!=convention:
            problem = "Requested fixing outside session"
        elif data[3][0]>now:
            problem = "Requested fixing pending"
        elif not any(r["current"]["cusip"] for r in data[0]):
            problem = "Dated benchmark CUSIPs required"
        elif (convention,source) not in CONFIRMED_YTM and (convention,source) not in VERIFIED_SOURCES:
            problem = source+" Mid YTM convention not confirmed"
        else:
            problem = source+" fixed-security marks missing or invalid"
        issues.update(calendars["_errors"])
    except Exception as exc:
        problem = "Treasury calendar or reader unavailable · "+type(exc).__name__
    if verbose:
        print("Treasury", problem)
    issues["Treasury"] = problem
    fig = go.Figure()
    style(fig,0,day,"bloomberg",width,"US Treasury Yield Curve",
          f" · {convention} ET · {source} requested")
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    note(fig,.5,.5,"N/A · "+problem,anchor="center",color=GREY,size=13)
    fig.update_layout(meta=dict(rows=[],benchmarks={},status="UNVERIFIED"))
    return fig


def combined_figure(curve, cross):
    """Stack the two independent figures without changing their pixel geometry."""
    width = curve.layout.width
    height = curve.layout.height + cross.layout.height
    if width != cross.layout.width:
        raise ValueError("Use matching figure widths")
    fig = go.Figure(curve)
    fig.update_layout(height=height, margin=dict(l=0,r=0,t=0,b=0,autoexpand=False),
                      barmode="overlay")
    fig.layout.meta = dict(curve=curve.layout.meta, cross=cross.layout.meta,
                           filename="Market_Monitor_"+curve.layout.meta["filename"])
    annotations, shapes = [], []
    for bottom, panel in ((False, curve), (True, cross)):
        layout = panel.layout
        m = layout.margin
        offset = 0 if bottom else cross.layout.height

        def px(x):
            return (m.l + x*(width-m.l-m.r))/width

        def py(y):
            return (offset + m.b + y*(layout.height-m.t-m.b))/height

        if bottom:
            fig.update_layout(xaxis2=dict(layout.xaxis.to_plotly_json(), anchor="y3",
                                          domain=list(map(px,layout.xaxis.domain))),
                              yaxis3=dict(layout.yaxis.to_plotly_json(), anchor="x2",
                                          domain=[py(0),py(1)]))
            for trace in panel.data:
                fig.add_trace(trace)
                fig.data[-1].update(xaxis="x2",yaxis="y3",showlegend=False)
        else:
            fig.layout.xaxis.domain = [px(0),px(1)]
            fig.layout.yaxis.domain = [py(0),py(1)]
            if layout.showlegend:
                fig.layout.legend.update(x=px(layout.legend.x),y=py(layout.legend.y))

        # Paper positions scale with the panel. Pixel offsets stay unchanged.
        for items, add, suffixes in ((layout.annotations,annotations.append,("",)),
                                     (layout.shapes,shapes.append,("0","1"))):
            for item in items:
                obj = item.to_plotly_json()
                for axis, transform, target in (("x",px,"x2"),("y",py,"y3")):
                    if obj.get(axis+"ref") == "paper":
                        for suffix in suffixes:
                            key = axis+suffix
                            obj[key] = transform(obj[key])
                    elif bottom:
                        obj[axis+"ref"] = target
                add(obj)
    fig.layout.annotations = annotations
    fig.layout.shapes = shapes
    return fig


def show_monitor(figures, combined=True):
    """Redisplay the same observations with one or two PNG camera buttons."""
    for fig in (combined_figure(*figures),) if combined else figures:
        fig.show(renderer=RENDERER, config=export_config(fig))


def main(report_date=REPORT_DATE, close_time_et=None, *, mode=MODE, show=True,
         treasury_data_method=None, figure_width=FIGURE_WIDTH, bq=None,
         manual_cusips=None, yield_unit=USGG_YIELD_UNIT, verbose=False, as_of=None,
         combined=True, bvn3_unit=BVN3_UNIT, ct_unit=None, non_trading_day="keep"):
    """Display one export by default and always return two independent figures.

    treasury_data_method="current_ct" uses current CT bonds for both dates.
    15:00 selects BVN3, 16:00 BVN4, 17:00 BGN (provisional). DATE is not a fixing time.
    Set ct_unit after confirming source units. bvn3_unit applies only to BVN3.
    non_trading_day="previous" moves a US joint closure to the last open US
    session. The default "keep" preserves the requested date and shows closure.
    Use combined=False for two camera buttons. close_time_et="15:00" requests
    verified individual BVN3 yields and never falls back to daily USGG.
    """
    if mode=="mock":
        return _test_figures(report_date,close_time_et,show,figure_width,as_of,manual_cusips,combined)
    if mode!="bloomberg" or as_of is not None:
        raise ValueError("Daily BQL reporting requires Bloomberg mode and does not reconstruct vintages.")
    if figure_width<800 or yield_unit not in (None,"percent","decimal"):
        raise ValueError("Check figure width or USGG unit")
    method = treasury_data_method or TREASURY_DATA_METHOD
    if non_trading_day not in ("keep","previous"):
        raise ValueError("Choose keep or previous for non_trading_day")
    if method=="current_ct":
        if ct_unit is None and (close_time_et or CLOSE_TIME_ET)=="15:00":
            ct_unit = bvn3_unit
        if manual_cusips or ct_unit not in (None,"percent","decimal"):
            raise ValueError("current_ct uses current IDs and requires a valid ct_unit")
    elif close_time_et is not None:
        if treasury_data_method=="generic_daily":
            raise ValueError("A timed cutoff requires individual securities.")
        method = "individual"
    convention = CLOSE_TIME_ET if close_time_et is None else close_time_et
    if method not in {"generic_daily","individual","current_ct"} or convention not in SOURCES:
        raise ValueError("Check method and cutoff. Supported times are 15:00, 16:00 and 17:00 ET.")
    generic = method=="generic_daily"
    if generic and manual_cusips:
        raise ValueError("CUSIP overrides require individual pricing")
    now = datetime.now(UTC)
    calendars = {"_errors":{}}
    day,pairs,provisional = _sessions(now,report_date,calendars)
    requested_day = day
    if report_date is not None and non_trading_day=="previous" and not any(
            pairs[m][0].close for m in ("treasury","equity")):
        prior = max(pairs[m][1].day for m in ("treasury","equity"))
        day,pairs,provisional = _sessions(now,prior,calendars)
    # A crypto print alone does not create a US market session.
    closed = not any(pair[0].close for m,pair in pairs.items() if m!="crypto")
    if bq is None and not closed:
        try:
            import bql
            bq = bql.Service()
        except Exception as exc:
            raise RuntimeError("Cannot initialize Bloomberg BQL. Run in signed-in BQuant Desktop.") from exc
    start = min(day-14*DAY, min(s.day for _,s in pairs.values()))
    raw = pd.DataFrame() if closed else bloomberg_daily_data(bq,start,day,now,generic=generic,verbose=verbose)
    rows,values,issues = asset_results(raw,day,now,mode,calendars,pairs=pairs,
                                       yield_unit=yield_unit,generic=generic)
    issues.update(calendars["_errors"])
    if generic:
        sessions = pairs["treasury"]
        data = rows,{},sessions,[s.close for s in sessions]
        curve = curve_figure(data,day,"bloomberg_daily",figure_width,None,native=yield_unit is None)
    elif method=="current_ct":
        curve = _current_ct_curve(bq,pairs["treasury"],now,figure_width,ct_unit,issues,verbose,convention)
    else:
        curve = _individual_curve(day,now,bq,calendars,convention,figure_width,manual_cusips,issues,verbose)
    if not closed and not (any(v["last"] is not None for v in values.values()) or
            any(r["current"]["value"] is not None for r in curve.layout.meta["rows"])):
        reasons = ", ".join(sorted(set(issues.values()))[:5])
        raise RuntimeError(f"No usable Bloomberg observations for {day} ({reasons}). "
                           "Check trading dates, publication, login and entitlements. Retry with verbose=True.")
    cross = cross_figure(values,day,mode,figure_width)
    cross.layout.annotations[1].text = date_text(day)+"   ·   Daily PX_LAST"
    cross.layout.annotations[-1].text = "IG spread · HY price   /   CL1 & CDX rolls possible   /   Cutoffs provisional"
    if closed:
        cross.layout.annotations[-1].text = "Markets closed · No observations"
        cross.layout.annotations[1].text = date_text(day)+"   ·   Closed"
    for fig, label in ((curve,"USGG" if generic else "Current_CT_"+SOURCES[convention] if method=="current_ct" else "Treasury_"+convention.replace(":","")),
                       (cross,"Cross_Asset_Sectors")):
        if day!=requested_day:
            fig.layout.annotations[2].text = "Requested "+date_text(requested_day)+" · Closed"
        if closed:
            fig.layout.meta["status"] = "CLOSED"
            fig.layout.annotations[2].text = "Markets closed"
        fig.layout.meta["requested_date"] = requested_day.isoformat()
        fig.layout.meta["finality"] = "CLOSED" if closed else "UNVERIFIED"
        fig.layout.meta.update(mode=mode,report_date=day.isoformat(),treasury_method=method,
            generated_jst=now.astimezone(TZ_TOKYO).isoformat(),generated_et=now.astimezone(TZ_NY).isoformat(),
            requested_cutoff=None if generic else convention,usgg_input_unit=yield_unit or "native",
            provisional_calendars=provisional,issues=issues,filename=f"{label}_{day:%Y%m%d}")
    if show:
        show_monitor((curve,cross), combined=combined)
    return curve,cross


def run_bql(report_date=None, **kwargs):
    return main(report_date,mode="bloomberg",**kwargs)


def _test_figures(report_date,close_time_et,show,width,as_of,manual,combined):
    """Explicit offline regression fixtures only. Never entered by a BQL error."""
    cutoff = aware(as_of) if as_of else datetime.now(UTC)
    day = date.fromisoformat(str(report_date)) if report_date else completed(cutoff,"mock")
    convention = close_time_et or CLOSE_TIME_ET
    data = treasury(day,cutoff,"mock",None,{},convention,manual_mapping(manual or {}))
    curve = curve_figure(data,day,"mock",width,convention)
    raw = synthetic_daily(min(previous(m,day,"mock").day for m in MARKET_RULES),day)
    cross = cross_figure(asset_results(raw,day,cutoff,"mock",{}),day,"mock",width)
    for i,fig in enumerate((curve,cross)):
        fig.layout.meta.update(mode="mock",report_date=day.isoformat(),filename=f"Test_{day}_{i}")
    if show:
        show_monitor((curve,cross), combined=combined)
    return curve,cross


def run_self_tests():
    """Quick standalone smoke checks. No BQL or external files required."""
    curve, cross = main("2026-12-10", "17:00", mode="mock", show=False)
    rows = curve.layout.meta["rows"]
    checks = [
        len(rows) == 10,
        all(r["current"]["cusip"] == r["prior"]["cusip"] for r in rows),
        all(math.isclose(r["change"], bp(r["current"]["value"], r["prior"]["value"])) for r in rows),
        curve.layout.yaxis2.overlaying == "y",
        len(cross.layout.meta["sector_order"]) == 11,
        previous("treasury", date(2026, 11, 27), "mock").day == date(2026, 11, 25),
        yield_percent(.0425, "decimal") == 4.25,
        math.isclose(daily_change(101, 100, "%"), 1),
        daily_change(60, 58, "bp") == 2,
        daily_change(99, 100, "pt") == -1,
        direction(-1) == COLORS["negative"],
        direction(1) == COLORS["positive"],
        direction(None) == direction(0) == COLORS["neutral"],
        "XBTUSD" in cross.layout.meta["assets"],
    ]
    if not all(checks):
        raise AssertionError([i for i, value in enumerate(checks, 1) if not value])
    return f"{len(checks)} synthetic checks passed"
