
import bqapi
import pandas as pd
import inspect

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# ==================================================
# Configuration
# ==================================================

TEST_DATE = "2026-12-11"

TZ_NY = ZoneInfo("America/New_York")
TZ_UTC = timezone.utc

BAR_INTERVAL = 5

API_RESULTS = {}
API_ERRORS = {}

# ==================================================
# T23: Actual BQAPI Method Signatures
# ==================================================

print("\n===== T23: BQAPI METHODS =====")

objects = [
    ("Session", bqapi.Session),
    ("requests.refdata", bqapi.requests.refdata)
]

for label, obj in objects:

    print("\n---", label, "---")

    names = [
        n for n in dir(obj)
        if not n.startswith("_")
        and any(
            k in n.lower()
            for k in [
                "intraday",
                "historical",
                "reference"
            ]
        )
    ]

    for name in names:

        method = getattr(obj, name)

        print("\n", name)

        try:
            print(inspect.signature(method))
        except Exception:
            pass

        print(
            (inspect.getdoc(method) or "")[:2000]
        )


# ==================================================
# T24: BQAPI Session
# ==================================================

print("\n===== T24: SESSION =====")

session = None

try:

    session = bqapi.get_session_singleton()

    print("Session creation: SUCCESS")
    print("Session type:", type(session).__name__)

except Exception as e:

    API_ERRORS["SESSION"] = str(e)

    print(
        "Session creation:",
        type(e).__name__
    )


# ==================================================
# T25: Reference Data Control Request
# ==================================================

print("\n===== T25: REFERENCE DATA =====")

CONTROL_OK = False

if session is not None:

    try:

        response = session.send_request(
            service="//blp/refdata",
            request_name="ReferenceDataRequest",
            request_data={
                "securities": ["SPX Index"],
                "fields": ["PX_LAST"]
            }
        )

        API_RESULTS["REFERENCE"] = response

        print("Response received")
        print("Response type:", type(response).__name__)

        try:
            print("Response length:", len(response))
        except Exception:
            pass

        CONTROL_OK = True

    except Exception as e:

        API_ERRORS["REFERENCE"] = str(e)

        print("ERROR:", type(e).__name__)

else:

    print("SKIPPED: Session unavailable")


# ==================================================
# T26: Resolve Fixed Historical Security
# ==================================================

print("\n===== T26: FIXED SECURITY =====")

TEST_SECURITY = None

try:

    d = HISTORICAL_MAP[10].copy()

    d["DATE"] = pd.to_datetime(
        d["DATE"]
    ).dt.normalize()

    matched = d.loc[
        d["DATE"] == pd.Timestamp(TEST_DATE),
        "generic_ticker_cusip"
    ].dropna().unique()

    print("Matching CUSIPs:", len(matched))

    if len(matched) == 1:

        TEST_SECURITY = str(matched[0]) + " Govt"

        print("Historical security resolved")

    else:

        print("Unique historical mapping unavailable")

except Exception as e:

    print("ERROR:", type(e).__name__)


# ==================================================
# T27: Request Window
# ==================================================

print("\n===== T27: TIME WINDOW =====")

start_et = datetime.fromisoformat(
    TEST_DATE + "T14:30:00"
).replace(tzinfo=TZ_NY)

end_et = datetime.fromisoformat(
    TEST_DATE + "T17:05:00"
).replace(tzinfo=TZ_NY)

start_utc = start_et.astimezone(TZ_UTC)
end_utc = end_et.astimezone(TZ_UTC)

print("Start ET:", start_et.isoformat())
print("End ET:", end_et.isoformat())

print("Start UTC:", start_utc.isoformat())
print("End UTC:", end_utc.isoformat())


# ==================================================
# Response Inspection Helpers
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


def response_keys(obj):

    try:
        return [str(k) for k in obj.keys()]
    except Exception:
        return []


def inspect_response(response):

    print(
        "Response type:",
        type(response).__name__
    )

    if isinstance(response, pd.DataFrame):

        print("Shape:", response.shape)
        print("Columns:", response.columns.tolist())

        print(
            "Dtypes:",
            response.dtypes.astype(str).to_dict()
        )

        return

    messages = (
        response
        if isinstance(response, (list, tuple))
        else [response]
    )

    print("Message count:", len(messages))

    for msg in messages:

        print("Message type:", type(msg).__name__)
        print("Keys:", response_keys(msg))

        error = get_child(
            msg, "responseError"
        )

        if error is not None:

            print("Response error detected")
            print("Error keys:", response_keys(error))

        bar_data = get_child(
            msg, "barData"
        )

        if bar_data is not None:

            print("barData: FOUND")

            ticks = get_child(
                bar_data, "barTickData"
            )

            if ticks is not None:

                print("barTickData: FOUND")

                try:
                    print("Bar count:", len(ticks))
                except Exception:

                    try:
                        print(
                            "Bar count:",
                            ticks.numValues()
                        )
                    except Exception:
                        pass

        tick_data = get_child(
            msg, "tickData"
        )

        if tick_data is not None:

            print("tickData: FOUND")

            ticks = get_child(
                tick_data, "tickData"
            )

            if ticks is not None:

                try:
                    print("Tick count:", len(ticks))
                except Exception:
                    pass


# ==================================================
# T28: Intraday Bar Requests
# ==================================================

print("\n===== T28: INTRADAY BAR =====")

def request_bars(label, security, event_type):

    print("\n---", label, "---")

    params = {
        "security": security,
        "eventType": event_type,
        "interval": BAR_INTERVAL,
        "startDateTime": start_utc.strftime(
            "%Y-%m-%dT%H:%M:%S"
        ),
        "endDateTime": end_utc.strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
    }

    try:

        response = session.send_request(
            service="//blp/refdata",
            request_name="IntradayBarRequest",
            request_data=params
        )

        API_RESULTS[label] = response

        print("Request returned")

        inspect_response(response)

    except Exception as e:

        API_ERRORS[label] = str(e)

        print("ERROR:", type(e).__name__)


if (
    session is not None
    and CONTROL_OK
    and TEST_SECURITY is not None
):

    for event_type in ["BID", "ASK", "TRADE"]:

        request_bars(
            "UST_" + event_type,
            TEST_SECURITY,
            event_type
        )

    # Generic yield index as a comparison

    request_bars(
        "USGG_TRADE",
        "USGG10YR Index",
        "TRADE"
    )

else:

    print("SKIPPED: Prerequisite unavailable")


# ==================================================
# T29: Intraday Tick Request
# ==================================================

print("\n===== T29: INTRADAY TICKS =====")

# Restrict the request to a short window around 3pm.

if (
    session is not None
    and CONTROL_OK
    and TEST_SECURITY is not None
):

    tick_start = datetime.fromisoformat(
        TEST_DATE + "T14:55:00"
    ).replace(
        tzinfo=TZ_NY
    ).astimezone(TZ_UTC)

    tick_end = datetime.fromisoformat(
        TEST_DATE + "T15:01:00"
    ).replace(
        tzinfo=TZ_NY
    ).astimezone(TZ_UTC)

    params = {
        "security": TEST_SECURITY,
        "eventTypes": ["BID", "ASK"],
        "startDateTime": tick_start.strftime(
            "%Y-%m-%dT%H:%M:%S"
        ),
        "endDateTime": tick_end.strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
    }

    try:

        response = session.send_request(
            service="//blp/refdata",
            request_name="IntradayTickRequest",
            request_data=params
        )

        API_RESULTS["UST_TICKS"] = response

        print("Request returned")

        inspect_response(response)

    except Exception as e:

        API_ERRORS["UST_TICKS"] = str(e)

        print("ERROR:", type(e).__name__)

else:

    print("SKIPPED: Prerequisite unavailable")


# ==================================================
# T30: Historical Yield Unit Check
# ==================================================

print("\n===== T30: YIELD UNIT =====")

if "YIELD_COMPARE" in globals():

    col = "T20_mid"

    if col in YIELD_COMPARE.columns:

        s = pd.to_numeric(
            YIELD_COMPARE[col],
            errors="coerce"
        ).dropna().abs()

        print("Observations:", len(s))

        print(
            "Values between 0.1 and 20:",
            int(s.between(0.1, 20).sum())
        )

        print(
            "Values between 0.001 and 0.1:",
            int(s.between(0.001, 0.1).sum())
        )

        print(
            "Unit must still be confirmed "
            "against field documentation."
        )


# ==================================================
# Final Summary
# ==================================================

print("\n===== API SUMMARY =====")

for label in API_RESULTS:

    print(label, "RESPONSE RECEIVED")

for label in API_ERRORS:

    print(label, "ERROR")

print("\nRaw responses: API_RESULTS")
print("Raw errors: API_ERRORS")

print(
    "Response received does not necessarily "
    "mean usable market data."
)

print("\n===== COMPLETE =====")
