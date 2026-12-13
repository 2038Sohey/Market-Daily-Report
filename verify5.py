
import bql
import bqapi
import pandas as pd
import inspect
import re

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# ==================================================
# CONFIGURATION
# ==================================================

DATES = ["2026-12-10", "2026-12-11"]

TZ_NY = ZoneInfo("America/New_York")
TZ_UTC = timezone.utc

LOOKBACK_MINUTES = 5
BAR_INTERVAL = 5

# Only use documented default initialization.
TRY_DEFAULT_START = True

# Experimental, unverified BQL pricing source.
TEST_NY5PM_CANDIDATE = True

bq = bql.Service()

SNAP_RESULTS = {}
SNAP_ERRORS = {}
SNAP_SUMMARY = []

API_RESULTS = {}
API_ERRORS = {}
API_SUMMARY = []

# ==================================================
# HELPERS
# ==================================================

def probe(label, field, security, historical=True):

    q = f"get({field}) for('{security}')"

    if historical:
        q += (
            " with(dates="
            "range(2026-12-07,2026-12-11))"
        )

    try:

        r = bq.execute(q)
        df = r[0].df().reset_index()

        SNAP_RESULTS[label] = df

        excluded = {
            "ID", "DATE", "DATES",
            "CURRENCY", "MULTIPLIER"
        }

        cols = [
            c for c in df.columns
            if str(c).upper() not in excluded
        ]

        counts = {
            str(c): int(df[c].notna().sum())
            for c in cols
        }

        status = (
            "DATA"
            if sum(counts.values()) > 0
            else "EMPTY"
        )

        SNAP_SUMMARY.append({
            "test": label,
            "status": status,
            "rows": len(df),
            "non_null": str(counts)
        })

        print(label, status, len(df), counts)

        return df

    except Exception as e:

        SNAP_ERRORS[label] = str(e)

        SNAP_SUMMARY.append({
            "test": label,
            "status": type(e).__name__,
            "rows": None,
            "non_null": None
        })

        print(label, type(e).__name__)

        return None


def valid_cusip(value):

    return re.fullmatch(
        r"[0-9A-Z]{9}",
        str(value)
    ) is not None


def get_child(obj, key):

    if obj is None:
        return None

    try:
        return obj[key]
    except Exception:
        pass

    try:
        return obj.getElement(key)
    except Exception:
        return None


def scalar(obj):

    try:
        return obj.getValue()
    except Exception:
        return obj


def as_rows(obj):

    if obj is None:
        return []

    if isinstance(obj, pd.DataFrame):
        return obj.to_dict("records")

    if isinstance(obj, (list, tuple)):
        return list(obj)

    try:
        return [
            obj.getValueAsElement(i)
            for i in range(obj.numValues())
        ]
    except Exception:
        pass

    try:
        return list(obj)
    except Exception:
        return []


def messages(response):

    if isinstance(response, (list, tuple)):
        return response

    return [response]


def keys_only(obj):

    try:
        return list(obj.keys())
    except Exception:
        return []


# ==================================================
# T31: HISTORICAL CUSIP RESOLUTION
# ==================================================

print("\n===== T31: HISTORICAL SECURITY =====")

SECURITIES = {}

df = probe(
    "T31_GT10",
    "generic_ticker_cusip",
    "GT10 Govt"
)

if df is not None:

    date_col = next(
        (
            c for c in df.columns
            if str(c).upper() in ["DATE", "DATES"]
        ),
        None
    )

    if date_col is not None:

        df = df.copy()

        df[date_col] = pd.to_datetime(
            df[date_col]
        ).dt.normalize()

        for date in DATES:

            ids = df.loc[
                df[date_col] == pd.Timestamp(date),
                "generic_ticker_cusip"
            ].dropna().unique()

            if len(ids) == 1 and valid_cusip(ids[0]):

                SECURITIES[date] = (
                    str(ids[0]) + " Govt"
                )

                print(date, "RESOLVED")

            else:
                print(date, "UNRESOLVED")

FIXED = SECURITIES.get(DATES[-1])

if len(SECURITIES) == 2:

    print(
        "Same security on both dates:",
        SECURITIES[DATES[0]]
        == SECURITIES[DATES[1]]
    )


# ==================================================
# T32: BQL SNAPSHOT PRICING SOURCE
# ==================================================

print("\n===== T32: SNAPSHOT SOURCE =====")

# BVN3 and BVAL:NY3PM are documented
# Data License source conventions.
# Their support in BQL is unverified.

SOURCES = {
    "BVAL": "BVAL",
    "NY3PM": "BVAL:NY3PM",
    "BVN3": "BVN3",
    "NY4PM_CONTROL": "BVAL:NY4PM"
}

# No verified BVAL NY5PM code was established.
# This is an experimental negative/positive probe.

if TEST_NY5PM_CANDIDATE:
    SOURCES["NY5PM_CANDIDATE"] = "BVAL:NY5PM"

if FIXED is not None:

    probe(
        "T32_default_mid_yield",
        "yield(yield_type=YTM,side=Mid)",
        FIXED
    )

    probe(
        "T32_default_mid_price",
        "px_mid",
        FIXED
    )

    for label, source in SOURCES.items():

        yield_field = (
            "yield(yield_type=YTM,"
            "side=Mid,"
            f"pricing_source='{source}')"
        )

        price_field = (
            f"px_mid(pricing_source='{source}')"
        )

        probe(
            f"T32_{label}_yield",
            yield_field,
            FIXED
        )

        probe(
            f"T32_{label}_price",
            price_field,
            FIXED
        )

else:

    print("SKIPPED: Historical CUSIP unavailable")


# ==================================================
# T33: SNAPSHOT SERIES COMPARISON
# ==================================================

print("\n===== T33: SOURCE COMPARISON =====")

def numeric_series(label):

    df = SNAP_RESULTS.get(label)

    if df is None or df.empty:
        return None

    date_col = next(
        (
            c for c in df.columns
            if str(c).upper() in ["DATE", "DATES"]
        ),
        None
    )

    if date_col is None:
        return None

    cols = [
        c for c in df.columns
        if str(c).lower().startswith(
            ("yield", "px_mid")
        )
    ]

    if len(cols) != 1:
        return None

    d = df[[date_col, cols[0]]].copy()
    d.columns = ["DATE", label]

    d["DATE"] = pd.to_datetime(d["DATE"])

    d[label] = pd.to_numeric(
        d[label],
        errors="coerce"
    )

    if d["DATE"].duplicated().any():
        return None

    return d.set_index("DATE")[label]


def compare_sources(label1, label2):

    a = numeric_series(label1)
    b = numeric_series(label2)

    if a is None or b is None:
        return

    d = pd.concat(
        [a, b], axis=1
    ).dropna()

    if d.empty:
        return

    diff = (
        d.iloc[:, 0] - d.iloc[:, 1]
    ).abs()

    print(
        label1,
        "vs",
        label2,
        "| common:", len(d),
        "| identical:",
        int(diff.lt(1e-8).sum())
    )


for label in SOURCES:

    compare_sources(
        f"T32_{label}_yield",
        "T32_default_mid_yield"
    )

    if label != "BVAL":

        compare_sources(
            f"T32_{label}_yield",
            "T32_BVAL_yield"
        )

        compare_sources(
            f"T32_{label}_price",
            "T32_BVAL_price"
        )

compare_sources(
    "T32_NY3PM_yield",
    "T32_NY5PM_CANDIDATE_yield"
)

print(
    "Different values do not by themselves "
    "verify snapshot timestamps."
)


# ==================================================
# T34: BROKERTEC 3PM FIXING
# ==================================================

print("\n===== T34: BROKERTEC =====")

# CME publishes BTEC310Y as the 10Y
# 3pm yield fixing code.
# Bloomberg yellow key remains a test candidate.

probe(
    "T34_BTEC_3PM",
    "px_last",
    "BTEC310Y Index"
)

print(
    "5pm Bloomberg code not yet verified."
)

print(
    "BrokerTec fixing is not an "
    "instantaneous security-level mid yield."
)


# ==================================================
# T35: GOVPX / SNAPSHOT FIELD DISCOVERY
# ==================================================

print("\n===== T35: FIELD DISCOVERY =====")

patterns = [
    "govpx",
    "gov_px",
    "3pm",
    "5pm",
    "1500",
    "1700",
    "close_time",
    "snap_time",
    "snapshot_time",
    "pricing_time",
    "bval"
]

for pattern in patterns:

    found = [
        name for name in dir(bq.data)
        if pattern in name.lower()
    ]

    print(pattern, found[:25])


# ==================================================
# T36: BQAPI SESSION INITIALIZATION
# ==================================================

print("\n===== T36: SESSION =====")

session = None


def session_open(s):

    if s is None:
        return False

    try:

        state = s.is_open

        return bool(
            state() if callable(state) else state
        )

    except Exception:
        return None


try:

    session = bqapi.get_session_singleton()

    print(
        "Initial is_open:",
        session_open(session)
    )

except Exception as e:

    API_ERRORS["session"] = str(e)
    print(type(e).__name__)


start = getattr(bqapi, "start", None)

if start is not None:

    doc = inspect.getdoc(start) or ""

    print("\nbqapi.start documentation:")
    print(doc[:1000])

    try:
        sig = inspect.signature(start)
        print("Signature:", sig)
    except Exception:
        sig = None

    # Do not guess required settings.
    # Only attempt a documented zero-argument
    # default session initialization.

    documented_start = (
        "session" in doc.lower()
        and "start" in doc.lower()
    )

    zero_arg = False

    if sig is not None:

        try:
            sig.bind()
            zero_arg = True
        except TypeError:
            pass

    if (
        session_open(session) is False
        and TRY_DEFAULT_START
        and documented_start
        and zero_arg
    ):

        try:

            start()

            session = (
                bqapi.get_session_singleton()
            )

            print(
                "After default start:",
                session_open(session)
            )

        except Exception as e:

            API_ERRORS["start"] = str(e)
            print("START ERROR:", type(e).__name__)

    elif session_open(session) is False:

        print(
            "Default start not verified. "
            "No initialization attempted."
        )


# Reference-data control

CONTROL_OK = False

if session is not None and session_open(session) is True:

    try:

        response = session.send_request(
            service="//blp/refdata",
            request_name="ReferenceDataRequest",
            request_data={
                "securities": ["SPX Index"],
                "fields": ["PX_LAST"]
            }
        )

        API_RESULTS["CONTROL"] = response

        has_error = any(
            get_child(msg, "responseError")
            is not None
            for msg in messages(response)
        )

        CONTROL_OK = (
            not has_error
            and response is not None
        )

        print(
            "Reference response:",
            CONTROL_OK
        )

        for msg in messages(response):

            print(
                "Response keys:",
                keys_only(msg)
            )

    except Exception as e:

        API_ERRORS["CONTROL"] = str(e)

        print(
            "CONTROL ERROR:",
            type(e).__name__
        )

else:

    print("Reference request skipped: session closed")


# ==================================================
# T37: 3PM / 5PM TICK SNAPSHOTS
# ==================================================

print("\n===== T37: EXACT-TIME SNAPSHOTS =====")

TICK_TABLES = {}


def to_utc_time(date, hhmm):

    t = datetime.fromisoformat(
        date + "T" + hhmm + ":00"
    )

    return t.replace(
        tzinfo=TZ_NY
    ).astimezone(TZ_UTC)


def request_ticks(date, hhmm, security):

    label = date + "_" + hhmm

    target = to_utc_time(date, hhmm)

    start = target - timedelta(
        minutes=LOOKBACK_MINUTES
    )

    try:

        response = session.send_request(
            service="//blp/refdata",
            request_name="IntradayTickRequest",
            request_data={
                "security": security,
                "eventTypes": ["BID", "ASK"],
                "startDateTime": start.strftime(
                    "%Y-%m-%dT%H:%M:%S"
                ),
                "endDateTime": target.strftime(
                    "%Y-%m-%dT%H:%M:%S"
                )
            }
        )

        API_RESULTS[label] = response

        records = []

        for msg in messages(response):

            if get_child(
                msg, "responseError"
            ) is not None:

                print(label, "RESPONSE ERROR")
                continue

            block = get_child(msg, "tickData")

            ticks = get_child(
                block, "tickData"
            )

            for row in as_rows(ticks):

                records.append({
                    "time": scalar(
                        get_child(row, "time")
                    ),
                    "type": scalar(
                        get_child(row, "type")
                    ),
                    "value": scalar(
                        get_child(row, "value")
                    )
                })

        df = pd.DataFrame(records)

        if df.empty:

            print(
                label,
                "EMPTY OR UNPARSED",
                "response type:",
                type(response).__name__
            )

            for msg in messages(response):
                print("Keys:", keys_only(msg))

            API_SUMMARY.append({
                "test": label,
                "status": "EMPTY_OR_UNPARSED"
            })

            return

        df["time"] = pd.to_datetime(
            df["time"],
            utc=True,
            errors="coerce"
        )

        df["value"] = pd.to_numeric(
            df["value"],
            errors="coerce"
        )

        df["type"] = (
            df["type"].astype(str).str.upper()
        )

        df = df.dropna(
            subset=["time", "value"]
        )

        # Prevent using observations after
        # the requested snapshot timestamp.

        df = df.loc[
            (df["time"] >= pd.Timestamp(start))
            &
            (df["time"] <= pd.Timestamp(target))
        ].sort_values("time")

        TICK_TABLES[label] = df

        counts = df["type"].value_counts()

        print(
            label,
            "tick counts:",
            counts.to_dict()
        )

        latest = {}

        for side in ["BID", "ASK"]:

            d = df.loc[df["type"] == side]

            if d.empty:
                continue

            row = d.iloc[-1]

            age = (
                pd.Timestamp(target) - row["time"]
            ).total_seconds()

            latest[side] = row

            print(
                side,
                "age_seconds:",
                round(age, 1)
            )

        complete = all(
            side in latest
            for side in ["BID", "ASK"]
        )

        if complete:

            bid = latest["BID"]["value"]
            ask = latest["ASK"]["value"]

            print(
                "Bid <= Ask:",
                bool(bid <= ask)
            )

            print(
                "Quote timestamp gap (seconds):",
                abs(
                    (
                        latest["BID"]["time"]
                        - latest["ASK"]["time"]
                    ).total_seconds()
                )
            )

        API_SUMMARY.append({
            "test": label,
            "status": (
                "TWO_SIDED_QUOTES"
                if complete
                else "INCOMPLETE_QUOTES"
            )
        })

    except Exception as e:

        API_ERRORS[label] = str(e)

        API_SUMMARY.append({
            "test": label,
            "status": type(e).__name__
        })

        print(label, type(e).__name__)


if CONTROL_OK:

    for date in DATES:

        security = SECURITIES.get(date)

        if security is None:

            print(
                date,
                "SKIPPED: CUSIP unavailable"
            )

            continue

        for hhmm in ["15:00", "17:00"]:

            request_ticks(
                date,
                hhmm,
                security
            )

else:

    print(
        "SKIPPED: Reference-data control failed"
    )


# ==================================================
# T38: FIVE-MINUTE INTRADAY HISTORY
# ==================================================

print("\n===== T38: INTRADAY BARS =====")

BAR_TABLES = {}

if CONTROL_OK and FIXED is not None:

    date = DATES[-1]

    start = to_utc_time(date, "14:30")
    end = to_utc_time(date, "17:05")

    for event_type in ["BID", "ASK", "TRADE"]:

        label = "BAR_" + event_type

        try:

            response = session.send_request(
                service="//blp/refdata",
                request_name="IntradayBarRequest",
                request_data={
                    "security": FIXED,
                    "eventType": event_type,
                    "interval": BAR_INTERVAL,
                    "startDateTime": start.strftime(
                        "%Y-%m-%dT%H:%M:%S"
                    ),
                    "endDateTime": end.strftime(
                        "%Y-%m-%dT%H:%M:%S"
                    )
                }
            )

            API_RESULTS[label] = response

            records = []

            for msg in messages(response):

                block = get_child(msg, "barData")

                bars = get_child(
                    block, "barTickData"
                )

                for row in as_rows(bars):

                    records.append({
                        "time": scalar(
                            get_child(row, "time")
                        ),
                        "open": scalar(
                            get_child(row, "open")
                        ),
                        "high": scalar(
                            get_child(row, "high")
                        ),
                        "low": scalar(
                            get_child(row, "low")
                        ),
                        "close": scalar(
                            get_child(row, "close")
                        )
                    })

            df = pd.DataFrame(records)

            BAR_TABLES[label] = df

            print(
                label,
                "rows:", len(df),
                "columns:", df.columns.tolist()
            )

            if not df.empty:

                ts = pd.to_datetime(
                    df["time"],
                    utc=True,
                    errors="coerce"
                ).dropna().sort_values()

                print(
                    "Observed interval:",
                    ts.diff().dropna()
                    .value_counts().head(3)
                    .to_dict()
                )

            API_SUMMARY.append({
                "test": label,
                "status": (
                    "DATA"
                    if not df.empty
                    else "EMPTY_OR_UNPARSED"
                )
            })

        except Exception as e:

            API_ERRORS[label] = str(e)

            API_SUMMARY.append({
                "test": label,
                "status": type(e).__name__
            })

            print(label, type(e).__name__)

else:

    print("SKIPPED: API session unavailable")


# ==================================================
# FINAL SUMMARY
# ==================================================

print("\n===== BQL SUMMARY =====")

if SNAP_SUMMARY:

    print(
        pd.DataFrame(SNAP_SUMMARY)
        .to_string(index=False)
    )

print("\n===== API SUMMARY =====")

print("Reference response:", CONTROL_OK)

if API_SUMMARY:

    print(
        pd.DataFrame(API_SUMMARY)
        .to_string(index=False)
    )

print("\n===== IMPORTANT =====")

print(
    "Non-null BQL data does not prove "
    "the requested pricing timestamp."
)

print(
    "BQL raw responses: SNAP_RESULTS"
)

print(
    "API raw responses: API_RESULTS"
)

print(
    "Raw errors: SNAP_ERRORS, API_ERRORS"
)

print(
    "No raw prices, yields or CUSIPs "
    "were printed by this script."
)

print("\n===== COMPLETE =====")
