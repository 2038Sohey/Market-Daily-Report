
import bql
import bqapi
import pandas as pd
import inspect
import importlib.metadata as metadata

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# ==================================================
# Configuration
# ==================================================

TEST_DATE = "2026-12-11"
INTERVAL = 5

NY = ZoneInfo("America/New_York")
JST = ZoneInfo("Asia/Tokyo")
UTC = timezone.utc

RUN_FULL_SESSION = True

bq = bql.Service()

RAW = {}
ERRORS = {}
SUMMARY = []

# ==================================================
# T39: BQL Control
# ==================================================

print("\n===== T39: BQL CONTROL =====")

try:

    q = """
    get(px_last)
    for('SPX Index')
    with(dates=range(2026-12-10,2026-12-11))
    """

    df = bq.execute(q)[0].df()

    print(
        "BQL observations:",
        df["px_last"].notna().sum()
    )

except Exception as e:

    print("BQL ERROR:", type(e).__name__)

# ==================================================
# T40: Historical Treasury Security
# ==================================================

print("\n===== T40: FIXED SECURITY =====")

FIXED = None

try:

    q = f"""
    get(generic_ticker_cusip)
    for('GT10 Govt')
    with(dates={TEST_DATE})
    """

    df = bq.execute(q)[0].df()

    ids = (
        df["generic_ticker_cusip"]
        .dropna().unique()
    )

    if len(ids) == 1:

        FIXED = str(ids[0]) + " Govt"

        q = f"""
        get(id_cusip)
        for('{FIXED}')
        """

        check = bq.execute(q)[0].df()

        returned = (
            check["id_cusip"]
            .dropna().unique()
        )

        valid = (
            len(returned) == 1
            and str(returned[0]) == str(ids[0])
        )

        print("Fixed CUSIP validated:", valid)

        if not valid:
            FIXED = None

    else:

        print("Historical CUSIP unresolved")

except Exception as e:

    FIXED = None
    print(type(e).__name__)

# ==================================================
# T41: Session Documentation
# ==================================================

print("\n===== T41: SESSION INTERFACE =====")

for name in [
    "Session",
    "get_session_singleton",
    "start"
]:

    obj = getattr(bqapi, name, None)

    if obj is None:
        continue

    print("\n", name)

    try:
        print("Signature:", inspect.signature(obj))
    except Exception:
        pass

    print((inspect.getdoc(obj) or "")[:1500])

print("\nSession.__init__:")

print(
    (inspect.getdoc(
        bqapi.Session.__init__
    ) or "")[:2500]
)

# ==================================================
# T42: Installed Bloomberg Libraries
# ==================================================

print("\n===== T42: LIBRARY DISCOVERY =====")

for dist in metadata.distributions():

    name = dist.metadata.get("Name", "")

    if any(
        k in name.lower()
        for k in [
            "bloomberg",
            "bqapi",
            "bquant",
            "blpapi",
            "intraday",
            "bql"
        ]
    ):

        print(name, dist.version)

# ==================================================
# T43: Session Control
# ==================================================

print("\n===== T43: SESSION CONTROL =====")

session = None
SESSION_OK = False

try:

    session = bqapi.get_session_singleton()

    state = session.is_open

    SESSION_OK = bool(
        state() if callable(state) else state
    )

    print("Session is_open:", SESSION_OK)

except Exception as e:

    ERRORS["SESSION"] = str(e)
    print(type(e).__name__)

# ==================================================
# Helpers
# ==================================================

def get_child(obj, key):

    try:
        return obj[key]
    except Exception:
        pass

    try:
        return obj.getElement(key)
    except Exception:
        return None


def rows_from(obj):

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


def scalar(obj):

    try:
        return obj.getValue()
    except Exception:
        return obj


def messages(response):

    if isinstance(response, (list, tuple)):
        return list(response)

    return [response]


def ny_time(hhmm):

    return datetime.fromisoformat(
        TEST_DATE + "T" + hhmm + ":00"
    ).replace(tzinfo=NY)


def utc_string(dt):

    return dt.astimezone(UTC).strftime(
        "%Y-%m-%dT%H:%M:%S"
    )


def request(label, request_name, params):

    try:

        response = session.send_request(
            service="//blp/refdata",
            request_name=request_name,
            request_data=params
        )

        RAW[label] = response

        for msg in messages(response):

            if get_child(
                msg, "responseError"
            ) is not None:

                print(label, "RESPONSE_ERROR")

                return None

        return response

    except Exception as e:

        ERRORS[label] = str(e)

        print(label, type(e).__name__)

        return None

# ==================================================
# T44: Reference Data Control
# ==================================================

print("\n===== T44: REFERENCE DATA =====")

CONTROL_OK = False

if SESSION_OK:

    response = request(
        "REFERENCE",
        "ReferenceDataRequest",
        {
            "securities": ["SPX Index"],
            "fields": ["PX_LAST"]
        }
    )

    if response is not None:

        for msg in messages(response):

            block = get_child(msg, "securityData")

            for row in rows_from(block):

                if get_child(
                    row, "securityError"
                ) is not None:
                    continue

                field_data = get_child(
                    row, "fieldData"
                )

                value = scalar(
                    get_child(
                        field_data, "PX_LAST"
                    )
                )

                if value is not None:

                    try:

                        if pd.notna(float(value)):
                            CONTROL_OK = True

                    except Exception:
                        pass

    print("Reference data validated:", CONTROL_OK)

else:

    print("SKIPPED: Session closed")

# ==================================================
# Intraday Bar Parser
# ==================================================

BAR_DATA = {}


def test_bars(
    label,
    security,
    event_type,
    start,
    end
):

    response = request(
        label,
        "IntradayBarRequest",
        {
            "security": security,
            "eventType": event_type,
            "interval": INTERVAL,
            "startDateTime": utc_string(start),
            "endDateTime": utc_string(end)
        }
    )

    if response is None:

        SUMMARY.append({
            "test": label,
            "status": "REQUEST_FAILED",
            "rows": 0
        })

        return None

    records = []

    for msg in messages(response):

        block = get_child(msg, "barData")
        bars = get_child(block, "barTickData")

        for row in rows_from(bars):

            records.append({
                field: scalar(
                    get_child(row, field)
                )
                for field in [
                    "time",
                    "open",
                    "high",
                    "low",
                    "close",
                    "numEvents"
                ]
            })

    df = pd.DataFrame(records)

    if df.empty:

        status = "EMPTY_OR_UNPARSED"

    else:

        df["time"] = pd.to_datetime(
            df["time"],
            utc=True,
            errors="coerce"
        )

        df["close"] = pd.to_numeric(
            df["close"],
            errors="coerce"
        )

        df = df.dropna(
            subset=["time", "close"]
        ).sort_values("time")

        status = (
            "DATA" if len(df)
            else "NO_VALID_OBSERVATIONS"
        )

        if not df.empty:

            ts = df["time"]

            print(
                label,
                "First JST:",
                ts.min().tz_convert(JST)
            )

            print(
                label,
                "Last JST:",
                ts.max().tz_convert(JST)
            )

            print(
                label,
                "Duplicate timestamps:",
                ts.duplicated().sum()
            )

            print(
                label,
                "Interval distribution:",
                ts.diff().dropna()
                .value_counts()
                .head(3).to_dict()
            )

            # Magnitude check only.
            # Does not establish financial units.

            values = df["close"].abs()

            print(
                label,
                "Yield-like magnitude:",
                int(values.between(0.1, 20).sum())
            )

            print(
                label,
                "Bond-price-like magnitude:",
                int(values.between(50, 150).sum())
            )

    BAR_DATA[label] = df

    SUMMARY.append({
        "test": label,
        "status": status,
        "rows": len(df)
    })

    print(label, status, "rows:", len(df))

    return df

# ==================================================
# T45: Short-window Intraday Test
# ==================================================

print("\n===== T45: SHORT WINDOW =====")

if CONTROL_OK:

    start = ny_time("14:30")
    end = ny_time("15:00")

    tests = [
        ("SPX_TRADE", "SPX Index", "TRADE"),
        ("USGG_TRADE", "USGG10YR Index", "TRADE"),
        ("GT10_TRADE", "GT10 Govt", "TRADE")
    ]

    if FIXED is not None:

        tests += [
            ("UST_TRADE", FIXED, "TRADE"),
            ("UST_BID", FIXED, "BID"),
            ("UST_ASK", FIXED, "ASK")
        ]

    for label, security, event_type in tests:

        test_bars(
            label,
            security,
            event_type,
            start,
            end
        )

else:

    print("SKIPPED: Reference control unavailable")

# ==================================================
# T46: Full Session Coverage
# ==================================================

print("\n===== T46: FULL SESSION =====")

if CONTROL_OK and RUN_FULL_SESSION:

    start = datetime.fromisoformat(
        TEST_DATE + "T08:00:00"
    ).replace(tzinfo=JST)

    end = ny_time("17:00")

    print("Start JST:", start)
    print("End JST:", end.astimezone(JST))

    candidates = [
        ("USGG_TRADE", "USGG10YR Index", "TRADE"),
        ("GT10_TRADE", "GT10 Govt", "TRADE"),
        ("UST_BID", FIXED, "BID"),
        ("UST_ASK", FIXED, "ASK")
    ]

    for label, security, event_type in candidates:

        previous = BAR_DATA.get(label)

        if (
            security is None
            or previous is None
            or previous.empty
        ):
            continue

        test_bars(
            "FULL_" + label,
            security,
            event_type,
            start,
            end
        )

else:

    print("SKIPPED")

# ==================================================
# T47: Intraday Quote Alignment
# ==================================================

print("\n===== T47: BID / ASK ALIGNMENT =====")

bid = BAR_DATA.get("FULL_UST_BID")
ask = BAR_DATA.get("FULL_UST_ASK")

if (
    bid is not None
    and ask is not None
    and not bid.empty
    and not ask.empty
):

    if (
        bid["time"].duplicated().any()
        or ask["time"].duplicated().any()
    ):

        print("Duplicate timestamps: check required")

    else:

        paired = bid[["time", "close"]].merge(
            ask[["time", "close"]],
            on="time",
            suffixes=("_bid", "_ask")
        )

        print("Bid bars:", len(bid))
        print("Ask bars:", len(ask))
        print("Paired bars:", len(paired))

        print(
            "Non-crossed price-like pairs:",
            int(
                (
                    paired["close_bid"]
                    <= paired["close_ask"]
                ).sum()
            )
        )

        print(
            "Bar timestamps do not prove "
            "synchronized underlying quotes."
        )

else:

    print("SKIPPED: Two-sided bars unavailable")

# ==================================================
# Final Summary
# ==================================================

print("\n===== INTRADAY SUMMARY =====")

print("Session open:", SESSION_OK)
print("Reference control:", CONTROL_OK)

if SUMMARY:

    print(
        pd.DataFrame(SUMMARY)
        .to_string(index=False)
    )

if not SESSION_OK:

    print(
        "BLOCKER: BQAPI session unavailable."
    )

    print(
        "Confirm supported BQuant Desktop "
        "initialization and entitlements."
    )

print("\nRaw responses: RAW")
print("Raw bar tables: BAR_DATA")
print("Raw errors: ERRORS")

print("\n===== COMPLETE =====")
